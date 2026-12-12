"""Opt-in live GenerateContent schema check; never connects to the database.

Run from the project root: .venv/bin/python backend/check_gemini_pause.py
"""

import time
from datetime import date

from google import genai
from google.genai import types

from app.config import get_settings
from app.schemas import GeminiPauseExtraction
from app.services.status import today_ist


def main() -> int:
    settings = get_settings()
    started = time.monotonic()
    try:
        with genai.Client(api_key=settings.gemini_api_key, http_options={
            "timeout": 120000, "retry_options": {"attempts": 1},
        }) as client:
            response = client.models.generate_content(
                model=settings.gemini_model,
                contents="I am travelling from December 15 to December 18.",
                config=types.GenerateContentConfig(
                    system_instruction=(
                        f"Today in Asia/Kolkata is {today_ist()}. Extract milk delivery pause/resume "
                        "requests as JSON. Travelling means pausing delivery for the entire inclusive "
                        "date range. Preserve both endpoints. Ask for clarification if uncertain."
                    ),
                    response_mime_type="application/json",
                    response_schema=GeminiPauseExtraction,
                    thinking_config=types.ThinkingConfig(thinking_level="LOW"),
                ),
            )
        result = GeminiPauseExtraction.model_validate_json(response.text or "")
        print("model", settings.gemini_model)
        print("elapsed_seconds", round(time.monotonic() - started, 3))
        print("validated_output", result.model_dump_json())
        assert result.intent == "pause"
        assert result.pause_start_date == date(2026, 12, 15)
        assert result.pause_end_date == date(2026, 12, 18)
        assert result.needs_clarification is False
        print("SUCCESS: STRUCTURED_PAUSE_OK")
        return 0
    except Exception as exc:
        # Never print raw provider errors, credentials, requests or tracebacks.
        print("FAILED", type(exc).__name__, "provider_status",
              getattr(exc, "code", None) or getattr(exc, "status_code", None))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
