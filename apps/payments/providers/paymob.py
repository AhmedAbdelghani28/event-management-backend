import hashlib
import hmac
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


DEFAULT_PAYMOB_BASE_URL = "https://accept.paymob.com"
DEFAULT_PAYMOB_SIMULATION_CHECKOUT_URL = (
    "http://localhost:8000/payments/simulated-checkout/"
)
DEFAULT_PAYMOB_TIMEOUT_SECONDS = 10
PAYMOB_TRANSACTION_HMAC_FIELD_PATHS = (
    ("amount_cents",),
    ("created_at",),
    ("currency",),
    ("error_occured",),
    ("has_parent_transaction",),
    ("id",),
    ("integration_id",),
    ("is_3d_secure",),
    ("is_auth",),
    ("is_capture",),
    ("is_refunded",),
    ("is_standalone_payment",),
    ("is_voided",),
    ("order", "id"),
    ("owner",),
    ("pending",),
    ("source_data", "pan"),
    ("source_data", "sub_type"),
    ("source_data", "type"),
    ("success",),
)


class PaymobClientError(Exception):
    pass


@dataclass(frozen=True)
class PaymobPaymentIntention:
    intention_id: str
    client_secret: str
    raw_response: dict[str, Any]


class PaymobClient:
    def __init__(
        self,
        *,
        secret_key=None,
        integration_id=None,
        base_url=None,
        timeout_seconds=DEFAULT_PAYMOB_TIMEOUT_SECONDS,
    ):
        self.secret_key = secret_key or settings.PAYMOB_SECRET_KEY
        self.integration_id = (
            integration_id
            or settings.PAYMOB_INTEGRATION_ID
        )
        self.base_url = (
            base_url
            or getattr(
                settings,
                "PAYMOB_BASE_URL",
                DEFAULT_PAYMOB_BASE_URL,
            )
        ).rstrip("/")
        self.timeout_seconds = timeout_seconds

        if not self.secret_key:
            raise ImproperlyConfigured(
                "PAYMOB_SECRET_KEY is required."
            )

        if not self.integration_id:
            raise ImproperlyConfigured(
                "PAYMOB_INTEGRATION_ID is required."
            )

    def create_payment_intention(
        self,
        *,
        amount_cents,
        currency,
        merchant_reference,
        billing_data,
        customer,
        items,
        extras=None,
    ):
        payload = {
            "amount": amount_cents,
            "currency": currency,
            "payment_methods": [int(self.integration_id)],
            "items": items,
            "billing_data": billing_data,
            "customer": customer,
            "special_reference": merchant_reference,
            "extras": extras or {},
        }

        response = requests.post(
            f"{self.base_url}/v1/intention/",
            headers={
                "Authorization": f"Token {self.secret_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=self.timeout_seconds,
        )

        if not response.ok:
            raise PaymobClientError(
                "Paymob intention creation failed "
                f"with status {response.status_code}: {response.text}"
            )

        try:
            response_data = response.json()
        except ValueError as exc:
            raise PaymobClientError(
                "Paymob intention response was not valid JSON."
            ) from exc

        client_secret = response_data.get("client_secret")

        if not client_secret:
            raise PaymobClientError(
                "Paymob intention response did not include client_secret."
            )

        intention_id = str(
            response_data.get("id")
            or response_data.get("intention_id")
            or ""
        )

        return PaymobPaymentIntention(
            intention_id=intention_id,
            client_secret=client_secret,
            raw_response=response_data,
        )


class SimulatedPaymobClient:
    def create_payment_intention(
        self,
        *,
        amount_cents,
        currency,
        merchant_reference,
        billing_data,
        customer,
        items,
        extras=None,
    ):
        intention_id = f"simulated-{merchant_reference}"
        client_secret = f"simulated_client_secret_{merchant_reference}"

        return PaymobPaymentIntention(
            intention_id=intention_id,
            client_secret=client_secret,
            raw_response={
                "id": intention_id,
                "client_secret": client_secret,
                "amount": amount_cents,
                "currency": currency,
                "special_reference": merchant_reference,
                "billing_data": billing_data,
                "customer": customer,
                "items": items,
                "extras": extras or {},
                "simulated": True,
            },
        )


def build_unified_checkout_url(
    *,
    client_secret,
    public_key=None,
    base_url=None,
):
    if not client_secret:
        raise PaymobClientError(
            "Paymob client_secret is required."
        )

    if settings.PAYMOB_SIMULATION_MODE:
        simulation_checkout_url = getattr(
            settings,
            "PAYMOB_SIMULATION_CHECKOUT_URL",
            DEFAULT_PAYMOB_SIMULATION_CHECKOUT_URL,
        ).rstrip("/")
        query_string = urlencode(
            {
                "clientSecret": client_secret,
                "simulated": "true",
            }
        )
        return f"{simulation_checkout_url}/?{query_string}"

    resolved_public_key = public_key or settings.PAYMOB_PUBLIC_KEY

    if not resolved_public_key:
        raise ImproperlyConfigured(
            "PAYMOB_PUBLIC_KEY is required."
        )

    resolved_base_url = (
        base_url
        or getattr(
            settings,
            "PAYMOB_BASE_URL",
            DEFAULT_PAYMOB_BASE_URL,
        )
    ).rstrip("/")

    query_string = urlencode(
        {
            "publicKey": resolved_public_key,
            "clientSecret": client_secret,
        }
    )

    return f"{resolved_base_url}/unifiedcheckout/?{query_string}"


def _get_nested_value(data, path):
    value = data

    for key in path:
        if not isinstance(value, dict):
            return ""

        value = value.get(key, "")

    return value


def _format_hmac_value(value):
    if value is None:
        return ""

    if isinstance(value, bool):
        return str(value).lower()

    return str(value)


def compute_transaction_hmac(
    *,
    payload,
    hmac_secret=None,
):
    secret = hmac_secret or settings.PAYMOB_HMAC_SECRET

    if not secret:
        raise ImproperlyConfigured(
            "PAYMOB_HMAC_SECRET is required."
        )

    transaction = payload.get("obj", payload)

    concatenated_values = "".join(
        _format_hmac_value(
            _get_nested_value(
                transaction,
                field_path,
            )
        )
        for field_path in PAYMOB_TRANSACTION_HMAC_FIELD_PATHS
    )

    return hmac.new(
        secret.encode(),
        concatenated_values.encode(),
        hashlib.sha512,
    ).hexdigest()


def verify_transaction_hmac(
    *,
    payload,
    received_hmac,
    hmac_secret=None,
):
    if not received_hmac:
        return False

    computed_hmac = compute_transaction_hmac(
        payload=payload,
        hmac_secret=hmac_secret,
    )

    return hmac.compare_digest(
        computed_hmac,
        received_hmac,
    )
