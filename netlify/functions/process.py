import base64
import io
import os
import zipfile
import sys
from email import policy
from email.parser import BytesParser
from types import SimpleNamespace

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from remove_watermark import IMAGE_EXTS, process_bytes


MAX_UPLOAD_BYTES = 5 * 1024 * 1024


def _multipart_parts(event):
    headers = event.get("headers") or {}
    content_type = next(
        (value for key, value in headers.items()
         if key.lower() == "content-type"),
        None,
    )
    if not content_type:
        raise ValueError("Missing upload content type.")

    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body)
    else:
        body = body.encode("utf-8")

    message = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("utf-8")
        + b"\r\nMIME-Version: 1.0\r\n\r\n"
        + body
    )

    fields = {}
    for part in message.iter_parts():
        if part.is_multipart():
            continue
        name = part.get_param("name", header="content-disposition")
        payload = part.get_payload(decode=True)
        if name:
            fields[name] = (payload, part.get_filename())
    return fields


def _json(status, message):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": f'{{"error":{__import__("json").dumps(message)}}}',
    }


def handler(event, context):
    try:
        fields = _multipart_parts(event)
        upload = fields.get("zip")
        if not upload:
            return _json(400, "Please choose a ZIP file.")

        zip_bytes, filename = upload
        if len(zip_bytes) > MAX_UPLOAD_BYTES:
            return _json(413, "The ZIP is too large. Netlify uploads are limited to 5 MB.")
        if not zipfile.is_zipfile(io.BytesIO(zip_bytes)):
            return _json(400, "Please upload a valid ZIP file.")

        def field(name, default):
            value = fields.get(name)
            return value[0].decode("utf-8").strip() if value else default

        args = SimpleNamespace(
            width=float(field("width", "25")),
            height=float(field("height", "12")),
            mode=field("mode", "gemini"),
            radius=5,
        )

        source = io.BytesIO(zip_bytes)
        output = io.BytesIO()
        done = failed = 0
        with zipfile.ZipFile(source) as zin, zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                name = info.filename
                if info.is_dir():
                    zout.writestr(info, b"")
                    continue
                if name.startswith("__MACOSX/") or os.path.basename(name).startswith("._"):
                    continue

                data = zin.read(info)
                ext = os.path.splitext(name)[1].lower()
                if ext in IMAGE_EXTS:
                    try:
                        data = process_bytes(data, ext, args)
                        done += 1
                    except Exception:
                        failed += 1
                zout.writestr(name, data)

        result = base64.b64encode(output.getvalue()).decode("ascii")
        return {
            "statusCode": 200,
            "headers": {
                "Content-Type": "application/zip",
                "Content-Disposition": 'attachment; filename="cleaned.zip"',
                "X-Summary": f"{done} images cleaned, {failed} failed.",
            },
            "body": result,
            "isBase64Encoded": True,
        }
    except (ValueError, zipfile.BadZipFile) as exc:
        return _json(400, str(exc))
    except Exception:
        return _json(500, "Unable to process this ZIP file.")
