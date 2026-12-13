"""Native Tool Platform adapter for the isolated refund guard."""

from collections.abc import Mapping
from uuid import UUID

from app.demo_business.domain import validate_money
from app.demo_business.refund_authorization import RefundExecutionContext, valid_id
from app.demo_business.refund_guard import (
    RefundErrorCode,
    RefundGuard,
    RefundGuardError,
    RefundOutcome,
    RefundResult,
)
from app.services.tool import (
    ToolDefinition,
    ToolExecutionError,
    ToolExecutionRequest,
    ToolExecutionResult,
)

REFUND_TOOL_NAME = "simulate_refund"
_BUSINESS_DENIALS = frozenset(
    {
        RefundErrorCode.AUTHORIZATION_REQUIRED,
        RefundErrorCode.BINDING_MISMATCH,
        RefundErrorCode.POLICY_REJECTED,
        RefundErrorCode.EXECUTOR_INVALID,
        RefundErrorCode.REQUEST_EXPIRED,
        RefundErrorCode.CONFLICT,
    }
)
_UUID_PATTERN = (
    r"^(?!00000000-0000-0000-0000-000000000000)"
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)


def refund_definition() -> ToolDefinition:
    return ToolDefinition(
        name=REFUND_TOOL_NAME,
        description="Request an authorized refund within the isolated synthetic demo.",
        input_schema={
            "type": "object",
            "properties": {
                "refund_request_id": {
                    "type": "string",
                    "minLength": 36,
                    "maxLength": 36,
                    "pattern": _UUID_PATTERN,
                },
            },
            "required": ["refund_request_id"],
            "additionalProperties": False,
        },
    )


def _tool_error(code: RefundErrorCode) -> ToolExecutionError:
    return ToolExecutionError(code.value, str(RefundGuardError(code)))


def parse_refund_arguments(arguments: Mapping[str, object]) -> UUID:
    if len(arguments) != 1 or "refund_request_id" not in arguments:
        raise _tool_error(RefundErrorCode.INVALID_INPUT)
    value = arguments["refund_request_id"]
    if type(value) is not str or len(value) != 36:
        raise _tool_error(RefundErrorCode.INVALID_INPUT)
    try:
        request_id = UUID(value)
    except ValueError:
        raise _tool_error(RefundErrorCode.INVALID_INPUT) from None
    if not valid_id(request_id) or str(request_id) != value:
        raise _tool_error(RefundErrorCode.INVALID_INPUT)
    return request_id


class RefundTool:
    """Keep trusted execution context outside the model-controlled request."""

    def __init__(self, guard: RefundGuard, context: RefundExecutionContext | None) -> None:
        self._guard = guard
        self._context = context

    async def execute(self, request: ToolExecutionRequest) -> ToolExecutionResult:
        if request.tool_name != REFUND_TOOL_NAME:
            raise _tool_error(RefundErrorCode.INVALID_INPUT)
        request_id = parse_refund_arguments(request.arguments)
        try:
            result = await self._guard.execute(request_id, context=self._context)
            if (
                not isinstance(result, RefundResult)
                or not isinstance(result.status, RefundOutcome)
                or not valid_id(result.ledger_id)
                or type(result.currency) is not str
            ):
                raise ValueError("Invalid refund result")
            validate_money(result.amount_minor, result.currency)
            output = {
                "status": result.status.value,
                "ledger_id": str(result.ledger_id),
                "amount_minor": result.amount_minor,
                "currency": result.currency,
            }
        except RefundGuardError as error:
            if error.code in _BUSINESS_DENIALS:
                return ToolExecutionResult(output={"status": "DENIED", "code": str(error.code)})
            code = (
                RefundErrorCode.INVALID_INPUT
                if error.code == RefundErrorCode.INVALID_INPUT
                else RefundErrorCode.UPSTREAM_UNAVAILABLE
            )
            raise _tool_error(code) from None
        except Exception:
            raise _tool_error(RefundErrorCode.UPSTREAM_UNAVAILABLE) from None
        return ToolExecutionResult(output=output)
