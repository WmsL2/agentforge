import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from sqlalchemy.dialects.postgresql import dialect
from sqlalchemy.ext.asyncio import AsyncSession

from app.demo_business import environment
from app.demo_business.domain import DEMO_WORKSPACE_ID, RefundPreparation
from app.demo_business.environment import DemoIsolationError
from app.demo_business.repository import DemoBusinessRepository


def _session_mock():
    return Mock(
        spec=AsyncSession,
        info={},
        sync_session=Mock(),
        execute=AsyncMock(),
        add=Mock(),
        scalar=AsyncMock(),
        scalars=AsyncMock(return_value=[]),
        flush=AsyncMock(),
        commit=AsyncMock(),
    )


@pytest.fixture
def session():
    session = _session_mock()
    session.bind = Mock()
    session.sync_session.bind = session.bind.sync_connection
    root = Mock(is_active=True)
    session.bind.sync_connection.get_transaction.return_value = root
    session_transaction = Mock(is_active=True)
    session.sync_session.get_transaction.return_value = session_transaction
    session.info[environment._VERIFIED_DEMO_SESSION] = environment._VerifiedDemoSession(
        session, session.bind, root, session_transaction
    )
    return session


@pytest.mark.parametrize("reference,column", [("DEMO-001", "order_number"), (uuid4(), "id")])
def test_order_and_payment_queries_bind_workspace(session, reference, column):
    workspace, order_id = DEMO_WORKSPACE_ID, uuid4()
    repo = DemoBusinessRepository(session)
    asyncio.run(repo.get_order(workspace, reference))
    asyncio.run(repo.list_payments(workspace, order_id))
    order = session.scalar.call_args.args[0].compile(dialect=dialect())
    payment = session.scalars.call_args.args[0].compile(dialect=dialect())
    assert f"demo_orders.{column} = " in str(order)
    assert order.params == {"workspace_id_1": workspace, f"{column}_1": reference}
    assert "demo_payments.order_id = " in str(payment)
    assert payment.params == {"workspace_id_1": workspace, "order_id_1": order_id}


def _preparation():
    return RefundPreparation(
        uuid4(),
        uuid4(),
        uuid4(),
        5,
        "sha",
        uuid4(),
        uuid4(),
        uuid4(),
        100,
        "CNY",
        "policy",
        "payload",
        datetime(2026, 1, 1, tzinfo=UTC),
    )


@pytest.mark.parametrize(
    "method", ["get_order", "list_payments", "create_order", "create_payment", "prepare_refund"]
)
@pytest.mark.parametrize(
    "mismatch",
    [
        "unverified",
        "workspace",
        "session",
        "connection",
        "sync_connection",
        "root_changed",
        "root_ended",
        "session_transaction_changed",
        "session_transaction_ended",
        "marker_removed",
    ],
)
def test_repository_rejects_mismatch_without_database_operations(session, method, mismatch):
    workspace = DEMO_WORKSPACE_ID
    context_key = environment._VERIFIED_DEMO_SESSION
    marker = session.info[context_key]
    if mismatch == "unverified":
        session = _session_mock()
    elif mismatch == "workspace":
        workspace = uuid4()
    elif mismatch == "session":
        original = session
        session = _session_mock()
        session.bind = original.bind
        session.sync_session.bind = original.sync_session.bind
        session.sync_session.get_transaction.return_value = marker.session_transaction
        session.info[context_key] = marker
    elif mismatch == "connection":
        session.bind = Mock(sync_connection=marker.connection.sync_connection)
    elif mismatch == "sync_connection":
        session.sync_session.bind = object()
    elif mismatch == "root_changed":
        session.bind.sync_connection.get_transaction.return_value = Mock(is_active=True)
    elif mismatch == "root_ended":
        marker.root_transaction.is_active = False
    elif mismatch == "session_transaction_changed":
        session.sync_session.get_transaction.return_value = Mock(is_active=True)
    elif mismatch == "session_transaction_ended":
        marker.session_transaction.is_active = False
    elif mismatch == "marker_removed":
        del session.info[context_key]

    repo = DemoBusinessRepository(session)
    calls = {
        "get_order": (("DEMO-001",), {}),
        "list_payments": ((uuid4(),), {}),
        "create_order": (
            (),
            {
                "customer_id": uuid4(),
                "order_number": "DEMO-PROBE",
                "order_lines": [],
                "total_minor": 100,
                "currency": "CNY",
            },
        ),
        "create_payment": (
            (),
            {
                "customer_id": uuid4(),
                "order_id": uuid4(),
                "captured_minor": 100,
                "currency": "CNY",
                "captured_at": datetime(2026, 1, 1, tzinfo=UTC),
            },
        ),
        "prepare_refund": ((_preparation(),), {}),
    }
    args, kwargs = calls[method]
    message = "fixed demo workspace" if mismatch == "workspace" else "verified demo transaction"
    with pytest.raises(DemoIsolationError, match=message):
        asyncio.run(getattr(repo, method)(workspace, *args, **kwargs))
    for operation in (
        session.execute,
        session.scalar,
        session.scalars,
        session.add,
        session.flush,
        session.commit,
    ):
        operation.assert_not_called()


def test_order_and_payment_creation_flush_without_commit(session):
    repo = DemoBusinessRepository(session)
    workspace, customer, order_id = DEMO_WORKSPACE_ID, uuid4(), uuid4()
    when = datetime(2026, 1, 1, tzinfo=UTC)
    order = asyncio.run(
        repo.create_order(
            workspace,
            customer_id=customer,
            order_number="DEMO-TEST",
            order_lines=[],
            total_minor=399,
            currency="CNY",
        )
    )
    payment = asyncio.run(
        repo.create_payment(
            workspace,
            customer_id=customer,
            order_id=order_id,
            captured_minor=399,
            currency="CNY",
            captured_at=when,
        )
    )
    assert order.workspace_id == payment.workspace_id == workspace
    assert order.status == "PAID" and payment.status == "CAPTURED"
    assert session.flush.await_count == 2
    session.commit.assert_not_called()
    with pytest.raises(ValueError, match="BIGINT"):
        asyncio.run(
            repo.create_payment(
                workspace,
                customer_id=customer,
                order_id=order_id,
                captured_minor=True,
                currency="CNY",
                captured_at=when,
            )
        )
    assert session.flush.await_count == 2


def test_preparation_requires_matching_run_and_cannot_set_status(session):
    repo = DemoBusinessRepository(session)
    workspace = DEMO_WORKSPACE_ID
    payload = _preparation()
    session.scalar.return_value = None
    with pytest.raises(ValueError, match="workspace run"):
        asyncio.run(repo.prepare_refund(workspace, payload))
    session.add.assert_not_called()
    session.scalar.return_value = payload.run_id
    request_id = uuid4()

    def assign_database_identity():
        session.add.call_args.args[0].id = request_id

    session.flush.side_effect = assign_database_identity
    result = asyncio.run(repo.prepare_refund(workspace, payload))
    query = session.scalar.call_args.args[0].compile(dialect=dialect())
    assert set(query.params.values()) == {
        workspace,
        payload.run_id,
        payload.workflow_id,
        payload.workflow_revision,
        payload.actor_user_id,
    }
    request = session.add.call_args.args[0]
    assert result == request_id
    assert request.status == "PREPARED" and request.payload_digest == payload.payload_digest
    session.flush.assert_awaited_once()
    session.commit.assert_not_called()
    assert not hasattr(repo, "approve_refund") and not hasattr(repo, "execute_refund")
