from typing import cast

from sqlalchemy import BigInteger, CheckConstraint, ForeignKeyConstraint, Table, UniqueConstraint
from sqlalchemy.dialects.postgresql import dialect
from sqlalchemy.schema import CreateTable

from app.db.base import Base
from app.db.models import User
from app.db.models.workflow.approval.model import ApprovalRequest
from app.demo_business.models import (
    DEMO_SCHEMA,
    DemoBase,
    DemoOrder,
    DemoPayment,
    DemoRefundAuthorization,
    DemoRefundLedger,
    DemoRefundRequest,
)


def test_isolated_metadata_and_real_postgresql_ddl_compilation():
    tables = DemoBase.metadata.sorted_tables
    expected = {
        "demo_orders",
        "demo_payments",
        "demo_refund_requests",
        "demo_refund_ledger",
        "demo_refund_authorizations",
    }
    assert {table.name for table in tables} == expected
    assert Base.metadata is not DemoBase.metadata
    assert all(table.schema == DEMO_SCHEMA for table in tables)
    assert expected.isdisjoint(Base.metadata.tables)
    assert all(table.fullname not in Base.metadata.tables for table in tables)
    for table in tables:
        sql = str(CreateTable(table).compile(dialect=dialect()))
        assert f"CREATE TABLE {DEMO_SCHEMA}.{table.name}" in sql
        assert "TIMESTAMP WITH TIME ZONE" in sql
        assert "BIGINT" in sql and "> 0" in sql and "currency = 'CNY'" in sql
        if table is DemoRefundAuthorization.__table__:
            assert "CHECK (decision" in sql
        else:
            assert "CHECK (status" in sql
    assert (
        next(iter(DemoOrder.__table__.c.workspace_id.foreign_keys)).column.table.metadata
        is Base.metadata
    )
    assert isinstance(DemoPayment.__table__.c.captured_minor.type, BigInteger)
    authorization = cast(Table, DemoRefundAuthorization.__table__)
    types = {
        **dict.fromkeys(
            (
                "refund_request_id",
                "approval_id",
                "decided_by",
                "workspace_id",
                "actor_user_id",
                "run_id",
                "workflow_id",
                "customer_id",
                "order_id",
                "payment_id",
            ),
            "UUID",
        ),
        **dict.fromkeys(("decided_at", "bound_at", "expires_at"), "TIMESTAMP WITH TIME ZONE"),
        **dict.fromkeys(("definition_digest", "policy_version", "payload_digest"), "VARCHAR(64)"),
        "decision": "VARCHAR(16)",
        "currency": "VARCHAR(3)",
        "workflow_revision": "INTEGER",
        "amount_minor": "BIGINT",
    }
    assert {col.name: col.type.compile(dialect=dialect()) for col in authorization.columns} == types
    assert {col.name for col in authorization.columns if col.nullable} == {
        "decided_at",
        "decided_by",
    }
    assert {
        constraint.name
        for constraint in authorization.constraints
        if isinstance(constraint, CheckConstraint)
    } == {
        f"ck_demo_authorization_{suffix}"
        for suffix in (
            "decision",
            "decision_fields",
            "money",
            "revision",
            "payload_digest",
            "definition_digest",
            "decision_time",
            "approval_expiry",
        )
    }


def test_composite_relationships_cover_tenant_customer_and_full_refund_amount():
    expected = {
        DemoPayment: ("workspace_id", "customer_id", "order_id", "currency"),
        DemoRefundRequest: (
            "workspace_id",
            "customer_id",
            "order_id",
            "payment_id",
            "amount_minor",
            "currency",
        ),
        DemoRefundLedger: (
            "workspace_id",
            "payment_id",
            "refund_request_id",
            "run_id",
            "amount_minor",
            "currency",
        ),
    }
    for model, columns in expected.items():
        assert columns in {
            tuple(constraint.column_keys)
            for constraint in model.__table__.constraints
            if isinstance(constraint, ForeignKeyConstraint)
        }
    assert {
        ("workspace_id", "payment_id"),
        ("refund_request_id",),
    } == {
        tuple(constraint.columns.keys())
        for constraint in DemoRefundLedger.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    assert "approval_id" not in DemoRefundRequest.__table__.columns
    table = cast(Table, DemoRefundAuthorization.__table__)
    assert list(table.primary_key.columns.keys()) == ["refund_request_id"]
    assert {
        (constraint.name, tuple(constraint.columns.keys()))
        for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    } == {("uq_demo_authorization_approval", ("approval_id",))}
    fk = next(
        constraint
        for constraint in table.foreign_key_constraints
        if constraint.name == "fk_demo_authorization_request"
    )
    assert tuple(fk.column_keys) == expected[DemoRefundLedger]
    assert [element.column for element in fk.elements] == [
        DemoRefundRequest.__table__.c[column]
        for column in ("workspace_id", "payment_id", "id", "run_id", "amount_minor", "currency")
    ]
    assert next(iter(table.c.approval_id.foreign_keys)).column is ApprovalRequest.__table__.c.id
    assert next(iter(table.c.decided_by.foreign_keys)).column is User.__table__.c.id
    assert all(constraint.ondelete is None for constraint in table.foreign_key_constraints)
