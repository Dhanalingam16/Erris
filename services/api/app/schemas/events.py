from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


EventLevel = Literal["fatal", "error", "warning", "info"]
Platform = Literal[
    "javascript",
    "node",
    "browser",
    "nextjs-server",
    "nextjs-edge",
    "nextjs-client",
    "python",
    "fastapi",
    "django",
    "flask",
]


class StackFrameSchema(BaseModel):
    filename: str | None = None
    function: str | None = None
    lineno: int | None = None
    colno: int | None = None
    in_app: bool | None = None


class StacktraceSchema(BaseModel):
    frames: list[StackFrameSchema] = Field(default_factory=list, max_length=100)


class ExceptionMechanismSchema(BaseModel):
    type: str = "generic"
    handled: bool = True


class ExceptionPayloadSchema(BaseModel):
    type: str = Field(min_length=1, max_length=256)
    value: str = Field(max_length=8192)
    mechanism: ExceptionMechanismSchema = Field(default_factory=ExceptionMechanismSchema)
    stacktrace: StacktraceSchema = Field(default_factory=StacktraceSchema)


class BreadcrumbSchema(BaseModel):
    timestamp: str
    category: str = "default"
    type: Literal["http", "navigation", "manual", "lifecycle", "default"] = "default"
    level: EventLevel | None = None
    message: str | None = None
    data: dict[str, Any] | None = None


class RequestContextSchema(BaseModel):
    method: str | None = None
    url: str | None = None
    route: str | None = None
    headers: dict[str, str] | None = None


class SdkInfoSchema(BaseModel):
    name: str
    version: str


class ErrisEventV1Schema(BaseModel):
    schema_version: Literal["1.0"] = "1.0"
    event_id: UUID
    timestamp: str
    level: EventLevel = "error"
    platform: Platform = "javascript"
    environment: str = Field(default="production", max_length=64)
    release: str | None = Field(default=None, max_length=128)
    exception: ExceptionPayloadSchema
    request: RequestContextSchema | None = None
    breadcrumbs: list[BreadcrumbSchema] = Field(default_factory=list, max_length=50)
    contexts: dict[str, Any] = Field(default_factory=dict)
    tags: dict[str, str] = Field(default_factory=dict)
    extra: dict[str, Any] = Field(default_factory=dict)
    sdk: SdkInfoSchema


class EventBatchEnvelopeSchema(BaseModel):
    sent_at: str
    sdk: SdkInfoSchema
    events: list[ErrisEventV1Schema] = Field(min_length=1, max_length=20)


class IngestBatchResponse(BaseModel):
    accepted: int
    rejected: int
    batch_id: str
