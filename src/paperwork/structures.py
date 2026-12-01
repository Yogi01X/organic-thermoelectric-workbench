"""Structure-layer registry and read-only runtime projection helpers.

The registry is the only place where a machine-readable structure is curated.
The dashboard reads the generated depiction registry; it never imports RDKit at
runtime.  Review actions update only this registry and deliberately leave the
HORATES observations untouched.
"""
from __future__ import annotations

import copy
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from .cli import WORKBENCH_ROOT


STRUCTURES_PATH = WORKBENCH_ROOT / "data" / "curation" / "structures.json"
DEPICTIONS_PATH = WORKBENCH_ROOT / "data" / "science" / "depictions.json"
SOURCE_TYPES = {"expert_curated", "literature_extracted", "paper_figure_crop"}
REVIEW_STATUSES = {"pending_literature_verification", "verified", "rejected"}


def structure_source_label(source_type: object, review_status: object) -> str:
    """Describe origin and current review state without contradictory labels."""
    source = str(source_type or "")
    status = str(review_status or "pending_literature_verification")
    if source == "expert_curated":
        if status == "verified":
            return "Expert-curated structure · literature verified"
        if status == "rejected":
            return "Expert-curated candidate · rejected"
        return "Expert-curated candidate · literature verification pending"
    if source == "literature_extracted":
        return "Literature-extracted · paper / figure / page linked"
    if source == "paper_figure_crop":
        return "Paper figure crop · encoding pending"
    return "No machine-readable structure record yet"


def _normalise(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).lower()
    return re.sub(r"[^a-z0-9]+", "", text)


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_registry() -> dict:
    if not STRUCTURES_PATH.exists():
        return {"schema_version": "1.0", "structures": [], "to_encode": []}
    try:
        payload = json.loads(STRUCTURES_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"schema_version": "1.0", "structures": [], "to_encode": []}
    if not isinstance(payload, dict):
        return {"schema_version": "1.0", "structures": [], "to_encode": []}
    payload.setdefault("structures", [])
    payload.setdefault("to_encode", [])
    return payload


def structure_records() -> list[dict]:
    payload = load_registry()
    return [item for item in payload.get("structures", []) if isinstance(item, dict)]


def dopant_records() -> list[dict]:
    return [item for item in structure_records() if item.get("kind") == "dopant"]


def resolve_dopants(value: object) -> list[dict]:
    """Resolve registry aliases token-by-token; never silently drop a token.

    Composite cells such as ``F4-TCNQ, F6-TCNNQ, CN6-CP, Mo(tfd-COCF3)3`` must
    surface every component.  Tokens that match nothing are returned as
    explicit ``unresolved`` marker entries so downstream views can show a
    partial resolution instead of a silently truncated dopant list.
    """
    raw = str(value or "").strip()
    if not raw:
        return []
    normalised = _normalise(raw)
    # Prefer exact alias matches and explicit condition tokens.  Short aliases
    # such as ``O2`` must not be found merely because they occur inside a
    # longer word or solvent name.
    token_pairs = [
        (token.strip(), _normalise(token))
        for token in re.split(r"\s*(?:\+|/|;|,|:|\band\b)\s*", raw, flags=re.I)
        if _normalise(token)
    ]
    tokens = {key for _, key in token_pairs}
    matches: list[dict] = []
    matched_keys: list[set] = []
    for record in sorted(dopant_records(), key=lambda item: len(str(item.get("canonical_name", ""))), reverse=True):
        aliases = [record.get("canonical_name"), *(record.get("aliases") or [])]
        alias_keys = {_normalise(alias) for alias in aliases if alias}
        exact = normalised in alias_keys or bool(alias_keys.intersection(tokens))
        # Composite labels may include a concentration or a counter-ion.  Only
        # use substring matching for sufficiently distinctive aliases.
        embedded = any(len(key) >= 4 and key in normalised for key in alias_keys)
        if exact or embedded:
            matches.append(
                {
                    "entity_id": record.get("entity_id"),
                    "canonical_name": record.get("canonical_name"),
                    "source_type": record.get("source_type"),
                    "review_status": record.get("review_status"),
                }
            )
            matched_keys.append(alias_keys)
    unique: dict[str, dict] = {}
    for item in matches:
        if item.get("entity_id"):
            unique[str(item["entity_id"])] = item
    resolved = list(unique.values())

    # Token-level audit: a token counts as resolved only if it exactly equals
    # an alias of a matched record or contains one as a distinctive substring.
    def _token_resolved(key: str) -> bool:
        for alias_keys in matched_keys:
            if key in alias_keys:
                return True
            if any(len(alias) >= 4 and alias in key for alias in alias_keys):
                return True
        return False

    # The whole-cell exact match covers single-token cells already; audit only
    # genuine multi-token cells so "FeCl3 in nitromethane" stays quiet.
    if len(token_pairs) > 1:
        for token_text, key in token_pairs:
            if not _token_resolved(key):
                resolved.append(
                    {
                        "entity_id": f"unresolved:{key}",
                        "canonical_name": token_text,
                        "source_type": None,
                        "review_status": "unresolved",
                        "partial_resolution": True,
                    }
                )
    return resolved


def save_registry(payload: dict) -> None:
    STRUCTURES_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = STRUCTURES_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(STRUCTURES_PATH)


def find_structure_record(entity: dict | str, records: list[dict] | None = None) -> dict | None:
    """Find an exact or conservative name/alias match for an entity."""
    records = structure_records() if records is None else records
    entity_id = str(entity if isinstance(entity, str) else entity.get("entity_id", ""))
    if not entity_id:
        return None
    for record in records:
        if str(record.get("entity_id", "")) == entity_id:
            return record

    if isinstance(entity, str):
        candidates = [entity_id.rsplit(":", 1)[-1]]
    else:
        candidates = [entity.get("canonical_name"), entity.get("abbreviation"), entity_id.rsplit(":", 1)[-1]]
        candidates.extend(entity.get("aliases", []) or [])
    keys = {_normalise(item) for item in candidates if item}
    for record in records:
        aliases = [record.get("canonical_name"), *(record.get("aliases", []) or []), record.get("entity_id", "").rsplit(":", 1)[-1]]
        if keys.intersection({_normalise(item) for item in aliases if item}):
            return record

    # Formulation-level HORATES entities inherit a known repeat unit only when
    # the material name explicitly contains that family name.
    canonical = _normalise(entity.get("canonical_name", "") if isinstance(entity, dict) else entity_id)
    if "dpp" in canonical:
        return None
    for record in records:
        record_name = _normalise(record.get("canonical_name", ""))
        if record.get("kind") == "material" and record_name and record_name in canonical and len(record_name) >= 4 and "dpp" not in record_name:
            return record
    return None


def source_scope_matches(record: dict, material_name: object, dois: object) -> bool:
    """Resolve source-scoped structures only for explicit name + DOI rules.

    A registry without source_scope retains its conservative name/alias
    behaviour. For a scoped record, a generic alias alone is never sufficient:
    every supplied DOI must be in the applicable alias rule.
    """
    scope = record.get("source_scope")
    if not isinstance(scope, dict) or scope.get("mode") != "name_and_doi_allowlist":
        return True
    name_key = _normalise(material_name)
    doi_keys = {str(doi).strip().lower() for doi in (dois if isinstance(dois, list) else []) if str(doi).strip()}
    if not name_key or not doi_keys:
        return False
    for rule in scope.get("rules", []) or []:
        aliases = {_normalise(alias) for alias in rule.get("aliases", []) or []}
        allowed_dois = {str(doi).strip().lower() for doi in rule.get("dois", []) or []}
        if name_key in aliases and doi_keys.issubset(allowed_dois):
            return True
    return False


def depiction_for(entity_id: str) -> dict | None:
    if not DEPICTIONS_PATH.exists():
        return None
    try:
        payload = json.loads(DEPICTIONS_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    records = payload.get("records", {}) if isinstance(payload, dict) else {}
    value = records.get(entity_id)
    return value if isinstance(value, dict) else None


def update_review_status(entity_id: str, status: str, note: str | None = None) -> dict:
    if status not in REVIEW_STATUSES:
        raise ValueError(f"unsupported structure review status: {status}")
    payload = load_registry()
    record = next((item for item in payload.get("structures", []) if item.get("entity_id") == entity_id), None)
    if record is None:
        raise FileNotFoundError(f"structure record not found: {entity_id}")
    record["review_status"] = status
    review = record.setdefault("review", {})
    review["reviewed_at"] = _now()
    if note:
        review["note"] = str(note)
    save_registry(payload)
    return copy.deepcopy(record)


def sync_to_encode(entities: list[dict]) -> int:
    """Keep the explicit queue complete without inventing any structure."""
    payload = load_registry()
    records = [item for item in payload.get("structures", []) if isinstance(item, dict)]
    record_ids = {str(item.get("entity_id")) for item in records}
    queue = [item for item in payload.get("to_encode", []) if isinstance(item, dict)]
    queue_by_id = {str(item.get("entity_id")): item for item in queue if item.get("entity_id")}
    for entity in entities:
        entity_id = str(entity.get("entity_id", ""))
        if not entity_id or entity_id in record_ids or entity.get("entity_type") not in {"polymer", "material"}:
            continue
        structure = entity.get("structure", {}) or {}
        if structure.get("smiles"):
            continue
        queue_by_id.setdefault(
            entity_id,
            {
                "entity_id": entity_id,
                "canonical_name": entity.get("canonical_name"),
                "kind": "material",
                "smiles": None,
                "reason": "Material entity has no curated machine-readable structure; do not infer from the label.",
                "review_status": "pending_literature_verification",
            },
        )
    payload["to_encode"] = sorted(queue_by_id.values(), key=lambda item: str(item.get("entity_id", "")))
    save_registry(payload)
    return len(payload["to_encode"])


def project_structure(entity: dict, records: list[dict] | None = None) -> None:
    """Merge registry/depicition fields into one materialized entity in place."""
    records = structure_records() if records is None else records
    current = entity.setdefault("structure", {})
    record = find_structure_record(entity, records)
    if record is None:
        current.setdefault("review_status", "pending_literature_verification")
        if current.get("structure_image"):
            current["source_type"] = "paper_figure_crop"
            source = current.setdefault("structure_source", {})
            source["legacy_source_type"] = source.get("source_type")
            source["source_type"] = "paper_figure_crop"
            source["review_status"] = current["review_status"]
        else:
            # No structure has been asserted for this material label. Keep the
            # field explicit without inventing an allowed source category.
            current.setdefault("source_type", None)
        return

    scope = record.get("source_scope")
    scoped = isinstance(scope, dict) and scope.get("mode") == "name_and_doi_allowlist"
    supported_count = 0
    unresolved_count = 0
    if scoped:
        # Put the DOI-specific decision on every observation, not merely on the
        # aggregated name. This is what prevents side-chain extrapolation when
        # different papers use the same polymer abbreviation.
        for property_entry in entity.get("properties", []) or []:
            for observation in property_entry.get("observations", []) or []:
                dois = (observation.get("source_anchor") or {}).get("doi") or []
                if source_scope_matches(record, entity.get("canonical_name"), dois):
                    observation["structure_record_id"] = record.get("entity_id")
                    observation["structure_resolution"] = "name_and_doi_allowlist_match"
                    supported_count += 1
                else:
                    observation["structure_resolution"] = "same_name_source_not_verified"
                    unresolved_count += 1
        current["source_scope"] = {
            **copy.deepcopy(scope),
            "supported_observation_count": supported_count,
            "unresolved_observation_count": unresolved_count,
        }
        if supported_count == 0:
            current["smiles"] = None
            current["canonical_smiles"] = None
            current["status"] = "not_encoded"
            current["candidate_structure_record_id"] = record.get("entity_id")
            current["candidate_structure_note"] = scope.get("note")
            source = current.setdefault("structure_source", {})
            source["candidate_structure_provenance"] = copy.deepcopy(record.get("provenance", {}))
            return

    current["smiles"] = record.get("smiles")
    current["canonical_smiles"] = record.get("canonical_smiles")
    current["source_type"] = record.get("source_type")
    current["review_status"] = record.get("review_status")
    current["provenance"] = copy.deepcopy(record.get("provenance", {}))
    current["structure_record_id"] = record.get("entity_id")
    if record.get("structure_role") == "repeat_unit":
        current["repeat_unit"] = record.get("repeat_unit") or record.get("note")
    if record.get("structure_role"):
        current["structure_role"] = record.get("structure_role")
    if record.get("side_chain_representation"):
        current["side_chain_representation"] = record.get("side_chain_representation")
    if record.get("note"):
        current["curation_note"] = record.get("note")

    depiction = depiction_for(str(record.get("entity_id", ""))) or {}
    current["rdkit_validated"] = depiction.get("valid") if depiction else None
    current["depiction_key"] = record.get("entity_id")
    if depiction.get("canonical_smiles"):
        current["canonical_smiles"] = depiction.get("canonical_smiles")
    if depiction.get("valid") and depiction.get("svg"):
        current["status"] = "encoded_source_scoped" if scoped and unresolved_count else "encoded"
    elif current.get("structure_image"):
        current["status"] = "paper_structure_pending_curation"
    else:
        current["status"] = "not_encoded"

    source = current.setdefault("structure_source", {})
    source["source_type"] = record.get("source_type")
    source["review_status"] = record.get("review_status")
    source["provenance"] = copy.deepcopy(record.get("provenance", {}))
    if record.get("source_type") == "literature_extracted":
        source["source_anchor"] = copy.deepcopy((record.get("provenance") or {}).get("source_anchor", {}))
    if record.get("source_type") == "paper_figure_crop":
        source["image_path"] = (record.get("provenance") or {}).get("image_path")


def apply_structure_layer(entities: list[dict]) -> list[dict]:
    records = structure_records()
    result = copy.deepcopy(entities)
    for entity in result:
        project_structure(entity, records)
    return result
