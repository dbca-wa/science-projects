"""
Tests for ApiResponseAuditMiddleware: denial logging and /api/ security headers.
"""

import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import Client, RequestFactory, SimpleTestCase, TestCase

from config.middleware import ApiResponseAuditMiddleware

LOG_NAME = "config.middleware"
User = get_user_model()


def _run(path, response, user=None, method="get", **extra):
    request = getattr(RequestFactory(), method)(path, **extra)
    request.user = user if user is not None else AnonymousUser()
    return ApiResponseAuditMiddleware(lambda r: response)(request)


class ApiSecurityHeaderTests(SimpleTestCase):
    def test_api_response_has_csp_and_permissions_policy(self):
        response = Client().get("/api/v1/users/me")
        self.assertEqual(
            response["Content-Security-Policy"],
            "default-src 'none'; frame-ancestors 'none'",
        )
        self.assertIn("camera=()", response["Permissions-Policy"])
        self.assertIn("geolocation=()", response["Permissions-Policy"])

    def test_non_api_response_is_unchanged(self):
        response = Client().get("/health/")
        self.assertNotIn("Content-Security-Policy", response.headers)
        self.assertNotIn("Permissions-Policy", response.headers)

    def test_pdf_and_image_responses_are_excluded(self):
        for content_type in ("application/pdf", "image/png"):
            response = _run(
                "/api/v1/documents/1/pdf", HttpResponse(content_type=content_type)
            )
            self.assertNotIn("Content-Security-Policy", response.headers)

    def test_json_response_is_covered(self):
        response = _run(
            "/api/v1/x", HttpResponse(content_type="application/json; charset=utf-8")
        )
        self.assertIn("Content-Security-Policy", response.headers)

    def test_existing_policy_is_not_overridden(self):
        original = HttpResponse(content_type="application/json")
        original["Content-Security-Policy"] = "default-src 'self'"
        response = _run("/api/v1/x", original)
        self.assertEqual(response["Content-Security-Policy"], "default-src 'self'")


class DeniedResponseLoggingTests(TestCase):
    def test_403_and_429_are_logged_with_user_and_origin(self):
        user = User.objects.create_user(username="taplow", password="x")
        for status in (403, 429):
            with self.assertLogs(LOG_NAME, level=logging.WARNING) as logs:
                _run(
                    "/api/v1/projects/1",
                    HttpResponse("body-text", status=status),
                    user=user,
                    method="post",
                    HTTP_ORIGIN="https://scienceprojects.example.test",
                    HTTP_COOKIE="sessionid=do-not-log",
                )
            text = "\n".join(logs.output)
            self.assertIn(f"status={status}", text)
            self.assertIn("method=POST", text)
            self.assertIn("path=/api/v1/projects/1", text)
            self.assertIn(f"user_id={user.pk}", text)
            self.assertIn("https://scienceprojects.example.test", text)
            for forbidden in ("body-text", "do-not-log", "taplow"):
                self.assertNotIn(forbidden, text)

    def test_anonymous_user_logs_no_user_id(self):
        with self.assertLogs(LOG_NAME, level=logging.WARNING) as logs:
            _run("/api/v1/x", HttpResponse(status=403))
        self.assertIn("user_id=None", "\n".join(logs.output))

    def test_other_statuses_are_not_logged(self):
        with self.assertNoLogs(LOG_NAME, level=logging.WARNING):
            for status in (200, 301, 401, 404, 500):
                _run("/api/v1/x", HttpResponse(status=status))
