"""A minimal in-memory stand-in for the Motor async MongoDB handle, used onlyin tests. Reproduces the exact query operators the Commission Case Platformroutes actually issue ($or, $ne, $lte, $gt, $exists) against a plain Pythonlist of dicts, with real Mongo-style update semantics ($set, $push).This intentionally does NOT try to be a general Mongo emulator -- it onlysupports what backend/routes/commission.py actually sends, so behaviourhere is guaranteed to reflect what the route code actually asks thedatabase to do, not a generic reimplementation that could quietly driftfrom the real query shapes."""

from __future__ import annotations


def _match(doc: dict, filt: dict) -> bool:
    for k, v in filt.items():
        if k == "$or":
            if not any(_match(doc, sub) for sub in v):
                return False
            continue

        dv = doc.get(k)

        if isinstance(v, dict) and any(op.startswith("$") for op in v):
            for op, ov in v.items():
                if op == "$ne":
                    if dv == ov:
                        return False
                elif op == "$lte":
                    if not (dv is not None and dv <= ov):
                        return False
                elif op == "$gt":
                    if not (dv is not None and dv > ov):
                        return False
                elif op == "$in":
                    if dv not in ov:
                        return False
                elif op == "$gte":
                    if not (dv is not None and dv >= ov):
                        return False
                elif op == "$regex":
                    import re as _re
                    flags = _re.IGNORECASE if "i" in str(v.get("$options", "")) else 0
                    if not (dv and _re.search(ov, str(dv), flags)):
                        return False
                elif op == "$options":
                    continue  # handled with $regex above
                elif op == "$exists":
                    if (k in doc) != ov:
                        return False
                else:
                    raise NotImplementedError(f"Unsupported operator in tests: {op}")
        else:
            if dv != v:
                return False

    return True


class FakeCursor:
    def __init__(self, docs):
        self.docs = list(docs)

    def __aiter__(self):
        self._iter = iter(self.docs)
        return self

    async def __anext__(self):
        try:
            return next(self._iter)
        except StopIteration:
            raise StopAsyncIteration

    def sort(self, field, direction=1):
        self.docs.sort(key=lambda d: (d.get(field) is None, d.get(field)), reverse=(direction < 0))
        return self

    def skip(self, n):
        self.docs = self.docs[n:]
        return self

    def limit(self, n):
        self.docs = self.docs[:n]
        return self

    async def to_list(self, n=None):
        return self.docs[:n] if n else list(self.docs)


class FakeResult:
    def __init__(self, modified_count=0, matched_count=0):
        self.modified_count = modified_count
        self.matched_count = matched_count


def _apply_update(doc: dict, update: dict, inserting: bool = False) -> None:
    if inserting and "$setOnInsert" in update:
        doc.update(update["$setOnInsert"])
    if "$set" in update:
        doc.update(update["$set"])
    if "$push" in update:
        for k, v in update["$push"].items():
            if isinstance(v, dict) and "$each" in v:
                doc.setdefault(k, []).extend(v["$each"])
            else:
                doc.setdefault(k, []).append(v)
    if "$addToSet" in update:
        for k, v in update["$addToSet"].items():
            lst = doc.setdefault(k, [])
            values = v.get("$each", [v]) if isinstance(v, dict) else [v]
            for value in values:
                if value not in lst:
                    lst.append(value)


class FakeCollection:
    def __init__(self):
        self.docs = []

    async def find_one(self, filt, proj=None):
        for d in self.docs:
            if _match(d, filt):
                return dict(d)
        return None

    def find(self, filt=None, proj=None):
        filt = filt or {}
        return FakeCursor([dict(d) for d in self.docs if _match(d, filt)])

    async def insert_one(self, doc):
        self.docs.append(dict(doc))
        return doc

    async def update_one(self, filt, update, upsert=False):
        for d in self.docs:
            if _match(d, filt):
                _apply_update(d, update)
                return FakeResult(modified_count=1, matched_count=1)
        if upsert:
            doc = {k: v for k, v in filt.items() if not isinstance(v, dict)}
            _apply_update(doc, update, inserting=True)
            self.docs.append(doc)
            return FakeResult(modified_count=1, matched_count=0)
        return FakeResult(modified_count=0, matched_count=0)

    async def count_documents(self, filt):
        return sum(1 for d in self.docs if _match(d, filt))

    async def update_many(self, filt, update):
        matched = 0

        for d in self.docs:
            if _match(d, filt):
                _apply_update(d, update)
                matched += 1

        return FakeResult(modified_count=matched, matched_count=matched)

    async def create_index(self, *a, **k):
        return k.get("name")


class FakeDB:
    """One fresh instance per test -- see the `fake_db` fixture in conftest.py."""

    def __init__(self):
        self.partners = FakeCollection()
        self.rate_cards = FakeCollection()
        self.commission_cases = FakeCollection()
        self.tenants = FakeCollection()
        self.students = FakeCollection()
        self.users = FakeCollection()
        self.reminders = FakeCollection()
        self.sync_buffer = FakeCollection()
        self.webhook_unmatched = FakeCollection()
        self.integration_credentials = FakeCollection()
        self.audience_sync_jobs = FakeCollection()
        self.oauth_states = FakeCollection()
        self.activity_logs = FakeCollection()
        self.reconciliation_runs = FakeCollection()
        self.rate_cards = FakeCollection()
        self.commission_claims = FakeCollection()
        self.remittances = FakeCollection()
        self.password_resets = FakeCollection()
        self.invites = FakeCollection()


class DeterministicClock:
    """Monotonically increasing ISO-ish timestamps so ordering/comparison
    (effective_from/effective_to, $lte/$gt) is deterministic in CI, never
    dependent on real wall-clock timing.
    """

    def __init__(self):
        self._n = 0

    def now_iso(self) -> str:
        import datetime

        self._n += 1
        base = datetime.datetime(2026, 1, 1)

        return (base + datetime.timedelta(seconds=self._n)).isoformat()
