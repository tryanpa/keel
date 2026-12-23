"""Signing in to the admin pages: a session cookie that page scripts can't read."""
from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .auth import Auth, AuthError


def _cookie(request: Request) -> str:
    # Browsers share cookies between ports, so the practice day (8001) needs its own name to not sign you out of the real one.
    return f"classroom_session_{request.url.port or 80}"


def _address(request: Request) -> str:
    return request.client.host if request.client else ""


def auth_routes(app: FastAPI, auth: Auth):
    """Add the public sign-in routes. Returns the check that every admin route depends on."""

    @app.exception_handler(AuthError)
    def explain(request: Request, e: AuthError):
        return JSONResponse({"detail": str(e)}, status_code=e.status)

    def remember(request: Request, response: Response, token: str) -> dict:
        response.set_cookie(_cookie(request), token, httponly=True, samesite="strict", secure=request.url.scheme == "https")
        return {"ok": True}

    def require_teacher(request: Request) -> None:
        if not auth.signed_in(request.cookies.get(_cookie(request))):
            raise HTTPException(401, "Sign in to the admin pages")

    class Login(BaseModel):
        password: str

    class Setup(BaseModel):
        password: str
        pin: str = ""

    @app.get("/api/auth")
    def auth_info(request: Request):
        return {"signed_in": auth.signed_in(request.cookies.get(_cookie(request))), "setup": auth.setup_step(_address(request))}

    @app.post("/api/auth/login")
    def login(body: Login, request: Request, response: Response):
        return remember(request, response, auth.login(body.password, _address(request)))

    @app.post("/api/auth/setup")
    def setup(body: Setup, request: Request, response: Response):
        return remember(request, response, auth.setup(body.password, body.pin, _address(request)))

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response):
        auth.logout(request.cookies.get(_cookie(request)))
        response.delete_cookie(_cookie(request), httponly=True, samesite="strict")
        return {"ok": True}

    return require_teacher


def password_route(admin: APIRouter, auth: Auth) -> None:
    class Change(BaseModel):
        current: str
        password: str

    @admin.post("/password")
    def change_password(body: Change, request: Request, response: Response):
        token = auth.change(body.current, body.password, _address(request))
        response.set_cookie(_cookie(request), token, httponly=True, samesite="strict", secure=request.url.scheme == "https")
        return {"ok": True}
