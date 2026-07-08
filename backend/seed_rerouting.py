"""Seed comprehensive consulting playbook for the Destination Re-Routing Engine.
Covers common stalled-application patterns and the required test case:
Canada + IT + Medium budget -> Ireland.
"""
import asyncio
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient

load_dotenv(Path(__file__).parent / '.env')
db = AsyncIOMotorClient(os.environ['MONGO_URL'])[os.environ['DB_NAME']]


def now_iso():
    return datetime.now(timezone.utc).isoformat()


DESTINATIONS = [
    {"country_name": "Ireland", "visa_approval_rate": 92.0,
     "tuition_range": "$18,000 - $28,000/yr", "post_study_work": "2 years (Stamp 1G)",
     "intake_months": ["September", "January"],
     "key_advantages": "EU member, English-speaking, strong tech and pharma hubs (Google, Meta, Pfizer HQs in Dublin), faster visa processing than UK/Canada.",
     "last_verified_date": "2026-01-15"},
    {"country_name": "Germany", "visa_approval_rate": 88.0,
     "tuition_range": "$0 - $3,500/yr (public unis)", "post_study_work": "18 months Job Seeker Visa",
     "intake_months": ["October", "April"],
     "key_advantages": "Tuition-free at public universities. Strong engineering, automotive and IT sector. Industrial internships built into most master's programs.",
     "last_verified_date": "2026-01-15"},
    {"country_name": "Netherlands", "visa_approval_rate": 90.0,
     "tuition_range": "$13,000 - $20,000/yr", "post_study_work": "1 year Orientation Year",
     "intake_months": ["September", "February"],
     "key_advantages": "English-taught programs widely available, strong international business culture, central location in Europe, high English fluency.",
     "last_verified_date": "2026-01-15"},
    {"country_name": "New Zealand", "visa_approval_rate": 85.0,
     "tuition_range": "$17,000 - $26,000/yr", "post_study_work": "3 years (depending on level)",
     "intake_months": ["February", "July"],
     "key_advantages": "Safer environment, easier PR pathway than Australia for many fields, lower cost of living than Sydney/Melbourne.",
     "last_verified_date": "2026-01-15"},
    {"country_name": "United Kingdom", "visa_approval_rate": 86.0,
     "tuition_range": "$22,000 - $35,000/yr", "post_study_work": "2 years Graduate Route",
     "intake_months": ["September", "January"],
     "key_advantages": "Globally recognised qualifications, large Indian student community, finance and creative industries, 1-year master's saves time and cost.",
     "last_verified_date": "2026-01-15"},
    {"country_name": "United States", "visa_approval_rate": 78.0,
     "tuition_range": "$35,000 - $65,000/yr", "post_study_work": "3 years STEM OPT (12 mo non-STEM)",
     "intake_months": ["August", "January"],
     "key_advantages": "Top global universities, highest salary ceilings, STEM 3-year OPT gives strong return on investment for IT/Engineering grads.",
     "last_verified_date": "2026-01-15"},
    {"country_name": "Australia", "visa_approval_rate": 84.0,
     "tuition_range": "$25,000 - $40,000/yr", "post_study_work": "2-4 years (Temporary Graduate 485)",
     "intake_months": ["February", "July"],
     "key_advantages": "Strong demand for healthcare, IT, engineering. Skilled migration pathway. Closer to India than UK/Canada (visa wise).",
     "last_verified_date": "2026-01-15"},
    {"country_name": "France", "visa_approval_rate": 87.0,
     "tuition_range": "$8,000 - $20,000/yr", "post_study_work": "12 months APS Visa",
     "intake_months": ["September", "January"],
     "key_advantages": "Strong business schools (HEC, INSEAD, ESSEC). Low tuition at public unis. English-taught grande ecole programs available.",
     "last_verified_date": "2026-01-15"},
    {"country_name": "Singapore", "visa_approval_rate": 82.0,
     "tuition_range": "$22,000 - $40,000/yr", "post_study_work": "1 year LTVP (limited)",
     "intake_months": ["August", "January"],
     "key_advantages": "Asia-Pacific business hub, NUS and NTU in global top-20, English-speaking, Indian community presence, strong fintech sector.",
     "last_verified_date": "2026-01-15"},
    {"country_name": "Malta", "visa_approval_rate": 89.0,
     "tuition_range": "$10,000 - $18,000/yr", "post_study_work": "9 months job-search visa",
     "intake_months": ["October", "February"],
     "key_advantages": "EU member, English-speaking, low tuition, growing fintech/iGaming/blockchain sector, easier visa than mainland EU.",
     "last_verified_date": "2026-01-15"},
]


RULES = [
    # === Canada origin (most common stalled bucket) ===
    {"original_destination": "Canada", "student_field": "IT", "budget_band": "Medium",
     "recommended_destination": "Ireland",
     "reasoning": "Canada IT applicants at the Medium budget band are seeing extended PGWP wait times and rising rejections under the 2024-26 cap. Ireland offers comparable tech-employer access (Google, Meta, Stripe EMEA HQ in Dublin), a higher visa approval rate, EU mobility, and tuition that fits the same budget. Strong fit for students whose original Canada plan stalled.",
     "objection_scripts": [
         {"objection": "But I really wanted Canada — won't Ireland be a step down?",
          "response": "Ireland's tech sector is denser per capita than Toronto. The same companies you'd target in Canada — Google, Meta, Stripe, Salesforce — have their EU headquarters in Dublin. You're not stepping down; you're switching to a 92% approval rate path."},
         {"objection": "Isn't Ireland more expensive than Canada?",
          "response": "Tuition is comparable — $18-28k vs Canada's $22-30k for similar programs. Living costs in Dublin are similar to Toronto. With the higher visa success rate, your total risk-adjusted cost is actually lower."},
         {"objection": "What about my PR / immigration plans?",
          "response": "Ireland gives you 2 years of Stamp 1G post-study work, plus you gain EU mobility — so the same degree opens the entire European Union job market, not just one country."},
     ]},
    {"original_destination": "Canada", "student_field": "IT", "budget_band": "Low",
     "recommended_destination": "Germany",
     "reasoning": "Low-budget Canada IT applicants are priced out by GIC + tuition. Germany's public universities charge $0-3,500/yr, English-taught MSc CS programs at TU Munich, RWTH Aachen, TU Berlin are world-class, and the 18-month Job Seeker Visa offers strong post-study runway.",
     "objection_scripts": [
         {"objection": "I'd have to learn German.",
          "response": "Most master's programs in CS are English-taught. A2-level German is enough for daily life — improves job prospects but not an admission barrier."},
     ]},
    {"original_destination": "Canada", "student_field": "IT", "budget_band": "High",
     "recommended_destination": "United States",
     "reasoning": "Canada IT applicants with High budget should consider the US for STEM OPT (3 years post-study work). Top CS programs at CMU, Georgia Tech, UIUC offer significantly stronger salary outcomes than Canadian equivalents at similar budget levels.",
     "objection_scripts": [
         {"objection": "But US visa is so unreliable.",
          "response": "F-1 student visa approval for Indian students is now ~78%. STEM OPT gives 3 years of work — by then you're in a stable employer-sponsored H-1B pipeline. Risk-adjusted, the ROI exceeds Canada."},
     ]},
    {"original_destination": "Canada", "student_field": "Engineering", "budget_band": "Low",
     "recommended_destination": "Germany",
     "reasoning": "Engineering students priced out of Canada by tuition and GIC requirements fit Germany perfectly. Public universities charge minimal tuition, engineering rankings (TU Munich, RWTH Aachen) match top Canadian schools, and the 18-month Job Seeker Visa gives time to land a role at BMW, Bosch, Siemens, etc.",
     "objection_scripts": [
         {"objection": "But I don't speak German.",
          "response": "Most master's programs in engineering are English-taught. You can pick up A2-level German alongside your studies — it's enough for daily life and improves job prospects, but it's not a barrier to admission."},
         {"objection": "Will employers in India recognise a German degree?",
          "response": "Germany's engineering reputation is globally elite — for Indian MNCs and global firms, a degree from TU Munich or RWTH carries the same or more weight than mid-tier Canadian schools."},
     ]},
    {"original_destination": "Canada", "student_field": "Engineering", "budget_band": "Medium",
     "recommended_destination": "Ireland",
     "reasoning": "Engineering Medium-budget profiles redirected from Canada find strong matches in Ireland for mechanical, biomedical and renewables — UCD, Trinity, UL host major employers (Intel, Boston Scientific, ESB Networks).",
     "objection_scripts": [
         {"objection": "Ireland feels small.",
          "response": "Ireland has more multinational engineering employers per capita than Canada. Intel Leixlip alone employs 5,000+ engineers."},
     ]},
    {"original_destination": "Canada", "student_field": "Business", "budget_band": "Medium",
     "recommended_destination": "Netherlands",
     "reasoning": "Canada business students priced/rejected can switch to the Netherlands — Rotterdam, Tilburg, Amsterdam Business School deliver top-50 global business education at ~$15-20k tuition, with English-only programs and a 1-year orientation visa.",
     "objection_scripts": [
         {"objection": "Does a Dutch MBA carry weight in India?",
          "response": "RSM and Amsterdam Business School are globally top-50. Indian and multinational employers absolutely recognise them — at a significantly lower price than UK/Canada."},
     ]},
    {"original_destination": "Canada", "student_field": "Medical", "budget_band": "Medium",
     "recommended_destination": "Ireland",
     "reasoning": "Canada nursing/health-sciences pathways are bottlenecked by provincial nominee delays. Ireland's HSE actively recruits Indian nurses, offers immediate visa sponsorship and a 2-year Stamp 1G post-study, with English-taught programs at Trinity and UCD.",
     "objection_scripts": [
         {"objection": "Is Irish nursing certification recognised internationally?",
          "response": "Yes — NMBI registration is recognised across the EU, UK, Australia and Middle East. Many graduates relocate after 2 years with full international mobility."},
     ]},
    {"original_destination": "Canada", "student_field": "Hospitality", "budget_band": "Medium",
     "recommended_destination": "New Zealand",
     "reasoning": "Hospitality candidates redirected from Canada find Le Cordon Bleu NZ and AUT programs with direct hotel-chain placements and a 3-year PSW.",
     "objection_scripts": []},

    # === UK origin (rising cost / Brexit-era doubt bucket) ===
    {"original_destination": "United Kingdom", "student_field": "Business", "budget_band": "Medium",
     "recommended_destination": "Netherlands",
     "reasoning": "UK MBA/business master's applicants at the Medium tier are facing post-Brexit cost spikes and shrinking PSW certainty. Netherlands offers English-taught business programs at ~40% lower tuition, Orientation Year for PSW, and central European employer access.",
     "objection_scripts": [
         {"objection": "Will a Dutch business degree have the same prestige as a UK one?",
          "response": "Rotterdam School of Management, Tilburg, and Amsterdam Business School all rank in the global top-50 for business. For an employer, that's equivalent prestige at a lower price point."},
     ]},
    {"original_destination": "United Kingdom", "student_field": "IT", "budget_band": "Medium",
     "recommended_destination": "Ireland",
     "reasoning": "UK IT applicants priced out by £30k+ tuition find Ireland near-identical for tech employers (Google, Meta, AWS Dublin HQs) at 40% lower cost AND a 2-year Stamp 1G post-study.",
     "objection_scripts": []},
    {"original_destination": "United Kingdom", "student_field": "Engineering", "budget_band": "Low",
     "recommended_destination": "Germany",
     "reasoning": "Low-budget UK Engineering applicants should switch to Germany — free public-uni tuition, world-class engineering reputation, and 18-month Job Seeker Visa for industry roles.",
     "objection_scripts": []},
    {"original_destination": "United Kingdom", "student_field": "Business", "budget_band": "High",
     "recommended_destination": "United States",
     "reasoning": "High-budget UK MBA applicants get more ROI from US Tier-1 (NYU Stern, Booth, Kellogg) — stronger salary outcomes, 3-year STEM OPT for STEM MBAs, US recruiting access.",
     "objection_scripts": []},

    # === US origin (visa-anxiety bucket) ===
    {"original_destination": "United States", "student_field": "Engineering", "budget_band": "Medium",
     "recommended_destination": "Canada",
     "reasoning": "Engineering applicants stalled by US F-1 anxiety can switch to Canada — Waterloo, UBC, McGill match US tier-2 schools, 3-year PGWP is more predictable, and the path to PR is cleaner.",
     "objection_scripts": []},
    {"original_destination": "United States", "student_field": "IT", "budget_band": "Medium",
     "recommended_destination": "Ireland",
     "reasoning": "Indian IT applicants who hesitated on US visa risk find Ireland's 92% visa rate and tech-employer density a more predictable path to a Big Tech career.",
     "objection_scripts": []},

    # === Australia origin (cost + visa-tightening bucket) ===
    {"original_destination": "Australia", "student_field": "Business", "budget_band": "Medium",
     "recommended_destination": "Singapore",
     "reasoning": "Australia business applicants find Singapore offers similar Asia-Pacific career outcomes (NUS, NTU in global top-20) at comparable cost with a 1-year LTVP post-study and stronger fintech/banking employer base.",
     "objection_scripts": []},
    {"original_destination": "Australia", "student_field": "Hospitality", "budget_band": "Medium",
     "recommended_destination": "New Zealand",
     "reasoning": "Hospitality candidates priced out of Sydney/Melbourne find equivalent hands-on programs in Auckland and Queenstown at lower cost, with a 3-year PSW and a clear skilled-migrant PR pathway.",
     "objection_scripts": [
         {"objection": "Australia has more brand recognition for hospitality.",
          "response": "Yes, but New Zealand's hospitality sector is growing 8% YoY, and Le Cordon Bleu NZ and AUT have direct industry placements with hotel groups operating across both countries."},
     ]},
    {"original_destination": "Australia", "student_field": "IT", "budget_band": "Low",
     "recommended_destination": "Malta",
     "reasoning": "Low-budget Australia IT applicants find Malta highly competitive — EU member, English-speaking, $10-18k tuition, and a fast-growing iGaming/blockchain/fintech sector hiring at scale.",
     "objection_scripts": []},
]


SHORTLISTS = [
    # Ireland - IT
    {"destination": "Ireland", "student_field": "IT", "university_name": "Trinity College Dublin",
     "program_type": "MSc Computer Science", "intake_deadline": "31 July 2026",
     "india_acceptance_notes": "Accepts 75% from top Indian universities; IELTS 6.5 overall.",
     "eligibility_summary": "Bachelor's in CS or related field with strong grades."},
    {"destination": "Ireland", "student_field": "IT", "university_name": "University College Dublin",
     "program_type": "MSc Business Analytics", "intake_deadline": "30 June 2026",
     "india_acceptance_notes": "Strong acceptance for Indian B.Tech graduates.",
     "eligibility_summary": "Bachelor's with quantitative coursework; IELTS 6.5."},
    {"destination": "Ireland", "student_field": "IT", "university_name": "Dublin City University",
     "program_type": "MSc Data Analytics", "intake_deadline": "15 August 2026",
     "india_acceptance_notes": "Recognises B.Tech, BCA, B.Sc IT from UGC-listed unis.",
     "eligibility_summary": "Bachelor's in CS/IT/Math; IELTS 6.5."},
    {"destination": "Ireland", "student_field": "IT", "university_name": "University of Limerick",
     "program_type": "MSc Software Engineering", "intake_deadline": "30 June 2026",
     "india_acceptance_notes": "Accepts 70%+ from Indian universities.",
     "eligibility_summary": "Bachelor's in CS or related; IELTS 6.5."},
    # Ireland - Engineering
    {"destination": "Ireland", "student_field": "Engineering", "university_name": "University College Dublin",
     "program_type": "MEng Biomedical Engineering", "intake_deadline": "30 June 2026",
     "india_acceptance_notes": "B.Tech from NIT/IIT/top private accepted.",
     "eligibility_summary": "Engineering bachelor's; IELTS 6.5."},
    {"destination": "Ireland", "student_field": "Engineering", "university_name": "Trinity College Dublin",
     "program_type": "MSc Mechanical Engineering", "intake_deadline": "31 July 2026",
     "india_acceptance_notes": "Strong acceptance for Indian mechanical grads.",
     "eligibility_summary": "B.Tech in Mechanical; IELTS 6.5."},
    # Ireland - Medical
    {"destination": "Ireland", "student_field": "Medical", "university_name": "Trinity College Dublin",
     "program_type": "MSc Nursing (Adult)", "intake_deadline": "15 May 2026",
     "india_acceptance_notes": "Indian BSc Nursing recognised; OET/IELTS 7.0 required.",
     "eligibility_summary": "BSc Nursing; clinical experience preferred."},
    {"destination": "Ireland", "student_field": "Medical", "university_name": "University College Dublin",
     "program_type": "MSc Public Health", "intake_deadline": "31 May 2026",
     "india_acceptance_notes": "MBBS/BDS/BSc graduates eligible.",
     "eligibility_summary": "Health-sciences bachelor's; IELTS 6.5."},

    # Germany - Engineering
    {"destination": "Germany", "student_field": "Engineering", "university_name": "TU Munich",
     "program_type": "MSc Mechanical Engineering", "intake_deadline": "31 May 2026",
     "india_acceptance_notes": "Requires APS certificate; IELTS 6.5 or TOEFL 88.",
     "eligibility_summary": "Bachelor's in engineering with strong math/physics."},
    {"destination": "Germany", "student_field": "Engineering", "university_name": "RWTH Aachen",
     "program_type": "MSc Automotive Engineering", "intake_deadline": "1 March 2026",
     "india_acceptance_notes": "APS required; accepts top-tier Indian engineering schools.",
     "eligibility_summary": "Bachelor's in mechanical/automotive engineering."},
    {"destination": "Germany", "student_field": "Engineering", "university_name": "TU Berlin",
     "program_type": "MSc Industrial Engineering", "intake_deadline": "31 March 2026",
     "india_acceptance_notes": "APS required.",
     "eligibility_summary": "Engineering bachelor's with relevant subjects."},
    # Germany - IT
    {"destination": "Germany", "student_field": "IT", "university_name": "TU Munich",
     "program_type": "MSc Informatics", "intake_deadline": "31 May 2026",
     "india_acceptance_notes": "APS required; strong CS background needed.",
     "eligibility_summary": "Bachelor's in CS; IELTS 6.5/TOEFL 88."},
    {"destination": "Germany", "student_field": "IT", "university_name": "TU Berlin",
     "program_type": "MSc Computer Science", "intake_deadline": "31 March 2026",
     "india_acceptance_notes": "APS + strong B.Tech CS.",
     "eligibility_summary": "Bachelor's in CS; IELTS 6.5."},
    {"destination": "Germany", "student_field": "IT", "university_name": "RWTH Aachen",
     "program_type": "MSc Data Science", "intake_deadline": "1 March 2026",
     "india_acceptance_notes": "APS required.",
     "eligibility_summary": "Bachelor's in CS/Math; IELTS 6.5."},

    # Netherlands - Business
    {"destination": "Netherlands", "student_field": "Business", "university_name": "Rotterdam School of Management",
     "program_type": "MSc International Management", "intake_deadline": "1 April 2026",
     "india_acceptance_notes": "GMAT 600+ preferred for Indian applicants.",
     "eligibility_summary": "Bachelor's, 1-2 years work experience preferred."},
    {"destination": "Netherlands", "student_field": "Business", "university_name": "Tilburg University",
     "program_type": "MSc Finance", "intake_deadline": "1 May 2026",
     "india_acceptance_notes": "Recognises Indian commerce bachelor's.",
     "eligibility_summary": "Bachelor's in business/economics/finance; IELTS 6.5."},
    {"destination": "Netherlands", "student_field": "Business", "university_name": "Amsterdam Business School",
     "program_type": "MSc Business Administration", "intake_deadline": "1 April 2026",
     "india_acceptance_notes": "GMAT preferred but waivable for strong applicants.",
     "eligibility_summary": "Bachelor's; IELTS 6.5."},
    # Netherlands - IT
    {"destination": "Netherlands", "student_field": "IT", "university_name": "TU Delft",
     "program_type": "MSc Computer Science", "intake_deadline": "1 April 2026",
     "india_acceptance_notes": "Strong math/CS background required.",
     "eligibility_summary": "Bachelor's in CS; IELTS 6.5."},
    {"destination": "Netherlands", "student_field": "IT", "university_name": "University of Amsterdam",
     "program_type": "MSc Artificial Intelligence", "intake_deadline": "1 April 2026",
     "india_acceptance_notes": "Math-heavy CS bachelor's required.",
     "eligibility_summary": "Bachelor's in CS/Math; IELTS 6.5."},

    # New Zealand - Hospitality
    {"destination": "New Zealand", "student_field": "Hospitality", "university_name": "AUT University",
     "program_type": "Master of International Hospitality Management", "intake_deadline": "1 November 2026",
     "india_acceptance_notes": "Accepts Indian hotel management diplomas + bachelor's.",
     "eligibility_summary": "Hospitality/business background; IELTS 6.5."},
    {"destination": "New Zealand", "student_field": "Hospitality", "university_name": "Le Cordon Bleu NZ",
     "program_type": "Diploma in Culinary Arts", "intake_deadline": "1 December 2026",
     "india_acceptance_notes": "12th + culinary interest sufficient.",
     "eligibility_summary": "12th class; IELTS 6.0."},

    # US - IT (high budget bucket)
    {"destination": "United States", "student_field": "IT", "university_name": "Carnegie Mellon University",
     "program_type": "MS Computer Science", "intake_deadline": "8 December 2025",
     "india_acceptance_notes": "Top Indian CS programs required; GRE strongly recommended.",
     "eligibility_summary": "Bachelor's in CS, GPA 3.5+; TOEFL 100+."},
    {"destination": "United States", "student_field": "IT", "university_name": "Georgia Tech",
     "program_type": "MS Computer Science (OMSCS)", "intake_deadline": "15 March 2026",
     "india_acceptance_notes": "Indian B.Tech CS widely accepted.",
     "eligibility_summary": "Bachelor's in CS; TOEFL 90+."},
    {"destination": "United States", "student_field": "IT", "university_name": "University of Illinois Urbana-Champaign",
     "program_type": "MS Computer Science", "intake_deadline": "15 December 2025",
     "india_acceptance_notes": "Strong acceptance for top Indian institutes.",
     "eligibility_summary": "Bachelor's in CS; GRE/TOEFL required."},

    # US - Business (high budget bucket)
    {"destination": "United States", "student_field": "Business", "university_name": "NYU Stern",
     "program_type": "MBA", "intake_deadline": "15 October 2025",
     "india_acceptance_notes": "GMAT 720+ for Indian applicants.",
     "eligibility_summary": "Bachelor's + 3-5 yrs work exp; TOEFL 105+."},
    {"destination": "United States", "student_field": "Business", "university_name": "University of Chicago Booth",
     "program_type": "MBA", "intake_deadline": "8 January 2026",
     "india_acceptance_notes": "Top Indian schools + GMAT 730+.",
     "eligibility_summary": "Bachelor's + strong work experience."},

    # Canada - Engineering (for US->Canada redirect)
    {"destination": "Canada", "student_field": "Engineering", "university_name": "University of Waterloo",
     "program_type": "MEng Electrical & Computer Engineering", "intake_deadline": "1 February 2026",
     "india_acceptance_notes": "Indian B.Tech with 75%+ widely accepted.",
     "eligibility_summary": "B.Tech in ECE/EEE; IELTS 7.0."},
    {"destination": "Canada", "student_field": "Engineering", "university_name": "University of British Columbia",
     "program_type": "MEng Mechanical", "intake_deadline": "15 December 2025",
     "india_acceptance_notes": "Indian engineering bachelor's accepted.",
     "eligibility_summary": "B.Tech Mechanical; IELTS 6.5."},

    # Singapore - Business
    {"destination": "Singapore", "student_field": "Business", "university_name": "NUS Business School",
     "program_type": "MSc Management", "intake_deadline": "31 March 2026",
     "india_acceptance_notes": "Top Indian colleges + GMAT preferred.",
     "eligibility_summary": "Bachelor's; IELTS 7.0."},
    {"destination": "Singapore", "student_field": "Business", "university_name": "NTU Nanyang Business School",
     "program_type": "MSc Finance", "intake_deadline": "31 January 2026",
     "india_acceptance_notes": "Strong quantitative bachelor's; GMAT 680+.",
     "eligibility_summary": "Bachelor's with quant; IELTS 7.0."},

    # Malta - IT (low budget bucket)
    {"destination": "Malta", "student_field": "IT", "university_name": "University of Malta",
     "program_type": "MSc Computer Science", "intake_deadline": "30 June 2026",
     "india_acceptance_notes": "Indian B.Tech CS accepted; IELTS 6.5.",
     "eligibility_summary": "Bachelor's in CS; IELTS 6.5."},
    {"destination": "Malta", "student_field": "IT", "university_name": "American University of Malta",
     "program_type": "MS Information Technology", "intake_deadline": "31 July 2026",
     "india_acceptance_notes": "Flexible admission; multiple intakes.",
     "eligibility_summary": "Bachelor's in CS/IT; IELTS 6.0."},
]


async def run():
    print("Seeding comprehensive Destination Re-Routing Engine data...")
    await db.destinations.delete_many({})
    await db.rerouting_rules.delete_many({})
    await db.university_shortlists.delete_many({})

    for d in DESTINATIONS:
        d["id"] = str(uuid.uuid4())
        d["created_at"] = now_iso()
        await db.destinations.insert_one(d)

    for r in RULES:
        r["id"] = str(uuid.uuid4())
        r["created_at"] = now_iso()
        await db.rerouting_rules.insert_one(r)

    for s in SHORTLISTS:
        s["id"] = str(uuid.uuid4())
        s["created_at"] = now_iso()
        await db.university_shortlists.insert_one(s)

    print(f"  + {len(DESTINATIONS)} destinations")
    print(f"  + {len(RULES)} re-routing rules (incl. Canada+IT+Medium -> Ireland)")
    print(f"  + {len(SHORTLISTS)} curated university shortlists")

    # Ensure the required test student exists
    tenant = await db.tenants.find_one({"name": "Global Edu Consultants"})
    if tenant:
        existing = await db.students.find_one({
            "tenant_id": tenant["id"], "full_name": "Rohan Verma (Re-Route Test)",
        })
        if existing:
            await db.students.delete_one({"id": existing["id"]})

        ravi = await db.users.find_one({"email": "counsellor@globaledu.io"})
        await db.students.insert_one({
            "id": str(uuid.uuid4()), "tenant_id": tenant["id"],
            "full_name": "Rohan Verma (Re-Route Test)",
            "email": "rohan.test@example.com", "phone": "+91 9876500000",
            "country_interest": "Canada", "course_interest": "MSc Computer Science",
            "budget_usd": 25000, "segment": "cold", "stage": "shortlisting",
            "notes": "Originally targeted Canada IT. Went dormant after PGWP/cap-related anxiety.",
            "source": "rerouting_test",
            "assigned_to": ravi["id"] if ravi else None,
            "assigned_to_name": ravi["full_name"] if ravi else None,
            "last_contact_at": now_iso(), "created_at": now_iso(), "updated_at": now_iso(),
            "timeline": [{"at": now_iso(), "by": "System", "event": "Test student created for Re-Routing Engine"}],
        })
        print("  + Test student 'Rohan Verma (Re-Route Test)' (Canada/IT/Medium $25k)")


if __name__ == "__main__":
    asyncio.run(run())
