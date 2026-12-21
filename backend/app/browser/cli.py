"""隔离的 camoufox 命令行（fetch / list / remove / path …），浏览器装到 EZ_AI_CAMOUFOX_DIR。

    uv run python -m app.browser.cli fetch
"""
from .. import config  # noqa: F401  导入 app.browser 即完成缓存目录重定向

if __name__ == "__main__":
    from camoufox.__main__ import cli

    cli()
