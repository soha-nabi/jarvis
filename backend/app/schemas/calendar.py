from datetime import datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator, model_validator

CalendarEventSource = Literal["google_calendar", "jarvis", "manual"]
CalendarEventStatus = Literal["confirmed", "tentative", "cancelled"]
DEFAULT_TIMEZONE = "Asia/Kolkata"


def _validate_timezone_name(tz_name: str) -> str:
    cleaned = tz_name.strip() or DEFAULT_TIMEZONE
    try:
        ZoneInfo(cleaned)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Invalid IANA timezone: {cleaned}") from exc
    return cleaned


def ensure_aware_datetime(dt: datetime, tz_name: str = DEFAULT_TIMEZONE) -> datetime:
    """Attach the given IANA timezone if dt is naive."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=ZoneInfo(tz_name))
    return dt


class GoogleOAuthStartResponse(BaseModel):
    configured: bool
    authorization_url: str | None = None
    redirect_uri: str | None = None


class GoogleOAuthStatusResponse(BaseModel):
    connected: bool
    account_label: str | None = None
    scopes: list[str] = Field(default_factory=list)
    expires_at: str | None = None
    last_error: str | None = None


class CalendarEventRecord(BaseModel):
    id: UUID
    owner_id: UUID
    external_event_id: str | None = None
    commitment_id: UUID | None = None
    title: str
    description: str | None = None
    start_at: str
    end_at: str
    timezone: str = DEFAULT_TIMEZONE
    meeting_link: str | None = None
    source: str
    status: str
    has_conflict: bool = False
    created_at: str | None = None
    updated_at: str | None = None


class CalendarEventCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    start_at: datetime
    end_at: datetime
    timezone: str = DEFAULT_TIMEZONE
    commitment_id: UUID | None = None
    sync_to_google: bool = True

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Event title cannot be empty")
        return stripped

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        return _validate_timezone_name(value)

    @model_validator(mode="after")
    def validate_range(self) -> "CalendarEventCreateRequest":
        self.start_at = ensure_aware_datetime(self.start_at, self.timezone)
        self.end_at = ensure_aware_datetime(self.end_at, self.timezone)
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class CalendarEventUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    start_at: datetime | None = None
    end_at: datetime | None = None
    timezone: str | None = None
    status: CalendarEventStatus | None = None
    commitment_id: UUID | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Event title cannot be empty")
        return stripped

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_timezone_name(value)

    @model_validator(mode="after")
    def validate_fields(self) -> "CalendarEventUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided to update an event")
        tz = self.timezone or DEFAULT_TIMEZONE
        if self.start_at is not None:
            self.start_at = ensure_aware_datetime(self.start_at, tz)
        if self.end_at is not None:
            self.end_at = ensure_aware_datetime(self.end_at, tz)
        if self.start_at is not None and self.end_at is not None and self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class CalendarRescheduleRequest(BaseModel):
    start_at: datetime
    end_at: datetime
    timezone: str = DEFAULT_TIMEZONE

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        return _validate_timezone_name(value)

    @model_validator(mode="after")
    def validate_range(self) -> "CalendarRescheduleRequest":
        self.start_at = ensure_aware_datetime(self.start_at, self.timezone)
        self.end_at = ensure_aware_datetime(self.end_at, self.timezone)
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class AvailabilityCheckRequest(BaseModel):
    start_at: datetime
    end_at: datetime
    timezone: str = DEFAULT_TIMEZONE
    max_suggestions: int = Field(default=3, ge=1, le=10)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        return _validate_timezone_name(value)

    @model_validator(mode="after")
    def validate_range(self) -> "AvailabilityCheckRequest":
        self.start_at = ensure_aware_datetime(self.start_at, self.timezone)
        self.end_at = ensure_aware_datetime(self.end_at, self.timezone)
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class TimeSlotSuggestion(BaseModel):
    start_at: str
    end_at: str
    timezone: str


class AvailabilityCheckResponse(BaseModel):
    available: bool
    has_conflict: bool
    conflicts: list[CalendarEventRecord] = Field(default_factory=list)
    suggested_slots: list[TimeSlotSuggestion] = Field(default_factory=list)


class CalendarSyncResponse(BaseModel):
    ok: bool = True
    synced: int
    events: list[CalendarEventRecord] = Field(default_factory=list)
