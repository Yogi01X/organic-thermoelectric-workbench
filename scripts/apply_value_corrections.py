"""Apply literature-verified value corrections to HORATES observations.

Corrections come from data/qa/pf_literature_verdicts.jsonl (curated verdicts
with paper evidence).  The workbook import remains untouched and reproducible;
this script is the curation channel:

- unit conversions are exact: PF mW->µW (x1000), sigma S/m->S/cm (x0.01);
- the pre-correction value is preserved in ``value_before_review``;
- every change carries a ``value_review`` provenance object;
- affected PF = S^2*sigma pairs are re-checked after correction, and flags
  that the correction resolves are replaced by ``resolved_via_literature_correction``;
- disputed values (paper shows the workbook value is wrong but the correct
  figure value is not text-available) are marked, never overwritten with
  derived numbers.

Idempotent: records already carrying ``value_review`` are skipped.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from paperwork.quality import pair_consistency  # noqa: E402

SCIENCE = ROOT / "data" / "science"
VERDICTS = ROOT / "data" / "qa" / "pf_literature_verdicts.jsonl"
REPORT = ROOT / "reports" / "value_corrections_report.md"

PF_CONVERSION_VERDICTS = {"unit_error_confirmed_mw", "unit_error_inferred_internal"}
SIGMA_CONVERSION_VERDICTS = {"unit_error_confirmed_sigma_sm"}
PF_SET_VERDICTS = {"workbook_pf_wrong_calc_confirmed"}
DISPUTE_VERDICTS = {
    "value_error_confirmed_seebeck": "seebeck_coefficient",
    "value_error_confirmed_sigma": "electrical_conductivity",
    "figure_mixup_suspect": "seebeck_coefficient",
}
PAPER_CONFIRMED = {"unit_error_confirmed_mw", "unit_error_confirmed_sigma_sm", "workbook_pf_wrong_calc_confirmed"}


def main() -> None:
    verdicts = [json.loads(l) for l in VERDICTS.read_text(encoding="utf-8").splitlines() if l.strip()]
    obs_path = SCIENCE / "horates_observations.jsonl"
    observations = [json.loads(l) for l in obs_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    by_record: dict[str, list[dict]] = defaultdict(list)
    for o in observations:
        by_record[o["record_id"]].append(o)

    applied = []
    disputed = []
    for v in verdicts:
        record_obs = by_record.get(v["record_id"], [])
        if not record_obs:
            continue
        verdict = v["verdict"]

        def target(property_id: str) -> dict | None:
            candidates = [o for o in record_obs if o["property_id"] == property_id]
            flagged = [o for o in candidates if "pf_consistency_failed" in o.get("quality_flags", [])]
            return (flagged or candidates or [None])[0]

        if verdict in PF_CONVERSION_VERDICTS:
            t = target("power_factor")
            if t is None or "value_review" in t:
                continue
            t["value_before_review"] = t["value"]
            t["value"] = t["value"] * 1000.0
            t["value_review"] = {
                "status": "corrected", "action": "unit_conversion_mw_to_uw", "factor": 1000.0,
                "evidence": v["verdict_note"], "verdict": verdict,
                "curator": v["verified_by"], "date": v["verified_at"],
            }
            applied.append((v, t))
        elif verdict in SIGMA_CONVERSION_VERDICTS:
            t = target("electrical_conductivity")
            if t is None or "value_review" in t:
                continue
            t["value_before_review"] = t["value"]
            t["value"] = t["value"] * 0.01
            t["value_review"] = {
                "status": "corrected", "action": "unit_conversion_sm_to_scm", "factor": 0.01,
                "evidence": v["verdict_note"], "verdict": verdict,
                "curator": v["verified_by"], "date": v["verified_at"],
            }
            applied.append((v, t))
        elif verdict in PF_SET_VERDICTS:
            t = target("power_factor")
            if t is None or "value_review" in t:
                continue
            calc = (t.get("physical_checks") or [{}])[0].get("pf_calculated")
            t["value_before_review"] = t["value"]
            t["value"] = calc
            t["value_review"] = {
                "status": "corrected", "action": "set_to_paper_confirmed_value", "factor": None,
                "evidence": v["verdict_note"], "verdict": verdict,
                "curator": v["verified_by"], "date": v["verified_at"],
            }
            applied.append((v, t))
        elif verdict in DISPUTE_VERDICTS:
            t = target(DISPUTE_VERDICTS[verdict])
            if t is None or "value_review" in t:
                continue
            t["value_review"] = {
                "status": "disputed", "action": "none_value_kept",
                "evidence": v["verdict_note"], "verdict": verdict,
                "curator": v["verified_by"], "date": v["verified_at"],
            }
            if "value_disputed_literature" not in t["quality_flags"]:
                t["quality_flags"].append("value_disputed_literature")
            disputed.append((v, t))

    # Re-check PF = S^2*sigma for records whose values changed.
    resolved = 0
    for v, changed in applied:
        record_obs = by_record[v["record_id"]]
        sigma = next((o for o in record_obs if o["property_id"] == "electrical_conductivity" and o.get("value")), None)
        seebeck = next((o for o in record_obs if o["property_id"] == "seebeck_coefficient" and o.get("value") is not None), None)
        pf = next((o for o in record_obs if o["property_id"] == "power_factor"), None)
        check = pair_consistency(sigma, seebeck, pf)
        if not check or check.get("consistent") is not True:
            continue
        resolved += 1
        for flag in ("pf_consistency_failed", "pf_suspect_unit_factor_1000"):
            if pf and flag in pf["quality_flags"]:
                pf["quality_flags"].remove(flag)
        if pf is not None:
            if "resolved_via_literature_correction" not in pf["quality_flags"]:
                pf["quality_flags"].append("resolved_via_literature_correction")
            pf["physical_checks"] = (pf.get("physical_checks") or []) + [
                {**check, "note": "recomputed after literature-verified correction", "curator": v["verified_by"]}
            ]
        for o in record_obs:
            if o.get("value_review", {}).get("status") == "corrected":
                o["quality_status"] = "verified" if v["verdict"] in PAPER_CONFIRMED else "partial"
                if o["quality_status"] == "partial" and "needs_review" != o.get("quality_status"):
                    o["quality_status"] = "partial"

    with obs_path.open("w", encoding="utf-8", newline="\n") as fh:
        for o in observations:
            fh.write(json.dumps(o, ensure_ascii=False) + "\n")

    # Keep the quality report counters consistent with the corrected store so
    # the dashboard does not show pre-correction numbers.
    report_json = ROOT / "reports" / "horates_quality_report.json"
    if report_json.exists():
        from collections import Counter
        summary = json.loads(report_json.read_text(encoding="utf-8"))
        flag_counts = Counter(f for o in observations for f in o.get("quality_flags", []))
        summary["record_count"] = len({o.get("record_id") for o in observations if o.get("record_id")})
        summary["observation_count"] = len(observations)
        summary["numeric_observation_count"] = sum(isinstance(o.get("value"), (int, float)) for o in observations)
        summary["doi_linked_observation_count"] = sum(bool((o.get("source") or {}).get("doi")) for o in observations)
        summary["source_id_linked_observation_count"] = sum(bool((o.get("source_anchor") or {}).get("source_id")) for o in observations)
        summary["zotero_linked_observation_count"] = sum(bool((o.get("source") or {}).get("zotero_sources")) for o in observations)
        summary["parse_kinds"] = dict(Counter(o.get("value_parse_kind", "unknown") for o in observations))
        summary["quality_flags"] = dict(flag_counts)
        summary["quality_statuses"] = dict(Counter(o["quality_status"] for o in observations))
        summary["inconsistent_pf_count"] = flag_counts.get("pf_consistency_failed", 0)
        summary["suspect_unit_factor_count"] = flag_counts.get("pf_suspect_unit_factor_1000", 0)
        summary["resolved_via_literature_correction_count"] = flag_counts.get("resolved_via_literature_correction", 0)
        summary["corrections_applied_at"] = applied[0][1]["value_review"]["date"] if applied else None
        report_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        (SCIENCE / "horates_import_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# Value corrections applied (literature-verified)",
        "",
        f"- Corrections applied: **{len(applied)}** | disputed (value kept): **{len(disputed)}** | PF pairs resolved after correction: **{resolved}**",
        "",
        "| Record | Material | Property | Before | After | Action | Verdict |",
        "|---|---|---|---|---|---|---|",
    ]
    for v, t in applied:
        lines.append(
            f"| `{v['record_id']}` | {v['material']} | {t['property_id']} | {t['value_before_review']} | {t['value']} | {t['value_review']['action']} | {v['verdict']} |"
        )
    lines += ["", "## Disputed (value retained)", "",
              "| Record | Material | Property | Value | Verdict |", "|---|---|---|---|---|"]
    for v, t in disputed:
        lines.append(f"| `{v['record_id']}` | {v['material']} | {t['property_id']} | {t['value']} | {v['verdict']} |")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"applied": len(applied), "disputed": len(disputed), "resolved": resolved}, indent=2))


if __name__ == "__main__":
    main()
