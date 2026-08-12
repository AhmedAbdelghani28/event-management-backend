from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


DEFAULT_PAYMOB_BASE_URL = "https://accept.paymob.com"
DEFAULT_PAYMOB_TIMEOUT_SECONDS = 10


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


def build_unified_checkout_url(
    *,
    client_secret,
    public_key=None,
    base_url=None,
):
    resolved_public_key = public_key or settings.PAYMOB_PUBLIC_KEY

    if not resolved_public_key:
        raise ImproperlyConfigured(
            "PAYMOB_PUBLIC_KEY is required."
        )

    if not client_secret:
        raise PaymobClientError(
            "Paymob client_secret is required."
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
