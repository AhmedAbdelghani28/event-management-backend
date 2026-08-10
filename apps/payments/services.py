from django.core.exceptions import ValidationError


def _validate_payment_customer(
    *,
    reservation,
    customer,
):
    if customer.role != customer.Role.CUSTOMER:
        raise ValidationError(
            {"customer": "Only customers can start payments."}
        )

    if reservation.customer_id != customer.id:
        raise ValidationError(
            {
                "reservation":
                "You cannot start a payment for another customer's reservation."
            }
        )