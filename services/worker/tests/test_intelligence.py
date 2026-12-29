from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Base, Event, Issue, IssueActivity, Organization, Project, Release
from worker.intelligence import DbEventProcessor, compute_fingerprint
from worker.processor import NormalizedEvent


@pytest.fixture
async def db_session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    yield factory
    await engine.dispose()


def test_compute_fingerprint_normalizes_volatile_tokens():
    p1 = {
        "exception": {
            "type": "NotFoundError",
            "value": "Order 12345 for user 550e8400-e29b-41d4-a716-446655440000 not found",
            "stacktrace": {
                "frames": [
                    {"filename": "src/orders.ts", "function": "getOrder", "in_app": True},
                ]
            },
        }
    }
    p2 = {
        "exception": {
            "type": "NotFoundError",
            "value": "Order 99999 for user 11111111-2222-3333-4444-555555555555 not found",
            "stacktrace": {
                "frames": [
                    {"filename": "src/orders.ts", "function": "getOrder", "in_app": True},
                ]
            },
        }
    }
    fp1, title1, culprit1 = compute_fingerprint(p1)
    fp2, _title2, _culprit2 = compute_fingerprint(p2)
    assert fp1 == fp2
    assert culprit1 == "src/orders.ts:getOrder"
    assert title1.startswith("NotFoundError:")


async def test_db_processor_groups_deduplicates_and_reopens(db_session_factory):
    org_id = uuid4()
    proj_id = uuid4()
    async with db_session_factory() as session:
        session.add(Organization(id=org_id, name="Acme", slug="acme"))
        await session.flush()
        session.add(Project(id=proj_id, organization_id=org_id, name="API", slug="api"))
        await session.commit()

    processor = DbEventProcessor(db_session_factory)
    ev1_id = str(uuid4())
    ev2_id = str(uuid4())

    base_payload = {
        "event_id": ev1_id,
        "timestamp": "2026-12-29T10:00:00Z",
        "level": "error",
        "environment": "production",
        "release": "1.0.0",
        "exception": {
            "type": "TypeError",
            "value": "Cannot read id of undefined for user 42",
            "stacktrace": {
                "frames": [{"filename": "src/auth.ts", "function": "login", "in_app": True}]
            },
        },
        "breadcrumbs": [],
        "contexts": {},
        "tags": {},
        "extra": {},
    }

    await processor.process(
        NormalizedEvent(
            stream_id="1-0",
            batch_id="b1",
            organization_id=str(org_id),
            project_id=str(proj_id),
            received_at="2026-12-29T10:00:01Z",
            payload=base_payload,
        )
    )

    # Duplicate delivery of ev1_id must be ignored
    await processor.process(
        NormalizedEvent(
            stream_id="1-1",
            batch_id="b1",
            organization_id=str(org_id),
            project_id=str(proj_id),
            received_at="2026-12-29T10:00:02Z",
            payload=base_payload,
        )
    )

    # Mark issue resolved, then send second distinct event with same fingerprint -> reopens
    async with db_session_factory() as session:
        issue = await session.scalar(select(Issue).where(Issue.project_id == proj_id))
        assert issue is not None
        assert issue.event_count == 1
        issue.status = "resolved"
        await session.commit()

    second_payload = {
        **base_payload,
        "event_id": ev2_id,
        "timestamp": "2026-12-29T10:05:00Z",
        "release": "1.0.1",
        "exception": {
            **base_payload["exception"],
            "value": "Cannot read id of undefined for user 99",
        },
    }
    await processor.process(
        NormalizedEvent(
            stream_id="1-2",
            batch_id="b2",
            organization_id=str(org_id),
            project_id=str(proj_id),
            received_at="2026-12-29T10:05:01Z",
            payload=second_payload,
        )
    )

    async with db_session_factory() as session:
        issues = (await session.scalars(select(Issue).where(Issue.project_id == proj_id))).all()
        events = (await session.scalars(select(Event).where(Event.project_id == proj_id))).all()
        releases = (await session.scalars(select(Release).where(Release.project_id == proj_id))).all()
        activities = (await session.scalars(select(IssueActivity))).all()

        assert len(issues) == 1
        assert issues[0].event_count == 2
        assert issues[0].status == "unresolved"
        assert len(events) == 2
        assert len(releases) == 2
        assert [a.action for a in activities] == ["created", "reopened"]
