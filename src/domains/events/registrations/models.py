"""
Pydantic models for event registrations and related payloads.
"""

from datetime import date, datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

RegistrationStatus = Literal[
    "pending_verification",
    "submitted",
    "withdrawn",
    "accepted",
    "rejected",
    "confirmed",
    "not_attending",
    "waitlist",
]


class FileMeta(BaseModel):
    """Metadata for a registration file upload."""

    id: UUID
    registration_id: Optional[UUID] = None
    event_id: UUID
    field_name: str
    file_url: str
    file_name: str
    file_size: int
    mime_type: str
    upload_session_id: str
    uploaded_at: datetime
    scheduled_deletion_date: Optional[date] = None
    deleted: bool
    deleted_at: Optional[datetime] = None

    model_config = ConfigDict(
        from_attributes=True,
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RegistrationBase(BaseModel):
    """Base registration representation."""

    id: UUID
    event_id: UUID
    email: Optional[str] = None
    form_data: Dict[str, Any]
    status: RegistrationStatus
    submitted_at: datetime
    reviewed_by: Optional[UUID] = None
    reviewed_at: Optional[datetime] = None
    confirmed_at: Optional[datetime] = None
    checked_in: bool
    checked_in_at: Optional[datetime] = None
    checked_in_by: Optional[UUID] = None
    zeffy_payment_id: Optional[str] = None
    payment_verified_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RegistrationCreateRequest(BaseModel):
    """Payload for public registration submission."""

    form_data: Dict[str, Any]
    upload_session_id: str

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RegistrationUpdateRequest(BaseModel):
    """Editable registration form values."""

    form_data: Dict[str, Any]
    notify_applicant: bool = False

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


EVENT_REMINDER_BODY_MAX_LENGTH = 10000


class EventReminderRequest(BaseModel):
    """Optional overrides for the reminder sent to confirmed registrants."""

    body: Optional[str] = Field(default=None, max_length=EVENT_REMINDER_BODY_MAX_LENGTH)

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RegistrationVerificationRequest(BaseModel):
    """Raw verification token submitted from the email link."""

    token: str = Field(min_length=1)


class ManagementTokenRequest(BaseModel):
    """Raw management token exchanged for a registration session."""

    token: str = Field(min_length=1)


class ManagementActionResponse(BaseModel):
    """Response after a registration management action."""

    success: bool
    status: RegistrationStatus
    message: str


class TicketCheckInRequest(BaseModel):
    """Ticket token submitted by the staff check-in scanner."""

    ticket_token: str = Field(min_length=1)


class TicketCheckInResponse(BaseModel):
    """Response after consuming a ticket token."""

    id: UUID
    checked_in: bool
    checked_in_at: datetime
    checked_in_by: UUID


class RsvpTokenRequest(BaseModel):
    """Raw one-time RSVP token submitted from the acceptance link."""

    token: str = Field(min_length=1)


class RegistrationResponse(RegistrationBase):
    """Registration response without file details."""

    rsvp_link: Optional[str] = None


class RegistrationWithFilesResponse(RegistrationResponse):
    """Registration response including uploaded files."""

    files: List[FileMeta] = Field(default_factory=list)


class RegistrationStatusUpdate(BaseModel):
    """Portal status update request."""

    status: Literal["accepted", "rejected", "waitlist"]

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RegistrationListPagination(BaseModel):
    """Pagination metadata."""

    total: int
    page: int
    limit: int
    total_pages: int

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RegistrationListResponse(BaseModel):
    """List response with pagination."""

    registrations: List[RegistrationResponse]
    pagination: RegistrationListPagination

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RegistrationTimelineEntry(BaseModel):
    """Timeline aggregation entry."""

    date: date
    count: int

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RegistrationStatusBreakdown(BaseModel):
    """Breakdown of registration statuses."""

    submitted: int
    accepted: int
    rejected: int
    confirmed: int
    not_attending: int
    checked_in: int
    waitlist: int

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RegistrationAnalyticsResponse(BaseModel):
    """Analytics response for an event."""

    total_registrations: int
    by_status: RegistrationStatusBreakdown
    approval_rate: float
    attendance_rate: float
    registration_timeline: List[RegistrationTimelineEntry]

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class FileUploadRequest(BaseModel):
    """Payload for Uploadthing callback endpoint."""

    upload_session_id: str
    field_name: str
    file_url: str
    file_name: str
    file_size: int
    mime_type: str
    event_id: UUID

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class FileUploadResponse(BaseModel):
    """Response after uploading a file."""

    success: bool
    file_id: UUID

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RegistrationFileUploadRequest(BaseModel):
    """Payload for attaching an uploaded file to an existing registration."""

    field_name: str
    file_url: str
    file_name: str
    file_size: int
    mime_type: str

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class FileDeleteRequest(BaseModel):
    """Payload for deleting a pre-submission upload."""

    upload_session_id: str
    field_name: str

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class FileDeleteResponse(BaseModel):
    """Response after deleting a file."""

    success: bool

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RsvpDetailsResponse(BaseModel):
    """Response for viewing RSVP details."""

    event: dict
    registration: dict
    already_confirmed: bool

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RsvpEventDetails(BaseModel):
    """Event details for RSVP response."""

    title: str
    date_time: datetime | None
    end_date_time: datetime | None = None
    location: str | None
    description: str | None

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RsvpRegistrationDetails(BaseModel):
    """Registration details for RSVP response."""

    status: RegistrationStatus
    submitted_at: datetime
    confirmed_at: datetime | None

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RsvpConfirmResponse(BaseModel):
    """Response after confirming RSVP."""

    success: bool
    message: str
    event: RsvpEventDetails

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RsvpDeclineResponse(BaseModel):
    """Response after declining RSVP."""

    success: bool
    status: RegistrationStatus
    message: str
    final: bool  # Indicates this change is final

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RsvpDetailsByIdResponse(BaseModel):
    """Response for viewing RSVP details by registration ID."""

    event: RsvpEventDetails
    registration: RsvpRegistrationDetails
    current_status: RegistrationStatus
    can_confirm: bool  # Can user confirm attendance?
    can_decline: bool  # Can user decline?
    is_final: bool  # Is status final (no more changes)?
    event_has_passed: bool  # Has event date passed?
    within_rsvp_cutoff: bool  # Within 24-hour cutoff period?

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )
