#!/usr/bin/env python3

import argparse
import json
import os
import sys
from pathlib import Path
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from telegram_client import get_required_env, load_dotenv, send_file, send_message


ALLOWED_PARSE_MODES = {"Markdown", "MarkdownV2", "HTML"}
OPENAPI_PATH = Path(__file__).with_name("openapi.json")


class NotificationAPIHandler(BaseHTTPRequestHandler):
    server_version = "TelegramNotificationAPI/1.0"

    def get_default_chat_id(self) -> str:
        return str(getattr(self.server, "default_chat_id", ""))

    def get_telegram_token(self) -> str:
        return str(getattr(self.server, "telegram_token", ""))

    def do_GET(self) -> None:
        if self.path == "/health":
            self.respond_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "service": "telegram-notification-api",
                },
            )
            return

        if self.path == "/openapi.json":
            self.respond_openapi()
            return

        self.respond_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

    def do_POST(self) -> None:
        if self.path == "/send":
            self._handle_send()
            return
        if self.path == "/send-file":
            self._handle_send_file()
            return
        self.respond_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

    # ------------------------------------------------------------------
    # POST /send
    # ------------------------------------------------------------------
    def _handle_send(self) -> None:
        try:
            payload = self.read_json_body()
            message = payload.get("message")
            if not isinstance(message, str) or not message.strip():
                raise ValueError("'message' must be a non-empty string")

            chat_id = payload.get("chat_id", self.get_default_chat_id())
            if not isinstance(chat_id, str):
                chat_id = str(chat_id).strip()
            else:
                chat_id = chat_id.strip()

            if not chat_id:
                raise ValueError(
                    "'chat_id' is required when TELEGRAM_CHAT_ID is not configured"
                )

            parse_mode = payload.get("parse_mode")
            if parse_mode is not None:
                if (
                    not isinstance(parse_mode, str)
                    or parse_mode not in ALLOWED_PARSE_MODES
                ):
                    allowed = ", ".join(sorted(ALLOWED_PARSE_MODES))
                    raise ValueError(f"'parse_mode' must be one of: {allowed}")

            disable_preview = payload.get("disable_preview", False)
            if not isinstance(disable_preview, bool):
                raise ValueError("'disable_preview' must be a boolean")

            result = send_message(
                token=self.get_telegram_token(),
                chat_id=chat_id,
                message=message.strip(),
                parse_mode=parse_mode,
                disable_preview=disable_preview,
            )
        except ValueError as exc:
            self.respond_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            return
        except RuntimeError as exc:
            self.respond_json(HTTPStatus.BAD_GATEWAY, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:
            self.respond_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"ok": False, "error": f"Unexpected error: {exc}"},
            )
            return

        response = result.get("result", {})
        self.respond_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "message_id": response.get("message_id"),
                "chat_id": str(response.get("chat", {}).get("id", chat_id)),
                "telegram": response,
            },
        )

    # ------------------------------------------------------------------
    # POST /send-file
    # ------------------------------------------------------------------
    def _handle_send_file(self) -> None:
        try:
            content_type = self.headers.get("Content-Type", "")
            if content_type.startswith("multipart/form-data"):
                file_data, filename, params = self._parse_multipart()
            elif "json" in content_type:
                params = self.read_json_body()
                file_path = params.get("file_path")
                if not isinstance(file_path, str) or not file_path.strip():
                    raise ValueError("'file_path' must be a non-empty string")
                file_path = file_path.strip()
                path = Path(file_path)
                if not path.is_file():
                    raise ValueError(f"File not found: {file_path}")
                file_data = path.read_bytes()
                filename = params.get("filename", path.name)
            else:
                raise ValueError(
                    "Content-Type must be multipart/form-data or application/json"
                )

            chat_id = str(params.get("chat_id", self.get_default_chat_id())).strip()
            if not chat_id:
                raise ValueError(
                    "'chat_id' is required when TELEGRAM_CHAT_ID is not configured"
                )

            caption = params.get("caption")
            if caption is not None and not isinstance(caption, str):
                raise ValueError("'caption' must be a string")

            parse_mode = params.get("parse_mode")
            if parse_mode is not None:
                if (
                    not isinstance(parse_mode, str)
                    or parse_mode not in ALLOWED_PARSE_MODES
                ):
                    allowed = ", ".join(sorted(ALLOWED_PARSE_MODES))
                    raise ValueError(f"'parse_mode' must be one of: {allowed}")

            result = send_file(
                token=self.get_telegram_token(),
                chat_id=chat_id,
                file_data=file_data,
                filename=filename,
                caption=caption,
                parse_mode=parse_mode,
            )
        except ValueError as exc:
            self.respond_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            return
        except RuntimeError as exc:
            self.respond_json(HTTPStatus.BAD_GATEWAY, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:
            self.respond_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"ok": False, "error": f"Unexpected error: {exc}"},
            )
            return

        response = result.get("result", {})
        self.respond_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "message_id": response.get("message_id"),
                "chat_id": str(response.get("chat", {}).get("id", chat_id)),
                "telegram": response,
            },
        )

    def _parse_multipart(self) -> tuple[bytes, str, dict]:
        """Parse multipart/form-data request. Returns (file_data, filename, params)."""
        content_type = self.headers["Content-Type"]
        content_length = self.headers.get("Content-Length", "")
        try:
            body_size = int(content_length)
        except ValueError as exc:
            raise ValueError("Missing or invalid Content-Length header") from exc

        # Extract boundary from Content-Type header
        boundary: str = ""
        for part in content_type.split(";"):
            part = part.strip()
            if part.startswith("boundary="):
                boundary = part[len("boundary=") :].strip().strip('"')
                break
        if not boundary:
            raise ValueError("Missing boundary in Content-Type header")

        raw_body = self.rfile.read(body_size)
        delimiter = f"--{boundary}".encode()
        end_delimiter = f"--{boundary}--".encode()

        file_data: bytes | None = None
        filename: str = ""
        params: dict = {}

        # Split body into parts by boundary
        parts = raw_body.split(delimiter)
        for part in parts:
            # Skip preamble, epilogue, and end boundary
            stripped = part.strip(b"\r\n")
            if not stripped or stripped == b"--":
                continue

            # Split headers from body at first double CRLF
            header_end = part.find(b"\r\n\r\n")
            if header_end == -1:
                continue
            header_block = part[:header_end].decode("utf-8", errors="replace")
            body = part[header_end + 4 :]
            # Remove trailing \r\n
            if body.endswith(b"\r\n"):
                body = body[:-2]

            # Parse Content-Disposition header
            name: str = ""
            part_filename: str = ""
            for header_line in header_block.split("\r\n"):
                header_line = header_line.strip()
                if header_line.lower().startswith("content-disposition:"):
                    for attr in header_line.split(";"):
                        attr = attr.strip()
                        if attr.startswith("name="):
                            name = attr[5:].strip('"').strip("'")
                        elif attr.startswith("filename="):
                            part_filename = attr[9:].strip('"').strip("'")

            if not name:
                continue

            if part_filename:
                file_data = body
                filename = part_filename
            else:
                params[name] = body.decode("utf-8", errors="replace")

        if file_data is None:
            raise ValueError("No file found in multipart form data")
        if not filename:
            raise ValueError("Uploaded file has no filename")

        return file_data, filename, params

    def read_json_body(self) -> dict:
        content_length = self.headers.get("Content-Length", "")
        try:
            body_size = int(content_length)
        except ValueError as exc:
            raise ValueError("Missing or invalid Content-Length header") from exc

        raw_body = self.rfile.read(body_size)
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except UnicodeDecodeError as exc:
            raise ValueError("Request body must be valid UTF-8") from exc
        except json.JSONDecodeError as exc:
            raise ValueError("Request body must be valid JSON") from exc

        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object")

        return payload

    def respond_json(self, status: HTTPStatus, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def respond_openapi(self) -> None:
        try:
            body = OPENAPI_PATH.read_bytes()
        except FileNotFoundError:
            self.respond_json(
                HTTPStatus.NOT_FOUND,
                {"ok": False, "error": "openapi.json not found"},
            )
            return

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        sys.stderr.write(
            "%s - - [%s] %s\n"
            % (self.address_string(), self.log_date_time_string(), format % args)
        )


class NotificationAPIServer(ThreadingHTTPServer):
    def __init__(
        self,
        server_address: tuple[str, int],
        telegram_token: str,
        default_chat_id: str,
    ) -> None:
        super().__init__(server_address, NotificationAPIHandler)
        self.telegram_token = telegram_token
        self.default_chat_id = default_chat_id


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a local REST API for sending Telegram notifications."
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host interface to bind to.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8787,
        help="Port to listen on.",
    )
    parser.add_argument(
        "--env-file",
        default=".env",
        help="Path to .env file to load before reading environment variables.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    load_dotenv(args.env_file)

    try:
        telegram_token = get_required_env("TELEGRAM_BOT_TOKEN")
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    default_chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    server = NotificationAPIServer(
        (args.host, args.port),
        telegram_token=telegram_token,
        default_chat_id=default_chat_id,
    )
    print(f"Telegram notification API listening on http://{args.host}:{args.port}")
    print(
        "POST /send to send a message, POST /send-file to send a file, GET /health to check status."
    )

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped API server.")
    finally:
        server.server_close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
