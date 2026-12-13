import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call
from uuid import UUID, uuid4

import pytest

from app.db.models import WorkspaceMembership
from app.demo_business import query_service, repository
from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.query_service import (
    MAX_ORDER_LINES,
    MAX_PAYMENTS,
    BusinessErrorCode,
    BusinessQueryError,
    BusinessQueryService,
    DemoReadIdentity,
)
from app.services.workspace.domain import WorkspaceRole


@pytest.fixture
def records(monkeypatch):
    session = AsyncMock()
    identity = DemoReadIdentity(DEMO_WORKSPACE_ID, uuid4())
    customer = uuid4()
    order = SimpleNamespace(
        id=uuid4(),
        workspace_id=DEMO_WORKSPACE_ID,
        customer_id=customer,
        status="FULFILLED",
        total_minor=29900,
        currency="CNY",
        order_lines=[{"sku": "SYNTH-001", "quantity": 1, "unit_minor": 29900, "private": "secret"}],
    )
    payment = SimpleNamespace(
        id=uuid4(),
        workspace_id=DEMO_WORKSPACE_ID,
        order_id=order.id,
        customer_id=customer,
        captured_minor=29900,
        currency="CNY",
        status="CAPTURED",
    )
    session.get.return_value = SimpleNamespace(role="member")
    session.scalar.return_value = order
    session.scalars.return_value = [payment]
    entered = Mock()

    @asynccontextmanager
    async def open_session(environ):
        entered(environ)
        yield session

    verified = Mock(side_effect=lambda value: value is session or pytest.fail("unverified session"))
    monkeypatch.setattr(query_service, "open_demo_session", open_session)
    monkeypatch.setattr(query_service, "require_verified_demo_session", verified)
    monkeypatch.setattr(repository, "require_verified_demo_session", verified)
    return SimpleNamespace(
        session=session,
        identity=identity,
        entered=entered,
        verified=verified,
        order=order,
        payment=payment,
        service=BusinessQueryService({}),
    )


@pytest.mark.parametrize("role", list(WorkspaceRole))
def test_each_current_demo_role_can_read_order_and_payments(records, role):
    records.session.get.return_value.role = role.value

    async def query():
        order = await records.service.get_order(records.identity, "DEMO-001")
        payments = await records.service.get_payment_records(
            records.identity, str(records.order.id)
        )
        return order.model_dump(mode="json"), payments.model_dump(mode="json")

    order, payments = asyncio.run(query())
    assert records.identity.actor_user_id != records.order.customer_id
    assert order == {
        "order_id": str(records.order.id),
        "status": "FULFILLED",
        "total_minor": 29900,
        "currency": "CNY",
        "order_lines": [{"sku": "SYNTH-001", "quantity": 1, "unit_minor": 29900}],
    }
    assert payments == {
        "payments": [
            {
                "payment_id": str(records.payment.id),
                "captured_minor": 29900,
                "currency": "CNY",
                "status": "CAPTURED",
            }
        ]
    }
    assert (
        records.session.get.await_args_list
        == [call(WorkspaceMembership, (DEMO_WORKSPACE_ID, records.identity.actor_user_id))] * 2
    )
    first, second = (a.args[0].compile().params for a in records.session.scalar.await_args_list)
    assert set(first.values()) == {DEMO_WORKSPACE_ID, "DEMO-001"}
    assert set(second.values()) == {DEMO_WORKSPACE_ID, records.order.id}
    assert set(records.session.scalars.await_args.args[0].compile().params.values()) == {
        DEMO_WORKSPACE_ID,
        records.order.id,
    }
    assert records.entered.call_count == 2 and records.verified.call_count == 5
    for name in ("execute", "flush", "commit", "rollback"):
        getattr(records.session, name).assert_not_awaited()
    records.session.add.assert_not_called()


def test_revocation_is_checked_again_before_touching_order(records):
    async def query():
        await records.service.get_order(records.identity, "DEMO-001")
        records.session.get.return_value = None
        with pytest.raises(BusinessQueryError) as rejected:
            await records.service.get_payment_records(records.identity, "DEMO-001")
        assert rejected.value.code == BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN

    asyncio.run(query())
    assert records.session.get.await_count == 2
    records.session.scalar.assert_awaited_once()
    records.session.scalars.assert_not_awaited()


@pytest.mark.parametrize("case", ["missing", "invalid-role", "missing-order", "foreign-order"])
def test_missing_or_inaccessible_orders_have_the_same_error(records, case):
    if case == "missing":
        records.session.get.return_value = None
    elif case == "invalid-role":
        records.session.get.return_value.role = "forged-admin"
    elif case == "missing-order":
        records.session.scalar.return_value = None
    else:
        records.order.workspace_id = uuid4()
    with pytest.raises(BusinessQueryError) as rejected:
        asyncio.run(records.service.get_payment_records(records.identity, "DEMO-001"))
    assert rejected.value.code == BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN
    assert str(rejected.value) == "Business record not found or forbidden."
    if case in {"missing", "invalid-role"}:
        records.session.scalar.assert_not_awaited()
    records.session.scalars.assert_not_awaited()


@pytest.mark.parametrize("case", ["missing", "foreign", "zero-actor"])
def test_invalid_trusted_identity_never_opens_transaction(records, case):
    identity = {
        "missing": None,
        "foreign": DemoReadIdentity(uuid4(), uuid4()),
        "zero-actor": DemoReadIdentity(DEMO_WORKSPACE_ID, UUID(int=0)),
    }[case]
    with pytest.raises(BusinessQueryError) as rejected:
        asyncio.run(records.service.get_order(identity, "DEMO-001"))
    assert rejected.value.code == BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN
    records.entered.assert_not_called()


@pytest.mark.parametrize(
    "value",
    [
        "",
        "DEMO-1",
        "DEMO-001\n",
        "demo-001",
        "x" * 1000,
        42,
        None,
        "00000000-0000-0000-0000-000000000000",
    ],
)
def test_bad_reference_is_rejected_before_query(records, value):
    with pytest.raises(BusinessQueryError) as rejected:
        asyncio.run(records.service.get_order(records.identity, value))
    assert rejected.value.code == BusinessErrorCode.INVALID_INPUT
    records.entered.assert_not_called()


@pytest.mark.parametrize(
    "case",
    [
        "malformed-line",
        "bad-status",
        "too-many-lines",
        "too-many-payments",
        "wrong-payment-binding",
        "db-failure",
        "membership-db-failure",
    ],
)
def test_bad_persisted_data_and_database_failures_are_redacted(records, case):
    query = records.service.get_order
    if case == "malformed-line":
        records.order.order_lines[0]["quantity"] = True
    elif case == "bad-status":
        records.order.status = "private status"
    elif case == "too-many-lines":
        records.order.order_lines *= MAX_ORDER_LINES + 1
    elif case == "too-many-payments":
        records.session.scalars.return_value *= MAX_PAYMENTS + 1
        query = records.service.get_payment_records
    elif case == "wrong-payment-binding":
        records.payment.customer_id = uuid4()
        query = records.service.get_payment_records
    elif case == "membership-db-failure":
        records.session.get.side_effect = RuntimeError("secret connection string")
    else:
        records.session.scalar.side_effect = RuntimeError("secret connection string")
    with pytest.raises(BusinessQueryError) as rejected:
        asyncio.run(query(records.identity, "DEMO-001"))
    assert rejected.value.code == BusinessErrorCode.UPSTREAM_UNAVAILABLE
    assert str(rejected.value) == "Business query is unavailable."
