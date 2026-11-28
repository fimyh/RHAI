from datetime import UTC, datetime, timedelta

from bson import ObjectId

from app import workflow_log
from app.models import DocumentStatus
from tests.fakes import FakeDB


async def test_sync_records_each_step_once_with_durations():
    db = FakeDB()
    now = datetime.now(UTC)
    doc = {
        "_id": ObjectId(),
        "sha256": "test-sha",
        "attempts": 1,
        "claimed_at": now - timedelta(seconds=5),
        "steps": {
            "convert": {"status": "done", "at": now - timedelta(seconds=3)},
            "extract": {"status": "done", "at": now},
        },
        "updated_at": now + timedelta(seconds=1),
    }

    await workflow_log.sync(
        db, doc, pipeline="worker", final_status=DocumentStatus.done, started_at=doc["claimed_at"]
    )
    await workflow_log.sync(
        db, doc, pipeline="worker", final_status=DocumentStatus.done, started_at=doc["claimed_at"]
    )

    events = db.workflow_logs.docs
    assert [event["step"] for event in events] == ["convert", "extract", "status"]
    assert [event["duration_ms"] for event in events] == [2000, 3000, 1000]
    assert all(event["document_id"] == doc["_id"] for event in events)
    assert all(event["pipeline"] == "worker" for event in events)
    assert events[0]["sha256"] == "test-sha"
    assert events[-1]["status"] == DocumentStatus.done.value


async def test_sync_accepts_naive_mongo_datetimes():
    db = FakeDB()
    doc = {
        "_id": ObjectId(),
        "steps": {"convert": {"status": "done", "at": datetime.now(UTC).replace(tzinfo=None)}},
        "updated_at": datetime.now(UTC).replace(tzinfo=None),
    }

    await workflow_log.sync(db, doc, pipeline="batch", final_status=DocumentStatus.converted)

    assert len(db.workflow_logs.docs) == 2
    assert all(event["at"].tzinfo is not None for event in db.workflow_logs.docs)
