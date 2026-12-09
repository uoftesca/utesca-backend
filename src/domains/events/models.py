"""
Event domain models.

Pydantic models for event-related data structures.
"""

from datetime import datetime
from typing import List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

# ============================================================================
# Enums (matching database schema)
# ============================================================================

EventStatus = Literal["draft", "pending_approval", "sent_back", "published"]


class EmailTemplate(BaseModel):
    """Email template for acceptance/rejection notifications."""

    subject: str = Field(..., min_length=1, max_length=500)
    body: str = Field(..., min_length=1, max_length=5000)

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


FormFieldType = Literal["text", "textarea", "select", "radio", "checkbox", "file"]
AllowedFileType = Literal["application/pdf", "image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"]


class FieldValidationSchema(BaseModel):
    """Validation for a form field."""

    min_length: Optional[int] = None
    max_length: Optional[int] = None
    pattern: Optional[str] = None
    allowed_types: Optional[list[AllowedFileType]] = None
    max_size: Optional[int] = None

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class FormFieldSchema(BaseModel):
    """Form field for a form."""

    id: str = Field(..., min_length=1, max_length=50)
    type: FormFieldType
    label: Optional[str] = Field(default=None, min_length=1, max_length=200)
    placeholder: Optional[str] = Field(default=None, min_length=1, max_length=100)
    helper_text: Optional[str] = Field(default=None, min_length=1, max_length=300)
    options: Optional[list[str]] = None
    validation: Optional[FieldValidationSchema] = None
    required: bool = False
    editable: bool = False

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class PaymentConfig(BaseModel):
    """Zeffy payment settings; present only on paid events."""

    zeffy_link: str = Field(..., min_length=1, max_length=500)
    zeffy_campaign_id: Optional[str] = None  # resolved from zeffy_link by the backend on save

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class RegistrationFormSchema(BaseModel):
    """Schema definition for dynamic registration form."""

    auto_accept: bool = False
    fields: List[FormFieldSchema] = Field(default_factory=list)
    payment: Optional[PaymentConfig] = None

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


# ============================================================================
# Request Models
# ============================================================================


class EventCreate(BaseModel):
    """Request to create a new event."""

    slug: Optional[str] = Field(None, min_length=1)
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    date_time: datetime
    end_date_time: Optional[datetime] = None
    location: Optional[str] = Field(None, max_length=255)
    registration_deadline: Optional[datetime] = None
    status: EventStatus = Field(default="draft")
    registration_form_schema: Optional[RegistrationFormSchema] = None
    max_capacity: Optional[int] = Field(None, gt=0)
    image_url: Optional[str] = None
    category: Optional[str] = None
    image_position: Optional[str] = None
    album_link: Optional[str] = None
    registration_link: Optional[str] = None
    acceptance_email_template: Optional[EmailTemplate] = None
    rejection_email_template: Optional[EmailTemplate] = None
    waitlisted_email_template: Optional[EmailTemplate] = None
    meeting_link: Optional[str] = None
    meeting_password: Optional[str] = None

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class EventUpdate(BaseModel):
    """Request to update an event (all fields optional)."""

    slug: Optional[str] = Field(None, min_length=1)
    title: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    date_time: Optional[datetime] = None
    end_date_time: Optional[datetime] = None
    location: Optional[str] = Field(None, max_length=255)
    registration_deadline: Optional[datetime] = None
    status: Optional[EventStatus] = None
    registration_form_schema: Optional[RegistrationFormSchema] = None
    max_capacity: Optional[int] = Field(None, gt=0)
    image_url: Optional[str] = None
    category: Optional[str] = None
    image_position: Optional[str] = None
    album_link: Optional[str] = None
    registration_link: Optional[str] = None
    acceptance_email_template: Optional[EmailTemplate] = None
    rejection_email_template: Optional[EmailTemplate] = None
    waitlisted_email_template: Optional[EmailTemplate] = None
    meeting_link: Optional[str] = None
    meeting_password: Optional[str] = None

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


# ============================================================================
# Response Models
# ============================================================================


class EventResponse(BaseModel):
    """Event response model with all fields."""

    id: UUID
    slug: str
    title: str
    description: Optional[str] = None
    date_time: datetime
    end_date_time: Optional[datetime] = None
    location: Optional[str] = None
    registration_deadline: Optional[datetime] = None
    status: EventStatus
    created_by: Optional[UUID] = None
    registration_form_schema: Optional[RegistrationFormSchema] = None
    max_capacity: Optional[int] = None
    image_url: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    approved_by: Optional[UUID] = None
    approved_at: Optional[datetime] = None
    category: Optional[str] = None
    image_position: Optional[str] = None
    album_link: Optional[str] = None
    registration_link: Optional[str] = None
    acceptance_email_template: Optional[EmailTemplate] = None
    rejection_email_template: Optional[EmailTemplate] = None
    waitlisted_email_template: Optional[EmailTemplate] = None
    meeting_link: Optional[str] = None
    meeting_password: Optional[str] = None

    model_config = ConfigDict(from_attributes=True, alias_generator=to_camel, populate_by_name=True)


class EventListResponse(BaseModel):
    """List of events response."""

    events: List[EventResponse]

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


# ============================================================================
# Legacy Models (kept for backward compatibility during migration)
# ============================================================================


class Event(BaseModel):
    """Legacy model representing a single event (deprecated)."""

    title: str
    date: str
    description: Optional[str] = ""
    category: Optional[str] = ""
    registrationLink: Optional[str] = ""
    image: Optional[str] = ""
    imagePosition: Optional[str | int] = "center"
    albumLink: Optional[str] = ""


class Store(BaseModel):
    """Legacy model representing the event store collection (deprecated)."""

    events: List[Event] = Field(default_factory=list)
