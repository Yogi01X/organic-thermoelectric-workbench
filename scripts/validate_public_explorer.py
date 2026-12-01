"""Validate committed docs/explorer artifacts using only the standard library.

This validator intentionally reads only docs/explorer. It does not regenerate
artifacts and does not require the ignored raw/canonical local data files.

Run in a fresh clone: python scripts/validate_public_explorer.py
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_DIR = ROOT / "docs" / "explorer"
EXPECTED = {"observations": 869, "materials": 175, "structures": 64, "plot_pairs": 226, "depictions": 36}
EXPECTED_VALUE_STATES = {"numeric": 850, "nonnumeric": 19}
REQUIRED_FILES = (
    "index.html", "explorer.css", "explorer.js",
    "benchmark/index.html", "benchmark/benchmark.css", "benchmark/benchmark.js",
)
ANCHOR_FIELDS = {
    "dataset", "record_id", "source_id", "doi",
    "page", "pdf_page", "printed_page", "figure_id", "panel", "table_id",
    "coordinate_status",
}
PRIVATE_KEYS = {
    "source_path", "managed_path", "image_path", "file_path", "local_pdf",
    "local_source_extract", "text_quote", "condition_quote", "reference",
    "zotero_sources", "review_tasks", "to_encode", "password",
}
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$", re.IGNORECASE)
PRIVATE_TEXT_RE = re.compile(
    r"(?:\b[A-Za-z]:[\\/]|\\\\|/Users/|/home/|OneDrive|data/(?:raw|normalized)/|source_extracts|\.pdf\b|127\.0\.0\.1|localhost|/api/)",
    re.IGNORECASE,
)
PRIVATE_SOURCE_RE = re.compile(r"workbook|feuil\d|\.xlsx\b", re.IGNORECASE)
INTERNAL_SOURCE_RE = re.compile(r"horates:|horates_obs_|material:horates|material-family:horates|HORATES workbook", re.IGNORECASE)


class PageInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text_parts: list[str] = []
        self.links: list[dict[str, str | None]] = []
        self.scripts: list[dict[str, str | None]] = []
        self.caption_count = 0

    def handle_data(self, data: str) -> None:
        self.text_parts.append(data)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a":
            self.links.append(attributes)
        if tag == "script":
            self.scripts.append(attributes)
        if tag == "caption":
            self.caption_count += 1


class Validator:
    def __init__(self, public_dir: Path) -> None:
        self.public_dir = public_dir
        self.errors: list[str] = []
        self.loaded: dict[str, Any] = {}

    def fail(self, message: str) -> None:
        self.errors.append(message)

    def read_text(self, relative: str) -> str:
        path = self.public_dir / relative
        try:
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            self.fail(f"Cannot read {relative}: {error}")
            return ""

    def load_json(self, relative: str) -> Any:
        if relative in self.loaded:
            return self.loaded[relative]
        try:
            value = json.loads(self.read_text(relative))
        except json.JSONDecodeError as error:
            self.fail(f"Invalid JSON {relative}: {error}")
            value = None
        self.loaded[relative] = value
        return value

    def load_inline_json(self, relative: str, element_id: str) -> Any:
        cache_key = f"{relative}#{element_id}"
        if cache_key in self.loaded:
            return self.loaded[cache_key]
        pattern = re.compile(r'<script type="application/json" id="' + re.escape(element_id) + r'">(.*?)</script>', re.DOTALL)
        match = pattern.search(self.read_text(relative))
        if not match:
            self.fail(f"Missing inline JSON element {element_id} in {relative}")
            return None
        try:
            value = json.loads(match.group(1))
        except json.JSONDecodeError as error:
            self.fail(f"Invalid inline JSON {element_id} in {relative}: {error}")
            value = None
        self.loaded[cache_key] = value
        return value

    def audit_value(self, value: Any, location: str) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                lowered = str(key).lower()
                if lowered in PRIVATE_KEYS or lowered.endswith("_path"):
                    self.fail(f"Private key {key!r} at {location}")
                if PRIVATE_SOURCE_RE.search(key) or INTERNAL_SOURCE_RE.search(key):
                    self.fail(f"Internal source field at {location}")
                self.audit_value(item, f"{location}.{key}")
        elif isinstance(value, list):
            for index, item in enumerate(value):
                self.audit_value(item, f"{location}[{index}]")
        elif isinstance(value, str):
            if PRIVATE_TEXT_RE.search(value):
                self.fail(f"Private path/document text at {location}: {value[:100]!r}")
            if PRIVATE_SOURCE_RE.search(value) or INTERNAL_SOURCE_RE.search(value):
                self.fail(f"Internal source reference at {location}")

    def validate_anchor(self, anchor: Any, location: str) -> None:
        if not isinstance(anchor, dict):
            self.fail(f"Missing source anchor at {location}")
            return
        missing = ANCHOR_FIELDS - set(anchor)
        if missing:
            self.fail(f"Incomplete source anchor at {location}: {sorted(missing)}")
        dois = anchor.get("doi")
        if not isinstance(dois, list) or any(not isinstance(doi, str) or not DOI_RE.fullmatch(doi) for doi in dois):
            self.fail(f"Invalid DOI list at {location}")
        if {"sheet", "row"} & set(anchor):
            self.fail(f"Internal import coordinates at {location}")
        has_coordinate = bool(
            dois or anchor.get("source_id") or anchor.get("printed_page") is not None
            or anchor.get("pdf_page") is not None or anchor.get("page") is not None
            or anchor.get("figure_id") or anchor.get("table_id")
        )
        if not has_coordinate and anchor.get("coordinate_status") != "paper_locator_unavailable":
            self.fail(f"Missing paper locator status at {location}")
        if anchor.get("coordinate_status") == "paper_doi_only" and not dois:
            self.fail(f"DOI-only anchor lacks a DOI at {location}")

    def validate_svg(self, path: Path) -> None:
        relative = str(path.relative_to(self.public_dir))
        try:
            content = path.read_bytes()
            text = content.decode("utf-8")
            if PRIVATE_SOURCE_RE.search(relative) or PRIVATE_SOURCE_RE.search(text) or INTERNAL_SOURCE_RE.search(relative) or INTERNAL_SOURCE_RE.search(text):
                self.fail(f"Internal source reference in {relative}")
            if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", text, flags=re.I):
                self.fail(f"DTD/entity in {relative}")
            root = ET.fromstring(content)
        except (OSError, UnicodeError, ET.ParseError) as error:
            self.fail(f"Invalid SVG {relative}: {error}")
            return
        if root.tag.rsplit("}", 1)[-1].lower() != "svg":
            self.fail(f"Non-SVG root in {relative}")
            return
        forbidden = {"script", "foreignobject", "iframe", "object", "embed", "animate", "animatetransform", "set"}
        for element in root.iter():
            local = element.tag.rsplit("}", 1)[-1].lower()
            if local in forbidden:
                self.fail(f"Unsafe <{local}> in {relative}")
            if local == "style" and re.search(r"url\s*\(|@import|javascript:|expression\s*\(|behavior\s*:", element.text or "", flags=re.I):
                self.fail(f"Unsafe style element in {relative}")
            for attribute, value in element.attrib.items():
                name = attribute.rsplit("}", 1)[-1].lower()
                if name.startswith("on"):
                    self.fail(f"Event handler {name} in {relative}")
                if name in {"href", "src"} and value and not value.startswith("#"):
                    self.fail(f"External/file link {name} in {relative}")
                if name == "style" and re.search(r"url\s*\(|@import|javascript:|expression\s*\(|behavior\s*:", value, flags=re.I):
                    self.fail(f"Unsafe inline style in {relative}")

    def run(self) -> bool:
        for relative in REQUIRED_FILES:
            if not (self.public_dir / relative).is_file():
                self.fail(f"Missing required file: {relative}")
        if self.errors:
            return False

        allowed_suffixes = {".html", ".css", ".js", ".svg"}
        for path in self.public_dir.rglob("*"):
            if path.is_file() and path.suffix.lower() not in allowed_suffixes:
                self.fail(f"Unexpected standalone or non-public artifact: {path.relative_to(self.public_dir)}")

        for relative in REQUIRED_FILES:
            self.audit_value(self.read_text(relative), relative)
        for relative in ("data/manifest.json", "data/observations.json", "data/materials.json", "data/structures.json", "data/plot-pairs.json", "data/public-export.json", "benchmark/benchmark.json", "benchmark/benchmark.csv"):
            if (self.public_dir / relative).exists():
                self.fail(f"Standalone data asset is not allowed: {relative}")

        complete = self.load_inline_json("index.html", "public-data")
        if not isinstance(complete, dict):
            self.fail("Missing inline interactive snapshot")
            return False
        self.audit_value(complete, "inline-public-data")
        manifest = complete.get("manifest") or {}
        observations = complete.get("observations") or []
        materials = complete.get("materials") or []
        structures = complete.get("structures") or []
        pairs = complete.get("plot_pairs") or []
        actual = {
            "observations": len(observations), "materials": len(materials),
            "structures": len(structures), "plot_pairs": len(pairs),
            "depictions": sum(bool(item.get("depiction")) for item in structures),
        }
        if actual != EXPECTED:
            self.fail(f"Count mismatch: expected {EXPECTED}, got {actual}")
        if manifest.get("counts") != EXPECTED:
            self.fail("Manifest counts do not match the interactive snapshot")
        if manifest.get("delivery") != "inline_interactive_snapshot_no_standalone_data_files":
            self.fail("Manifest does not declare inline interactive-only delivery")
        attribution = manifest.get("source_attribution") or {}
        if (attribution.get("creator") != "HORATES_ITN" or attribution.get("doi") != "10.5281/zenodo.14866868"
                or attribution.get("license") != "CC BY 4.0" or not attribution.get("changes")):
            self.fail("Required upstream attribution, license or changes notice is missing")
        expected_coverage = {
            "with_doi": sum(bool(item["source_anchor"]["doi"]) for item in observations),
            "with_page_figure_or_table": sum(
                any(item["source_anchor"].get(key) is not None for key in ("page", "pdf_page", "printed_page", "figure_id", "table_id"))
                for item in observations
            ),
            "with_sample_condition_id": sum(bool(item.get("sample_condition_id")) for item in observations),
        }
        if manifest.get("source_coverage") != expected_coverage:
            self.fail("Source coverage does not match the observation locators")
        if manifest.get("pair_evidence_counts") != dict(Counter(pair.get("evidence", {}).get("status") for pair in pairs)):
            self.fail("Pair evidence counts do not match the exported candidates")

        observation_ids = [item.get("observation_id") for item in observations]
        if len(set(observation_ids)) != len(observation_ids) or any(not item for item in observation_ids):
            self.fail("Observation IDs are missing or not unique")
        observation_by_id = {item.get("observation_id"): item for item in observations}
        value_states = Counter()
        material_counts: Counter[str] = Counter()
        material_properties: dict[str, set[str]] = {}
        material_dois: dict[str, list[str]] = {}
        for index, item in enumerate(observations):
            location = f"observations[{index}]"
            for key in (
                "observation_id", "record_id", "sample", "material", "condition", "geometry",
                "value_raw", "value", "parsed_value", "value_state", "unit", "temperature_raw",
                "temperature_kelvins", "temperature_state", "value_type", "value_basis",
                "quality_status", "quality_flags", "review_status", "source_anchor",
            ):
                if key not in item:
                    self.fail(f"Missing {key} at {location}")
            self.validate_anchor(item.get("source_anchor"), location)
            value = item.get("parsed_value")
            numeric = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
            expected_state = "numeric" if numeric else "nonnumeric"
            if item.get("value_state") != expected_state:
                self.fail(f"Incorrect value state at {location}")
            if numeric and isinstance(item.get("value"), (int, float)) and not isinstance(item.get("value"), bool) and item.get("value") != value:
                self.fail(f"Parsed value differs from the canonical numeric value at {location}")
            value_states[expected_state] += 1
            if item.get("temperature_state") not in {"single_explicit", "multiple_explicit", "raw_not_parsed", "not_recorded"}:
                self.fail(f"Unknown temperature state at {location}")
            material = item.get("material")
            if material is not None:
                entity_id = material.get("entity_id")
                if not entity_id or not material.get("canonical_name"):
                    self.fail(f"Incomplete material identity at {location}")
                else:
                    material_counts[entity_id] += 1
                    material_properties.setdefault(entity_id, set()).add(str(item.get("property_id") or "unknown"))
                    for doi in item.get("source_anchor", {}).get("doi", []):
                        material_dois.setdefault(entity_id, [])
                        if doi not in material_dois[entity_id]:
                            material_dois[entity_id].append(doi)

        if dict(value_states) != EXPECTED_VALUE_STATES:
            self.fail(f"Workbench numeric parsing mismatch: expected {EXPECTED_VALUE_STATES}, got {dict(value_states)}")
        if manifest.get("value_states") != EXPECTED_VALUE_STATES:
            self.fail("Manifest numeric/nonnumeric counts do not match the interactive snapshot")

        material_ids = [item.get("entity_id") for item in materials]
        if len(set(material_ids)) != len(materials) or any(not item for item in material_ids):
            self.fail("Material entity IDs are missing or not unique")
        pair_counts = Counter(pair.get("entity_id") for pair in pairs)
        for index, material in enumerate(materials):
            entity_id = material.get("entity_id")
            for key in ("canonical_name", "aliases", "observation_count", "property_ids", "plot_pair_count", "dois"):
                if key not in material:
                    self.fail(f"Missing {key} in materials[{index}]")
            if material.get("observation_count") != material_counts[entity_id]:
                self.fail(f"Observation count mismatch for material {entity_id}")
            if set(material.get("property_ids", [])) != material_properties.get(entity_id, set()):
                self.fail(f"Property count/list mismatch for material {entity_id}")
            if material.get("plot_pair_count") != pair_counts[entity_id]:
                self.fail(f"Pair count mismatch for material {entity_id}")
            if set(material.get("dois", [])) != set(material_dois.get(entity_id, [])):
                self.fail(f"DOI links are not derived from observations for material {entity_id}")
            if any(not DOI_RE.fullmatch(doi) for doi in material.get("dois", [])):
                self.fail(f"Invalid material DOI for {entity_id}")
        unresolved = len(observations) - sum(material_counts.values())
        if manifest.get("observations_without_resolved_material") != unresolved:
            self.fail("Manifest unresolved-material count is incorrect")

        pair_ids = [pair.get("pair_id") for pair in pairs]
        if len(set(pair_ids)) != len(pair_ids) or any(not item for item in pair_ids):
            self.fail("Pair IDs are missing or not unique")
        for index, pair in enumerate(pairs):
            location = f"plot_pairs[{index}]"
            if pair.get("pairing") != "same_material_same_record" or not pair.get("entity_id") or not pair.get("record_id"):
                self.fail(f"Invalid pairing identity at {location}")
            evidence = pair.get("evidence") or {}
            status = evidence.get("status")
            if (not evidence.get("label")
                or evidence.get("excluded") != (status in {"independent_extrema", "condition_mismatch"})
                or evidence.get("matched") != (status in {"same_specimen", "matched_nominal_condition"})):
                self.fail(f"Invalid evidence state at {location}")
            for endpoint_key, property_name in (("conductivity", "electrical_conductivity"), ("seebeck", "seebeck_coefficient")):
                endpoint = pair.get(endpoint_key)
                if not isinstance(endpoint, dict):
                    self.fail(f"Missing {endpoint_key} at {location}")
                    continue
                number = endpoint.get("parsed_value")
                if not isinstance(number, (int, float)) or isinstance(number, bool) or not math.isfinite(number):
                    self.fail(f"Nonnumeric plot coordinate at {location}.{endpoint_key}")
                for key in (
                    "value_raw", "value", "unit", "condition_fields", "temperature_raw",
                    "temperature_kelvins", "temperature_state", "value_type", "quality_status",
                    "review_status", "source_anchor",
                ):
                    if key not in endpoint:
                        self.fail(f"Missing {key} at {location}.{endpoint_key}")
                if endpoint.get("record_id") != pair.get("record_id"):
                    self.fail(f"Endpoint record mismatch at {location}.{endpoint_key}")
                linked = observation_by_id.get(endpoint.get("observation_id"))
                if linked is None:
                    self.fail(f"Missing canonical observation link at {location}.{endpoint_key}")
                else:
                    if linked.get("record_id") != pair.get("record_id") or linked.get("property_id") != property_name:
                        self.fail(f"Incorrect observation identity at {location}.{endpoint_key}")
                    if (linked.get("material") or {}).get("entity_id") != pair.get("entity_id"):
                        self.fail(f"Plot/table material mismatch at {location}.{endpoint_key}")
                    if linked.get("parsed_value") != number:
                        self.fail(f"Plot/table numeric mismatch at {location}.{endpoint_key}")
                    if endpoint.get("sample_condition_id") != linked.get("sample_condition_id"):
                        self.fail(f"Plot/table sample condition mismatch at {location}.{endpoint_key}")
                self.validate_anchor(endpoint.get("source_anchor"), f"{location}.{endpoint_key}")
        material_by_id = {item["entity_id"]: item for item in materials}
        dpp_count = 0
        for pair in pairs:
            material = material_by_id.get(pair["entity_id"], {})
            search = " ".join([pair.get("material_name", ""), pair.get("entity_id", ""), *(material.get("aliases") or [])]).lower()
            if "dpp" in search:
                dpp_count += 1
        if dpp_count != 36 or manifest.get("dpp_plot_pairs") != 36:
            self.fail(f"Expected 36 DPP pairs, got {dpp_count}")

        structure_ids = [item.get("entity_id") for item in structures]
        if len(set(structure_ids)) != len(structures) or any(not item for item in structure_ids):
            self.fail("Structure entity IDs are missing or not unique")
        depiction_paths = []
        for index, structure in enumerate(structures):
            for key in (
                "canonical_name", "kind", "aliases", "smiles", "canonical_smiles",
                "source_type", "review_status", "formula_verification", "depiction", "source_dois",
            ):
                if key not in structure:
                    self.fail(f"Missing {key} in structures[{index}]")
            if structure.get("kind") not in {"material", "dopant"}:
                self.fail(f"Unknown structure kind for {structure.get('entity_id')}")
            if structure.get("review_status") not in {"verified", "pending_literature_verification", "rejected"}:
                self.fail(f"Unknown structure review state for {structure.get('entity_id')}")
            if any(not DOI_RE.fullmatch(doi) for doi in structure.get("source_dois", [])):
                self.fail(f"Invalid structure DOI for {structure.get('entity_id')}")
            depiction = structure.get("depiction")
            if depiction:
                match = re.fullmatch(r"\./depictions/([a-z0-9-]+\.svg)", depiction)
                if not match:
                    self.fail(f"Unsafe depiction path for {structure.get('entity_id')}: {depiction}")
                    continue
                depiction_paths.append(match.group(1))
                path = self.public_dir / "depictions" / match.group(1)
                if not path.is_file():
                    self.fail(f"Missing depiction: {depiction}")
                elif hashlib.sha256(path.read_bytes()).hexdigest() != structure.get("depiction_sha256"):
                    self.fail(f"Depiction hash mismatch: {depiction}")

        svg_files = sorted(path for path in (self.public_dir / "depictions").glob("*.svg") if path.is_file())
        if len(svg_files) != 36 or sorted(depiction_paths) != [path.name for path in svg_files]:
            self.fail("The 36 depiction files must exactly match structure depiction references")
        for path in svg_files:
            self.validate_svg(path)

        page = PageInspector()
        page.feed(self.read_text("index.html"))
        page_text = " ".join(" ".join(page.text_parts).split())
        required_acknowledgement = "Acknowledgement: Bohr platform Scientific-computing support for data processing, validation and reproducible analysis."
        if required_acknowledgement not in page_text:
            self.fail("The exact Bohr acknowledgement is missing")
        for required_text in ("Data sources, attribution & licensing", "HORATES_ITN", "CC BY 4.0", "Changes include", "does not endorse this adaptation"):
            if required_text not in page_text:
                self.fail(f"Missing public attribution text: {required_text}")
        if not any((link.get("href") or "").startswith("../?v=") for link in page.links):
            self.fail("Missing versioned ../ animated-tour link")
        external_scripts = [script for script in page.scripts if script.get("src")]
        inline_scripts = [script for script in page.scripts if script.get("type") == "application/json"]
        script_source = external_scripts[0].get("src") if len(external_scripts) == 1 else None
        if not script_source or not re.fullmatch(r"\./explorer\.js\?v=[A-Za-z0-9._-]+", script_source):
            self.fail("index.html must load only a versioned ./explorer.js")
        if len(inline_scripts) != 1 or inline_scripts[0].get("id") != "public-data":
            self.fail("index.html must contain one inline public-data script")
        if page.caption_count != 3:
            self.fail("Each of the three data tables needs a caption")
        for link in page.links:
            href = link.get("href") or ""
            if "download" in link or re.search(r"\.(?:json|csv)(?:$|[?#])", href, re.IGNORECASE):
                self.fail(f"Standalone data download is not allowed: {href}")
            if href and not (href.startswith(("./", "../", "#")) or href.startswith("https://doi.org/") or href == "https://creativecommons.org/licenses/by/4.0/"):
                self.fail(f"Unexpected external/application link in index.html: {href}")
        javascript = self.read_text("explorer.js")
        for url in re.findall(r"https?://[^\s'\"`<>)]+", javascript):
            if not (url.startswith("https://doi.org/") or url == "http://www.w3.org/2000/svg"):
                self.fail(f"Unexpected external URL in explorer.js: {url}")
        for required_hash in ("#explore", "#materials", "#structures"):
            if f'href="{required_hash}"' not in self.read_text("index.html"):
                self.fail(f"Missing hash navigation: {required_hash}")
        if 'href="./explorer.css?v=' not in self.read_text("index.html"):
            self.fail("Missing versioned ./explorer.css stylesheet")
        if "fetch(" in javascript or "./data/" in javascript:
            self.fail("Explorer must not fetch standalone data files")
        if "JSON.parse(inlineData.textContent" not in javascript:
            self.fail("Explorer does not read the inline interactive snapshot")
        if "class: 'plot-frame'" not in javascript or ".plot-frame" not in self.read_text("explorer.css"):
            self.fail("The property plot must retain its boxed four-axis frame")

        self.validate_benchmark()
        if not self.errors:
            print(
                "Validated docs/explorer: 869 observations "
                f"({value_states['numeric']} numeric, {value_states['nonnumeric']} nonnumeric), "
                "175 materials, 64 structures, 226 pairs (36 DPP), 36 safe SVG depictions."
            )
            print(f"Provenance: {len(observations)} observation anchors and {len(pairs) * 2} pair-endpoint anchors checked; {unresolved} observations retain unresolved material labels.")
            print("Fresh-clone check: no raw/canonical local data files were read.")
        return not self.errors

    def validate_benchmark(self) -> None:
        benchmark = self.load_inline_json("benchmark/index.html", "benchmark-data")
        if not isinstance(benchmark, dict):
            self.fail("Missing DPP benchmark provenance")
            return
        points = benchmark.get("points", [])
        if [point.get("point") for point in points] != list(range(1, 11)):
            self.fail("Expected 10 ordered DPP audit points")
        if not DOI_RE.fullmatch(benchmark.get("doi", "")) or "Figure 1d" not in benchmark.get("locator", ""):
            self.fail("DPP audit requires a DOI and figure locator")
        if any(not re.fullmatch(r"[0-9a-f]{64}", benchmark.get(field, "")) for field in ("source_image_sha256", "audit_sha256", "joined_sha256")):
            self.fail("DPP audit source hashes are missing or invalid")
        if benchmark.get("value_origin") != "digitized from published figure":
            self.fail("DPP benchmark must be identified as digitized")
        benchmark_js = self.read_text("benchmark/benchmark.js")
        if "fetch(" in benchmark_js or "JSON.parse(inlineData.textContent" not in benchmark_js:
            self.fail("DPP benchmark must read only its inline interactive snapshot")
        if points:
            sigma_peak = max(points, key=lambda point: point["conductivity_seebeck_panel_S_cm"])
            pf_peak = max(points, key=lambda point: point["power_factor_digitized_uW_m_K2"])
            if sigma_peak["point"] == pf_peak["point"]:
                self.fail("DPP benchmark must preserve the distinct conductivity and power-factor extrema")
            for point in points:
                calculated = point["conductivity_seebeck_panel_S_cm"] * point["seebeck_uV_K"] ** 2 * 1e-4
                if not math.isclose(calculated, point["power_factor_calculated_uW_m_K2"], rel_tol=1e-10):
                    self.fail(f"Calculated power factor disagrees with DPP audit point {point['point']}")


def main() -> int:
    validator = Validator(PUBLIC_DIR)
    if validator.run():
        return 0
    print("Public explorer validation failed:", file=sys.stderr)
    for error in validator.errors:
        print(f"- {error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
