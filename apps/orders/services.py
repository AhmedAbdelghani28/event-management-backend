from uuid import uuid4


def _generate_ticket_code():
    return f"ticket_{uuid4().hex}"