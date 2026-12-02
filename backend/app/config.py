import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("EZ_AI_DATA_DIR", BACKEND_DIR / "data"))
DB_PATH = Path(os.getenv("EZ_AI_DB", DATA_DIR / "ez-ai.sqlite3"))
ARTIFACT_DIR = DATA_DIR / "artifacts"
PROFILE_DIR = DATA_DIR / "profiles"

# 浏览器：默认有界面，便于 human_checkpoint 时由用户在浏览器窗口里处理验证码等
HEADLESS = os.getenv("EZ_AI_HEADLESS", "0") == "1"
# Camoufox 浏览器程序：优先用环境变量，其次 backend/vendor/ 下手动解压的版本（取最新），
# 都没有时交给 camoufox 库自己管理的安装（`camoufox fetch`）
def _find_camoufox() -> str | None:
    if os.getenv("EZ_AI_CAMOUFOX_PATH"):
        return os.environ["EZ_AI_CAMOUFOX_PATH"]
    candidates = sorted((BACKEND_DIR / "vendor").glob("camoufox-*/Camoufox.app/Contents/MacOS/camoufox"))
    candidates += sorted((BACKEND_DIR / "vendor").glob("camoufox-*/camoufox-bin"))  # Linux 解压包
    return str(candidates[-1]) if candidates else None


CAMOUFOX_EXECUTABLE = _find_camoufox()

DEFAULT_STEP_TIMEOUT_MS = int(os.getenv("EZ_AI_STEP_TIMEOUT_MS", "60000"))
PAYMENT_RESULT_TIMEOUT_MS = int(os.getenv("EZ_AI_PAYMENT_TIMEOUT_MS", "90000"))
MAX_STEP_RUNS = 200  # 单次执行最多运行的步骤数，防止分支死循环
MAX_CARD_SWITCHES = 2

KEYCHAIN_SERVICE = os.getenv("EZ_AI_KEYCHAIN_SERVICE", "ez-ai")
KEYCHAIN_ACCOUNT = "vault-key"

CORS_ORIGINS = os.getenv("EZ_AI_CORS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
