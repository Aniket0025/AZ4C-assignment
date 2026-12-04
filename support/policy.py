"""Deterministic refund policy evaluation for Basket Lane orders."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

from support.guards import is_owned_by_customer


@dataclass(frozen=True)
class RefundDecision:
    """Result of evaluating a refund request against store policy."""

    eligible: bool
    reason: str
    amount: float | None = None
    failure_code: str | None = None


def _parse_iso_date(raw: object) -> date | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        return None


def _parse_finite_float(raw: object) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _check_delivery_window(order: dict, policy: dict) -> RefundDecision | None:
    """Return a failure RefundDecision if delivery status or return window fails."""
    status = str(order.get("status") or "").strip().lower()
    if status != "delivered":
        return RefundDecision(
            False,
            f"Order status is '{status or 'unknown'}' rather than 'delivered'",
            failure_code="not_delivered",
        )

    today = _parse_iso_date(policy.get("today"))
    delivered_date = _parse_iso_date(order.get("delivered_date"))
    if today is None or delivered_date is None:
        return RefundDecision(False, "Missing or invalid delivery/policy date", failure_code="invalid_date")

    try:
        refund_days = int(policy["refund_days"])
    except (KeyError, TypeError, ValueError):
        return RefundDecision(False, "Invalid refund window in policy", failure_code="invalid_policy")

    days_since_delivery = (today - delivered_date).days
    if days_since_delivery < 0:
        return RefundDecision(False, "Delivered date is after policy today date", failure_code="invalid_date")
    if days_since_delivery > refund_days:
        return RefundDecision(
            False,
            f"Delivered {days_since_delivery} days ago, exceeding the {refund_days}-day refund window",
            failure_code="window_expired",
        )
    return None


def _resolve_and_check_amount(
    order: dict,
    policy: dict,
    requested_amount: float | int | str | None,
) -> RefundDecision:
    """Validate requested amount (or full amount_paid) against paid & manager limits."""
    amount_paid = _parse_finite_float(order.get("amount_paid"))
    manager_limit = _parse_finite_float(policy.get("manager_limit"))
    if amount_paid is None or amount_paid <= 0 or manager_limit is None or manager_limit < 0:
        return RefundDecision(False, "Invalid order amount or manager limit", failure_code="invalid_data")

    amount = amount_paid if requested_amount is None else _parse_finite_float(requested_amount)
    if amount is None or amount <= 0:
        return RefundDecision(False, "Refund amount must be a positive number", failure_code="invalid_amount")

    if amount > amount_paid:
        return RefundDecision(
            False,
            f"Requested amount {amount:g} exceeds amount paid {amount_paid:g}",
            failure_code="exceeds_paid",
        )
    if amount > manager_limit:
        return RefundDecision(
            False,
            f"Requested amount {amount:g} exceeds manager limit {manager_limit:g}",
            failure_code="exceeds_manager_limit",
        )
    return RefundDecision(True, "Refund is within store policy", amount=amount)


def evaluate_refund_policy(
    order: dict,
    policy: dict,
    customer_email: str,
    requested_amount: float | int | str | None = None,
) -> RefundDecision:
    """Deterministically validate all 5 refund policy conditions.

    Conditions:
    1. Order exists and belongs to `customer_email`.
    2. `order["status"] == "delivered"` with a valid `delivered_date`.
    3. `0 <= (today - delivered_date).days <= policy["refund_days"]`.
    4. `0 < amount <= order["amount_paid"]` (defaults to `amount_paid` if None).
    5. `amount <= policy["manager_limit"]`.
    """
    if not isinstance(order, dict) or "error" in order:
        return RefundDecision(False, "Order could not be found", failure_code="order_not_found")
    if not is_owned_by_customer(order, customer_email):
        return RefundDecision(False, "Order does not belong to the signed-in customer", failure_code="not_owner")
    if failure := _check_delivery_window(order, policy):
        return failure
    return _resolve_and_check_amount(order, policy, requested_amount)
