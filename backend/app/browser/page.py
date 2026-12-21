"""执行器使用的页面接口。

步骤实现只依赖 `BrowserPage` 协议，不直接接触 Playwright，方便测试时替换为假页面。
"""
import asyncio
import time
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from .sessions import SessionSpec


class ElementNotFound(Exception):
    pass


class BrowserPage(Protocol):
    @property
    def url(self) -> str: ...
    async def goto(self, url: str, timeout_ms: int) -> None: ...
    async def click(self, target: dict, timeout_ms: int) -> None: ...
    async def fill(self, target: dict, value: str, timeout_ms: int) -> None: ...
    async def is_visible(self, target: dict) -> bool: ...
    async def has_text(self, text: str) -> bool: ...
    async def screenshot(self, path: str, mask: list[dict]) -> None: ...


class BrowserSession(Protocol):
    page: BrowserPage
    identity: str | None  # 注入 Session 后平台识别出的账号；没有 Session 时为 None
    async def close(self) -> None: ...


class BrowserProvider(Protocol):
    def available(self) -> tuple[bool, str]: ...
    async def open(self, profile_key: str, session: "SessionSpec | None" = None) -> BrowserSession: ...


async def check(page: BrowserPage, cond: dict) -> bool:
    if "not" in cond:
        return not await check(page, cond["not"])
    if "any" in cond:
        for sub in cond["any"]:
            if await check(page, sub):
                return True
        return False
    if "visible" in cond:
        return await page.is_visible(cond["visible"])
    if "text" in cond:
        return await page.has_text(cond["text"])
    if "url_contains" in cond:
        return cond["url_contains"] in page.url
    raise ValueError("未知条件")


async def explain(page: BrowserPage, cond: dict) -> dict:
    """逐项计算条件，返回每个子条件的结果；可见性条件附带定位器匹配情况（页面支持 probe 时）。"""
    node: dict = {"condition": describe_condition(cond)}
    if "not" in cond:
        child = await explain(page, cond["not"])
        node.update(result=not child["result"], children=[child])
    elif "any" in cond:
        children = [await explain(page, sub) for sub in cond["any"]]
        node.update(result=any(c["result"] for c in children), children=children)
    elif "visible" in cond:
        node["result"] = await page.is_visible(cond["visible"])
        probe = getattr(page, "probe", None)
        if probe:
            node["probe"] = await probe(cond["visible"])
    elif "text" in cond:
        node["result"] = await page.has_text(cond["text"])
    else:
        node.update(result=cond.get("url_contains", "") in page.url, url=page.url)
    return node


async def wait_until(page: BrowserPage, cond: dict, timeout_ms: int, interval: float = 0.5) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000
    while True:
        if await check(page, cond):
            return True
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(interval)


def describe_target(target: dict) -> str:
    for key in ("role", "label", "placeholder", "text", "css"):
        if key in target:
            extra = f" “{target['name']}”" if key == "role" and target.get("name") else ""
            frame = f"（frame {target['frame']}）" if target.get("frame") else ""
            return f"{key}: {target[key]}{extra}{frame}"
    return str(target)


def describe_condition(cond: dict) -> str:
    if "not" in cond:
        return "非（" + describe_condition(cond["not"]) + "）"
    if "any" in cond:
        return "任一（" + "；".join(describe_condition(c) for c in cond["any"]) + "）"
    if "visible" in cond:
        return "元素可见 " + describe_target(cond["visible"])
    if "text" in cond:
        return f"页面包含“{cond['text']}”"
    return f"网址包含“{cond.get('url_contains', '')}”"
