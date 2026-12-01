#!/usr/bin/env python
"""chemical_features.py — chemical-structure coverage survey + RDKit feature extraction.

Scans the HORATES observation layer, extracts unique material (sample.polymer)
names, and resolves each against the curated structure registry
(data/curation/structures.json — the single source of truth for SMILES), then
classifies materials and computes ECFP16 (Morgan r=8, 2048-bit) + core RDKit
descriptors, matching the OFETnow recipe (Li et al., JACS 2026, 10.1021/jacs.6c11486).

Categories:
  * molecular_registry  — SMILES resolved from the structure registry (exact
                          name/alias match). review_status of the registry
                          record is carried through verbatim; features are
                          computed but the structure is NOT promoted to
                          "verified" here (that remains a human decision).
  * molecular_seed      — bootstrap SMILES hard-coded in this script (should be
                          empty in normal operation; escape hatch only).
  * molecular_curate    — molecular polymer with no registry SMILES. A
                          registry_hint may list family-level candidate records
                          when a registry alias is a substring (guidance only,
                          never an automatic assignment).
  * non_molecular       — CNT / inorganic / metal-coordination / cellulose /
                          blends / unknown, cannot be SMILES-fingerprinted.

Honesty contract: the only SMILES written out are (a) registry records read
verbatim, and (b) the explicit bootstrap dict below. Nothing is invented on the
fly; every other material is left untouched and reported as needing curation.

Outputs (idempotent, safe to re-run):
  data/science/chemical_features_report.json  — coverage stats + per-material classification
  data/science/chemical_features.csv          — ECFP16 + descriptors for resolved materials

Usage:  python scripts/chemical_features.py
"""
from __future__ import annotations

import collections
import json
import os
import re
import sys
import unicodedata

from rdkit import Chem
from rdkit.Chem import Descriptors

try:  # RDKit >= 2023.09 modern API
    from rdkit.Chem import AllChem as _AllChem
    _GEN = _AllChem.GetMorganGenerator(radius=8, fpSize=2048)
    def _morgan(mol):
        return _GEN.GetFingerprint(mol)
except Exception:  # older API fallback
    def _morgan(mol):
        from rdkit.Chem import AllChem
        return AllChem.GetMorganFingerprintAsBitVect(mol, radius=8, nBits=2048)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from paperwork.structures import load_registry, source_scope_matches  # noqa: E402

OBS_PATH = os.path.join(ROOT, "data", "science", "horates_observations.jsonl")
OUT_DIR = os.path.join(ROOT, "data", "science")

# --- Bootstrap SMILES (escape hatch only; registry is the source of truth) ---
SEED_SMILES: dict[str, dict] = {}

# --- Classification heuristics (explicit, documented) ----------------------
SUBSTRING_MARKERS = (
    "CNT", "SWCNT", "MWCNT", "SWNT", "MWNT", "carbon nanotube", "nanotube",
    "graphene", "graphite", "cellulose", "carbon black", "clay", "zeolite",
)

INORGANIC_TOKENS = {
    "I2", "I\u2082", "FeCl3", "FeCl\u2083", "Fe2O3", "Fe\u2082O\u2083",
    "Fe", "Ni", "Cu", "Ag", "Au", "Co", "Zn", "Sn", "Bi", "Sb", "Te", "Se",
    "Pb", "Mn", "Mo", "W", "Ti", "metal", "iodine",
}

UNKNOWN_MARKERS = ("--", "-", "?", "not mention", "unknown", "n/a", "na")


def _normalise(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).lower()
    return re.sub(r"[^a-z0-9]+", "", text)


def _tokens(name: str):
    return set(t for t in re.split(r"[^A-Za-z0-9\u2080-\u2089]+", name) if t)


def classify_raw(polymer: str):
    """Classify a raw polymer name WITHOUT registry context.

    Returns (category, detail). Registry-aware resolution is done separately
    in resolve(); this function only flags things RDKit can never fingerprint.
    """
    name = (polymer or "").strip()
    low = name.lower()

    if not name or name in UNKNOWN_MARKERS or low in ("", "none"):
        return "non_molecular", "unknown/empty"
    if "/" in name:
        return "non_molecular", "multi-component (blend/composite)"
    toks = _tokens(name)
    for t in INORGANIC_TOKENS:
        if t in toks:
            return "non_molecular", f"inorganic/metal token: {t}"
    for m in SUBSTRING_MARKERS:
        if m.lower() in low:
            return "non_molecular", f"non-molecular marker: {m}"
    if ":" in name or "," in name:
        return "non_molecular", "compositional (colon/comma), review before fingerprinting"
    return "molecular_curate", "polymer; no registry SMILES"


def build_registry_index(records: list[dict]):
    """Return (exact_index, family_hints) over material records with SMILES.

    exact_index: normalized alias -> record (exact, whole-name match only).
    family_hints: normalized short alias -> record, for substring guidance.
    """
    exact: dict[str, dict] = {}
    hints: dict[str, dict] = {}
    for rec in records:
        if rec.get("kind") != "material":
            continue  # polymer-name resolution is material-only; dopants reported separately
        smiles = rec.get("smiles")
        if not smiles:
            continue
        names = [rec.get("canonical_name"), *(rec.get("aliases") or []),
                 str(rec.get("entity_id", "")).rsplit(":", 1)[-1]]
        keys = {_normalise(n) for n in names if n}
        for k in keys:
            exact.setdefault(k, rec)
            # DPP derivatives contain the core abbreviation but need not share
            # comonomers, regiochemistry, or side chains. They are not inherited
            # as substring family candidates; use a scoped name+DOI rule instead.
            if len(k) >= 4 and "dpp" not in k:
                hints.setdefault(k, rec)
    return exact, hints


def resolve(polymer: str, exact: dict, hints: dict):
    """Resolve a raw polymer name to (category, detail, record_or_None)."""
    name = (polymer or "").strip()
    norm = _normalise(name)

    # 1) exact registry match
    if norm in exact:
        return "molecular_registry", "registry exact match", exact[norm]

    # 2) bootstrap seed (escape hatch)
    if name in SEED_SMILES:
        return "molecular_seed", SEED_SMILES[name]["note"], None

    # 3) non-molecular / unclassifiable without registry
    cat, detail = classify_raw(name)
    if cat == "non_molecular":
        return cat, detail, None

    # 4) molecular polymer with no exact registry record — report family hints
    cands = [r for k, r in hints.items() if k in norm]
    if cands:
        seen = []
        for r in cands:
            if r.get("entity_id") not in seen:
                seen.append(r.get("entity_id"))
        detail = f"polymer; no registry SMILES (candidates: {', '.join(seen)})"
    else:
        detail = "polymer; no registry SMILES"
    return "molecular_curate", detail, None


def _features(smiles: str) -> dict | None:
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    fp = _morgan(mol)
    onbits = sorted(fp.GetOnBits())
    return {
        "molwt": round(Descriptors.MolWt(mol), 3),
        "ecfp16_onbit_count": len(onbits),
        "ecfp16_onbits": " ".join(map(str, onbits)),
        "tpsa": round(Descriptors.TPSA(mol), 2),
        "logp": round(Descriptors.MolLogP(mol), 3),
        "num_h_donors": Descriptors.NumHDonors(mol),
        "num_h_acceptors": Descriptors.NumHAcceptors(mol),
        "num_rotatable": Descriptors.NumRotatableBonds(mol),
        "num_aromatic_rings": Descriptors.NumAromaticRings(mol),
        "num_heteroatoms": Descriptors.NumHeteroatoms(mol),
        "fraction_csp3": round(Descriptors.FractionCSP3(mol), 3),
    }


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")

    obs = [json.loads(l) for l in open(OBS_PATH, encoding="utf-8")]
    registry = load_registry()
    records = [r for r in registry.get("structures", []) if isinstance(r, dict)]
    materials = [r for r in records if r.get("kind") == "material"]
    dopants = [r for r in records if r.get("kind") == "dopant"]
    exact, hints = build_registry_index(records)

    name_observations: dict[str, list[dict]] = collections.defaultdict(list)
    for o in obs:
        s = o.get("sample")
        if isinstance(s, dict) and s.get("polymer"):
            name_observations[str(s["polymer"]).strip()].append(o)
    names = collections.Counter({name: len(items) for name, items in name_observations.items()})

    report = collections.OrderedDict()
    stats = collections.Counter()
    feature_rows = []
    matched_registry_ids: set[str] = set()

    for name, count in sorted(names.items(), key=lambda kv: (-kv[1], kv[0])):
        cat, detail, rec = resolve(name, exact, hints)
        entry = {"obs_count": count, "category": cat, "detail": detail}

        # Paper-specific repeat units require both a matching name and a source
        # DOI. Generate features only for matched observations, never extend a
        # side-chain or regiochemistry claim to an unrelated same-name sample.
        if rec and rec.get("source_scope", {}).get("mode") == "name_and_doi_allowlist":
            coverage: dict[str, list] = {}
            matched_counts = collections.Counter()
            for observation in name_observations[name]:
                dois = (observation.get("source_anchor") or {}).get("doi") or []
                matched = source_scope_matches(rec, name, dois)
                doi_key = ";".join(sorted(str(doi).lower() for doi in dois)) or "<missing DOI>"
                coverage[doi_key] = [len([item for item in name_observations[name] if ";".join(sorted(str(doi).lower() for doi in (item.get("source_anchor") or {}).get("doi") or [])) == doi_key]), matched]
                if matched:
                    matched_counts[doi_key] += 1
            matched_obs = sum(matched_counts.values())
            cat = "molecular_registry" if matched_obs == count else "molecular_curate"
            entry.update({
                "category": cat,
                "detail": f"source-scoped structure: {matched_obs}/{count} observations matched by name and DOI; {count-matched_obs} not assigned",
                "structure_assigned_obs_count": matched_obs,
                "structure_unresolved_obs_count": count - matched_obs,
                "source_coverage": coverage,
                "source_scope": rec.get("source_scope"),
            })
            if matched_obs:
                entry.update({
                    "registry_entity_id": rec.get("entity_id"), "review_status": rec.get("review_status"),
                    "source_type": rec.get("source_type"), "smiles": rec.get("smiles"),
                })
                matched_registry_ids.add(str(rec.get("entity_id")))
                feats = _features(rec.get("smiles"))
                entry["rdkit_valid"] = feats is not None
                if feats is not None:
                    for doi_key, matched_count in sorted(matched_counts.items()):
                        feature_rows.append({
                            "material": name, "source_dois": doi_key, "matched_obs_count": matched_count,
                            "category": "molecular_registry_source_scoped", "smiles": rec.get("smiles"),
                            "registry_entity_id": rec.get("entity_id"), "review_status": rec.get("review_status"), **feats,
                        })
            else:
                entry["candidate_registry_entity_id"] = rec.get("entity_id")
            stats[cat] += 1
            report[name] = entry
            continue

        smiles = None
        if cat == "molecular_registry" and rec:
            smiles = rec.get("smiles")
            entry["registry_entity_id"] = rec.get("entity_id")
            entry["review_status"] = rec.get("review_status")
            entry["source_type"] = rec.get("source_type")
            entry["smiles"] = smiles
            matched_registry_ids.add(str(rec.get("entity_id")))
        elif cat == "molecular_seed":
            smiles = SEED_SMILES[name]["smiles"]
            entry["smiles"] = smiles

        if smiles:
            feats = _features(smiles)
            if feats is None:
                entry["detail"] += " [SMILES UNPARSEABLE — not trusted]"
                entry["rdkit_valid"] = False
            else:
                entry["rdkit_valid"] = True
                row = {
                    "material": name,
                    "category": cat,
                    "smiles": smiles,
                    "registry_entity_id": rec.get("entity_id") if rec else "",
                    "review_status": rec.get("review_status") if rec else "seed",
                    **feats,
                }
                feature_rows.append(row)
        stats[cat] += 1
        report[name] = entry

    # registry coverage: which registry material records were hit by observations
    registry_material_ids = {str(r.get("entity_id")) for r in materials if r.get("smiles")}
    unmatched_registry = sorted(registry_material_ids - matched_registry_ids)

    out_report = {
        "schema_version": "1.0",
        "generated_from": os.path.basename(OBS_PATH),
        "observation_count": len(obs),
        "unique_material_names": len(report),
        "coverage": {k: v for k, v in stats.items()},
        "coverage_fraction": {
            k: round(v / len(report), 3) if report else 0.0 for k, v in stats.items()
        },
        "registry": {
            "total_structures": len(records),
            "material_records": len(materials),
            "dopant_records": len(dopants),
            "review_status_distribution": {
                k: v for k, v in collections.Counter(
                    r.get("review_status") for r in records
                ).items()
            },
            "registry_materials_matched_by_observations": len(matched_registry_ids),
            "registry_materials_unmatched_by_observations": unmatched_registry,
        },
        "method": (
            "ECFP16 = Morgan fingerprint radius=8, 2048-bit (OFETnow recipe, "
            "Li et al. JACS 2026 10.1021/jacs.6c11486). Structures resolved from "
            "data/curation/structures.json; review_status carried through verbatim "
            "(pending_literature_verification is NOT promoted to verified here)."
        ),
        "materials": report,
    }
    with open(os.path.join(OUT_DIR, "chemical_features_report.json"), "w", encoding="utf-8") as f:
        json.dump(out_report, f, ensure_ascii=False, indent=2)

    csv_path = os.path.join(OUT_DIR, "chemical_features.csv")
    if feature_rows:
        header = list(feature_rows[0].keys())
        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            f.write("# chemical features, resolved from structure registry; regenerate fingerprints deterministically via MorganGenerator(radius=8, fpSize=2048)\n")
            f.write(",".join(header) + "\n")
            for r in feature_rows:
                f.write(",".join(str(r[h]) for h in header) + "\n")
    else:
        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            f.write("# no resolved molecular structures yet\n")

    print(f"unique materials:        {len(report)}")
    print("coverage:")
    for k in ("molecular_registry", "molecular_seed", "molecular_curate", "non_molecular"):
        print(f"  {k:<20} {stats[k]}")
    print(f"registry: {len(materials)} materials, {len(dopants)} dopants, "
          f"{len(matched_registry_ids)} matched by observations, "
          f"{len(unmatched_registry)} registry materials unused")
    print(f"\nwrote {os.path.join(OUT_DIR, 'chemical_features_report.json')}")
    print(f"wrote {csv_path}  ({len(feature_rows)} feature rows)")


if __name__ == "__main__":
    main()
