"""把执行前传入的平台 Session 转成浏览器可用的登录状态（cookie / 拦截接口），从而跳过登录。

编排用 `session_type` 声明格式，触发时在 `inputs.session` 里传入原文。原文只在内存和加密字段里出现，
不写入执行记录、日志或接口返回。

ChatGPT（`session_type: "chatgpt"`）接受以下任一种：
- `https://chatgpt.com/api/auth/session` 返回的整段 JSON：含 `sessionToken` 时写入登录 cookie；
  只有 `accessToken` 时拦截页面的 `/api/auth/session` 请求，直接返回这段 JSON
- `__Secure-next-auth.session-token` 的值（JWE，5 段）
- `accessToken`（JWT，3 段）
- 浏览器导出的 cookie 数组（Cookie-Editor 等插件的 JSON），或 `name=value; name2=value2` 形式的 Cookie 头

通用 cookie（`session_type: "cookies"`）：浏览器导出的 cookie 数组，每项需带 domain。
"""
import base64
import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

CHATGPT_ORIGIN = "https://chatgpt.com"
CHATGPT_SESSION_COOKIE = "__Secure-next-auth.session-token"
# next-auth 把超长 cookie 拆成 .0/.1…，每块上限 4096 减去属性开销
CHATGPT_COOKIE_CHUNK = 3933


class SessionError(ValueError):
    """传入的 Session 无法识别（触发时返回 422）。"""


class SessionInvalid(Exception):
    """Session 格式正确，但平台不认（过期/被登出）。"""


@dataclass
class SessionSpec:
    session_type: str
    cookies: list[dict] = field(default_factory=list)
    # 拦截 `route_url` 请求并返回该 JSON（只有 accessToken 时用）
    route_url: str | None = None
    route_json: dict | None = None
    # 打开浏览器后先访问 origin，再在页面内请求 verify_path 确认登录有效、拿到账号身份
    origin: str | None = None
    verify_path: str | None = None
    clear_domains: list[str] = field(default_factory=list)
    identity: str | None = None   # 平台账号标识（用作浏览器配置与防重复付款的键）
    fingerprint: str = ""         # 原文摘要，仅用于无身份时区分浏览器配置

    def identity_from_verify(self, data: Any) -> str | None:
        """校验接口的返回 → 账号标识；返回 None 表示未登录。"""
        if self.session_type == "chatgpt":
            if not isinstance(data, dict) or not data.get("accessToken"):
                return None
            user = data.get("user") or {}
            return _chatgpt_identity(user.get("id"), user.get("email")) or self.identity
        return self.identity


def _loads(raw: Any) -> Any:
    if isinstance(raw, str):
        text = raw.strip()
        if text[:1] in "{[":
            try:
                return json.loads(text)
            except ValueError as exc:
                raise SessionError("Session 不是有效的 JSON") from exc
        return text
    return raw


def _jwt_claims(token: str) -> dict:
    try:
        payload = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError) as exc:
        raise SessionError("accessToken 无法解析") from exc


def _chatgpt_identity(user_id: Any, email: Any = None) -> str | None:
    if user_id:
        return f"chatgpt:{user_id}"
    if email:
        return f"chatgpt:{str(email).lower()}"
    return None


def _cookie(name: str, value: str, domain: str, http_only: bool = True) -> dict:
    return {"name": name, "value": value, "domain": domain, "path": "/", "secure": True,
            "httpOnly": http_only, "sameSite": "Lax"}


def _normalize_exported(items: list, default_domain: str | None) -> list[dict]:
    """浏览器插件导出的 cookie → Playwright add_cookies 格式。"""
    cookies = []
    same_site = {"lax": "Lax", "strict": "Strict", "none": "None", "no_restriction": "None"}
    for item in items:
        if not isinstance(item, dict) or not item.get("name") or "value" not in item:
            raise SessionError("cookie 数组的每一项需要 name 与 value")
        domain = item.get("domain") or default_domain
        if not domain:
            raise SessionError(f"cookie {item['name']} 缺少 domain")
        cookie = {"name": str(item["name"]), "value": str(item["value"]), "domain": domain,
                  "path": item.get("path") or "/", "secure": bool(item.get("secure", True)),
                  "httpOnly": bool(item.get("httpOnly", False)),
                  "sameSite": same_site.get(str(item.get("sameSite", "lax")).lower(), "Lax")}
        expires = item.get("expires", item.get("expirationDate"))
        if isinstance(expires, int | float) and expires > 0:
            cookie["expires"] = float(expires)
        cookies.append(cookie)
    if not cookies:
        raise SessionError("cookie 数组为空")
    return cookies


def _session_token_cookies(token: str) -> list[dict]:
    if len(token) <= CHATGPT_COOKIE_CHUNK:
        return [_cookie(CHATGPT_SESSION_COOKIE, token, ".chatgpt.com")]
    chunks = [token[i:i + CHATGPT_COOKIE_CHUNK] for i in range(0, len(token), CHATGPT_COOKIE_CHUNK)]
    return [_cookie(f"{CHATGPT_SESSION_COOKIE}.{i}", chunk, ".chatgpt.com") for i, chunk in enumerate(chunks)]


def _parse_chatgpt(raw: Any) -> SessionSpec:
    data = _loads(raw)
    spec = SessionSpec("chatgpt", origin=CHATGPT_ORIGIN, verify_path="/api/auth/session",
                       clear_domains=["chatgpt.com", ".chatgpt.com"])

    if isinstance(data, dict):
        user = data.get("user") or {}
        spec.identity = _chatgpt_identity(user.get("id"), user.get("email"))
        if isinstance(data.get("sessionToken"), str) and data["sessionToken"]:
            spec.cookies = _session_token_cookies(data["sessionToken"])
        elif isinstance(data.get("accessToken"), str) and data["accessToken"]:
            return _access_token_spec(spec, data["accessToken"], data)
        else:
            raise SessionError("Session JSON 中没有 sessionToken 或 accessToken")
    elif isinstance(data, list):
        cookies = _normalize_exported(data, ".chatgpt.com")
        if not any(c["name"].startswith(CHATGPT_SESSION_COOKIE) for c in cookies):
            raise SessionError(f"cookie 中没有 {CHATGPT_SESSION_COOKIE}")
        spec.cookies = [c for c in cookies if c["domain"].lstrip(".").endswith("chatgpt.com")]
    elif isinstance(data, str) and data:
        if "=" in data and ("; " in data or data.startswith(CHATGPT_SESSION_COOKIE)):
            pairs = [p.strip().split("=", 1) for p in data.removeprefix("Cookie:").split(";") if "=" in p]
            spec.cookies = [_cookie(k.strip(), v.strip(), ".chatgpt.com") for k, v in pairs]
            if not any(c["name"].startswith(CHATGPT_SESSION_COOKIE) for c in spec.cookies):
                raise SessionError(f"Cookie 中没有 {CHATGPT_SESSION_COOKIE}")
        elif data.count(".") == 4:      # JWE：session-token
            spec.cookies = _session_token_cookies(data)
        elif data.count(".") == 2:      # JWT：accessToken
            return _access_token_spec(spec, data, None)
        else:
            raise SessionError("无法识别的 ChatGPT Session 格式")
    else:
        raise SessionError("Session 不能为空")
    spec.fingerprint = hashlib.sha256(json.dumps(spec.cookies, sort_keys=True).encode()).hexdigest()[:16]
    return spec


def _access_token_spec(spec: SessionSpec, token: str, session_json: dict | None) -> SessionSpec:
    claims = _jwt_claims(token)
    exp = claims.get("exp")
    if isinstance(exp, int | float) and exp < datetime.now(UTC).timestamp():
        raise SessionError("accessToken 已过期")
    auth = claims.get("https://api.openai.com/auth") or {}
    profile = claims.get("https://api.openai.com/profile") or {}
    if session_json is None:
        expires = datetime.fromtimestamp(exp, UTC) if isinstance(exp, int | float) else datetime.now(UTC)
        session_json = {
            "user": {"id": auth.get("user_id"), "email": profile.get("email")},
            "expires": expires.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "accessToken": token,
            "authProvider": "openai",
        }
    user = session_json.get("user") or {}
    spec.identity = spec.identity or _chatgpt_identity(user.get("id") or auth.get("user_id"),
                                                       user.get("email") or profile.get("email"))
    spec.route_url = f"{CHATGPT_ORIGIN}/api/auth/session"
    spec.route_json = session_json
    spec.fingerprint = hashlib.sha256(token.encode()).hexdigest()[:16]
    return spec


def _parse_cookies(raw: Any) -> SessionSpec:
    data = _loads(raw)
    if not isinstance(data, list):
        raise SessionError("需要浏览器导出的 cookie 数组（JSON）")
    cookies = _normalize_exported(data, None)
    domains = sorted({c["domain"] for c in cookies})
    return SessionSpec("cookies", cookies=cookies, clear_domains=domains,
                       fingerprint=hashlib.sha256(json.dumps(cookies, sort_keys=True).encode()).hexdigest()[:16])


PARSERS = {"chatgpt": _parse_chatgpt, "cookies": _parse_cookies}


def parse_session(session_type: str, raw: Any) -> SessionSpec:
    parser = PARSERS.get(session_type)
    if parser is None:
        raise SessionError(f"不支持的 Session 类型 {session_type}")
    if raw in (None, "", [], {}):
        raise SessionError("请提供 Session")
    return parser(raw)
