"""Seed demo data (local/dev only).

Destructive: wipes tenants/users/students. Refuses to run unless
SEED_CONFIRM_DESTRUCTIVE=wipe-and-reseed and every seed password is
supplied via environment (SEED_ADMIN_PASSWORD, SEED_OWNER_PASSWORD,
SEED_COUNSELLOR_PASSWORD, SEED_MANAGER_PASSWORD). No default passwords.
"""
import asyncio
import os
import uuid
import random
import bcrypt
from datetime import datetime, timezone, timedelta
from pathlib import Path
from dotenv import load_dotenv
from pymongo import AsyncMongoClient

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

client = AsyncMongoClient(os.environ['MONGO_URL'])
db = client[os.environ['DB_NAME']]


def now_iso(offset_days=0):
    return (datetime.now(timezone.utc) + timedelta(days=offset_days)).isoformat()


def hp(pw):
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


FIRST_NAMES = ["Aarav", "Priya", "Rohan", "Sneha", "Vikram", "Ananya", "Karan", "Ishita",
               "Aditya", "Meera", "Rahul", "Diya", "Arjun", "Kavya", "Siddharth", "Tara",
               "Nikhil", "Riya", "Yash", "Pooja", "Mohammed", "Fatima", "Ahmed", "Zara"]
LAST_NAMES = ["Sharma", "Patel", "Khan", "Singh", "Kumar", "Reddy", "Gupta", "Verma",
              "Mehta", "Nair", "Iyer", "Joshi", "Das", "Kapoor"]
COUNTRIES = ["United Kingdom", "Canada", "Australia", "Germany", "Ireland",
             "New Zealand", "Netherlands", "United States", "France"]
COURSES = ["MSc Computer Science", "MBA", "MSc Data Science", "MSc Finance",
           "BSc Engineering", "MSc Cybersecurity", "MA Marketing", "MSc Nursing",
           "MSc AI & ML", "BSc Business Analytics"]
SEGMENTS = ["hot", "warm", "cold", "cold", "lost", "warm", "cold"]  # weighted dormant
STAGES = ["inquiry", "inquiry", "shortlisting", "applying", "applying", "offer", "visa", "enrolled"]
NOTES = [
    "Wanted September intake. Hasn't responded in 4 months.",
    "Concerned about tuition costs. Asked about scholarships.",
    "Parent involved in decision-making. Needs reassurance on ROI.",
    "Originally interested in US but visa concerns surfaced.",
    "Strong academics (8.4 CGPA). High potential, just went quiet.",
    "Family background in IT; budget flexible.",
    "Had application drafted but never submitted.",
    "Comparing UK vs Canada. Decision pending.",
    "Asked for STEM program with PSW options.",
    "Looking for January intake instead of Sept.",
]


def _require_seed_env():
    if os.environ.get("SEED_CONFIRM_DESTRUCTIVE") != "wipe-and-reseed":
        raise SystemExit("Refusing destructive seed: set SEED_CONFIRM_DESTRUCTIVE=wipe-and-reseed explicitly.")
    passwords = {}
    for key in ("SEED_ADMIN_PASSWORD", "SEED_OWNER_PASSWORD",
                "SEED_COUNSELLOR_PASSWORD", "SEED_MANAGER_PASSWORD"):
        value = os.environ.get(key, "")
        if len(value) < 12:
            raise SystemExit(f"Refusing seed: {key} must be set (>=12 chars) in environment.")
        passwords[key] = value
    return passwords


async def run():
    passwords = _require_seed_env()
    print("Wiping existing demo data...")
    await db.tenants.delete_many({})
    await db.users.delete_many({})
    await db.students.delete_many({})

    # Super admin
    sa_id = str(uuid.uuid4())
    await db.users.insert_one({
        "id": sa_id,
        "tenant_id": None,
        "email": "admin@enrol.io",
        "full_name": "Platform Admin",
        "role": "super_admin",
        "password_hash": hp(passwords["SEED_ADMIN_PASSWORD"]),
        "created_at": now_iso(),
    })

    # Demo agency
    tenant_id = str(uuid.uuid4())
    await db.tenants.insert_one({
        "id": tenant_id,
        "name": "Global Edu Consultants",
        "plan": "pro",
        "created_at": now_iso(-30),
    })

    owner_id = str(uuid.uuid4())
    await db.users.insert_one({
        "id": owner_id,
        "tenant_id": tenant_id,
        "email": "owner@globaledu.io",
        "full_name": "Anita Desai",
        "role": "agency_owner",
        "password_hash": hp(passwords["SEED_OWNER_PASSWORD"]),
        "created_at": now_iso(-30),
    })

    counsellor_id = str(uuid.uuid4())
    await db.users.insert_one({
        "id": counsellor_id,
        "tenant_id": tenant_id,
        "email": "counsellor@globaledu.io",
        "full_name": "Ravi Menon",
        "role": "counsellor",
        "password_hash": hp(passwords["SEED_COUNSELLOR_PASSWORD"]),
        "created_at": now_iso(-25),
    })

    counsellor2_id = str(uuid.uuid4())
    await db.users.insert_one({
        "id": counsellor2_id,
        "tenant_id": tenant_id,
        "email": "priya@globaledu.io",
        "full_name": "Priya Sharma",
        "role": "counsellor",
        "password_hash": hp(passwords["SEED_COUNSELLOR_PASSWORD"]),
        "created_at": now_iso(-20),
    })

    manager_id = str(uuid.uuid4())
    await db.users.insert_one({
        "id": manager_id,
        "tenant_id": tenant_id,
        "email": "manager@globaledu.io",
        "full_name": "Suresh Kumar",
        "role": "manager",
        "password_hash": hp(passwords["SEED_MANAGER_PASSWORD"]),
        "created_at": now_iso(-28),
    })

    counsellors = [
        (counsellor_id, "Ravi Menon"),
        (counsellor2_id, "Priya Sharma"),
    ]

    # 20 students - skewed toward dormant
    random.seed(42)
    students = []
    used_names = set()
    for i in range(20):
        while True:
            fn = random.choice(FIRST_NAMES)
            ln = random.choice(LAST_NAMES)
            name = f"{fn} {ln}"
            if name not in used_names:
                used_names.add(name)
                break
        seg = random.choice(SEGMENTS)
        stage = random.choice(STAGES) if seg != "lost" else "inquiry"
        last_contact_days = random.randint(60, 240) if seg in ["cold", "lost"] else random.randint(1, 21)
        # 80% assigned, 20% unassigned
        if random.random() < 0.8:
            assignee_id, assignee_name = random.choice(counsellors)
        else:
            assignee_id, assignee_name = None, None
        students.append({
            "id": str(uuid.uuid4()),
            "tenant_id": tenant_id,
            "full_name": name,
            "email": f"{fn.lower()}.{ln.lower()}@example.com",
            "phone": f"+91 9{random.randint(100000000, 999999999)}",
            "country_interest": random.choice(COUNTRIES),
            "course_interest": random.choice(COURSES),
            "budget_usd": random.choice([15000, 20000, 25000, 30000, 40000, 50000]),
            "segment": seg,
            "stage": stage,
            "notes": random.choice(NOTES),
            "source": random.choice(["website", "referral", "instagram", "education_fair"]),
            "assigned_to": assignee_id,
            "assigned_to_name": assignee_name,
            "last_contact_at": now_iso(-last_contact_days),
            "created_by": counsellor_id,
            "created_at": now_iso(-random.randint(30, 300)),
            "updated_at": now_iso(-last_contact_days),
            "timeline": [
                {"at": now_iso(-random.randint(30, 300)), "by": "Ravi Menon", "event": "Student created"},
                {"at": now_iso(-last_contact_days), "by": "Ravi Menon", "event": "Last contacted"},
            ],
        })
    await db.students.insert_many(students)

    print(f"✅ Seeded super_admin, 1 agency, 4 users, {len(students)} students")
    print("Seed users created; passwords are the SEED_*_PASSWORD values from your environment (not printed).")


if __name__ == "__main__":
    asyncio.run(run())
