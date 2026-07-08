"""Attach a phone number to the counsellor demo user for mobile-login testing."""
import asyncio
import os
from pathlib import Path
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient

load_dotenv(Path(__file__).parent / ".env")
db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]


# Demo phone numbers — counsellor has the WhatsApp-receiving number you can verify on.
# Update these if you want different test recipients.
DEMO_PHONES = {
    "counsellor@globaledu.io": "+918839911320",  # placeholder; user can re-link via UI
    "owner@globaledu.io":      "+918839911321",
    "manager@globaledu.io":    "+918839911322",
    "priya@globaledu.io":      "+918839911323",
    "admin@enrol.io":          "+918839911324",
}


async def run():
    for email, phone in DEMO_PHONES.items():
        res = await db.users.update_one(
            {"email": email},
            {"$set": {"phone": phone}},
        )
        print(f"  {email:30s} -> {phone}  (matched={res.matched_count})")


if __name__ == "__main__":
    asyncio.run(run())
