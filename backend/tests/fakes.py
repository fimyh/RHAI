from bson import ObjectId


class FakeResult:
    def __init__(self, **values):
        self.__dict__.update(values)


def _get(doc: dict, key: str):
    if "." in key:
        head, tail = key.split(".", 1)
        value = doc.get(head)
        if isinstance(value, list):
            return [_get(v, tail) if isinstance(v, dict) else None for v in value]
        if isinstance(value, dict):
            return _get(value, tail)
        return None
    return doc.get(key)


def _match_value(actual, expected) -> bool:
    import re

    if isinstance(expected, re.Pattern):
        if isinstance(actual, list):
            return any(isinstance(v, str) and expected.search(v) for v in actual)
        return isinstance(actual, str) and bool(expected.search(actual))
    if isinstance(expected, dict) and "$regex" in expected:
        rx = expected["$regex"]
        if isinstance(rx, str):
            flags = re.IGNORECASE if "i" in expected.get("$options", "") else 0
            rx = re.compile(rx, flags)
        if isinstance(actual, list):
            return any(isinstance(v, str) and rx.search(v) for v in actual)
        return isinstance(actual, str) and bool(rx.search(actual))
    if isinstance(expected, dict):
        if "$all" in expected:
            return isinstance(actual, list) and all(
                _match_value(actual, one) for one in expected["$all"]
            )
        if "$lt" in expected and not (actual is not None and actual < expected["$lt"]):
            return False
        if "$lte" in expected and not (actual is not None and actual <= expected["$lte"]):
            return False
        if "$gt" in expected and not (actual is not None and actual > expected["$gt"]):
            return False
        if "$gte" in expected and not (actual is not None and actual >= expected["$gte"]):
            return False
        if "$nin" in expected and actual in expected["$nin"]:
            return False
        if "$in" in expected and actual not in expected["$in"]:
            return False
        if "$ne" in expected and actual == expected["$ne"]:
            return False
        return True
    if isinstance(actual, list):
        return expected in actual
    return actual == expected


def _matches(doc: dict, query: dict) -> bool:
    for key, expected in query.items():
        if key == "$or":
            if not any(_matches(doc, q) for q in expected):
                return False
            continue
        if key == "$and":
            if not all(_matches(doc, q) for q in expected):
                return False
            continue
        if not _match_value(_get(doc, key), expected):
            return False
    return True


def _apply_update(doc: dict, update: dict) -> None:
    for key, value in update.get("$set", {}).items():
        doc[key] = value
    for key, value in update.get("$inc", {}).items():
        doc[key] = doc.get(key, 0) + value


class FakeCursor:
    def __init__(self, docs: list[dict]) -> None:
        self._docs = docs

    def sort(self, key: str, direction: int):
        self._docs.sort(
            key=lambda d: (d.get(key) is None, d.get(key)),
            reverse=direction == -1,
        )
        return self

    def skip(self, n: int):
        self._docs = self._docs[n:]
        return self

    def limit(self, n: int):
        self._docs = self._docs[:n]
        return self

    async def to_list(self, length: int | None = None) -> list[dict]:
        docs = self._docs if length is None else self._docs[:length]
        return [dict(doc) for doc in docs]


class FakeCollection:
    """Minimal async Mongo stand-in for the queries this app actually issues."""

    def __init__(self) -> None:
        self.docs: list[dict] = []

    async def create_index(self, *args, **kwargs) -> str:
        return "idx"

    async def find_one(self, query: dict) -> dict | None:
        for doc in self.docs:
            if _matches(doc, query):
                return dict(doc)
        return None

    def find(self, query: dict | None = None, projection: dict | None = None) -> FakeCursor:
        query = query or {}
        return FakeCursor([dict(doc) for doc in self.docs if _matches(doc, query)])

    async def count_documents(self, query: dict | None = None) -> int:
        query = query or {}
        return sum(1 for doc in self.docs if _matches(doc, query))

    async def insert_one(self, doc: dict) -> FakeResult:
        stored = dict(doc)
        stored.setdefault("_id", ObjectId())
        self.docs.append(stored)
        return FakeResult(inserted_id=stored["_id"])

    async def insert_many(self, docs: list[dict]) -> FakeResult:
        ids = []
        for doc in docs:
            stored = dict(doc)
            stored.setdefault("_id", ObjectId())
            self.docs.append(stored)
            ids.append(stored["_id"])
        return FakeResult(inserted_ids=ids)

    async def find_one_and_update(
        self,
        query: dict,
        update: dict,
        sort: list[tuple[str, int]] | None = None,
        **kwargs,
    ) -> dict | None:
        matches = [doc for doc in self.docs if _matches(doc, query)]
        if sort:
            for key, direction in reversed(sort):
                matches.sort(
                    key=lambda d: (d.get(key) is None, d.get(key)),
                    reverse=direction == -1,
                )
        if not matches:
            return None
        doc = matches[0]
        _apply_update(doc, update)
        return dict(doc)

    async def update_many(self, query: dict, update: dict) -> FakeResult:
        count = 0
        for doc in self.docs:
            if _matches(doc, query):
                _apply_update(doc, update)
                count += 1
        return FakeResult(modified_count=count)

    async def update_one(self, query: dict, update: dict) -> FakeResult:
        for doc in self.docs:
            if _matches(doc, query):
                _apply_update(doc, update)
                return FakeResult(modified_count=1)
        return FakeResult(modified_count=0)

    async def delete_one(self, query: dict) -> FakeResult:
        for index, doc in enumerate(self.docs):
            if _matches(doc, query):
                del self.docs[index]
                return FakeResult(deleted_count=1)
        return FakeResult(deleted_count=0)

    async def delete_many(self, query: dict) -> FakeResult:
        kept = [doc for doc in self.docs if not _matches(doc, query)]
        removed = len(self.docs) - len(kept)
        self.docs = kept
        return FakeResult(deleted_count=removed)


class FakeDB:
    def __init__(self) -> None:
        self.documents = FakeCollection()
        self.candidates = FakeCollection()
        self.candidate_profiles = FakeCollection()
        self.workflow_logs = FakeCollection()
        self.users = FakeCollection()
        self.roles = FakeCollection()
        self.audit_logs = FakeCollection()
