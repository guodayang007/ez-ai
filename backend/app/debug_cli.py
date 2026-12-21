"""调试命令行：在终端（或让 AI）操作暂停中的执行。通过本机后端接口工作，以管理员身份调用。

在项目根目录用 `./debug.sh <命令>` 运行（它在后端容器里执行本模块）。执行 ID 省略时取最近一次执行
（优先选暂停中的）。JSON 参数直接写在命令行里，文件参数写 `-` 表示从标准输入读。

    list                                   最近的执行
    report   [ID]                          调试报告（Markdown）
    state    [ID]                          浏览器是否保持打开、暂停在哪一步
    snapshot [ID]                          重新抓取当前页面结构（ARIA 快照 + iframe 清单）
    probe    [ID] '<target JSON>'          试定位：匹配数量、可见数量、样例
    check    [ID] '<condition JSON>'       试条件：逐项结果
    exec     [ID] '<step JSON>'            在当前页面执行单个步骤（不写入时间线）
    continue [ID] [--from 步骤] [--definition 文件|-] [--break a,b|*|none]
                                           继续：默认重试暂停的那一步；可换新定义、从任意步骤开始
    stop     [ID]                          结束调试（取消执行）
    definition [ID]                        当前执行使用的编排定义（JSON）
    draft      WORKFLOW_ID                 编排草稿定义（JSON）
    draft-save WORKFLOW_ID 文件|-           保存编排草稿定义
    simulate   WORKFLOW_ID [--inputs 文件|-] [--break a,b|*]  以调试模式模拟运行草稿
"""
import json
import sys
import urllib.error
import urllib.request

from . import config

BASE = f"http://127.0.0.1:{config.API_PORT}/api"
HEADERS = {"X-User-Id": "admin", "Content-Type": "application/json"}


class CliError(Exception):
    pass


def call(method: str, path: str, body=None, raw: bool = False):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=120) as res:
            text = res.read().decode()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()
        try:
            detail = json.loads(detail).get("detail", detail)
        except ValueError:
            pass
        raise CliError(f"HTTP {exc.code}：{json.dumps(detail, ensure_ascii=False, indent=1) if not isinstance(detail, str) else detail}") from exc
    except urllib.error.URLError as exc:
        raise CliError(f"连不上后端 {BASE}（{exc.reason}），先运行 ./restart.sh") from exc
    return text if raw else (json.loads(text) if text else None)


def read_json(source: str):
    text = sys.stdin.read() if source == "-" else open(source, encoding="utf-8").read()  # noqa: SIM115
    try:
        return json.loads(text)
    except ValueError as exc:
        raise CliError(f"不是有效的 JSON：{exc}") from exc


def parse_json_arg(text: str):
    try:
        return json.loads(text)
    except ValueError as exc:
        raise CliError(f"参数不是有效的 JSON：{exc}") from exc


def latest_id() -> str:
    rows = call("GET", "/executions")
    if not rows:
        raise CliError("还没有任何执行")
    paused = [r for r in rows if r["status"] == "waiting_for_user"]
    return (paused or rows)[0]["id"]


def split_id(args: list[str]) -> tuple[str, list[str]]:
    """第一个参数不是 JSON / 选项时视为执行 ID。"""
    if args and not args[0].startswith(("{", "[", "-")):
        return args[0], args[1:]
    return latest_id(), args


def options(args: list[str], names: set[str]) -> dict[str, str]:
    found, i = {}, 0
    while i < len(args):
        name = args[i]
        if name not in names or i + 1 >= len(args):
            raise CliError(f"无法识别的参数：{name}（可用 {', '.join(sorted(names))}）")
        found[name] = args[i + 1]
        i += 2
    return found


def breakpoints(value: str | None) -> list[str] | None:
    if value is None:
        return None
    return [] if value == "none" else [v.strip() for v in value.split(",") if v.strip()]


def show(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def print_snapshot(data: dict) -> None:
    print(f"网址：{data.get('url')}\n标题：{data.get('title')}")
    print("\niframe：")
    for f in data.get("frames") or []:
        attrs = " ".join(f"{k}={f[k]!r}" for k in ("title", "name", "id") if f.get(k))
        print(f"  #{f['index']} {'可见' if f.get('visible') else '隐藏'} {attrs or '(无属性)'} {f.get('url', '')}")
    for e in (data.get("events") or [])[-15:]:
        print(f"  [{e['kind']}] {e['text']}")
    if data.get("aria"):
        print("\n页面结构：\n" + data["aria"])
    elif data.get("aria_error"):
        print(f"\n页面结构抓取失败：{data['aria_error']}")
    print(f"\n已保存：backend/data/artifacts/…/debug/{data.get('aria_file', '')}")


def main(argv: list[str]) -> None:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    command, args = argv[0], argv[1:]
    if command == "list":
        for r in call("GET", "/executions")[:15]:
            flag = " [调试]" if r.get("debug") else ""
            print(f"{r['id']}  {r['code']}  {r['status']:<16} {r['mode']}{flag}  {r['workflow_name']}"
                  + (f"  ← {r['error'][:60]}" if r.get("error") else ""))
    elif command == "report":
        execution_id, _ = split_id(args)
        print(call("GET", f"/executions/{execution_id}/debug/report", raw=True))
    elif command == "state":
        execution_id, _ = split_id(args)
        show(call("GET", f"/executions/{execution_id}/debug/state"))
    elif command == "snapshot":
        execution_id, _ = split_id(args)
        print_snapshot(call("POST", f"/executions/{execution_id}/debug/snapshot", {}))
    elif command in ("probe", "check"):
        execution_id, rest = split_id(args)
        if len(rest) != 1:
            raise CliError(f"用法：{command} [ID] '<JSON>'")
        key = "target" if command == "probe" else "condition"
        show(call("POST", f"/executions/{execution_id}/debug/probe", {key: parse_json_arg(rest[0])}))
    elif command == "exec":
        execution_id, rest = split_id(args)
        if len(rest) != 1:
            raise CliError("用法：exec [ID] '<step JSON>'")
        result = call("POST", f"/executions/{execution_id}/debug/exec", {"step": parse_json_arg(rest[0])})
        evidence = result.pop("evidence", {})
        show(result)
        print(f"执行后的页面现场：./debug.sh report {execution_id}（或 {evidence.get('aria_file', '')}）")
    elif command == "continue":
        execution_id, rest = split_id(args)
        opts = options(rest, {"--from", "--definition", "--break"})
        body = {"from_step": opts.get("--from"), "breakpoints": breakpoints(opts.get("--break"))}
        if "--definition" in opts:
            body["definition"] = read_json(opts["--definition"])
        r = call("POST", f"/executions/{execution_id}/debug/continue", body)
        print(f"已继续：{r['status']}（之后用 ./debug.sh report {execution_id} 查看结果）")
    elif command == "stop":
        execution_id, _ = split_id(args)
        print(call("POST", f"/executions/{execution_id}/cancel", {})["status"])
    elif command == "definition":
        execution_id, _ = split_id(args)
        show(call("GET", f"/executions/{execution_id}/debug/definition"))
    elif command == "draft":
        if len(args) != 1:
            raise CliError("用法：draft WORKFLOW_ID")
        show(call("GET", f"/workflows/{args[0]}")["definition"])
    elif command == "draft-save":
        if len(args) != 2:
            raise CliError("用法：draft-save WORKFLOW_ID 文件|-")
        workflow = call("GET", f"/workflows/{args[0]}")
        definition = read_json(args[1])
        call("PUT", f"/workflows/{args[0]}", {
            "name": workflow["name"], "description": workflow.get("description") or "",
            "platform": workflow["platform"], "price": workflow["draft_price"], "definition": definition})
        print(f"已保存草稿：{workflow['name']}")
    elif command == "simulate":
        if not args:
            raise CliError("用法：simulate WORKFLOW_ID [--inputs 文件|-] [--break a,b]")
        opts = options(args[1:], {"--inputs", "--break"})
        body = {"inputs": read_json(opts["--inputs"]) if "--inputs" in opts else {}, "debug": True,
                "breakpoints": breakpoints(opts.get("--break")) or []}
        r = call("POST", f"/workflows/{args[0]}/simulate", body)
        print(f"已开始调试运行：{r['id']}（{r['code']}）")
    else:
        raise CliError(f"未知命令 {command}，运行 ./debug.sh help 查看用法")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except CliError as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
