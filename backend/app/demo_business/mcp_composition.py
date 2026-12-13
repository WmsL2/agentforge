"""Opt-in, task-owned Tool Platform composition for the business MCP server."""

import asyncio
import sys
from collections.abc import AsyncIterator, Mapping
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from contextvars import ContextVar
from pathlib import Path
from uuid import UUID

from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.mcp_server import (
    ACTOR_SETTING,
    BUSINESS_TOOLS,
    demo_configuration,
    tool_input_schema,
    validate_arguments,
)
from app.demo_business.query_service import (
    BusinessErrorCode,
    BusinessQueryError,
    DemoReadIdentity,
    OrderOutput,
    PaymentsOutput,
    require_demo_identity,
)
from app.demo_business.refund_authorization import RefundExecutionContext
from app.demo_business.refund_guard import RefundErrorCode, RefundGuard, RefundGuardError
from app.demo_business.refund_tool import (
    REFUND_TOOL_NAME,
    RefundTool,
    parse_refund_arguments,
    refund_definition,
)
from app.integrations.mcp.client import MCPClient
from app.integrations.mcp.discovery import MCPToolDiscovery
from app.integrations.mcp.transport import open_stdio_mcp_client
from app.services.tool import (
    ToolDefinition,
    ToolExecutionError,
    ToolExecutionObserver,
    ToolExecutionRequest,
    ToolExecutionResult,
    ToolExecutionService,
    ToolRegistry,
)
from app.services.tool.definition.validation import ToolSchemaValidator

NAMESPACE = "demo_business"
_CONNECT_TIMEOUT = 10
_DISCOVERY_TIMEOUT = 5
_CALL_TIMEOUT = 10
_OBSERVER_TIMEOUT = 1
_CLOSE_TIMEOUT = 8
_CANCEL_GRACE = 1
# Context copies carry only this scope's admission token, never its actor or client.
_ACTIVE_CAPABILITY: ContextVar[object | None] = ContextVar("demo_mcp_capability", default=None)
_SERVER_ARGS = (
    "-I",
    "-B",
    "-c",
    "import runpy, sys; sys.path.insert(0, sys.argv[1]); "
    "runpy.run_module('app.demo_business.mcp_server', run_name='__main__')",
    str(Path(__file__).resolve().parents[2]),
)
_OUTPUTS = {"get_order": OrderOutput, "get_payment_records": PaymentsOutput}


def _tool_error(code: BusinessErrorCode) -> ToolExecutionError:
    return ToolExecutionError(code.value, str(BusinessQueryError(code)))


def _definition(remote_name: str) -> ToolDefinition:
    return ToolDefinition(
        name=f"{NAMESPACE}__{remote_name}",
        description=BUSINESS_TOOLS[remote_name],
        input_schema=tool_input_schema(),
    )


class _ReadExecutor:
    def __init__(self, client: MCPClient, remote_name: str) -> None:
        self._client = client
        self._remote_name = remote_name

    async def execute(self, request: ToolExecutionRequest) -> ToolExecutionResult:
        try:
            result = await self._client.call_tool(self._remote_name, request.arguments)
            if not result.is_error:
                output = _OUTPUTS[self._remote_name].model_validate(result.output)
                return ToolExecutionResult(output=output.model_dump(mode="json"))
            payload = result.output
            if not isinstance(payload, dict) or payload.keys() != {"code"}:
                raise ValueError("Invalid business error envelope")
            code = BusinessErrorCode(payload["code"])
        except Exception:
            raise _tool_error(BusinessErrorCode.UPSTREAM_UNAVAILABLE) from None
        raise _tool_error(code)


def _valid_trace_pair(pair: object) -> bool:
    return (
        isinstance(pair, tuple)
        and len(pair) == 2
        and all(isinstance(value, UUID) and value.int for value in pair)
    )


def _trace_request(
    request: ToolExecutionRequest, trusted_trace: tuple[UUID, UUID] | None
) -> ToolExecutionRequest:
    proposed = (request.trace_run_id, request.trace_step_id)
    run, step = (
        trusted_trace
        if trusted_trace is not None and _valid_trace_pair(proposed) and proposed == trusted_trace
        else (None, None)
    )
    return ToolExecutionRequest(request.tool_name, trace_run_id=run, trace_step_id=step)


class _RedactedObserver:
    def __init__(self, observer: ToolExecutionObserver, trusted_trace: tuple[UUID, UUID]) -> None:
        self._observer = observer
        self._trusted_trace = trusted_trace

    async def start_tool(self, request: ToolExecutionRequest) -> None:
        safe_request = _trace_request(request, self._trusted_trace)
        if safe_request.trace_run_id is not None:
            with suppress(Exception):
                async with asyncio.timeout(_OBSERVER_TIMEOUT):
                    await self._observer.start_tool(safe_request)

    async def complete_tool(
        self, request: ToolExecutionRequest, _result: ToolExecutionResult
    ) -> None:
        safe_request = _trace_request(request, self._trusted_trace)
        if safe_request.trace_run_id is not None:
            with suppress(Exception):
                async with asyncio.timeout(_OBSERVER_TIMEOUT):
                    await self._observer.complete_tool(safe_request, ToolExecutionResult())

    async def fail_tool(self, request: ToolExecutionRequest, error: ToolExecutionError) -> None:
        safe_request = _trace_request(request, self._trusted_trace)
        if safe_request.trace_run_id is None:
            return
        try:
            code = BusinessErrorCode(error.code)
        except ValueError:
            code = BusinessErrorCode.UPSTREAM_UNAVAILABLE
        with suppress(Exception):
            async with asyncio.timeout(_OBSERVER_TIMEOUT):
                await self._observer.fail_tool(safe_request, _tool_error(code))


class ScopedDemoTools:
    """Expose definitions and guarded execution without exporting the registry or client."""

    def __init__(
        self,
        registry: ToolRegistry,
        observer: ToolExecutionObserver | None,
        trusted_trace: tuple[UUID, UUID] | None,
    ) -> None:
        self._capability = object()
        self._active = True
        self._slot = asyncio.Lock()
        self._idle = asyncio.Event()
        self._idle.set()
        self._in_flight: asyncio.Task | None = None
        self._trusted_trace = trusted_trace
        self._tool_names = frozenset(definition.name for definition in registry.definitions())
        self._observer = (
            _RedactedObserver(observer, trusted_trace)
            if observer is not None and trusted_trace is not None
            else None
        )
        self._service = ToolExecutionService(registry, ToolSchemaValidator())

    def _require_scope(self) -> None:
        if not self._active or _ACTIVE_CAPABILITY.get() is not self._capability:
            raise _tool_error(BusinessErrorCode.UPSTREAM_UNAVAILABLE)

    def definitions(self) -> tuple[ToolDefinition, ...]:
        self._require_scope()
        read_tools = tuple(_definition(name) for name in BUSINESS_TOOLS)
        return (
            (*read_tools, refund_definition())
            if REFUND_TOOL_NAME in self._tool_names
            else read_tools
        )

    async def execute(self, request: ToolExecutionRequest) -> ToolExecutionResult:
        self._require_scope()
        if request.tool_name not in self._tool_names:
            raise _tool_error(BusinessErrorCode.INVALID_INPUT)
        trace_request = _trace_request(request, self._trusted_trace)
        admitted = terminal_attempted = False
        try:
            async with asyncio.timeout(_CALL_TIMEOUT), self._slot:
                # A waiter can outlive revocation while another call holds the slot.
                self._require_scope()
                self._in_flight = asyncio.current_task()
                self._idle.clear()
                admitted = True
                try:
                    try:
                        result = await self._execute(request, trace_request)
                    except ToolExecutionError as error:
                        if self._observer is not None:
                            terminal_attempted = True
                            await self._observer.fail_tool(trace_request, error)
                        raise
                    if self._observer is not None:
                        # A canceled observer may already have persisted this event.
                        terminal_attempted = True
                        await self._observer.complete_tool(trace_request, result)
                    return result
                finally:
                    self._in_flight = None
                    self._idle.set()
        except TimeoutError:
            error = _tool_error(BusinessErrorCode.UPSTREAM_UNAVAILABLE)
            if admitted and not terminal_attempted and self._observer is not None:
                await self._observer.fail_tool(trace_request, error)
            raise error from None

    async def _execute(
        self, request: ToolExecutionRequest, trace_request: ToolExecutionRequest
    ) -> ToolExecutionResult:
        try:
            arguments = (
                {"refund_request_id": str(parse_refund_arguments(request.arguments))}
                if request.tool_name == REFUND_TOOL_NAME
                else {"order_id": validate_arguments(request.arguments)}
            )
        except (BusinessQueryError, ToolExecutionError):
            raise _tool_error(BusinessErrorCode.INVALID_INPUT) from None
        if self._observer is not None:
            await self._observer.start_tool(trace_request)
        return await self._service.execute(
            ToolExecutionRequest(
                trace_request.tool_name,
                arguments,
                trace_run_id=trace_request.trace_run_id,
                trace_step_id=trace_request.trace_step_id,
            )
        )

    async def _drain(self, *, cancel_in_flight: bool) -> None:
        if cancel_in_flight and self._in_flight is not None:
            self._in_flight.cancel()
        try:
            async with asyncio.timeout(_CALL_TIMEOUT):
                await self._idle.wait()
        except (TimeoutError, asyncio.CancelledError) as error:
            if self._in_flight is not None:
                self._in_flight.cancel()
                with suppress(TimeoutError):
                    async with asyncio.timeout(_CANCEL_GRACE):
                        await self._idle.wait()
            if isinstance(error, TimeoutError):
                raise _tool_error(BusinessErrorCode.UPSTREAM_UNAVAILABLE) from None
            raise


async def _close_client(stack: AsyncExitStack) -> None:
    try:
        async with asyncio.timeout(_CLOSE_TIMEOUT):
            await stack.aclose()
    except Exception:
        raise _tool_error(BusinessErrorCode.UPSTREAM_UNAVAILABLE) from None


async def _finish_scope(
    stack: AsyncExitStack, scoped: ScopedDemoTools | None, *, cancel_in_flight: bool = False
) -> None:
    try:
        if scoped is not None:
            await scoped._drain(cancel_in_flight=cancel_in_flight)
    except BaseException:
        with suppress(Exception):
            await _close_client(stack)
        raise
    else:
        await _close_client(stack)


@asynccontextmanager
async def _open_scoped_tools(
    *,
    actor_user_id: UUID | None,
    environ: Mapping[str, str],
    observer: ToolExecutionObserver | None = None,
    trusted_trace: tuple[UUID, UUID] | None = None,
    native_refund: RefundTool | None = None,
) -> AsyncIterator[ScopedDemoTools]:
    """Own one client on the launcher task and admit calls in its inherited scope."""
    if trusted_trace is not None and not _valid_trace_pair(trusted_trace):
        raise _tool_error(BusinessErrorCode.INVALID_INPUT)
    try:
        if actor_user_id is None:
            raise BusinessQueryError(BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN)
        identity = require_demo_identity(DemoReadIdentity(DEMO_WORKSPACE_ID, actor_user_id))
        launch_env = demo_configuration(environ)
    except BusinessQueryError as error:
        raise _tool_error(error.code) from None
    launch_env[ACTOR_SETTING] = str(identity.actor_user_id)

    stack = AsyncExitStack()
    scoped = None
    try:
        try:
            async with asyncio.timeout(_CONNECT_TIMEOUT):
                client = await stack.enter_async_context(
                    open_stdio_mcp_client(sys.executable, _SERVER_ARGS, env=launch_env)
                )
            async with asyncio.timeout(_DISCOVERY_TIMEOUT):
                discovered = await MCPToolDiscovery().discover(client, NAMESPACE)
            if (
                len(discovered) != len(BUSINESS_TOOLS)
                or {tool.remote_name for tool in discovered} != BUSINESS_TOOLS.keys()
                or any(tool.definition.input_schema != tool_input_schema() for tool in discovered)
            ):
                raise ValueError("Unexpected business MCP tool contract")
            registry = ToolRegistry()
            for name in BUSINESS_TOOLS:
                registry.register(_definition(name), _ReadExecutor(client, name))
            if native_refund is not None:
                registry.register(refund_definition(), native_refund)
            scoped = ScopedDemoTools(registry, observer, trusted_trace)
        except Exception:
            raise _tool_error(BusinessErrorCode.UPSTREAM_UNAVAILABLE) from None
        token = _ACTIVE_CAPABILITY.set(scoped._capability)
        try:
            yield scoped
        finally:
            scoped._active = False
            _ACTIVE_CAPABILITY.reset(token)
    except BaseException as error:
        with suppress(Exception):
            await _finish_scope(
                stack, scoped, cancel_in_flight=isinstance(error, asyncio.CancelledError)
            )
        raise
    else:
        await _finish_scope(stack, scoped)


@asynccontextmanager
async def open_scoped_demo_tools(
    *,
    actor_user_id: UUID | None,
    environ: Mapping[str, str],
    observer: ToolExecutionObserver | None = None,
    trusted_trace: tuple[UUID, UUID] | None = None,
) -> AsyncIterator[ScopedDemoTools]:
    """Open the existing read-only MCP scope."""
    async with _open_scoped_tools(
        actor_user_id=actor_user_id,
        environ=environ,
        observer=observer,
        trusted_trace=trusted_trace,
    ) as scoped:
        yield scoped


@asynccontextmanager
async def open_scoped_business_tools(
    *,
    actor_user_id: UUID | None,
    environ: Mapping[str, str],
    refund_context: RefundExecutionContext | None = None,
    observer: ToolExecutionObserver | None = None,
    trusted_trace: tuple[UUID, UUID] | None = None,
) -> AsyncIterator[ScopedDemoTools]:
    """Bind two read-only MCP tools and one default-deny native refund tool."""
    if trusted_trace is not None and not _valid_trace_pair(trusted_trace):
        raise _tool_error(BusinessErrorCode.INVALID_INPUT)
    if refund_context is not None and (
        not isinstance(refund_context, RefundExecutionContext)
        or actor_user_id is None
        or refund_context.actor_user_id != actor_user_id
        or refund_context.workspace_id != DEMO_WORKSPACE_ID
    ):
        code = RefundErrorCode.EXECUTOR_INVALID
        raise ToolExecutionError(code.value, str(RefundGuardError(code)))
    if (
        refund_context is not None
        and trusted_trace is not None
        and trusted_trace != (refund_context.run_id, refund_context.step_id)
    ):
        raise _tool_error(BusinessErrorCode.INVALID_INPUT)
    settings = dict(environ)
    async with _open_scoped_tools(
        actor_user_id=actor_user_id,
        environ=settings,
        observer=observer,
        trusted_trace=trusted_trace,
        native_refund=RefundTool(RefundGuard(settings), refund_context),
    ) as scoped:
        yield scoped
