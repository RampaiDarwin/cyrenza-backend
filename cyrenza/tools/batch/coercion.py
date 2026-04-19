"""Tier A3 #13 — schema-driven value coercion for batch extractions.

The extraction LLM returns values as-spoken: ``"Jan 5, 2024"``,
``"$1,234.56"``, ``"(45,000)"``. Downstream consumers need normalised
shapes:

* ``date`` → ISO8601 ``YYYY-MM-DD`` string.
* ``currency`` → :class:`decimal.Decimal` with ``(...)`` for negatives.
* ``number`` → ``float`` tolerating commas, ``%``, and ``M``/``B``/
  ``million``/``billion`` suffixes.
* ``boolean`` → ``bool`` (y/n, true/false, 1/0).
* ``string`` / ``list`` / everything else → pass-through.

On a coercion failure we keep the raw value and report the field in
``DocumentResult.extracted_data['_coercion_failures']`` so the
reviewer can spot it. Failures never raise — the extractor already
has enough failure surfaces.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

# Quarter hints are emitted by finance docs ("Q1 2024"). Map each
# quarter to its first day so a date column in the XLSX stays sortable.
_QUARTER_RE = re.compile(
    r"^q([1-4])[\s_-]+(\d{4})$", re.IGNORECASE,
)

# Bag of date formats we accept. Ordered cheapest → richest; the
# parser stops at the first match. Anything we can't parse keeps the
# raw string.
_DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%m/%d/%Y",
    "%d/%m/%Y",
    "%B %d, %Y",      # January 5, 2024
    "%B %d %Y",       # January 5 2024
    "%b %d, %Y",      # Jan 5, 2024
    "%b %d %Y",       # Jan 5 2024
    "%d %B %Y",       # 5 January 2024
    "%d %b %Y",       # 5 Jan 2024
    "%Y-%m-%dT%H:%M:%S",  # ISO with time — we truncate.
    "%Y-%m-%dT%H:%M:%SZ",
)

# Suffixes for number coercion. Lowercase keys; values are multipliers.
_NUMBER_SUFFIXES: dict[str, float] = {
    "k": 1_000.0,
    "m": 1_000_000.0,
    "mm": 1_000_000.0,
    "million": 1_000_000.0,
    "bn": 1_000_000_000.0,
    "b": 1_000_000_000.0,
    "billion": 1_000_000_000.0,
    "t": 1_000_000_000_000.0,
    "trillion": 1_000_000_000_000.0,
}


def coerce_date(value: Any) -> str | None:
    """Return an ISO8601 date string, or None when coercion failed."""
    if value is None:
        return None
    if isinstance(value, (date, datetime)):
        return value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
    s = str(value).strip()
    if not s:
        return None
    # Q1 2024 → 2024-01-01
    q = _QUARTER_RE.match(s)
    if q:
        quarter = int(q.group(1))
        year = int(q.group(2))
        month = {1: 1, 2: 4, 3: 7, 4: 10}[quarter]
        return f"{year:04d}-{month:02d}-01"
    for fmt in _DATE_FORMATS:
        try:
            parsed = datetime.strptime(s, fmt)
            return parsed.date().isoformat()
        # rationale: strptime raises ValueError on mismatch — expected
        except ValueError:
            continue
    # Last-ditch: let Python's fromisoformat try (handles offsets).
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date().isoformat()
    # rationale: fromisoformat ValueError on mismatch — expected
    except ValueError:
        return None


_CURRENCY_STRIP = re.compile(r"[$£€¥,\s]")


def coerce_currency(value: Any) -> Decimal | None:
    """Parse a currency-shaped value into :class:`Decimal`. Handles
    leading symbol, thousands separators, parentheses-for-negative,
    and trailing ``M``/``B`` suffixes."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None
    s = str(value).strip()
    if not s:
        return None
    # Parenthesised negative: "(1,234.56)" → "-1234.56"
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative = True
        s = s[1:-1]
    # Strip symbols + separators
    stripped = _CURRENCY_STRIP.sub("", s)
    # Handle suffix (case-insensitive)
    multiplier = 1.0
    lower = stripped.lower()
    for suffix, mult in sorted(
        _NUMBER_SUFFIXES.items(), key=lambda kv: -len(kv[0])
    ):
        if lower.endswith(suffix):
            multiplier = mult
            stripped = stripped[: -len(suffix)]
            break
    try:
        base = Decimal(stripped)
    # rationale: InvalidOperation on non-numeric input — expected
    except (InvalidOperation, ValueError):
        return None
    if multiplier != 1.0:
        base = base * Decimal(str(multiplier))
    if negative:
        base = -base
    return base


_NUMBER_STRIP = re.compile(r"[,%\s]")


def coerce_number(value: Any) -> float | None:
    """Tolerant float coercion — strips commas/percent/spaces, honors
    ``M``/``B``/``million``/``billion`` suffixes. Returns None on
    failure."""
    if value is None:
        return None
    if isinstance(value, bool):
        # Caller should have used coerce_boolean.
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s:
        return None
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative = True
        s = s[1:-1]
    stripped = _NUMBER_STRIP.sub("", s).replace("$", "")
    multiplier = 1.0
    lower = stripped.lower()
    for suffix, mult in sorted(
        _NUMBER_SUFFIXES.items(), key=lambda kv: -len(kv[0])
    ):
        if lower.endswith(suffix):
            multiplier = mult
            stripped = stripped[: -len(suffix)]
            break
    try:
        base = float(stripped)
    # rationale: ValueError on non-numeric — expected
    except ValueError:
        return None
    result = base * multiplier
    return -result if negative else result


_TRUE_TOKENS = frozenset({"true", "t", "yes", "y", "1"})
_FALSE_TOKENS = frozenset({"false", "f", "no", "n", "0"})


def coerce_boolean(value: Any) -> bool | None:
    """Return True/False/None. Accepts bools, 0/1 numerics, common
    English affirmatives / negatives."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if value == 0:
            return False
        if value == 1:
            return True
        return None
    s = str(value).strip().lower()
    if s in _TRUE_TOKENS:
        return True
    if s in _FALSE_TOKENS:
        return False
    return None


# Dispatch table — keeps ``coerce_value`` a single lookup.
_COERCERS = {
    "date": coerce_date,
    "currency": coerce_currency,
    "number": coerce_number,
    "boolean": coerce_boolean,
}


def coerce_value(value: Any, schema_type: str) -> tuple[Any, bool]:
    """Coerce ``value`` according to ``schema_type``. Returns
    ``(result, ok)``:

    * ``result`` = the coerced value when ``ok=True``, else the raw
      value unchanged.
    * ``ok=False`` signals the caller should record the field in
      ``_coercion_failures``. Passes-through types (``string``,
      ``list``) always report ``ok=True``.
    """
    if value is None:
        return (None, True)
    coercer = _COERCERS.get((schema_type or "").lower())
    if coercer is None:
        # Unknown / pass-through type.
        return (value, True)
    coerced = coercer(value)
    if coerced is None and value is not None:
        # Coercer rejected — keep raw.
        return (value, False)
    return (coerced, True)


def coerce_extracted_fields(
    extracted: dict[str, Any], schema: dict[str, str],
) -> tuple[dict[str, Any], list[str]]:
    """Apply coercion to every field in ``extracted`` that has a
    schema type. Returns ``(coerced_dict, failed_field_names)``.

    Extras not in the schema pass through untouched.
    """
    out: dict[str, Any] = {}
    failures: list[str] = []
    for key, raw in extracted.items():
        if key in schema:
            coerced, ok = coerce_value(raw, schema[key])
            out[key] = coerced
            if not ok:
                failures.append(key)
        else:
            out[key] = raw
    return out, failures


__all__ = [
    "coerce_boolean",
    "coerce_currency",
    "coerce_date",
    "coerce_extracted_fields",
    "coerce_number",
    "coerce_value",
]
