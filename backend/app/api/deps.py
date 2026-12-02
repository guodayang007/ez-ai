from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request

from ..storage.db import session


@dataclass
class CurrentUser:
    id: str
    display_name: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def current_user(x_user_id: str = Header(default="demo-user", alias="X-User-Id")) -> CurrentUser:
    with session() as db:
        row = db.execute("SELECT id, display_name, role FROM users WHERE id=?", (x_user_id,)).fetchone()
    if not row:
        raise HTTPException(401, "用户不存在")
    return CurrentUser(**dict(row))


def require_admin(user: CurrentUser = Depends(current_user)) -> CurrentUser:
    if not user.is_admin:
        raise HTTPException(403, "需要管理员权限")
    return user


def executor(request: Request):
    return request.app.state.executor
