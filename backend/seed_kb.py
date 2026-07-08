"""Seed countries + universities knowledge base."""
import asyncio
import os
import uuid
from pathlib import Path
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient

load_dotenv(Path(__file__).parent / ".env")
db = AsyncIOMotorClient(os.environ['MONGO_URL'])[os.environ['DB_NAME']]

COUNTRIES = [
    {"code": "UK", "name": "United Kingdom", "flag": "🇬🇧", "avg_tuition_usd": 28000, "currency": "GBP",
     "visa_type": "Student Visa (Tier 4)", "visa_fee_usd": 600, "psw_months": 24,
     "work_hours_per_week": 20, "scholarships": ["Chevening", "Commonwealth", "GREAT"],
     "intakes": ["September", "January"], "ielts_min": 6.5, "popular_courses": ["MSc CS", "MBA", "MSc Data Science"],
     "key_facts": "2-year Graduate Route visa for post-study work. Strong reputation in finance, AI, and creative industries."},
    {"code": "CA", "name": "Canada", "flag": "🇨🇦", "avg_tuition_usd": 22000, "currency": "CAD",
     "visa_type": "Study Permit", "visa_fee_usd": 110, "psw_months": 36,
     "work_hours_per_week": 24, "scholarships": ["Vanier", "Trudeau", "Provincial"],
     "intakes": ["September", "January", "May"], "ielts_min": 6.5, "popular_courses": ["MSc CS", "Engineering", "Business Analytics"],
     "key_facts": "Up to 3-year Post-Graduation Work Permit (PGWP). Clear PR pathway via Express Entry."},
    {"code": "AU", "name": "Australia", "flag": "🇦🇺", "avg_tuition_usd": 30000, "currency": "AUD",
     "visa_type": "Subclass 500", "visa_fee_usd": 450, "psw_months": 24,
     "work_hours_per_week": 24, "scholarships": ["Australia Awards", "Destination Australia"],
     "intakes": ["February", "July"], "ielts_min": 6.5, "popular_courses": ["MSc CS", "Nursing", "Engineering"],
     "key_facts": "2-4 year Temporary Graduate Visa (485). Strong demand in healthcare and tech."},
    {"code": "DE", "name": "Germany", "flag": "🇩🇪", "avg_tuition_usd": 3000, "currency": "EUR",
     "visa_type": "National Visa (Type D)", "visa_fee_usd": 80, "psw_months": 18,
     "work_hours_per_week": 20, "scholarships": ["DAAD", "Erasmus+"],
     "intakes": ["October", "April"], "ielts_min": 6.0, "popular_courses": ["MSc Engineering", "MSc CS", "MSc Mechatronics"],
     "key_facts": "Public universities are tuition-free. 18-month Job Seeker Visa after graduation."},
    {"code": "IE", "name": "Ireland", "flag": "🇮🇪", "avg_tuition_usd": 20000, "currency": "EUR",
     "visa_type": "Stamp 2 Student Visa", "visa_fee_usd": 70, "psw_months": 24,
     "work_hours_per_week": 20, "scholarships": ["Government of Ireland Scholarship"],
     "intakes": ["September", "January"], "ielts_min": 6.5, "popular_courses": ["MSc CS", "MSc Data Analytics", "MBA"],
     "key_facts": "EU access + English-speaking. Strong tech sector (Google, Meta, Apple HQs)."},
    {"code": "NZ", "name": "New Zealand", "flag": "🇳🇿", "avg_tuition_usd": 19000, "currency": "NZD",
     "visa_type": "Fee Paying Student Visa", "visa_fee_usd": 220, "psw_months": 36,
     "work_hours_per_week": 20, "scholarships": ["NZ Excellence Awards"],
     "intakes": ["February", "July"], "ielts_min": 6.0, "popular_courses": ["MSc IT", "Hospitality", "Agriculture"],
     "key_facts": "Up to 3-year post-study work visa. Strong PR pathway for skilled migrants."},
    {"code": "NL", "name": "Netherlands", "flag": "🇳🇱", "avg_tuition_usd": 15000, "currency": "EUR",
     "visa_type": "MVV + Residence Permit", "visa_fee_usd": 200, "psw_months": 12,
     "work_hours_per_week": 16, "scholarships": ["Holland Scholarship", "Orange Tulip"],
     "intakes": ["September", "February"], "ielts_min": 6.5, "popular_courses": ["MSc CS", "International Business", "MSc Design"],
     "key_facts": "1-year Orientation Year for graduates. English-taught programs widely available."},
    {"code": "US", "name": "United States", "flag": "🇺🇸", "avg_tuition_usd": 45000, "currency": "USD",
     "visa_type": "F-1 Student Visa", "visa_fee_usd": 350, "psw_months": 36,
     "work_hours_per_week": 20, "scholarships": ["Fulbright", "University Merit"],
     "intakes": ["August", "January"], "ielts_min": 7.0, "popular_courses": ["MS CS", "MBA", "MS Data Science"],
     "key_facts": "OPT up to 36 months for STEM. Top global universities and tech hubs."},
]

UNIS = [
    ("UK", "Imperial College London", "London", "MSc Computing", 38000, ["September"], "IELTS 7.0, GPA 3.5+", 10, "March 31"),
    ("UK", "University of Edinburgh", "Edinburgh", "MSc Data Science", 32000, ["September"], "IELTS 6.5, GPA 3.2+", 12, "April 30"),
    ("UK", "King's College London", "London", "MBA", 42000, ["September"], "IELTS 7.0, 3 yrs work exp", 8, "May 15"),
    ("CA", "University of Toronto", "Toronto", "MSc Applied Computing", 35000, ["September"], "IELTS 7.0, GPA 3.3+", 10, "January 15"),
    ("CA", "University of British Columbia", "Vancouver", "MSc Computer Science", 28000, ["September", "January"], "IELTS 6.5", 12, "December 15"),
    ("CA", "McGill University", "Montreal", "MBA", 45000, ["August"], "IELTS 7.0, GMAT 650+", 8, "April 1"),
    ("AU", "University of Melbourne", "Melbourne", "Master of Data Science", 42000, ["February", "July"], "IELTS 6.5", 12, "October 31"),
    ("AU", "UNSW Sydney", "Sydney", "Master of IT", 36000, ["February", "July"], "IELTS 6.5", 15, "November 30"),
    ("DE", "TU Munich", "Munich", "MSc Informatics", 3000, ["October"], "IELTS 6.5, strong CS background", 5, "May 31"),
    ("DE", "RWTH Aachen", "Aachen", "MSc Mechanical Engineering", 3000, ["October", "April"], "IELTS 6.0", 7, "March 1"),
    ("IE", "Trinity College Dublin", "Dublin", "MSc Computer Science", 25000, ["September"], "IELTS 6.5, GPA 3.0+", 10, "July 31"),
    ("IE", "University College Dublin", "Dublin", "MSc Business Analytics", 24000, ["September"], "IELTS 6.5", 12, "June 30"),
    ("NZ", "University of Auckland", "Auckland", "MSc Information Technology", 28000, ["February", "July"], "IELTS 6.5", 10, "November 1"),
    ("NL", "TU Delft", "Delft", "MSc Computer Science", 18000, ["September"], "IELTS 6.5, strong math", 8, "April 1"),
    ("NL", "University of Amsterdam", "Amsterdam", "MSc AI", 16000, ["September"], "IELTS 6.5", 10, "April 1"),
    ("US", "Carnegie Mellon University", "Pittsburgh", "MS Computer Science", 55000, ["August"], "TOEFL 100+, GPA 3.5+", 12, "December 8"),
    ("US", "NYU Stern", "New York", "MBA", 78000, ["September"], "TOEFL 105+, GMAT 720+", 5, "October 15"),
]

async def run():
    await db.countries.delete_many({})
    await db.universities.delete_many({})
    for c in COUNTRIES:
        c["id"] = str(uuid.uuid4())
        await db.countries.insert_one(c)
    for code, name, city, course, fee, intakes, req, comm, ddl in UNIS:
        await db.universities.insert_one({
            "id": str(uuid.uuid4()), "country_code": code, "name": name, "city": city,
            "course": course, "tuition_usd": fee, "intakes": intakes,
            "requirements": req, "commission_pct": comm, "deadline": ddl,
        })
    print(f"Seeded {len(COUNTRIES)} countries and {len(UNIS)} universities")

asyncio.run(run())
