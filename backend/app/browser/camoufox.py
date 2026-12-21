"""Camoufox（基于 Firefox 的反指纹浏览器）+ Playwright 异步 API。

每个账号使用独立的持久化浏览器配置目录（cookie、登录状态互不影响）。
"""
import importlib.util
import json
import logging
import os
import re
import sys
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

from .. import config
from .page import ElementNotFound
from .sessions import SessionInvalid, SessionSpec

log = logging.getLogger(__name__)
FINGERPRINT_FILE = "ez-ai-fingerprint.json"


def _host_os() -> str:
    if sys.platform == "darwin":
        return "macos"
    return "windows" if sys.platform.startswith("win") else "linux"


def _profile_fingerprint(profile: Path) -> dict:
    """每个账号配置固定一套指纹：首次生成后保存在配置目录，之后每次启动复用。

    同一个登录状态每次换一套设备指纹，比固定指纹更容易触发风控。指纹按本机系统生成，
    这样 Camoufox 不必对 canvas/WebGL 加噪声（加噪声本身就是可识别的特征）。
    """
    path = profile / FINGERPRINT_FILE
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        pass
    from camoufox.fingerprints import generate_fingerprint

    fingerprint = generate_fingerprint(os=_host_os())
    path.write_text(json.dumps(fingerprint, ensure_ascii=False, default=str))
    log.info("generated fingerprint for profile %s", profile.name)
    return fingerprint


def _locator(page, target: dict):
    # 选择器匹配多个 iframe 时取第一个（结账页常有多个 Stripe iframe）
    scope = page.frame_locator(target["frame"]).first if target.get("frame") else page
    if "role" in target:
        if target.get("name"):
            return scope.get_by_role(target["role"], name=target["name"])
        return scope.get_by_role(target["role"])
    if "label" in target:
        return scope.get_by_label(target["label"])
    if "placeholder" in target:
        return scope.get_by_placeholder(target["placeholder"])
    if "text" in target:
        return scope.get_by_text(target["text"])
    return scope.locator(target["css"])


def _bundle_version(executable: str) -> str:
    """从 application.ini 读取浏览器版本，读不到时返回空字符串。"""
    exe = Path(executable)
    ini = (exe.parent.parent / "Resources" if exe.parent.name == "MacOS" else exe.parent) / "application.ini"
    try:
        for line in ini.read_text().splitlines():
            if line.startswith("Version="):
                return line.split("=", 1)[1]
    except OSError:
        pass
    return ""


def _short_url(url: str) -> str:
    """去掉查询串与片段（可能带令牌），只保留来源和路径。"""
    try:
        parts = urlsplit(url)
    except ValueError:
        return url[:200]
    if parts.scheme in ("http", "https"):
        return f"{parts.scheme}://{parts.netloc}{parts.path}"[:200]
    return url[:60]


class CamoufoxPage:
    SNAPSHOT_TIMEOUT_MS = 8000

    def __init__(self, page):
        self._page = page
        # 浏览器侧信号（控制台报错、失败请求），调试证据按时间截取
        self._events: deque[dict] = deque(maxlen=300)
        page.on("console", self._on_console)
        page.on("pageerror", lambda err: self._event("pageerror", str(err)))
        page.on("requestfailed", lambda req: self._event(
            "requestfailed", f"{req.method} {_short_url(req.url)} {req.failure or ''}".strip()))
        page.on("response", self._on_response)
        page.on("framenavigated", lambda frame: frame == page.main_frame and self._event(
            "navigated", _short_url(frame.url)))

    def _event(self, kind: str, text: str) -> None:
        self._events.append({"t": time.time(), "kind": kind, "text": text[:400]})

    def _on_console(self, msg) -> None:
        if msg.type in ("error", "warning"):
            self._event(f"console.{msg.type}", msg.text)

    def _on_response(self, response) -> None:
        if response.status >= 400:
            self._event("http", f"{response.status} {response.request.method} {_short_url(response.url)}")

    def events_since(self, since: float) -> list[dict]:
        return [e for e in self._events if e["t"] >= since]

    async def title(self) -> str:
        try:
            return await self._page.title()
        except Exception:
            return ""

    async def snapshot(self) -> dict:
        """页面结构快照：ARIA 树（iframe 内容内联，ref 以 f<n> 开头）与 iframe 清单。"""
        data: dict = {"url": self._page.url, "title": await self.title()}
        try:
            data["aria"] = await self._page.aria_snapshot(mode="ai", timeout=self.SNAPSHOT_TIMEOUT_MS)
        except Exception as exc:
            data["aria_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
        frames = []
        for index, frame in enumerate(self._page.frames):
            if frame == self._page.main_frame:
                continue
            info = {"index": index, "url": _short_url(frame.url), "name": frame.name or None,
                    "parent": self._page.frames.index(frame.parent_frame) if frame.parent_frame in self._page.frames else None}
            try:
                element = await frame.frame_element()
                for attr in ("title", "id", "name"):
                    value = await element.get_attribute(attr)
                    if value:
                        info[attr] = value
                info["visible"] = await element.is_visible()
            except Exception:
                info["visible"] = None
            frames.append(info)
        data["frames"] = frames
        return data

    async def suggest(self, ref: str, role: str | None = None, name: str | None = None) -> dict:
        """按 ARIA 快照里的 ref 找到元素，给出几种候选定位（附带每种定位在当前页面上的匹配情况）。"""
        handle = await self._page.locator(f"aria-ref={ref}").element_handle(timeout=3000)
        frame = await handle.owner_frame()
        frame_selector = None
        if frame and frame != self._page.main_frame:
            if frame.parent_frame and frame.parent_frame != self._page.main_frame:
                return {"error": "元素在多层嵌套的 iframe 里，暂不支持定位", "candidates": []}
            element = await frame.frame_element()
            for attr in ("title", "name", "id"):
                value = await element.get_attribute(attr)
                if value:
                    frame_selector = f"iframe#{value}" if attr == "id" and re.fullmatch(r"[A-Za-z][\w-]*", value) \
                        else f'iframe[{attr}="{value}"]'
                    break
            if not frame_selector:
                src = _short_url(await element.get_attribute("src") or "")
                frame_selector = f'iframe[src*="{src.split("://", 1)[-1]}"]' if src else "iframe"
        info = await handle.evaluate("""e => ({
            tag: e.tagName.toLowerCase(), id: e.id || null, nameAttr: e.getAttribute('name'),
            testid: e.getAttribute('data-testid'), aria: e.getAttribute('aria-label'),
            placeholder: e.getAttribute('placeholder'),
            label: (e.labels && e.labels[0] && e.labels[0].innerText.trim()) || null,
            text: (e.innerText || '').trim().slice(0, 60) || null})""")
        candidates: list[dict] = []
        if role:
            candidates.append({"role": role, **({"name": name} if name else {})})
        if info.get("label") or info.get("aria"):
            candidates.append({"label": info.get("label") or info["aria"]})
        if info.get("placeholder"):
            candidates.append({"placeholder": info["placeholder"]})
        if info.get("text") and info["tag"] not in ("input", "textarea", "select") and "\n" not in info["text"]:
            candidates.append({"text": info["text"]})
        if info.get("testid"):
            candidates.append({"css": f'[data-testid="{info["testid"]}"]'})
        if info.get("id") and re.fullmatch(r"[A-Za-z][\w-]*", info["id"]):
            candidates.append({"css": f"#{info['id']}"})
        if info.get("nameAttr"):
            candidates.append({"css": f'{info["tag"]}[name="{info["nameAttr"]}"]'})
        results = []
        for target in candidates:
            if frame_selector:
                target = {**target, "frame": frame_selector}
            results.append({"target": target, "probe": await self.probe(target)})
        # 唯一且可见的排在前面
        results.sort(key=lambda r: (r["probe"].get("count") != 1, not r["probe"].get("visible")))
        return {"element": {k: v for k, v in info.items() if v}, "frame": frame_selector, "candidates": results}

    async def highlight(self, target: dict) -> None:
        """在页面上高亮元素（观察模式用），找不到元素时忽略。"""
        try:
            await _locator(self._page, target).first.highlight()
        except Exception:
            pass

    async def probe(self, target: dict) -> dict:
        """定位器在当前页面上的匹配情况：数量、可见数量与前几个元素的摘要。"""
        result: dict = {}
        try:
            if target.get("frame"):
                result["frames_matched"] = await self._page.locator(target["frame"]).count()
                if not result["frames_matched"]:
                    return {**result, "count": 0, "visible": 0, "samples": []}
            locator = _locator(self._page, target)
            count = await locator.count()
            samples, visible = [], 0
            for i in range(min(count, 20)):
                item = locator.nth(i)
                shown = await item.is_visible()
                visible += shown
                if len(samples) < 5:
                    sample = {"visible": shown}
                    try:
                        sample.update(await item.evaluate(
                            """e => ({tag: e.tagName.toLowerCase(), role: e.getAttribute('role') || undefined,
                                      text: (e.innerText || e.getAttribute('aria-label') || e.getAttribute('placeholder')
                                             || '').trim().slice(0, 80) || undefined,
                                      disabled: e.disabled || e.getAttribute('aria-disabled') === 'true' || undefined})""",
                            timeout=1000))
                    except Exception:
                        pass
                    samples.append(sample)
            return {**result, "count": count, "visible": visible, "samples": samples}
        except Exception as exc:
            return {**result, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}

    @property
    def url(self) -> str:
        return self._page.url

    async def goto(self, url: str, timeout_ms: int) -> None:
        await self._page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")

    async def _first_visible(self, target: dict, timeout_ms: int):
        from playwright.async_api import TimeoutError as PlaywrightTimeout

        locator = _locator(self._page, target).first
        try:
            await locator.wait_for(state="visible", timeout=timeout_ms)
        except PlaywrightTimeout as exc:
            raise ElementNotFound("页面元素未出现") from exc
        return locator

    async def click(self, target: dict, timeout_ms: int) -> None:
        locator = await self._first_visible(target, timeout_ms)
        await locator.click(timeout=timeout_ms)

    async def fill(self, target: dict, value: str, timeout_ms: int) -> None:
        locator = await self._first_visible(target, timeout_ms)
        await locator.fill(value, timeout=timeout_ms)

    async def is_visible(self, target: dict) -> bool:
        try:
            return await _locator(self._page, target).first.is_visible()
        except Exception:
            return False

    async def has_text(self, text: str) -> bool:
        try:
            # 只看可见元素：<title>、隐藏模板等不可见节点也会匹配文字
            locator = self._page.get_by_text(re.compile(re.escape(text), re.I)).filter(visible=True)
            return await locator.count() > 0
        except Exception:
            return False

    async def screenshot(self, path: str, mask: list[dict]) -> None:
        # iframe 内的元素整块遮罩所在的 iframe：Camoufox 下 Playwright 跨 frame 遮罩在部分窗口尺寸会直接失败，
        # 而托管支付框（卡号/CVC）本身就应该整块隐藏
        locators, frames = [], set()
        for target in mask:
            if target.get("frame"):
                if target["frame"] not in frames:
                    frames.add(target["frame"])
                    locators.append(self._page.locator(target["frame"]))
            else:
                locators.append(_locator(self._page, target))
        await self._page.screenshot(path=path, full_page=False, mask=locators, mask_color="#1b2b24")


class CamoufoxSession:
    def __init__(self, manager, context):
        self._manager = manager
        self._context = context
        self.page = None
        self.identity: str | None = None

    async def start(self, session: SessionSpec | None = None):
        pages = self._context.pages
        raw = pages[0] if pages else await self._context.new_page()
        self.page = CamoufoxPage(raw)
        if session:
            await self._apply_session(raw, session)
        return self

    async def _apply_session(self, raw, session: SessionSpec) -> None:
        """清掉配置里残留的旧登录，写入本次 Session，并在页面内确认登录有效。"""
        for domain in session.clear_domains:
            await self._context.clear_cookies(domain=domain)
        if session.cookies:
            await self._context.add_cookies(session.cookies)
        if session.route_url and session.route_json is not None:
            body = json.dumps(session.route_json)

            async def fulfill(route):
                await route.fulfill(status=200, content_type="application/json; charset=utf-8", body=body)

            await self._context.route(session.route_url, fulfill)
        self.identity = session.identity
        if session.origin and session.verify_path:
            await raw.goto(session.origin, timeout=config.DEFAULT_STEP_TIMEOUT_MS, wait_until="domcontentloaded")
            try:
                data = await raw.evaluate(
                    "path => fetch(path, {credentials: 'include'}).then(r => r.ok ? r.json() : null)"
                    ".catch(() => null)", session.verify_path)
            except Exception:
                data = None
            identity = session.identity_from_verify(data)
            if not identity:
                raise SessionInvalid("Session 无效或已过期，平台未识别为已登录")
            self.identity = identity

    async def close(self) -> None:
        await self._manager.__aexit__(None, None, None)


class CamoufoxProvider:
    def available(self) -> tuple[bool, str]:
        if importlib.util.find_spec("camoufox") is None:
            return False, "未安装 camoufox（uv sync --extra browser）"
        mode = "无界面模式" if config.HEADLESS else "有界面模式"
        if config.CAMOUFOX_EXECUTABLE:
            if not Path(config.CAMOUFOX_EXECUTABLE).is_file():
                return False, f"找不到 Camoufox 程序：{config.CAMOUFOX_EXECUTABLE}"
            return True, f"Camoufox {_bundle_version(config.CAMOUFOX_EXECUTABLE)} · {mode}"
        try:
            from camoufox.pkgman import camoufox_path, launch_path

            executable = launch_path(camoufox_path(download_if_missing=False))
        except Exception:
            return False, f"未找到 Camoufox 浏览器（{config.CAMOUFOX_DIR}），运行 ./setup.sh 安装"
        return True, f"Camoufox {_bundle_version(executable)} · {mode}"

    async def open(self, profile_key: str, session: SessionSpec | None = None) -> CamoufoxSession:
        from camoufox.async_api import AsyncCamoufox

        # 不允许 camoufox 库在找不到浏览器时自动下载（约 1.3GB），只用 EZ_AI_CAMOUFOX_DIR 内已有的安装
        ok, reason = self.available()
        if not ok:
            raise RuntimeError(reason)
        profile =Path(config.PROFILE_DIR) / re.sub(r"[^A-Za-z0-9_-]", "_", profile_key)
        profile.mkdir(parents=True, exist_ok=True)
        options = {"executable_path": config.CAMOUFOX_EXECUTABLE} if config.CAMOUFOX_EXECUTABLE else {}
        # 浏览器进程的用户目录指向项目内：Firefox 内核启动时会在用户目录下建本地数据目录
        # （macOS ~/Library/Caches|Application Support/camoufox、Linux ~/.camoufox）。
        # macOS 的系统框架不看 HOME，需同时设置 CFFIXED_USER_HOME
        home = config.BROWSER_HOME
        home.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "HOME": str(home), "CFFIXED_USER_HOME": str(home)}
        manager = AsyncCamoufox(headless=config.HEADLESS, persistent_context=True, user_data_dir=str(profile),
                                fingerprint=_profile_fingerprint(profile), i_know_what_im_doing=True, env=env,
                                **options)
        context = await manager.__aenter__()
        browser = CamoufoxSession(manager, context)
        try:
            return await browser.start(session)
        except BaseException:
            await browser.close()
            raise
