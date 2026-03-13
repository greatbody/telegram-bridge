# Telegram Notification Bridge

Small Python REST API that runs locally and lets other scripts send Telegram notifications over HTTP.

## Global venv setup

Create one shared virtual environment outside the project directory:

```bash
python3 -m venv "$HOME/.venvs/telegram-bot"
source "$HOME/.venvs/telegram-bot/bin/activate"
python --version
```

This project uses only Python standard library modules, so there are no packages to install.

## Configure `.env`

Create a local `.env` file:

```dotenv
TELEGRAM_BOT_TOKEN=123456:your_bot_token
TELEGRAM_CHAT_ID=123456789
```

The script loads `.env` automatically by default. Shell environment variables still override values from `.env`.

You can also still export values directly:

```bash
export TELEGRAM_BOT_TOKEN="123456:your_bot_token"
export TELEGRAM_CHAT_ID="123456789"
```

If your file is somewhere else, use `--env-file path/to/file`.

## Run the local REST API

Start the API server:

```bash
source "$HOME/.venvs/telegram-bot/bin/activate"
python api.py
```

By default it listens on `127.0.0.1:8787`.

Health check:

```bash
curl http://127.0.0.1:8787/health
```

Fetch the OpenAPI spec:

```bash
curl http://127.0.0.1:8787/openapi.json
```

Send a notification:

```bash
curl -X POST http://127.0.0.1:8787/send \
  -H 'Content-Type: application/json' \
  -d '{"message":"Build finished successfully"}'
```

Override the default chat id per request:

```bash
curl -X POST http://127.0.0.1:8787/send \
  -H 'Content-Type: application/json' \
  -d '{"chat_id":"123456789","message":"Hello","parse_mode":"HTML"}'
```

Optional API flags:

```bash
python api.py --host 0.0.0.0 --port 8787 --env-file .env
```

## Run as a background service on macOS

Install and start it with `launchd`:

```bash
make service-start
```

Useful service commands:

```bash
make service-status
make service-restart
make service-stop
```

The launch agent file is `com.greatbody.telegram-bridge.api.plist` and logs go to:

- `~/Library/Logs/telegram-bridge-api.log`
- `~/Library/Logs/telegram-bridge-api.err.log`

## API request body

`POST /send` accepts a JSON object with:

- `message` required, non-empty string
- `chat_id` optional if `TELEGRAM_CHAT_ID` is configured
- `parse_mode` optional: `Markdown`, `MarkdownV2`, or `HTML`
- `disable_preview` optional boolean

`POST /send-file` sends a file to Telegram. The API automatically selects the best Telegram method (`sendPhoto`, `sendAudio`, `sendVideo`, or `sendDocument`) based on the file's MIME type.

**Option 1: JSON with local file path**

```bash
curl -X POST http://127.0.0.1:8787/send-file \
  -H 'Content-Type: application/json' \
  -d '{"file_path":"/tmp/report.pdf","caption":"Monthly report"}'
```

JSON fields:

- `file_path` required, path to a local file on the server
- `filename` optional, override the filename sent to Telegram
- `chat_id` optional if `TELEGRAM_CHAT_ID` is configured
- `caption` optional string
- `parse_mode` optional: `Markdown`, `MarkdownV2`, or `HTML` (applies to caption)

**Option 2: multipart/form-data upload**

```bash
curl -X POST http://127.0.0.1:8787/send-file \
  -F file=@/tmp/screenshot.png \
  -F caption='Build screenshot'
```

Form fields:

- `file` required, the file to upload
- `chat_id` optional if `TELEGRAM_CHAT_ID` is configured
- `caption` optional string
- `parse_mode` optional: `Markdown`, `MarkdownV2`, or `HTML` (applies to caption)

## GET endpoints

- `GET /health` returns service status
- `GET /openapi.json` returns the OpenAPI document

## Notes

- `TELEGRAM_BOT_TOKEN` is required.
- `TELEGRAM_CHAT_ID` is optional for the API if each request provides `chat_id`.
- The API is meant for local automation on your Mac; other scripts can call it over HTTP.
- Keep your real bot token out of version control.

## Files

- `telegram_client.py` holds shared Telegram and `.env` logic.
- `api.py` exposes `GET /health`, `POST /send`, and `POST /send-file`.
