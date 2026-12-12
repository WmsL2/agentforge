"""Dedicated stdio MCP endpoint for the two read-only demo business tools."""

import asyncio
import json
import logging
import os
import sys
from collections.abc import Mapping
from uuid import UUID

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.environment import (
    INSTALLATION_ID,
    OPT_IN,
    DemoIsolationError,
    verify_configuration,
)
from app.demo_business.query_service import (
    MAX_REFERENCE_LENGTH,
    ORDER_REFERENCE_PATTERN,
    BusinessErrorCode,
    BusinessQueryError,
    BusinessQueryService,
    DemoReadIdentity,
    parse_order_reference,
    require_demo_identity,
)

ACTOR_SETTING = "AGENTFORGE_V014_DEMO_ACTOR_ID"
BUSINESS_TOOLS = {
    "get_order": "Read one synthetic order using its order reference.",
    "get_payment_records": "Read the captured payment records for one synthetic order.",
}
_CONFIG_KEYS = (
    OPT_IN,
    INSTALLATION_ID,
    "AGENTFORGE_ENV_FILE",
    "ENVIRONMENT",
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
)
_QUERY_TIMEOUT = 8


def demo_configuration(environ: Mapping[str, str]) -> dict[str, str]:
    settings = dict(environ)
    try:
        verify_configuration(settings)
    except DemoIsolationError:
        raise BusinessQueryError(BusinessErrorCode.UPSTREAM_UNAVAILABLE) from None
    config = {key: settings[key] for key in _CONFIG_KEYS}
    if any(not isinstance(value, str) or "\0" in value for value in config.values()):
        raise BusinessQueryError(BusinessErrorCode.UPSTREAM_UNAVAILABLE)
    return config


def tool_input_schema() -> dict:
    return {
        "type": "object",
        "required": ["order_id"],
        "additionalProperties": False,
        "properties": {
            "order_id": {
                "type": "string",
                "minLength": 1,
                "maxLength": MAX_REFERENCE_LENGTH,
                "pattern": ORDER_REFERENCE_PATTERN,
            },
        },
    }


def validate_arguments(arguments: Mapping[str, object] | None) -> str:
    if arguments is None or len(arguments) != 1 or "order_id" not in arguments:
        raise BusinessQueryError(BusinessErrorCode.INVALID_INPUT)
    order_id = arguments["order_id"]
    parse_order_reference(order_id)
    assert isinstance(order_id, str)
    return order_id


def _tool_result(output: dict, *, is_error: bool = False) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(output, separators=(",", ":")))],
        structured_content=output,
        is_error=is_error,
    )


def create_business_server(identity: DemoReadIdentity | None, environ: Mapping[str, str]) -> Server:
    identity = require_demo_identity(identity)
    service = BusinessQueryService(demo_configuration(environ))
    queries = {
        "get_order": service.get_order,
        "get_payment_records": service.get_payment_records,
    }
    query_slot = asyncio.Lock()

    async def list_tools(_context, _params) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(name=name, description=description, input_schema=tool_input_schema())
                for name, description in BUSINESS_TOOLS.items()
            ]
        )

    async def call_tool(_context, params: types.CallToolRequestParams) -> types.CallToolResult:
        try:
            if params.name not in queries:
                raise BusinessQueryError(BusinessErrorCode.INVALID_INPUT)
            order_id = validate_arguments(params.arguments)
            async with asyncio.timeout(_QUERY_TIMEOUT), query_slot:
                result = await queries[params.name](identity, order_id)
            return _tool_result(result.model_dump(mode="json"))
        except BusinessQueryError as error:
            code = error.code
        except Exception:
            code = BusinessErrorCode.UPSTREAM_UNAVAILABLE
        return _tool_result({"code": code.value}, is_error=True)

    return Server("agentforge-demo-business", on_list_tools=list_tools, on_call_tool=call_tool)


def _launch_identity(environ: Mapping[str, str]) -> DemoReadIdentity:
    actor = environ.get(ACTOR_SETTING, "")
    try:
        actor_id = UUID(actor)
    except ValueError:
        raise BusinessQueryError(BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN) from None
    if str(actor_id) != actor:
        raise BusinessQueryError(BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN)
    return require_demo_identity(DemoReadIdentity(DEMO_WORKSPACE_ID, actor_id))


async def _serve() -> None:
    environ = dict(os.environ)
    server = create_business_server(_launch_identity(environ), environ)
    async with stdio_server() as (reader, writer):
        await server.run(
            reader, writer, server.create_initialization_options(), raise_exceptions=True
        )


def _main() -> int:
    logging.disable(logging.CRITICAL)
    try:
        asyncio.run(_serve())
    except Exception:
        sys.stderr.write("Demo business MCP server unavailable.\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
