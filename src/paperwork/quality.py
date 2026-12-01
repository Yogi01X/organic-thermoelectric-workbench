"""Physical and plausibility checks for organic thermoelectric observations."""
from __future__ import annotations

import math


BOUNDS = {
    "electrical_conductivity": (1e-6, 5e4),
    "seebeck_coefficient": (0.1, 3000.0),
    "power_factor": (1e-3, 3e4),
    "thermal_conductivity": (0.01, 10.0),
    "figure_of_merit": (1e-4, 3.0),
}

# Flags that mean a human should inspect the value or its interpretation.
# Informational checks such as ``pf_consistent_with_sigma_seebeck`` do not
# promote an otherwise clean imported value into the review queue.
REVIEW_FLAGS = {
    "parse_failed",
    "loose_sci_notation",
    "decimal_comma",
    "range_as_midpoint",
    "upper_bound",
    "lower_bound",
    "approximate",
    "trailing_text",
    "out_of_bounds",
    "suspect_unit",
    "pf_consistency_failed",
    "pf_suspect_unit_factor_1000",
    "negative_seebeck_p_type",
    "duplicate_candidate",
    "temperature_multiple_values",
    "same_value_across_geometry",
}


def pf_calc_uw(sigma_s_cm: float, seebeck_uv_k: float) -> float:
    """Power factor in μW m⁻¹ K⁻² from σ in S cm⁻¹ and S in μV K⁻¹."""
    return (seebeck_uv_k ** 2) * sigma_s_cm * 1e-4


def observation_flags(property_id: str, parsed: dict) -> list[str]:
    flags = list(parsed.get("flags", []))
    value = parsed.get("value")
    if parsed.get("kind") == "failed":
        flags.append("parse_failed")
    if value is None:
        return flags
    low, high = BOUNDS.get(property_id, (None, None))
    magnitude = abs(value) if property_id == "seebeck_coefficient" else value
    if low is not None and not (low <= magnitude <= high):
        flags.append("out_of_bounds")
        # A value many orders outside the organic-material range is more
        # plausibly a unit-scale error than an exotic material. Keep both
        # signals so downstream review can distinguish the two.
        if magnitude > high * 1.5 or (magnitude > 0 and magnitude < low / 100):
            flags.append("suspect_unit")
    return flags


def needs_review(flags: list[str] | tuple[str, ...] | None) -> bool:
    """Return whether any flag requires human review."""
    return bool(set(flags or []) & REVIEW_FLAGS)


PAIR_EVIDENCE_LABELS = {
    "same_specimen": "Same specimen",
    "matched_nominal_condition": "Matched reported condition",
    "condition_incomplete": "Condition unresolved",
    "condition_mismatch": "Different reported conditions",
    "independent_extrema": "Independent extrema",
    "record_only": "Same record · pairing unreviewed",
}
EXCLUDED_PAIR_STATES = frozenset({"condition_mismatch", "independent_extrema"})
MATCHED_PAIR_STATES = frozenset({"same_specimen", "matched_nominal_condition"})


def transport_pair_status(conductivity: dict, seebeck: dict) -> str:
    """Assess a candidate pair using explicit, source-checked curation."""
    statuses = {conductivity.get("pairing_status"), seebeck.get("pairing_status")}
    if "independent_extrema" in statuses:
        return "independent_extrema"
    if statuses & {"condition_incomplete", "unresolved"}:
        return "condition_incomplete"
    left = conductivity.get("sample_condition_id")
    right = seebeck.get("sample_condition_id")
    if statuses != {"paired"} or not left or not right:
        return "record_only"
    if left != right:
        return "condition_mismatch"
    specimen = conductivity.get("specimen_id")
    if specimen and specimen == seebeck.get("specimen_id"):
        return "same_specimen"
    return "matched_nominal_condition"


def pair_consistency(sigma: dict | None, seebeck: dict | None, pf: dict | None) -> dict | None:
    """Check PF = S²σ while keeping the reported value untouched."""
    if sigma is None or seebeck is None:
        return None
    sigma_value = sigma.get("value")
    seebeck_value = seebeck.get("value")
    if sigma_value is None or seebeck_value is None or sigma_value <= 0:
        return None
    calculated = pf_calc_uw(sigma_value, seebeck_value)
    result = {"pf_calculated": calculated, "pf_reported": None, "log10_ratio": None, "consistent": None}
    if pf is None or pf.get("value") in (None, 0) or calculated <= 0:
        return result
    reported = pf["value"]
    result["pf_reported"] = reported
    result["log10_ratio"] = math.log10(reported / calculated) if reported > 0 else None
    result["consistent"] = bool(result["log10_ratio"] is not None and abs(result["log10_ratio"]) <= 0.3)
    if not result["consistent"] and result["log10_ratio"] is not None:
        for factor in (3.0, -3.0):
            if abs(result["log10_ratio"] - factor) <= 0.35:
                    result["suspect_unit_factor"] = 10 ** factor
                    result["suspect_unit_factor_1000"] = True
                    break
    return result
