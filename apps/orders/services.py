from uuid import uuid4
from django.conf import settings
def calculate_order_amounts(
    *,
    gross_amount_cents,
):
    platform_fee_cents = min(
        settings.PLATFORM_FEE_CENTS,
        gross_amount_cents,
    )

    organizer_net_cents = (
        gross_amount_cents
        - platform_fee_cents
    )

    return {
        "gross_amount_cents": gross_amount_cents,
        "platform_fee_cents": platform_fee_cents,
        "organizer_net_cents": organizer_net_cents,
    }
def _generate_ticket_code():
    return f"ticket_{uuid4().hex}"