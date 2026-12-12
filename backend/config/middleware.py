"""
Custom middleware for the SPMS application.
"""

import logging
from importlib import import_module

from django.conf import settings
from django.http import JsonResponse

logger = logging.getLogger(__name__)


class MediaCacheMiddleware:
    """
    Set aggressive Cache-Control headers for media files served via /files/.
    Content-hashed filenames make files effectively immutable — the URL
    changes whenever the content changes — so browsers and proxies can
    cache them indefinitely.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/files/"):
            response["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


class OriginAllowListMiddleware:
    """
    Reject cross-origin requests from origins that are not on the allow-list.

    Browsers attach an Origin header to every cross-origin request, including
    GETs, so a page on another host (even a sibling under the same parent
    domain) cannot read API responses made with the visitor's session. Requests
    without an Origin header (same-origin GETs, PrinceXML, health checks and
    server-to-server calls) are not affected.

    Settings are read on each call so they can be overridden in tests.
    With REQUEST_ORIGIN_ENFORCE off, offending requests are logged but served.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        origin = request.headers.get("Origin")
        if origin is not None and origin not in settings.REQUEST_ORIGIN_ALLOWLIST:
            enforce = settings.REQUEST_ORIGIN_ENFORCE
            logger.warning(
                "Origin not in allow-list (%s): origin=%r method=%s path=%s",
                "blocked" if enforce else "log only",
                origin,
                request.method,
                request.path,
            )
            if enforce:
                return JsonResponse({"detail": "Origin not permitted."}, status=403)
        return self.get_response(request)


class LegacySessionCookieMiddleware:
    """
    Retire the old parent-domain session cookie.

    Session cookies used to be set on the shared parent domain, which sent them
    to every sibling server. When a request still carries one of the legacy
    cookie names, the cookie is expired on the domain and path that set it and
    the matching server-side session is deleted so the old ID cannot be
    replayed. The user is then signed in again with the new host-only cookie.
    Purpose of removal is hardening and to alleviate any doubt that errors on sibling
    apps were caused by receipt of spms session cookies.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        legacy_names = [
            name
            for name in settings.LEGACY_SESSION_COOKIE_NAMES
            if name != settings.SESSION_COOKIE_NAME and name in request.COOKIES
        ]
        if legacy_names:
            engine = import_module(settings.SESSION_ENGINE)
            for name in legacy_names:
                session_key = request.COOKIES[name]
                if session_key:
                    engine.SessionStore(session_key).delete()

        response = self.get_response(request)

        for name in legacy_names:
            response.delete_cookie(
                name,
                path="/",
                domain=settings.LEGACY_SESSION_COOKIE_DOMAIN,
                samesite=settings.SESSION_COOKIE_SAMESITE,
            )
        return response


class LegacyCsrfCookieMiddleware:
    """
    Retire the old parent-domain CSRF cookie.

    The CSRF cookie used to be set on the shared parent domain, which sent it to
    every sibling server. When a request still carries a legacy name for this
    environment, the cookie is expired on the domain and path that set it. The
    CSRF cookie holds no server-side state, so nothing else is deleted. Each
    environment lists only its own legacy name.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        for name in settings.LEGACY_CSRF_COOKIE_NAMES:
            if name != settings.CSRF_COOKIE_NAME and name in request.COOKIES:
                response.delete_cookie(
                    name,
                    path="/",
                    domain=settings.LEGACY_SESSION_COOKIE_DOMAIN,
                    samesite=settings.CSRF_COOKIE_SAMESITE,
                )
        return response


class ApiResponseAuditMiddleware:
    """
    Log denied and throttled responses and harden /api/ responses.

    403 and 429 responses are logged with the method, path, status, user ID (if
    signed in) and origin. Bodies, cookies and personal data are never logged.

    API responses also get a restrictive Content-Security-Policy and
    Permissions-Policy. PDF and image responses are left alone so browsers can
    still display them directly.
    """

    LOGGED_STATUSES = (403, 429)
    API_PREFIX = "/api/"
    API_CSP = "default-src 'none'; frame-ancestors 'none'"
    API_PERMISSIONS_POLICY = (
        "accelerometer=(), camera=(), geolocation=(), gyroscope=(), "
        "magnetometer=(), microphone=(), payment=(), usb=()"
    )
    UNRESTRICTED_CONTENT_TYPES = ("application/pdf", "image/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        if response.status_code in self.LOGGED_STATUSES:
            user = getattr(request, "user", None)
            user_id = user.pk if user is not None and user.is_authenticated else None
            logger.warning(
                "Request denied: status=%s method=%s path=%s user_id=%s origin=%r",
                response.status_code,
                request.method,
                request.path,
                user_id,
                request.headers.get("Origin"),
            )

        if request.path.startswith(self.API_PREFIX):
            content_type = response.get("Content-Type", "")
            if not content_type.startswith(self.UNRESTRICTED_CONTENT_TYPES):
                response.headers.setdefault("Content-Security-Policy", self.API_CSP)
                response.headers.setdefault(
                    "Permissions-Policy", self.API_PERMISSIONS_POLICY
                )
        return response
