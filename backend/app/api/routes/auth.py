"""Authentication endpoints.

Where each token lives:
- access token: in the JSON response; the React app keeps it in memory only.
- refresh token: in an httpOnly cookie that JavaScript cannot read, sent only
  to /api/v1/auth/*.
- csrf token: in a normal cookie that JavaScript can read. The app copies it
  into the X-CSRF-Token header for /auth/refresh and /auth/logout. Another site
  cannot read our cookies, so it cannot produce that header (double submit).
"""

from fastapi import APIRouter, Request, Response, status

from app.api.deps import ClientIP, CurrentUser, DbSession
from app.core.config import get_settings
from app.core.errors import Forbidden
from app.core.rate_limit import enforce_rate_limit
from app.core.security import new_csrf_token, tokens_match
from app.schemas.auth import LoginIn, RegisterIn, TokenOut
from app.schemas.user import MeOut, UserOut
from app.services import auth as auth_service
from app.services.auth import IssuedTokens
from app.services.presenters import me_out

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "refresh_token"
CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"
REFRESH_COOKIE_PATH = "/api/v1/auth"


def _set_session_cookies(response: Response, refresh_token: str) -> None:
    settings = get_settings()
    max_age = settings.refresh_token_days * 24 * 60 * 60
    response.set_cookie(
        REFRESH_COOKIE,
        refresh_token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path=REFRESH_COOKIE_PATH,
    )
    response.set_cookie(
        CSRF_COOKIE,
        new_csrf_token(),
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )


def _clear_session_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        REFRESH_COOKIE,
        path=REFRESH_COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=True,
        samesite="strict",
    )
    response.delete_cookie(CSRF_COOKIE, path="/", secure=settings.cookie_secure, samesite="strict")


def _check_csrf(request: Request) -> None:
    if not tokens_match(request.cookies.get(CSRF_COOKIE), request.headers.get(CSRF_HEADER)):
        raise Forbidden("CSRF check failed")


def _token_response(response: Response, issued: IssuedTokens) -> TokenOut:
    _set_session_cookies(response, issued.refresh_token)
    return TokenOut(
        access_token=issued.access_token,
        expires_in=get_settings().access_token_minutes * 60,
        user=me_out(issued.user),
    )


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, db: DbSession, ip: ClientIP) -> UserOut:
    """Create a student account. Managers and admins are created by an admin."""
    settings = get_settings()
    enforce_rate_limit(
        f"register:ip:{ip}", settings.login_rate_limit, settings.login_rate_window_seconds
    )
    user = auth_service.register_student(
        db,
        tenant_slug=body.tenant_slug,
        email=body.email,
        full_name=body.full_name,
        password=body.password,
        ip=ip,
    )
    return UserOut.model_validate(user)


@router.post("/login")
def login(body: LoginIn, response: Response, db: DbSession, ip: ClientIP) -> TokenOut:
    settings = get_settings()
    window = settings.login_rate_window_seconds
    enforce_rate_limit(f"login:ip:{ip}", settings.login_rate_limit, window)
    email_key = f"login:email:{body.tenant_slug}:{body.email.lower()}"
    enforce_rate_limit(email_key, settings.login_rate_limit, window)
    issued = auth_service.login(
        db, tenant_slug=body.tenant_slug, email=body.email, password=body.password, ip=ip
    )
    return _token_response(response, issued)


@router.post("/refresh")
def refresh(request: Request, response: Response, db: DbSession, ip: ClientIP) -> TokenOut:
    """Swap the refresh cookie for a new access token and a new refresh cookie."""
    settings = get_settings()
    enforce_rate_limit(
        f"refresh:ip:{ip}", settings.refresh_rate_limit, settings.refresh_rate_window_seconds
    )
    _check_csrf(request)
    issued = auth_service.rotate_refresh_token(
        db, refresh_token=request.cookies.get(REFRESH_COOKIE), ip=ip
    )
    return _token_response(response, issued)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, db: DbSession) -> Response:
    _check_csrf(request)
    auth_service.logout(db, refresh_token=request.cookies.get(REFRESH_COOKIE))
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_session_cookies(response)
    return response


@router.get("/me")
def me(user: CurrentUser) -> MeOut:
    return me_out(user)
