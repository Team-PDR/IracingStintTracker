import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.models import Events

_INSERT_BY_DIALECT = {
    "postgresql": postgresql.insert,
    "sqlite": sqlite.insert,
}


def insert_events(db: Session, rows: list[dict[str, Any]]) -> set[uuid.UUID]:
    """Insert events, skipping any whose event_id already exists.

    Returns the event_ids that were actually inserted. Safe to call with
    duplicates, including duplicates within the same batch.
    """
    if not rows:
        return set()

    dialect = db.get_bind().dialect.name
    insert = _INSERT_BY_DIALECT.get(dialect)
    if insert is None:
        raise RuntimeError(f"Unsupported database dialect for event ingest: {dialect}")

    stmt = (
        insert(Events)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["event_id"])
        .returning(Events.event_id)
    )

    try:
        inserted = set(db.scalars(stmt).all())
        db.commit()
    except Exception:
        db.rollback()
        raise

    return inserted


def get_car_events(db: Session, session_id: int, car_idx: int) -> list[Events]:
    stmt = (
        select(Events)
        .where(Events.session_id == session_id, Events.car_idx == car_idx)
        .order_by(Events.session_time, Events.session_tick, Events.id)
    )
    return list(db.scalars(stmt).all())


# Event types any client in the session may send; they don't identify the driver.
SESSION_LEVEL_TYPES = ("session_info", "race_started")


def get_recent_cars(db: Session, limit: int) -> list[Any]:
    """Cars with the most recently received events, newest first."""
    last_received = func.max(Events.received_at)
    stmt = (
        select(
            Events.session_id,
            Events.car_idx,
            func.count(Events.id).label("event_count"),
            func.min(Events.received_at).label("first_received_at"),
            last_received.label("last_received_at"),
            func.max(Events.session_time).label("last_session_time"),
        )
        .group_by(Events.session_id, Events.car_idx)
        .order_by(last_received.desc(), func.max(Events.id).desc())
        .limit(limit)
    )
    return list(db.execute(stmt).all())


def get_session_info_payload(db: Session, session_id: int, car_idx: int) -> dict[str, Any] | None:
    stmt = (
        select(Events.payload)
        .where(
            Events.session_id == session_id,
            Events.car_idx == car_idx,
            Events.type == "session_info",
        )
        .order_by(Events.id)
        .limit(1)
    )
    return db.scalars(stmt).first()


def get_driver_names(db: Session, session_id: int, car_idx: int) -> list[str]:
    """Names of users who sent car events (i.e. actually drove), in order."""
    stmt = (
        select(Events.driver_name, func.min(Events.session_time).label("first_time"))
        .where(
            Events.session_id == session_id,
            Events.car_idx == car_idx,
            Events.type.not_in(SESSION_LEVEL_TYPES),
        )
        .group_by(Events.driver_name)
        .order_by("first_time")
    )
    return [row.driver_name for row in db.execute(stmt).all()]
