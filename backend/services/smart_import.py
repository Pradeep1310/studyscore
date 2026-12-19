"""Smart student import: parse an agent's own sheet, guess the columns.

Agents keep leads in Excel/Google Sheets with their own headers, order and
extra columns ("Student Name", "Mobile No.", "Destination", "Remarks"...).
This module turns that mess into (headers, rows, suggested mapping) so the
UI can ask the agent to confirm instead of demanding our exact headers.

Parsing choices, deliberately dependency-free:
- CSV/TSV/semicolon/pipe text via the stdlib ``csv`` module (Sheets
  copy-paste arrives as TSV).
- .xlsx via stdlib ``zipfile`` + XML. An xlsx file is a zip of XML parts;
  the first worksheet + shared strings are all we need. No openpyxl/pandas
  dependency is added (pandas is in requirements but has no xlsx engine
  installed, and the frontend has no spreadsheet library either).

Everything here is pure/synchronous and unit-testable; DB concerns
(duplicates, plan cap, counsellor matching) live in the route.
"""
import csv
import io
import re
import zipfile
from datetime import datetime, timedelta
from typing import Optional
from xml.etree import ElementTree as ET

# Canonical import fields, in UI display order. ``assigned_to`` is special:
# its cell value is a counsellor name/email matched against tenant users.
IMPORT_FIELDS = [
    "full_name", "first_name", "last_name", "email", "phone",
    "country_interest", "course_interest",
    "budget_usd", "segment", "stage", "notes", "assigned_to",
    "date_of_birth", "source", "last_contact_at",
]

FIELD_LABELS = {
    "full_name": "Student name",
    "first_name": "First name (combined)",
    "last_name": "Last name (combined)",
    "email": "Email",
    "phone": "Phone / WhatsApp",
    "country_interest": "Country interest",
    "course_interest": "Course interest",
    "budget_usd": "Budget",
    "segment": "Segment (hot/warm/cold/lost)",
    "stage": "Stage / status",
    "notes": "Notes",
    "assigned_to": "Counsellor (assigned to)",
    "date_of_birth": "Date of birth",
    "source": "Source",
    "last_contact_at": "Last contacted date",
}

MAX_ROWS = 5000
MAX_FILE_BYTES = 5 * 1024 * 1024


def _norm_header(raw: str) -> str:
    """'Student_Name ' / 'Mobile No.' / 'E-Mail' -> 'student name' etc."""
    s = (raw or "").strip().lower()
    s = re.sub(r"[_\-./\\()\[\]:#]+", " ", s)
    s = re.sub(r"[^a-z0-9 ]+", "", s)
    return re.sub(r"\s+", " ", s).strip()


# Synonyms per field, compared against the normalised header. Order inside
# a field does not matter; field check order below does (counsellor email
# must win over plain email, etc.).
_SYNONYMS = {
    "assigned_to": {
        "assigned to", "assign to", "assignee", "counsellor", "counselor",
        "counsellor name", "counselor name", "counsellor email",
        "counselor email", "assigned counsellor", "assigned counselor",
        "handled by", "owner", "lead owner", "contact owner", "agent",
        "consultant", "assigned", "counsellor assigned", "assigned user",
        "assigned owner", "sales owner",
    },
    "full_name": {
        "full name", "name", "student name", "student", "candidate",
        "candidate name", "applicant", "applicant name", "lead name",
        "client name", "student full name", "prospect name",
        "contact name",
    },
    "first_name": {
        "first name", "firstname", "given name", "student first name",
    },
    "last_name": {
        "last name", "lastname", "surname", "family name",
        "student last name",
    },
    "email": {
        "email", "e mail", "email id", "email address", "student email",
        "mail", "mail id", "gmail",
    },
    "phone": {
        "phone", "phone number", "phone no", "mobile", "mobile number",
        "mobile no", "mobile phone", "contact number", "contact no",
        "whatsapp", "whatsapp number", "whatsapp no", "cell",
        "telephone", "student phone", "student mobile", "primary phone",
    },
    "country_interest": {
        "country interest", "country", "destination", "destination country",
        "interested country", "target country", "preferred country",
        "country preference", "study destination", "intake country",
        "country of interest", "desired country", "preferred destination",
    },
    "course_interest": {
        "course interest", "course", "program", "programme", "course name",
        "interested course", "target course", "preferred course",
        "degree", "major", "field of study", "subject", "desired course",
        "program interested", "programme interested", "course interested",
        "interested program", "interested programme",
    },
    "budget_usd": {
        "budget usd", "budget", "budget per year", "annual budget",
        "fees budget", "tuition budget", "budget inr", "budget amount",
        "max budget", "budget range", "annual budget usd",
        "budget in inr", "budget in usd", "yearly budget",
    },
    "segment": {
        "segment", "lead segment", "priority", "lead priority",
        "temperature", "lead temperature", "hot warm cold", "rating",
        "lead rating", "lead quality", "quality", "lead score band",
    },
    "stage": {
        "stage", "status", "lead status", "application stage",
        "current stage", "pipeline stage", "enquiry status",
        "inquiry status", "lead stage", "lifecycle stage",
        "current status", "application status", "prospect stage",
    },
    "notes": {
        "notes", "note", "remarks", "remark", "comment", "comments",
        "description", "details", "additional notes",
    },
    "date_of_birth": {
        "date of birth", "dob", "birth date", "birthday",
    },
    "source": {
        "source", "lead source", "channel", "how did you hear",
        "referral source", "medium", "original source",
    },
    "last_contact_at": {
        "last contact", "last contacted", "last contact date",
        "last contacted date", "last follow up", "last followup",
        "last interaction", "last activity", "contacted on",
        "last spoken", "last call date", "last activity date",
        "last follow up date", "last followup date",
    },
}

# Check order: more specific fields first so "counsellor email" is not
# claimed by email and "student name" is not claimed by a looser rule.
_FIELD_ORDER = [
    "assigned_to", "full_name", "first_name", "last_name", "email",
    "phone", "country_interest",
    "course_interest", "budget_usd", "segment", "stage", "date_of_birth",
    "last_contact_at", "source", "notes",
]


_ID_HEADERS = {
    "id", "contact id", "lead id", "record id", "student id",
    "lead number", "contact number id", "s no", "serial no",
    "serial number", "sr no", "row id", "crm id", "prospect id",
    "enquiry id", "inquiry id", "application id",
}


def _is_id_header(norm: str) -> bool:
    """CRM record IDs (Contact ID, Lead ID, Lead Number) are never a
    phone/name. Email ID / Mail ID are exempt: they are real emails."""
    if norm in ("email id", "mail id"):
        return False
    return norm in _ID_HEADERS or norm.endswith(" id")


_SEGMENT_VALUES = {"hot", "warm", "cold", "lost", "high", "medium",
                   "low", "urgent", "dead"}


def detect_mapping(headers: list, rows: list = None) -> list:
    """Suggest a field (or None = ignore) per column. Each field used once.

    Two passes: exact header matches across all columns first, so a real
    "Phone Number" column claims phone before any loose contains-match
    (e.g. "Contact ID") can steal it. ID columns are always ignored.
    ``rows`` (optional) disambiguates "Lead Status": Hot/Warm/Cold values
    mean segment (HubSpot), workflow values mean stage (Salesforce)."""
    norms = [_norm_header(str(h or "")) for h in headers]
    mapping: list = [None] * len(headers)
    used = set()

    def claim(idx, field):
        mapping[idx] = field
        used.add(field)

    for idx, norm in enumerate(norms):  # pass 1: exact
        if not norm or _is_id_header(norm):
            continue
        # "Lead Status" holding Hot/Warm/Cold is a segment even when a
        # Lifecycle/Lead Stage column already claimed stage (HubSpot).
        if norm in ("lead status", "status") and rows and "segment" not in used:
            vals = [(r[idx] if idx < len(r) else "").strip().lower()
                    for r in rows[:50]]
            vals = [v for v in vals if v]
            if vals and sum(v in _SEGMENT_VALUES for v in vals) >= max(1, len(vals) // 2):
                claim(idx, "segment")
                continue
        for candidate in _FIELD_ORDER:
            if candidate not in used and norm in _SYNONYMS[candidate]:
                # Lead Status with temperature values is a segment.
                if (candidate == "stage" and norm in ("lead status", "status")
                        and rows and "segment" not in used):
                    vals = [(r[idx] if idx < len(r) else "").strip().lower()
                            for r in rows[:50]]
                    vals = [v for v in vals if v]
                    if vals and sum(v in _SEGMENT_VALUES for v in vals) >= max(1, len(vals) // 2):
                        claim(idx, "segment")
                        break
                claim(idx, candidate)
                break
    for idx, norm in enumerate(norms):  # pass 2: loose contains
        if mapping[idx] or not norm or _is_id_header(norm):
            continue
        for candidate in _FIELD_ORDER:
            if candidate in used:
                continue
            if any(syn in norm for syn in _SYNONYMS[candidate]
                   if len(syn) >= 5):
                claim(idx, candidate)
                break
    return mapping


def _clean_rows(rows: list) -> list:
    """Pad to a rectangle, stringify, drop fully-empty rows."""
    width = max((len(r) for r in rows), default=0)
    out = []
    for r in rows:
        cells = [("" if c is None else str(c)).strip() for c in r]
        cells += [""] * (width - len(cells))
        if any(cells):
            out.append(cells)
    return out


def _split_header(rows: list):
    """Find the header row. Sheets often have a title row ("Leads 2026")
    above the real headers; scan the first few rows and pick the one that
    detects the most known columns (ties: the earliest widest row)."""
    rows = _clean_rows(rows)
    if not rows:
        return [], []
    best_idx, best_score = 0, -1
    for idx, row in enumerate(rows[:5]):
        detected = sum(1 for f in detect_mapping(row) if f)
        score = detected * 10 + sum(1 for c in row if c)
        if score > best_score:
            best_idx, best_score = idx, score
    headers = rows[best_idx]
    # Blank/duplicate headers get stable placeholder names for the UI.
    seen = {}
    named = []
    for i, h in enumerate(headers):
        name = h or f"Column {i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        named.append(name)
    body = [r for r in rows[best_idx + 1:] if any(r)]
    return named, body[:MAX_ROWS]


def parse_delimited_text(text: str):
    """Parse pasted/uploaded CSV or TSV (Sheets paste) into headers+rows."""
    if not text or not text.strip():
        return [], []
    sample = text[:8192]
    first_lines = [ln for ln in sample.splitlines() if ln.strip()][:5]
    delimiter = ","
    best = -1
    for cand in ("\t", ",", ";", "|"):
        counts = [ln.count(cand) for ln in first_lines]
        score = min(counts) if counts else 0
        if score > best:
            delimiter, best = cand, score
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    return _split_header(list(reader))


_XLSX_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
            "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref or "")
    if not letters:
        return 0
    idx = 0
    for ch in letters.group(0):
        idx = idx * 26 + (ord(ch) - 64)
    return idx - 1


def parse_xlsx(data: bytes):
    """Parse the first worksheet of an .xlsx file with stdlib only."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("That file is not a valid .xlsx workbook.")

    shared = []
    if "xl/sharedStrings.xml" in zf.namelist():
        root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
        for si in root.findall("m:si", _XLSX_NS):
            shared.append("".join(t.text or "" for t in si.iter(
                "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")))

    # Resolve the first sheet part via workbook relationships; fall back to
    # the conventional sheet1.xml.
    sheet_path = "xl/worksheets/sheet1.xml"
    try:
        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {rel.get("Id"): rel.get("Target") for rel in rels}
        first = wb.find("m:sheets/m:sheet", _XLSX_NS)
        if first is not None:
            target = rel_map.get(first.get(
                "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"))
            if target:
                sheet_path = target.lstrip("/")
                if not sheet_path.startswith("xl/"):
                    sheet_path = "xl/" + sheet_path
    except (KeyError, ET.ParseError):
        pass
    if sheet_path not in zf.namelist():
        sheets = [n for n in zf.namelist()
                  if n.startswith("xl/worksheets/") and n.endswith(".xml")]
        if not sheets:
            raise ValueError("No worksheet found in that .xlsx file.")
        sheet_path = sorted(sheets)[0]

    root = ET.fromstring(zf.read(sheet_path))
    rows = []
    for row_el in root.iter(
            "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}row"):
        cells = {}
        for c in row_el.findall("m:c", _XLSX_NS):
            idx = _col_index(c.get("r", ""))
            ctype = c.get("t")
            v = c.find("m:v", _XLSX_NS)
            if ctype == "inlineStr":
                value = "".join(t.text or "" for t in c.iter(
                    "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"))
            elif v is None or v.text is None:
                value = ""
            elif ctype == "s":
                pos = int(float(v.text))
                value = shared[pos] if 0 <= pos < len(shared) else ""
            elif ctype in ("str", "e"):
                value = v.text
            else:
                # Numeric: render whole numbers without ".0" so phone
                # numbers and budgets survive intact.
                try:
                    num = float(v.text)
                    value = str(int(num)) if num.is_integer() else str(num)
                except ValueError:
                    value = v.text
            cells[idx] = value
        if cells:
            width = max(cells) + 1
            rows.append([cells.get(i, "") for i in range(width)])
    return _split_header(rows)


def parse_upload(filename: str, data: bytes):
    """Dispatch on extension; returns (headers, rows)."""
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("File is larger than 5 MB. Split it and import in parts.")
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        return parse_xlsx(data)
    if name.endswith((".csv", ".tsv", ".txt")):
        return parse_delimited_text(data.decode("utf-8-sig", errors="replace"))
    raise ValueError("Upload a .csv, .tsv or .xlsx file (or paste from your sheet).")


# --- Value normalisation ------------------------------------------------

_SEGMENTS = {
    "hot": "hot", "high": "hot", "high priority": "hot", "urgent": "hot",
    "warm": "warm", "medium": "warm", "med": "warm", "normal": "warm",
    "cold": "cold", "low": "cold", "low priority": "cold",
    "lost": "lost", "dead": "lost", "dropped": "lost", "not interested": "lost",
    "closed not converted": "lost", "closed lost": "lost",
    "not responding": "cold", "nurturing": "cold", "unresponsive": "cold",
}

_STAGES = {
    "inquiry": "inquiry", "enquiry": "inquiry", "new": "inquiry",
    "new lead": "inquiry", "lead": "inquiry", "counselling": "inquiry",
    "counseling": "inquiry",
    "shortlisting": "shortlisting", "shortlisted": "shortlisting",
    "shortlist": "shortlisting",
    "applying": "applying", "application": "applying",
    "applied": "applying", "application filed": "applying",
    "offer": "offer", "offer received": "offer", "admit": "offer",
    "admitted": "offer", "conditional offer": "offer",
    "visa": "visa", "visa filed": "visa", "visa applied": "visa",
    "enrolled": "enrolled", "enrolment": "enrolled", "enrollment": "enrolled",
    "deposit paid": "enrolled", "joined": "enrolled",
    # Salesforce lead statuses
    "working contacted": "shortlisting", "working": "shortlisting",
    "contacted": "shortlisting", "qualified": "shortlisting",
    "nurturing": "inquiry", "closed not converted": "inquiry",
    "closed converted": "enrolled", "unqualified": "inquiry",
    # LeadSquared lead stages
    "application submitted": "applying", "counselling done": "shortlisting",
    "counseling done": "shortlisting", "not responding": "inquiry",
    "documents pending": "shortlisting", "lost": "lost",
    # HubSpot lifecycle stages
    "subscriber": "inquiry", "marketing qualified lead": "inquiry",
    "sales qualified lead": "shortlisting", "opportunity": "applying",
    "customer": "enrolled", "evangelist": "enrolled",
    "documents submitted": "applying", "cas received": "visa",
    "visa approved": "enrolled", "visa rejected": "inquiry",
}


def _norm_value(raw: Optional[str]) -> str:
    s = re.sub(r"[^a-z0-9 ]+", " ", (raw or "").strip().lower())
    return re.sub(r"\s+", " ", s).strip()


def normalise_segment(raw: Optional[str]) -> str:
    return _SEGMENTS.get(_norm_value(raw), "warm")


def normalise_stage(raw: Optional[str]) -> str:
    stage = _STAGES.get(_norm_value(raw), "inquiry")
    # "lost" is a segment in our model, not a pipeline stage.
    return "inquiry" if stage == "lost" else stage


def parse_budget(raw: Optional[str]) -> Optional[int]:
    """'₹15,00,000', '$30,000', '15 lakh', '30k' -> int; junk -> None."""
    if not raw:
        return None
    s = str(raw).strip().lower().replace(",", "")
    if not s:
        return None
    multiplier = 1
    if "lakh" in s or "lac" in s:
        multiplier = 100_000
    elif re.search(r"\d\s*k\b", s):
        multiplier = 1_000
    m = re.search(r"\d+(?:\.\d+)?", s)
    if not m:
        return None
    try:
        value = int(float(m.group(0)) * multiplier)
    except ValueError:
        return None
    return value or None


def parse_dob(raw: Optional[str]) -> Optional[str]:
    """Accept YYYY-MM-DD, DD/MM/YYYY, DD-MM-YYYY, DD.MM.YYYY and Excel
    serial numbers; return YYYY-MM-DD or None."""
    if not raw:
        return None
    s = str(raw).strip()
    if re.fullmatch(r"\d{5}(\.0+)?", s):  # Excel serial date
        try:
            return (datetime(1899, 12, 30) + timedelta(days=int(float(s)))).strftime("%Y-%m-%d")
        except (ValueError, OverflowError):
            return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
                "%m/%d/%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def row_to_student(row: list, mapping: list) -> dict:
    """Project one sheet row through the confirmed mapping into student
    fields (unvalidated; the route checks name/duplicates/cap)."""
    raw = {}
    for idx, field in enumerate(mapping):
        if field and idx < len(row):
            value = (row[idx] or "").strip()
            if value and field not in raw:
                raw[field] = value
            elif value and field == "full_name":
                # Agent mapped First and Last both to Student name.
                raw[field] = f"{raw[field]} {value}"
    full_name = raw.get("full_name") or " ".join(
        p for p in (raw.get("first_name"), raw.get("last_name")) if p)
    segment = (normalise_segment(raw.get("segment")) if raw.get("segment")
               else _SEGMENTS.get(_norm_value(raw.get("stage")), "warm"))
    return {
        "full_name": full_name,
        "email": raw.get("email") or None,
        "phone": raw.get("phone") or None,
        "country_interest": raw.get("country_interest") or None,
        "course_interest": raw.get("course_interest") or None,
        "budget_usd": parse_budget(raw.get("budget_usd")),
        "segment": segment,
        "stage": normalise_stage(raw.get("stage")),
        "notes": raw.get("notes") or None,
        "assigned_to_raw": raw.get("assigned_to") or None,
        "date_of_birth": parse_dob(raw.get("date_of_birth")),
        "source": raw.get("source") or "smart_import",
        "last_contact_at": parse_dob(raw.get("last_contact_at")),
    }
