"""AI helpers (provider/model details stay server-side, never in UI copy).

`ai_counsellor_prompt` returns the per-task system prompt.
`compute_recovery_score(student)` returns {"score": int 0-100, "reason": str}.
"""
import json as _json
import re as _re

import anthropic

from core.config import ANTHROPIC_API_KEY, AI_MODEL, AI_MAX_TOKENS

_client = anthropic.AsyncAnthropic(api_key=ANTHROPIC_API_KEY)

# The ONLY AI failure text a user may ever see. Raw provider errors
# (invalid key, request_id, status codes) go to server logs only.
AI_UNAVAILABLE_MESSAGE = (
    "AI is temporarily unavailable. Please try again in a few minutes. "
    "If it keeps happening, contact support."
)

class UserMessage:    
    def __init__(self, text): self.text = text


# Five AI Counsellor tasks — /students/:id UI drawer
TASK_PROMPTS: dict[str, str] = {
    "recommend": (
        "You are an expert international education counsellor. Based on the student's profile, "
        "recommend 3 destination countries and 3 universities/programs that best match their budget, "
        "interests, and goals. Be concise, actionable, and explain WHY for each pick. Use bullet points."
    ),
    "whatsapp": (
        "Write a warm, personal WhatsApp re-engagement message (max 80 words) for this dormant student. "
        "Reference their specific country/course interest. End with a single clear call-to-action. "
        "Tone: friendly, human, not salesy. Output ONLY the message text."
    ),
    "email": (
        "Draft a re-engagement email (subject + body, 120-180 words) to this dormant student. "
        "Personalize using their profile. Offer value (free consultation, scholarship info). "
        "Format:\nSubject: ...\n\nBody:\n..."
    ),
    "objection": (
        "List the 3 most likely objections this student might raise (based on their profile, budget, "
        "country interest) and provide a confident, empathetic response to each. Format as Q/A pairs."
    ),
    "next_action": (
        "Recommend the single best next action a counsellor should take with this student right now, "
        "and why. Be specific (e.g., 'Call to discuss UK scholarships before March intake deadline'). "
        "Keep it under 60 words."
    ),
}


# Recovery scoring — strict JSON output
SCORE_SYSTEM = (
    "You are an enrollment conversion scoring model. Given a dormant student's profile, "
    "output STRICT JSON only (no prose, no markdown) in this exact shape: "
    '{"score": <integer 0-100>, "reason": "<one concise sentence>"}. '
    "Score factors: budget alignment with country, course-country fit, recency of contact, "
    "segment, stage progress."
)


def build_profile_block(student: dict) -> str:
    return (
        f"Student profile:\n"
        f"- Name: {student.get('full_name')}\n"
        f"- Country interest: {student.get('country_interest') or 'unspecified'}\n"
        f"- Course interest: {student.get('course_interest') or 'unspecified'}\n"
        f"- Budget (USD/year): {student.get('budget_usd') or 'unspecified'}\n"
        f"- Current segment: {student.get('segment')}\n"
        f"- Pipeline stage: {student.get('stage')}\n"
        f"- Last contact: {student.get('last_contact_at') or 'never'}\n"
        f"- Notes: {student.get('notes') or 'none'}\n"
    )


class _Chat:
    def __init__(self, system_msg): self._system = system_msg
    async def send_message(self, message):
        text = message.text if isinstance(message, UserMessage) else str(message)
        resp = await _client.messages.create(model=AI_MODEL, max_tokens=AI_MAX_TOKENS, system=self._system, messages=[{"role": "user", "content": text}])
        return "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")

def _new_chat(session_id, system_msg):
    return _Chat(system_msg)
    


async def run_counsellor_task(session_id: str, task: str, profile_text: str) -> str:
    """Fire a single AI call. Raises on failure — caller wraps in 502."""
    system_msg = TASK_PROMPTS[task]
    chat = _new_chat(session_id, system_msg)
    result = await chat.send_message(UserMessage(text=profile_text))
    return result if isinstance(result, str) else str(result)


async def compute_recovery_score(student: dict) -> dict:
    """LLM-scored 0-100 recovery score + one-line reason. Robust JSON parsing."""
    chat = _new_chat(f"score-{student['id']}", SCORE_SYSTEM)
    raw = await chat.send_message(UserMessage(text=(
        f"Name: {student.get('full_name')}\n"
        f"Country interest: {student.get('country_interest') or '—'}\n"
        f"Course: {student.get('course_interest') or '—'}\n"
        f"Budget USD/yr: {student.get('budget_usd') or '—'}\n"
        f"Segment: {student.get('segment')}\n"
        f"Stage: {student.get('stage')}\n"
        f"Last contact: {student.get('last_contact_at') or 'never'}\n"
        f"Notes: {student.get('notes') or 'none'}\n"
    )))
    text = raw if isinstance(raw, str) else str(raw)
    m = _re.search(r"\{[^{}]*\"score\"[^{}]*\}", text, _re.DOTALL)
    try:
        data = _json.loads(m.group(0) if m else text)
        score = int(max(0, min(100, data.get("score", 0))))
        reason = str(data.get("reason", ""))[:240]
    except Exception:
        nums = _re.findall(r"\b(\d{1,3})\b", text)
        score = int(nums[0]) if nums else 0
        score = max(0, min(100, score))
        reason = text[:240]
    return {"score": score, "reason": reason}


async def draft_reengagement_message(
    session_id: str,
    channel: str,
    fact_sheet: str,
) -> str:
    """Draft a re-routing re-engagement WhatsApp / email under strict fact
    constraints (no hallucinated universities / stats)."""
    if channel == "whatsapp":
        system_msg = (
            "You are an empathetic education counsellor drafting a personal WhatsApp message "
            "to re-engage a dormant student. HARD LIMIT: the message must be UNDER 80 WORDS. "
            "Count words before responding. Be warm, end with ONE clear call-to-action "
            "(a 15-minute call). Use ONLY the facts in the FACT SHEET — never invent "
            "universities, statistics, visa rates, tuition, or deadlines. "
            "Output ONLY the message text, no preamble."
        )
    else:
        system_msg = (
            "You are an empathetic education counsellor drafting a re-engagement email "
            "to a dormant student. Format: Subject line on first line, then blank line, then body. "
            "Body 120-180 words, warm but professional, end with ONE clear call-to-action. "
            "Use ONLY the facts in the FACT SHEET — never invent universities, statistics, "
            "visa rates, tuition, or deadlines. Output ONLY 'Subject: …' then the body."
        )
    chat = _new_chat(session_id, system_msg)
    result = await chat.send_message(UserMessage(text=fact_sheet))
    return result if isinstance(result, str) else str(result)
