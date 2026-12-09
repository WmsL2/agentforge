from sqlalchemy import BigInteger, ForeignKeyConstraint, UniqueConstraint
from sqlalchemy.dialects.postgresql import dialect
from sqlalchemy.schema import CreateTable

from app.db.base import Base
from app.demo_business.models import (
    DEMO_SCHEMA,
    DemoBase,
    DemoOrder,
    DemoPayment,
    DemoRefundLedger,
    DemoRefundRequest,
)


def test_isolated_metadata_and_real_postgresql_ddl_compilation():
    tables = DemoBase.metadata.sorted_tables
    expected = {"demo_orders", "demo_payments", "demo_refund_requests", "demo_refund_ledger"}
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
        assert "CHECK (status" in sql
    assert (
        next(iter(DemoOrder.__table__.c.workspace_id.foreign_keys)).column.table.metadata
        is Base.metadata
    )
    assert isinstance(DemoPayment.__table__.c.captured_minor.type, BigInteger)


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
