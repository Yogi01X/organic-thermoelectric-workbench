"""Publish only the reviewed numeric DPP figure audit and its provenance."""
from __future__ import annotations

import csv
import json
import re

from apply_condition_pairings import REGISTRY, ROOT, validate_digitized_evidence


DESTINATION = ROOT / "docs" / "explorer" / "benchmark"
MEASUREMENTS = {
    "sigma_left_S_per_cm": "conductivity_seebeck_panel_S_cm",
    "sigma_right_S_per_cm": "conductivity_pf_panel_S_cm",
    "seebeck_left_microV_per_K": "seebeck_uV_K",
    "pf_right_microW_per_m_K2": "power_factor_digitized_uW_m_K2",
    "pf_calculated_microW_per_m_K2": "power_factor_calculated_uW_m_K2",
}


def main() -> None:
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    validate_digitized_evidence(registry)
    source = registry["digitized_evidence"]
    audit = json.loads((ROOT / source["audit_file"]).read_text(encoding="utf-8"))
    with (ROOT / source["joined_file"]).open(encoding="utf-8", newline="") as handle:
        points = [
            {"point": index, **{output: float(row[input_key]) for input_key, output in MEASUREMENTS.items()}}
            for index, row in enumerate(csv.DictReader(handle), start=1)
        ]
    result = {
        "schema_version": "1.0",
        "id": "min-dppdtt-figure-1d",
        "material": "DPPDTT",
        "doi": source["source_doi"],
        "locator": source["source_locator"],
        "value_origin": "digitized from published figure",
        "pairing_basis": "calibrated cross-panel correspondence",
        "reviewed_on": registry["curated_on"],
        "digitization_budgets": {
            "conductivity": 0.06, "seebeck": 0.04, "power_factor": 0.06, "calculated_power_factor_worst_case": 0.14,
        },
        "source_image_sha256": audit["source"]["image_sha256"].lower(),
        "audit_sha256": source["audit_sha256"],
        "joined_sha256": source["joined_sha256"],
        "points": points,
    }
    DESTINATION.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    serialized = serialized.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    template = (DESTINATION / "index.html").read_text(encoding="utf-8")
    pattern = re.compile(r'(<script type="application/json" id="benchmark-data">).*?(</script>)', re.DOTALL)
    rendered, replacements = pattern.subn(lambda match: match.group(1) + serialized + match.group(2), template)
    if replacements != 1:
        raise ValueError("benchmark/index.html must contain exactly one inline benchmark-data script")
    (DESTINATION / "index.html").write_text(rendered, encoding="utf-8", newline="\n")
    for filename in ("benchmark.json", "benchmark.csv"):
        path = DESTINATION / filename
        if path.is_file():
            path.unlink()


if __name__ == "__main__":
    main()
