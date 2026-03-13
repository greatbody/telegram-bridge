import json
import mimetypes
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid


def load_dotenv(path: str) -> None:
    if not path or not os.path.exists(path):
        return

    with open(path, "r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue

            if line.startswith("export "):
                line = line[7:].strip()

            if "=" not in line:
                continue

            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if not key or key in os.environ:
                continue

            if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
                value = value[1:-1]

            os.environ[key] = value


def get_required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def call_telegram_api(token: str, method: str, payload: dict) -> dict:
    data = urllib.parse.urlencode(payload).encode("utf-8")
    url = f"https://api.telegram.org/bot{token}/{method}"
    request = urllib.request.Request(url, data=data, method="POST")

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw_body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Telegram API HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error: {exc.reason}") from exc

    try:
        result = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON response: {raw_body}") from exc

    if not result.get("ok"):
        description = result.get("description", "Unknown Telegram API error")
        raise RuntimeError(f"Telegram API error: {description}")

    return result


def send_message(
    token: str,
    chat_id: str,
    message: str,
    parse_mode: str | None,
    disable_preview: bool,
) -> dict:
    payload = {
        "chat_id": chat_id,
        "text": message,
        "disable_web_page_preview": disable_preview,
    }
    if parse_mode:
        payload["parse_mode"] = parse_mode

    return call_telegram_api(token, "sendMessage", payload)


# ---------------------------------------------------------------------------
# File sending
# ---------------------------------------------------------------------------

MIME_TO_TELEGRAM_METHOD: dict[str, tuple[str, str]] = {
    "image": ("sendPhoto", "photo"),
    "audio": ("sendAudio", "audio"),
    "video": ("sendVideo", "video"),
}


def detect_telegram_method(filename: str) -> tuple[str, str]:
    """Return (telegram_method, field_name) based on the file's MIME type."""
    mime_type, _ = mimetypes.guess_type(filename)
    if mime_type:
        major = mime_type.split("/", 1)[0]
        if major in MIME_TO_TELEGRAM_METHOD:
            return MIME_TO_TELEGRAM_METHOD[major]
    return ("sendDocument", "document")


def _build_multipart_body(
    fields: dict[str, str],
    file_field: str,
    filename: str,
    file_data: bytes,
    content_type: str,
) -> tuple[bytes, str]:
    """Build a multipart/form-data body using only the standard library."""
    boundary = uuid.uuid4().hex
    lines: list[bytes] = []

    for key, value in fields.items():
        lines.append(f"--{boundary}".encode())
        lines.append(f'Content-Disposition: form-data; name="{key}"'.encode())
        lines.append(b"")
        lines.append(value.encode("utf-8"))

    lines.append(f"--{boundary}".encode())
    lines.append(
        f'Content-Disposition: form-data; name="{file_field}"; '
        f'filename="{filename}"'.encode()
    )
    lines.append(f"Content-Type: {content_type}".encode())
    lines.append(b"")
    lines.append(file_data)

    lines.append(f"--{boundary}--".encode())

    body = b"\r\n".join(lines)
    return body, f"multipart/form-data; boundary={boundary}"


def call_telegram_api_multipart(
    token: str,
    method: str,
    fields: dict[str, str],
    file_field: str,
    filename: str,
    file_data: bytes,
    content_type: str,
) -> dict:
    """POST to the Telegram Bot API using multipart/form-data encoding."""
    body, multipart_ct = _build_multipart_body(
        fields,
        file_field,
        filename,
        file_data,
        content_type,
    )
    url = f"https://api.telegram.org/bot{token}/{method}"
    request = urllib.request.Request(url, data=body, method="POST")
    request.add_header("Content-Type", multipart_ct)

    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            raw_body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Telegram API HTTP {exc.code}: {err_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error: {exc.reason}") from exc

    try:
        result = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON response: {raw_body}") from exc

    if not result.get("ok"):
        description = result.get("description", "Unknown Telegram API error")
        raise RuntimeError(f"Telegram API error: {description}")

    return result


def send_file(
    token: str,
    chat_id: str,
    file_data: bytes,
    filename: str,
    caption: str | None = None,
    parse_mode: str | None = None,
) -> dict:
    """Send a file to a Telegram chat, auto-detecting the best method."""
    method, field_name = detect_telegram_method(filename)

    mime_type, _ = mimetypes.guess_type(filename)
    content_type = mime_type or "application/octet-stream"

    fields: dict[str, str] = {"chat_id": chat_id}
    if caption:
        fields["caption"] = caption
    if parse_mode:
        fields["parse_mode"] = parse_mode

    return call_telegram_api_multipart(
        token=token,
        method=method,
        fields=fields,
        file_field=field_name,
        filename=filename,
        file_data=file_data,
        content_type=content_type,
    )
