"""Convert native wall-clock fields to the existing offset-bearing API input."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class TimeInputError(ValueError):
    """A user-correctable picker value, never a provider or registration error."""


def local_event_times(values: dict[str, str]) -> dict[str, str]:
    """Resolve each wall time separately; reject DST gaps and repeated hours."""
    name = values.get("timezone", "").strip()
    try:
        zone = ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise TimeInputError(
            "Choose a valid time zone, such as America/New_York or UTC."
        ) from None
    result = {}
    for field in ("start", "end"):
        try:
            raw = values.get(field + "_local", "")
            wall = datetime.fromisoformat(raw)
            if "T" not in raw or wall.tzinfo is not None:
                raise ValueError
        except ValueError:
            raise TimeInputError(f"Choose a valid {field} date and time.") from None
        try:
            candidates = {
                aware.isoformat()
                for fold in (0, 1)
                if (aware := wall.replace(tzinfo=zone, fold=fold))
                .astimezone(timezone.utc)
                .astimezone(zone)
                .replace(tzinfo=None)
                == wall
            }
        except (OverflowError, ValueError):
            raise TimeInputError(
                f"Choose a {field} date within the supported range."
            ) from None
        if not candidates:
            raise TimeInputError(
                f"The {field} time does not exist in {name} because the clocks change. Choose another time."
            )
        if len(candidates) > 1:
            raise TimeInputError(
                f"The {field} time occurs twice in {name}. Choose ISO times with UTC offsets to specify which occurrence."
            )
        result[field] = candidates.pop()
    return result
