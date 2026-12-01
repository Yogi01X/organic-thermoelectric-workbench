#!/usr/bin/env python
"""verify_structure_formulas.py — molar-mass / formula cross-check of curated SMILES.

For every structure in data/curation/structures.json that has a SMILES, computes
the RDKit atom counts (excluding ``[*]`` wildcard connection points) and, where a
curator-supplied expected formula is available, compares them. The result is
written back into each record's ``formula_verification`` field.

Honesty contract:
  * An expected formula is asserted ONLY for entries in EXPECTED below, which the
    curator derived from established repeat-unit / molecular chemistry.
  * A PASS means "the SMILES encodes exactly the intended formula". It is
    necessary but NOT sufficient evidence of correct connectivity; literature
    confirmation remains the bar for review_status = "verified". This script
    never changes review_status.
  * Records without an expected formula are recorded as checked=false with their
    computed formula, so nothing is silently "verified" by omission.

Usage:  python scripts/verify_structure_formulas.py
"""
from __future__ import annotations

import collections
import json
import os
import re
import sys
from datetime import datetime, timezone

from rdkit import Chem

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from paperwork.structures import STRUCTURES_PATH, load_registry, save_registry  # noqa: E402

# --- Curator-supplied expected formulas (element counts) ---------------------
# Formula string -> {element: count}.  Only these are asserted; everything else
# is reported as "not independently checked".
EXPECTED: dict[str, str] = {
    # materials (repeat units, wildcard connection points excluded)
    "poly:p3ht": "C10H14S",
    "material:horates:pbttt": "C38H54S4",
    "material:horates:pedot": "C6H4O2S",
    "polymer:pedot-tos": "C6H4O2S",
    "material:horates:pedot-pss": "C6H4O2S",
    "material:horates:rr-p3ddt-sc-swnt": "C16H26S",
    "material:curated:pss": "C8H8O3S",
    "material:horates:pani": "C6H5N",
    "material:curated:ptv": "C6H4S",
    # DPP repeat units include their reported N-alkyl side chains; [*] excluded.
    "material:dpp:pdpp3t-2hd": "C50H72N2O2S3",
    "material:dpp:pdpptt-2od": "C60H88N2O2S4",
    "material:dpp:pdppene-2od": "C64H92N2O2S4",
    # dopants (well-established molecular formulas)
    "dopant:n-dmbi": "C15H16N2",
    "dopant:fecl3": "Cl3Fe",
    "dopant:f4tcnq": "C12F4N4",
    "dopant:f6tcnnq": "C16F6N4",
    "dopant:magic-blue": "C18H12Br3Cl6NSb",
    "dopant:pss": "C8H8O3S",
    "dopant:tos": "C7H7O3S",
    "dopant:benzyl-viologen": "C24H22N2",
    "dopant:tdae": "C10H24N4",
    "dopant:tfsi": "C2F6NO4S2",
    "dopant:o2": "O2",
    "dopant:bcf": "C18BF15",
    "dopant:nitric-acid": "HNO3",
    "dopant:sulfuric-acid": "H2O4S",
    "dopant:aps": "H8N2O8S2",
    "dopant:tbaf": "C16H36FN",
    "dopant:potassium": "K",
    "dopant:dmso": "C2H6OS",
    "dopant:pvp": "C6H9NO",
    "dopant:tmhq": "C10H14O2",
    "dopant:sodium-naphthalenide": "C10H8Na",
    "dopant:nopf6": "F6NOP",
    "dopant:ticl4": "Cl4Ti",
    "dopant:aucl3": "AuCl3",
}

_ELEMENT = re.compile(r"([A-Z][a-z]?)(\d*)")

def parse_formula(formula: str) -> dict[str, int]:
    counts: dict[str, int] = collections.defaultdict(int)
    for sym, num in _ELEMENT.findall(formula):
        counts[sym] += int(num) if num else 1
    return dict(counts)

def atom_counts(mol) -> dict[str, int]:
    counts: dict[str, int] = collections.defaultdict(int)
    for a in mol.GetAtoms():
        sym = a.GetSymbol()
        if sym == "*":
            continue  # wildcard connection points contribute no mass/formula
        counts[sym] += 1
        counts["H"] += a.GetTotalNumHs()  # implicit H (RDKit GetAtoms omits them)
    return {k: v for k, v in counts.items() if v > 0}  # drop zero-count keys

def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    registry = load_registry()
    records = [r for r in registry.get("structures", []) if isinstance(r, dict)]

    summary = collections.Counter()
    results = []
    checked_at = _now()

    for rec in records:
        smiles = rec.get("smiles")
        entity_id = str(rec.get("entity_id", ""))
        if not smiles:
            continue
        mol = Chem.MolFromSmiles(smiles)
        if mol is None:
            rec["formula_verification"] = {
                "checked": False, "error": "MolFromSmiles returned None",
                "checked_at": checked_at, "checked_by": "SciMaster",
            }
            summary["unparseable"] += 1
            continue
        computed = atom_counts(mol)
        if entity_id in EXPECTED:
            expected = parse_formula(EXPECTED[entity_id])
            match = (computed == expected)
            rec["formula_verification"] = {
                "checked": True,
                "match": bool(match),
                "expected_formula": EXPECTED[entity_id],
                "computed_formula": dict(computed),
                "checked_at": checked_at,
                "checked_by": "SciMaster",
                "basis": "established repeat-unit / molecular formula; connectivity not literature-confirmed",
            }
            summary["pass" if match else "FAIL"] += 1
            if not match:
                results.append((entity_id, "FAIL", EXPECTED[entity_id], computed))
        else:
            rec["formula_verification"] = {
                "checked": False,
                "computed_formula": dict(computed),
                "checked_at": checked_at,
                "checked_by": "SciMaster",
                "note": "no curator-supplied expected formula; recorded for later review",
            }
            summary["not_checked"] += 1
            results.append((entity_id, "not_checked", "", computed))

    # persist
    registry["_formula_verification_run"] = {
        "checked_at": checked_at,
        "summary": dict(summary),
    }
    save_registry(registry)

    print("formula cross-check summary:")
    for k in ("pass", "FAIL", "not_checked", "unparseable"):
        if summary[k]:
            print(f"  {k:<12} {summary[k]}")
    print("\nFAIL / notable:")
    for eid, status, expected, computed in results:
        if status != "pass":
            print(f"  {status:<12} {eid:<40} expected={expected or '—'}  computed={computed}")
    print(f"\nwrote formula_verification into {STRUCTURES_PATH}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
