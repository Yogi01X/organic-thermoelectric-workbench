#!/usr/bin/env python
"""Add literature-supported DPP polymer repeat units to the structure registry.

The registry stores structures, not the observation data. Observations are
handled separately by ``import_dpp_literature.py``. This importer writes only
paper-specific structures whose complete side chains and comonomer connectivity
are supported by primary sources. ``--dry-run`` performs every check without
changing any file.

Evidence
--------
PDPP3T (N,N'-bis(2-hexyldecyl)):
  Jung et al., Sci. Rep. 2017, 10.1038/srep44704. Its experimental section
  identifies the dibromo-DPP/thiophene Stille comonomers.
PDPP-TT (N,N'-bis(2-octyldodecyl)):
  Hofmann et al., Adv. Electron. Mater. 2020, 10.1002/aelm.202000249.
  The experimental section identifies 2,5-bis(trimethylstannyl)thieno[3,2-b]-
  thiophene and the dibromo-DPP comonomer. The same skeleton and OD side chains
  are independently reported for DPPDTT/DPPTTT in the OTE literature.
PDPP-ene (N,N'-bis(2-octyldodecyl), E-configured vinylene):
  Hofmann et al. 2020 Figure 4 explicitly draws the complete DPP(T)2-vinylene-T2
  repeat unit. Choi et al. 2015 SI, PDF p. 4, gives the TiCl4/Zn reductive
  coupling and 7.05 ppm olefinic 2H signal for the E-TVT precursor. Both Hofmann
  and Choi inherit the non-IUPAC-length spelling "(E)-...ethane"; it is not a
  saturated ethane repeat unit. The PDPP-TT supplementary IUPAC conflict is
  retained separately and must not be used to replace existing verified PDPP-TT.

Identity gate (all mandatory): RDKit parse, complete repeat-unit formula,
five-membered-ring multiset, and a graph-substructure match against the
comonomer generated from its PubChem precursor. Formula/ring checks alone are
explicitly not treated as a chemical-identity proof.
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from rdkit import Chem
from rdkit.Chem import rdMolDescriptors, rdCIPLabeler

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from paperwork.structures import STRUCTURES_PATH, load_registry, save_registry  # noqa: E402

NOW = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
REPORT_PATH = ROOT / "reports" / "dpp_structure_backfill.json"

# N-substituent SMILES starting at the CH2 attached to the DPP nitrogen.
HD = "CC(CCCCCCCC)CCCCCC"  # 2-hexyldecyl, C16H33
OD = "CC(CCCCCCCCCC)CCCCCCCC"  # 2-octyldodecyl, C20H41

PUBCHEM_COMONOMERS = {
    "thiophene": {
        "smiles": "C[Sn](C)(C)C1=CC=C(S1)[Sn](C)(C)C",
        "cid": 12841052,
        "iupac": "trimethyl-(5-trimethylstannylthiophen-2-yl)stannane",
    },
    "thieno[3,2-b]thiophene": {
        "smiles": "C[Sn](C)(C)C1=CC2=C(S1)C=C(S2)[Sn](C)(C)C",
        "cid": 12978043,
        "iupac": "trimethyl-(5-trimethylstannylthieno[3,2-b]thiophen-2-yl)stannane",
    },
    "E_vinylene_dithiophene": {
        "smiles": "C1=C(SC(=C1)Br)/C=C/C2=CC=C(S2)Br",
        "cid": 6537079,
        "iupac": "2-bromo-5-[(E)-2-(5-bromothiophen-2-yl)ethenyl]thiophene",
        "precursor_kind": "dibromo_analogue",
        "reference_scope": "Connectivity and E-stereochemistry of the T-(E)-T bridge only; the actual Hofmann route uses the trimethylstannyl-TVT precursor documented in Choi 2015 SI.",
    },
}

RECORDS = [
    {
        "entity_id": "material:dpp:pdpp3t-2hd",
        "canonical_name": "PDPP3T (N,N'-bis(2-hexyldecyl))",
        "kind": "material",
        "aliases": ["pdpp3t", "pdpp-3t", "PDPP3T", "PDPP-3T"],
        "smiles": f"O=C1N({HD})C(c3ccc(-c4ccc([*])s4)s3)=C2C(=O)N({HD})C(c5ccc([*])s5)=C12",
        "expected_formula": "C50H72N2O2S3",
        "expected_ring_sizes": [5, 5, 5, 5, 5],
        "comonomer": "thiophene",
        "structure_role": "repeat_unit",
        "side_chain_representation": "two 2-hexyldecyl chains, as reported",
        "source_scope": {
            "mode": "name_and_doi_allowlist",
            "rules": [
                {"aliases": ["pdpp3t"], "dois": ["10.1038/srep44704", "10.1039/d0tc04094k"]},
                {"aliases": ["pdpp-3t"], "dois": ["10.1002/aelm.202000249"]}
            ],
            "note": "The HD identity has been checked against Jung's monomer synthesis, Hofmann Figure 1 and the D0TC supplementary Figure S15. Other same-name samples still need primary-source identity checks."
        },
        "note": "DPP(T)2-alt-T; both N-(2-hexyldecyl) substituents are taken from the reported monomer; methyl substitution was not used.",
        "sources": [
            {
                "doi": "10.1038/srep44704",
                "locator": "Methods, PDPP3T synthesis and Figure 1",
                "supports": "3,6-bis(5-bromothiophen-2-yl)-2,5-bis(2-hexyldecyl)DPP + 2,5-bis(trimethylstannyl)thiophene",
            },
            {
                "doi": "10.1002/aelm.202000249",
                "local_pdf": "data/raw/cda1feeaa5ed18fe_Hofmann et al. - 2020 - Chemical doping of conjugated polymers with the strong oxidant magic blue.pdf",
                "pdf_page": 2,
                "locator": "Figure 1",
                "supports": "Complete PDPP-3T repeat-unit drawing, including C6H13/C8H17 side chains on both N atoms and three thiophene rings",
            },
            {
                "doi": "10.1039/d0tc04094k",
                "local_pdf": "data/raw/6df41e750b487dbd_d0tc04094k1_suppl.pdf",
                "pdf_page": 22,
                "locator": "Supplementary Figure S15a",
                "supports": "The complete PDPP3T drawing repeats the C6H13/C8H17 side chains and DPP(T)2-alt-T connectivity",
            },
        ],
    },
    {
        "entity_id": "material:dpp:pdpptt-2od",
        "canonical_name": "PDPP-TT (N,N'-bis(2-octyldodecyl))",
        "kind": "material",
        "aliases": ["pdpptt", "pdpp-tt", "dppdtt", "dpp-dtt", "dppttt", "PDPP-TT", "DPPDTT", "DPPTTT"],
        "smiles": f"O=C1N({OD})C(c3ccc(-c4cc5sc([*])cc5s4)s3)=C2C(=O)N({OD})C(c6ccc([*])s6)=C12",
        "expected_formula": "C60H88N2O2S4",
        "expected_ring_sizes": [5, 5, 5, 5, 5, 5],
        "comonomer": "thieno[3,2-b]thiophene",
        "structure_role": "repeat_unit",
        "side_chain_representation": "two 2-octyldodecyl chains, as reported",
        "source_scope": {
            "mode": "name_and_doi_allowlist",
            "rules": [
                {"aliases": ["pdpptt", "pdpp-tt"], "dois": ["10.1002/aelm.202000249", "10.1002/adfm.202004378"]},
                {"aliases": ["dppttt"], "dois": ["10.31635/ccschem.021.202101070"]},
                {"aliases": ["dppdtt"], "dois": ["10.1002/adfm.202212825"]}
            ],
            "note": "The same OD DPP(T)2-alt-TT identity has been checked in Hofmann 2020, the authors of AdFM 2004378, Wang 2021 and Min 2023 primary text/figures. No assignment is extended to other DPP derivatives."
        },
        "note": "DPP(T)2-alt-TT; TT is thieno[3,2-b]thiophene-2,5-diyl; N-(2-octyldodecyl) substituents are taken from the reported monomer. The corresponding OTE literature for DPPDTT and DPPTTT reports the same repeat-unit connectivity.",
        "sources": [
            {
                "doi": "10.1002/aelm.202000249",
                "local_pdf": "data/raw/cda1feeaa5ed18fe_Hofmann et al. - 2020 - Chemical doping of conjugated polymers with the strong oxidant magic blue.pdf",
                "locator": "Experimental Section, Synthesis of PDPP-TT and PDPP-ene, PDF p. 7",
                "supports": "3,6-bis(5-bromothiophen-2-yl)-2,5-bis(2-octyldodecyl)DPP + 2,5-bis(trimethylstannyl)thieno[3,2-b]thiophene",
            },
            {
                "doi": "10.31635/ccschem.021.202101070",
                "local_pdf": "data/raw/dpp_literature/papers/10.31635_ccschem.021.202101070/10.31635_ccschem.021.202101070.pdf",
                "locator": "Results and Discussion, first paragraph and Figure 1a; OA preprint package corresponding to this DOI",
                "supports": "DPPTTT full chemical name confirms OD side chains and the same DPP(T)2-alt-TT skeleton",
            },
            {
                "doi": "10.1002/adfm.202004378",
                "local_pdf": "data/raw/dc89cde17cd05907_10.1002_adfm.202004378.pdf",
                "pdf_page": 3,
                "locator": "Scheme 1 and Section 2.1",
                "supports": "DPP2T full chemical name and drawing show OD side chains; PDPP-TT comonomer graph matches DPP(T)2-alt-TT",
            },
            {
                "doi": "10.1002/adfm.202212825",
                "local_pdf": "data/raw/2c1ccc34e3bfd507_10.1002_adfm.202212825.pdf",
                "pdf_pages": [2, 3],
                "locator": "Section 2.1 first paragraph and Figure 1a",
                "supports": "DPPDTT full chemical name and drawing confirm OD side chains and the DPP(T)2-alt-TT repeat unit",
            },
        ],
    },
    {
        "entity_id": "material:dpp:pdppene-2od",
        "canonical_name": "PDPP-ene (N,N'-bis(2-octyldodecyl), E-vinylene)",
        "kind": "material",
        "aliases": ["pdppene", "pdpp-ene", "PDPP-ene"],
        "smiles": f"O=C1N({OD})C(c3ccc(-c4ccc(/C=C/c5ccc([*])s5)s4)s3)=C2C(=O)N({OD})C(c6ccc([*])s6)=C12",
        "expected_formula": "C64H92N2O2S4",
        "expected_ring_sizes": [5, 5, 5, 5, 5, 5],
        "expected_cip_stereochemistry": ["E"],
        "comonomer": "E_vinylene_dithiophene",
        "structure_role": "repeat_unit",
        "side_chain_representation": "two 2-octyldodecyl chains, as drawn in Hofmann Figure 4",
        "review_status": "verified",
        "source_scope": {
            "mode": "name_and_doi_allowlist",
            "rules": [{"aliases": ["pdppene", "pdpp-ene"], "dois": ["10.1002/aelm.202000249"]}],
            "note": "This E-vinylene repeat unit is assigned only to the explicitly drawn Hofmann PDPP-ene. Do not infer the same side chains, double-bond geometry or connectivity for other papers sharing the PDPP-ene label."
        },
        "note": "DPP(T)2-alt-[(E)-T–CH=CH–T], with two N-(2-octyldodecyl) side chains. The Hofmann and Choi papers retain a non-standard '(E)-...ethane' spelling; Hofmann's drawing explicitly shows the central double bond, while Choi's TiCl4/Zn coupling and olefinic-proton signal support a vinylene linkage rather than a saturated ethane backbone.",
        "sources": [
            {
                "doi": "10.1002/aelm.202000249",
                "local_pdf": "data/raw/cda1feeaa5ed18fe_Hofmann et al. - 2020 - Chemical doping of conjugated polymers with the strong oxidant magic blue.pdf",
                "pdf_page": 5,
                "locator": "PDPP-ene structural drawing in Figure 4",
                "supports": "Complete DPP(T)2-vinylene-T2 repeat unit, two 2-octyldodecyl substituents and the central double bond",
            },
            {
                "doi": "10.1002/aelm.202000249",
                "local_pdf": "data/raw/cda1feeaa5ed18fe_Hofmann et al. - 2020 - Chemical doping of conjugated polymers with the strong oxidant magic blue.pdf",
                "pdf_page": 7,
                "locator": "Experimental synthesis of PDPP-TT and PDPP-ene",
                "supports": "Dibromo-DPP(T)2 and the cited (E)-TVT distannyl comonomer in a 1:1 Stille-coupling procedure",
            },
            {
                "doi": "10.1021/acs.chemmater.5b01274",
                "local_pdf": "data/raw/dpp_literature/identified_refs/10.1021_acs.chemmater.5b01274/cm5b01274_si_001.pdf",
                "pdf_page": 4,
                "locator": "Synthesis of E-TVT and its stannylation",
                "supports": "TiCl4/Zn reductive coupling of thiophene-2-carbaldehyde, 7.05 ppm olefinic 2H signal, and the E-TVT precursor. The source itself repeats the '(E)-...ethane' spelling, which is not treated as evidence for a saturated linkage.",
            },
        ],
    },
]

_ELEMENT = re.compile(r"([A-Z][a-z]?)(\d*)")


def parse_formula(formula: str) -> dict[str, int]:
    counts: dict[str, int] = collections.defaultdict(int)
    for symbol, number in _ELEMENT.findall(formula):
        counts[symbol] += int(number) if number else 1
    return dict(counts)


def atom_counts(mol) -> dict[str, int]:
    counts: dict[str, int] = collections.defaultdict(int)
    for atom in mol.GetAtoms():
        if atom.GetSymbol() == "*":
            continue
        counts[atom.GetSymbol()] += 1
        counts["H"] += atom.GetTotalNumHs()
    return {key: value for key, value in counts.items() if value > 0}


def ring_sizes(mol) -> list[int]:
    return sorted(len(ring) for ring in mol.GetRingInfo().AtomRings())


def diyl_from_distannyl(smiles: str) -> str:
    """Strip three methyl groups per Sn and convert Sn to wildcard.

    The core atoms and their substitution positions are inherited directly from
    the PubChem monomer rather than being retyped as a new ring SMILES.
    """
    editable = Chem.RWMol(Chem.MolFromSmiles(smiles))
    removable: set[int] = set()
    for atom in editable.GetAtoms():
        if atom.GetAtomicNum() != 50:
            continue
        for neighbour in atom.GetNeighbors():
            if neighbour.GetAtomicNum() == 6 and neighbour.GetDegree() == 1:
                removable.add(neighbour.GetIdx())
        atom.SetAtomicNum(0)
    for index in sorted(removable, reverse=True):
        editable.RemoveAtom(index)
    molecule = editable.GetMol()
    molecule.UpdatePropertyCache()
    Chem.SanitizeMol(molecule)
    return Chem.MolToSmiles(molecule, canonical=True)


def diyl_from_dibromo(smiles: str) -> str:
    """Derive a repeat-unit bridge from the E-dibromo PubChem analogue.

    This bridges only T-(E)-T connectivity. It is not a substituted-stannyl
    precursor claim. The actual stannyl precursor is independently documented
    in the Choi supporting PDF.
    """
    molecule = Chem.RWMol(Chem.MolFromSmiles(smiles))
    for atom in molecule.GetAtoms():
        if atom.GetAtomicNum() == 35:
            atom.SetAtomicNum(0)
    molecule = molecule.GetMol()
    molecule.UpdatePropertyCache()
    Chem.SanitizeMol(molecule)
    return Chem.MolToSmiles(molecule, canonical=True, isomericSmiles=True)


def pubchem_comonomer_match(target: Chem.Mol, query: Chem.Mol,
                            source_smiles: str | None,
                            require_stereo: bool = False) -> bool:
    """Match connectivity, normalizing ring attachments without touching the target.

    A dibromo analogue is normalized to its aromatic query representation only
    when the initial stereo-aware match fails. Converting the two external
    attachment carbons to aromatic carbon here is equivalent to the established
    wildcard exocyclic bonds; central double-bond stereo must remain present.
    """
    if query is not None and target.HasSubstructMatch(query, useChirality=require_stereo):
        return True
    if source_smiles is None:
        return False
    # SMARTS normalization of an E-specified precursor is deliberately restricted
    # to attachment carbons. Do not erase the explicit central-double-bond stereo.
    aromatic_smiles = Chem.MolToSmiles(Chem.MolFromSmiles(source_smiles), isomericSmiles=True)
    aromatic = Chem.RWMol(Chem.MolFromSmarts(aromatic_smiles))
    endpoints = [atom for atom in aromatic.GetAtoms() if atom.GetAtomicNum() == 0]
    if len(endpoints) != 2:
        raise ValueError("The normalized bridge must retain exactly two attachment points")
    for atom in endpoints:
        for neighbour in atom.GetNeighbors():
            neighbour.SetAtomicNum(6)
    stereo_intact = any(b.GetBondType() == Chem.BondType.DOUBLE and b.GetStereo() != Chem.BondStereo.STEREONONE for b in aromatic.GetBonds())
    if require_stereo and not stereo_intact:
        raise ValueError("Stereo was lost while normalizing the analogue graph; aborting rather than accepting a structure-only match")
    return target.HasSubstructMatch(aromatic.GetMol(), useChirality=require_stereo)


def comonomer_diyl(record: dict) -> str:
    reference = PUBCHEM_COMONOMERS[record["comonomer"]]
    if reference.get("precursor_kind") == "dibromo_analogue":
        return diyl_from_dibromo(reference["smiles"])
    return diyl_from_distannyl(reference["smiles"])


def validate_record(record: dict) -> dict:
    smiles = record["smiles"]
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return {"entity_id": record["entity_id"], "ok": False, "reason": "unparseable"}
    expected = parse_formula(record["expected_formula"])
    counts = atom_counts(mol)
    rings = ring_sizes(mol)
    formula_from_monomer = comonomer_diyl(record)
    comonomer_query = Chem.MolFromSmarts(formula_from_monomer)
    reference = PUBCHEM_COMONOMERS[record["comonomer"]]
    required_stereochemistry = record.get("expected_cip_stereochemistry", [])
    present_stereochemistry = []
    if required_stereochemistry:
        Chem.AssignStereochemistry(mol, cleanIt=False, force=True)
        rdCIPLabeler.AssignCIPLabels(mol)
        present_stereochemistry = sorted(
            bond.GetProp("_CIPCode") for bond in mol.GetBonds()
            if bond.GetBondType() == Chem.BondType.DOUBLE and bond.HasProp("_CIPCode")
        )
    # The E-dibromo reference is already represented as a two-endpoint bridge
    # by comonomer_diyl. It is not used as a substitute for the actual stannyl route.
    template = formula_from_monomer if reference.get("precursor_kind") == "dibromo_analogue" else None
    identity_ok = pubchem_comonomer_match(mol, comonomer_query, template, bool(required_stereochemistry))
    missing_local_evidence = [source["local_pdf"] for source in record.get("sources", []) if source.get("local_pdf") and not (ROOT / source["local_pdf"]).is_file()]
    checks = {
        "parse": True,
        "expected_formula_match": counts == expected,
        "ring_size_multiset_match": rings == record["expected_ring_sizes"],
        "pubchem_comonomer_graph_match": bool(identity_ok),
        "wildcard_count_is_two": sum(atom.GetAtomicNum() == 0 for atom in mol.GetAtoms()) == 2,
        "local_evidence_files_present": not missing_local_evidence,
    }
    if required_stereochemistry:
        checks["required_cip_stereochemistry_match"] = present_stereochemistry == sorted(required_stereochemistry)
    # All records require formula, graph, topology and local evidence;
    # a graph match alone or a standalone E label explicitly does not suffice.
    return {
        "entity_id": record["entity_id"],
        "ok": all(checks.values()),
        "checks": checks,
        "computed_formula": rdMolDescriptors.CalcMolFormula(mol),
        "computed_ring_sizes": rings,
        "canonical_smiles": Chem.MolToSmiles(mol, canonical=True, isomericSmiles=True),
        "required_cip_stereochemistry": required_stereochemistry,
        "present_cip_double_bond_stereochemistry": present_stereochemistry,
        "comonomer_reference": {
            **reference,
            "derived_diyl": formula_from_monomer,
        },
    }


def build_registry_record(record: dict, validation: dict) -> dict:
    output = {key: copy.deepcopy(value) for key, value in record.items() if key not in {"expected_formula", "expected_ring_sizes", "expected_cip_stereochemistry", "comonomer", "sources"}}
    output["canonical_smiles"] = validation["canonical_smiles"]
    output["source_type"] = "expert_curated"
    output["review_status"] = record.get("review_status", "pending_literature_verification")
    output["provenance"] = {
        "curator": "SciMaster",
        "curated_at": NOW,
        "basis": "repeat unit assembled from primary-literature monomer identities; PubChem comonomer graph matched with RDKit",
        "source_anchors": record["sources"],
        "identity_validation": validation,
    }
    return output


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="validate and report without changing structures.json")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    registry = load_registry()
    records = registry.setdefault("structures", [])
    by_id = {str(record.get("entity_id")): record for record in records if isinstance(record, dict)}
    validations = [validate_record(record) for record in RECORDS]
    report = {
        "schema_version": "1.0",
        "checked_at": NOW,
        "dry_run": args.dry_run,
        "registry_path": str(STRUCTURES_PATH),
        "before_count": len(records),
        "checks": validations,
    }
    for validation in validations:
        print(json.dumps(validation, ensure_ascii=False))
    if not all(item["ok"] for item in validations):
        print("ABORT: an identity check failed; registry unchanged", file=sys.stderr)
        report["outcome"] = "validation_failed"
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    to_add = []
    metadata_updates = []
    for record, validation in zip(RECORDS, validations):
        entity_id = record["entity_id"]
        if entity_id in by_id:
            existing_smiles = by_id[entity_id].get("smiles")
            if existing_smiles != record["smiles"]:
                print(f"ABORT: {entity_id} exists with a different SMILES; review conflict manually", file=sys.stderr)
                report["outcome"] = "conflicting_existing_record"
                return 1
            # Never rewrite SMILES, formula verification, or provenance behind
            # the keeper's back. Only this importer's non-structural metadata
            # may be synchronized for an already validated identical record.
            for key in ("aliases", "canonical_name", "source_scope", "side_chain_representation", "structure_role", "note"):
                if key in record and by_id[entity_id].get(key) != record[key]:
                    metadata_updates.append(entity_id)
                    if not args.dry_run:
                        by_id[entity_id][key] = copy.deepcopy(record[key])
            # Append new literature anchors while retaining existing curator,
            # review and value-provenance records verbatim.
            provenance = by_id[entity_id].get("provenance", {})
            anchors = provenance.get("source_anchors", [])
            existing_anchor_keys = {(str(anchor.get("doi", "")).lower(), anchor.get("locator")) for anchor in anchors}
            for source in record["sources"]:
                anchor_key = (str(source.get("doi", "")).lower(), source.get("locator"))
                if anchor_key not in existing_anchor_keys:
                    metadata_updates.append(entity_id)
                    if not args.dry_run:
                        anchors.append(copy.deepcopy(source))
                        provenance["source_anchors"] = anchors
                        by_id[entity_id]["provenance"] = provenance
            report.setdefault("unchanged", []).append(entity_id)
            continue
        to_add.append(build_registry_record(record, validation))
    report["to_add"] = [record["entity_id"] for record in to_add]
    report["metadata_updates"] = sorted(set(metadata_updates))
    report["after_count"] = len(records) + len(to_add)

    report["outcome"] = "dry_run_validated" if args.dry_run else ("changed" if to_add or metadata_updates else "unchanged")
    if not args.dry_run:
        if to_add or metadata_updates:
            records.extend(to_add)
            if to_add:
                registry["_dpp_backfill_run"] = {
                    "added": [record["entity_id"] for record in to_add],
                    "at": NOW,
                    "identity_method": "formula + ring-size + PubChem comonomer graph match",
                }
            save_registry(registry)
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "outcome": report["outcome"],
        "before": report["before_count"],
        "to_add": report["to_add"],
        "metadata_updates": report["metadata_updates"],
        "after": report["after_count"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
