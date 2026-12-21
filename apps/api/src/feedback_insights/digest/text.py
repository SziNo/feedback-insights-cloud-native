"""The digest's sentences, written from its numbers by templates.

No model writes them (the brief planned an AI digest; it is postponed, see the
notes, A7). Every sentence states a number from `data`, so the text can be
checked against the numbers, and the same numbers always give the same text.
"""

from datetime import date
from typing import Any

# A topic is worth a sentence only with enough items, in the week or on average
# before it: "up 300% (4 vs 1)" is noise, not a trend.
MIN_TOPIC_ITEMS = 10
# And only when it moved at least this much against its average.
MIN_CHANGE_PCT = 20.0
# At most this many moving topics, the largest changes first.
MAX_MOVERS = 3
# Under this share of tagged items, the week is not finished.
MIN_TAGGED_SHARE = 0.9


def _n(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _pct(share: float) -> str:
    return f"{round(share * 100)}%"


def _avg(value: float) -> str:
    # 12.0 -> "12", 12.5 -> "12.5"
    return f"{value:g}"


def _movers(topics: list[dict[str, Any]]) -> list[dict[str, Any]]:
    moving = [
        t
        for t in topics
        if t["changePct"] is not None
        and max(t["count"], t["baselineAverage"] or 0) >= MIN_TOPIC_ITEMS
        and abs(t["changePct"]) >= MIN_CHANGE_PCT
    ]
    moving.sort(key=lambda t: (-abs(t["changePct"]), t["code"]))
    return moving[:MAX_MOVERS]


def write_text(data: dict[str, Any]) -> str:
    week = date.fromisoformat(data["weekStart"])
    lines = [
        f"Week of {week.day} {week:%b %Y}: {_n(data['items'], 'feedback item')},"
        f" {data['tagged']} tagged."
    ]
    if data["items"] == 0:
        return lines[0]
    if data["taggedShare"] is not None and data["taggedShare"] < MIN_TAGGED_SHARE:
        lines.append(
            f"Only {_pct(data['taggedShare'])} of this week's items are tagged yet;"
            " the numbers may still change."
        )
    if data["tagged"] == 0:
        return "\n".join(lines)
    compare = data["baselineWeeks"] > 0
    if not compare:
        lines.append("There are no earlier weeks to compare with.")

    negative = data["sentiment"]["negative"]
    positive = data["sentiment"]["positive"]
    sentence = f"Sentiment: {_pct(negative['share'])} negative, {_pct(positive['share'])} positive"
    if compare and negative["changePoints"] is not None:
        points = negative["changePoints"]
        direction = "up" if points > 0 else "down"
        sentence += (
            f"; negative {direction} {abs(points):g} points on the"
            f" {data['baselineWeeks']}-week average ({_pct(negative['baselineShare'])})"
            if points
            else f"; negative the same as the {data['baselineWeeks']}-week average"
        )
    lines.append(sentence + ".")

    if compare:
        movers = _movers(data["topics"])
        for t in movers:
            direction = "up" if t["changePct"] > 0 else "down"
            lines.append(
                f"{t['label']} {direction} {abs(t['changePct']):g}%:"
                f" {_n(t['count'], 'item')} against an average of {_avg(t['baselineAverage'])}"
                f" ({_pct(t['negativeShare'] or 0)} of them negative)."
            )
        if not movers:
            lines.append(f"No larger topic moved by {MIN_CHANGE_PCT:g}% or more.")

    top = [t for t in data["topics"] if t["count"] > 0][:3]
    if top:
        lines.append(
            "Most mentioned: " + ", ".join(f"{t['label']} ({t['count']})" for t in top) + "."
        )

    high = data["highUrgency"]
    sentence = _n(high["count"], "high-urgency item")
    if compare and high["baselineAverage"] is not None:
        sentence += f" (average {_avg(high['baselineAverage'])})"
    lines.append(sentence + ".")

    if data["mismatch"]:
        lines.append(f"{_n(data['mismatch'], 'item')} where the stars and the text disagree.")
    if data["corrections"]:
        lines.append(f"{_n(data['corrections'], 'tag')} corrected by people this week.")
    return "\n".join(lines)
