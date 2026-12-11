"""
Tests for OriginAllowListMiddleware.

Cross-origin requests from origins outside the allow-list must be rejected
before any session lookup, for every method and path, while requests without
an Origin header carry on as normal.
"""

import logging

import pytest
from django.conf import settings
from django.test import Client, TestCase, override_settings

ALLOWED = ["https://scienceprojects.example.test", "https://profiles.example.test"]
SIBLING = "https://cannabis.dbca.wa.gov.au"
LOG_NAME = "config.middleware"
REJECTION = {"detail": "Origin not permitted."}


def _is_rejection(response):
    return (
        response.status_code == 403
        and response.headers.get("Content-Type", "").startswith("application/json")
        and response.json() == REJECTION
    )


@override_settings(REQUEST_ORIGIN_ALLOWLIST=ALLOWED, REQUEST_ORIGIN_ENFORCE=True)
class OriginAllowListEnforcedTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_middleware_runs_first(self):
        self.assertEqual(
            settings.MIDDLEWARE[0], "config.middleware.OriginAllowListMiddleware"
        )

    def test_no_origin_passes_for_get_post_and_put(self):
        # Unauthenticated API calls are refused by the view, not the allow-list.
        for method in ("get", "post", "put"):
            response = getattr(self.client, method)("/api/v1/users/me")
            self.assertFalse(_is_rejection(response), method)
        self.assertEqual(self.client.get("/health/").status_code, 200)

    def test_each_allowed_origin_passes(self):
        for origin in ALLOWED:
            response = self.client.get("/health/", HTTP_ORIGIN=origin)
            self.assertEqual(response.status_code, 200, origin)

    def test_sibling_is_rejected_on_every_kind_of_path(self):
        cases = [
            ("get", "/api/v1/users/me"),
            ("post", "/api/v1/users/me"),
            ("put", "/api/v1/users/me"),
            ("options", "/api/v1/users/me"),
            ("get", "/admin/"),
            ("get", "/files/x"),
            ("get", "/health/"),
        ]
        for method, path in cases:
            response = getattr(self.client, method)(path, HTTP_ORIGIN=SIBLING)
            self.assertTrue(_is_rejection(response), (method, path))

    def test_look_alikes_and_null_are_rejected(self):
        origins = [
            "null",
            "",
            "http://scienceprojects.example.test",
            "https://scienceprojects.example.test.evil.test",
            "https://evilscienceprojects.example.test",
            "https://scienceprojects.example.test:8443",
            "https://scienceprojects.example.test/",
            "https://SCIENCEPROJECTS.example.test",
            "https://sub.scienceprojects.example.test",
        ]
        for origin in origins:
            response = self.client.get("/health/", HTTP_ORIGIN=origin)
            self.assertTrue(_is_rejection(response), origin)

    def test_rejection_body_has_no_user_data(self):
        response = self.client.get("/api/v1/users/me", HTTP_ORIGIN=SIBLING)
        self.assertEqual(response.json(), REJECTION)
        self.assertNotIn("Set-Cookie", response.headers)

    def test_rejection_is_logged_without_cookies(self):
        self.client.cookies["secret"] = "do-not-log"
        with self.assertLogs(LOG_NAME, level=logging.WARNING) as logs:
            self.client.get("/api/v1/users/me", HTTP_ORIGIN=SIBLING)
        text = "\n".join(logs.output)
        self.assertIn(SIBLING, text)
        self.assertIn("GET", text)
        self.assertIn("/api/v1/users/me", text)
        self.assertNotIn("do-not-log", text)


@override_settings(REQUEST_ORIGIN_ALLOWLIST=ALLOWED, REQUEST_ORIGIN_ENFORCE=False)
class OriginAllowListLogOnlyTests(TestCase):
    def test_unlisted_origin_passes_and_is_logged(self):
        with self.assertLogs(LOG_NAME, level=logging.WARNING) as logs:
            response = Client().get("/health/", HTTP_ORIGIN=SIBLING)
        self.assertEqual(response.status_code, 200)
        self.assertIn(SIBLING, "\n".join(logs.output))
        self.assertIn("log only", "\n".join(logs.output))

    def test_allowed_origin_is_not_logged(self):
        with self.assertNoLogs(LOG_NAME, level=logging.WARNING):
            response = Client().get("/health/", HTTP_ORIGIN=ALLOWED[0])
        self.assertEqual(response.status_code, 200)


@pytest.mark.unit
def test_default_allow_list_matches_csrf_trusted_origins():
    assert settings.REQUEST_ORIGIN_ALLOWLIST == list(settings.CSRF_TRUSTED_ORIGINS)
