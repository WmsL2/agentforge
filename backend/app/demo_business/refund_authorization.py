"""Immutable contracts for the isolated demo refund boundary."""

import json
import math
import re
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from enum import StrEnum
from hashlib import sha256
from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.demo_business.domain import DEMO_WORKSPACE_ID, OrderStatus, validate_money
from app.services.workflow.application.background.domain import WorkflowExecutionLease
from app.services.workflow.execution.approval.domain import ApprovalRequestStatus


def valid_id(value: object) -> bool:
    return isinstance(value, UUID) and value.int != 0


def valid_digest(value: object) -> bool:
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def valid_revision(value: object) -> bool:
    return type(value) is int and 0 < value <= 2**31 - 1


def valid_node_id(value: object) -> bool:
    return type(value) is str and 0 < len(value) <= 255 and value == value.strip()


def utc_datetime(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Expected a timezone-aware date")
    return value.astimezone(UTC)


def _validate_json(value: object) -> None:
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float and math.isfinite(value):
        return
    if type(value) is list:
        for child in value:
            _validate_json(child)
        return
    if type(value) is dict and all(type(key) is str for key in value):
        for child in value.values():
            _validate_json(child)
        return
    raise ValueError("Expected finite JSON data")


def _digest(contract: str, value: dict) -> str:
    try:
        _validate_json(value)
        encoded = json.dumps(
            {"contract": contract, "value": value},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (RecursionError, UnicodeError):
        raise ValueError("Invalid canonical JSON data") from None
    return sha256(encoded).hexdigest()


def definition_snapshot_digest(snapshot: object) -> str:
    """Digest the persisted graph JSON object without reserializing a domain graph."""
    if type(snapshot) is not dict:
        raise ValueError("Expected a workflow snapshot object")
    return _digest("agentforge.demo.workflow-definition.v1", snapshot)


@dataclass(frozen=True, slots=True)
class RefundPayload:
    """Preparation fields known before the repository allocates a request UUID."""

    workspace_id: UUID
    actor_user_id: UUID
    run_id: UUID
    workflow_id: UUID
    workflow_revision: int
    definition_digest: str
    customer_id: UUID
    order_id: UUID
    payment_id: UUID
    amount_minor: int
    currency: str
    policy_version: str
    expires_at: datetime

    def __post_init__(self) -> None:
        ids = (
            self.workspace_id,
            self.actor_user_id,
            self.run_id,
            self.workflow_id,
            self.customer_id,
            self.order_id,
            self.payment_id,
        )
        if self.workspace_id != DEMO_WORKSPACE_ID or not all(map(valid_id, ids)):
            raise ValueError("Invalid refund identity")
        if not valid_revision(self.workflow_revision) or not valid_digest(self.definition_digest):
            raise ValueError("Invalid workflow binding")
        if (
            type(self.policy_version) is not str
            or not (
                0 < len(self.policy_version) <= 64
                and self.policy_version == self.policy_version.strip()
            )
            or "\0" in self.policy_version
        ):
            raise ValueError("Invalid policy version")
        if type(self.currency) is not str:
            raise ValueError("Invalid refund currency")
        validate_money(self.amount_minor, self.currency)
        object.__setattr__(self, "expires_at", utc_datetime(self.expires_at))

    def digest(self) -> str:
        value = {field.name: getattr(self, field.name) for field in fields(self)}
        for key, item in value.items():
            if isinstance(item, UUID):
                value[key] = str(item)
        value["expires_at"] = self.expires_at.isoformat(timespec="microseconds").replace(
            "+00:00", "Z"
        )
        return _digest("agentforge.demo.refund-payload.v1", value)


class RefundStage(StrEnum):
    EXECUTE_REFUND = "execute_refund"


@dataclass(frozen=True, slots=True)
class RefundExecutionContext:
    """Supplied by trusted execution composition with a database-issued lease."""

    workspace_id: UUID
    actor_user_id: UUID
    run_id: UUID
    workflow_id: UUID
    workflow_revision: int
    definition_digest: str
    stage: RefundStage
    node_id: str
    step_id: UUID
    lease: WorkflowExecutionLease


@dataclass(frozen=True, slots=True)
class VerifiedRefundStage:
    stage: RefundStage
    node_id: str
    step_id: UUID
    approval_node_id: str


@dataclass(frozen=True, slots=True)
class RefundAuthorizationBinding:
    refund_request_id: UUID
    approval_id: UUID
    decision: ApprovalRequestStatus
    decided_by: UUID
    decided_at: datetime
    payload: RefundPayload
    payload_digest: str


@dataclass(frozen=True, slots=True)
class RefundPolicyFacts:
    order_status: OrderStatus
    order_total_minor: int


class RefundStageVerifier(Protocol):
    async def verify_stage(
        self, session: AsyncSession, context: RefundExecutionContext
    ) -> VerifiedRefundStage | None:
        """Verify trusted execution evidence beyond editable graph or caller labels."""
        ...


class RefundAuthorizationProvider(Protocol):
    async def load_binding(
        self, session: AsyncSession, context: RefundExecutionContext, refund_request_id: UUID
    ) -> RefundAuthorizationBinding | None:
        """Read current persisted business authorization using the caller's transaction."""
        ...


class RefundEligibilityPolicy(Protocol):
    def allows(self, payload: RefundPayload, facts: RefundPolicyFacts) -> bool:
        """Evaluate first execution using deterministic, trusted policy."""
        ...


class DenyRefundStage:
    async def verify_stage(self, session: AsyncSession, context: RefundExecutionContext) -> None:
        return None


class DenyRefundAuthorization:
    async def load_binding(
        self, session: AsyncSession, context: RefundExecutionContext, refund_request_id: UUID
    ) -> None:
        return None


class DenyRefundEligibility:
    def allows(self, payload: RefundPayload, facts: RefundPolicyFacts) -> bool:
        return False
