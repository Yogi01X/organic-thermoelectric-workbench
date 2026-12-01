from __future__ import annotations

import json
import copy
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from .cli import WORKBENCH_ROOT
from .materials import family_for_name
from .structures import apply_structure_layer, resolve_dopants


ENTITIES_PATH = WORKBENCH_ROOT / "data" / "science" / "entities.jsonl"
MATERIALIZED_ENTITIES_PATH = WORKBENCH_ROOT / "data" / "science" / "entities_materialized.jsonl"
HORATES_OBSERVATIONS_PATH = WORKBENCH_ROOT / "data" / "science" / "horates_observations.jsonl"
PLOTS_PATH = WORKBENCH_ROOT / "data" / "science" / "plots.jsonl"
HORATES_SOURCE_MANIFESTS = (
    WORKBENCH_ROOT / "data" / "registry" / "horates_zotero_source_manifest.jsonl",
    WORKBENCH_ROOT / "data" / "registry" / "horates_external_source_manifest.jsonl",
)


def _normalize_name(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).lower()
    text = re.sub(r"[^a-z0-9]+", "", text)
    return text


def _slug(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:90] or "unnamed"


# Only trailing parentheticals that are qualifiers (molecular weight, grade,
# "no name", pure numeric) may be stripped.  Names like P(Si2F) or PDFD-(H)
# carry identity inside the parentheses and must survive intact — the previous
# unconditional strip collapsed them into a meaningless "P"/"PDFD-" family.
_QUALIFIER_PAREN = re.compile(
    r"\s*\((?:[^()]*(?:\bmw\b|\bmn\b|g/mol|kda|baytron|ph\s*\d+|grade|no name)[^()]*|[\d.,\s]+)\)\s*$",
    flags=re.I,
)


def _family_name(value: object) -> str:
    """Conservative material-family label; retain formulation/sample entity."""
    text = re.sub(r"\s+", " ", str(value or "").strip())
    stripped = _QUALIFIER_PAREN.sub("", text).strip()
    return stripped or text


def _ensure_family_fields(entity: dict) -> None:
    name = entity.get("canonical_name") or entity.get("entity_id", "").split(":")[-1]
    curated_family = family_for_name(name)
    if curated_family:
        entity["material_family_name"] = curated_family.get("canonical_name")
        entity["material_family_id"] = curated_family.get("family_id")
        entity["material_family_source"] = "data/curation/material_families.json"
        entity["material_family_review_status"] = "pending_literature_verification"
        entity["material_family_granularity"] = curated_family.get("granularity", "exact_material")
        aliases = entity.setdefault("aliases", [])
        for alias in [curated_family.get("canonical_name"), *(curated_family.get("aliases") or [])]:
            if alias and alias not in aliases and alias != name:
                aliases.append(alias)
        return
    family = _family_name(name)
    entity.setdefault("material_family_name", family)
    entity.setdefault("material_family_id", f"material-family:horates:{_slug(family)}")
    aliases = entity.setdefault("aliases", [])
    if name and name != family and name not in aliases:
        aliases.append(name)


def _load_base_entities() -> list[dict]:
    if not ENTITIES_PATH.exists():
        return []
    entities: list[dict] = []
    for line in ENTITIES_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            entities.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entities


def _load_horates_observations() -> list[dict]:
    if not HORATES_OBSERVATIONS_PATH.exists():
        return []
    observations: list[dict] = []
    for line in HORATES_OBSERVATIONS_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            observations.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return observations


def _normalise_doi(value: object) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"^https?://doi\.org/", "", text)
    return text


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


@lru_cache(maxsize=1)
def _doi_source_index() -> dict[str, dict]:
    """Map HORATES DOI values to the best locally registered paper source."""
    index: dict[str, dict] = {}
    rank: dict[str, tuple[int, int]] = {}
    for manifest_path in HORATES_SOURCE_MANIFESTS:
        for record in _read_jsonl(manifest_path):
            dois = record.get("dois") or [record.get("doi")]
            for doi in dois:
                key = _normalise_doi(doi)
                if not key or not record.get("source_id"):
                    continue
                # Prefer a main article over supplementary information, then
                # prefer a local Zotero/OA PDF over any weaker registration.
                role = str(record.get("attachment_role", "")).lower()
                role_rank = 2 if "main" in role else (1 if "article" in role else 0)
                access_rank = 1 if record.get("access_status") in {"zotero_local", "oa_download", "local_file"} else 0
                candidate_rank = (role_rank, access_rank)
                if key not in rank or candidate_rank > rank[key]:
                    index[key] = record
                    rank[key] = candidate_rank
    return index


@lru_cache(maxsize=1)
def _plot_anchor_index() -> dict[tuple[str, str], list[dict]]:
    """Map (source, property) to a unique paper-figure page when available.

    Ambiguous properties (for example two different device-power figures in
    one paper) intentionally return None and remain review candidates.
    """
    candidates: dict[tuple[str, str], list[dict]] = {}
    for plot in _read_jsonl(PLOTS_PATH):
        anchor = plot.get("source_anchor") or {}
        source_id = anchor.get("source_id")
        if not source_id:
            continue
        for property_id in plot.get("property_ids", []) or []:
            candidates.setdefault((str(source_id), str(property_id)), []).append(
                {
                    "source_id": source_id,
                    "plot_id": plot.get("plot_id"),
                    "figure": plot.get("figure_id") or plot.get("figure"),
                    "panel": plot.get("panel"),
                    "pdf_page": anchor.get("pdf_page", anchor.get("page")),
                    "printed_page": anchor.get("printed_page"),
                    "coordinate_status": "figure_page_candidate",
                }
            )
    return candidates


def _condition_text(condition: dict) -> str:
    fields = _condition_fields(condition)
    return "; ".join(f"{item['label']}: {item['value']}" for item in fields) or "Not reported"


def _condition_fields(condition: dict) -> list[dict]:
    if not isinstance(condition, dict):
        return []
    labels = (
        ("solvent_polymer", "polymer solvent"),
        ("processing_method_polymer", "polymer processing"),
        ("dopant", "dopant"),
        ("solvent_dopant", "dopant solvent"),
        ("processing_method_solvent", "dopant processing"),
        ("additive_or_charge", "additive/charge"),
        ("doping_method", "doping method"),
        ("doping_sequence", "doping sequence"),
        ("dopant_per_polymer_monomer", "dopant per monomer"),
        ("dopant_ratio_raw", "dopant ratio"),
        ("form_of_sample", "sample form"),
        ("orientation", "orientation"),
        ("thermal_history", "thermal history"),
        ("atmosphere_of_te_measurement", "TE atmosphere"),
    )
    fields = []
    for key, label in labels:
        value = condition.get(key)
        if value not in (None, "", "--"):
            fields.append({"key": key, "label": label, "value": str(value)})
    return fields


def _geometry_for(label: object, method: object) -> dict | None:
    text = f"{label or ''} {method or ''}".lower()
    if "in-plane" in text or "in plane" in text:
        return {
            "geometry_id": "geometry:horates:in_plane",
            "label": "In-plane measurement",
            "type": "in_plane",
            "description": "Geometry is explicitly stated by the HORATES property label.",
            "status": "reported_from_source_label",
        }
    if "out-of-plane" in text or "out of plane" in text:
        return {
            "geometry_id": "geometry:horates:out_of_plane",
            "label": "Out-of-plane measurement",
            "type": "out_of_plane",
            "description": "Geometry is explicitly stated by the HORATES property label.",
            "status": "reported_from_source_label",
        }
    return None


@lru_cache(maxsize=1)
def _reviewed_text_entries() -> dict[str, dict]:
    path = WORKBENCH_ROOT / "data" / "curation" / "dpp_condition_pairings.json"
    if not path.is_file():
        return {}
    entries = json.loads(path.read_text(encoding="utf-8")).get("observations", [])
    return {entry["observation_id"]: entry for entry in entries if (entry.get("pairing_evidence") or {}).get("text_anchor")}


def reviewed_text_anchor(observation: dict, anchor: dict) -> dict:
    """Return a text locator only for the reviewed value and registered version."""
    entry = _reviewed_text_entries().get(observation.get("observation_id"))
    if not entry or entry["property_id"] != observation.get("property_id") or entry["expected_value"] != observation.get("value"):
        return {}
    source = (observation.get("source") or {}).get("doi") or anchor.get("doi") or []
    dois = [source] if isinstance(source, str) else source
    reviewed = entry["pairing_evidence"]["text_anchor"]
    if entry["source_doi"] not in {_normalise_doi(doi) for doi in dois} or reviewed["source_id"] != anchor.get("source_id"):
        return {}
    return {**reviewed, "coordinate_status": "reviewed_text_anchor"}


def _source_anchor(observation: dict, property_id: object | None = None) -> dict:
    source = observation.get("source", {}) or {}
    anchor = dict(observation.get("source_anchor", {}) or {})
    zotero_sources = source.get("zotero_sources") or []
    if zotero_sources and zotero_sources[0].get("source_id"):
        anchor["source_id"] = zotero_sources[0]["source_id"]
    anchor["doi"] = source.get("doi", anchor.get("doi", []))
    anchor["reference"] = source.get("reference")
    anchor["record_id"] = observation.get("record_id") or anchor.get("record_id")

    # Some rows have a DOI but were not linked to Zotero during the initial
    # import. If the DOI has a locally registered PDF, add that source ID so
    # the same normalized-paper view can be used for the row.
    dois = anchor.get("doi") or []
    if isinstance(dois, str):
        dois = [dois]
    if not anchor.get("source_id"):
        for doi in dois:
            source_record = _doi_source_index().get(_normalise_doi(doi))
            if source_record:
                anchor["source_id"] = source_record["source_id"]
                anchor["source_record_id"] = source_record.get("paper_id")
                break

    # The plot registry already records paper page + figure/panel coordinates.
    # Carry a unique mapping onto every matching observation. This is a page
    # and figure anchor, not a claim that the exact curve point was digitized.
    property_id = str(observation.get("property_id") or property_id or "")
    source_id = anchor.get("source_id")
    has_page = anchor.get("pdf_page", anchor.get("page")) not in (None, "")
    existing_figure = anchor.get("figure") or anchor.get("table")
    reviewed = reviewed_text_anchor(observation, anchor)
    if reviewed:
        anchor.update(reviewed)
    elif source_id and anchor.get("coordinate_status") != "reviewed_text_anchor":
        plot_candidates = _plot_anchor_index().get((str(source_id), property_id), [])
        plot_anchor = next((item for item in plot_candidates if existing_figure and item.get("figure") == existing_figure), None)
        if plot_anchor is None and len(plot_candidates) == 1:
            plot_anchor = plot_candidates[0]
        # If an existing figure label agrees with the plot registry, prefer
        # the registry's PDF page. This corrects page-only legacy anchors that
        # pointed to the surrounding text page instead of the figure page.
        if plot_anchor and (not existing_figure or existing_figure == plot_anchor.get("figure")):
            anchor.update({key: value for key, value in plot_anchor.items() if value not in (None, "")})
    return anchor


def _property_label(observation: dict) -> str:
    labels = {
        "electrical_conductivity": "Electrical conductivity",
        "seebeck_coefficient": "Seebeck coefficient",
        "thermal_conductivity": "Thermal conductivity",
        "power_factor": "Power factor",
        "figure_of_merit": "Figure of merit (ZT)",
        "charge_carrier_density": "Charge-carrier density",
        "charge_carrier_mobility": "Charge-carrier mobility",
    }
    return labels.get(str(observation.get("property_id")), observation.get("property_label_in_source") or str(observation.get("property_id", "Unknown property")))


def _adapt_observation(observation: dict) -> dict:
    value = observation.get("value")
    if value is None:
        value = observation.get("value_raw")
    method = observation.get("method_raw")
    label = observation.get("property_label_in_source")
    condition_data = observation.get("condition", {}) or {}
    adapted = {
        "value": value,
        "observation_id": observation.get("observation_id"),
        "value_raw": observation.get("value_raw"),
        "uncertainty": observation.get("uncertainty"),
        "unit": observation.get("unit"),
        "condition": _condition_text(observation.get("condition", {})),
        "condition_fields": _condition_fields(observation.get("condition", {})),
        "condition_status": "reported_in_HORATES_workbook" if observation.get("dataset", "HORATES") == "HORATES" else "reported_in_primary_literature",
        "method": method,
        "determination_method": observation.get("determination_method"),
        "value_basis": observation.get("value_basis"),
        "temperature_raw": observation.get("temperature_raw"),
        "temperature_kelvins": list(observation.get("temperature_kelvins", []) or []),
        "temperature_multiple_values": len(observation.get("temperature_kelvins", []) or []) > 1,
        "value_type": observation.get("value_type"),
        "quality_status": observation.get("quality_status", "unverified"),
        "quality_flags": list(observation.get("quality_flags", []) or []),
        "physical_checks": list(observation.get("physical_checks", []) or []),
        "review_status": observation.get("review_status"),
        "pairing_status": observation.get("pairing_status"),
        "sample_condition_id": observation.get("sample_condition_id"),
        "specimen_id": observation.get("specimen_id"),
        "pairing_locator": (observation.get("pairing_evidence") or {}).get("locator"),
        "source_anchor": _source_anchor(observation),
        "dataset": observation.get("dataset", "HORATES"),
        "dataset_type": observation.get("dataset_type"),
        "record_id": observation.get("record_id"),
    }
    dopant_entities = resolve_dopants(condition_data.get("dopant"))
    if dopant_entities:
        adapted["dopant_entities"] = dopant_entities
    geometry = _geometry_for(label, method)
    if geometry:
        adapted["device_geometry"] = geometry
    return adapted


def _merge_horates(entities: list[dict]) -> list[dict]:
    observations = _load_horates_observations()
    if not observations:
        return entities
    merged = copy.deepcopy(entities)
    lookup: dict[str, dict] = {}
    for entity in merged:
        candidates = [entity.get("canonical_name"), entity.get("abbreviation"), entity.get("entity_id", "").split(":")[-1]]
        candidates.extend(entity.get("aliases", []))
        for candidate in candidates:
            key = _normalize_name(candidate)
            if key:
                lookup[key] = entity

    generated: dict[str, dict] = {}
    for observation in observations:
        sample = observation.get("sample", {}) or {}
        raw_name = sample.get("polymer") or (observation.get("condition", {}) or {}).get("polymer")
        if raw_name in (None, "", "--"):
            continue
        raw_name = str(raw_name).strip()
        if not raw_name or raw_name.strip(" -—–") == "":
            continue
        key = _normalize_name(raw_name)
        entity = lookup.get(key)
        if entity is None:
            entity = generated.get(key)
        if entity is None:
            dataset = observation.get("dataset") or "HORATES"
            dataset_key = _slug(dataset).replace("_", "-")
            entity = {
                "entity_id": f"material:{dataset_key}:{_slug(raw_name)}",
                "entity_type": "polymer",
                "canonical_name": raw_name,
                "abbreviation": raw_name if len(raw_name) <= 18 else None,
                "aliases": [],
                "external_ids": {},
                "material_class": "HORATES material label" if dataset == "HORATES" else "Primary-literature material label",
                "structure": {
                    "repeat_unit": None,
                    "smiles": None,
                    "inchi": None,
                    "structure_image": None,
                    "status": "not_encoded",
                    "structure_source": {
                        "source_type": "HORATES_material_label" if dataset == "HORATES" else "primary_literature_material_label",
                        "status": "needs_curation",
                        "description": f"The material name is copied from {dataset}; no chemical structure is inferred from the label alone.",
                    },
                },
                "properties": [],
                "linked_papers": [],
                "provenance": [],
                "review_status": "candidate_from_HORATES" if dataset == "HORATES" else "candidate_from_primary_literature",
                "review_tasks": [],
            }
            generated[key] = entity
            lookup[key] = entity
        source = observation.get("source", {}) or {}
        for item in source.get("zotero_sources", []) or []:
            paper_id = item.get("paper_id")
            if paper_id and paper_id not in entity["linked_papers"]:
                entity["linked_papers"].append(paper_id)
        for doi in source.get("doi", []) or []:
            label = f"doi:{doi}"
            if label not in entity["linked_papers"]:
                entity["linked_papers"].append(label)
        if len(entity["provenance"]) < 12:
            entity["provenance"].append({
                "record_id": observation.get("record_id"),
                "source_anchor": _source_anchor(observation),
                "sample_label": raw_name,
                "status": observation.get("review_status", "imported_from_HORATES_workbook"),
            })
        property_id = str(observation.get("property_id", "unknown"))
        prop = next((item for item in entity["properties"] if item.get("property_id") == property_id), None)
        if prop is None:
            prop = {"property_id": property_id, "label": _property_label(observation), "observations": []}
            entity["properties"].append(prop)
        prop["observations"].append(_adapt_observation(observation))
        for dopant in resolve_dopants((observation.get("condition", {}) or {}).get("dopant")):
            if dopant.get("entity_id") not in entity.setdefault("linked_dopants", []):
                entity["linked_dopants"].append(dopant.get("entity_id"))

    result = merged + sorted(generated.values(), key=lambda item: str(item.get("canonical_name", "")).lower())
    for entity in result:
        _ensure_family_fields(entity)
    return result


def load_entities(entity_type: str | None = None, *, force_refresh: bool = False) -> list[dict]:
    # Use the persisted projection when it is at least as new as the derived
    # HORATES observations. This makes the entity layer durable while still
    # allowing import/materialize commands to refresh it deterministically.
    materialized_current = (
        not force_refresh
        and MATERIALIZED_ENTITIES_PATH.exists()
        and (
            not HORATES_OBSERVATIONS_PATH.exists()
            or MATERIALIZED_ENTITIES_PATH.stat().st_mtime >= max(
                HORATES_OBSERVATIONS_PATH.stat().st_mtime, Path(__file__).stat().st_mtime
            )
        )
    )
    entities = _read_jsonl(MATERIALIZED_ENTITIES_PATH) if materialized_current else _merge_horates(_load_base_entities())
    # The persisted projection may outlive the curation alias registry.  Apply
    # the current conservative family mapping on every read so a materialize
    # pass updates aliases without merging sample/formulation entities.
    for entity in entities:
        _ensure_family_fields(entity)
    # Apply the structure registry after reading the persisted projection so a
    # review action is visible immediately without mutating observations.
    entities = apply_structure_layer(entities)
    # Apply the same DOI and plot-coordinate resolution to curated base
    # entities as to HORATES-generated observations. This keeps a click on a
    # hand-curated point and a click on its duplicate workbook row consistent.
    for entity in entities:
        for prop in entity.get("properties", []) or []:
            for observation in prop.get("observations", []) or []:
                observation["source_anchor"] = _source_anchor(observation, prop.get("property_id"))
    if entity_type is None:
        return entities
    if entity_type == "polymer":
        return [item for item in entities if item.get("entity_type") in {"polymer", "material"}]
    return [item for item in entities if item.get("entity_type") == entity_type]


def find_entity(entity_id: str) -> dict:
    for entity in load_entities():
        if entity.get("entity_id") == entity_id:
            return entity
    raise FileNotFoundError(f"entity not found: {entity_id}")
