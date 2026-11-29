from fastapi import HTTPException

MAGIC_SIGNATURES = {
    "pdf": (b"%PDF-",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
}


def validate_upload_magic_bytes(ext: str, content: bytes) -> None:
    """Verify file leading magic bytes match the declared extension."""
    signatures = MAGIC_SIGNATURES.get(ext.lower())
    if not signatures:
        raise HTTPException(status_code=400, detail=f"Unsupported file extension: {ext}")
    if not any(content.startswith(sig) for sig in signatures):
        raise HTTPException(
            status_code=400,
            detail=f"File content does not match declared .{ext} format",
        )
