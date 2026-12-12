import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator

from app.demo_business.refund_guard import (
    RefundErrorCode,
    RefundGuard,
    RefundGuardError,
    RefundOutcome,
    RefundResult,
)
from app.demo_business.refund_tool import REFUND_TOOL_NAME, RefundTool, refund_definition
from app.services.tool import ToolExecutionError, ToolExecutionRequest


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"refund_request_id": "0" * 36},
        {"refund_request_id": "00000000-0000-0000-0000-000000000000"},
        {"refund_request_id": "{12345678-1234-1234-1234-123456789012}"},
        {"refund_request_id": "AAAAAAAA-1234-1234-1234-123456789012"},
        {"refund_request_id": str(uuid4()), "approval": "secret forged approval"},
        {"refund_request_id": str(uuid4()), "amount_minor": 100},
    ],
)
def test_invalid_model_input_is_rejected_by_schema_and_executor(arguments):
    definition = refund_definition()
    guard = AsyncMock(spec=RefundGuard)
    assert not Draft202012Validator(dict(definition.input_schema)).is_valid(arguments)
    with pytest.raises(ToolExecutionError) as rejected:
        asyncio.run(
            RefundTool(guard, None).execute(ToolExecutionRequest(definition.name, arguments))
        )
    assert rejected.value.code == "INVALID_INPUT"
    assert "secret" not in str(rejected.value)
    guard.execute.assert_not_awaited()


@pytest.mark.parametrize("status", list(RefundOutcome))
def test_native_tool_uses_bound_context_and_returns_only_approved_fields(status):
    context = object()
    request_id, ledger_id = uuid4(), uuid4()
    guard = AsyncMock(spec=RefundGuard)
    guard.execute.return_value = RefundResult(status, ledger_id, 100, "CNY")
    response = asyncio.run(
        RefundTool(guard, context).execute(
            ToolExecutionRequest(
                REFUND_TOOL_NAME,
                {"refund_request_id": str(request_id)},
                {"secret": "discarded", "approval": "forged"},
                trace_run_id=uuid4(),
                trace_step_id=uuid4(),
            )
        )
    )
    assert response.output == {
        "status": status.value,
        "ledger_id": str(ledger_id),
        "amount_minor": 100,
        "currency": "CNY",
    }
    assert not response.metadata
    guard.execute.assert_awaited_once_with(request_id, context=context)


@pytest.mark.parametrize(
    "code",
    [
        "AUTHORIZATION_REQUIRED",
        "BINDING_MISMATCH",
        "POLICY_REJECTED",
        "EXECUTOR_INVALID",
        "REQUEST_EXPIRED",
        "CONFLICT",
    ],
)
def test_business_denials_are_structured_and_whitelisted(code):
    guard = AsyncMock(spec=RefundGuard)
    guard.execute.side_effect = RefundGuardError(
        RefundErrorCode(code),
    )
    result = asyncio.run(
        RefundTool(guard, None).execute(
            ToolExecutionRequest(REFUND_TOOL_NAME, {"refund_request_id": str(uuid4())})
        )
    )
    assert result.output == {"status": "DENIED", "code": code}
    assert not result.metadata


@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("secret database detail"),
        RefundGuardError(RefundErrorCode.UPSTREAM_UNAVAILABLE),
    ],
)
def test_native_failures_use_fixed_error_messages(error):
    guard = AsyncMock(spec=RefundGuard)
    guard.execute.side_effect = error
    with pytest.raises(ToolExecutionError) as rejected:
        asyncio.run(
            RefundTool(guard, None).execute(
                ToolExecutionRequest(REFUND_TOOL_NAME, {"refund_request_id": str(uuid4())})
            )
        )
    assert rejected.value.code == "UPSTREAM_UNAVAILABLE"
    assert str(rejected.value) == "Refund service is unavailable."


def test_native_cancellation_propagates():
    guard = AsyncMock(spec=RefundGuard)
    guard.execute.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            RefundTool(guard, None).execute(
                ToolExecutionRequest(REFUND_TOOL_NAME, {"refund_request_id": str(uuid4())})
            )
        )


@pytest.mark.parametrize(
    "result",
    [
        SimpleNamespace(
            status=RefundOutcome.COMMITTED, ledger_id=uuid4(), amount_minor=100, currency="CNY"
        ),
        RefundResult(RefundOutcome.ALREADY_COMMITTED, uuid4(), True, "CNY"),
        None,
    ],
)
def test_native_rejects_malformed_success(result):
    guard = AsyncMock(spec=RefundGuard)
    guard.execute.return_value = result
    with pytest.raises(ToolExecutionError) as rejected:
        asyncio.run(
            RefundTool(guard, None).execute(
                ToolExecutionRequest(REFUND_TOOL_NAME, {"refund_request_id": str(uuid4())})
            )
        )
    assert rejected.value.code == "UPSTREAM_UNAVAILABLE"


def test_guard_invalid_input_remains_a_safe_tool_error():
    guard = AsyncMock(spec=RefundGuard)
    guard.execute.side_effect = RefundGuardError(RefundErrorCode.INVALID_INPUT)
    with pytest.raises(ToolExecutionError) as rejected:
        asyncio.run(
            RefundTool(guard, None).execute(
                ToolExecutionRequest(REFUND_TOOL_NAME, {"refund_request_id": str(uuid4())})
            )
        )
    assert rejected.value.code == "INVALID_INPUT"
    assert str(rejected.value) == "Invalid refund request input."
