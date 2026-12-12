"""Read-only queries for a launcher-bound synthetic support identity."""

import re
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.core.exceptions import NotFoundError
from app.demo_business.domain import DEMO_WORKSPACE_ID, MAX_MINOR, OrderStatus, PaymentStatus
from app.demo_business.environment import open_demo_session, require_verified_demo_session
from app.demo_business.models import DemoOrder
from app.demo_business.repository import DemoBusinessRepository
from app.services.workspace.authorization import WorkspaceAuthorizationService
from app.services.workspace.domain import WorkspaceRole

MAX_ORDER_LINES = 32
MAX_PAYMENTS = 32
MAX_REFERENCE_LENGTH = 36
_UUID_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_ZERO_UUID = "00000000-0000-0000-0000-000000000000"
_ORDER_NUMBER = r"DEMO-[0-9]{3}"
ORDER_REFERENCE_PATTERN = rf"^(?!{_ZERO_UUID})(?:{_ORDER_NUMBER}|{_UUID_PATTERN})(?![\s\S])"


class BusinessErrorCode(StrEnum):
    INVALID_INPUT = "INVALID_INPUT"
    NOT_FOUND_OR_FORBIDDEN = "NOT_FOUND_OR_FORBIDDEN"
    UPSTREAM_UNAVAILABLE = "UPSTREAM_UNAVAILABLE"


_ERROR_MESSAGES = {
    BusinessErrorCode.INVALID_INPUT: "Invalid business tool input.",
    BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN: "Business record not found or forbidden.",
    BusinessErrorCode.UPSTREAM_UNAVAILABLE: "Business query is unavailable.",
}


class BusinessQueryError(RuntimeError):
    def __init__(self, code: BusinessErrorCode) -> None:
        self.code = code
        super().__init__(_ERROR_MESSAGES[code])


@dataclass(frozen=True, slots=True)
class DemoReadIdentity:
    workspace_id: UUID
    actor_user_id: UUID


def require_demo_identity(identity: DemoReadIdentity | None) -> DemoReadIdentity:
    if (
        not isinstance(identity, DemoReadIdentity)
        or identity.workspace_id != DEMO_WORKSPACE_ID
        or not isinstance(identity.actor_user_id, UUID)
        or not identity.actor_user_id.int
    ):
        raise BusinessQueryError(BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN)
    return identity


def parse_order_reference(value: object) -> UUID | str:
    if (
        not isinstance(value, str)
        or len(value) > MAX_REFERENCE_LENGTH
        or not re.fullmatch(ORDER_REFERENCE_PATTERN, value)
    ):
        raise BusinessQueryError(BusinessErrorCode.INVALID_INPUT)
    return value if value.startswith("DEMO-") else UUID(value)


def _uuid_text(value: str) -> str:
    if not re.fullmatch(_UUID_PATTERN, value) or value == _ZERO_UUID:
        raise ValueError("Invalid business record identifier")
    return value


RecordId = Annotated[str, Field(max_length=36), AfterValidator(_uuid_text)]
MinorAmount = Annotated[int, Field(ge=1, le=MAX_MINOR)]


class _Output(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)


class _OrderLine(_Output):
    sku: str = Field(max_length=30, pattern=r"^SYNTH-[A-Z0-9]{1,24}$")
    quantity: int = Field(ge=1, le=1000)
    unit_minor: MinorAmount


class OrderOutput(_Output):
    order_id: RecordId
    status: OrderStatus = Field(strict=False)
    total_minor: MinorAmount
    currency: Literal["CNY"]
    order_lines: list[_OrderLine] = Field(max_length=MAX_ORDER_LINES)


class _PaymentOutput(_Output):
    payment_id: RecordId
    captured_minor: MinorAmount
    currency: Literal["CNY"]
    status: PaymentStatus = Field(strict=False)


class PaymentsOutput(_Output):
    payments: list[_PaymentOutput] = Field(max_length=MAX_PAYMENTS)


class BusinessQueryService:
    """Keep the trusted identity separate from the order reference on every call."""

    def __init__(self, environ: Mapping[str, str]) -> None:
        self._environ = dict(environ)

    @asynccontextmanager
    async def _authorized_order(
        self, identity: DemoReadIdentity | None, order_id: object
    ) -> AsyncIterator[tuple[DemoBusinessRepository, DemoOrder]]:
        identity = require_demo_identity(identity)
        reference = parse_order_reference(order_id)
        try:
            async with open_demo_session(self._environ) as session:
                require_verified_demo_session(session)
                try:
                    membership = await WorkspaceAuthorizationService(session).require_membership(
                        identity.workspace_id, identity.actor_user_id
                    )
                except NotFoundError:
                    raise BusinessQueryError(BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN) from None
                try:
                    WorkspaceRole(membership.role)
                except ValueError:
                    raise BusinessQueryError(BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN) from None
                repository = DemoBusinessRepository(session)
                order = await repository.get_order(identity.workspace_id, reference)
                if order is None or order.workspace_id != identity.workspace_id:
                    raise BusinessQueryError(BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN)
                if not isinstance(order.id, UUID) or not order.id.int:
                    raise BusinessQueryError(BusinessErrorCode.UPSTREAM_UNAVAILABLE)
                yield repository, order
        except BusinessQueryError:
            raise
        except Exception:
            raise BusinessQueryError(BusinessErrorCode.UPSTREAM_UNAVAILABLE) from None

    async def get_order(self, identity: DemoReadIdentity | None, order_id: object) -> OrderOutput:
        async with self._authorized_order(identity, order_id) as (_, order):
            lines = order.order_lines
            if not isinstance(lines, list) or len(lines) > MAX_ORDER_LINES:
                raise BusinessQueryError(BusinessErrorCode.UPSTREAM_UNAVAILABLE)
            return OrderOutput.model_validate(
                {
                    "order_id": str(order.id),
                    "status": order.status,
                    "total_minor": order.total_minor,
                    "currency": order.currency,
                    "order_lines": [
                        {field: line[field] for field in ("sku", "quantity", "unit_minor")}
                        for line in lines
                    ],
                }
            )

    async def get_payment_records(
        self, identity: DemoReadIdentity | None, order_id: object
    ) -> PaymentsOutput:
        async with self._authorized_order(identity, order_id) as (repository, order):
            payments = await repository.list_payments(order.workspace_id, order.id)
            if len(payments) > MAX_PAYMENTS or any(
                payment.workspace_id != order.workspace_id
                or payment.order_id != order.id
                or payment.customer_id != order.customer_id
                or payment.currency != order.currency
                or not isinstance(payment.id, UUID)
                for payment in payments
            ):
                raise BusinessQueryError(BusinessErrorCode.UPSTREAM_UNAVAILABLE)
            return PaymentsOutput.model_validate(
                {
                    "payments": [
                        {
                            "payment_id": str(payment.id),
                            "captured_minor": payment.captured_minor,
                            "currency": payment.currency,
                            "status": payment.status,
                        }
                        for payment in payments
                    ]
                }
            )
