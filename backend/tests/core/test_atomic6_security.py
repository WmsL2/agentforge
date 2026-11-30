"""Synthetic security boundary regressions, without external services."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, Mock
from uuid import uuid4

import jwt
import pytest
from fastapi import WebSocket, WebSocketException
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_user, get_current_user_ws
from app.core.config import settings
from app.core.exceptions import AuthenticationError
from app.core.middleware import UploadBodyLimitMiddleware
from app.core.security import create_access_token, create_refresh_token, verify_token
from app.main import app
from app.services.file_storage import LocalFileStorage


@pytest.mark.parametrize("claim", ["exp", "sub", "type"])
def test_required_claims(claim):
    payload = {
        "exp": datetime.now(UTC) + timedelta(minutes=1),
        "sub": "arbitrary",
        "type": "access",
    }
    del payload[claim]
    assert (
        verify_token(jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)) is None
    )


@pytest.mark.parametrize("subject", ["", [], {}, 123])
def test_malformed_subject(subject):
    payload = {"exp": datetime.now(UTC) + timedelta(minutes=1), "sub": subject, "type": "access"}
    assert (
        verify_token(jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)) is None
    )


def test_refresh_unique_and_legacy_compatible():
    assert create_refresh_token("subject") != create_refresh_token("subject")
    payload = {"exp": datetime.now(UTC) + timedelta(minutes=1), "sub": "subject", "type": "refresh"}
    assert verify_token(jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM))


@pytest.mark.anyio
async def test_rest_uuid_controlled():
    user_service = MagicMock()
    user_service.get_by_id = AsyncMock()
    with pytest.raises(AuthenticationError):
        await get_current_user(create_access_token("bad-uuid"), user_service)
    user_service.get_by_id.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "origin", ["null", "https://evil.invalid", "https://localhost:3000.evil.invalid"]
)
async def test_ws_rejects_origins(origin):
    socket = WebSocket(
        {"type": "websocket", "headers": [(b"origin", origin.encode())]}, AsyncMock(), AsyncMock()
    )
    with pytest.raises(WebSocketException) as error:
        await get_current_user_ws(socket, access_token=create_access_token(uuid4()))
    assert error.value.code == 4003


@pytest.mark.anyio
async def test_ws_requires_origin_for_cookie():
    socket = WebSocket({"type": "websocket", "headers": []}, AsyncMock(), AsyncMock())
    with pytest.raises(WebSocketException) as error:
        await get_current_user_ws(socket, access_token=create_access_token(uuid4()))
    assert error.value.code == 4003


@pytest.mark.anyio
async def test_storage_paths_and_overwrite(tmp_path: Path, monkeypatch):
    storage = LocalFileStorage(tmp_path)
    for path in ["../escape", "/absolute", "a/../escape", "C:/escape"]:
        with pytest.raises(ValueError):
            await storage.load(path)
    key = await storage.save("user", "中文.txt", b"original")
    assert await storage.load(key) == b"original"
    monkeypatch.setattr("app.services.file_storage.make_storage_filename", lambda _: Path(key).name)
    with pytest.raises(FileExistsError):
        await storage.save("user", "anything", b"replacement")
    assert await storage.load(key) == b"original"


@pytest.mark.anyio
async def test_streamed_body_rejected_before_app():
    inner = AsyncMock()
    guard = UploadBodyLimitMiddleware(inner)
    guard.MAX_BODY_BYTES = 4
    receive = AsyncMock(
        side_effect=[
            {"type": "http.request", "body": b"123", "more_body": True},
            {"type": "http.request", "body": b"45", "more_body": False},
        ]
    )
    send = AsyncMock()
    await guard(
        {"type": "http", "method": "POST", "path": "/api/v1/files/upload", "headers": []},
        receive,
        send,
    )
    inner.assert_not_awaited()
    assert sum(call.args[0]["type"] == "http.response.start" for call in send.await_args_list) == 1
    assert send.await_args_list[0].args[0]["status"] == 413


@pytest.mark.anyio
async def test_effective_headers_and_oversize_request_id():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/files/upload",
            content=b"x",
            headers={"content-length": str(20 * 1024 * 1024), "x-request-id": "synthetic-a6"},
        )
    assert response.status_code == 413
    assert response.headers["x-request-id"] == "synthetic-a6"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "default-src" in response.headers["content-security-policy"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "mime,data,expected",
    [
        ("text/html", b"<script>alert(1)</script>", "text/plain"),
        ("image/png", b"<html>spoof</html>", "application/octet-stream"),
        ("image/png", b"\x89PNG\r\n\x1a\nsynthetic", "image/png"),
        ("application/pdf", b"%PDF-synthetic", "application/pdf"),
    ],
)
async def test_file_effective_response(tmp_path, mime, data, expected):
    from types import SimpleNamespace

    from app.api.deps import get_file_upload_service

    file = tmp_path / "private"
    file.write_bytes(data)
    user = SimpleNamespace(id=uuid4())
    service = MagicMock()
    service.get_user_file = AsyncMock(
        return_value=SimpleNamespace(
            storage_path="synthetic", mime_type=mime, filename="中文\r\n.txt"
        )
    )
    service.get_file_path.return_value = str(file)
    with_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_file_upload_service] = lambda: service
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(f"/api/v1/files/{uuid4()}")
            download = await client.get(f"/api/v1/files/{uuid4()}?disposition=attachment")
        assert response.headers["content-type"].startswith(expected)
        assert response.content == data
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "sandbox" in response.headers["content-security-policy"]
        assert "\r" not in response.headers["content-disposition"]
        assert download.headers["content-disposition"].startswith("attachment;")
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(with_overrides)


@pytest.mark.anyio
async def test_rotation_rejects_wrong_type_before_database():
    from app.services.session import SessionService

    db = MagicMock()
    with pytest.raises(AuthenticationError):
        await SessionService(db).rotate_refresh_token(create_access_token(uuid4()))
    db.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize("name", ["a" * 256, "../outside.txt", "bad\x00.txt"])
async def test_upload_rejects_invalid_name_before_side_effects(monkeypatch, name):
    from app.core.exceptions import BadRequestError
    from app.services.file_upload import FileUploadService

    service = FileUploadService(AsyncMock())
    parser = AsyncMock(return_value="text")
    storage = AsyncMock()
    repository = AsyncMock()
    monkeypatch.setattr(service, "parse_content", parser)
    monkeypatch.setattr("app.services.file_upload.get_file_storage", lambda: storage)
    monkeypatch.setattr(service, "create_chat_file", repository)
    with pytest.raises(BadRequestError, match="Invalid filename"):
        await service.upload(
            user_id=uuid4(), file_data=b"text", filename=name, content_type="text/plain"
        )
    parser.assert_not_awaited()
    storage.save.assert_not_awaited()
    repository.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("name", ["report.txt", "中文报告.txt", "a" * 255, "界" * 255])
async def test_upload_preserves_safe_display_name_and_bounds_physical_name(monkeypatch, name):
    from app.services.file_storage import make_storage_filename
    from app.services.file_upload import FileUploadService

    user_id = uuid4()
    service = FileUploadService(AsyncMock())
    repository = AsyncMock()
    storage = AsyncMock()
    storage.save.side_effect = lambda owner, filename, _: (
        f"{owner}/{make_storage_filename(filename)}"
    )
    monkeypatch.setattr(service, "create_chat_file", repository)
    monkeypatch.setattr("app.services.file_upload.get_file_storage", lambda: storage)

    await service.upload(
        user_id=user_id, file_data=b"hello\x00world", filename=name, content_type="text/plain"
    )

    storage.save.assert_awaited_once_with(str(user_id), name, b"hello\x00world")
    metadata = repository.await_args.kwargs
    assert metadata["filename"] == name
    assert metadata["parsed_content"] is None
    physical_name = metadata["storage_path"].split("/")[-1]
    assert len(physical_name.encode("utf-8")) <= 255


@pytest.mark.anyio
async def test_upload_rejects_unsupported_mime_without_echo(monkeypatch):
    from app.core.exceptions import BadRequestError
    from app.services.file_upload import FileUploadService

    storage_factory = Mock()
    monkeypatch.setattr("app.services.file_upload.get_file_storage", storage_factory)
    with pytest.raises(BadRequestError, match=r"^File type is not supported\.$"):
        await FileUploadService(AsyncMock()).upload(
            user_id=uuid4(), file_data=b"hello", filename="readme.txt", content_type="private-input"
        )
    storage_factory.assert_not_called()
