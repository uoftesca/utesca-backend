"""
Minimal read-only client for the Zeffy API (https://www.zeffy.com/api/docs).

Used to (1) resolve the campaign behind a Zeffy payment link when an event is saved and
(2) check that a registrant has a successful, unrefunded payment for that campaign.
"""

from dataclasses import dataclass
from typing import Any, Dict, Iterator, Literal, Optional, Set
from urllib.parse import urlparse

import httpx

from core.config import get_settings

ZEFFY_API_BASE_URL = "https://api.zeffy.com/api/v1"
_PAGE_LIMIT = 100
_MAX_PAGES = 50
_TIMEOUT_SECONDS = 10.0


class ZeffyUnavailableError(Exception):
    """Zeffy could not be queried (missing key, network error, non-2xx response)."""


PaymentCheckOutcome = Literal["paid", "not_found", "refunded", "already_used"]


@dataclass
class PaymentCheckResult:
    outcome: PaymentCheckOutcome
    payment_id: Optional[str] = None


def _link_slug(url: Optional[str]) -> Optional[str]:
    """Last path segment of a Zeffy URL, e.g. .../en-CA/ticketing/utesca-gala?x=1 -> 'utesca-gala'."""
    if not url:
        return None
    parsed = urlparse(url.strip() if "://" in url else f"https://{url.strip()}")
    if not (parsed.hostname or "").lower().endswith("zeffy.com"):
        return None
    segments = [s for s in parsed.path.split("/") if s]
    return segments[-1].lower() if segments else None


def _list(path: str, params: Dict[str, Any]) -> Iterator[Dict[str, Any]]:
    """Yield every item of a paginated Zeffy list endpoint."""
    api_key = get_settings().ZEFFY_API_KEY
    if not api_key:
        raise ZeffyUnavailableError("ZEFFY_API_KEY is not configured")

    query: Dict[str, Any] = {**params, "limit": _PAGE_LIMIT}
    try:
        with httpx.Client(
            base_url=ZEFFY_API_BASE_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=_TIMEOUT_SECONDS,
        ) as client:
            for _ in range(_MAX_PAGES):
                response = client.get(path, params=query)
                response.raise_for_status()
                body = response.json()
                yield from body.get("data") or []
                if not body.get("has_more") or not body.get("next_cursor"):
                    return
                query["starting_after"] = body["next_cursor"]
    except (httpx.HTTPError, ValueError) as exc:
        raise ZeffyUnavailableError(str(exc)) from exc


def resolve_campaign_id(zeffy_link: str) -> Optional[str]:
    """Return the id of the organization's campaign whose public URL matches zeffy_link."""
    slug = _link_slug(zeffy_link)
    if not slug:
        return None
    for campaign in _list("/campaigns", {}):
        if campaign.get("id") == slug or _link_slug(campaign.get("url")) == slug:
            return campaign.get("id")
    return None


def find_payment(campaign_id: str, email: str, used_payment_ids: Set[str]) -> PaymentCheckResult:
    """
    Find a succeeded, not fully refunded payment on campaign_id whose buyer email equals email
    (case-insensitive) and that is not in used_payment_ids.
    """
    target = email.strip().lower()
    outcome: PaymentCheckOutcome = "not_found"
    for payment in _list("/payments", {"campaign": campaign_id, "status": "succeeded"}):
        buyer_email = ((payment.get("buyer") or {}).get("email") or "").strip().lower()
        if buyer_email != target or payment.get("status") != "succeeded":
            continue
        if payment.get("refund_status") == "full":
            outcome = "refunded" if outcome == "not_found" else outcome
            continue
        if payment.get("id") in used_payment_ids:
            outcome = "already_used"
            continue
        return PaymentCheckResult(outcome="paid", payment_id=payment.get("id"))
    return PaymentCheckResult(outcome=outcome)
