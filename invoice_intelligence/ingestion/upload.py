from dataclasses import dataclass
import hashlib
import re


MAX_UPLOAD_BYTES = 20 * 1024 * 1024
ALLOWED_SUFFIXES = {".xml", ".pdf"}


class UploadRejected(ValueError):
    """Raised when an uploaded file fails the intake boundary checks."""


@dataclass(frozen=True, slots=True)
class UploadEnvelope:
    safe_filename: str
    suffix: str
    size_bytes: int
    sha256: str
    content: bytes


def safe_archive_member(filename: str) -> str:
    """Return a basename-only ZIP entry; never preserve user-supplied path segments."""
    normalized = filename.replace("\\", "/").split("/")[-1]
    normalized = normalized.replace("\x00", "")
    normalized = re.sub(r"[^A-Za-z0-9._-]+", "_", normalized).strip("._")
    if not normalized:
        raise UploadRejected("The supplied filename has no safe basename.")
    return normalized[:128]


def _looks_like_xml(payload: bytes) -> bool:
    sample = payload[:512]
    for bom in (b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff"):
        if sample.startswith(bom):
            sample = sample[len(bom):]
            break
    return sample.lstrip().startswith(b"<")


def _looks_like_pdf(payload: bytes) -> bool:
    # The PDF header should occur near the beginning, but need not be byte zero.
    return b"%PDF-" in payload[:1024]


def validate_upload(filename: str, payload: bytes,
                    max_bytes: int = MAX_UPLOAD_BYTES) -> UploadEnvelope:
    """Screen the upload boundary before parsing; does not replace AV scanning/sandboxing."""
    if not isinstance(payload, bytes) or not payload:
        raise UploadRejected("The uploaded file is empty or is not a byte sequence.")
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")
    if len(payload) > max_bytes:
        raise UploadRejected(f"File exceeds the {max_bytes} byte upload limit.")

    safe_name = safe_archive_member(filename)
    suffix = "." + safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
    if suffix not in ALLOWED_SUFFIXES:
        raise UploadRejected("Only XML and PDF documents are accepted.")

    if suffix == ".xml" and not _looks_like_xml(payload):
        raise UploadRejected("File extension is XML, but the content does not look like XML.")
    if suffix == ".pdf" and not _looks_like_pdf(payload):
        raise UploadRejected("File extension is PDF, but the PDF header was not found.")

    return UploadEnvelope(
        safe_filename=safe_name,
        suffix=suffix,
        size_bytes=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
        content=payload,
    )
