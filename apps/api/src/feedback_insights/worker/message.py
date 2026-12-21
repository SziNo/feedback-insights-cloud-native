"""The body of a queue message: one feedback item's database id.

One item per message, so a failed item fails alone: its message is simply not
deleted and comes back, while the nine others of the same batch are done. The
worker still tags up to ten at once, because it receives up to ten messages.
"""

import json


def encode(feedback_id: int) -> str:
    return json.dumps({"feedbackId": feedback_id})


def decode(body: str) -> int | None:
    """The item id, or None for a body that is not ours."""
    try:
        data = json.loads(body)
    except ValueError:
        return None
    value = data.get("feedbackId") if isinstance(data, dict) else None
    # bool is an int in Python; {"feedbackId": true} is not an id.
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None
