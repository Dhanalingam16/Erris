from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Alert, Base, Event, Issue, Organization, Project
from worker.alerts import AlertEvaluator, AlertNotification
from worker.intelligence import DbEventProcessor
from worker.processor import NormalizedEvent


class RecordingDispatcher:
    def __init__(self) -> None:
        self.sent: list[AlertNotification] = []

    async def dispatch(self, notification: AlertNotification) -> None:
        self.sent.append(notification)


@pytest.fixture
async def alert_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    yield factory
    await engine.dispose()


async def test_alerts_new_issue_spike_regression_and_otel(alert_db):
    org_id = uuid4()
    proj_id = uuid4()
    async with alert_db() as session:
        session.add(Organization(id=org_id, name="Acme", slug="acme"))
        await session.flush()
        session.add(Project(id=proj_id, organization_id=org_id, name="API", slug="api"))
        await session.flush()
        session.add_all(
            [
                Alert(
                    project_id=proj_id,
                    name="New Issue",
                    rule_type="new_issue",
                    threshold_config={},
                    channels={"slack_webhook_url": "https://hooks.slack.test/123"},
                ),
                Alert(
                    project_id=proj_id,
                    name="Spike",
                    rule_type="spike",
                    threshold_config={"threshold_count": 2, "window_minutes": 5, "cooldown_minutes": 5},
                    channels={"email": "oncall@acme.dev"},
                ),
                Alert(
                    project_id=proj_id,
                    name="Regression",
                    rule_type="regression",
                    threshold_config={},
                    channels={"email": "oncall@acme.dev"},
                ),
            ]
        )
        await session.commit()

    dispatcher = RecordingDispatcher()
    processor = DbEventProcessor(alert_db, alert_evaluator=AlertEvaluator(dispatcher))

    # Event 1 -> triggers new_issue
    await processor.process(
        NormalizedEvent(
            stream_id="1-0",
            batch_id="b1",
            organization_id=str(org_id),
            project_id=str(proj_id),
            received_at="2026-12-29T10:00:00Z",
            payload={
                "event_id": str(uuid4()),
                "level": "error",
                "environment": "production",
                "exception": {"type": "Error", "value": "Timeout"},
                "tags": {"trace_id": "4bf92f3577b34da6a3ce929d0e0e4736", "span_id": "00f067aa0ba902b7"},
            },
        )
    )
    assert [n.rule_type for n in dispatcher.sent] == ["new_issue"]

    # Mark issue resolved, then Event 2 -> triggers spike (2 events) + regression (reopened)
    async with alert_db() as session:
        issue = await session.scalar(select(Issue).where(Issue.project_id == proj_id))
        assert issue is not None
        issue.status = "resolved"
        ev = await session.scalar(select(Event).where(Event.project_id == proj_id))
        assert ev is not None
        assert ev.contexts["trace"]["trace_id"] == "4bf92f3577b34da6a3ce929d0e0e4736"
        await session.commit()

    dispatcher.sent.clear()
    await processor.process(
        NormalizedEvent(
            stream_id="1-1",
            batch_id="b2",
            organization_id=str(org_id),
            project_id=str(proj_id),
            received_at="2026-12-29T10:01:00Z",
            payload={
                "event_id": str(uuid4()),
                "level": "error",
                "environment": "production",
                "exception": {"type": "Error", "value": "Timeout"},
            },
        )
    )
    assert sorted(n.rule_type for n in dispatcher.sent) == ["regression", "spike"]
