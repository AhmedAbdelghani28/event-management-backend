from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.platypus import (
    SimpleDocTemplate,
    Table,
    TableStyle,
)


def build_organizer_order_details_pdf(*, details):
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=landscape(letter),
        title="Organizer Order Details",
    )

    rows = [
        [
            "Order ID",
            "Event",
            "Ticket Type",
            "Customer",
            "Qty",
            "Gross",
            "Fee",
            "Net",
            "Payment",
        ]
    ]

    for detail in details:
        rows.append(
            [
                detail["order_id"],
                detail["event_title"],
                detail["ticket_type_name"],
                detail["customer_username"],
                detail["quantity"],
                detail["gross_amount_cents"],
                detail["platform_fee_cents"],
                detail["organizer_net_cents"],
                detail["payment_status"],
            ]
        )

    table = Table(rows, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )

    document.build([table])
    return buffer.getvalue()
