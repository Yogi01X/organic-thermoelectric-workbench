from __future__ import annotations

import html
import json
import math
import re
from collections import OrderedDict
from urllib.parse import urlencode

from .cli import REGISTRY_PATH, WORKBENCH_ROOT
from .entities import load_entities
from .plots import load_plots
from .quality import EXCLUDED_PAIR_STATES, MATCHED_PAIR_STATES, PAIR_EVIDENCE_LABELS, transport_pair_status


def _text(value: object) -> str:
    return html.escape("" if value is None else str(value))


def _attr(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _value(observation: dict) -> str:
    value = observation.get("value", "")
    uncertainty = observation.get("uncertainty")
    if uncertainty is not None:
        return f"{value} ± {uncertainty}"
    return str(value)


def _numeric_value(observation: dict) -> float | None:
    value = observation.get("value")
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip().replace("−", "-").replace("×", "x")
    scientific = re.search(r"([-+]?\d+(?:\.\d+)?)\s*x\s*10\s*\^?\s*(-?\d+)", text, flags=re.I)
    if scientific:
        return float(scientific.group(1)) * (10 ** int(scientific.group(2)))
    match = re.search(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", text)
    return float(match.group(0)) if match else None


def _numeric_uncertainty(observation: dict) -> float | None:
    value = observation.get("uncertainty")
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return abs(float(value))
    match = re.search(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", str(value).replace("−", "-"))
    return abs(float(match.group(0))) if match else None


def _condition_tags(observation: dict) -> str:
    fields = observation.get("condition_fields") or []
    if not fields:
        return _text(observation.get("condition") or "Not reported")
    return "".join(
        f"<span class='condition-tag'><strong>{_text(item.get('label'))}</strong><span>{_text(item.get('value'))}</span></span>"
        for item in fields
    )


def _category_for(property_id: str) -> str:
    if property_id in {"electrical_conductivity", "seebeck_coefficient"}:
        return "Transport"
    if property_id == "thermal_conductivity":
        return "Thermal"
    if property_id in {"power_factor", "figure_of_merit"}:
        return "Thermoelectric"
    if property_id in {"device_power_output"}:
        return "Device output"
    return "Other"


def _source_records() -> dict[str, dict]:
    if not REGISTRY_PATH.exists():
        return {}
    result: dict[str, dict] = {}
    for line in REGISTRY_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if record.get("source_id"):
            result[str(record["source_id"])] = record
    return result


def _anchor(anchor: dict, linked_papers: list[str], source_records: dict[str, dict]) -> str:
    parts: list[str] = []
    if linked_papers:
        parts.append("paper: " + ", ".join(linked_papers))
    if anchor.get("source_id"):
        source_id = str(anchor["source_id"])
        parts.append("source: " + source_id)
        record = source_records.get(source_id)
        if record:
            parts.append("file: " + str(record.get("file_name", "")))
            parts.append("SHA-256: " + str(record.get("sha256", "")))
    dois = anchor.get("doi", [])
    if isinstance(dois, str):
        dois = [dois]
    if dois:
        parts.append("DOI: " + ", ".join(str(item) for item in dois))
    if anchor.get("record_id"):
        parts.append("dataset record: " + str(anchor["record_id"]))
    if anchor.get("workbook"):
        parts.append("workbook: " + str(anchor["workbook"]))
    if anchor.get("sheet"):
        parts.append("sheet: " + str(anchor["sheet"]))
    if anchor.get("row") is not None:
        parts.append("row: " + str(anchor["row"]))
    pdf_page = anchor.get("pdf_page", anchor.get("page"))
    if pdf_page is not None:
        parts.append(f"PDF p. {pdf_page}")
    if anchor.get("printed_page") is not None:
        parts.append(f"printed p. {anchor['printed_page']}")
    if anchor.get("figure"):
        parts.append(str(anchor["figure"]))
    if anchor.get("table"):
        parts.append(str(anchor["table"]))
    if anchor.get("bbox"):
        parts.append("bbox=" + str(anchor["bbox"]))
    else:
        parts.append("coordinate status: " + str(anchor.get("coordinate_status", "not recorded")))
    return "<br>".join(_text(part) for part in parts)


def _observation_href(entity: dict, observation: dict, property_id: str | None = None) -> str:
    """Build an entity link that carries enough coordinates to reopen evidence."""
    anchor = observation.get("source_anchor", {}) or {}
    params: dict[str, str] = {"entity_id": str(entity.get("entity_id", ""))}
    dois = anchor.get("doi", "")
    if isinstance(dois, list):
        dois = dois[0] if dois else ""
    for key, value in (
        ("source_id", anchor.get("source_id")),
        ("page", anchor.get("pdf_page", anchor.get("page"))),
        ("record_id", anchor.get("record_id", observation.get("record_id"))),
        ("property_id", property_id),
        ("doi", dois),
        ("workbook", anchor.get("workbook")),
        ("sheet", anchor.get("sheet")),
        ("row", anchor.get("row")),
    ):
        if value not in (None, ""):
            params[key] = str(value)
    return "/polymers?" + urlencode(params)


def _source_context_link(entity: dict, observation: dict, property_id: str | None = None) -> str:
    return f"<br><a class='source-link' href='{_attr(_observation_href(entity, observation, property_id))}'>open source/workbook context</a>"


def _property_groups(entities: list[dict]) -> list[dict]:
    grouped: OrderedDict[str, dict] = OrderedDict()
    for entity in entities:
        for prop in entity.get("properties", []):
            key = str(prop.get("property_id", prop.get("label", "unknown")))
            group = grouped.setdefault(
                key,
                {
                    "property_id": key,
                    "label": prop.get("label", key),
                    "category": _category_for(key),
                    "observations": [],
                },
            )
            for observation in prop.get("observations", []):
                group["observations"].append(
                    {"entity": entity, "observation": observation}
                )
    return list(grouped.values())


def _format_number(value: float) -> str:
    if value == 0:
        return "0"
    if abs(value) >= 1000 or abs(value) < 0.01:
        return f"{value:.2g}"
    return f"{value:.3g}"


PAPER_PALETTE = (
    "#287d8e",
    "#c17b4a",
    "#6e63a6",
    "#4c78a8",
    "#8c9a5b",
    "#b65c6c",
    "#5c8a72",
    "#8a6d59",
)


def _paper_identity(item: dict) -> tuple[str, str]:
    """Return a stable grouping key and compact label for one observation's paper."""
    observation = item.get("observation", {})
    anchor = observation.get("source_anchor", {}) or {}
    dois = anchor.get("doi", [])
    if isinstance(dois, str):
        dois = [dois]
    if dois and dois[0]:
        doi = str(dois[0]).strip()
        return f"doi:{doi.lower()}", doi
    if anchor.get("source_id"):
        source_id = str(anchor["source_id"])
        return f"source:{source_id}", source_id
    record_id = anchor.get("record_id") or observation.get("record_id")
    if record_id:
        record_id = str(record_id)
        return f"record:{record_id}", record_id
    linked_papers = item.get("entity", {}).get("linked_papers", []) or []
    if linked_papers:
        label = str(linked_papers[0])
        return f"linked:{label}", label
    return "unattributed", "source not recorded"


def _paper_color(key: str) -> str:
    score = sum((index + 1) * ord(char) for index, char in enumerate(key))
    return PAPER_PALETTE[score % len(PAPER_PALETTE)]


def _chart_records(group: dict, source_records: dict[str, dict]) -> list[dict]:
    records: list[dict] = []
    for index, item in enumerate(group.get("observations", [])):
        observation = item["observation"]
        value = _numeric_value(observation)
        if value is None or not math.isfinite(value):
            continue
        entity = item["entity"]
        paper_key, paper_label = _paper_identity(item)
        anchor = observation.get("source_anchor", {}) or {}
        records.append(
            {
                "index": index,
                "value": value,
                "observation_id": observation.get("observation_id") or "",
                "value_display": _value(observation),
                "uncertainty": _numeric_uncertainty(observation),
                "unit": observation.get("unit") or "",
                "entity_id": entity.get("entity_id") or "",
                "entity_name": entity.get("canonical_name") or entity.get("entity_id") or "",
                "condition": observation.get("condition") or "Condition not reported",
                "condition_fields": observation.get("condition_fields") or [],
                "method": observation.get("method") or "",
                "value_type": observation.get("value_type") or "",
                "review_status": observation.get("review_status") or "",
                "quality_status": observation.get("quality_status") or "unverified",
                "quality_flags": list(observation.get("quality_flags") or []),
                "physical_checks": list(observation.get("physical_checks") or []),
                "paper_key": paper_key,
                "paper_label": paper_label,
                "color": _paper_color(paper_key),
                "href": _observation_href(entity, observation, group.get("property_id")),
                "evidence_html": _anchor(anchor, entity.get("linked_papers", []), source_records),
            }
        )
    return records


def _paired_chart_group(entities: list[dict], source_records: dict[str, dict]) -> dict:
    by_entity_record: OrderedDict[tuple[str, str], dict] = OrderedDict()
    for entity in entities:
        entity_id = str(entity.get("entity_id", ""))
        for prop in entity.get("properties", []):
            property_id = str(prop.get("property_id", ""))
            if property_id not in {"electrical_conductivity", "seebeck_coefficient"}:
                continue
            for observation in prop.get("observations", []):
                record_id = observation.get("record_id") or (observation.get("source_anchor", {}) or {}).get("record_id")
                value = _numeric_value(observation)
                if not record_id or value is None or not math.isfinite(value):
                    continue
                key = (entity_id, str(record_id))
                record = by_entity_record.setdefault(key, {"entity": entity, "record_id": str(record_id)})
                record[property_id] = {"observation": observation, "number": value}

    points: list[dict] = []
    for pair_index, pair in enumerate(by_entity_record.values()):
        sigma = pair.get("electrical_conductivity")
        seebeck = pair.get("seebeck_coefficient")
        if not sigma or not seebeck:
            continue
        entity = pair["entity"]
        sigma_obs = sigma["observation"]
        seebeck_obs = seebeck["observation"]
        paper_key, paper_label = _paper_identity({"entity": entity, "observation": sigma_obs})
        sigma_condition = sigma_obs.get("condition") or "condition not reported"
        seebeck_condition = seebeck_obs.get("condition") or "condition not reported"
        condition = sigma_condition if sigma_condition == seebeck_condition else f"σ: {sigma_condition}; S: {seebeck_condition}"
        sigma_fields = sigma_obs.get("condition_fields") or []
        seebeck_fields = seebeck_obs.get("condition_fields") or []
        condition_fields = sigma_fields or seebeck_fields
        pairing = transport_pair_status(sigma_obs, seebeck_obs)
        points.append(
            {
                "index": pair_index,
                "record_id": pair["record_id"],
                "observation_id": seebeck_obs.get("observation_id") or "",
                "observation_ids": [sigma_obs.get("observation_id"), seebeck_obs.get("observation_id")],
                "value": seebeck["number"],
                "value_display": _value(seebeck_obs),
                "uncertainty": _numeric_uncertainty(seebeck_obs),
                "unit": seebeck_obs.get("unit") or "",
                "x_value": sigma["number"],
                "x_display": _value(sigma_obs),
                "x_uncertainty": _numeric_uncertainty(sigma_obs),
                "x_unit": sigma_obs.get("unit") or "",
                "entity_id": entity.get("entity_id") or "",
                "entity_name": entity.get("canonical_name") or entity.get("entity_id") or "",
                "condition": condition,
                "condition_fields": condition_fields,
                "method": sigma_obs.get("method") or seebeck_obs.get("method") or "",
                "value_type": "same-record σ–Seebeck pair",
                "pair_evidence_status": pairing,
                "pair_evidence_label": PAIR_EVIDENCE_LABELS[pairing],
                "pair_excluded": pairing in EXCLUDED_PAIR_STATES,
                "pair_matched": pairing in MATCHED_PAIR_STATES,
                "sigma_condition": sigma_condition,
                "seebeck_condition": seebeck_condition,
                "sigma_condition_fields": sigma_fields,
                "seebeck_condition_fields": seebeck_fields,
                "review_status": sigma_obs.get("review_status") or seebeck_obs.get("review_status") or "",
                "quality_status": sigma_obs.get("quality_status") or seebeck_obs.get("quality_status") or "unverified",
                "quality_flags": sorted(set((sigma_obs.get("quality_flags") or []) + (seebeck_obs.get("quality_flags") or []))),
                "physical_checks": list(sigma_obs.get("physical_checks") or []) + list(seebeck_obs.get("physical_checks") or []),
                "paper_key": paper_key,
                "paper_label": paper_label,
                "color": _paper_color(paper_key),
                "href": _observation_href(entity, sigma_obs, "electrical_conductivity"),
                "evidence_html": (
                    f"<a href='{_attr(_observation_href(entity, sigma_obs, 'electrical_conductivity'))}'>Open conductivity evidence</a>"
                    f"<br>{_anchor(sigma_obs.get('source_anchor', {}), entity.get('linked_papers', []), source_records)}"
                    f"<br>{_text(sigma_obs.get('pairing_locator') or '')}"
                    f"<br><a href='{_attr(_observation_href(entity, seebeck_obs, 'seebeck_coefficient'))}'>Open Seebeck evidence</a>"
                    f"<br>{_anchor(seebeck_obs.get('source_anchor', {}), entity.get('linked_papers', []), source_records)}"
                    f"<br>{_text(seebeck_obs.get('pairing_locator') or '')}"
                ),
            }
        )
    return {
        "property_id": "__sigma_seebeck__",
        "label": "σ–Seebeck comparison",
        "category": "Transport",
        "kind": "paired",
        "x_label": "σ (S cm⁻¹)",
        "y_label": "Seebeck S (µV K⁻¹)",
        "points": points,
    }


def _paired_overview(group: dict) -> str:
    candidates = group.get("points", [])
    points = [point for point in candidates if not point.get("pair_excluded")]
    excluded_count = len(candidates) - len(points)
    if not points:
        if not excluded_count:
            return "<div class='paired-overview chart-empty'>No same-record conductivity–Seebeck candidates are available yet.</div>"
        return (
            "<div class='paired-overview chart-empty'>All candidates have been excluded by evidence review. "
            f"<button class='chart-open' type='button' data-property-id='{_attr(group['property_id'])}'>Inspect candidates</button></div>"
        )
    x_values = [float(point["x_value"]) for point in points]
    y_values = [float(point["value"]) for point in points]
    use_log_x = all(value > 0 for value in x_values) and max(x_values) / min(x_values) >= 100
    positive_x = [value for value in x_values if value > 0]
    use_symlog_x = (not use_log_x and positive_x and max(positive_x) / min(positive_x) >= 100)
    symlog_linthresh = max(min(positive_x) / 10, 1e-9) if use_symlog_x else 1.0
    def transform_x(value: float) -> float:
        if use_log_x:
            return math.log10(value)
        if use_symlog_x:
            return math.copysign(math.log10(1 + abs(value) / symlog_linthresh), value)
        return value
    def inverse_x(value: float) -> float:
        if use_log_x:
            return 10 ** value
        if use_symlog_x:
            return math.copysign(symlog_linthresh * (10 ** abs(value) - 1), value)
        return value
    x_transformed = [transform_x(value) for value in x_values]
    x_low, x_high = min(x_transformed), max(x_transformed)
    y_low, y_high = min(y_values), max(y_values)
    if math.isclose(x_low, x_high):
        x_low -= 1
        x_high += 1
    if math.isclose(y_low, y_high):
        y_low -= 1
        y_high += 1
    x_pad = (x_high - x_low) * 0.08
    y_pad = (y_high - y_low) * 0.12
    if use_symlog_x and min(x_values) >= 0:
        x_low, x_high = 0.0, x_high + x_pad
    else:
        x_low, x_high = x_low - x_pad, x_high + x_pad
    y_low, y_high = y_low - y_pad, y_high + y_pad
    width, height = 640, 280
    left, right, top, bottom = 64, 610, 28, 218
    marks: list[str] = []
    for index, point in enumerate(points):
        x_value = transform_x(float(point["x_value"]))
        x = left + (right - left) * ((x_value - x_low) / (x_high - x_low))
        y = bottom - (bottom - top) * ((point["value"] - y_low) / (y_high - y_low))
        title = f"σ={point['x_display']} {point['x_unit']}; S={point['value_display']} {point['unit']}; {point['entity_name']}; record {point['record_id']}"
        marks.append(
            f"<a href='{_attr(point['href'])}'><circle class='paired-overview-point chart-point' cx='{x:.1f}' cy='{y:.1f}' r='6' "
            f"data-record-index='{index}' data-paper-key='{_attr(point['paper_key'])}' style='fill:{_attr(point['color'])}'><title>{_text(title)}</title></circle></a>"
        )
    x_low_label = _format_number(inverse_x(x_low))
    x_high_label = _format_number(inverse_x(x_high))
    svg = (
        f"<svg class='paired-overview-chart' viewBox='0 0 {width} {height}' role='img' aria-label='Electrical conductivity versus Seebeck coefficient'>"
        f"<rect x='{left}' y='{top}' width='{right - left}' height='{bottom - top}' class='chart-frame'/>"
        f"<line x1='{left}' y1='{(top + bottom) / 2}' x2='{right}' y2='{(top + bottom) / 2}' class='chart-grid'/><text x='8' y='{top + 4}' class='chart-label'>{_text(_format_number(y_high))}</text>"
        f"<text x='8' y='{bottom + 4}' class='chart-label'>{_text(_format_number(y_low))}</text>"
        f"<text x='{left}' y='{height - 28}' class='chart-label'>{_text(x_low_label)}</text><text x='{right - 22}' y='{height - 28}' class='chart-label'>{_text(x_high_label)}</text>"
        f"<text x='{(left + right) / 2 - 42}' y='{height - 7}' class='chart-axis-title'>σ (S cm⁻¹)</text>"
        f"<text transform='translate(14 {(top + bottom) / 2 + 40}) rotate(-90)' class='chart-axis-title'>Seebeck S (µV K⁻¹)</text>"
        f"{''.join(marks)}</svg>"
    )
    return (
        f"<article id='sigma-seebeck' class='paired-overview metric-card chart-wrap' data-property-id='{_attr(group['property_id'])}' tabindex='0' role='button' "
        f"aria-label='Open interactive sigma Seebeck plot'><div class='metric-head'><div><h3>σ–Seebeck comparison</h3>"
        f"<span class='id'>same-record pairs</span></div><span class='count'>{len(points)} pairs</span></div>"
        f"<div class='metric-unit'>x: σ (S cm⁻¹) · y: Seebeck S (µV K⁻¹) · {'log-x' if use_log_x else ('symlog-x' if use_symlog_x else 'linear-x')}</div>{svg}"
        f"<button type='button' class='chart-open' data-property-id='{_attr(group['property_id'])}'>Open interactive plot</button>"
        f"<p class='muted paired-note'>{excluded_count} candidates excluded by evidence review. "
        "Use the interactive plot to inspect matched conditions, exploratory pairs and exclusions. "
        "<a href='/benchmark/'>See the DPP figure audit</a>.</p></article>"
    )


def _property_chart(group: dict) -> str:
    points = []
    for index, item in enumerate(group.get("observations", [])):
        number = _numeric_value(item["observation"])
        if number is not None and math.isfinite(number):
            points.append((index, number, item))
    if not points:
        return "<div class='chart-empty'>No numeric observations to plot yet.</div>"

    values = [point[1] for point in points]
    positive = all(value > 0 for value in values)
    use_log = positive and max(values) / min(values) >= 1000
    transformed = [math.log10(value) for value in values] if use_log else values
    low, high = min(transformed), max(transformed)
    if math.isclose(low, high):
        low -= 1
        high += 1
    width, height = 640, 220
    left, right, top, bottom = 50, 610, 24, 188
    spread = max(1, len(points) - 1)
    circles: list[str] = []
    paper_labels: OrderedDict[str, str] = OrderedDict()
    for point_number, (index, value, item) in enumerate(points):
        transformed_value = transformed[point_number]
        x = left + (right - left) * (point_number / spread)
        y = bottom - (bottom - top) * ((transformed_value - low) / (high - low))
        observation = item["observation"]
        entity = item["entity"]
        condition = str(observation.get("condition") or "condition not reported")
        paper_key, paper_label = _paper_identity(item)
        paper_labels.setdefault(paper_key, paper_label)
        paper_color = _paper_color(paper_key)
        href = _observation_href(entity, observation, group.get("property_id"))
        title = (
            f"{entity.get('canonical_name', '')}: {_value(observation)} {observation.get('unit', '')}; "
            f"{condition}; paper: {paper_label}"
        )
        uncertainty = _numeric_uncertainty(observation)
        error_html = ""
        if uncertainty is not None:
            lower_value = value - uncertainty
            upper_value = value + uncertainty
            if use_log and lower_value > 0:
                lower_transformed = math.log10(lower_value)
                upper_transformed = math.log10(upper_value)
            elif use_log:
                lower_transformed = low
                upper_transformed = math.log10(upper_value)
            else:
                lower_transformed = lower_value
                upper_transformed = upper_value
            error_top = max(top, min(bottom, bottom - (bottom - top) * ((upper_transformed - low) / (high - low))))
            error_bottom = max(top, min(bottom, bottom - (bottom - top) * ((lower_transformed - low) / (high - low))))
            error_html = (
                f"<line x1='{x:.1f}' x2='{x:.1f}' y1='{error_top:.1f}' y2='{error_bottom:.1f}' class='chart-error'/>"
                f"<line x1='{x - 4:.1f}' x2='{x + 4:.1f}' y1='{error_top:.1f}' y2='{error_top:.1f}' class='chart-error'/>"
                f"<line x1='{x - 4:.1f}' x2='{x + 4:.1f}' y1='{error_bottom:.1f}' y2='{error_bottom:.1f}' class='chart-error'/>"
            )
        circles.append(
            error_html
            + f"<a href='{href}'><circle cx='{x:.1f}' cy='{y:.1f}' r='5' class='chart-point' "
            f"data-paper-key='{_attr(paper_key)}' style='fill:{_attr(paper_color)}'>"
            f"<title>{_text(title)}</title></circle></a>"
        )
    low_label = _format_number(10 ** low) if use_log else _format_number(low)
    high_label = _format_number(10 ** high) if use_log else _format_number(high)
    scale_label = "log scale" if use_log else "linear scale"
    svg = (
        f"<svg class='metric-chart' viewBox='0 0 {width} {height}' role='img' "
        f"aria-label='{_attr(group.get('label'))} observation plot'>"
        f"<rect x='{left}' y='{top}' width='{right - left}' height='{bottom - top}' class='chart-frame'/>"
        f"<line x1='{left}' y1='{(top + bottom) / 2}' x2='{right}' y2='{(top + bottom) / 2}' class='chart-grid'/>"
        f"<text x='4' y='{top + 4}' class='chart-label'>{_text(high_label)}</text>"
        f"<text x='4' y='{bottom + 4}' class='chart-label'>{_text(low_label)}</text>"
        + "".join(circles)
        + "</svg>"
    )
    visible_papers = list(paper_labels.items())[:8]
    legend = "".join(
        f"<span class='paper-legend-item' title='{_attr(label)}'>"
        f"<i class='paper-swatch' style='background:{_attr(_paper_color(key))}'></i>{_text(label)}</span>"
        for key, label in visible_papers
    )
    hidden_count = len(paper_labels) - len(visible_papers)
    if hidden_count > 0:
        legend += (
            f"<span class='paper-legend-more'>+ {hidden_count} more papers · hover a point for its DOI/source</span>"
    )
    return (
        f"<div class='chart-wrap' data-property-id='{_attr(group.get('property_id'))}' tabindex='0' "
        f"role='button' aria-label='Open interactive { _attr(group.get('label')) } plot'>{svg}"
        f"<div class='chart-scale'>{_text(scale_label)} · {_text(group.get('label'))}</div>"
        f"<div class='paper-legend' aria-label='Paper colour legend'>{legend}</div>"
        f"<button type='button' class='chart-open' data-property-id='{_attr(group.get('property_id'))}'>Open interactive plot</button></div>"
    )


def _metric_details(group: dict, source_records: dict[str, dict]) -> str:
    rows: list[str] = []
    for item in group.get("observations", []):
        entity = item["entity"]
        observation = item["observation"]
        rows.append(
            "<tr>"
            f"<td><strong>{_text(entity.get('canonical_name'))}</strong><br>"
            f"<span class='muted'>{_text(entity.get('entity_id'))}</span><br>"
            f"<a class='entity-link' href='{_attr(_observation_href(entity, observation, group.get('property_id')))}'>open entity and evidence</a></td>"
            f"<td class='value'>{_text(_value(observation))}</td>"
            f"<td>{_text(observation.get('unit'))}</td>"
            f"<td><div class='condition-tags'>{_condition_tags(observation)}</div></td>"
            f"<td>{_text(observation.get('method'))}</td>"
            f"<td class='evidence'>{_anchor(observation.get('source_anchor', {}), entity.get('linked_papers', []), source_records)}"
            f"{_source_context_link(entity, observation, group.get('property_id'))}"
            f"<br><span class='muted'>{_text(observation.get('value_type'))}</span></td>"
            f"<td><span class='status'>{_text(observation.get('review_status'))}</span></td>"
            "</tr>"
        )
    body = "".join(rows) or "<tr><td colspan='7' class='muted'>No observations yet.</td></tr>"
    return (
        f"<details class='metric-details'>"
        f"<summary>View {len(group.get('observations', []))} detailed observations and evidence</summary>"
        "<div class='table-wrap'><table><thead><tr>"
        "<th>Entity</th><th>Value</th><th>Unit</th><th>Condition</th>"
        "<th>Method</th><th>Evidence anchor</th><th>Status</th>"
        f"</tr></thead><tbody>{body}</tbody></table></div></details>"
    )


def _category_cards(groups: list[dict], source_records: dict[str, dict]) -> str:
    categories: OrderedDict[str, list[dict]] = OrderedDict()
    for group in groups:
        categories.setdefault(str(group.get("category", "Other")), []).append(group)
    cards: list[str] = []
    for category, category_groups in categories.items():
        metrics: list[str] = []
        for group in category_groups:
            units = sorted({str(item["observation"].get("unit", "")) for item in group["observations"] if item["observation"].get("unit")})
            metrics.append(
                f"<article class='metric-card'><div class='metric-head'><div><h3>{_text(group['label'])}</h3>"
                f"<span class='id'>{_text(group['property_id'])}</span></div><span class='count'>{len(group['observations'])} observations</span></div>"
                f"<div class='metric-unit'>{_text(' · '.join(units) or 'unit not recorded')}</div>"
                f"{_property_chart(group)}{_metric_details(group, source_records)}</article>"
            )
        cards.append(
            f"<section class='category-card'><div class='category-head'><h2>{_text(category)}</h2>"
            f"<span class='count'>{len(category_groups)} properties</span></div><div class='metric-grid'>{''.join(metrics)}</div></section>"
        )
    return "".join(cards)


def _pilot_counts() -> tuple[int, int]:
    path = WORKBENCH_ROOT / "data" / "registry" / "pilot_10_papers.json"
    if not path.exists():
        return 0, 0
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return 0, 0
    entries = payload.get("entries", [])
    return len(entries), len({item.get("source_id") for item in entries if item.get("source_id")})


def _property_group(group: dict, open_group: bool, source_records: dict[str, dict]) -> str:
    rows: list[str] = []
    for item in group["observations"]:
        entity = item["entity"]
        observation = item["observation"]
        rows.append(
            "<tr>"
            f"<td><strong>{_text(entity.get('canonical_name'))}</strong><br>"
            f"<span class='muted'>{_text(entity.get('entity_id'))}</span><br>"
            f"<a class='entity-link' href='{_attr(_observation_href(entity, observation, group.get('property_id')))}'>open entity and evidence</a></td>"
            f"<td class='value'>{_text(_value(observation))}</td>"
            f"<td>{_text(observation.get('unit'))}</td>"
            f"<td><div class='condition-tags'>{_condition_tags(observation)}</div></td>"
            f"<td>{_text(observation.get('method'))}</td>"
            f"<td class='evidence'>{_anchor(observation.get('source_anchor', {}), entity.get('linked_papers', []), source_records)}"
            f"{_source_context_link(entity, observation, group.get('property_id'))}"
            f"<br><span class='muted'>{_text(observation.get('value_type'))}</span></td>"
            f"<td><span class='status'>{_text(observation.get('review_status'))}</span></td>"
            "</tr>"
        )
    body = "".join(rows) or "<tr><td colspan='7' class='muted'>No observations yet.</td></tr>"
    return (
        f"<details class='property-group' {'open' if open_group else ''}>"
        f"<summary><span><span class='category-tag'>{_text(group.get('category', 'Other'))}</span> "
        f"<strong>{_text(group['label'])}</strong> "
        f"<span class='id'>{_text(group['property_id'])}</span></span>"
        f"<span class='count'>{len(group['observations'])} observations</span></summary>"
        "<div class='table-wrap'><table><thead><tr>"
        "<th>Entity</th><th>Value</th><th>Unit</th><th>Condition</th>"
        "<th>Method</th><th>Evidence anchor</th><th>Status</th>"
        f"</tr></thead><tbody>{body}</tbody></table></div></details>"
    )


def _plot_rows(plots: list[dict], labels: dict[str, str], source_records: dict[str, dict]) -> str:
    rows: list[str] = []
    for plot in plots:
        anchor = plot.get("source_anchor", {})
        digitization = plot.get("digitization", {})
        comparison = plot.get("comparison", {})
        properties = ", ".join(labels.get(item, item) for item in plot.get("property_ids", []))
        location = _anchor(anchor, [str(plot.get("paper_id", ""))], source_records)
        required = "original crop/image · calibration JSON · digitized CSV/Parquet · overlay PNG/SVG · point/coverage QA"
        rows.append(
            "<tr>"
            f"<td><strong>{_text(plot.get('plot_id'))}</strong><br>"
            f"<span class='muted'>{_text(plot.get('figure_id'))} / panel {_text(plot.get('panel'))}</span></td>"
            f"<td>{_text(properties)}<br><span class='muted'>{_text(plot.get('plot_type'))}</span></td>"
            f"<td class='evidence'>{location}</td>"
            f"<td><span class='status'>{_text(digitization.get('status'))}</span><br>"
            f"<span class='muted'>points: {_text(digitization.get('point_count'))}</span></td>"
            f"<td><span class='status'>{_text(comparison.get('status'))}</span><br>"
            f"<span class='muted'>coverage: {_text(comparison.get('coverage'))}; missing: {_text(comparison.get('missing_points'))}</span></td>"
            f"<td class='muted'>{_text(required)}</td>"
            "</tr>"
        )
    return "".join(rows) or "<tr><td colspan='6' class='muted'>No plot candidates yet.</td></tr>"


def property_payload() -> dict:
    entities = load_entities()
    return {
        "entities": entities,
        "property_groups": _property_groups(entities),
        "plots": load_plots(),
    }


def _interactive_assets(chart_data_json: str, initial_observation_id: str = "") -> str:
    return """
<div id="plot-modal" class="plot-modal" hidden aria-hidden="true">
  <div class="plot-backdrop" data-close-plot></div>
  <section class="plot-dialog" role="dialog" aria-modal="true" aria-labelledby="plot-dialog-title">
    <header class="plot-dialog-head">
      <div><h2 id="plot-dialog-title">Interactive property plot</h2><p id="plot-dialog-subtitle">Zoom, filter and inspect individual observations.</p></div>
      <button type="button" class="plot-close" id="plot-close" aria-label="Close interactive plot">×</button>
    </header>
    <div class="plot-toolbar">
      <label>Paper / source<select id="plot-paper-filter"><option value="">All papers and sources</option></select></label>
      <label>Material search<input id="plot-entity-filter" type="search" placeholder="name or entity id"></label>
      <label class="plot-check"><input id="plot-reviewed-only" type="checkbox"> Reviewed only</label>
      <label id="plot-pair-evidence-control" hidden>Pair evidence
        <select id="plot-pair-evidence"><option value="plottable">Comparison candidates</option><option value="matched">Matched reported conditions</option><option value="excluded">Excluded by evidence review</option></select>
      </label>
      <label class="plot-check"><input id="plot-open-source" type="checkbox" checked> Navigate to source on data click</label>
      <button type="button" id="plot-zoom-out" title="Zoom out">−</button>
      <button type="button" id="plot-zoom-reset">Reset view</button>
      <button type="button" id="plot-zoom-in" title="Zoom in">＋</button>
      <label>Plot width <input id="plot-width" class="plot-range" type="range" min="720" max="1500" step="10" value="1180"><output id="plot-width-value">1180 px</output></label>
      <label>Plot height <input id="plot-height" class="plot-range" type="range" min="280" max="720" step="10" value="430"><output id="plot-height-value">430 px</output></label>
      <label class="plot-check"><input id="plot-lock-ratio" type="checkbox"> Lock ratio</label>
      <button type="button" id="plot-size-reset">Reset size</button>
      <span class="plot-ratio" id="plot-ratio-value">ratio 2.74:1</span>
      <span class="plot-count" id="plot-count" role="status"></span>
    </div>
    <div class="plot-stage"><svg id="interactive-plot" viewBox="0 0 900 450" role="img" aria-label="Interactive property plot"></svg></div>
    <details class="plot-legend-disclosure"><summary>Show paper colour legend</summary><div class="interactive-legend" id="interactive-legend" aria-label="Filtered paper colour legend"></div></details>
    <div class="plot-table-wrap"><table class="plot-table"><thead><tr id="plot-table-head"><th>Material</th><th>Value</th><th>Condition</th><th>Paper / source</th><th>Evidence</th></tr></thead><tbody id="plot-table-body"></tbody></table></div>
  </section>
</div>
<script>
(() => {
  const CHARTS = __CHART_DATA__;
  const INITIAL_OBSERVATION_ID = __INITIAL_OBSERVATION_ID__;
  const modal = document.getElementById('plot-modal');
  const svg = document.getElementById('interactive-plot');
  const paperFilter = document.getElementById('plot-paper-filter');
  const entityFilter = document.getElementById('plot-entity-filter');
  const reviewedOnly = document.getElementById('plot-reviewed-only');
  const pairEvidence = document.getElementById('plot-pair-evidence');
  const openSourceOnClick = document.getElementById('plot-open-source');
  const tableBody = document.getElementById('plot-table-body');
  const tableHead = document.getElementById('plot-table-head');
  const legend = document.getElementById('interactive-legend');
  const count = document.getElementById('plot-count');
  const title = document.getElementById('plot-dialog-title');
  const subtitle = document.getElementById('plot-dialog-subtitle');
  const dialog = document.querySelector('.plot-dialog');
  const widthInput = document.getElementById('plot-width');
  const heightInput = document.getElementById('plot-height');
  const widthOutput = document.getElementById('plot-width-value');
  const heightOutput = document.getElementById('plot-height-value');
  const lockRatio = document.getElementById('plot-lock-ratio');
  const ratioOutput = document.getElementById('plot-ratio-value');
  const NS = 'http://www.w3.org/2000/svg';
  const BASE = {width: 900, height: 450, left: 78, right: 860, top: 34, bottom: 365};
  const state = {id: '', group: null, records: [], filtered: [], zoom: 1, selected: null, selectedPaper: null, canvasWidth: 1180, canvasHeight: 430, ratio: 1180 / 430};

  const escapeHTML = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const escapeAttr = (value) => escapeHTML(value);
  const formatNumber = (value) => {
    const number = Number(value);
    if (!Number.isFinite(number)) return '';
    if (number === 0) return '0';
    if (Math.abs(number) >= 1000 || Math.abs(number) < 0.01) return number.toExponential(2).replace('e+', 'e');
    return number.toPrecision(4).replace(/\\.0+$/, '');
  };
  const reviewed = (record) => /^(reviewed|verified|approved)$/i.test(record.review_status || '');
  const conditionHTML = (record) => {
    const fields = record.condition_fields || [];
    if (!fields.length) return `<span class="condition-tag"><span>${escapeHTML(record.condition || 'Condition not reported')}</span></span>`;
    return fields.map((field) => `<span class="condition-tag"><strong>${escapeHTML(field.label || field.key || 'Condition')}</strong><span>${escapeHTML(field.value || '')}</span></span>`).join('');
  };
  const pairedConditions = (record) => {
    if (record.sigma_condition === record.seebeck_condition) return conditionHTML(record);
    return `<div><strong>σ</strong> ${conditionHTML({condition: record.sigma_condition, condition_fields: record.sigma_condition_fields})}</div>
      <div><strong>S</strong> ${conditionHTML({condition: record.seebeck_condition, condition_fields: record.seebeck_condition_fields})}</div>`;
  };
  const makeSvg = (name, attrs, parent = svg, text = '') => {
    const element = document.createElementNS(NS, name);
    Object.entries(attrs || {}).forEach(([key, value]) => element.setAttribute(key, value));
    if (text) element.textContent = text;
    parent.appendChild(element);
    return element;
  };
  const transformedRange = (records, field = 'value', logThreshold = 1000, allowSymlog = false) => {
    const values = records.map((record) => Number(record[field])).filter(Number.isFinite);
    const positive = values.length > 0 && values.every((value) => value > 0);
    const useLog = positive && Math.max(...values) / Math.min(...values) >= logThreshold;
    const positiveValues = values.filter((value) => value > 0);
    const useSymlog = !useLog && allowSymlog && positiveValues.length > 0 && Math.max(...positiveValues) / Math.min(...positiveValues) >= logThreshold;
    const linthresh = useSymlog ? Math.max(Math.min(...positiveValues) / 10, Number.EPSILON) : 1;
    const transform = (value) => useLog ? Math.log10(value) : (useSymlog ? Math.sign(value) * Math.log10(1 + Math.abs(value) / linthresh) : value);
    const inverse = (value) => useLog ? 10 ** value : (useSymlog ? Math.sign(value) * linthresh * (10 ** Math.abs(value) - 1) : value);
    const transformed = values.map(transform);
    let low = Math.min(...transformed);
    let high = Math.max(...transformed);
    if (low === high) { low -= 1; high += 1; }
    if (useSymlog && Math.min(...values) >= 0) low = 0;
    return {useLog, useSymlog, low, high, transform, inverse};
  };
  const niceTickValues = (scale) => {
    if (scale.useLog) {
      const values = [];
      for (let exponent = Math.ceil(scale.low); exponent <= Math.floor(scale.high); exponent++) values.push(10 ** exponent);
      if (values.length >= 2) return values;
    }
    if (!scale.useSymlog) {
      const interval = (scale.high - scale.low) / 4;
      const magnitude = 10 ** Math.floor(Math.log10(interval));
      const normalized = interval / magnitude;
      const factor = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 2.5 ? 2.5 : normalized <= 7.5 ? 5 : 10;
      const step = factor * magnitude;
      const values = [];
      for (let value = Math.ceil(scale.low / step) * step; value <= scale.high + step * 1e-9; value += step) values.push(Math.abs(value) < step * 1e-9 ? 0 : value);
      if (values.length >= 2) return values;
    }
    return [0, 0.25, 0.5, 0.75, 1].map((fraction) => scale.inverse(scale.low + (scale.high - scale.low) * fraction));
  };
  const formatTick = (value, logarithmic = false) => {
    if (logarithmic && value > 0) {
      const superscripts = {'-':'⁻','0':'⁰','1':'¹','2':'²','3':'³','4':'⁴','5':'⁵','6':'⁶','7':'⁷','8':'⁸','9':'⁹'};
      return `10${String(Math.round(Math.log10(value))).split('').map((character) => superscripts[character]).join('')}`;
    }
    return String(Number(Number(value).toPrecision(5)));
  };
  const activeRecords = () => {
    const selectedPaper = paperFilter.value;
    const query = entityFilter.value.trim().toLowerCase();
    return state.records.filter((record) => {
      if (selectedPaper && record.paper_key !== selectedPaper) return false;
      if (state.group.kind === 'paired') {
        if (pairEvidence.value === 'excluded' && !record.pair_excluded) return false;
        if (pairEvidence.value !== 'excluded' && record.pair_excluded) return false;
        if (pairEvidence.value === 'matched' && !record.pair_matched) return false;
      }
      if (reviewedOnly.checked && !reviewed(record)) return false;
      if (query && !`${record.entity_name} ${record.entity_id}`.toLowerCase().includes(query)) return false;
      return true;
    });
  };
  const setViewBox = () => {
    const zoom = state.zoom;
    const width = BASE.width / zoom;
    const height = BASE.height / zoom;
    svg.setAttribute('viewBox', `${(BASE.width - width) / 2} ${(BASE.height - height) / 2} ${width} ${height}`);
  };
  const applyCanvasSize = (changed = '') => {
    if (lockRatio.checked) {
      if (changed === 'height') state.canvasWidth = Math.round(state.canvasHeight * state.ratio / 10) * 10;
      else state.canvasHeight = Math.round(state.canvasWidth / state.ratio / 10) * 10;
      state.canvasWidth = Math.max(720, Math.min(1500, state.canvasWidth));
      state.canvasHeight = Math.max(280, Math.min(720, state.canvasHeight));
      widthInput.value = String(state.canvasWidth);
      heightInput.value = String(state.canvasHeight);
    } else {
      state.canvasWidth = Number(widthInput.value);
      state.canvasHeight = Number(heightInput.value);
    }
    dialog.style.width = `${state.canvasWidth}px`;
    svg.style.height = `${state.canvasHeight}px`;
    widthOutput.textContent = `${state.canvasWidth} px`;
    heightOutput.textContent = `${state.canvasHeight} px`;
    ratioOutput.textContent = `ratio ${(state.canvasWidth / state.canvasHeight).toFixed(2)}:1`;
  };
  const renderLegend = (records) => {
    const papers = new Map();
    records.forEach((record) => papers.set(record.paper_key, record));
    legend.innerHTML = [...papers.values()].map((record) => `<span class="paper-legend-item"><i class="paper-swatch" style="background:${escapeAttr(record.color)}"></i>${escapeHTML(record.paper_label)}</span>`).join('') || '<span class="muted">No matching papers.</span>';
  };
  const renderTable = (records) => {
    const paired = state.group.kind === 'paired';
    tableHead.innerHTML = paired
      ? '<th>Material</th><th>σ</th><th>Seebeck</th><th>Condition</th><th>Source</th>'
      : '<th>Material</th><th>Value</th><th>Condition</th><th>Source</th>';
    const sourceCell = (record) => {
      const quality = record.quality_flags && record.quality_flags.length
        ? `<span class="quality-flags">${escapeHTML(record.quality_status || 'unverified')}: ${escapeHTML(record.quality_flags.join(', '))}</span>`
        : `<span class="quality-flags">${escapeHTML(record.quality_status || 'unverified')}</span>`;
      const evidence = record.evidence_html
        ? `<details class="plot-evidence"><summary>Show source evidence</summary><div class="plot-evidence-body"><strong>Paper / source</strong><br>${escapeHTML(record.paper_label)}<br><span class="muted">${escapeHTML(record.review_status)}</span><br>${quality}<br>${record.evidence_html}</div></details>`
        : '<span class="muted">Source anchor not recorded</span>';
      const link = record.href ? `<br><a class="source-link" href="${escapeAttr(record.href)}">Open source context</a>` : '';
      return evidence + link;
    };
    tableBody.innerHTML = records.map((record) => `<tr data-record-index="${escapeAttr(record.index)}" class="${state.selected === record.index ? 'selected ' : ''}${state.selectedPaper && state.selectedPaper === record.paper_key ? 'paper-selected' : ''}">
      <td><a class="entity-link" target="_blank" rel="noopener" href="${escapeAttr(record.href)}">${escapeHTML(record.entity_name)}</a><br><span class="muted">${escapeHTML(record.entity_id)}</span></td>
      ${paired ? `<td class="value">${escapeHTML(record.x_display)} ${escapeHTML(record.x_unit)}</td><td class="value">${escapeHTML(record.value_display)} ${escapeHTML(record.unit)}</td>` : `<td class="value">${escapeHTML(record.value_display)} ${escapeHTML(record.unit)}</td>`}
      <td><div class="condition-tags">${paired ? pairedConditions(record) : conditionHTML(record)}</div></td>
      <td class="evidence">${paired ? `<strong>${escapeHTML(record.pair_evidence_label)}</strong><br>` : ''}${sourceCell(record)}<br><span class="muted">${escapeHTML(record.value_type)}</span></td>
    </tr>`).join('') || `<tr><td colspan="${paired ? 5 : 4}" class="muted">No observations match the current filters.</td></tr>`;
    tableBody.querySelectorAll('.plot-evidence summary').forEach((summary) => summary.addEventListener('click', (event) => event.stopPropagation()));
    tableBody.querySelectorAll('tr[data-record-index]').forEach((row) => row.addEventListener('click', (event) => {
      // Keep explicit links/details usable, but make a click on the data row
      // follow the same provenance route as a plotted point when enabled.
      if (event.target.closest('a, summary, button, input')) return;
      selectRecord(Number(row.dataset.recordIndex), openSourceOnClick.checked);
    }));
  };
  const selectRecord = (index, openSource = false) => {
    const record = state.records.find((item) => Number(item.index) === index);
    if (!record) return;
    state.selected = index;
    state.selectedPaper = record.paper_key || null;
    svg.classList.toggle('paper-highlight-active', Boolean(state.selectedPaper));
    svg.querySelectorAll('.interactive-point').forEach((point) => {
      const isPaper = Boolean(state.selectedPaper) && point.dataset.paperKey === state.selectedPaper;
      point.classList.toggle('paper-selected', isPaper);
      point.classList.toggle('selected', Number(point.dataset.recordIndex) === index);
    });
    tableBody.querySelectorAll('tr[data-record-index]').forEach((row) => {
      const rowRecord = state.records.find((item) => String(item.index) === String(row.dataset.recordIndex));
      row.classList.toggle('paper-selected', Boolean(rowRecord && state.selectedPaper && rowRecord.paper_key === state.selectedPaper));
      row.classList.toggle('selected', Number(row.dataset.recordIndex) === index);
    });
    const row = tableBody.querySelector(`tr[data-record-index="${CSS.escape(String(index))}"]`);
    if (row) row.scrollIntoView({block: 'nearest'});
    if (openSource && record.href) window.location.assign(record.href);
  };
  const renderPlot = () => {
    const records = activeRecords();
    const paired = state.group.kind === 'paired';
    if (state.selectedPaper && !records.some((record) => record.paper_key === state.selectedPaper)) {
      state.selected = null;
      state.selectedPaper = null;
    }
    state.filtered = records;
    count.textContent = `${records.length} of ${state.records.length} ${paired ? 'pair candidates' : 'numeric points'}`;
    renderLegend(records);
    renderTable(records);
    svg.innerHTML = '';
    svg.classList.toggle('paper-highlight-active', Boolean(state.selectedPaper));
    svg.setAttribute('aria-label', `${state.group.label} interactive plot`);
    setViewBox();
    if (!records.length || (paired && pairEvidence.value === 'excluded')) {
      const message = records.length ? 'Inspect excluded candidates in the table below.' : 'No observations match the current filters.';
      makeSvg('text', {x: 450, y: 220, 'text-anchor': 'middle', class: 'interactive-empty'}, svg, message);
      return;
    }
    const yRange = transformedRange(records, 'value', 1000);
    const xRange = paired ? transformedRange(records, 'x_value', 100, true) : null;
    const span = Math.max(1, records.length - 1);
    niceTickValues(yRange).forEach((yValue) => {
      const y = BASE.bottom - (BASE.bottom - BASE.top) * (yRange.transform(yValue) - yRange.low) / (yRange.high - yRange.low);
      makeSvg('line', {x1: BASE.left, y1: y, x2: BASE.right, y2: y, class: 'interactive-grid'});
      makeSvg('text', {x: BASE.left - 11, y: y + 4, 'text-anchor': 'end', class: 'interactive-label'}, svg, formatTick(yValue));
      makeSvg('line', {x1: BASE.left - 6, y1: y, x2: BASE.left, y2: y, class: 'interactive-tick-mark'});
    });
    if (paired) {
      niceTickValues(xRange).forEach((xValue) => {
        const x = BASE.left + (BASE.right - BASE.left) * (xRange.transform(xValue) - xRange.low) / (xRange.high - xRange.low);
        makeSvg('line', {x1: x, y1: BASE.top, x2: x, y2: BASE.bottom, class: 'interactive-grid'});
        makeSvg('text', {x, y: BASE.bottom + 25, 'text-anchor': 'middle', class: 'interactive-label'}, svg, formatTick(xValue, xRange.useLog));
        makeSvg('line', {x1: x, y1: BASE.bottom, x2: x, y2: BASE.bottom + 6, class: 'interactive-tick-mark'});
      });
    }
    makeSvg('rect', {x: BASE.left, y: BASE.top, width: BASE.right - BASE.left, height: BASE.bottom - BASE.top, class: 'interactive-frame'});
    if (paired) {
      makeSvg('text', {x: (BASE.left + BASE.right) / 2, y: BASE.height - 8, 'text-anchor': 'middle', class: 'interactive-axis-label'}, svg, state.group.x_label || 'x');
      makeSvg('text', {transform: `translate(17 ${(BASE.top + BASE.bottom) / 2}) rotate(-90)`, 'text-anchor': 'middle', class: 'interactive-axis-label'}, svg, state.group.y_label || 'y');
    }
    records.forEach((record, index) => {
      const transformed = yRange.transform(Number(record.value));
      const xTransformed = paired ? xRange.transform(Number(record.x_value)) : index;
      const x = paired
        ? BASE.left + (BASE.right - BASE.left) * (xTransformed - xRange.low) / (xRange.high - xRange.low)
        : BASE.left + (BASE.right - BASE.left) * index / span;
      const y = BASE.bottom - (BASE.bottom - BASE.top) * (transformed - yRange.low) / (yRange.high - yRange.low);
      const group = makeSvg('g', {}, svg);
      const uncertainty = Number(record.uncertainty);
      if (Number.isFinite(uncertainty)) {
        const lower = Number(record.value) - uncertainty;
        const upper = Number(record.value) + uncertainty;
        const lowerTransformed = yRange.useLog && lower <= 0 ? yRange.low : yRange.transform(lower);
        const upperTransformed = yRange.transform(upper);
        const topY = Math.max(BASE.top, Math.min(BASE.bottom, BASE.bottom - (BASE.bottom - BASE.top) * (upperTransformed - yRange.low) / (yRange.high - yRange.low)));
        const bottomY = Math.max(BASE.top, Math.min(BASE.bottom, BASE.bottom - (BASE.bottom - BASE.top) * (lowerTransformed - yRange.low) / (yRange.high - yRange.low)));
        makeSvg('line', {x1: x, x2: x, y1: topY, y2: bottomY, class: 'interactive-error'}, group);
        makeSvg('line', {x1: x - 5, x2: x + 5, y1: topY, y2: topY, class: 'interactive-error'}, group);
        makeSvg('line', {x1: x - 5, x2: x + 5, y1: bottomY, y2: bottomY, class: 'interactive-error'}, group);
      }
      const paperSelected = Boolean(state.selectedPaper) && record.paper_key === state.selectedPaper;
      const point = makeSvg('circle', {cx: x, cy: y, r: 6.5, tabindex: 0, role: 'button', class: `interactive-point${paperSelected ? ' paper-selected' : ''}${state.selected === record.index ? ' selected' : ''}`, fill: record.color, 'data-record-index': record.index, 'data-paper-key': record.paper_key}, group);
      const pointTitle = paired
        ? `${record.entity_name}: σ=${record.x_display} ${record.x_unit}; S=${record.value_display} ${record.unit}; ${record.condition}; paper: ${record.paper_label}`
        : `${record.entity_name}: ${record.value_display} ${record.unit}; ${record.condition}; paper: ${record.paper_label}`;
      makeSvg('title', {}, point, pointTitle);
      point.setAttribute('aria-label', pointTitle);
      point.addEventListener('keydown', (event) => {{
        if (event.key === 'Enter' || event.key === ' ') {{
          event.preventDefault();
          selectRecord(record.index, openSourceOnClick.checked);
        }}
      }});
    });
  };
  const populatePaperFilter = () => {
    const papers = [...new Map(state.records.map((record) => [record.paper_key, record.paper_label])).entries()].sort((a, b) => a[1].localeCompare(b[1]));
    paperFilter.replaceChildren(new Option('All papers and sources', ''));
    papers.forEach(([key, label]) => paperFilter.appendChild(new Option(label, key)));
  };
  const openPlot = (propertyId) => {
    const group = CHARTS[propertyId];
    if (!group) return;
    state.id = propertyId; state.group = group; state.records = group.points || []; state.selected = null; state.selectedPaper = null; state.zoom = 1;
    title.textContent = `${group.label} · interactive plot`;
    subtitle.textContent = group.kind === 'paired'
      ? 'Compare same-record candidates or filter to source-supported conditions.'
      : `${group.category} · filter by paper/source or material; click a data point or row to navigate to its source context; wheel and buttons zoom the view`;
    paperFilter.value = ''; entityFilter.value = ''; reviewedOnly.checked = false;
    pairEvidence.value = 'plottable';
    document.getElementById('plot-pair-evidence-control').hidden = group.kind !== 'paired';
    reviewedOnly.parentElement.hidden = group.kind === 'paired';
    populatePaperFilter();
    modal.hidden = false; modal.setAttribute('aria-hidden', 'false'); document.body.style.overflow = 'hidden';
    widthInput.value = String(state.canvasWidth); heightInput.value = String(state.canvasHeight); applyCanvasSize();
    renderPlot();
    document.getElementById('plot-close').focus();
  };
  const closePlot = () => { modal.hidden = true; modal.setAttribute('aria-hidden', 'true'); document.body.style.overflow = ''; };
  const changeZoom = (factor) => { state.zoom = Math.min(8, Math.max(1, state.zoom * factor)); renderPlot(); };
  document.querySelectorAll('.chart-wrap').forEach((chart) => {
    chart.addEventListener('click', (event) => {
      if (event.target.closest('a') || event.target.closest('.paper-legend')) return;
      openPlot(chart.dataset.propertyId);
    });
    chart.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); openPlot(chart.dataset.propertyId); }
    });
  });
  document.querySelectorAll('.chart-open').forEach((button) => button.addEventListener('click', (event) => { event.stopPropagation(); openPlot(button.dataset.propertyId); }));
  paperFilter.addEventListener('change', renderPlot); entityFilter.addEventListener('input', renderPlot); reviewedOnly.addEventListener('change', renderPlot);
  pairEvidence.addEventListener('change', renderPlot);
  document.getElementById('plot-zoom-in').addEventListener('click', () => changeZoom(1.35));
  document.getElementById('plot-zoom-out').addEventListener('click', () => changeZoom(1 / 1.35));
  document.getElementById('plot-zoom-reset').addEventListener('click', () => { state.zoom = 1; renderPlot(); });
  widthInput.addEventListener('input', () => { state.canvasWidth = Number(widthInput.value); applyCanvasSize('width'); });
  heightInput.addEventListener('input', () => { state.canvasHeight = Number(heightInput.value); applyCanvasSize('height'); });
  lockRatio.addEventListener('change', () => { if (lockRatio.checked) state.ratio = state.canvasWidth / state.canvasHeight; applyCanvasSize(); });
  document.getElementById('plot-size-reset').addEventListener('click', () => { state.canvasWidth = 1180; state.canvasHeight = 430; state.ratio = 1180 / 430; lockRatio.checked = false; widthInput.value = '1180'; heightInput.value = '430'; applyCanvasSize(); });
  svg.addEventListener('click', (event) => {{
    const target = event.target.closest('.interactive-point');
    if (target) {
      selectRecord(Number(target.dataset.recordIndex), openSourceOnClick.checked);
      return;
    }
    const screen = svg.getScreenCTM();
    if (!screen) return;
    const {x, y} = new DOMPoint(event.clientX, event.clientY).matrixTransform(screen.inverse());
    let nearest = null;
    let bestDistance = Infinity;
    svg.querySelectorAll('.interactive-point').forEach((point) => {{
      const dx = Number(point.getAttribute('cx')) - x;
      const dy = Number(point.getAttribute('cy')) - y;
      const distance = (dx * dx) + (dy * dy);
      if (distance < bestDistance) {{
        bestDistance = distance;
        nearest = point;
      }}
    }});
    if (nearest && bestDistance <= 14 * 14) selectRecord(Number(nearest.dataset.recordIndex), openSourceOnClick.checked);
  }});
  svg.addEventListener('wheel', (event) => { event.preventDefault(); changeZoom(event.deltaY < 0 ? 1.2 : 1 / 1.2); }, {passive: false});
  document.getElementById('plot-close').addEventListener('click', closePlot);
  document.querySelector('[data-close-plot]').addEventListener('click', closePlot);
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && !modal.hidden) closePlot(); });
  if (INITIAL_OBSERVATION_ID) {
    for (const [propertyId, candidate] of Object.entries(CHARTS)) {
      const match = (candidate.points || []).find((record) => record.observation_id === INITIAL_OBSERVATION_ID || (record.observation_ids || []).includes(INITIAL_OBSERVATION_ID));
      if (match) {
        openPlot(propertyId);
        if (match.pair_excluded) { pairEvidence.value = 'excluded'; renderPlot(); }
        selectRecord(Number(match.index), false);
        break;
      }
    }
  }
})();
</script>
""".replace("__CHART_DATA__", chart_data_json).replace("__INITIAL_OBSERVATION_ID__", json.dumps(initial_observation_id or ""))


def property_page(observation_id: str | None = None) -> str:
    entities = load_entities()
    groups = _property_groups(entities)
    plots = load_plots()
    source_records = _source_records()
    labels = {group["property_id"]: group["label"] for group in groups}
    observation_count = sum(len(group["observations"]) for group in groups)
    paper_ids = {paper for entity in entities for paper in entity.get("linked_papers", [])}
    plot_qa_count = sum(item.get("comparison", {}).get("status") != "verified" for item in plots)
    parsed_sources = len(source_records)
    paired_group = _paired_chart_group(entities, source_records)
    chart_data = {
        str(group["property_id"]): {
            "label": group.get("label", group["property_id"]),
            "category": group.get("category", "Other"),
            "points": _chart_records(group, source_records),
        }
        for group in groups
    }
    chart_data[paired_group["property_id"]] = paired_group
    chart_data_json = json.dumps(chart_data, ensure_ascii=False).replace("</", "<\\/")
    interactive_assets = _interactive_assets(chart_data_json, observation_id or "")

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Property Matrix · Organic Thermoelectric Database</title>
  <style>
    :root {{ color-scheme:dark; --bg:#0b1220; --panel:#172033; --line:#2a3850; --text:#e7edf6;
      --muted:#94a3b8; --accent:#7dd3fc; --green:#86efac; --amber:#fcd34d; --red:#fb7185; }}
    * {{ box-sizing:border-box; }} body {{ margin:0; background:linear-gradient(135deg,#0b1220,#111827);
      color:var(--text); font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif; }}
    .wrap {{ max-width:1500px; margin:0 auto; padding:30px 26px 60px; }}
    .nav {{ display:flex; gap:10px; margin-bottom:26px; flex-wrap:wrap; }} .nav a {{ color:var(--accent); text-decoration:none;
      border:1px solid var(--line); border-radius:8px; padding:7px 11px; }}
    .head {{ display:flex; justify-content:space-between; gap:20px; align-items:flex-start; }}
    h1 {{ margin:0 0 6px; font-size:30px; }} h2 {{ margin:0; font-size:18px; }}
    .subtitle,.muted {{ color:var(--muted); }} .badge {{ border:1px solid #735d16; border-radius:999px; padding:7px 12px;
      color:var(--amber); background:#30260d; white-space:nowrap; }}
    .cards {{ display:grid; grid-template-columns:repeat(5,1fr); gap:14px; margin:24px 0; }}
    .card,.panel {{ background:rgba(23,32,51,.92); border:1px solid var(--line); border-radius:15px; }}
    .card {{ padding:18px; }} .label {{ color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.08em; }}
    .big {{ font-size:26px; margin-top:5px; }} .panel {{ padding:20px; margin-top:18px; }}
    .panel-head {{ display:flex; justify-content:space-between; align-items:center; gap:15px; margin-bottom:14px; }}
    .notice {{ border-left:3px solid var(--accent); padding:12px 14px; background:#10283a; color:#d9f4ff; border-radius:8px; margin:12px 0 0; }}
    .property-group {{ border:1px solid var(--line); border-radius:12px; margin:12px 0; overflow:hidden; }}
    summary {{ cursor:pointer; list-style:none; display:flex; justify-content:space-between; gap:15px; align-items:center;
      padding:15px 16px; background:#141d2c; }} summary::-webkit-details-marker {{ display:none; }}
    summary:before {{ content:'＋'; color:var(--accent); margin-right:8px; }} details[open] summary:before {{ content:'−'; }}
    .count {{ color:var(--muted); font-size:12px; white-space:nowrap; }} .id {{ color:#c4b5fd; font-family:ui-monospace,monospace; font-size:12px; }}
    .category-grid {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px; margin-top:14px; }}
    .category-card {{ border:1px solid var(--line); border-radius:12px; padding:14px; background:#101827; }}
    .category-head,.metric-head {{ display:flex; justify-content:space-between; align-items:flex-start; gap:10px; }}
    .category-head h2 {{ font-size:16px; margin:0; }} .metric-grid {{ display:grid; gap:10px; margin-top:12px; }}
    .metric-card {{ border:1px solid #334155; border-radius:10px; padding:11px; background:#141d2c; }}
    .metric-head h3 {{ font-size:14px; margin:0; }} .metric-unit {{ color:var(--muted); font-size:11px; margin-top:3px; }}
    .category-tag {{ color:#c4b5fd; border:1px solid #51458a; border-radius:999px; padding:2px 7px; font-size:11px; margin-right:6px; }}
    .metric-chart {{ display:block; width:100%; height:190px; margin-top:10px; overflow:visible; background:#fff; border-radius:4px; }}
    .paired-overview {{ margin:14px 0; }} .paired-overview-chart {{ display:block; width:100%; height:280px; margin-top:10px; overflow:visible; background:#fff; border-radius:4px; }}
    .chart-axis-title {{ fill:#26343a; font-family:Arial,Helvetica,sans-serif; font-size:12px; font-weight:600; }} .paired-note {{ margin:6px 0 0; font-size:12px; }}
    .chart-frame {{ fill:none; stroke:#26343a; stroke-width:1.15; pointer-events:none; }} .chart-grid {{ stroke:#dce3e6; stroke-width:1; }} .chart-error {{ stroke:#9a6b1f; stroke-width:1.25; }}
    .chart-label {{ fill:#46575e; font-family:Arial,Helvetica,sans-serif; font-size:11px; }} .chart-point {{ fill:#287d8e; stroke:#fff; stroke-width:1.35; cursor:pointer; }}
    .chart-point:hover {{ fill:#b65c4a; r:7; }} .chart-scale {{ color:var(--muted); font-size:11px; }}
    .paper-legend {{ display:flex; flex-wrap:wrap; gap:5px 12px; margin-top:5px; color:var(--muted); font-size:11px; }}
    .paper-legend-item {{ display:inline-flex; align-items:center; gap:4px; max-width:260px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
    .paper-swatch {{ width:8px; height:8px; border-radius:50%; flex:0 0 auto; display:inline-block; }}
    .paper-legend-more {{ color:#cbd5e1; font-style:italic; }}
    .chart-wrap {{ position:relative; cursor:zoom-in; }}
    .chart-open {{ border:1px solid #3b82f6; border-radius:7px; padding:5px 9px; margin-top:7px; color:#dbeafe; background:#102a43; cursor:pointer; font-size:11px; }}
    .chart-open:hover {{ background:#164e78; }}
    .point-list {{ display:flex; flex-wrap:wrap; gap:5px; margin-top:7px; }} .point-label {{ display:flex; align-items:flex-start; gap:4px; color:#cbd5e1; font-size:11px; }}
    .point-label small {{ color:var(--muted); margin-left:2px; }} .point-dot {{ display:inline-block; width:7px; height:7px; border-radius:50%; background:var(--accent); margin-top:5px; flex:0 0 auto; }}
    .chart-empty {{ color:var(--muted); font-size:12px; padding:16px 0 5px; }} .entity-link,.source-link {{ color:var(--accent); font-size:12px; text-decoration:none; }}
    .entity-link:hover,.source-link:hover {{ color:#fcd34d; text-decoration:underline; }}
    .condition-tags {{ display:flex; flex-wrap:wrap; gap:5px; min-width:260px; }} .condition-tag {{ display:inline-flex; flex-direction:column; gap:1px; max-width:290px; padding:4px 6px; border:1px solid #334155; border-radius:6px; background:#111b2b; color:#dbeafe; font-size:11px; word-break:break-word; }}
    .condition-tag strong {{ color:#93c5fd; font-size:10px; font-weight:600; }}
    .metric-details {{ border-top:1px dashed #3b4a61; margin-top:8px; padding-top:5px; }}
    .metric-details summary {{ padding:5px 0; background:transparent; color:var(--accent); font-size:12px; }}
    .metric-details .table-wrap {{ max-height:520px; overflow:auto; }}
    .metric-details table {{ min-width:980px; }}
    .plot-modal[hidden] {{ display:none; }}
    .plot-modal {{ position:fixed; inset:0; z-index:50; display:flex; align-items:center; justify-content:center; padding:22px; }}
    .plot-backdrop {{ position:absolute; inset:0; background:rgba(2,6,23,.82); backdrop-filter:blur(3px); }}
    .plot-dialog {{ position:relative; z-index:1; width:min(1180px,96vw); max-width:96vw; max-height:94vh; overflow:auto; display:flex; flex-direction:column; background:#101827; border:1px solid #475569; border-radius:15px; box-shadow:0 24px 80px rgba(0,0,0,.55); }}
    .plot-dialog-head {{ display:flex; justify-content:space-between; gap:20px; align-items:flex-start; padding:18px 20px 12px; border-bottom:1px solid var(--line); }}
    .plot-dialog-head h2 {{ margin:0; font-size:20px; }} .plot-dialog-head p {{ margin:3px 0 0; color:var(--muted); font-size:12px; }}
    .plot-close {{ border:1px solid #475569; border-radius:7px; background:#172033; color:#e2e8f0; font-size:20px; line-height:1; width:34px; height:34px; cursor:pointer; }}
    .plot-toolbar {{ display:flex; flex-wrap:wrap; align-items:end; gap:9px 12px; padding:12px 20px; border-bottom:1px solid var(--line); background:#141d2c; }}
    .plot-toolbar label {{ display:flex; flex-direction:column; gap:3px; color:var(--muted); font-size:11px; }}
    .plot-toolbar select,.plot-toolbar input {{ min-height:31px; border:1px solid #475569; border-radius:6px; background:#0b1220; color:var(--text); padding:5px 8px; font:inherit; }}
    .plot-toolbar input[type='range'] {{ width:120px; min-height:auto; padding:0; border:0; accent-color:#38bdf8; }} .plot-toolbar output,.plot-ratio {{ color:#cbd5e1; font-size:11px; }}
    .plot-toolbar input[type='checkbox'] {{ min-height:auto; accent-color:#38bdf8; }} .plot-check {{ flex-direction:row !important; align-items:center; padding-bottom:7px; }}
    .plot-toolbar button {{ min-height:31px; border:1px solid #475569; border-radius:6px; background:#172033; color:#e2e8f0; padding:5px 10px; cursor:pointer; }}
    .plot-toolbar button:hover {{ background:#24344f; }} .plot-count {{ color:var(--muted); font-size:12px; margin-left:auto; padding-bottom:7px; }}
    .plot-stage {{ min-height:250px; padding:14px 20px 4px; background:#e9eef0; overflow:hidden; }}
    #interactive-plot {{ display:block; width:100%; height:min(44vh,430px); min-height:250px; background:#fff; border:1px solid #cad4d8; border-radius:4px; cursor:grab; }}
    #interactive-plot:active {{ cursor:grabbing; }} .interactive-frame {{ fill:none; stroke:#26343a; stroke-width:1.25; pointer-events:none; }} .interactive-grid {{ stroke:#dce3e6; stroke-width:1; }} .interactive-tick-mark {{ stroke:#26343a; stroke-width:1.1; }}
    .interactive-label {{ fill:#46575e; font-family:Arial,Helvetica,sans-serif; font-size:12px; }} .interactive-axis-label {{ fill:#26343a; font-family:Arial,Helvetica,sans-serif; font-size:13px; font-weight:600; }}
    .interactive-point {{ stroke:#fff; stroke-width:1.4; cursor:pointer; transition:opacity .12s,filter .12s,stroke-width .12s; }}
    #interactive-plot.paper-highlight-active .interactive-point:not(.paper-selected) {{ opacity:.18; filter:grayscale(1); }} .interactive-point.paper-selected {{ opacity:1; stroke:#26343a; stroke-width:2.4; }} .interactive-point.selected {{ stroke:#111; stroke-width:3.2; }}
    .interactive-error {{ stroke:#9a6b1f; stroke-width:1.3; }} .interactive-empty {{ fill:#536a72; font-size:15px; }}
    .plot-legend-disclosure {{ border-bottom:1px solid var(--line); }} .plot-legend-disclosure summary {{ cursor:pointer; padding:8px 20px; color:#93c5fd; font-size:11px; }}
    .interactive-legend {{ display:flex; flex-wrap:wrap; gap:5px 12px; padding:7px 20px 10px; color:var(--muted); font-size:11px; }}
    .plot-table-wrap {{ overflow:auto; max-height:260px; padding:0 20px 16px; }} .plot-table {{ min-width:920px; }}
    .plot-table tr.selected {{ background:#214b69; }} .plot-table tr.paper-selected {{ background:#16324c; box-shadow:inset 3px 0 #38bdf8; }} .plot-table tr {{ cursor:pointer; }} .plot-table tr:hover {{ background:#142a42; }}
    .plot-evidence {{ display:inline-block; max-width:100%; }} .plot-evidence summary {{ cursor:pointer; color:#93c5fd; font-size:11px; }} .plot-evidence-body {{ margin-top:6px; max-width:520px; }}
    @media(max-width:700px) {{ .plot-modal {{ padding:8px; }} .plot-dialog-head,.plot-toolbar,.plot-stage,.interactive-legend,.plot-table-wrap {{ padding-left:11px; padding-right:11px; }} .plot-count {{ margin-left:0; }} #interactive-plot {{ height:300px; }} }}
    .table-wrap {{ overflow:auto; }} table {{ width:100%; border-collapse:collapse; min-width:1100px; }}
    th,td {{ text-align:left; vertical-align:top; padding:11px 9px; border-top:1px solid var(--line); }}
    th {{ color:var(--muted); font-weight:500; font-size:12px; }} .value {{ color:#bfdbfe; font-weight:600; white-space:nowrap; }}
    .evidence {{ color:#a5b4fc; font-size:12px; }} .status {{ color:var(--amber); font-size:12px; }}
    .legend {{ display:flex; gap:16px; flex-wrap:wrap; color:var(--muted); font-size:12px; }}
    .legend span::before {{ content:' '; display:inline-block; width:8px; height:8px; border-radius:50%; background:var(--amber); margin-right:6px; }}
    .contract {{ display:grid; grid-template-columns:repeat(5,1fr); gap:9px; margin:14px 0 18px; }}
    .contract div {{ border:1px dashed #53627b; border-radius:9px; padding:10px; color:#cbd5e1; font-size:12px; }}
    @media(max-width:1100px) {{ .cards,.contract,.category-grid {{ grid-template-columns:repeat(2,1fr); }} .head {{ display:block; }} .badge {{ display:inline-block; margin-top:12px; }} }}
    @media(max-width:700px) {{ .category-grid {{ grid-template-columns:1fr; }} }}
  </style>
</head>
<body>
  <main class="wrap">
    <nav class="nav" aria-label="Workbench categories"><a href="/workbench">Overview</a><a href="/">Add &amp; read</a><a href="/polymers">Curate &amp; verify</a><a href="/properties" aria-current="page">Explore &amp; reuse</a><a href="/workbench#machine-learning">ML outlook</a></nav>
    <div class="head"><div><h1>Property Matrix</h1><div class="subtitle">Same property category → observations → paper evidence → plot QA</div></div>
      <div class="badge">candidate data · review required</div></div>
    <section class="cards">
      <div class="card"><div class="label">Property categories</div><div class="big">{len(groups)}</div></div>
      <div class="card"><div class="label">Observations</div><div class="big">{observation_count}</div></div>
      <div class="card"><div class="label">Linked papers</div><div class="big">{len(paper_ids)}</div></div>
      <div class="card"><div class="label">Parsed sources</div><div class="big">{parsed_sources}</div><div class="muted">PDF/Markdown sources in the workbench</div></div>
      <div class="card"><div class="label">Plots requiring QA</div><div class="big">{plot_qa_count}</div></div>
    </section>
    <section class="panel">
      <div class="panel-head"><h2>Property landscape</h2><span class="muted">reported observations · no averaging</span></div>
      <p class="notice">The plots show curated values together with HORATES workbook observations. Each point is one reported observation; log scale is used only when the values span several orders of magnitude. Points from the same DOI or source record keep the same colour across the matrix. Click a point or expand the detail row under its plot to inspect conditions, methods and source coordinates.</p>
      {_paired_overview(paired_group)}
      <div class="category-grid">{_category_cards(groups, source_records)}</div>
    </section>
    <section class="panel">
      <div class="panel-head"><h2>Plot digitization and comparison QA</h2><span class="muted">comparison is mandatory before a plot becomes verified data</span></div>
      <p class="notice">A digitized CSV alone is insufficient. The review record must preserve the original plot crop, axis calibration, digitized points, an overlay against the original, and coverage or missing-point checks. Page-only anchors remain unverified until a figure/panel coordinate is curated.</p>
      <div class="contract"><div>Original crop / image</div><div>Calibration JSON</div><div>Digitized CSV or Parquet</div><div>Overlay PNG or SVG</div><div>Point and coverage QA</div></div>
      <div class="table-wrap"><table><thead><tr><th>Plot</th><th>Properties</th><th>Source location</th><th>Digitization</th><th>Comparison</th><th>Required artifacts</th></tr></thead>
      <tbody>{_plot_rows(plots, labels, source_records)}</tbody></table></div>
    </section>
    <section class="panel">
      <div class="panel-head"><h2>Evidence and curation boundary</h2><span class="muted">what still needs review</span></div>
      <p class="next">HORATES workbook rows are now visible as material entities and grouped observations. A row keeps its DOI and workbook coordinate; when a Zotero PDF is available, the same row also links to the normalized Markdown source. Values are still reported observations until the PDF, table or plot is checked.</p>
      <p class="next">Traceability target: source hash → paper/version → PDF page → printed page when available → figure/panel or table cell → bounding box or text offsets → extracted value → review decision.</p>
    </section>
  </main>
  {interactive_assets}
</body>
</html>"""
