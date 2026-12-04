"""
File upload utilities
"""
import os
from fastapi import UploadFile, HTTPException
from ..config import settings


ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
ALLOWED_DOCUMENT_EXTENSIONS = {".pdf", ".doc", ".docx"}


def get_file_extension(filename: str) -> str:
    """Get file extension from filename"""
    if not filename:
        return ""
    return os.path.splitext(filename)[1].lower()


def validate_image_file(file: UploadFile) -> None:
    """Validate that file is an allowed image type"""
    ext = get_file_extension(file.filename)
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"File type not allowed. Allowed types: {', '.join(ALLOWED_IMAGE_EXTENSIONS)}",
        )


def validate_file_size(file: UploadFile, max_size_mb: int = None) -> None:
    """Validate file size"""
    max_size = (max_size_mb or settings.MAX_FILE_SIZE_MB) * 1024 * 1024

    # Read file to check size
    file.file.seek(0, 2)  # Seek to end
    size = file.file.tell()
    file.file.seek(0)  # Reset to beginning

    if size > max_size:
        raise HTTPException(
            status_code=400,
            detail=f"File too large. Maximum size: {max_size_mb or settings.MAX_FILE_SIZE_MB}MB",
        )
