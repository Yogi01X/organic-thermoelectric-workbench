"""Defensive parsing for values copied from literature workbooks.

The parser preserves uncertainty and qualifier semantics instead of reducing a
cell to the first number it happens to contain.  It never raises: failed
values remain visible for review.
"""
from __future__ import annotations

import re


_SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
_NUM = r"[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?"
_EMPTY = {"", "-", "--", "na", "n/a", "n.a.", "nan", "none", "nd"}


def _clean(text: object) -> str:
    value = str(text).strip().translate(_SUPERSCRIPT)
    for old, new in (("−", "-"), ("×", "x"), ("∙", "*")):
        value = value.replace(old, new)
    return re.sub(r"\s+", " ", value)


def _num(text: str) -> tuple[float | None, bool]:
    """Return a number and whether a decimal comma was used."""
    value = text.strip().translate(_SUPERSCRIPT).replace("−", "-")
    if re.fullmatch(r"[-+]?\d{1,3}(,\d{3})+", value):
        return float(value.replace(",", "")), False
    if re.fullmatch(r"[-+]?\d+,\d+", value):
        return float(value.replace(",", ".")), True
    try:
        return float(value), False
    except ValueError:
        return None, False


def parse(raw: object) -> dict:
    """Parse one raw cell into a traceable numeric representation."""
    result = {
        "value": None,
        "low": None,
        "high": None,
        "uncertainty": None,
        "kind": "failed",
        "flags": [],
        "cleaned": "",
    }
    if raw is None:
        result["kind"] = "empty"
        return result
    text = _clean(raw)
    result["cleaned"] = text
    if text.lower() in _EMPTY:
        result["kind"] = "empty"
        return result

    # 12.7 ± 3.3, including decimal commas.
    match = re.match(rf"^({_NUM})\s*±\s*({_NUM})\s*(.*)$", text)
    if match:
        value, decimal_comma = _num(match.group(1))
        uncertainty, _ = _num(match.group(2))
        if value is not None:
            result.update(value=value, uncertainty=abs(uncertainty) if uncertainty is not None else None, kind="exact")
            if decimal_comma:
                result["flags"].append("decimal_comma")
            if match.group(3).strip():
                result["flags"].append("trailing_text")
            return result

    # 9.13 x 10-4, 9.13 x 10^(-4), 9.13*10**-4.
    match = re.match(rf"^({_NUM})\s*[x\*]\s*10\s*(?:\^|\*\*)?\s*\(?\s*([-+]?\d+)\s*\)?\s*(.*)$", text, flags=re.I)
    if match:
        mantissa, decimal_comma = _num(match.group(1))
        if mantissa is not None:
            try:
                exponent = int(match.group(2))
                result.update(value=mantissa * (10 ** exponent), kind="scientific")
                if "^" not in text and "**" not in text:
                    result["flags"].append("loose_sci_notation")
                if decimal_comma:
                    result["flags"].append("decimal_comma")
                if match.group(3).strip():
                    result["flags"].append("trailing_text")
                return result
            except (ValueError, OverflowError):
                pass

    # 10–20, 10—20, 10..20, 10 to 20.  Keep the interval as well as midpoint.
    match = re.match(rf"^({_NUM})\s*(?:–|—|\.\.|to)\s*({_NUM})\s*(.*)$", text, flags=re.I)
    if match:
        low, _ = _num(match.group(1))
        high, _ = _num(match.group(2))
        if low is not None and high is not None:
            low, high = (low, high) if low <= high else (high, low)
            result.update(value=(low + high) / 2, low=low, high=high, kind="range")
            result["flags"].append("range_as_midpoint")
            if match.group(3).strip():
                result["flags"].append("trailing_text")
            return result

    # <5, >100, ~40, including ≤, ≥, and ≈.
    match = re.match(rf"^([<≤>≥~≈])\s*({_NUM})\s*(.*)$", text)
    if match:
        value, decimal_comma = _num(match.group(2))
        if value is not None:
            operator = match.group(1)
            if operator in "<≤":
                result.update(value=value, high=value, kind="bound")
                result["flags"].append("upper_bound")
            elif operator in ">≥":
                result.update(value=value, low=value, kind="bound")
                result["flags"].append("lower_bound")
            else:
                result.update(value=value, kind="approx")
                result["flags"].append("approximate")
            if decimal_comma:
                result["flags"].append("decimal_comma")
            if match.group(3).strip():
                result["flags"].append("trailing_text")
            return result

    match = re.fullmatch(rf"{_NUM}", text)
    if match:
        value, decimal_comma = _num(text)
        if value is not None:
            result.update(value=value, kind="exact")
            if decimal_comma:
                result["flags"].append("decimal_comma")
            return result

    # A leading number followed by a unit or other workbook annotation.
    match = re.match(rf"^({_NUM})\s+(.+)$", text)
    if match:
        value, decimal_comma = _num(match.group(1))
        if value is not None:
            result.update(value=value, kind="exact")
            result["flags"].append("trailing_text")
            if decimal_comma:
                result["flags"].append("decimal_comma")
            return result
    return result


def parse_number(raw: object) -> tuple[float | None, float | None]:
    """Compatibility wrapper for callers that only need value and uncertainty."""
    parsed = parse(raw)
    return parsed["value"], parsed["uncertainty"]
