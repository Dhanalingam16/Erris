import asyncio
import smtplib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Any, Protocol
from uuid import UUID

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.operations import Alert
from app.models.telemetry import Event, Issue


@dataclass(frozen=True, slots=True)
class AlertNotification:
    alert_id: str
    project_id: str
    issue_id: str
    rule_type: str
    title: str
    summary: str
    channels: dict[str, Any]


class NotificationDispatcher(Protocol):
    async def dispatch(self, notification: AlertNotification) -> None: ...


class HttpNotificationDispatcher:
    def __init__(
        self,
        smtp_host: str = "",
        smtp_port: int = 587,
        smtp_from: str = "alerts@erris.local",
    ) -> None:
        self._smtp_host = smtp_host
        self._smtp_port = smtp_port
        self._smtp_from = smtp_from

    async def dispatch(self, notification: AlertNotification) -> None:
        text_msg = f"*[Erris {notification.rule_type.upper()}]* {notification.title}\n{notification.summary}"
        slack_url = notification.channels.get("slack_webhook_url")
        if isinstance(slack_url, str) and slack_url.startswith("https://"):
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.post(slack_url, json={"text": text_msg})

        slack_token = notification.channels.get("slack_bot_token")
        slack_channel = notification.channels.get("slack_channel_id")
        if isinstance(slack_token, str) and slack_token and isinstance(slack_channel, str) and slack_channel:
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.post(
                    "https://slack.com/api/chat.postMessage",
                    headers={"Authorization": f"Bearer {slack_token}"},
                    json={"channel": slack_channel, "text": text_msg},
                )

        email_to = notification.channels.get("email")
        if isinstance(email_to, str) and "@" in email_to and self._smtp_host:
            await asyncio.to_thread(self._send_email, email_to, notification)

    def _send_email(self, to_addr: str, notification: AlertNotification) -> None:
        msg = EmailMessage()
        msg["Subject"] = f"[Erris {notification.rule_type}] {notification.title}"
        msg["From"] = self._smtp_from
        msg["To"] = to_addr
        msg.set_content(notification.summary)
        with smtplib.SMTP(self._smtp_host, self._smtp_port, timeout=10) as server:
            server.send_message(msg)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class AlertEvaluator:
    def __init__(self, dispatcher: NotificationDispatcher) -> None:
        self._dispatcher = dispatcher

    async def evaluate(
        self,
        session: AsyncSession,
        project_id: UUID,
        issue: Issue,
        is_new_issue: bool,
        reopened: bool,
        has_new_release: bool,
    ) -> list[AlertNotification]:
        rules = (
            await session.scalars(
                select(Alert).where(Alert.project_id == project_id, Alert.is_enabled.is_(True))
            )
        ).all()

        now = datetime.now(timezone.utc)
        triggered: list[AlertNotification] = []

        for rule in rules:
            should_fire = False
            summary = ""
            cfg = rule.threshold_config or {}

            if rule.rule_type == "new_issue" and is_new_issue:
                should_fire = True
                summary = f"New issue detected: {issue.title}"
            elif rule.rule_type == "regression" and (reopened or (is_new_issue and has_new_release)):
                should_fire = True
                summary = f"Release regression detected for issue: {issue.title}"
            elif rule.rule_type == "spike":
                cooldown_min = int(cfg.get("cooldown_minutes", 5))
                if rule.last_triggered_at and (_as_utc(rule.last_triggered_at) + timedelta(minutes=cooldown_min)) > now:
                    continue
                window_min = int(cfg.get("window_minutes", 5))
                threshold = int(cfg.get("threshold_count", 10))
                since = now - timedelta(minutes=window_min)
                recent_count = int(
                    await session.scalar(
                        select(func.count(Event.id)).where(
                            Event.project_id == project_id,
                            Event.timestamp >= since,
                        )
                    )
                    or 0
                )
                if recent_count >= threshold:
                    should_fire = True
                    summary = f"Error spike: {recent_count} events in last {window_min}m (threshold {threshold})"

            if should_fire:
                rule.last_triggered_at = now
                note = AlertNotification(
                    alert_id=str(rule.id),
                    project_id=str(project_id),
                    issue_id=str(issue.id),
                    rule_type=rule.rule_type,
                    title=issue.title,
                    summary=summary,
                    channels=rule.channels or {},
                )
                triggered.append(note)

        for note in triggered:
            await self._dispatcher.dispatch(note)

        return triggered
