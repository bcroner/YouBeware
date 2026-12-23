"""Uploads: check what a file really is, and stream it back with byte ranges (Safari needs them for video)."""

import hashlib
import re

from django.conf import settings
from django.http import FileResponse, HttpResponse, StreamingHttpResponse
from rest_framework.exceptions import ValidationError

CHUNK = 256 * 1024
EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "video/mp4": "mp4", "video/webm": "webm"}


def sniff(head):
    """Decide by content. The name and type a browser sends prove nothing."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:8] == b"ftyp":
        return "video/mp4"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "video/webm"
    return None


def inspect(upload):
    if upload.size > settings.MAX_UPLOAD_BYTES:
        raise ValidationError({"file": f"Files can be up to {settings.MAX_UPLOAD_BYTES // 1024 // 1024} MB."})
    kind = sniff(upload.read(16))
    if kind is None:
        raise ValidationError({"file": "Upload a JPEG, PNG or WebP picture, or an MP4 or WebM video."})
    upload.seek(0)
    digest = hashlib.sha256()
    for chunk in upload.chunks():
        digest.update(chunk)
    upload.seek(0)
    return kind, digest.hexdigest()


def _read(handle, start, length):
    with handle:
        handle.seek(start)
        while length > 0 and (data := handle.read(min(CHUNK, length))):
            length -= len(data)
            yield data


def serve(request, media):
    size = media.file.size
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", request.headers.get("Range", "").strip())
    if match and any(match.groups()):
        first, last = match.groups()
        if first:
            start, end = int(first), min(int(last) if last else size - 1, size - 1)
        else:
            start, end = max(size - int(last), 0), size - 1
        if start > end:
            return HttpResponse(status=416, headers={"Content-Range": f"bytes */{size}"})
        response = StreamingHttpResponse(
            _read(media.file.open("rb"), start, end - start + 1), status=206, content_type=media.content_type
        )
        response["Content-Range"] = f"bytes {start}-{end}/{size}"
        response["Content-Length"] = end - start + 1
    else:
        response = FileResponse(media.file.open("rb"), content_type=media.content_type)
    response["Accept-Ranges"] = "bytes"
    response["Cache-Control"] = "private, max-age=3600"
    return response
