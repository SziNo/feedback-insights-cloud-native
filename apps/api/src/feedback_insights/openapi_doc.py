"""Writes the API's OpenAPI document to `apps/api/openapi.json`.

The frontend generates its TypeScript types from that file (`npm run gen:api`),
so the two sides cannot drift apart silently: a test fails when the committed
file no longer matches the code, and the frontend CI fails when the types no
longer match the file.

    uv run python -m feedback_insights.openapi_doc        # rewrite the file
"""

import json
import sys
from pathlib import Path
from typing import Any

from pydantic import SecretStr

from feedback_insights.app import create_app
from feedback_insights.settings import Settings

SNAPSHOT = Path(__file__).resolve().parents[2] / "openapi.json"


def openapi_document() -> dict[str, Any]:
    # The document depends only on the routes, never on the configuration:
    # placeholder values, and no database is touched (the engine is made only
    # when the app starts serving).
    settings = Settings(
        db_host="openapi.invalid",
        db_name="unused",
        db_user="unused",
        db_password=SecretStr("unused"),
    )
    return create_app(settings).openapi()


def render() -> str:
    # Indented and with a final newline, so a change reads as a normal diff.
    return json.dumps(openapi_document(), indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    SNAPSHOT.write_text(render(), encoding="utf-8")
    print(f"wrote {SNAPSHOT}", file=sys.stderr)


if __name__ == "__main__":
    main()
