"""File upload and download endpoints for chat attachments."""

from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.api.deps import CurrentUser, FileUploadSvc
from app.core.exceptions import NotFoundError
from app.schemas.file import FileInfo, FileUploadResponse
from app.services.file_storage import MAX_UPLOAD_SIZE

router = APIRouter(prefix="/files", tags=["files"])


@router.post("/upload", response_model=FileUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_file(
    file_upload_svc: FileUploadSvc,
    current_user: CurrentUser,
    file: UploadFile = File(...),
) -> Any:
    """Upload a file for use in chat."""
    data = await file.read(MAX_UPLOAD_SIZE + 1)
    chat_file = await file_upload_svc.upload(
        user_id=current_user.id,
        file_data=data,
        filename=file.filename or "unknown",
        content_type=file.content_type,
    )
    return FileUploadResponse(
        id=chat_file.id,
        filename=chat_file.filename,
        mime_type=chat_file.mime_type,
        size=chat_file.size,
        file_type=chat_file.file_type,
    )


@router.get("/{file_id}", response_model=None)
async def download_file(
    file_id: UUID,
    file_upload_svc: FileUploadSvc,
    current_user: CurrentUser,
    disposition: str = "inline",
) -> Any:
    """Serve a file. Only the owner can access their files.

    By default the response is ``Content-Disposition: inline`` so PDFs, images
    and audio/video render directly inside an ``<iframe>`` / media tag (used
    by the chat file-preview panel). Pass ``?disposition=attachment`` to force
    the browser's download dialog (used by the explicit "Download" button).
    """
    try:
        chat_file = await file_upload_svc.get_user_file(file_id, current_user.id)
    except NotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="File not found"
        ) from None

    file_path = file_upload_svc.get_file_path(chat_file.storage_path)
    if not file_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found on disk")

    # Approve signatures independently of the client's declared MIME and suffix.
    with Path(file_path).open("rb") as source:
        signature = source.read(16)
    media_type = "application/octet-stream"
    if signature.startswith(b"\x89PNG\r\n\x1a\n"):
        media_type = "image/png"
    elif signature.startswith(b"\xff\xd8\xff"):
        media_type = "image/jpeg"
    elif signature.startswith((b"GIF87a", b"GIF89a")):
        media_type = "image/gif"
    elif signature.startswith(b"RIFF") and signature[8:12] == b"WEBP":
        media_type = "image/webp"
    elif signature.startswith(b"%PDF-"):
        media_type = "application/pdf"
    elif chat_file.mime_type.startswith("text/") or chat_file.mime_type == "application/json":
        media_type = "text/plain"
    mode = (
        "attachment"
        if disposition == "attachment" or media_type == "application/octet-stream"
        else "inline"
    )
    safe_name = (
        "".join(c for c in chat_file.filename if ord(c) >= 32 and ord(c) != 127)[:180] or "file"
    )
    headers = {
        "Content-Disposition": f"{mode}; filename*=UTF-8''{quote(safe_name, safe='')}",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "SAMEORIGIN",
        "Content-Security-Policy": "sandbox; default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'",
    }
    return FileResponse(path=file_path, media_type=media_type, headers=headers)


@router.get("/{file_id}/info", response_model=FileInfo)
async def get_file_info(
    file_id: UUID,
    file_upload_svc: FileUploadSvc,
    current_user: CurrentUser,
) -> Any:
    """Get file metadata. Only the owner can access."""
    try:
        chat_file = await file_upload_svc.get_user_file(file_id, current_user.id)
    except NotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="File not found"
        ) from None

    return FileInfo(
        id=chat_file.id,
        filename=chat_file.filename,
        mime_type=chat_file.mime_type,
        size=chat_file.size,
        file_type=chat_file.file_type,
        created_at=chat_file.created_at,
        user_id=chat_file.user_id,
    )
