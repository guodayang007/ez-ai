"""Camoufox（基于 Firefox 的反指纹浏览器）+ Playwright 异步 API。

每个账号使用独立的持久化浏览器配置目录（cookie、登录状态互不影响）。
"""
import importlib.util
import json
import logging
import os
import re
import sys
from pathlib import Path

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


class CamoufoxPage:
    def __init__(self, page):
        self._page = page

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

        # 不允许 camoufox 库在找不到浏览器时自动下载（约 1.3GB），只用项目 runtime/camoufox 内已有的安装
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
