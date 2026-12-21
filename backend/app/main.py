import ipaddress
import json
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .api import debug, executions, system, vault, workflows
from .browser.camoufox import CamoufoxProvider
from .execution.runner import Executor
from .platforms.templates import TEMPLATES
from .storage.db import initialize, now, transaction

logging.basicConfig(level=logging.INFO)


def seed_templates() -> None:
    """导入平台模板草稿：按名称补上还不存在的模板（已有编排不会被覆盖）。"""
    with transaction() as db:
        for template in TEMPLATES:
            if db.execute("SELECT 1 FROM workflows WHERE name=?", (template["name"],)).fetchone():
                continue
            db.execute(
                """INSERT INTO workflows(id, name, description, platform, draft_definition, draft_price,
                   created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)""",
                (str(uuid.uuid4()), template["name"], template["description"], template["platform"],
                 json.dumps(template["definition"], ensure_ascii=False), template["price"], now(), now()))


def _is_loopback(host: str | None) -> bool:
    try:
        address = ipaddress.ip_address((host or "").split("%")[0])
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)  # ::ffff:127.0.0.1
    return (mapped or address).is_loopback


class LocalOnlyMiddleware:
    """只接受本机请求。

    1020–1025 是特权端口，macOS 普通用户只能在 0.0.0.0 上监听它们，服务因此对局域网可见；
    这里拒绝所有非回环地址的请求，效果等同只监听 127.0.0.1。
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket") and not _is_loopback((scope.get("client") or (None,))[0]):
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            body = json.dumps({"detail": "只允许本机访问"}, ensure_ascii=False).encode()
            await send({"type": "http.response.start", "status": 403,
                        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)


def create_app(provider=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        initialize()
        seed_templates()
        app.state.executor = Executor(provider or CamoufoxProvider())
        await app.state.executor.start()
        yield
        await app.state.executor.stop()

    app = FastAPI(title="ez-ai 浏览器支付编排", version="0.2.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])
    if config.LOCAL_ONLY:
        app.add_middleware(LocalOnlyMiddleware)  # 最外层：先于 CORS 与路由
    for module in (system, workflows, executions, vault, debug):
        app.include_router(module.router)
    return app


app = create_app()
