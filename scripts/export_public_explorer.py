"""Export the approved public Organic Thermoelectric Database snapshot.

The exporter reads the current canonical records and the Workbench's read-only
material/pairing projection. It writes an inline sanitized snapshot into the
interactive HTML page and sanitized offline SVG depictions. Standalone JSON/CSV
assets, raw papers, review queues, source text and local paths are deliberately
outside the public delivery.

Run: python scripts/export_public_explorer.py
Check generated data without writing: python scripts/export_public_explorer.py --check
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, OrderedDict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_DIR = ROOT / "docs" / "explorer"
DATA_DIR = PUBLIC_DIR / "data"
DEPICTION_DIR = PUBLIC_DIR / "depictions"
OBSERVATIONS_PATH = ROOT / "data" / "science" / "horates_observations.jsonl"
ENTITIES_PATH = ROOT / "data" / "science" / "entities.jsonl"
FAMILIES_PATH = ROOT / "data" / "curation" / "material_families.json"
STRUCTURES_PATH = ROOT / "data" / "curation" / "structures.json"
DEPICTIONS_PATH = ROOT / "data" / "science" / "depictions.json"

EXPECTED_COUNTS = {"observations": 869, "materials": 175, "structures": 64, "plot_pairs": 226, "depictions": 36}
EXPECTED_VALUE_STATES = {"numeric": 850, "nonnumeric": 19}
PUBLIC_SCHEMA_VERSION = "3.0"
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$", re.IGNORECASE)
PRIVATE_KEYS = {
    "source_path", "managed_path", "image_path", "file_path", "local_pdf",
    "local_source_extract", "text_quote", "condition_quote", "reference",
    "zotero_sources", "review_tasks", "to_encode", "credentials", "password",
}
CONDITION_KEYS = (
    "polymer", "solvent_polymer", "processing_method_polymer", "dopant",
    "solvent_dopant", "processing_method_solvent", "additive_or_charge",
    "doping_method", "doping_sequence", "dopant_per_polymer_monomer",
    "dopant_ratio_raw", "form_of_sample", "orientation", "thermal_history",
    "atmosphere_of_te_measurement",
)
ANCHOR_KEYS = (
    "dataset", "record_id", "source_id", "doi",
    "page", "pdf_page", "printed_page", "figure_id", "panel", "table_id",
    "coordinate_status",
)
PUBLIC_LABELS = {
    "HORATES": "Literature records",
    "candidate_from_HORATES": "candidate_from_literature",
    "imported_from_HORATES_workbook": "imported_pending_source_review",
    "reported_in_HORATES_workbook": "reported_in_source_record",
    "Geometry is explicitly stated by the HORATES property label.": "Geometry is stated by the source property label.",
    "legacy_workbook_record_only": "legacy_source_record_only",
    "No valid dopant entry in the workbook": "No valid dopant entry in the source record",
    "Workbook entry was truncated at parentheses and completed": "The source entry was truncated at parentheses and completed",
}
PUBLIC_ID_PREFIXES = (
    ("material:horates:", "material:literature:"),
    ("material-family:horates:", "material-family:literature:"),
    ("geometry:horates:", "geometry:literature:"),
    ("horates_obs_", "lit_obs_"),
)


def read_jsonl(path: Path) -> list[dict]:
    records = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError(f"Expected an object at {path.name}:{line_number}")
        records.append(value)
    return records


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def public_identity(value: Any) -> Any:
    """Project internal source labels and identifiers at the export boundary."""
    if isinstance(value, dict):
        return {key: public_identity(item) for key, item in value.items()}
    if isinstance(value, list):
        return [public_identity(item) for item in value]
    if isinstance(value, str):
        if value in PUBLIC_LABELS:
            return PUBLIC_LABELS[value]
        if value.startswith("horates:"):
            return "record_" + sha256_bytes(value.encode("utf-8"))[:20]
        for internal, public in PUBLIC_ID_PREFIXES:
            if value.startswith(internal):
                return public + value[len(internal):]
    return value


def source_hash(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def normalize_name(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).lower()
    return re.sub(r"[^a-z0-9]+", "", text)


def slug(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:90] or "unnamed"


def valid_dois(value: object) -> list[str]:
    values = value if isinstance(value, list) else [value]
    result: list[str] = []
    for item in values:
        text = str(item or "").strip()
        text = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", text, flags=re.IGNORECASE)
        if not DOI_RE.fullmatch(text):
            continue
        if text not in result:
            result.append(text)
    return result


def raw_material_name(observation: dict) -> str | None:
    value = (observation.get("sample") or {}).get("polymer") or (observation.get("condition") or {}).get("polymer")
    if value in (None, "", "--"):
        return None
    text = str(value).strip()
    return text if text.strip(" -—–") else None


def temperature_state(observation: dict) -> str:
    temperatures = observation.get("temperature_kelvins") or []
    if len(temperatures) == 1:
        return "single_explicit"
    if len(temperatures) > 1:
        return "multiple_explicit"
    raw = observation.get("temperature_raw")
    return "raw_not_parsed" if raw not in (None, "", "--") else "not_recorded"


def finite_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    text = str(value or "").strip().replace("−", "-").replace("×", "x")
    scientific = re.search(r"([-+]?\d+(?:\.\d+)?)\s*x\s*10\s*\^?\s*(-?\d+)", text, flags=re.I)
    if scientific:
        number = float(scientific.group(1)) * (10 ** int(scientific.group(2)))
        return number if math.isfinite(number) else None
    match = re.search(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", text)
    if not match:
        return None
    number = float(match.group(0))
    return number if math.isfinite(number) else None


def observation_number(observation: dict) -> float | None:
    """Match _adapt_observation followed by the Workbench numeric parser."""
    value = observation.get("value")
    if value is None:
        value = observation.get("value_raw")
    return finite_number(value)


def clean_aux(value: Any, depth: int = 0) -> Any:
    """Copy small scientific QA/pairing values without private annotations."""
    if depth > 8:
        raise ValueError("Public auxiliary value is too deeply nested")
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, list):
        return [clean_aux(item, depth + 1) for item in value]
    if isinstance(value, dict):
        return {
            str(key): clean_aux(item, depth + 1)
            for key, item in value.items()
            if str(key).lower() not in PRIVATE_KEYS and not str(key).lower().endswith("_path")
        }
    raise ValueError(f"Unsupported public value type: {type(value).__name__}")


def safe_anchor(observation: dict) -> dict:
    from paperwork.entities import reviewed_text_anchor

    anchor = observation.get("source_anchor") or {}
    reviewed = reviewed_text_anchor(observation, anchor)
    if reviewed:
        anchor = {**anchor, **reviewed}
    source = observation.get("source") or {}
    figure = anchor.get("figure_id", anchor.get("figure"))
    table = anchor.get("table_id", anchor.get("table"))
    values = {
        "dataset": anchor.get("dataset", observation.get("dataset")),
        "record_id": observation.get("record_id") or anchor.get("record_id"),
        "source_id": anchor.get("source_id"),
        "doi": valid_dois(source.get("doi", anchor.get("doi", []))),
        "page": anchor.get("page"),
        "pdf_page": anchor.get("pdf_page"),
        "printed_page": anchor.get("printed_page"),
        "figure_id": figure,
        "panel": anchor.get("panel"),
        "table_id": table,
        "coordinate_status": anchor.get("coordinate_status"),
    }
    if values["coordinate_status"] == "workbook_row_only":
        values["coordinate_status"] = "paper_doi_only" if values["doi"] else "paper_locator_unavailable"
    return {key: clean_aux(values.get(key)) for key in ANCHOR_KEYS}


def safe_condition(value: object) -> dict:
    condition = value if isinstance(value, dict) else {}
    return {key: clean_aux(condition.get(key)) for key in CONDITION_KEYS if key in condition}


def safe_sample(value: object) -> dict:
    sample = value if isinstance(value, dict) else {}
    return {
        key: clean_aux(sample.get(key))
        for key in ("polymer", "form", "orientation", "structure_entity_id")
        if key in sample
    }


def material_identity(entity: dict | None) -> dict | None:
    if entity is None:
        return None
    return {"entity_id": entity.get("entity_id"), "canonical_name": entity.get("canonical_name")}


def public_observation(observation: dict, entity: dict | None) -> dict:
    value = observation.get("value")
    parsed_value = observation_number(observation)
    result = {
        "observation_id": observation.get("observation_id"),
        "schema_version": observation.get("schema_version"),
        "dataset": observation.get("dataset"),
        "dataset_type": observation.get("dataset_type"),
        "record_id": observation.get("record_id"),
        "material": material_identity(entity),
        "sample": safe_sample(observation.get("sample")),
        "sample_condition_id": observation.get("sample_condition_id"),
        "property_id": observation.get("property_id"),
        "property": observation.get("property"),
        "property_label_in_source": observation.get("property_label_in_source"),
        "geometry": observation.get("geometry"),
        "value_raw": observation.get("value_raw"),
        "value": value,
        "parsed_value": parsed_value,
        "value_state": "numeric" if parsed_value is not None else "nonnumeric",
        "uncertainty": observation.get("uncertainty"),
        "value_low": observation.get("value_low"),
        "value_high": observation.get("value_high"),
        "value_parse_kind": observation.get("value_parse_kind"),
        "value_cleaned": observation.get("value_cleaned"),
        "value_parse_flags": clean_aux(observation.get("value_parse_flags") or []),
        "unit": observation.get("unit"),
        "temperature_raw": observation.get("temperature_raw"),
        "temperature_kelvins": clean_aux(observation.get("temperature_kelvins") or []),
        "temperature_state": temperature_state(observation),
        "method_raw": observation.get("method_raw"),
        "determination_method": observation.get("determination_method"),
        "value_basis": observation.get("value_basis"),
        "condition": safe_condition(observation.get("condition")),
        "value_type": observation.get("value_type"),
        "legacy_value_type": observation.get("legacy_value_type"),
        "quality_status": observation.get("quality_status"),
        "quality_flags": clean_aux(observation.get("quality_flags") or []),
        "physical_checks": clean_aux(observation.get("physical_checks") or []),
        "physical_check_refs": clean_aux(observation.get("physical_check_refs") or []),
        "review_status": observation.get("review_status"),
        "pairing_status": observation.get("pairing_status"),
        "pairing_evidence": clean_aux(observation.get("pairing_evidence")),
        "source_anchor": safe_anchor(observation),
    }
    if not result["observation_id"] or not result["record_id"]:
        raise ValueError("Every public observation needs observation and record IDs")
    return result


def pair_observation(observation: dict, number: float) -> dict:
    """Sanitize one endpoint of the Workbench's adapted pair payload."""
    geometry = observation.get("device_geometry")
    return {
        "observation_id": observation.get("observation_id"),
        "record_id": observation.get("record_id"),
        "dataset": observation.get("dataset"),
        "dataset_type": observation.get("dataset_type"),
        "value_raw": observation.get("value_raw"),
        "value": clean_aux(observation.get("value")),
        "parsed_value": number,
        "value_state": "numeric",
        "uncertainty": observation.get("uncertainty"),
        "unit": observation.get("unit"),
        "condition_text": observation.get("condition"),
        "condition_fields": clean_aux(observation.get("condition_fields") or []),
        "condition_status": observation.get("condition_status"),
        "method": observation.get("method"),
        "determination_method": observation.get("determination_method"),
        "value_basis": observation.get("value_basis"),
        "temperature_raw": observation.get("temperature_raw"),
        "temperature_kelvins": clean_aux(observation.get("temperature_kelvins") or []),
        "temperature_state": temperature_state(observation),
        "device_geometry": clean_aux(geometry) if isinstance(geometry, dict) else None,
        "value_type": observation.get("value_type"),
        "quality_status": observation.get("quality_status") or "unverified",
        "quality_flags": clean_aux(observation.get("quality_flags") or []),
        "review_status": observation.get("review_status"),
        "source_anchor": safe_anchor(observation),
    }


def build_plot_pairs(entities: list[dict], canonical_observations: list[dict], canonical_entity_by_observation: dict[str, str | None] | None = None) -> list[dict]:
    """Reproduce property_view._paired_chart_group without retaining its HTML.

    For each material + record ID, the last finite numeric observation for each
    transport property is retained. Independent extrema are never paired and no
    power factor is calculated. Canonical observation IDs are restored using
    the same numeric parsing and last-observation rule as the Workbench. When
    identical candidates exist, source order and resolved material identity
    select the same endpoint; original values remain separate from coordinates.
    """
    from paperwork.quality import EXCLUDED_PAIR_STATES, MATCHED_PAIR_STATES, PAIR_EVIDENCE_LABELS, transport_pair_status

    grouped: OrderedDict[tuple[str, str], dict] = OrderedDict()
    for entity in entities:
        entity_id = str(entity.get("entity_id") or "")
        for prop in entity.get("properties", []) or []:
            property_id = str(prop.get("property_id") or "")
            if property_id not in {"electrical_conductivity", "seebeck_coefficient"}:
                continue
            for observation in prop.get("observations", []) or []:
                record_id = observation.get("record_id") or (observation.get("source_anchor") or {}).get("record_id")
                number = observation_number(observation)
                if not record_id or number is None:
                    continue
                key = (entity_id, str(record_id))
                record = grouped.setdefault(key, {"entity": entity, "record_id": str(record_id)})
                record[property_id] = {"observation": observation, "number": number}

    pairs = []
    for (entity_id, record_id), record in grouped.items():
        sigma = record.get("electrical_conductivity")
        seebeck = record.get("seebeck_coefficient")
        if not sigma or not seebeck:
            continue
        entity = record["entity"]
        pair_id = "pair_" + sha256_bytes(f"{entity_id}\0{record_id}".encode("utf-8"))[:16]
        pairs.append({
            "pair_id": pair_id,
            "pairing": "same_material_same_record",
            "entity_id": entity_id,
            "material_name": entity.get("canonical_name") or entity_id,
            "record_id": record_id,
            "conductivity": pair_observation(sigma["observation"], sigma["number"]),
            "seebeck": pair_observation(seebeck["observation"], seebeck["number"]),
        })

    for pair in pairs:
        entity_id = str(pair["entity_id"])
        source_observations = {}
        for property_id, endpoint_key in (("electrical_conductivity", "conductivity"), ("seebeck_coefficient", "seebeck")):
            endpoint = pair[endpoint_key]
            candidates = []
            for observation in canonical_observations:
                if canonical_entity_by_observation is not None and canonical_entity_by_observation.get(str(observation.get("observation_id"))) != entity_id:
                    continue
                if observation.get("record_id") != pair["record_id"] or observation.get("property_id") != property_id:
                    continue
                if observation_number(observation) != endpoint["parsed_value"] or observation.get("unit") != endpoint.get("unit"):
                    continue
                if endpoint.get("value_raw") is not None and endpoint.get("value_raw") != observation.get("value_raw"):
                    continue
                if endpoint.get("method") != observation.get("method_raw") or endpoint.get("temperature_raw") != observation.get("temperature_raw"):
                    continue
                candidates.append(observation)
            if candidates:
                selected = candidates[-1]
                endpoint["observation_id"] = selected.get("observation_id")
                source_observations[endpoint_key] = selected
                for field in ("sample_condition_id", "pairing_status"):
                    if selected.get(field):
                        endpoint[field] = selected[field]
                locator = (selected.get("pairing_evidence") or {}).get("locator")
                if locator:
                    endpoint["pairing_locator"] = clean_aux(locator)
        status = transport_pair_status(source_observations.get("conductivity", {}), source_observations.get("seebeck", {}))
        pair["evidence"] = {
            "status": status,
            "label": PAIR_EVIDENCE_LABELS[status],
            "excluded": status in EXCLUDED_PAIR_STATES,
            "matched": status in MATCHED_PAIR_STATES,
        }
    return pairs


def collect_dois(value: Any) -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).lower() in {"doi", "dois"}:
                for doi in valid_dois(item):
                    if doi not in found:
                        found.append(doi)
            elif str(key).lower() not in PRIVATE_KEYS:
                for doi in collect_dois(item):
                    if doi not in found:
                        found.append(doi)
    elif isinstance(value, list):
        for item in value:
            for doi in collect_dois(item):
                if doi not in found:
                    found.append(doi)
    return found


def depiction_filename(entity_id: str) -> str:
    return f"structure-{slug(entity_id)}-{sha256_bytes(entity_id.encode('utf-8'))[:10]}.svg"


def sanitize_svg(text: object) -> bytes:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Depiction is not nonempty SVG text")
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", text, flags=re.I):
        raise ValueError("DTD/entity declarations are not allowed in public SVG")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise ValueError(f"Invalid depiction XML: {error}") from error
    if root.tag.rsplit("}", 1)[-1].lower() != "svg":
        raise ValueError("Depiction root is not SVG")
    forbidden_elements = {"script", "foreignobject", "iframe", "object", "embed", "animate", "animatetransform", "set"}
    for element in root.iter():
        local = element.tag.rsplit("}", 1)[-1].lower()
        if local in forbidden_elements:
            raise ValueError(f"Unsafe SVG element: {local}")
        if local == "style" and re.search(r"url\s*\(|@import|javascript:|expression\s*\(|behavior\s*:", element.text or "", flags=re.I):
            raise ValueError("Unsafe SVG style element")
        for attribute, value in element.attrib.items():
            name = attribute.rsplit("}", 1)[-1].lower()
            if name.startswith("on"):
                raise ValueError(f"Unsafe SVG event handler: {name}")
            if name in {"href", "src"} and value and not value.startswith("#"):
                raise ValueError("External or file links are not allowed in public SVG")
            if name == "style" and re.search(r"url\s*\(|@import|javascript:|expression\s*\(|behavior\s*:", value, flags=re.I):
                raise ValueError("Unsafe SVG inline style")
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    ET.register_namespace("rdkit", "http://www.rdkit.org/xml")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def public_structures() -> tuple[list[dict], dict[str, bytes]]:
    registry = json.loads(STRUCTURES_PATH.read_text(encoding="utf-8"))
    depictions = json.loads(DEPICTIONS_PATH.read_text(encoding="utf-8")).get("records", {})
    records = []
    svg_files: dict[str, bytes] = {}
    for record in registry.get("structures", []) or []:
        entity_id = str(record.get("entity_id") or "")
        depiction = depictions.get(entity_id) or {}
        filename = None
        depiction_hash = None
        if depiction.get("valid") and depiction.get("svg"):
            filename = depiction_filename(public_identity(entity_id))
            svg = sanitize_svg(depiction["svg"])
            svg_files[filename] = svg
            depiction_hash = sha256_bytes(svg)
        formula = record.get("formula_verification")
        public_formula = None
        if isinstance(formula, dict):
            public_formula = {
                key: clean_aux(formula.get(key))
                for key in ("checked", "match", "expected_formula", "computed_formula", "checked_at", "basis")
                if key in formula
            }
        scope = record.get("source_scope")
        public_scope = None
        if isinstance(scope, dict):
            public_scope = {
                "mode": scope.get("mode"),
                "rules": [
                    {"aliases": clean_aux(rule.get("aliases") or []), "dois": valid_dois(rule.get("dois") or [])}
                    for rule in scope.get("rules", []) or [] if isinstance(rule, dict)
                ],
                "note": scope.get("note"),
            }
        provenance = record.get("provenance") or {}
        records.append({
            "entity_id": entity_id,
            "canonical_name": record.get("canonical_name"),
            "kind": record.get("kind"),
            "aliases": clean_aux(record.get("aliases") or []),
            "smiles": record.get("smiles"),
            "canonical_smiles": record.get("canonical_smiles"),
            "note": record.get("note"),
            "structure_role": record.get("structure_role"),
            "side_chain_representation": record.get("side_chain_representation"),
            "source_type": record.get("source_type"),
            "review_status": record.get("review_status"),
            "needs_review": record.get("needs_review"),
            "curation_basis": provenance.get("basis") if isinstance(provenance, dict) else None,
            "source_dois": collect_dois({"provenance": provenance, "source_scope": scope}),
            "source_scope": public_scope,
            "formula_verification": public_formula,
            "depiction": f"./depictions/{filename}" if filename else None,
            "depiction_sha256": depiction_hash,
        })
    records.sort(key=lambda item: (str(item.get("canonical_name") or "").lower(), str(item["entity_id"])))
    return records, svg_files


def audit_public_value(value: Any) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).lower() in PRIVATE_KEYS or str(key).lower().endswith("_path"):
                raise ValueError(f"Private field reached public export: {key}")
            audit_public_value(item)
    elif isinstance(value, list):
        for item in value:
            audit_public_value(item)
    elif isinstance(value, str):
        if re.search(r"(?:\b[A-Za-z]:[\\/]|\\\\|/Users/|/home/|OneDrive|data/(?:raw|normalized)/|source_extracts|\.pdf\b)", value, flags=re.I):
            raise ValueError(f"Private path/document text reached public export: {value[:100]}")


def inline_public_index(payload: object) -> bytes:
    """Embed sanitized JSON without permitting HTML/script termination."""
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)
    serialized = serialized.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    template = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")
    pattern = re.compile(r'(<script type="application/json" id="public-data">).*?(</script>)', re.DOTALL)
    rendered, replacements = pattern.subn(lambda match: match.group(1) + serialized + match.group(2), template)
    if replacements != 1:
        raise ValueError("index.html must contain exactly one inline public-data script")
    return rendered.encode("utf-8")


def expected_generated_files() -> dict[Path, bytes]:
    observations = read_jsonl(OBSERVATIONS_PATH)
    base_entities = read_jsonl(ENTITIES_PATH)

    # Import the same read-only entity projection used by the Workbench. Disable
    # bytecode so exporting never creates files under src/**.
    sys.dont_write_bytecode = True
    src = str(ROOT / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    from paperwork.entities import load_entities  # noqa: E402

    entities = load_entities("polymer", force_refresh=True)
    entity_by_id = {str(entity.get("entity_id")): entity for entity in entities}

    base_lookup: dict[str, str] = {}
    for entity in base_entities:
        candidates = [entity.get("canonical_name"), entity.get("abbreviation"), str(entity.get("entity_id") or "").split(":")[-1]]
        candidates.extend(entity.get("aliases") or [])
        for candidate in candidates:
            key = normalize_name(candidate)
            if key:
                base_lookup[key] = str(entity["entity_id"])

    generated_lookup: dict[str, str] = {}
    base_entity_ids = {str(entity.get("entity_id")) for entity in base_entities}
    for entity in entities:
        entity_id = str(entity.get("entity_id") or "")
        if entity_id in base_entity_ids:
            continue
        candidates = [entity.get("canonical_name"), entity.get("abbreviation"), entity_id.split(":")[-1]]
        for candidate in candidates:
            key = normalize_name(candidate)
            if key:
                generated_lookup.setdefault(key, entity_id)

    def entity_for_observation(observation: dict) -> dict | None:
        name = raw_material_name(observation)
        if not name:
            return None
        key = normalize_name(name)
        entity_id = base_lookup.get(key) or generated_lookup.get(key)
        if entity_id is None:
            dataset = slug(observation.get("dataset") or "HORATES").replace("_", "-")
            entity_id = f"material:{dataset}:{slug(name)}"
        return entity_by_id.get(entity_id)

    public_observations = [public_observation(item, entity_for_observation(item)) for item in observations]
    canonical_entity_by_observation = {
        str(original.get("observation_id")): (exported.get("material") or {}).get("entity_id")
        for original, exported in zip(observations, public_observations)
    }
    pairs = build_plot_pairs(entities, observations, canonical_entity_by_observation)
    unlinked_endpoints = [
        (pair, endpoint)
        for pair in pairs for endpoint in ("conductivity", "seebeck")
        if not pair[endpoint].get("observation_id")
    ]
    if unlinked_endpoints:
        details = "; ".join(f"{pair['material_name']} / {pair['record_id']} / {endpoint}" for pair, endpoint in unlinked_endpoints)
        raise ValueError(f"{len(unlinked_endpoints)} plot endpoints could not be linked to canonical observations: {details}")
    value_states = {
        state: sum(item["value_state"] == state for item in public_observations)
        for state in ("numeric", "nonnumeric")
    }
    if value_states != EXPECTED_VALUE_STATES:
        raise ValueError(f"Workbench numeric parsing changed: expected {EXPECTED_VALUE_STATES}, got {value_states}")
    structures, svg_files = public_structures()

    observation_stats = {
        entity_id: {"count": 0, "properties": set(), "dois": []}
        for entity_id in entity_by_id
    }
    unresolved_count = 0
    for original, exported in zip(observations, public_observations):
        material = exported["material"]
        if material is None:
            unresolved_count += 1
            continue
        stats = observation_stats[str(material["entity_id"])]
        stats["count"] += 1
        stats["properties"].add(str(exported.get("property_id") or "unknown"))
        for doi in exported["source_anchor"]["doi"]:
            if doi not in stats["dois"]:
                stats["dois"].append(doi)
    pair_counts: dict[str, int] = {}
    for pair in pairs:
        pair_counts[pair["entity_id"]] = pair_counts.get(pair["entity_id"], 0) + 1

    materials = []
    for entity in entities:
        entity_id = str(entity["entity_id"])
        stats = observation_stats[entity_id]
        structure = entity.get("structure") or {}
        materials.append({
            "entity_id": entity_id,
            "entity_type": entity.get("entity_type"),
            "canonical_name": entity.get("canonical_name"),
            "abbreviation": entity.get("abbreviation"),
            "aliases": clean_aux(entity.get("aliases") or []),
            "review_status": entity.get("review_status"),
            "material_family": {
                "family_id": entity.get("material_family_id"),
                "canonical_name": entity.get("material_family_name"),
                "granularity": entity.get("material_family_granularity"),
                "review_status": entity.get("material_family_review_status"),
            },
            "observation_count": stats["count"],
            "property_ids": sorted(stats["properties"]),
            "plot_pair_count": pair_counts.get(entity_id, 0),
            "dois": stats["dois"],
            "structure_record_id": structure.get("structure_record_id"),
            "structure_status": structure.get("status"),
            "structure_source_type": structure.get("source_type"),
            "structure_review_status": structure.get("review_status"),
        })
    materials.sort(key=lambda item: (str(item.get("canonical_name") or "").lower(), item["entity_id"]))

    counts = {
        "observations": len(public_observations),
        "materials": len(materials),
        "structures": len(structures),
        "plot_pairs": len(pairs),
        "depictions": len(svg_files),
    }
    if counts != EXPECTED_COUNTS:
        raise ValueError(f"Canonical public counts changed: expected {EXPECTED_COUNTS}, got {counts}")
    dpp_pairs = sum("dpp" in f"{pair['material_name']} {pair['entity_id']}".lower() for pair in pairs)
    if dpp_pairs != 36:
        raise ValueError(f"Expected 36 DPP pairs, got {dpp_pairs}")
    if len({item["observation_id"] for item in public_observations}) != counts["observations"]:
        raise ValueError("Observation IDs are not unique")
    if len({item["pair_id"] for item in pairs}) != counts["plot_pairs"]:
        raise ValueError("Pair IDs are not unique")

    source_hashes = {
        "observations": source_hash(OBSERVATIONS_PATH),
        "entities": source_hash(ENTITIES_PATH),
        "material_families": source_hash(FAMILIES_PATH),
        "structures": source_hash(STRUCTURES_PATH),
        "depictions": source_hash(DEPICTIONS_PATH),
    }
    manifest = {
        "schema_version": PUBLIC_SCHEMA_VERSION,
        "title": "Organic Thermoelectric Database public explorer",
        "read_only": True,
        "counts": counts,
        "value_states": value_states,
        "numeric_parsing": "Workbench-compatible finite-number parsing; original value and value_raw are retained separately from parsed_value.",
        "observations_without_resolved_material": unresolved_count,
        "dpp_plot_pairs": dpp_pairs,
        "pair_evidence_counts": dict(Counter(pair["evidence"]["status"] for pair in pairs)),
        "source_coverage": {
            "with_doi": sum(bool(item["source_anchor"]["doi"]) for item in public_observations),
            "with_page_figure_or_table": sum(
                any(item["source_anchor"].get(key) is not None for key in ("page", "pdf_page", "printed_page", "figure_id", "table_id"))
                for item in public_observations
            ),
            "with_sample_condition_id": sum(bool(item["sample_condition_id"]) for item in public_observations),
        },
        "source_hashes": source_hashes,
        "source_hash_algorithm": "SHA-256",
        "delivery": "inline_interactive_snapshot_no_standalone_data_files",
        "source_attribution": {
            "creator": "HORATES_ITN",
            "title": "Database of Thermoelectric Data for Organic p- and n-Type Materials",
            "year": "2025",
            "doi": "10.5281/zenodo.14866868",
            "license": "CC BY 4.0",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "changes": "Field normalization, public identifier projection, material and pairing links, and inclusion of independently curated records.",
            "endorsement": "No HORATES endorsement is implied.",
        },
        "limitations": [
            "Source page previews and raw source text are not included.",
            "Public record IDs and available paper locators identify observations in this snapshot.",
            "Missing values, temperatures and measurement conditions are not imputed.",
            "Most literature-derived records retain non-verified quality or review states; inspect each record before reuse.",
            "The interactive page contains the sanitized snapshot; standalone bulk-data downloads are not provided.",
        ],
    }
    payloads = {
        "observations.json": {"schema_version": PUBLIC_SCHEMA_VERSION, "observations": public_observations},
        "materials.json": {"schema_version": PUBLIC_SCHEMA_VERSION, "materials": materials},
        "structures.json": {"schema_version": PUBLIC_SCHEMA_VERSION, "structures": structures},
        "plot-pairs.json": {"schema_version": PUBLIC_SCHEMA_VERSION, "pairing": "same_material_same_record", "plot_pairs": pairs},
        "manifest.json": manifest,
        "public-export.json": {
            "schema_version": PUBLIC_SCHEMA_VERSION,
            "manifest": manifest,
            "observations": public_observations,
            "materials": materials,
            "structures": structures,
            "plot_pairs": pairs,
        },
    }
    for payload in payloads.values():
        audit_public_value(payload)

    combined = public_identity(payloads["public-export.json"])
    audit_public_value(combined)
    expected: dict[Path, bytes] = {PUBLIC_DIR / "index.html": inline_public_index(combined)}
    expected.update({DEPICTION_DIR / name: content for name, content in svg_files.items()})
    return expected


def export(check: bool = False) -> list[str]:
    expected = expected_generated_files()
    stale_data = sorted(DATA_DIR.glob("*.json"))
    if check:
        stale = [
            str(path.relative_to(PUBLIC_DIR))
            for path, content in expected.items()
            if not path.is_file() or path.read_bytes() != content
        ]
        return stale + [str(path.relative_to(PUBLIC_DIR)) for path in stale_data] + [
            str(path.relative_to(PUBLIC_DIR)) for path in sorted(DEPICTION_DIR.glob("*.svg"))
            if path not in expected
        ]
    for path, content in expected.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    for path in DEPICTION_DIR.glob("*.svg"):
        if path not in expected:
            path.unlink()
    for path in stale_data:
        if path.parent == DATA_DIR and path.suffix == ".json":
            path.unlink()
    if DATA_DIR.is_dir() and not any(DATA_DIR.iterdir()):
        DATA_DIR.rmdir()
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if generated inline data/SVG artifacts are missing, stale or accompanied by standalone JSON; do not write.")
    args = parser.parse_args()
    stale = export(check=args.check)
    if stale:
        print("Stale public explorer artifacts: " + ", ".join(stale))
        print("Run: python scripts/export_public_explorer.py")
        return 1
    files = expected_generated_files()
    print(f"{'Checked' if args.check else 'Exported'} {len(files)} deterministic public files in {PUBLIC_DIR.relative_to(ROOT)}")
    print("Counts: 869 observations, 175 materials, 64 structures, 226 pairs, 36 depictions; DPP pairs: 36")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
