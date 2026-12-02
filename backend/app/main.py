import json
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .api import executions, system, vault, workflows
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
    for module in (system, workflows, executions, vault):
        app.include_router(module.router)
    return app


app = create_app()
