import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator
from mcp import Client

from app.demo_business import mcp_server
from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.query_service import (
    BusinessErrorCode,
    BusinessQueryError,
    DemoReadIdentity,
    OrderOutput,
    PaymentsOutput,
)
from tests.demo_business.test_environment import SETTINGS

_ACTOR = uuid4()
_IDENTITY = DemoReadIdentity(DEMO_WORKSPACE_ID, _ACTOR)
ORDER = {
    "order_id": "8a0396a0-030e-4d48-815c-b82bd3476838",
    "status": "FULFILLED",
    "total_minor": 100,
    "currency": "CNY",
    "order_lines": [{"sku": "SYNTH-001", "quantity": 1, "unit_minor": 100}],
}


@pytest.fixture
def queries(monkeypatch):
    service = SimpleNamespace(
        get_order=AsyncMock(return_value=OrderOutput.model_validate(ORDER)),
        get_payment_records=AsyncMock(return_value=PaymentsOutput(payments=[])),
    )
    monkeypatch.setattr(mcp_server, "BusinessQueryService", lambda _config: service)
    return service


def test_actual_sdk_tool_list_and_successful_calls(queries):
    async def invoke():
        async with Client(mcp_server.create_business_server(_IDENTITY, SETTINGS)) as client:
            tools = (await client.list_tools()).tools
            order = await client.call_tool("get_order", {"order_id": "DEMO-001"})
            payments = await client.call_tool(
                "get_payment_records", {"order_id": ORDER["order_id"]}
            )
            return tools, order, payments

    tools, order, payments = asyncio.run(invoke())
    assert [tool.name for tool in tools] == ["get_order", "get_payment_records"]
    for tool in tools:
        schema = tool.model_dump(by_alias=True)["inputSchema"]
        assert schema["additionalProperties"] is False
        validator = Draft202012Validator(schema)
        assert validator.is_valid({"order_id": "DEMO-001"})
        assert validator.is_valid({"order_id": ORDER["order_id"]})
        assert not validator.is_valid({"order_id": "DEMO-001", "actor_user_id": str(_ACTOR)})
        assert not validator.is_valid({"order_id": "DEMO-001\n"})
    assert not order.is_error and order.structured_content == ORDER
    assert not payments.is_error and payments.structured_content == {"payments": []}
    queries.get_order.assert_awaited_once_with(_IDENTITY, "DEMO-001")
    queries.get_payment_records.assert_awaited_once_with(_IDENTITY, ORDER["order_id"])


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("get_order", {"order_id": "DEMO-001", "workspace_id": "forged"}),
        ("get_order", {"order_id": "DEMO-001", "actor_user_id": "forged"}),
        ("get_payment_records", {"order_id": "DEMO-001", "authorization": "forged"}),
        ("get_order", {"order_id": "x" * 1000}),
        ("get_order", {}),
        ("simulate_refund", {"order_id": "DEMO-001"}),
    ],
)
def test_server_itself_rejects_untrusted_arguments(queries, name, arguments):
    async def invoke():
        async with Client(mcp_server.create_business_server(_IDENTITY, SETTINGS)) as client:
            return await client.call_tool(name, arguments)

    result = asyncio.run(invoke())
    assert result.is_error
    assert result.structured_content == {"code": "INVALID_INPUT"}
    assert "forged" not in result.content[0].text
    queries.get_order.assert_not_awaited()
    queries.get_payment_records.assert_not_awaited()


@pytest.mark.parametrize("failure", ["business", "database", "timeout"])
def test_server_returns_only_safe_error_codes(queries, monkeypatch, failure):
    if failure == "business":
        queries.get_order.side_effect = BusinessQueryError(BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN)
        code = "NOT_FOUND_OR_FORBIDDEN"
    elif failure == "database":
        queries.get_order.side_effect = RuntimeError("secret POSTGRES_URL")
        code = "UPSTREAM_UNAVAILABLE"
    else:

        async def wait(*_):
            await asyncio.Event().wait()

        monkeypatch.setattr(mcp_server, "_QUERY_TIMEOUT", 0.01)
        queries.get_order.side_effect = wait
        code = "UPSTREAM_UNAVAILABLE"

    async def invoke():
        async with Client(mcp_server.create_business_server(_IDENTITY, SETTINGS)) as client:
            return await client.call_tool("get_order", {"order_id": "DEMO-001"})

    result = asyncio.run(invoke())
    assert result.is_error
    assert result.structured_content == {"code": code}
    assert result.content[0].text == f'{{"code":"{code}"}}'


@pytest.mark.parametrize("value", ["", "invalid", "00000000-0000-0000-0000-000000000000"])
def test_launch_identity_must_be_explicit_and_valid(value):
    with pytest.raises(BusinessQueryError) as rejected:
        mcp_server._launch_identity({mcp_server.ACTOR_SETTING: value})
    assert rejected.value.code == BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN


def test_server_start_requires_fixed_identity_and_valid_demo_settings():
    with pytest.raises(BusinessQueryError, match="not found or forbidden"):
        mcp_server.create_business_server(None, SETTINGS)
    with pytest.raises(BusinessQueryError, match="unavailable"):
        mcp_server.create_business_server(_IDENTITY, {**SETTINGS, "AGENTFORGE_V014_DEMO": "0"})
    with pytest.raises(BusinessQueryError, match="unavailable"):
        mcp_server.create_business_server(_IDENTITY, {**SETTINGS, "POSTGRES_HOST": "invalid"})
