"""
Tests for the CSRF token endpoint and the retirement of the legacy CSRF cookie.

The token endpoint is the users/log-in GET. Clients that cannot read the
host-only CSRF cookie take the token from its JSON body.
"""

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings

LEGACY_DOMAIN = ".dbca.wa.gov.au"
TOKEN_URL = "/api/v1/users/log-in"
WRITE_URL = "/api/v1/users/change-password"
CSRF_NAME = "__Host-spmscsrf"
ALLOWED = ["https://scienceprojects.example.test", "https://profiles.example.test"]
OTHER_SITE = "https://other.example.test"


@override_settings(CSRF_COOKIE_NAME=CSRF_NAME)
class CsrfTokenEndpointTests(TestCase):
    def test_anonymous_get_returns_token_cookie_and_no_store(self):
        response = Client().get(TOKEN_URL)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["ok"], "CSRF cookie set")
        self.assertTrue(body["csrfToken"])
        self.assertIn(CSRF_NAME, response.cookies)
        self.assertIn("no-store", response.headers["Cache-Control"])

    @override_settings(REQUEST_ORIGIN_ALLOWLIST=ALLOWED, REQUEST_ORIGIN_ENFORCE=True)
    def test_non_allowed_origin_is_refused_without_a_token(self):
        response = Client().get(TOKEN_URL, HTTP_ORIGIN=OTHER_SITE)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json(), {"detail": "Origin not permitted."})
        self.assertNotIn(CSRF_NAME, response.cookies)

    @override_settings(REQUEST_ORIGIN_ALLOWLIST=ALLOWED, REQUEST_ORIGIN_ENFORCE=True)
    def test_allowed_origin_receives_a_token(self):
        for origin in ALLOWED:
            response = Client().get(TOKEN_URL, HTTP_ORIGIN=origin)
            self.assertEqual(response.status_code, 200, origin)
            self.assertTrue(response.json()["csrfToken"], origin)


@override_settings(
    LEGACY_CSRF_COOKIE_NAMES=["spmscsrf"],
    LEGACY_SESSION_COOKIE_DOMAIN=LEGACY_DOMAIN,
    CSRF_COOKIE_NAME=CSRF_NAME,
)
class LegacyCsrfCookieRetirementTests(TestCase):
    def test_legacy_cookie_is_expired_on_the_parent_domain(self):
        client = Client()
        client.cookies["spmscsrf"] = "legacy-value"
        response = client.get("/health/")
        morsel = response.cookies["spmscsrf"]
        self.assertEqual(morsel["domain"], LEGACY_DOMAIN)
        self.assertEqual(morsel["path"], "/")
        self.assertEqual(morsel["max-age"], 0)
        self.assertEqual(morsel.value, "")

    def test_request_without_legacy_cookie_sets_nothing(self):
        response = Client().get("/health/")
        self.assertNotIn("spmscsrf", response.cookies)

    def test_current_cookie_is_not_expired(self):
        client = Client()
        client.cookies[CSRF_NAME] = "current-value"
        response = client.get(TOKEN_URL)
        self.assertNotIn("spmscsrf", response.cookies)
        morsel = response.cookies.get(CSRF_NAME)
        if morsel is not None:
            self.assertNotEqual(morsel["max-age"], 0)

    def test_current_name_is_never_treated_as_legacy(self):
        with override_settings(CSRF_COOKIE_NAME="spmscsrf"):
            client = Client()
            client.cookies["spmscsrf"] = "value"
            response = client.get("/health/")
            morsel = response.cookies.get("spmscsrf")
            if morsel is not None:
                self.assertNotEqual(morsel["max-age"], 0)

    @override_settings(
        LEGACY_CSRF_COOKIE_NAMES=["spms_test_csrf"],
        CSRF_COOKIE_NAME="__Host-spms_test_csrf",
    )
    def test_staging_leaves_the_production_cookie_alone(self):
        client = Client()
        client.cookies["spmscsrf"] = "production-value"
        response = client.get("/health/")
        self.assertNotIn("spmscsrf", response.cookies)
        client.cookies["spms_test_csrf"] = "staging-value"
        response = client.get("/health/")
        self.assertEqual(response.cookies["spms_test_csrf"]["max-age"], 0)

    def test_production_leaves_the_staging_cookie_alone(self):
        client = Client()
        client.cookies["spms_test_csrf"] = "staging-value"
        response = client.get("/health/")
        self.assertNotIn("spms_test_csrf", response.cookies)

    @override_settings(LEGACY_CSRF_COOKIE_NAMES=[])
    def test_no_legacy_names_means_no_action(self):
        client = Client()
        client.cookies["spmscsrf"] = "value"
        response = client.get("/health/")
        self.assertNotIn("spmscsrf", response.cookies)


@override_settings(CSRF_COOKIE_NAME=CSRF_NAME)
class CsrfEnforcementTests(TestCase):
    """A write passes only with the header token plus the host-only cookie."""

    def setUp(self):
        user_model = get_user_model()
        user_model.objects.create_user(
            username="taplow_jed", password="made-up-password-1"
        )
        self.client = Client(enforce_csrf_checks=True)
        self.client.login(username="taplow_jed", password="made-up-password-1")

    def _token(self):
        return self.client.get(TOKEN_URL).json()["csrfToken"]

    def _is_csrf_failure(self, response):
        return response.status_code == 403 and str(
            response.json().get("detail", "")
        ).startswith("CSRF Failed")

    def test_write_with_header_token_and_cookie_passes_csrf(self):
        token = self._token()
        self.assertIn(CSRF_NAME, self.client.cookies)
        response = self.client.put(
            WRITE_URL, data={}, content_type="application/json", HTTP_X_CSRFTOKEN=token
        )
        self.assertFalse(self._is_csrf_failure(response))

    def test_write_without_token_fails(self):
        self._token()
        response = self.client.put(WRITE_URL, data={}, content_type="application/json")
        self.assertTrue(self._is_csrf_failure(response))

    def test_token_fetched_before_login_fails_after_login(self):
        client = Client(enforce_csrf_checks=True)
        stale_token = client.get(TOKEN_URL).json()["csrfToken"]
        login = client.post(
            TOKEN_URL,
            data={"username": "taplow_jed", "password": "made-up-password-1"},
            content_type="application/json",
        )
        self.assertEqual(login.status_code, 200, login.content)
        response = client.put(
            WRITE_URL,
            data={},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=stale_token,
        )
        self.assertTrue(self._is_csrf_failure(response))
        fresh_token = client.get(TOKEN_URL).json()["csrfToken"]
        response = client.put(
            WRITE_URL,
            data={},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=fresh_token,
        )
        self.assertFalse(self._is_csrf_failure(response))

    def test_write_with_token_but_no_cookie_fails(self):
        token = self._token()
        del self.client.cookies[CSRF_NAME]
        response = self.client.put(
            WRITE_URL, data={}, content_type="application/json", HTTP_X_CSRFTOKEN=token
        )
        self.assertTrue(self._is_csrf_failure(response))
