"""
Event service - Business logic for event management operations.

This module handles business logic for event management.
"""

import logging
import re
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status

from core.config import get_settings
from core.database import get_schema
from supabase import Client, create_client
from utils.google_drive_service import generate_direct_link
from utils.zeffy import ZeffyUnavailableError, resolve_campaign_id

from .models import (
    EventCreate,
    EventListResponse,
    EventResponse,
    EventStatus,
    EventUpdate,
    RegistrationFormSchema,
)
from .registrations.repository import RegistrationsRepository
from .repository import EventRepository

# Set up logger for this module
logger = logging.getLogger(__name__)


class EventService:
    """Service class for event management operations."""

    def __init__(self):
        self.settings = get_settings()
        self.schema = get_schema()
        # Use admin client to bypass RLS (endpoints are protected by authentication)
        self.supabase = self._get_admin_client()
        self.repository = EventRepository(self.supabase, self.schema)

    def _get_admin_client(self) -> Client:
        """
        Get Supabase client with service role key for admin operations.

        Returns:
            Client: Supabase client with admin privileges
        """
        return create_client(self.settings.SUPABASE_URL, self.settings.SUPABASE_SECRET_KEY)

    def _convert_google_drive_url_if_needed(self, url: Optional[str]) -> Optional[str]:
        """
        Convert Google Drive URL to direct download link if needed.

        Args:
            url: Image URL (may be None)

        Returns:
            Direct download URL if conversion successful, original URL otherwise
        """
        if not url:
            return url

        # Check if it's a Google Drive URL
        if "drive.google.com" not in url:
            return url

        # Check if it's already a direct download link
        if "uc?export=download" in url:
            return url

        # Convert to direct download link
        result = generate_direct_link(url)
        if result.error:
            # If conversion fails, log the error but use original URL
            # This allows the operation to proceed even if conversion fails
            logger.warning(
                f"Failed to convert Google Drive URL to direct download link: {result.error}. "
                f"Original URL: {url}. Using original URL."
            )
            return url

        return result.direct_url or url

    # ------------------------------------------------------------------ #
    # Slug helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _slugify(text: str) -> str:
        slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower())
        slug = re.sub(r"-+", "-", slug).strip("-")
        return slug

    def _build_slug(self, title: str, event_year: int) -> str:
        title_with_year = title
        if str(event_year) not in title:
            title_with_year = f"{title} {event_year}"
        return self._slugify(title_with_year)

    def _ensure_unique_slug(self, base_slug: str, current_id: Optional[UUID] = None) -> str:
        slug = base_slug
        counter = 1
        existing = self.repository.get_by_slug(slug)
        while existing and (current_id is None or existing.id != current_id):
            counter += 1
            slug = f"{base_slug}-{counter}"
            existing = self.repository.get_by_slug(slug)
        return slug

    # ------------------------------------------------------------------ #
    # Event operations
    # ------------------------------------------------------------------ #
    def get_events(
        self,
        status: Optional[EventStatus] = None,
        limit: Optional[int] = None,
        offset: Optional[int] = None,
    ) -> EventListResponse:
        """
        Get all events with optional filtering.

        Args:
            status: Filter by status
            limit: Number of records to return
            offset: Number of records to skip

        Returns:
            EventListResponse: List of events
        """
        events, _ = self.repository.get_all(status=status, limit=limit, offset=offset)
        return EventListResponse(events=events)

    def get_event_by_id(self, event_id: UUID) -> EventResponse:
        """
        Get a single event by ID.

        Args:
            event_id: Event UUID

        Returns:
            EventResponse: Event data

        Raises:
            HTTPException: If event not found
        """
        event = self.repository.get_by_id(event_id)
        if not event:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Event with id {event_id} not found",
            )
        return event

    def create_event(self, event_data: EventCreate, created_by: UUID) -> EventResponse:
        """
        Create a new event.
        """
        self._resolve_zeffy_campaign(event_data.registration_form_schema)
        try:
            if event_data.image_url:
                event_data.image_url = self._convert_google_drive_url_if_needed(event_data.image_url)

            if not event_data.slug:
                year = event_data.date_time.year
                base_slug = self._build_slug(event_data.title, year)
                event_data.slug = self._ensure_unique_slug(base_slug)

            return self.repository.create(event_data, created_by=created_by)
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to create event: {str(e)}",
            ) from e

    def update_event(self, event_id: UUID, event_data: EventUpdate) -> EventResponse:
        """
        Update an existing event.
        """
        if event_data.image_url:
            event_data.image_url = self._convert_google_drive_url_if_needed(event_data.image_url)

        current = self.repository.get_by_id(event_id)
        if not current:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Event with id {event_id} not found",
            )

        new_title = event_data.title or current.title
        new_date = event_data.date_time or current.date_time

        desired_slug = event_data.slug
        if not desired_slug:
            base_slug = self._build_slug(new_title, new_date.year)
            desired_slug = base_slug

        if desired_slug != current.slug:
            desired_slug = self._ensure_unique_slug(desired_slug, current_id=current.id)
        else:
            desired_slug = current.slug

        event_data.slug = desired_slug
        self._resolve_zeffy_campaign(event_data.registration_form_schema)

        event = self.repository.update(event_id, event_data)
        if not event:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Event with id {event_id} not found",
            )
        return event

    @staticmethod
    def _resolve_zeffy_campaign(form_schema: Optional[RegistrationFormSchema]) -> None:
        """Paid events: look up the Zeffy campaign behind the payment link and store its id."""
        if not form_schema or not form_schema.payment:
            return
        payment = form_schema.payment
        payment.zeffy_link = payment.zeffy_link.strip()
        try:
            payment.zeffy_campaign_id = resolve_campaign_id(payment.zeffy_link)
        except ZeffyUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Could not reach Zeffy to check the payment link. Please try saving again.",
            ) from exc
        if not payment.zeffy_campaign_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The Zeffy payment link does not match any Zeffy form of the UTESCA organization.",
            )

    def delete_event(self, event_id: UUID) -> None:
        """
        Delete an event.

        Args:
            event_id: Event UUID

        Raises:
            HTTPException: If event not found or deletion fails
        """
        # Check if event exists
        event = self.repository.get_by_id(event_id)
        if not event:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Event with id {event_id} not found",
            )

        # Delete the event
        success = self.repository.delete(event_id)
        if not success:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to delete event with id {event_id}",
            )

    def _is_event_at_capacity(self, event_id: UUID) -> bool:
        """
        Check whether an event has reached its maximum capacity.

        Counts registrations that occupy capacity (accepted + confirmed).
        Returns True if the total is greater than or equal to the event's max_capacity.
        """
        event = self.repository.get_by_id(event_id)
        if not event:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Event with id {event_id} not found",
            )

        if event.max_capacity is None:
            return False

        reg_repo = RegistrationsRepository(self.supabase, self.schema)
        accepted_count = reg_repo.count_by_status(event.id, "accepted")
        confirmed_count = reg_repo.count_by_status(event.id, "confirmed")

        return (accepted_count + confirmed_count) >= event.max_capacity
