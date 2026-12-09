"""
Permission tests for staff profile write endpoints.

Only the profile owner or a superuser may update, delete or toggle the
visibility of a staff profile, or manage its employment and education entries.
Read access is unchanged.
"""

import pytest
from rest_framework import status

from common.tests.factories import UserFactory
from common.tests.test_helpers import users_urls
from users.models import EducationEntry, EmploymentEntry, PublicStaffProfile

pytestmark = [pytest.mark.integration, pytest.mark.django_db]


@pytest.fixture
def other_user(db):
    return UserFactory()


@pytest.fixture
def other_profile(db, other_user):
    return PublicStaffProfile.objects.create(
        user=other_user, about="Other about", expertise="Other expertise"
    )


EMPLOYMENT_PAYLOAD = {
    "position_title": "Research Scientist",
    "start_year": 2021,
    "end_year": 2023,
    "employer": "DBCA",
}
EDUCATION_PAYLOAD = {
    "qualification_name": "PhD",
    "institution": "UWA",
    "location": "Perth",
    "end_year": 2020,
}


class TestStaffProfileDetailPermissions:
    """PUT and DELETE on staffprofiles/<pk>"""

    def _url(self, profile):
        return users_urls.path("staffprofiles", profile.id)

    def test_owner_can_update(self, api_client, user, staff_profile):
        api_client.force_authenticate(user=user)
        response = api_client.put(
            self._url(staff_profile), {"about": "New"}, format="json"
        )
        assert response.status_code == status.HTTP_202_ACCEPTED
        staff_profile.refresh_from_db()
        assert staff_profile.about == "New"

    def test_unrelated_user_cannot_update(self, api_client, other_user, staff_profile):
        api_client.force_authenticate(user=other_user)
        response = api_client.put(
            self._url(staff_profile), {"about": "Hacked"}, format="json"
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        staff_profile.refresh_from_db()
        assert staff_profile.about == "Test about text"

    def test_superuser_can_update(self, api_client, superuser, staff_profile):
        api_client.force_authenticate(user=superuser)
        response = api_client.put(
            self._url(staff_profile), {"about": "Admin"}, format="json"
        )
        assert response.status_code == status.HTTP_202_ACCEPTED

    def test_anonymous_cannot_update(self, api_client, staff_profile):
        response = api_client.put(
            self._url(staff_profile), {"about": "Anon"}, format="json"
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        staff_profile.refresh_from_db()
        assert staff_profile.about == "Test about text"

    def test_owner_can_delete(self, api_client, user, staff_profile):
        api_client.force_authenticate(user=user)
        response = api_client.delete(self._url(staff_profile))
        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert not PublicStaffProfile.objects.filter(pk=staff_profile.pk).exists()

    def test_unrelated_user_cannot_delete(self, api_client, other_user, staff_profile):
        api_client.force_authenticate(user=other_user)
        response = api_client.delete(self._url(staff_profile))
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert PublicStaffProfile.objects.filter(pk=staff_profile.pk).exists()

    def test_superuser_can_delete(self, api_client, superuser, staff_profile):
        api_client.force_authenticate(user=superuser)
        response = api_client.delete(self._url(staff_profile))
        assert response.status_code == status.HTTP_204_NO_CONTENT

    def test_anonymous_cannot_delete(self, api_client, staff_profile):
        response = api_client.delete(self._url(staff_profile))
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert PublicStaffProfile.objects.filter(pk=staff_profile.pk).exists()

    def test_missing_profile_returns_404(self, api_client, superuser):
        api_client.force_authenticate(user=superuser)
        response = api_client.delete(users_urls.path("staffprofiles", 999999))
        assert response.status_code == status.HTTP_404_NOT_FOUND


class TestToggleVisibilityPermissions:
    """POST staffprofiles/<pk>/toggle_visibility"""

    def _url(self, profile):
        return users_urls.path("staffprofiles", profile.id, "toggle_visibility")

    def test_owner_can_toggle(self, api_client, user, staff_profile):
        api_client.force_authenticate(user=user)
        response = api_client.post(self._url(staff_profile))
        assert response.status_code == status.HTTP_200_OK
        staff_profile.refresh_from_db()
        assert staff_profile.is_hidden is True

    def test_unrelated_user_cannot_toggle(self, api_client, other_user, staff_profile):
        api_client.force_authenticate(user=other_user)
        response = api_client.post(self._url(staff_profile))
        assert response.status_code == status.HTTP_403_FORBIDDEN
        staff_profile.refresh_from_db()
        assert staff_profile.is_hidden is False

    def test_superuser_can_toggle(self, api_client, superuser, staff_profile):
        api_client.force_authenticate(user=superuser)
        response = api_client.post(self._url(staff_profile))
        assert response.status_code == status.HTTP_200_OK
        staff_profile.refresh_from_db()
        assert staff_profile.is_hidden is True

    def test_anonymous_cannot_toggle(self, api_client, staff_profile):
        response = api_client.post(self._url(staff_profile))
        assert response.status_code == status.HTTP_403_FORBIDDEN
        staff_profile.refresh_from_db()
        assert staff_profile.is_hidden is False


class TestEmploymentEntryPermissions:
    """Employment entry create, update and delete"""

    def _create_url(self, profile):
        return users_urls.path("profiles", profile.id, "employment_entries")

    def _detail_url(self, entry):
        return users_urls.path("employment_entries", entry.id)

    def test_owner_can_create(self, api_client, user, staff_profile):
        api_client.force_authenticate(user=user)
        response = api_client.post(
            self._create_url(staff_profile), EMPLOYMENT_PAYLOAD, format="json"
        )
        assert response.status_code == status.HTTP_201_CREATED

    def test_unrelated_user_cannot_create(self, api_client, other_user, staff_profile):
        api_client.force_authenticate(user=other_user)
        response = api_client.post(
            self._create_url(staff_profile), EMPLOYMENT_PAYLOAD, format="json"
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert not EmploymentEntry.objects.filter(public_profile=staff_profile).exists()

    def test_superuser_can_create(self, api_client, superuser, staff_profile):
        api_client.force_authenticate(user=superuser)
        response = api_client.post(
            self._create_url(staff_profile), EMPLOYMENT_PAYLOAD, format="json"
        )
        assert response.status_code == status.HTTP_201_CREATED

    def test_anonymous_cannot_create(self, api_client, staff_profile):
        response = api_client.post(
            self._create_url(staff_profile), EMPLOYMENT_PAYLOAD, format="json"
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_create_ignores_body_profile(
        self, api_client, user, staff_profile, other_profile
    ):
        """The URL profile is used, never a public_profile supplied in the body."""
        api_client.force_authenticate(user=user)
        response = api_client.post(
            self._create_url(staff_profile),
            {**EMPLOYMENT_PAYLOAD, "public_profile": other_profile.id},
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED
        entry = EmploymentEntry.objects.get(pk=response.data["id"])
        assert entry.public_profile_id == staff_profile.id

    def test_owner_can_update(self, api_client, user, employment_entry):
        api_client.force_authenticate(user=user)
        response = api_client.put(
            self._detail_url(employment_entry),
            {"position_title": "Lead"},
            format="json",
        )
        assert response.status_code == status.HTTP_202_ACCEPTED

    def test_unrelated_user_cannot_update(
        self, api_client, other_user, employment_entry
    ):
        api_client.force_authenticate(user=other_user)
        original = employment_entry.position_title
        response = api_client.put(
            self._detail_url(employment_entry),
            {"position_title": "Lead"},
            format="json",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        employment_entry.refresh_from_db()
        assert employment_entry.position_title == original

    def test_superuser_can_update(self, api_client, superuser, employment_entry):
        api_client.force_authenticate(user=superuser)
        response = api_client.put(
            self._detail_url(employment_entry),
            {"position_title": "Lead"},
            format="json",
        )
        assert response.status_code == status.HTTP_202_ACCEPTED

    def test_anonymous_cannot_update(self, api_client, employment_entry):
        response = api_client.put(
            self._detail_url(employment_entry),
            {"position_title": "Lead"},
            format="json",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_owner_cannot_reassign_entry(
        self, api_client, user, staff_profile, other_profile, employment_entry
    ):
        """public_profile in the body is ignored on update."""
        api_client.force_authenticate(user=user)
        response = api_client.put(
            self._detail_url(employment_entry),
            {"public_profile": other_profile.id, "position_title": "Lead"},
            format="json",
        )
        assert response.status_code == status.HTTP_202_ACCEPTED
        employment_entry.refresh_from_db()
        assert employment_entry.public_profile_id == staff_profile.id
        assert employment_entry.position_title == "Lead"

    def test_superuser_cannot_reassign_entry(
        self, api_client, superuser, staff_profile, other_profile, employment_entry
    ):
        api_client.force_authenticate(user=superuser)
        api_client.put(
            self._detail_url(employment_entry),
            {"public_profile": other_profile.id},
            format="json",
        )
        employment_entry.refresh_from_db()
        assert employment_entry.public_profile_id == staff_profile.id

    def test_owner_can_delete(self, api_client, user, employment_entry):
        api_client.force_authenticate(user=user)
        response = api_client.delete(self._detail_url(employment_entry))
        assert response.status_code == status.HTTP_204_NO_CONTENT

    def test_unrelated_user_cannot_delete(
        self, api_client, other_user, employment_entry
    ):
        api_client.force_authenticate(user=other_user)
        response = api_client.delete(self._detail_url(employment_entry))
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert EmploymentEntry.objects.filter(pk=employment_entry.pk).exists()

    def test_superuser_can_delete(self, api_client, superuser, employment_entry):
        api_client.force_authenticate(user=superuser)
        response = api_client.delete(self._detail_url(employment_entry))
        assert response.status_code == status.HTTP_204_NO_CONTENT

    def test_anonymous_cannot_delete(self, api_client, employment_entry):
        response = api_client.delete(self._detail_url(employment_entry))
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert EmploymentEntry.objects.filter(pk=employment_entry.pk).exists()


class TestEducationEntryPermissions:
    """Education entry create, update and delete"""

    def _create_url(self, profile):
        return users_urls.path("profiles", profile.id, "education_entries")

    def _detail_url(self, entry):
        return users_urls.path("education_entries", entry.id)

    def test_owner_can_create(self, api_client, user, staff_profile):
        api_client.force_authenticate(user=user)
        response = api_client.post(
            self._create_url(staff_profile), EDUCATION_PAYLOAD, format="json"
        )
        assert response.status_code == status.HTTP_201_CREATED

    def test_unrelated_user_cannot_create(self, api_client, other_user, staff_profile):
        api_client.force_authenticate(user=other_user)
        response = api_client.post(
            self._create_url(staff_profile), EDUCATION_PAYLOAD, format="json"
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert not EducationEntry.objects.filter(public_profile=staff_profile).exists()

    def test_superuser_can_create(self, api_client, superuser, staff_profile):
        api_client.force_authenticate(user=superuser)
        response = api_client.post(
            self._create_url(staff_profile), EDUCATION_PAYLOAD, format="json"
        )
        assert response.status_code == status.HTTP_201_CREATED

    def test_anonymous_cannot_create(self, api_client, staff_profile):
        response = api_client.post(
            self._create_url(staff_profile), EDUCATION_PAYLOAD, format="json"
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_create_ignores_body_profile(
        self, api_client, user, staff_profile, other_profile
    ):
        api_client.force_authenticate(user=user)
        response = api_client.post(
            self._create_url(staff_profile),
            {**EDUCATION_PAYLOAD, "public_profile": other_profile.id},
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED
        entry = EducationEntry.objects.get(pk=response.data["id"])
        assert entry.public_profile_id == staff_profile.id

    def test_owner_can_update(self, api_client, user, education_entry):
        api_client.force_authenticate(user=user)
        response = api_client.put(
            self._detail_url(education_entry), {"institution": "Curtin"}, format="json"
        )
        assert response.status_code == status.HTTP_202_ACCEPTED

    def test_unrelated_user_cannot_update(
        self, api_client, other_user, education_entry
    ):
        api_client.force_authenticate(user=other_user)
        original = education_entry.institution
        response = api_client.put(
            self._detail_url(education_entry), {"institution": "Curtin"}, format="json"
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        education_entry.refresh_from_db()
        assert education_entry.institution == original

    def test_superuser_can_update(self, api_client, superuser, education_entry):
        api_client.force_authenticate(user=superuser)
        response = api_client.put(
            self._detail_url(education_entry), {"institution": "Curtin"}, format="json"
        )
        assert response.status_code == status.HTTP_202_ACCEPTED

    def test_anonymous_cannot_update(self, api_client, education_entry):
        response = api_client.put(
            self._detail_url(education_entry), {"institution": "Curtin"}, format="json"
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_owner_cannot_reassign_entry(
        self, api_client, user, staff_profile, other_profile, education_entry
    ):
        """public_profile in the body is ignored on update."""
        api_client.force_authenticate(user=user)
        response = api_client.put(
            self._detail_url(education_entry),
            {"public_profile": other_profile.id, "institution": "Curtin"},
            format="json",
        )
        assert response.status_code == status.HTTP_202_ACCEPTED
        education_entry.refresh_from_db()
        assert education_entry.public_profile_id == staff_profile.id
        assert education_entry.institution == "Curtin"

    def test_superuser_cannot_reassign_entry(
        self, api_client, superuser, staff_profile, other_profile, education_entry
    ):
        api_client.force_authenticate(user=superuser)
        api_client.put(
            self._detail_url(education_entry),
            {"public_profile": other_profile.id},
            format="json",
        )
        education_entry.refresh_from_db()
        assert education_entry.public_profile_id == staff_profile.id

    def test_owner_can_delete(self, api_client, user, education_entry):
        api_client.force_authenticate(user=user)
        response = api_client.delete(self._detail_url(education_entry))
        assert response.status_code == status.HTTP_204_NO_CONTENT

    def test_unrelated_user_cannot_delete(
        self, api_client, other_user, education_entry
    ):
        api_client.force_authenticate(user=other_user)
        response = api_client.delete(self._detail_url(education_entry))
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert EducationEntry.objects.filter(pk=education_entry.pk).exists()

    def test_superuser_can_delete(self, api_client, superuser, education_entry):
        api_client.force_authenticate(user=superuser)
        response = api_client.delete(self._detail_url(education_entry))
        assert response.status_code == status.HTTP_204_NO_CONTENT

    def test_anonymous_cannot_delete(self, api_client, education_entry):
        response = api_client.delete(self._detail_url(education_entry))
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert EducationEntry.objects.filter(pk=education_entry.pk).exists()
