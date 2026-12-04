"""启动后端：`uv run python -m app`（端口固定在 1020–1025 范围内，默认 1020）。"""
import sys

import uvicorn

from . import config


def main() -> None:
    reload = "--no-reload" not in sys.argv[1:]
    uvicorn.run("app.main:app", host=config.API_HOST, port=config.API_PORT, reload=reload,
                reload_dirs=[str(config.BACKEND_DIR / "app")] if reload else None)


if __name__ == "__main__":
    main()
