from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIRequestFactory
from .permissions import IsCustomer, IsOrganizer, IsSupport
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIRequestFactory, APITestCase
User = get_user_model()


class IsCustomerPermissionTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.permission = IsCustomer()

    def test_customer_is_allowed(self):
        user = User.objects.create_user(
            username="customer",
            role=User.Role.CUSTOMER,
        )

        request = self.factory.get("/")
        request.user = user

        self.assertTrue(
            self.permission.has_permission(request, None)
        )

    def test_organizer_is_denied(self):
        user = User.objects.create_user(
            username="organizer",
            role=User.Role.ORGANIZER,
        )

        request = self.factory.get("/")
        request.user = user

        self.assertFalse(
            self.permission.has_permission(request, None)
        )
class IsOrganizerPermissionTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.permission = IsOrganizer()

    def test_organizer_is_allowed(self):
        user = User.objects.create_user(
            username="organizer",
            role=User.Role.ORGANIZER,
        )

        request = self.factory.get("/")
        request.user = user

        self.assertTrue(
            self.permission.has_permission(request, None)
        )

    def test_customer_is_denied(self):
        user = User.objects.create_user(
            username="customer",
            role=User.Role.CUSTOMER,
        )

        request = self.factory.get("/")
        request.user = user

        self.assertFalse(
            self.permission.has_permission(request, None)
        )
class IsSupportPermissionTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.permission = IsSupport()

    def test_support_is_allowed(self):
        user = User.objects.create_user(
            username="support",
            role=User.Role.SUPPORT,
        )

        request = self.factory.get("/")
        request.user = user

        self.assertTrue(
            self.permission.has_permission(request, None)
        )

    def test_customer_is_denied(self):
        user = User.objects.create_user(
            username="customer",
            role=User.Role.CUSTOMER,
        )

        request = self.factory.get("/")
        request.user = user

        self.assertFalse(
            self.permission.has_permission(request, None)
        )
class MeEndpointTests(APITestCase):
    def test_unauthenticated_user_is_rejected(self):
        response = self.client.get(reverse("me"))

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )