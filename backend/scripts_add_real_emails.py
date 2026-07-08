"""One-off: attach real emails to demo students for SendGrid testing."""
import asyncio
import os
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient

load_dotenv(Path(__file__).parent / ".env")
client = AsyncIOMotorClient(os.environ['MONGO_URL'])
db = client[os.environ['DB_NAME']]

def now_iso(d=0):
    return (datetime.now(timezone.utc) + timedelta(days=d)).isoformat()

async def run():
    tenant = await db.tenants.find_one({"name": "Global Edu Consultants"})
    tid = tenant["id"]
    ravi = await db.users.find_one({"email": "counsellor@globaledu.io"})

    hot = await db.students.find_one({"tenant_id": tid, "segment": "hot"})
    warm = await db.students.find_one({"tenant_id": tid, "segment": "warm"})
    if hot:
        await db.students.update_one({"id": hot["id"]}, {"$set": {"email": "pradeep@studyscore.in"}})
        print(f"Hot:  {hot['full_name']} -> pradeep@studyscore.in")
    if warm:
        await db.students.update_one({"id": warm["id"]}, {"$set": {"email": "pradeep@studyscore.in"}})
        print(f"Warm: {warm['full_name']} -> pradeep@studyscore.in")

    existing = await db.students.find_one({"tenant_id": tid, "email": "mehabreja1993@gmail.com"})
    if existing:
        await db.students.delete_one({"id": existing["id"]})

    meha = {
        "id": str(uuid.uuid4()),
        "tenant_id": tid,
        "full_name": "Meha Breja",
        "email": "mehabreja1993@gmail.com",
        "phone": "+91 9876543210",
        "country_interest": "United Kingdom",
        "course_interest": "MSc Data Science",
        "budget_usd": 35000,
        "segment": "cold",
        "stage": "shortlisting",
        "notes": "Strong academic profile (8.6 CGPA). Went quiet after parent raised concerns about UK post-study work visa. Originally targeting Sept intake.",
        "source": "referral",
        "assigned_to": ravi["id"],
        "assigned_to_name": ravi["full_name"],
        "last_contact_at": now_iso(-120),
        "created_by": ravi["id"],
        "created_at": now_iso(-180),
        "updated_at": now_iso(-120),
        "timeline": [
            {"at": now_iso(-180), "by": ravi["full_name"], "event": "Student created"},
            {"at": now_iso(-160), "by": ravi["full_name"], "event": "Initial counselling call"},
            {"at": now_iso(-140), "by": ravi["full_name"], "event": "Shared UK university shortlist"},
            {"at": now_iso(-120), "by": ravi["full_name"], "event": "Last contacted - parent raised PSW visa concerns"},
        ],
    }
    await db.students.insert_one(meha)
    print("Cold: Meha Breja -> mehabreja1993@gmail.com (UK MSc Data Science, assigned to Ravi)")

    real = await db.students.find(
        {"tenant_id": tid, "email": {"$in": ["pradeep@studyscore.in", "mehabreja1993@gmail.com"]}},
        {"_id": 0, "full_name": 1, "email": 1, "segment": 1},
    ).to_list(10)
    print("\nReal-email students ready for SendGrid + WhatsApp testing:")
    for s in real:
        print(f"  - {s['full_name']:25s} | {s['segment']:5s} | {s['email']}")

asyncio.run(run())
