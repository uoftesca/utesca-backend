"""
Tests for Zeffy payment verification on paid-event registrations.
"""

from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from postgrest.exceptions import APIError

from domains.events.models import PaymentConfig, RegistrationFormSchema
from domains.events.registrations.service import (
    PAYMENT_ALREADY_USED,
    PAYMENT_VERIFICATION_FAILED,
    RegistrationService,
)
from utils import zeffy
from utils.zeffy import PaymentCheckResult, ZeffyUnavailableError, find_payment

LINK = "https://www.zeffy.com/en-CA/ticketing/utesca-gala"
CAMPAIGN_ID = "c1b2c3d4"


def _payment(pid, email, refund_status="none", status="succeeded"):
    return {"id": pid, "status": status, "refund_status": refund_status, "buyer": {"email": email}}


# ---------------------------------------------------------------------------
# utils.zeffy
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url,expected",
    [
        (LINK, "utesca-gala"),
        ("https://zeffy.com/fr-CA/ticketing/UTESCA-Gala?utm=x", "utesca-gala"),
        ("www.zeffy.com/embed/ticketing/utesca-gala/", "utesca-gala"),
        ("https://evil.example.com/ticketing/utesca-gala", None),
        (None, None),
    ],
)
def test_link_slug(url, expected):
    assert zeffy._link_slug(url) == expected


def test_resolve_campaign_id_matches_campaign_url():
    campaigns = [
        {"id": "other", "url": "https://zeffy.com/en-CA/donation-form/other"},
        {"id": CAMPAIGN_ID, "url": "https://zeffy.com/en-CA/ticketing/utesca-gala"},
    ]
    with patch.object(zeffy, "_list", return_value=iter(campaigns)):
        assert zeffy.resolve_campaign_id(LINK) == CAMPAIGN_ID


def test_resolve_campaign_id_no_match():
    with patch.object(zeffy, "_list", return_value=iter([])):
        assert zeffy.resolve_campaign_id(LINK) is None


@pytest.mark.parametrize(
    "payments,used,expected",
    [
        ([_payment("p1", "Jane@Mail.utoronto.ca ")], set(), PaymentCheckResult("paid", "p1")),
        ([_payment("p1", "someone@else.ca")], set(), PaymentCheckResult("not_found")),
        ([], set(), PaymentCheckResult("not_found")),
        ([_payment("p1", "jane@mail.utoronto.ca", refund_status="full")], set(), PaymentCheckResult("refunded")),
        (
            [_payment("p1", "jane@mail.utoronto.ca", refund_status="partial")],
            set(),
            PaymentCheckResult("paid", "p1"),
        ),
        ([_payment("p1", "jane@mail.utoronto.ca")], {"p1"}, PaymentCheckResult("already_used")),
        (
            [_payment("p1", "jane@mail.utoronto.ca"), _payment("p2", "jane@mail.utoronto.ca")],
            {"p1"},
            PaymentCheckResult("paid", "p2"),
        ),
        ([_payment("p1", "jane@mail.utoronto.ca", status="failed")], set(), PaymentCheckResult("not_found")),
    ],
)
def test_find_payment(payments, used, expected):
    with patch.object(zeffy, "_list", return_value=iter(payments)) as list_mock:
        assert find_payment(CAMPAIGN_ID, "jane@mail.utoronto.ca", used) == expected
    list_mock.assert_called_once_with("/payments", {"campaign": CAMPAIGN_ID, "status": "succeeded"})


def test_list_without_api_key_is_unavailable():
    with patch.object(zeffy, "get_settings", return_value=Mock(ZEFFY_API_KEY=None)):
        with pytest.raises(ZeffyUnavailableError):
            list(zeffy._list("/payments", {}))


# ---------------------------------------------------------------------------
# RegistrationService.submit_registration
# ---------------------------------------------------------------------------

EMAIL = "jane@mail.utoronto.ca"
FORM_DATA = {"email": EMAIL}


@pytest.fixture
def service():
    svc = RegistrationService.__new__(RegistrationService)
    svc.reg_repo = Mock()
    svc.reg_repo.list_used_zeffy_payment_ids.return_value = set()
    svc.reg_repo.create_pending_registration.return_value = (Mock(), Mock())
    svc.events_repo = Mock()
    svc.files_repo = Mock()
    svc.files_repo.get_files_by_upload_session.return_value = []
    return svc


def _event(paid=True):
    event = MagicMock()
    event.id = uuid4()
    event.registration_deadline = None
    event.registration_form_schema = RegistrationFormSchema(
        payment=PaymentConfig(zeffy_link=LINK, zeffy_campaign_id=CAMPAIGN_ID) if paid else None
    )
    return event


def _submit(service, event):
    service._get_event_or_404 = Mock(return_value=event)
    with (
        patch("domains.events.registrations.service.get_settings") as settings,
        patch("domains.events.registrations.service.IssuedToken"),
    ):
        settings.return_value.REGISTRATION_VERIFICATION_TOKEN_TTL_HOURS = 24
        return service.submit_registration("slug", dict(FORM_DATA), "session")


def test_free_event_skips_payment_check(service):
    with patch("domains.events.registrations.service.find_payment") as find_mock:
        _submit(service, _event(paid=False))
    find_mock.assert_not_called()
    assert service.reg_repo.create_pending_registration.call_args.kwargs["zeffy_payment_id"] is None


def test_paid_event_with_payment_stores_payment_id(service):
    with patch(
        "domains.events.registrations.service.find_payment", return_value=PaymentCheckResult("paid", "p1")
    ) as find_mock:
        _submit(service, _event())
    find_mock.assert_called_once_with(CAMPAIGN_ID, EMAIL, set())
    assert service.reg_repo.create_pending_registration.call_args.kwargs["zeffy_payment_id"] == "p1"


@pytest.mark.parametrize(
    "outcome,status_code",
    [("not_found", 402), ("refunded", 402), ("already_used", 409)],
)
def test_paid_event_rejections(service, outcome, status_code):
    with patch("domains.events.registrations.service.find_payment", return_value=PaymentCheckResult(outcome)):
        with pytest.raises(HTTPException) as exc:
            _submit(service, _event())
    assert exc.value.status_code == status_code
    if outcome == "not_found":
        assert EMAIL in exc.value.detail and LINK in exc.value.detail
    service.reg_repo.create_pending_registration.assert_not_called()


def test_zeffy_unavailable_is_a_distinct_error(service):
    with patch("domains.events.registrations.service.find_payment", side_effect=ZeffyUnavailableError("down")):
        with pytest.raises(HTTPException) as exc:
            _submit(service, _event())
    assert exc.value.status_code == 503
    assert exc.value.detail == PAYMENT_VERIFICATION_FAILED
    service.reg_repo.create_pending_registration.assert_not_called()


def test_concurrent_reuse_of_payment_maps_to_conflict(service):
    service.reg_repo.create_pending_registration.side_effect = APIError({"code": "23505", "message": "dup"})
    with patch("domains.events.registrations.service.find_payment", return_value=PaymentCheckResult("paid", "p1")):
        with pytest.raises(HTTPException) as exc:
            _submit(service, _event())
    assert exc.value.status_code == 409
    assert exc.value.detail == PAYMENT_ALREADY_USED


# ---------------------------------------------------------------------------
# RegistrationService.update_application
# ---------------------------------------------------------------------------


def test_email_change_blocked_on_paid_event(service):
    service.reg_repo.get_registration_by_id.return_value = Mock(email=EMAIL, event_id=uuid4())
    service.events_repo.get_by_id.return_value = _event()
    with pytest.raises(HTTPException) as exc:
        service.update_application(uuid4(), {"email": "other@mail.utoronto.ca"})
    assert exc.value.status_code == 400
    service.reg_repo.update_form_data.assert_not_called()


def test_same_email_allowed_on_paid_event(service):
    service.reg_repo.get_registration_by_id.return_value = Mock(email=EMAIL, event_id=uuid4())
    service.update_application(uuid4(), {"email": EMAIL.upper()})
    service.reg_repo.update_form_data.assert_called_once()


def test_email_change_allowed_on_free_event(service):
    service.reg_repo.get_registration_by_id.return_value = Mock(email=EMAIL, event_id=uuid4())
    service.events_repo.get_by_id.return_value = _event(paid=False)
    service.update_application(uuid4(), {"email": "other@mail.utoronto.ca"})
    service.reg_repo.update_form_data.assert_called_once()


# ---------------------------------------------------------------------------
# registration_form_schema: payment is optional, and toggling it switches the flow
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        {"autoAccept": True, "fields": []},  # legacy schema, no payment key
        {"autoAccept": True, "fields": [], "payment": None},  # portal sends null when the link is cleared
    ],
)
def test_schema_without_payment_is_free(raw):
    assert RegistrationFormSchema.model_validate(raw).payment is None


@pytest.mark.parametrize(
    "raw",
    [
        {"fields": [], "payment": {"zeffyLink": LINK}},  # camelCase from the portal
        {"fields": [], "payment": {"zeffy_link": LINK, "zeffy_campaign_id": CAMPAIGN_ID}},  # snake_case as stored
    ],
)
def test_schema_with_payment_is_paid(raw):
    assert RegistrationFormSchema.model_validate(raw).payment.zeffy_link == LINK


def test_schema_rejects_empty_zeffy_link():
    with pytest.raises(ValueError):
        RegistrationFormSchema.model_validate({"fields": [], "payment": {"zeffyLink": ""}})


def test_removed_payment_is_dropped_from_stored_schema():
    """EventRepository.update dumps with exclude_none, so a cleared link leaves no payment key in the DB."""
    from domains.events.models import EventUpdate

    dumped = EventUpdate.model_validate({"registrationFormSchema": {"fields": [], "payment": None}}).model_dump(
        mode="json", exclude_none=True, by_alias=False
    )
    assert "payment" not in dumped["registration_form_schema"]


def test_event_save_without_link_never_calls_zeffy():
    from domains.events.service import EventService

    with patch("domains.events.service.resolve_campaign_id") as resolve_mock:
        EventService._resolve_zeffy_campaign(RegistrationFormSchema())
        EventService._resolve_zeffy_campaign(None)
    resolve_mock.assert_not_called()


def test_event_save_with_link_stores_campaign_id():
    from domains.events.service import EventService

    schema = RegistrationFormSchema(payment=PaymentConfig(zeffy_link=f"  {LINK}  "))
    with patch("domains.events.service.resolve_campaign_id", return_value=CAMPAIGN_ID):
        EventService._resolve_zeffy_campaign(schema)
    assert schema.payment.zeffy_link == LINK
    assert schema.payment.zeffy_campaign_id == CAMPAIGN_ID


def test_event_save_with_unknown_link_is_rejected():
    from domains.events.service import EventService

    schema = RegistrationFormSchema(payment=PaymentConfig(zeffy_link=LINK))
    with patch("domains.events.service.resolve_campaign_id", return_value=None):
        with pytest.raises(HTTPException) as exc:
            EventService._resolve_zeffy_campaign(schema)
    assert exc.value.status_code == 400


def test_adding_then_removing_link_switches_flow(service):
    """The same event switches between the normal and the payment flow as the link is added or removed."""
    event = _event(paid=False)
    with patch(
        "domains.events.registrations.service.find_payment", return_value=PaymentCheckResult("not_found")
    ) as find_mock:
        _submit(service, event)  # free: normal flow
        assert find_mock.call_count == 0

        event.registration_form_schema = RegistrationFormSchema(
            payment=PaymentConfig(zeffy_link=LINK, zeffy_campaign_id=CAMPAIGN_ID)
        )
        with pytest.raises(HTTPException) as exc:  # link added: unpaid submission blocked
            _submit(service, event)
        assert exc.value.status_code == 402

        event.registration_form_schema = RegistrationFormSchema()
        _submit(service, event)  # link removed: back to the normal flow
        assert find_mock.call_count == 1
    assert service.reg_repo.create_pending_registration.call_count == 2
    assert all(
        call.kwargs["zeffy_payment_id"] is None for call in service.reg_repo.create_pending_registration.call_args_list
    )
