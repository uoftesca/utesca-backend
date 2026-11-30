"""
Portal-facing registration endpoints (authenticated).
"""

import csv
import io
from datetime import datetime, timezone
from typing import Dict, Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status

from domains.auth.dependencies import get_current_user, get_current_vp_or_admin
from domains.auth.models import UserResponse
from domains.events.analytics.service import AnalyticsService
from domains.events.attendance.models import CheckInResponse
from domains.events.attendance.service import AttendanceService
from domains.events.registrations.models import (
    EventReminderRequest,
    FileDeleteResponse,
    FileMeta,
    ManagementActionResponse,
    RegistrationFileUploadRequest,
    RegistrationStatusUpdate,
    RegistrationUpdateRequest,
    TicketCheckInRequest,
    TicketCheckInResponse,
)
from utils.rate_limit import light_rate_limit, medium_rate_limit

from .service import RegistrationService

router = APIRouter()


def get_registration_service() -> RegistrationService:
    return RegistrationService()


def get_analytics_service() -> AnalyticsService:
    return AnalyticsService()


def get_attendance_service() -> AttendanceService:
    return AttendanceService()


def _get_changed_field_labels(form_schema, previous: dict, updated: dict) -> list[str]:
    if not form_schema:
        return []
    return [
        field.get("label", field["id"])
        for field in form_schema.fields
        if previous.get(field["id"]) != updated.get(field["id"])
    ]


@router.post(
    "/registrations/{registration_id}/files",
    response_model=FileMeta,
    status_code=status.HTTP_201_CREATED,
)
async def upload_registration_file(
    registration_id: UUID,
    payload: RegistrationFileUploadRequest,
    _rl: None = Depends(medium_rate_limit("upload_event_registration_file_portal")),
    current_user: UserResponse = Depends(get_current_vp_or_admin),
    service: RegistrationService = Depends(get_registration_service),
):
    return service.upload_registration_file(registration_id, payload)


@router.delete(
    "/registrations/{registration_id}/files/{file_id}",
    response_model=FileDeleteResponse,
)
async def delete_registration_file(
    registration_id: UUID,
    file_id: UUID,
    _rl: None = Depends(medium_rate_limit("delete_event_registration_file_portal")),
    current_user: UserResponse = Depends(get_current_vp_or_admin),
    service: RegistrationService = Depends(get_registration_service),
):
    service.delete_registration_file(registration_id, file_id)
    return FileDeleteResponse(success=True)


@router.post(
    "/registrations/{registration_id}/check-in",
    status_code=status.HTTP_200_OK,
    response_model=TicketCheckInResponse,
)
async def check_in_registration(
    registration_id: UUID,
    payload: TicketCheckInRequest,
    _rl: None = Depends(light_rate_limit("check_in_event_registration")),
    current_user: UserResponse = Depends(get_current_user),
    service: RegistrationService = Depends(get_registration_service),
):
    """Consume a ticket QR token and check in the confirmed registration."""
    registration = service.check_in_registration(
        registration_id=registration_id,
        ticket_token=payload.ticket_token,
        checked_in_by=current_user.id,
    )
    return TicketCheckInResponse(
        id=registration.id,
        checked_in=registration.checked_in,
        checked_in_at=registration.checked_in_at,
        checked_in_by=registration.checked_in_by,
    )


@router.post(
    "/registrations/{registration_id}/manual-check-in",
    response_model=CheckInResponse,
)
async def manually_check_in_registration(
    registration_id: UUID,
    _rl: None = Depends(light_rate_limit("manually_check_in_event_registration")),
    current_user: UserResponse = Depends(get_current_vp_or_admin),
    service: AttendanceService = Depends(get_attendance_service),
):
    """Check in an attendee without scanning their ticket."""
    return service.check_in_attendee(registration_id, current_user.id)


@router.get(
    "/events/{event_id}/registrations",
    status_code=status.HTTP_200_OK,
)
async def list_registrations(
    event_id: UUID,
    status: Optional[str] = None,
    checked_in: Optional[bool] = None,
    page: int = 1,
    limit: int = 20,
    search: Optional[str] = None,
    _rl: None = Depends(light_rate_limit("get_event_registrations")),
    current_user: UserResponse = Depends(get_current_user),
    service: RegistrationService = Depends(get_registration_service),
):
    """
    List all registrations for a specific event with pagination and filtering.

    Supports filtering by status and searching by attendee name/email.
    Returns paginated results with metadata.
    """
    return service.list_registrations(
        event_id=event_id,
        status=status,
        checked_in=checked_in,
        page=page,
        limit=limit,
        search=search,
    )


@router.get(
    "/registrations/{registration_id}",
    status_code=status.HTTP_200_OK,
)
async def get_registration(
    registration_id: UUID,
    _rl: None = Depends(light_rate_limit("get_event_registration")),
    current_user: UserResponse = Depends(get_current_user),
    service: RegistrationService = Depends(get_registration_service),
):
    """
    Get detailed information about a specific registration.

    Returns full registration details including form data, timestamps,
    review information, check-in status, and RSVP link (if accepted).

    Raises:
        HTTPException: 404 if registration not found
    """
    registration = service.get_registration_detail(registration_id)
    return {"registration": registration}


@router.put(
    "/registrations/{registration_id}/application",
    response_model=ManagementActionResponse,
)
async def update_application(
    registration_id: UUID,
    payload: RegistrationUpdateRequest,
    background_tasks: BackgroundTasks,
    _rl: None = Depends(medium_rate_limit("update_event_registration_application_portal")),
    current_user: UserResponse = Depends(get_current_vp_or_admin),
    service: RegistrationService = Depends(get_registration_service),
):
    application = service.get_editable_application(registration_id) if payload.notify_applicant else None
    registration = service.update_application(registration_id, payload.form_data)
    if application:
        previous, event = application
        changed_fields = _get_changed_field_labels(
            event.registration_form_schema,
            previous.form_data,
            payload.form_data,
        )
        editor_name = current_user.preferred_name or current_user.first_name
        editor_name = f"{editor_name} {current_user.last_name}".strip()
        if changed_fields:
            background_tasks.add_task(
                service.send_application_updated_email,
                registration=registration,
                event=event,
                changed_fields=changed_fields,
                editor_name=editor_name,
                editor_role=current_user.display_role,
            )
    return ManagementActionResponse(
        success=True,
        status=registration.status,
        message="Application updated successfully.",
    )


@router.patch(
    "/registrations/{registration_id}/status",
    status_code=status.HTTP_200_OK,
)
async def update_status(
    registration_id: UUID,
    payload: RegistrationStatusUpdate,
    background_tasks: BackgroundTasks,
    _rl: None = Depends(medium_rate_limit("set_event_registration_status")),
    current_user: UserResponse = Depends(get_current_vp_or_admin),
    service: RegistrationService = Depends(get_registration_service),
):
    """
    Update registration status (accept, reject, or waitlist application).

    VPs and Co-Presidents can update application status.
    Email notifications are sent for accept and reject actions only:
    - Acceptance email: includes RSVP link for attendance confirmation
    - Rejection email: polite notification with encouragement for future events
    - Waitlist: no email is sent — this is an internal action only

    Email templates can be customized per event using acceptance_email_template
    and rejection_email_template fields. If no custom template is provided,
    system defaults are used. Templates support variables: {{full_name}},
    {{event_title}}, {{event_datetime}}, {{event_location}}, {{rsvp_link}}.

    Email sending happens asynchronously and failures do not block the status update.

    Returns:
        Success response with updated registration and optional RSVP link

    Raises:
        HTTPException: 400 if invalid status provided
        HTTPException: 403 if user lacks VP/admin permissions
        HTTPException: 404 if registration not found
    """
    if payload.status == "accepted":
        updated, event, rsvp_token = service.accept_application(registration_id, current_user.id)

        # Queue acceptance email
        background_tasks.add_task(
            service.send_acceptance_email,
            registration=updated,
            event=event,
            raw_token=rsvp_token.value,
            expires_at=rsvp_token.record.expires_at,
        )

    elif payload.status == "rejected":
        updated = service.reject_application(registration_id, current_user.id)

        # Queue rejection email
        rejection_event = service.events_repo.get_by_id(updated.event_id)
        if rejection_event:
            background_tasks.add_task(
                service.send_rejection_email,
                registration=updated,
                event=rejection_event,
            )

    elif payload.status == "waitlist":
        updated = service.waitlist_application(registration_id, current_user.id)
        # No email
        # Manual waitlisting is an internal action; the applicant is not notified

    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid status")

    return {"success": True, "registration": updated}


@router.get(
    "/events/{event_id}/analytics",
    status_code=status.HTTP_200_OK,
)
async def analytics(
    event_id: UUID,
    _rl: None = Depends(medium_rate_limit("get_event_analytics")),
    current_user: UserResponse = Depends(get_current_user),
    analytics_service: AnalyticsService = Depends(get_analytics_service),
):
    """
    Get comprehensive analytics for an event.

    Returns aggregated statistics including:
    - Registration counts by status
    - Confirmation and attendance rates
    - Timeline of registration activity
    - Check-in statistics

    Returns:
        EventAnalyticsResponse with all analytics data

    Raises:
        HTTPException: 404 if event not found
    """
    return analytics_service.get_event_analytics(event_id)


@router.get(
    "/events/{event_id}/registrations/export",
    status_code=status.HTTP_200_OK,
)
async def export_registrations(
    event_id: UUID,
    status: Optional[str] = None,
    checked_in: Optional[bool] = None,
    _rl: None = Depends(medium_rate_limit("export_event_registrations")),
    current_user: UserResponse = Depends(get_current_user),
    service: RegistrationService = Depends(get_registration_service),
):
    """
    Export event registrations as CSV file.

    Generates a downloadable CSV containing all registration data for the
    specified event. Supports comma-separated multi-status filtering. Includes
    all dynamic form fields, file upload URLs, and handles nested/array values.

    Returns:
        CSV file as downloadable attachment with the event slug in the filename.

    Raises:
        HTTPException: 404 if event not found
    """
    slug, rows = service.export_registrations(
        event_id, [s.strip() for s in status.split(",")] if status else None, checked_in
    )

    fieldnames = list(rows[0].keys()) if rows else ["Registration ID"]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    csv_bytes = buf.getvalue().encode("utf-8")
    filename = f"event-registrations-{slug}.csv"
    return Response(
        content=csv_bytes,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Type": "text/csv",
        },
    )


@router.get(
    "/events/{event_id}/registrations/files/download",
    status_code=status.HTTP_200_OK,
)
async def download_registration_files(
    event_id: UUID,
    status: Optional[str] = None,
    checked_in: Optional[bool] = None,
    _rl: None = Depends(medium_rate_limit("download_event_registration_files")),
    current_user: UserResponse = Depends(get_current_vp_or_admin),
    service: RegistrationService = Depends(get_registration_service),
):
    """
    Download all uploaded files from accepted/confirmed registrations as a ZIP.

    Each file inside the ZIP is renamed to ``lastname-firstname-fieldname.ext``.
    Duplicate names are automatically suffixed with -2, -3, etc. Files from
    rejected, submitted, or deleted registrations are excluded.

    Returns:
        ZIP file as a downloadable attachment. Includes an ``X-Download-Errors``
        header if any individual file downloads failed during archive creation.

    Raises:
        HTTPException: 404 if event not found or no files are available.
    """
    slug, zip_bytes, error_count = service.download_files_as_zip(
        event_id, [s.strip() for s in status.split(",")] if status else None, checked_in
    )

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"{slug}-files-{timestamp}.zip"

    headers: Dict[str, str] = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Content-Type": "application/zip",
    }
    if error_count > 0:
        headers["X-Download-Errors"] = str(error_count)

    return Response(content=zip_bytes, media_type="application/zip", headers=headers)


@router.post(
    "/events/{event_id}/registrations/notify",
    status_code=status.HTTP_202_ACCEPTED,
)
async def notify_confirmed_registrants(
    event_id: UUID,
    background_tasks: BackgroundTasks,
    _rl: None = Depends(medium_rate_limit("notify_event_registrants")),
    current_user: UserResponse = Depends(get_current_vp_or_admin),
    service: RegistrationService = Depends(get_registration_service),
    payload: Optional[EventReminderRequest] = None,
):
    """
    Queue a reminder for every unique confirmed registrant email.

    The request body is optional. When ``body`` contains non-blank text it
    replaces the default reminder body; otherwise the default is sent.
    """
    event, recipients = service.prepare_event_reminder(event_id)
    custom_body = payload.body if payload and payload.body and payload.body.strip() else None
    background_tasks.add_task(service.send_event_reminders, event, recipients, custom_body)
    return {"success": True, "queued": len(recipients)}
