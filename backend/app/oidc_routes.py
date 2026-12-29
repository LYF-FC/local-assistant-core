"""OIDC sign-in routes for spec 122 (provisional number). Every route answers 404 while the feature is off.

The callback is two committed database steps around the network: the transaction is consumed first, so replay,
expiry and a foreign cookie fail before any provider contact, and an exchange cannot be repeated. Pages are plain
HTML with no script and no style. Reasons for refusal go to the audit row only; the person always sees the same
"Access denied".
"""

from collections.abc import Callable
from html import escape
from typing import Annotated
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import identity, oidc, oidc_pairing
from app.auth_routes import get_db, is_external, request_guard, visitor
from app.config import settings
from app.oidc_pairing import BROWSER_COOKIE, TRANSACTION_COOKIE


def require_enabled() -> None:
    if not settings.oidc_enabled:
        raise HTTPException(status_code=404, detail="Not found")


router = APIRouter(
    prefix="/api/v1/auth/oidc", tags=["identity"], dependencies=[Depends(require_enabled)]
)

FORM_LIMIT = 4096
SOURCE_LIMIT = 30
ENROLL_LIMIT = 10
DENIED_PAGE = "Access denied"


class Unavailable(Exception):
    pass


def page(title: str, body: str, status: int = 200, *, form: bool = False) -> HTMLResponse:
    """A plain page. A page that holds a form is served with ``same-origin`` referrer policy: under the API-wide
    ``no-referrer`` a browser sends ``Origin: null`` on the form post and the exact-origin guard refuses it.
    Every page links back to Butler: opened from a Home Screen icon there is no Back button (spec 133)."""
    html = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)}</title></head><body><main><h1>{escape(title)}</h1>{body}"
        '<p><a href="/">Back to Butler</a></p></main></body></html>'
    )
    response = HTMLResponse(html, status_code=status)
    if form:
        response.headers["Referrer-Policy"] = "same-origin"
    return response


def denied_page(status: int = 403) -> HTMLResponse:
    return page(DENIED_PAGE, "<p>This sign-in cannot continue.</p>", status)


def unavailable_page() -> HTMLResponse:
    return page("Sign-in unavailable", "<p>The sign-in service cannot be used right now.</p>", 503)


async def form_fields(request: Request) -> dict[str, str]:
    if request.headers.get("content-type", "").split(";")[0].strip() != (
        "application/x-www-form-urlencoded"
    ):
        return {}
    if int(request.headers.get("content-length", "0") or 0) > FORM_LIMIT:
        return {}
    body = await request.body()
    if len(body) > FORM_LIMIT:
        return {}
    parsed = parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True, max_num_fields=8)
    return {key: values[0] for key, values in parsed.items()}


def transact(db: Session, operation: Callable[[], object]) -> object:
    """One committed database step. Audit and state commit together; any database failure is a refusal."""
    try:
        with db.begin():
            return operation()
    except SQLAlchemyError:
        raise Unavailable from None


def limit_key(db: Session, request: Request) -> str:
    """An approved browser is counted on its own key; everyone else shares the key of their source address.

    Behind the proxy every visitor has the same address, so a stranger could otherwise exhaust the limit for the
    family. Only a cookie that matches an approved browser row earns its own key: an unknown, pending, revoked,
    expired or invented cookie is counted with the source, so a cookie cannot be used to dodge or to multiply the limit.
    """
    browser = oidc_pairing.browser_for_cookie(db, request.cookies.get(BROWSER_COOKIE))
    if oidc_pairing.browser_is_approved(browser, identity.now_utc()):
        return f"browser:{browser.id}"
    return visitor(request)


def guarded(
    db: Session, request: Request, *, unsafe: bool, limit: int = SOURCE_LIMIT, name: str = "oidc"
) -> HTMLResponse | None:
    """TLS, exact host, (for posts) exact Origin, and the shared rate limiter. Returns a refusal or nothing."""

    def check():
        rejection = request_guard(db, request, unsafe)
        if rejection is not None:
            return denied_page(rejection.status)
        if settings.external_origin and not is_external(request):
            # Spec 127: provider sign-in returns to the external address, so it can only start there.
            return denied_page(identity.denied(db, 403, "auth.host_denied").status)
        if not identity.attempt(db, f"{name}:{limit_key(db, request)}", limit, identity.now_utc()):
            identity.audit(db, "oidc.rate_limited", "denied")
            return denied_page(429)
        return None

    return transact(db, check)


def deny(db: Session, event: str, reason: str, status: int = 403, **meta) -> HTMLResponse:
    def write():
        identity.audit(db, event, "denied", metadata={"reason": reason, **meta})

    transact(db, write)
    return unavailable_page() if reason == "provider_unavailable" else denied_page(status)


def set_lax(response: Response, name: str, value: str, max_age: int) -> None:
    response.set_cookie(
        name, value, secure=True, httponly=True, samesite="lax", path="/", max_age=max_age
    )


def drop(response: Response, name: str) -> None:
    response.delete_cookie(name, path="/", secure=True, httponly=True, samesite="lax")


def redirect_to_provider(db: Session, provider: oidc.Provider, begun) -> Response:
    target = oidc.authorization_url(provider, begun.state, begun.nonce, begun.verifier)
    response = RedirectResponse(target, status_code=303)
    set_lax(
        response,
        TRANSACTION_COOKIE,
        begun.cookie,
        int(oidc_pairing.TRANSACTION_LIFETIME.total_seconds()),
    )
    return response


def discover_or_none() -> tuple[oidc.Provider | None, str | None]:
    try:
        with oidc.client_factory() as http:
            return oidc.discover(http), None
    except oidc.ProviderError as error:
        return None, error.reason


@router.get("/status")
def status(request: Request, db: Annotated[Session, Depends(get_db)]):
    """What the sign-in page needs: that the feature is on, this browser's own approval state, and whether the
    password form is useless here (spec 127: the external address takes no password)."""
    try:
        refusal = guarded(db, request, unsafe=False, name="oidc-status")
        if refusal is not None:
            return refusal
        browser = transact(
            db, lambda: oidc_pairing.browser_for_cookie(db, request.cookies.get(BROWSER_COOKIE))
        )
        now = identity.now_utc()
        state = browser.state if browser else "unknown"
        if browser and state == "pending" and identity.aware(browser.expires_at) <= now:
            state = "unknown"
        if browser and oidc_pairing.browser_status(browser, now) == "expired":
            state = "unknown"  # it must be approved again, so the page offers a new request
        body = {"enabled": True, "browser": state}
        return JSONResponse({**body, "local_sign_in": False} if is_external(request) else body)
    except Unavailable:
        return unavailable_page()


@router.get("/login")
def login(request: Request, db: Annotated[Session, Depends(get_db)]):
    try:
        refusal = guarded(db, request, unsafe=False)
        if refusal is not None:
            return refusal
        browser = transact(
            db, lambda: oidc_pairing.browser_for_cookie(db, request.cookies.get(BROWSER_COOKIE))
        )
        if not oidc_pairing.browser_is_approved(browser, identity.now_utc()):
            expired = browser is not None and browser.state == "approved"
            return deny(
                db, "oidc.login_refused", "browser_expired" if expired else "browser_unapproved"
            )
        provider, reason = discover_or_none()
        if provider is None:
            return deny(db, "oidc.login_refused", reason, 503)

        def start():
            begun = oidc_pairing.begin_transaction(
                db,
                "login",
                identity.now_utc(),
                browser=browser,
                prior_token=request.cookies.get(identity.COOKIE),
                pkce=provider.pkce,
            )
            identity.audit(db, "oidc.login_started", "success", user=None, entity=str(browser.id))
            return begun

        return redirect_to_provider(db, provider, transact(db, start))
    except Unavailable:
        return unavailable_page()


@router.get("/callback")
def callback(request: Request, db: Annotated[Session, Depends(get_db)]):
    try:
        refusal = guarded(db, request, unsafe=False)
        if refusal is not None:
            return refusal
        query = request.query_params
        code, state = query.get("code", ""), query.get("state", "")

        def consume():
            return oidc_pairing.consume_transaction(
                db, state, request.cookies.get(TRANSACTION_COOKIE), identity.now_utc()
            )

        used = transact(db, consume)
        if isinstance(used, str):
            return deny(db, "oidc.callback_failed", used)
        if "error" in query or not code or len(code) > 2048:
            return deny(db, "oidc.callback_failed", "provider_error", purpose=used.purpose)
        try:
            with oidc.client_factory() as http:
                provider = oidc.discover(http)
                token = oidc.exchange(http, provider, code, used.verifier)
                who = oidc.verify(http, provider, token, used.nonce_hash, identity.digest)
        except oidc.ProviderError as error:
            return deny(db, "oidc.callback_failed", error.reason, purpose=used.purpose)
        if used.purpose == "enroll":
            return finish_enrollment(db, used, who)
        return finish_login(db, request, used, who)
    except Unavailable:
        return unavailable_page()


def finish_enrollment(db: Session, used, who: oidc.Identity) -> Response:
    def record():
        reason = oidc_pairing.record_pairing(db, used.enrollment_id, who, identity.now_utc())
        if reason is None:
            identity.audit(
                db,
                "oidc.pairing_recorded",
                "success",
                entity=str(used.enrollment_id),
                metadata={"subject": oidc_pairing.subject_digest(who.issuer, who.subject)},
            )
        return reason

    reason = transact(db, record)
    if reason is not None:
        return deny(db, "oidc.callback_failed", reason, purpose="enroll")
    response = page(
        "Pairing recorded",
        "<p>The sign-in was recorded. Nothing is linked yet: ask the local operator to confirm it.</p>",
    )
    drop(response, TRANSACTION_COOKIE)
    return response


def finish_login(db: Session, request: Request, used, who: oidc.Identity) -> Response:
    def open_it():
        now = identity.now_utc()
        decided = oidc_pairing.decide_login(db, who, used.browser_id, now)
        if not isinstance(decided, str):
            decided = oidc_pairing.renew_browser(db, decided[2], now) or decided
        if isinstance(decided, str):
            identity.audit(
                db,
                "oidc.login_refused",
                "denied",
                metadata={
                    "reason": decided,
                    "subject": oidc_pairing.subject_digest(who.issuer, who.subject),
                },
            )
            return decided
        user, link, browser = decided
        token = oidc_pairing.open_session(
            db,
            user,
            link,
            browser,
            request.cookies.get(identity.COOKIE),
            used.prior_session_hash,
            now,
            {"mfa_reported": who.mfa_reported, "acr": who.acr, "amr": list(who.amr)},
        )
        # The device cookie is renewed with the sign-in, but only when the browser really holds this one.
        device = request.cookies.get(BROWSER_COOKIE)
        if not device or not oidc_pairing.match_hash(browser.cookie_hash, device):
            device = None
        return token, device

    outcome = transact(db, open_it)
    if isinstance(outcome, str):
        response = denied_page()
        drop(response, TRANSACTION_COOKIE)
        return response
    token, device = outcome
    response = RedirectResponse("/", status_code=303)
    if device:
        set_lax(
            response, BROWSER_COOKIE, device, int(oidc_pairing.BROWSER_COOKIE_AGE.total_seconds())
        )
    response.set_cookie(
        identity.COOKIE,
        token,
        secure=True,
        httponly=True,
        samesite="strict",
        path="/",
        max_age=int(identity.SESSION_LIFETIME.total_seconds()),
    )
    drop(response, TRANSACTION_COOKIE)
    return response


@router.get("/browser")
def browser_form():
    return page(
        "Request browser approval",
        '<form method="post" action="/api/v1/auth/oidc/browser">'
        '<button type="submit">Request approval for this browser</button></form>',
        form=True,
    )


@router.post("/browser")
def browser_request(request: Request, db: Annotated[Session, Depends(get_db)]):
    try:
        refusal = guarded(db, request, unsafe=True, name="oidc-browser")
        if refusal is not None:
            return refusal

        def record():
            existing = oidc_pairing.browser_for_cookie(db, request.cookies.get(BROWSER_COOKIE))
            if existing is not None and (
                existing.state != "approved"
                or oidc_pairing.browser_is_approved(existing, identity.now_utc())
            ):
                return None, existing
            # No row, or an approved row that has expired: either way this is a fresh pending request.
            try:
                cookie, row = oidc_pairing.request_browser(db, identity.now_utc())
            except oidc_pairing.Refused as error:
                identity.audit(
                    db, "oidc.browser_refused", "denied", metadata={"reason": error.reason}
                )
                return None, None
            identity.audit(db, "oidc.browser_requested", "success", entity=str(row.id))
            return cookie, row

        cookie, row = transact(db, record)
        if row is None:
            return denied_page(429)
        if row.state == "pending":
            body = (
                "<p>Read this code to the local operator, who decides whether to approve this browser.</p>"
                f"<p><strong>{escape(row.pairing_code)}</strong></p>"
            )
            response = page("Approval requested", body)
        elif row.state == "approved":
            response = page("Browser approved", "<p>This browser is approved.</p>")
        else:
            response = page(
                "Browser not approved", "<p>This browser is no longer approved.</p>", 403
            )
        if cookie:
            set_lax(
                response,
                BROWSER_COOKIE,
                cookie,
                int(oidc_pairing.BROWSER_COOKIE_AGE.total_seconds()),
            )
        return response
    except Unavailable:
        return unavailable_page()


@router.get("/enroll")
def enroll_form():
    return page(
        "Link this sign-in",
        '<form method="post" action="/api/v1/auth/oidc/enroll">'
        '<label>Enrolment code <input name="code" type="password" autocomplete="off" '
        'maxlength="128" required></label> <button type="submit">Continue</button></form>',
        form=True,
    )


@router.post("/enroll")
def enroll(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    fields: Annotated[dict, Depends(form_fields)],
):
    try:
        refusal = guarded(db, request, unsafe=True, limit=ENROLL_LIMIT, name="oidc-enroll")
        if refusal is not None:
            return refusal

        def spend():
            row = oidc_pairing.start_enrollment(db, fields.get("code", ""), identity.now_utc())
            if row is None:
                identity.audit(db, "oidc.enroll_refused", "denied", metadata={"reason": "code"})
            return row

        enrollment = transact(db, spend)
        if enrollment is None:
            return denied_page()
        provider, reason = discover_or_none()
        if provider is None:
            return deny(db, "oidc.enroll_refused", reason, 503)

        def start():
            begun = oidc_pairing.begin_transaction(
                db, "enroll", identity.now_utc(), enrollment=enrollment, pkce=provider.pkce
            )
            identity.audit(db, "oidc.enroll_started", "success", entity=str(enrollment.id))
            return begun

        return redirect_to_provider(db, provider, transact(db, start))
    except Unavailable:
        return unavailable_page()
