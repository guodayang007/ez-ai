"""敏感资料加密：Fernet 对称加密，密钥保存在 macOS 钥匙串。

非 macOS 或测试环境可通过环境变量 EZ_AI_VAULT_KEY 直接提供密钥。
"""
import json
import os
import subprocess
from functools import lru_cache

from cryptography.fernet import Fernet

from .. import config


class VaultError(RuntimeError):
    pass


def _keychain_read() -> str | None:
    result = subprocess.run(
        ["security", "find-generic-password", "-s", config.KEYCHAIN_SERVICE, "-a", config.KEYCHAIN_ACCOUNT, "-w"],
        capture_output=True, text=True,
    )
    return result.stdout.strip() if result.returncode == 0 and result.stdout.strip() else None


def _keychain_write(key: str) -> None:
    result = subprocess.run(
        ["security", "add-generic-password", "-s", config.KEYCHAIN_SERVICE, "-a", config.KEYCHAIN_ACCOUNT,
         "-w", key, "-U"],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise VaultError("无法写入钥匙串：" + result.stderr.strip())


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    key = os.getenv("EZ_AI_VAULT_KEY")
    if not key:
        try:
            key = _keychain_read()
            if not key:
                key = Fernet.generate_key().decode()
                _keychain_write(key)
        except FileNotFoundError as exc:  # 没有 security 命令（非 macOS）
            raise VaultError("未找到钥匙串，请设置 EZ_AI_VAULT_KEY") from exc
    return Fernet(key.encode())


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    return _fernet().decrypt(token.encode()).decode()


def encrypt_json(data: dict) -> str:
    return encrypt(json.dumps(data, ensure_ascii=False))


def decrypt_json(token: str) -> dict:
    return json.loads(decrypt(token))
