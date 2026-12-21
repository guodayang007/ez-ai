"""执行调试证据。

每一步都记录轻量证据（网址、标题、耗时、浏览器事件）；失败、暂停、截图步骤和手动快照时记录完整现场
（ARIA 页面结构、iframe 清单、条件逐项结果）。所有证据写在 `artifacts/<执行 ID>/debug/`，
并汇总成 `report.md`，供人工排查或直接交给 AI 修改编排。

证据会被拿去给 AI 阅读，写入前统一脱敏：输入框里的值、邮箱、像卡号的长数字一律隐藏。
"""
import asyncio
import json
import logging
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import config
from ..browser.page import explain
from ..storage.db import session

log = logging.getLogger(__name__)
DEBUG_SUBDIR = "debug"
CAPTURE_TIMEOUT_S = 30
REPORT_ARIA_LINES = 400

# ---------- 脱敏 ----------
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_LONG_DIGITS = re.compile(r"(?<![\w.])\d(?:[ -]?\d){11,18}(?![\w.])")  # 卡号一类的长数字
_SECRET_ROLES = "textbox|searchbox|spinbutton"
_QUOTED = r'"(?:[^"\\]|\\.)*"'
_INPUT_LINE = re.compile(rf"^(\s*)- (?:{_SECRET_ROLES})(?: {_QUOTED})?(?: \[[^\]]*\])*(:.*)?$")
_TEXT_CHILD = re.compile(r"^(\s*- text: )(.*)$")


def _hide_digits(match: re.Match) -> str:
    digits = re.sub(r"\D", "", match.group(0))
    # 保留输入框占位符一类的示例数字（1234 1234 1234 1234、0000 0000 …），定位时要用到
    if digits == ("1234" * 5)[: len(digits)] or len(set(digits)) == 1:
        return match.group(0)
    return "«数字已隐藏»"


def redact_text(text: str) -> str:
    return _LONG_DIGITS.sub(_hide_digits, _EMAIL.sub("«邮箱»", text))


def _filled(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    return f"«已填写 {len(value)} 字符»" if value else '""'


def redact_aria(aria: str) -> str:
    """隐藏输入框的当前值（ARIA 快照会把值写在节点后面或 text 子节点里）。"""
    out, input_indent = [], None
    for line in aria.splitlines():
        indent = len(line) - len(line.lstrip())
        if input_indent is not None and indent <= input_indent:
            input_indent = None
        match = _INPUT_LINE.match(line)
        if match:
            input_indent = indent
            if match.group(2) and match.group(2)[1:].strip():
                line = line[: match.start(2)] + ": " + _filled(match.group(2)[1:])
        elif input_indent is not None:
            child = _TEXT_CHILD.match(line)
            if child:
                line = child.group(1) + _filled(child.group(2))
        out.append(line)
    return redact_text("\n".join(out))


_PLAIN_KEYS = {"screenshot", "aria_file", "file", "started_at", "t"}  # 文件名、时间戳：不是用户数据


def _redact(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [_redact(v) for v in value]
    if isinstance(value, dict):
        return {k: v if k in _PLAIN_KEYS else _redact(v) for k, v in value.items()}
    return value


# ---------- 证据 ----------
def debug_dir(execution_id: str) -> Path:
    return Path(config.ARTIFACT_DIR) / execution_id / DEBUG_SUBDIR


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def step_checks(step: dict) -> dict[str, dict]:
    """步骤里需要逐项解释的条件与定位。"""
    checks: dict[str, dict] = {}
    for key in ("condition", "success", "declined", "verify_removed"):
        if isinstance(step.get(key), dict):
            checks[key] = step[key]
    for key in ("target", "confirm_target"):
        if isinstance(step.get(key), dict):
            checks[key] = {"visible": step[key]}
    return checks


async def _page_state(page, started: float | None, full: bool, step: dict | None) -> dict:
    data: dict[str, Any] = {"url": page.url}
    title = getattr(page, "title", None)
    if title:
        data["title"] = await title()
    events = getattr(page, "events_since", None)
    if events and started is not None:
        data["events"] = events(started - 0.5)
    if not full:
        return data
    snapshot = getattr(page, "snapshot", None)
    if snapshot:
        data.update(await snapshot())
        if data.get("aria"):
            data["aria"] = redact_aria(data["aria"])
    if step:
        data["checks"] = {}
        for key, cond in step_checks(step).items():
            try:
                data["checks"][key] = await explain(page, cond)
            except Exception as exc:
                data["checks"][key] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
    return data


def _write(execution_id: str, name: str, data: dict) -> dict:
    folder = debug_dir(execution_id)
    folder.mkdir(parents=True, exist_ok=True)
    aria = data.pop("aria", None)
    if aria:
        (folder / f"{name}.aria.yaml").write_text(aria + "\n")
        data["aria_file"] = f"{name}.aria.yaml"
    (folder / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    if aria:
        data["aria"] = aria
    return data


async def capture(ctx, seq: int, step: dict, status: str, *, started: float, error: str | None = None,
                  full: bool = False) -> dict | None:
    """记录一步的证据。失败不影响执行。"""
    data: dict[str, Any] = {
        "seq": seq, "step_id": step.get("id"), "type": step.get("type"), "name": step.get("name"),
        "status": status, "error": error, "started_at": _iso(started),
        "duration_ms": int((time.time() - started) * 1000), "screenshot": ctx.last_screenshot, "full": full,
    }
    try:
        data.update(await asyncio.wait_for(_page_state(ctx.page, started, full, step), CAPTURE_TIMEOUT_S))
    except Exception as exc:
        log.warning("debug capture for step %s failed", step.get("id"), exc_info=True)
        data["capture_error"] = f"{type(exc).__name__}: {exc}"[:200]
    try:
        return _write(ctx.execution_id, f"{seq:03d}-{_safe(step.get('id', 'step'))}", _redact(data))
    except OSError:
        log.warning("debug evidence write failed", exc_info=True)
        return None


async def snapshot_now(ctx, checks: dict[str, dict] | None = None) -> dict:
    """暂停期间手动抓取当前页面现场（可附带要解释的条件）。"""
    started = time.time()
    data: dict[str, Any] = {"seq": None, "status": "live", "started_at": _iso(started), "full": True}
    data.update(await asyncio.wait_for(_page_state(ctx.page, started - 60, True, None), CAPTURE_TIMEOUT_S))
    if checks:
        data["checks"] = {k: await explain(ctx.page, c) for k, c in checks.items()}
    return _write(ctx.execution_id, f"live-{int(started * 1000)}", _redact(data))


def redact_result(value: Any) -> Any:
    return _redact(value)


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(name))[:60]


# ---------- 报告 ----------
def load_evidence(execution_id: str) -> list[dict]:
    folder = debug_dir(execution_id)
    items = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        if path.name == "definition.json":
            continue
        try:
            items.append({**json.loads(path.read_text()), "file": path.name})
        except (OSError, ValueError):
            continue
    return items


def _cond_lines(node: dict, depth: int = 0) -> list[str]:
    if "error" in node and "condition" not in node:
        return ["  " * depth + f"- 计算失败：{node['error']}"]
    mark = "✅" if node.get("result") else "❌"
    line = "  " * depth + f"- {mark} {node.get('condition')}"
    probe = node.get("probe")
    if probe:
        if "error" in probe:
            line += f" — 定位出错：{probe['error']}"
        else:
            if "frames_matched" in probe:
                line += f" — 匹配 iframe {probe['frames_matched']} 个"
                line += "，" if probe.get("frames_matched") else ""
            else:
                line += " — "
            if probe.get("frames_matched", 1):
                line += f"匹配元素 {probe.get('count', 0)} 个，可见 {probe.get('visible', 0)} 个"
            samples = [s for s in probe.get("samples", []) if s.get("text") or s.get("tag")]
            if samples:
                line += "；样例：" + "；".join(
                    f"<{s.get('tag', '?')}>{s.get('text', '')}{'' if s.get('visible') else '（不可见）'}"
                    for s in samples[:3])
    if "url" in node:
        line += f"（当前网址 {node['url']}）"
    lines = [line]
    for child in node.get("children", []):
        lines += _cond_lines(child, depth + 1)
    return lines


def _frame_line(frame: dict) -> str:
    attrs = "，".join(f"{k}=“{frame[k]}”" for k in ("title", "name", "id") if frame.get(k))
    shown = {True: "可见", False: "隐藏", None: "未知"}[frame.get("visible")]
    parent = f"，父 frame #{frame['parent']}" if frame.get("parent") else ""
    return f"- #{frame['index']} {shown}{parent}：{attrs or '无 title/name/id'} · {frame.get('url', '')}"


def shown_path(path: Path) -> str:
    """报告里的路径相对项目根目录（容器内外一致，宿主机上的 AI 可以直接打开）。"""
    try:
        return str(Path(path).resolve().relative_to(config.PROJECT_ROOT.resolve()))
    except ValueError:
        return str(path)


def _evidence_section(execution_id: str, ev: dict, heading: str, with_aria: bool = True) -> list[str]:
    lines = [f"## {heading}", ""]
    if ev.get("error"):
        lines += [f"**错误**：{ev['error']}", ""]
    lines += [f"- 网址：{ev.get('url', '—')}", f"- 标题：{ev.get('title', '—')}"]
    if ev.get("screenshot"):
        lines.append(f"- 截图：`{shown_path(Path(config.ARTIFACT_DIR) / execution_id / ev['screenshot'])}`")
    if ev.get("capture_error"):
        lines.append(f"- 证据采集出错：{ev['capture_error']}")
    lines.append("")
    if ev.get("checks"):
        lines += ["### 条件 / 定位逐项结果", ""]
        for key, node in ev["checks"].items():
            lines.append(f"**{key}**")
            lines += _cond_lines(node)
            lines.append("")
    if ev.get("frames") is not None:
        lines += ["### iframe 清单", "",
                  "定位 iframe 内元素时，target 的 `frame` 填 CSS 选择器，如 `iframe[title='…']`。", ""]
        lines += [_frame_line(f) for f in ev["frames"]] or ["（没有 iframe）"]
        lines.append("")
    events = ev.get("events") or []
    if events:
        lines += ["### 浏览器事件（本步期间）", ""]
        lines += [f"- `{e['kind']}` {e['text']}" for e in events[-40:]]
        lines.append("")
    if ev.get("aria_file") and not with_aria:
        lines += [f"页面结构（ARIA 快照）：`{shown_path(debug_dir(execution_id) / ev['aria_file'])}`", ""]
    elif ev.get("aria_file"):
        path = debug_dir(execution_id) / ev["aria_file"]
        try:
            aria = path.read_text().splitlines()
        except OSError:
            aria = []
        lines += ["### 页面结构（ARIA 快照，含 iframe 内容；输入框的值已隐藏）", "",
                  f"完整文件：`{shown_path(path)}`", "", "```yaml"]
        lines += aria[:REPORT_ARIA_LINES]
        if len(aria) > REPORT_ARIA_LINES:
            lines.append(f"# …… 其余 {len(aria) - REPORT_ARIA_LINES} 行见完整文件")
        lines += ["```", ""]
    return lines


def build_report(execution_id: str) -> str:
    with session() as db:
        ex = db.execute("SELECT * FROM executions WHERE id=?", (execution_id,)).fetchone()
        steps = db.execute("SELECT * FROM execution_steps WHERE execution_id=? ORDER BY seq",
                           (execution_id,)).fetchall()
    if not ex:
        raise KeyError(execution_id)
    definition = json.loads(ex["definition"])
    evidence = load_evidence(execution_id)
    by_seq = {e["seq"]: e for e in evidence if e.get("seq") is not None}
    folder = debug_dir(execution_id)
    lines = [
        f"# 调试报告：{ex['workflow_name']}（{ex['code']}）", "",
        f"- 执行 ID：`{execution_id}`",
        f"- 编排 ID：`{ex['workflow_id']}`" + ("（模拟运行使用编排草稿）" if ex["mode"] == "simulate" else ""),
        f"- 模式：{ex['mode']} · 调试暂停：{'开' if ex['debug'] else '关'}",
        f"- 状态：**{ex['status']}**" + (f" · 付款状态 {ex['payment_status']}" if ex["payment_status"] != "none" else ""),
    ]
    if ex["error"]:
        lines.append(f"- 错误：{ex['error']}")
    if ex["message"]:
        lines.append(f"- 说明：{ex['message']}")
    lines += [f"- 编排定义：`{shown_path(folder / 'definition.json')}`", f"- 证据目录：`{shown_path(folder)}`", "",
              "## 步骤时间线", "", "| # | 步骤 id | 类型 | 状态 | 耗时 | 网址 | 结果 |", "|---|---|---|---|---|---|---|"]
    for s in steps:
        ev = by_seq.get(s["seq"], {})
        duration = f"{ev['duration_ms'] / 1000:.1f}s" if "duration_ms" in ev else ""
        message = redact_text((s["message"] or "").replace("|", "\\|").replace("\n", " "))[:160]
        lines.append(f"| {s['seq']} | {s['step_id']} | {s['type']} | {s['status']} | {duration} | "
                     f"{ev.get('url', '')} | {message} |")
    lines.append("")

    # 现场：最近一次失败的完整证据，加上其后的手动快照 / 人工检查点现场
    full = [e for e in evidence if e.get("full")]
    failures = [e for e in full if e.get("seq") is not None and e.get("status") in ("failed", "declined", "unknown")]
    failure = failures[-1] if failures else None
    later = [e for e in full if e is not failure and (e.get("seq") is None or e.get("status") == "waiting")
             and (not failure or e.get("started_at", "") > failure.get("started_at", ""))]
    latest = later[-1] if later else None
    if not failure and not latest and full:
        latest = full[-1]
    if failure:
        heading = f"失败现场：第 {failure['seq']} 步 `{failure['step_id']}`（{failure.get('name') or ''}，{failure['status']}）"
        lines += _evidence_section(execution_id, failure, heading, with_aria=latest is None)
        step_def = next((s for s in definition.get("steps", []) if s.get("id") == failure.get("step_id")), None)
        if step_def:
            index = definition["steps"].index(step_def)
            around = definition["steps"][max(0, index - 2): index + 3]
            lines += ["### 该步骤及前后步骤的定义（当前定义）", "", "```json",
                      json.dumps(around, ensure_ascii=False, indent=2), "```", ""]
    if latest:
        if latest.get("seq") is None:
            heading = "最新页面现场（手动快照 / 单步试运行之后）"
        else:
            heading = f"页面现场：第 {latest['seq']} 步 `{latest['step_id']}`（{latest.get('name') or ''}，{latest['status']}）"
        lines += _evidence_section(execution_id, latest, heading)
    others = [e["file"] for e in full if e is not failure and e is not latest][-5:]
    if others:
        lines += ["其他完整现场：" + "、".join(f"`{f}`" for f in others), ""]

    lines += [
        "## 继续调试", "",
        "执行处于“调试暂停”时浏览器保持打开，可在 http://127.0.0.1:1023/vnc.html 查看。在项目根目录运行：", "",
        "```bash",
        f"./debug.sh snapshot {execution_id}                     # 重新抓取当前页面结构",
        f"./debug.sh probe {execution_id} '{{\"placeholder\": \"…\", \"frame\": \"iframe[title=…]\"}}'   # 试定位",
        f"./debug.sh check {execution_id} '{{\"any\": [...]}}'      # 试条件",
        f"./debug.sh exec {execution_id} '{{\"type\": \"click\", \"target\": {{…}}}}'   # 在当前页面执行单个步骤",
        f"./debug.sh continue {execution_id} --from <步骤id> --definition - < 新定义.json   # 用新定义从某步继续",
        f"./debug.sh draft-save {ex['workflow_id']} - < 新定义.json   # 把修好的定义保存为编排草稿",
        f"./debug.sh stop {execution_id}                         # 结束调试",
        "```", "",
    ]
    return "\n".join(lines)


def write_report(execution_id: str) -> Path | None:
    try:
        folder = debug_dir(execution_id)
        folder.mkdir(parents=True, exist_ok=True)
        with session() as db:
            row = db.execute("SELECT definition FROM executions WHERE id=?", (execution_id,)).fetchone()
        if row:
            (folder / "definition.json").write_text(
                json.dumps(json.loads(row["definition"]), ensure_ascii=False, indent=2))
        path = folder / "report.md"
        path.write_text(build_report(execution_id))
        return path
    except Exception:
        log.warning("debug report for %s failed", execution_id, exc_info=True)
        return None
