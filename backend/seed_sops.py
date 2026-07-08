"""Seed SOPs + default routing rule."""
import asyncio
import os
import uuid
from pathlib import Path
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient

load_dotenv(Path(__file__).parent / ".env")
db = AsyncIOMotorClient(os.environ['MONGO_URL'])[os.environ['DB_NAME']]

SOPS = [
    ("Visa Application Checklist — UK", "checklist", "visa", [
        "Valid passport (min 6 months)", "CAS letter from university", "Financial proof (28-day rule)",
        "ATAS certificate (if applicable)", "Tuberculosis test", "IELTS/UKVI score report",
        "Academic transcripts", "Statement of Purpose", "Visa fee + IHS surcharge paid",
    ], "Use this 9-point checklist before any Tier 4 UK student visa application. Estimated turnaround: 3 weeks."),
    ("Visa Application Checklist — Canada", "checklist", "visa", [
        "Letter of Acceptance from DLI", "GIC of CAD 10,000+", "Provincial Attestation Letter (PAL)",
        "Biometrics appointment", "Medical exam (if from listed country)", "Police clearance certificate",
        "Statement of Purpose", "Proof of tuition paid (1st year)", "IELTS 6.5+ score",
    ], "Updated 2026 — includes PAL requirement. PGWP eligibility verified before submission."),
    ("Application Quality Audit", "audit", "applying", [
        "All academic documents attested", "SOP reviewed by senior counsellor",
        "LORs from credible referees (signed + sealed)", "CV updated and tailored",
        "English test score valid (not expired)", "Application fee paid",
        "Portfolio attached (if required)", "Personal interview prepared",
    ], "Run before submitting any university application. Reduces rejection by ~30%."),
    ("Counsellor First Call Script", "training", "inquiry", [
        "Greeting + introduce self + agency (15 sec)",
        "Open question: 'What got you thinking about studying abroad?'",
        "Capture: course, country preference, budget, timeline",
        "Identify decision-maker (self / parents / spouse)",
        "Listen for objections: cost, safety, family, career",
        "Offer one quick value-add (scholarship info, country comparison)",
        "Lock next step: in-person meet or document collection",
    ], "Best-practice script for first-touch student calls. Aim: book a follow-up within 48 hours."),
    ("Offer Acceptance Workflow", "workflow", "offer", [
        "Verify offer conditions met (academic + English)",
        "Compare offers if multiple", "Calculate total cost (tuition + living + travel)",
        "Confirm scholarship/discount applied", "Pay tuition deposit",
        "Request CAS/I-20/CoE letter", "Begin visa documentation",
    ], "Standard workflow once a student receives an offer letter. Targets 14-day acceptance turnaround."),
    ("Re-engagement Playbook — Cold Leads", "playbook", "recovery", [
        "Pull list of cold + lost students (90d+ dormant)",
        "Sort by AI Recovery Score (descending)",
        "Generate AI WhatsApp/email scripts per student",
        "Send personalized re-engagement message",
        "Set 7-day follow-up reminder", "Update segment on response",
    ], "Use weekly to recover dormant pipeline. Combines Recovery Queue + AI Counsellor + Reminders."),
    ("Document Collection SOP", "checklist", "shortlisting", [
        "10th & 12th certificates + marksheets", "Bachelor's degree + transcripts (all semesters)",
        "Work experience letters (if applicable)", "English proficiency score",
        "Passport copy", "2 academic LORs + 1 professional LOR",
        "Updated CV", "SOP draft (counsellor to review)",
    ], "Master list of documents needed for most international applications."),
    ("Quality Score Rubric — SOPs", "audit", "applying", [
        "Hook in first 2 lines? (yes/no)", "Specific to chosen course/uni? (yes/no)",
        "Mentions long-term goal? (yes/no)", "Quantifiable achievements? (count)",
        "Under 1000 words? (yes/no)", "No grammar errors? (proofread)",
        "Authentic voice (not AI-generic)? (yes/no)", "Strong closing tying to career? (yes/no)",
    ], "Score every SOP draft against these 8 criteria. Min 6/8 before submission."),
]

async def run():
    await db.sops.delete_many({})
    for title, category, stage, checklist, summary in SOPS:
        await db.sops.insert_one({
            "id": str(uuid.uuid4()), "title": title, "category": category, "stage": stage,
            "checklist": checklist, "summary": summary,
        })

    # Default routing rule for the demo tenant
    tenant = await db.tenants.find_one({"name": "Global Edu Consultants"})
    if tenant:
        await db.routing_rules.delete_many({"tenant_id": tenant["id"]})
        await db.routing_rules.insert_one({
            "id": str(uuid.uuid4()), "tenant_id": tenant["id"],
            "strategy": "least_busy", "country_specialists": {},
        })
    print(f"Seeded {len(SOPS)} SOPs + default routing rule (least_busy)")

asyncio.run(run())
