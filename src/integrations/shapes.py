"""Shape-based classification of raw structured-signal payloads.

Fixture files and synthetic events carry vendor payloads with no out-of-band
vendor label (the live webhook route identifies the vendor by signature header
instead). This is the single definition of how such a payload's vendor is
recognised; every path that partitions or dispatches raw payloads calls it.

Pure: no I/O.
"""

from __future__ import annotations

from src.domain.signal import SourceType


def _is_granola_note(payload: dict) -> bool:
    note_id = payload.get("id")
    return isinstance(note_id, str) and note_id.startswith("not_")


def _is_pylon_ticket(payload: dict) -> bool:
    data = payload.get("data")
    return isinstance(data, dict) and isinstance(data.get("type"), str)


def _is_plain_ticket(payload: dict) -> bool:
    return (
        isinstance(payload.get("type"), str)
        and "workspaceId" in payload
        and "from_email" not in payload
        and "event_name" not in payload
    )


_MATCHERS = (
    (SourceType.GRANOLA_NOTE, _is_granola_note),
    (SourceType.PYLON_TICKET, _is_pylon_ticket),
    (SourceType.PLAIN_TICKET, _is_plain_ticket),
)


def classify_structured_payload(payload: dict) -> SourceType | None:
    """Return the structured source a payload belongs to, or None if it matches none.

    Raises ValueError when a payload matches more than one shape, so a new vendor
    whose envelope overlaps an existing one fails loudly instead of misrouting.
    """
    matches = [source for source, matches_shape in _MATCHERS if matches_shape(payload)]
    if len(matches) > 1:
        raise ValueError(
            f"Ambiguous structured payload: matches {', '.join(m.value for m in matches)}"
        )
    return matches[0] if matches else None
