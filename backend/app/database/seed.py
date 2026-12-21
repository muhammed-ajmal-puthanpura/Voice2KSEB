"""Fictional demo data for local development and tests.

IMPORTANT: every consumer, name, address and phone number below is invented.
No real KSEB consumer data is included in this repository. Demo billing
figures exist only so the agent can demonstrate bill-enquiry behaviour when no
authorized billing integration is configured.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import AdminUser, Complaint, ComplaintStatus, Consumer

DEMO_CONSUMERS: list[dict] = [
    {
        "consumer_number": "1150012345678",
        "name": "Anil Kumar",
        "registered_mobile": "9847012345",
        "email": "anil.kumar@example.com",
        "address": "Thayyil House, Pallikkunnu, Kannur",
        "section_office": "Kannur",
        "subdivision": "Kannur North",
        "connection_type": "domestic",
        "last_bill_amount": 1240,
        "last_payment_status": "pending",
    },
    {
        "consumer_number": "1150098765432",
        "name": "Fathima Beevi",
        "registered_mobile": "9895123456",
        "email": "fathima.beevi@example.com",
        "address": "Kallarakkal House, Thalassery, Kannur",
        "section_office": "Thalassery",
        "subdivision": "Thalassery",
        "connection_type": "domestic",
        "last_bill_amount": 860,
        "last_payment_status": "paid",
    },
    {
        "consumer_number": "1170055512345",
        "name": "Rajesh Menon",
        "registered_mobile": "9744001122",
        "email": "rajesh.menon@example.com",
        "address": "Sreelakshmi Nivas, Kalyanipuram, Kozhikode",
        "section_office": "Kozhikode",
        "subdivision": "Kozhikode West",
        "connection_type": "domestic",
        "last_bill_amount": 2310,
        "last_payment_status": "pending",
    },
    {
        "consumer_number": "1120044433221",
        "name": "Sujatha Nair",
        "registered_mobile": "9633998877",
        "email": "sujatha.nair@example.com",
        "address": "Ambady House, Vyttila, Ernakulam",
        "section_office": "Ernakulam",
        "subdivision": "Ernakulam South",
        "connection_type": "commercial",
        "last_bill_amount": 5480,
        "last_payment_status": "paid",
    },
    {
        "consumer_number": "1180077712345",
        "name": "Muhammed Ashraf",
        "registered_mobile": "9562112233",
        "email": "ashraf.m@example.com",
        "address": "Kizhakke Valappil, Tellicherry, Kannur",
        "section_office": "Thalassery",
        "subdivision": "Tellicherry",
        "connection_type": "domestic",
        "last_bill_amount": 1495,
        "last_payment_status": "pending",
    },
    {
        "consumer_number": "1140022233344",
        "name": "Deepa Krishnan",
        "registered_mobile": "9446778899",
        "email": "deepa.k@example.com",
        "address": "Puthenveedu, Karunagappally, Kollam",
        "section_office": "Karunagappally",
        "subdivision": "Kollam North",
        "connection_type": "agricultural",
        "last_bill_amount": 640,
        "last_payment_status": "paid",
    },
]


def seed_demo_data(db: Session, *, admin_email: str, admin_password: str) -> dict[str, int]:
    """Idempotently seed demo consumers, an admin user and one sample complaint."""
    created = {"consumers": 0, "admins": 0, "complaints": 0}
    now = datetime.now(timezone.utc)

    consumers: list[Consumer] = []
    for item in DEMO_CONSUMERS:
        existing = db.scalar(
            select(Consumer).where(Consumer.consumer_number == item["consumer_number"])
        )
        if existing:
            consumers.append(existing)
            continue
        consumer = Consumer(
            **item,
            last_bill_due_date=now + timedelta(days=9),
        )
        db.add(consumer)
        consumers.append(consumer)
        created["consumers"] += 1

    admin = db.scalar(select(AdminUser).where(AdminUser.email == admin_email))
    if not admin:
        db.add(
            AdminUser(
                email=admin_email,
                full_name="KSEB Demo Administrator",
                hashed_password=hash_password(admin_password),
                role="admin",
            )
        )
        created["admins"] += 1

    db.flush()

    if consumers and not db.scalar(select(Complaint).limit(1)):
        sample = Complaint(
            complaint_reference="KSEB-260101-000001",
            consumer_id=consumers[0].id,
            complaint_category="power_failure",
            complaint_description="No supply since last night in the whole street.",
            location="Pallikkunnu, Kannur",
            affects_multiple_households=True,
            priority="high",
            status=ComplaintStatus.IN_PROGRESS,
            section_office=consumers[0].section_office,
        )
        db.add(sample)
        created["complaints"] += 1

    db.commit()
    return created
