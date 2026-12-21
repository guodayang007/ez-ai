import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("EZ_AI_DATA_DIR", BACKEND_DIR / "data"))
DB_PATH = Path(os.getenv("EZ_AI_DB", DATA_DIR / "ez-ai.sqlite3"))
ARTIFACT_DIR = DATA_DIR / "artifacts"
PROFILE_DIR = DATA_DIR / "profiles"

# 浏览器：默认有界面，便于 human_checkpoint 时由用户在浏览器窗口里处理验证码等
HEADLESS = os.getenv("EZ_AI_HEADLESS", "0") == "1"
PROJECT_ROOT = BACKEND_DIR.parent
# Camoufox 浏览器程序与 geoip 数据放在项目内（runtime/camoufox），不使用本机 ~/Library/Caches/camoufox；
# app.browser 在导入 camoufox 库之前把它的缓存目录重定向到这里。`EZ_AI_CAMOUFOX_PATH` 可直接指定浏览器程序。
CAMOUFOX_DIR = Path(os.getenv("EZ_AI_CAMOUFOX_DIR", PROJECT_ROOT / "runtime" / "camoufox"))
CAMOUFOX_EXECUTABLE = os.getenv("EZ_AI_CAMOUFOX_PATH") or None
# 浏览器进程使用的 HOME（隔离 Firefox 在用户目录下创建的本地数据）
BROWSER_HOME = Path(os.getenv("EZ_AI_BROWSER_HOME", PROJECT_ROOT / "runtime" / "browser-home"))

DEFAULT_STEP_TIMEOUT_MS = int(os.getenv("EZ_AI_STEP_TIMEOUT_MS", "60000"))
PAYMENT_RESULT_TIMEOUT_MS = int(os.getenv("EZ_AI_PAYMENT_TIMEOUT_MS", "90000"))
MAX_STEP_RUNS = 200  # 单次执行最多运行的步骤数，防止分支死循环
MAX_CARD_SWITCHES = 2

KEYCHAIN_SERVICE = os.getenv("EZ_AI_KEYCHAIN_SERVICE", "ez-ai")
KEYCHAIN_ACCOUNT = "vault-key"

# 本项目所有服务只允许使用 1020–1025 端口：后端 1020，前端开发 1021，前端预览 1022
PORT_RANGE = range(1020, 1026)


def _port(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value not in PORT_RANGE:
        raise ValueError(f"{name}={value} 超出允许的端口范围 1020–1025")
    return value


# macOS 上普通用户不能把 1024 以下端口绑定到 127.0.0.1，只能监听全部地址；
# 非本机请求由 main.LocalOnlyMiddleware 拒绝（前端开发服务器同样只放行本机）
API_HOST = os.getenv("EZ_AI_HOST", "0.0.0.0")
API_PORT = _port("EZ_AI_PORT", 1020)
FRONTEND_PORT = _port("EZ_AI_FRONTEND_PORT", 1021)
PREVIEW_PORT = _port("EZ_AI_PREVIEW_PORT", 1022)

CORS_ORIGINS = os.getenv(
    "EZ_AI_CORS",
    ",".join(f"http://{h}:{p}" for p in (FRONTEND_PORT, PREVIEW_PORT) for h in ("localhost", "127.0.0.1", "[::1]")),
).split(",")
