import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.ctx import CTX_USER_ID
from app.models import Role, User
from app.settings import settings


INVALID_TOKEN_DETAIL = "Invalid or expired access token"
bearer_scheme = HTTPBearer(auto_error=False)


def request_route_template(request: Request) -> str | None:
    route = request.scope.get("route")
    path_format = getattr(route, "path_format", None)
    return path_format if isinstance(path_format, str) and path_format else None


def decode_access_token(token: str, secret: str, algorithm: str) -> dict:
    try:
        return jwt.decode(
            token,
            secret,
            algorithms=[algorithm],
            options={"require": ["sub", "iat", "exp"]},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail=INVALID_TOKEN_DETAIL) from exc


class AuthControl:
    @staticmethod
    async def resolve_token(token: str) -> User:
        payload = decode_access_token(token, settings.SECRET_KEY, settings.JWT_ALGORITHM)
        try:
            user_id = int(payload["sub"])
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(status_code=401, detail=INVALID_TOKEN_DETAIL) from exc

        user = await User.filter(id=user_id, is_active=True).first()
        if not user:
            raise HTTPException(status_code=401, detail=INVALID_TOKEN_DETAIL)
        CTX_USER_ID.set(user_id)
        return user

    @classmethod
    async def is_authed(
        cls,
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    ) -> User:
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise HTTPException(status_code=401, detail="Bearer token required")
        return await cls.resolve_token(credentials.credentials)


class PermissionControl:
    @classmethod
    async def has_permission(cls, request: Request, current_user: User = Depends(AuthControl.is_authed)) -> None:
        if current_user.is_superuser:
            return
        method = request.method
        path = request_route_template(request)
        roles: list[Role] = await current_user.roles
        if not roles:
            raise HTTPException(status_code=403, detail="The user is not bound to a role")
        apis = [await role.apis for role in roles]
        permission_apis = list(set((api.method, api.path) for api in sum(apis, [])))
        # path = "/api/v1/auth/userinfo"
        # method = "GET"
        if (method, path) not in permission_apis:
            raise HTTPException(status_code=403, detail=f"Permission denied method:{method} path:{path}")


DependAuth = Depends(AuthControl.is_authed)
DependPermission = Depends(PermissionControl.has_permission)
