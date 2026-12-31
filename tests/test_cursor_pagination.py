import base64
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest

from app.db.models import DeliveryAttempt, Event


def _cursor(payload) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _seed_events(db, now):
    events = [
        Event(
            id=UUID(int=1),
            event_type="order.created",
            payload={},
            status="pending",
            attempts=1,
            created_at=now - timedelta(minutes=5),
        ),
        Event(
            id=UUID(int=2),
            event_type="order.created",
            payload={},
            status="pending",
            attempts=3,
            created_at=now - timedelta(minutes=4),
        ),
        Event(
            id=UUID(int=3),
            event_type="order.paid",
            payload={},
            status="failed",
            attempts=2,
            created_at=now - timedelta(minutes=4),
        ),
        Event(
            id=UUID(int=4),
            event_type="order.paid",
            payload={},
            status="pending",
            attempts=5,
            created_at=now - timedelta(minutes=2),
        ),
        Event(
            id=UUID(int=5),
            event_type="order.shipped",
            payload={},
            status="failed",
            attempts=0,
            created_at=now - timedelta(minutes=1),
        ),
    ]
    db.add_all(events)
    db.commit()
    return [(str(e.id), e.created_at, e.attempts) for e in events]


def _event_ids_for_sort(events, sort):
    if sort == "oldest":
        return [str(event_id) for event_id, _, _ in sorted(events, key=lambda e: (e[1], e[0]))]
    if sort == "attempts_desc":
        return [
            str(event_id)
            for event_id, _, _ in sorted(
                events,
                key=lambda e: (e[2], e[1], e[0]),
                reverse=True,
            )
        ]
    return [
        str(event_id)
        for event_id, _, _ in sorted(events, key=lambda e: (e[1], e[0]), reverse=True)
    ]


def _collect_event_ids(client, params):
    ids = []
    cursor = None
    while True:
        query = dict(params, limit=2)
        if cursor is not None:
            query["cursor"] = cursor
        response = client.get("/v1/events", params=query)
        assert response.status_code == 200
        body = response.json()
        ids.extend(item["id"] for item in body["items"])
        cursor = body["next_cursor"]
        if cursor is None:
            assert body["has_more"] is False
            break
        assert body["has_more"] is True
    return ids


@pytest.mark.parametrize("sort", ["newest", "oldest", "attempts_desc"])
def test_events_cursor_paginates_all_rows_in_order(client, database, sort):
    now = datetime.now(timezone.utc)
    with database() as db:
        events = _seed_events(db, now)

    ids = _collect_event_ids(client, {"sort": sort})
    assert ids == _event_ids_for_sort(events, sort)


def test_events_cursor_uses_id_tiebreaker(client, database):
    now = datetime.now(timezone.utc)
    with database() as db:
        events = [
            Event(
                id=UUID(int=1),
                event_type="tie",
                payload={},
                status="pending",
                attempts=0,
                created_at=now,
            ),
            Event(
                id=UUID(int=2),
                event_type="tie",
                payload={},
                status="pending",
                attempts=0,
                created_at=now,
            ),
            Event(
                id=UUID(int=3),
                event_type="tie",
                payload={},
                status="pending",
                attempts=0,
                created_at=now,
            ),
        ]
        db.add_all(events)
        db.commit()

    ids = _collect_event_ids(client, {"sort": "newest"})
    assert ids == [str(UUID(int=i)) for i in (3, 2, 1)]


@pytest.mark.parametrize(
    "cursor",
    [
        "not-a-valid-cursor",
        _cursor("not-an-object"),
        _cursor({}),
        _cursor({"sort": "newest", "filters": {}, "last": {}}),
    ],
)
def test_events_reject_invalid_cursors(client, database, cursor):
    now = datetime.now(timezone.utc)
    with database() as db:
        _seed_events(db, now)

    response = client.get("/v1/events", params={"cursor": cursor})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["query", "cursor"]


def test_events_reject_cursor_when_sort_or_filter_changes(client, database):
    now = datetime.now(timezone.utc)
    with database() as db:
        _seed_events(db, now)

    first = client.get("/v1/events", params={"limit": 1, "status": "pending", "sort": "newest"})
    assert first.status_code == 200
    cursor = first.json()["next_cursor"]
    assert cursor is not None

    changed_status = client.get(
        "/v1/events", params={"cursor": cursor, "status": "failed", "sort": "newest"}
    )
    assert changed_status.status_code == 422
    assert changed_status.json()["detail"][0]["msg"] == "Cursor does not match filters"

    changed_sort = client.get(
        "/v1/events", params={"cursor": cursor, "status": "pending", "sort": "oldest"}
    )
    assert changed_sort.status_code == 422
    assert changed_sort.json()["detail"][0]["msg"] == "Cursor does not match sort"

    changed_query = client.get(
        "/v1/events", params={"cursor": cursor, "status": "pending", "sort": "newest", "q": "order"}
    )
    assert changed_query.status_code == 422

    same = client.get(
        "/v1/events", params={"cursor": cursor, "status": "pending", "sort": "newest"}
    )
    assert same.status_code == 200


def _seed_attempts(db, now):
    event = Event(
        event_type="order.created",
        payload={},
        status="delivered",
        attempts=5,
        created_at=now - timedelta(minutes=10),
    )
    db.add(event)
    db.flush()
    attempts = [
        DeliveryAttempt(
            id=UUID(int=1),
            event_id=event.id,
            attempt_number=1,
            status="delivered",
            started_at=now - timedelta(minutes=5),
        ),
        DeliveryAttempt(
            id=UUID(int=2),
            event_id=event.id,
            attempt_number=2,
            status="delivered",
            started_at=now - timedelta(minutes=4),
        ),
        DeliveryAttempt(
            id=UUID(int=3),
            event_id=event.id,
            attempt_number=3,
            status="failed",
            started_at=now - timedelta(minutes=4),
        ),
        DeliveryAttempt(
            id=UUID(int=4),
            event_id=event.id,
            attempt_number=4,
            status="delivered",
            started_at=now - timedelta(minutes=2),
        ),
    ]
    db.add_all(attempts)
    db.commit()
    return [(str(a.id), a.started_at, a.attempt_number) for a in attempts]


def _collect_attempt_ids(client, params):
    ids = []
    cursor = None
    while True:
        query = dict(params, limit=2)
        if cursor is not None:
            query["cursor"] = cursor
        response = client.get("/v1/attempts", params=query)
        assert response.status_code == 200
        body = response.json()
        ids.extend(item["id"] for item in body["items"])
        cursor = body["next_cursor"]
        if cursor is None:
            assert body["has_more"] is False
            break
        assert body["has_more"] is True
    return ids


def test_attempts_cursor_paginates_all_rows_in_order(client, database):
    now = datetime.now(timezone.utc)
    with database() as db:
        attempts = _seed_attempts(db, now)

    expected = [
        str(attempt_id)
        for attempt_id, _, _ in sorted(
            attempts,
            key=lambda a: (a[1], a[2], a[0]),
            reverse=True,
        )
    ]
    assert _collect_attempt_ids(client, {}) == expected


@pytest.mark.parametrize(
    "cursor",
    [
        "not-a-valid-cursor",
        _cursor("not-an-object"),
        _cursor({}),
        _cursor({"status": None, "last": {}}),
    ],
)
def test_attempts_reject_invalid_cursors(client, database, cursor):
    now = datetime.now(timezone.utc)
    with database() as db:
        _seed_attempts(db, now)

    response = client.get("/v1/attempts", params={"cursor": cursor})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["query", "cursor"]


def test_attempts_reject_cursor_when_filter_changes(client, database):
    now = datetime.now(timezone.utc)
    with database() as db:
        _seed_attempts(db, now)

    first = client.get("/v1/attempts", params={"limit": 1, "status": "delivered"})
    assert first.status_code == 200
    cursor = first.json()["next_cursor"]
    assert cursor is not None

    changed = client.get("/v1/attempts", params={"cursor": cursor, "status": "failed"})
    assert changed.status_code == 422
    assert changed.json()["detail"][0]["msg"] == "Cursor does not match filters"

    same = client.get("/v1/attempts", params={"cursor": cursor, "status": "delivered"})
    assert same.status_code == 200
