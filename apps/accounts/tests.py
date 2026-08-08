from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIRequestFactory
from .permissions import IsCustomer, IsOrganizer, IsSupport
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIRequestFactory, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken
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

    def test_authenticated_user_receives_profile(self):
        user = User.objects.create_user(
            username="customer",
            email="customer@example.com",
            role=User.Role.CUSTOMER,
        )

        access_token = RefreshToken.for_user(user).access_token

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {access_token}"
        )

        response = self.client.get(reverse("me"))

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(response.data["username"], "customer")
        self.assertEqual(response.data["email"], "customer@example.com")
        self.assertEqual(response.data["role"], User.Role.CUSTOMER)
class JwtLoginEndpointTests(APITestCase):
    def test_valid_credentials_return_access_and_refresh_tokens(self):
        User.objects.create_user(
            username="customer",
            password="TestPass123!",
            role=User.Role.CUSTOMER,
        )

        response = self.client.post(
            reverse("token_obtain_pair"),
            {
                "username": "customer",
                "password": "TestPass123!",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_invalid_credentials_are_rejected(self):
        User.objects.create_user(
            username="customer",
            password="CorrectPass123!",
            role=User.Role.CUSTOMER,
        )

        response = self.client.post(
            reverse("token_obtain_pair"),
            {
                "username": "customer",
                "password": "WrongPass123!",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
class JwtRefreshEndpointTests(APITestCase):
    def test_valid_refresh_token_returns_new_access_token(self):
        user = User.objects.create_user(
            username="customer",
            password="TestPass123!",
            role=User.Role.CUSTOMER,
        )

        refresh_token = RefreshToken.for_user(user)

        response = self.client.post(
            reverse("token_refresh"),
            {
                "refresh": str(refresh_token),
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertIn("access", response.data)