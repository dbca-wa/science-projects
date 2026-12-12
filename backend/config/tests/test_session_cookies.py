"""
Tests for the host-only session cookie and legacy cookie retirement.
"""

import json
import os
import subprocess
import sys

from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.test import Client, TestCase, override_settings

LEGACY_DOMAIN = ".dbca.wa.gov.au"

# Loads the settings module for another environment in a clean interpreter.
# The .env file is bypassed so the ENVIRONMENT variable decides.
_PROBE = """
import json, os
import environ
environ.Env.read_env = lambda *a, **k: None
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
from django.conf import settings as s
print(json.dumps({
    "name": s.SESSION_COOKIE_NAME,
    "domain": s.SESSION_COOKIE_DOMAIN,
    "secure": s.SESSION_COOKIE_SECURE,
    "path": s.SESSION_COOKIE_PATH,
    "samesite": s.SESSION_COOKIE_SAMESITE,
    "csrf_name": s.CSRF_COOKIE_NAME,
    "csrf_domain": s.CSRF_COOKIE_DOMAIN,
    "csrf_secure": s.CSRF_COOKIE_SECURE,
    "csrf_path": s.CSRF_COOKIE_PATH,
    "csrf_samesite": s.CSRF_COOKIE_SAMESITE,
    "csrf_httponly": s.CSRF_COOKIE_HTTPONLY,
    "legacy_csrf": s.LEGACY_CSRF_COOKIE_NAMES,
    "trusted": s.CSRF_TRUSTED_ORIGINS,
    "legacy": s.LEGACY_SESSION_COOKIE_NAMES,
    "allow": s.REQUEST_ORIGIN_ALLOWLIST,
}))
"""


def _settings_for(environment):
    env = {**os.environ, "ENVIRONMENT": environment, "PYTEST_RUNNING": "1"}
    result = subprocess.run(
        [sys.executable, "-c", _PROBE],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return json.loads(result.stdout.strip().splitlines()[-1])


class SessionCookieSettingsTests(TestCase):
    def test_production_cookie_is_host_only_with_host_prefix(self):
        s = _settings_for("production")
        self.assertEqual(s["name"], "__Host-spms_sessionid")
        self.assertIsNone(s["domain"])
        self.assertTrue(s["secure"])
        self.assertEqual(s["path"], "/")
        self.assertEqual(s["samesite"], "Lax")
        self.assertEqual(s["csrf_name"], "__Host-spmscsrf")
        self.assertIsNone(s["csrf_domain"])
        self.assertTrue(s["csrf_secure"])
        self.assertEqual(s["csrf_path"], "/")
        self.assertEqual(s["csrf_samesite"], "Lax")
        self.assertFalse(s["csrf_httponly"])
        self.assertEqual(s["legacy_csrf"], ["spmscsrf"])
        self.assertEqual(
            sorted(s["trusted"]),
            [
                "https://science-profiles.dbca.wa.gov.au",
                "https://scienceprojects.dbca.wa.gov.au",
            ],
        )
        self.assertEqual(s["legacy"], ["spms_sessionid"])
        self.assertEqual(
            sorted(s["allow"]),
            [
                "https://science-profiles.dbca.wa.gov.au",
                "https://scienceprojects.dbca.wa.gov.au",
            ],
        )

    def test_staging_cookie_is_host_only_with_host_prefix(self):
        s = _settings_for("staging")
        self.assertEqual(s["name"], "__Host-spms_test_sessionid")
        self.assertIsNone(s["domain"])
        self.assertTrue(s["secure"])
        self.assertEqual(s["path"], "/")
        self.assertEqual(s["csrf_name"], "__Host-spms_test_csrf")
        self.assertIsNone(s["csrf_domain"])
        self.assertTrue(s["csrf_secure"])
        self.assertEqual(s["csrf_path"], "/")
        self.assertEqual(s["csrf_samesite"], "Lax")
        self.assertFalse(s["csrf_httponly"])
        self.assertEqual(s["legacy_csrf"], ["spms_test_csrf"])
        self.assertEqual(
            sorted(s["trusted"]),
            [
                "https://science-profiles-test.dbca.wa.gov.au",
                "https://scienceprojects-test.dbca.wa.gov.au",
            ],
        )
        self.assertEqual(s["legacy"], ["spms_test_sessionid"])
        self.assertEqual(
            sorted(s["allow"]),
            [
                "https://science-profiles-test.dbca.wa.gov.au",
                "https://scienceprojects-test.dbca.wa.gov.au",
            ],
        )

    def test_development_cookie_is_unprefixed(self):
        s = _settings_for("development")
        self.assertEqual(s["name"], "spms_dev_sessionid")
        self.assertFalse(s["name"].startswith("__Host-"))
        self.assertIsNone(s["domain"])
        self.assertEqual(s["legacy"], [])
        self.assertEqual(s["csrf_name"], "spms_dev_csrf")
        self.assertEqual(s["legacy_csrf"], [])
        self.assertIn("http://127.0.0.1:3000", s["allow"])


@override_settings(
    LEGACY_SESSION_COOKIE_NAMES=["spms_sessionid", "spms_test_sessionid"],
    LEGACY_SESSION_COOKIE_DOMAIN=LEGACY_DOMAIN,
    SESSION_COOKIE_NAME="__Host-spms_sessionid",
)
class LegacySessionCookieRetirementTests(TestCase):
    def _make_session(self):
        store = SessionStore()
        store["marker"] = "test"
        store.save()
        return store.session_key

    def test_legacy_cookie_is_expired_and_session_deleted(self):
        for name in ("spms_sessionid", "spms_test_sessionid"):
            key = self._make_session()
            client = Client()
            client.cookies[name] = key

            response = client.get("/health/")

            self.assertFalse(Session.objects.filter(session_key=key).exists(), name)
            morsel = response.cookies[name]
            self.assertEqual(morsel["domain"], LEGACY_DOMAIN)
            self.assertEqual(morsel["path"], "/")
            self.assertEqual(morsel["max-age"], 0)
            self.assertEqual(morsel.value, "")

    def test_request_without_legacy_cookie_is_untouched(self):
        key = self._make_session()
        response = Client().get("/health/")
        self.assertNotIn("spms_sessionid", response.cookies)
        self.assertNotIn("spms_test_sessionid", response.cookies)
        self.assertTrue(Session.objects.filter(session_key=key).exists())

    def test_unknown_legacy_key_is_harmless(self):
        client = Client()
        client.cookies["spms_sessionid"] = "doesnotexist"
        response = client.get("/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.cookies["spms_sessionid"]["max-age"], 0)

    def test_current_session_is_not_deleted_by_legacy_cleanup(self):
        current = self._make_session()
        legacy = self._make_session()
        client = Client()
        client.cookies["__Host-spms_sessionid"] = current
        client.cookies["spms_sessionid"] = legacy

        client.get("/health/")

        self.assertTrue(Session.objects.filter(session_key=current).exists())
        self.assertFalse(Session.objects.filter(session_key=legacy).exists())

    @override_settings(SESSION_COOKIE_NAME="spms_sessionid")
    def test_current_cookie_name_is_never_treated_as_legacy(self):
        key = self._make_session()
        client = Client()
        client.cookies["spms_sessionid"] = key
        response = client.get("/health/")
        self.assertTrue(Session.objects.filter(session_key=key).exists())
        self.assertNotIn("spms_sessionid", response.cookies)

    @override_settings(LEGACY_SESSION_COOKIE_NAMES=[])
    def test_no_legacy_names_means_no_action(self):
        key = self._make_session()
        client = Client()
        client.cookies["spms_sessionid"] = key
        client.get("/health/")
        self.assertTrue(Session.objects.filter(session_key=key).exists())
