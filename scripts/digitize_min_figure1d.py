"""Auditable DPPDTT marker extraction from Min et al. Figure 1d.

The official scientific-plot-digitizer produces color masks, raw-component
CSVs and QA overlays. This wrapper resolves overlapping 24 px square markers,
calibrates log-log axes at measured tick pixels, then searches all monotonic
cross-panel matches under simultaneous sigma and PF constraints. A match is
explicitly an inference from Figure 1d, never a source-stated doping time.
"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import math
import subprocess
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "processed" / "dpp_digitization"
IMAGE = OUT / "raw_figures" / "min_figure1-000.png"
SOURCE_PDF = ROOT / "data" / "raw" / "2c1ccc34e3bfd507_10.1002_adfm.202212825.pdf"
DIGITIZER = Path.home() / ".codex" / "skills" / "scientific-plot-digitizer" / "scripts" / "digitize_plot.py"
DOI = "10.1002/adfm.202212825"
TARGET = "#e41c8c"
TOLERANCE = 70
MARKER_SIZE = 24
SIGMA_LOG_LIMIT = 0.06
PF_LOG_LIMIT = 0.15


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def load_digitizer():
    spec = importlib.util.spec_from_file_location("dpp_official_digitizer", DIGITIZER)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def raw_components(digitizer, image: np.ndarray, roi: list[int]) -> list[dict]:
    left, top, right, bottom = roi
    target = np.array([int(TARGET[i:i+2], 16) for i in (1, 3, 5)])
    crop = image[top:bottom, left:right, :].astype(np.int32)
    mask = np.sqrt(((crop - target) ** 2).sum(axis=2)) <= TOLERANCE
    rows = []
    for index, component in enumerate(digitizer.connected_components(mask, min_area=25), start=1):
        result = dict(component)
        for key in ("min_x", "max_x", "cx"):
            result[key] += left
        for key in ("min_y", "max_y", "cy"):
            result[key] += top
        result["component_id"] = index
        rows.append(result)
    return rows


def split_markers(image: np.ndarray, component: dict, roi: list[int]) -> list[dict]:
    left, top, right, bottom = roi
    rgb = image[top:bottom, left:right, :].astype(np.int32)
    target = np.array([int(TARGET[i:i+2], 16) for i in (1, 3, 5)])
    mask = np.sqrt(((rgb - target) ** 2).sum(axis=2)) <= TOLERANCE
    x0, x1 = int(component["min_x"]), int(component["max_x"])
    y0, y1 = int(component["min_y"]), int(component["max_y"])
    width, height = x1 - x0 + 1, y1 - y0 + 1
    # An isolated marker has a 24 x 24 bbox and area close to 24*24.
    count = 1 if width <= 27 and height <= 27 and component["area"] < 800 else 2
    if count == 1:
        return [{"pixel_x": (x0+x1)/2, "pixel_y": (y0+y1)/2,
                 "marker_score": min(1.0, component["area"] / MARKER_SIZE**2),
                 "component_marker_count": 1}]
    integral = mask.astype(np.int32).cumsum(axis=0).cumsum(axis=1)
    integral = np.pad(integral, ((1, 0), (1, 0)))
    n = MARKER_SIZE
    score = (integral[n:, n:] - integral[:-n, n:] - integral[n:, :-n] + integral[:-n, :-n]) / n**2
    candidates = []
    for local_y in range(max(0, y0-top-2), min(score.shape[0], y1-top-n+4)):
        for local_x in range(max(0, x0-left-2), min(score.shape[1], x1-left-n+4)):
            value = float(score[local_y, local_x])
            if value < 0.86:
                continue
            candidates.append({"pixel_x": left+local_x+(n-1)/2,
                               "pixel_y": top+local_y+(n-1)/2,
                               "marker_score": value})
    candidates.sort(key=lambda p: -p["marker_score"])
    selected = []
    for candidate in candidates:
        if all(math.hypot(candidate["pixel_x"]-other["pixel_x"],
                          candidate["pixel_y"]-other["pixel_y"]) >= 12 for other in selected):
            selected.append({**candidate, "component_marker_count": 2})
            if len(selected) == count:
                break
    if len(selected) != count:
        raise ValueError(f"Cannot resolve overlapping marker component {component['component_id']}")
    return selected


def extract_panel(digitizer, image: np.ndarray, key: str, roi: list[int], calibration: dict) -> list[dict]:
    crops = OUT / "crops"
    crops.mkdir(parents=True, exist_ok=True)
    metadata = OUT / "crops" / f"min_{key}_raw_components.json"
    subprocess.run([
        sys.executable, str(DIGITIZER), str(IMAGE), "--calibration", str(crops / f"min_{key}_calibration.json"),
        "--output", str(OUT / "crops" / f"min_{key}_raw_components.csv"),
        "--overlay", str(OUT / "qa" / f"min_{key}_mask_overlay.png"),
        "--metadata", str(OUT / "crops" / f"min_{key}_raw_components.json"),
        "--mode", "color", "--target", TARGET, "--tolerance", str(TOLERANCE),
        "--trace", "scatter", "--min-area", "25",
    ], check=True)
    raw_meta = json.loads(metadata.read_text(encoding="utf-8"))
    raw_meta.update({"target_rgb": TARGET, "rgb_euclidean_tolerance": TOLERANCE,
                     "source_sha256": sha256(IMAGE), "source_pdf_sha256": sha256(SOURCE_PDF),
                     "calibration_geometry": "original raster-image pixels; both axes log10"})
    write_json(metadata, raw_meta)
    rows = []
    for component in raw_components(digitizer, image, roi):
        try:
            points = split_markers(image, component, roi)
            resolution = "isolated" if len(points) == 1 else "split_two_touching_square_markers"
        except ValueError as exc:
            points = []
            resolution = f"unresolved: {exc}"
        for point in points:
            x, y = digitizer.pixel_to_data(point["pixel_x"], point["pixel_y"], calibration)
            rows.append({
                "paper_doi": DOI, "material": "DPPDTT", "figure_id": "Figure 1d",
                "panel": "left" if key == "left" else "right",
                "component_id": component["component_id"], "component_resolution": resolution,
                "component_area_px": component["area"], "component_width_px": component["max_x"]-component["min_x"]+1,
                "component_height_px": component["max_y"]-component["min_y"]+1,
                "pixel_x": point["pixel_x"], "pixel_y": point["pixel_y"],
                "marker_score": point["marker_score"], "component_marker_count": point["component_marker_count"],
                "electrical_conductivity_S_per_cm": x,
                "measured_property": "seebeck_coefficient" if key == "left" else "power_factor",
                "digitized_value": y,
                "unit": "microV_per_K" if key == "left" else "microW_per_m_K2",
                "sigma_relative_uncertainty_estimated": 0.06,
                "property_relative_uncertainty_estimated": 0.04 if key == "left" else 0.06,
                "value_type": "digitized_estimate_not_original_raw_data",
            })
    unresolved = [r for r in raw_components(digitizer, image, roi) if not r]
    rows.sort(key=lambda row: (row["pixel_x"], row["pixel_y"]))
    for index, row in enumerate(rows, start=1):
        row["point_id"] = f"min2023:fig1d:dppdtt:{key}:rank{index:02d}"
    write_csv(OUT / f"min_figure1d_{key}_digitized.csv", rows)
    image_qa = Image.open(IMAGE).convert("RGB")
    draw = ImageDraw.Draw(image_qa)
    for index, row in enumerate(rows, start=1):
        x, y = row["pixel_x"], row["pixel_y"]
        color = (0, 215, 255) if key == "left" else (100, 240, 60)
        draw.rectangle((x-13, y-13, x+13, y+13), outline=color, width=2)
        draw.text((x+14, y-20), str(index), fill=color, stroke_width=1, stroke_fill=(0, 0, 0))
    draw.rectangle(roi, outline=(255, 180, 0), width=2)
    image_qa.save(OUT / "qa" / f"min_figure1d_{key}_split_centers.png")
    if unresolved:
        raise ValueError(f"Unresolved overlap in {key} panel")
    return rows


def match_candidates(left: list[dict], right: list[dict]):
    """Keep the best two monotonic one-to-one assignments, allowing drops."""
    states = {(0, 0): [(0.0, 0, [])]}
    for i in range(len(left)+1):
        for j in range(len(right)+1):
            # The (0,0) seed must survive until it is consumed by a valid match.
            if i == 0 and j == 0:
                continue
            candidates = []
            if i and (i-1, j) in states:
                candidates += [(cost, count, path) for cost, count, path in states[i-1, j]]
            if j and (i, j-1) in states:
                candidates += [(cost, count, path) for cost, count, path in states[i, j-1]]
            if i and j and (i-1, j-1) in states:
                a, b = left[i-1], right[j-1]
                ds = math.log10(a["electrical_conductivity_S_per_cm"] / b["electrical_conductivity_S_per_cm"])
                pf_calc = a["electrical_conductivity_S_per_cm"] * a["digitized_value"]**2 * 1e-4
                dp = math.log10(pf_calc / b["digitized_value"])
                if abs(ds) <= SIGMA_LOG_LIMIT and abs(dp) <= PF_LOG_LIMIT:
                    cost_match = ds*ds + dp*dp
                    for cost, count, path in states[i-1, j-1]:
                        candidates.append((cost+cost_match, count+1, path+[(i-1, j-1, ds, dp, pf_calc)]))
            unique = {tuple(item[2]): item for item in candidates}
            states[i, j] = sorted(unique.values(), key=lambda item: (-item[1], item[0]))[:2]
    return states[len(left), len(right)]


def main() -> None:
    image = np.asarray(Image.open(IMAGE).convert("RGB"))
    digitizer = load_digitizer()
    configs = {
        "left": {
            "roi": [220, 1400, 900, 1770],
            "calibration": {"x1": {"pixel": [467.5, 1395.0], "value": 10.0},
                            "x2": {"pixel": [725.0, 1395.0], "value": 100.0},
                            "y1": {"pixel": [210.0, 1395.0], "value": 500.0},
                            "y2": {"pixel": [210.0, 1729.0], "value": 100.0},
                            "x_scale": "log10", "y_scale": "log10", "roi": [220, 1400, 900, 1770],
                            "tick_verification": "Top border: x=10 at 466-469 px and x=100 at 724-726 px. Right outward border: S=500, 400, 300, 200 and 100 logs at 1394-1396, 1440-1442, 1499-1502, 1584-1586 and 1727-1730 px."},
        },
        "right": {
            "roi": [960, 1400, 1628, 1810],
            "calibration": {"x1": {"pixel": [1196.5, 1392.5], "value": 10.0},
                            "x2": {"pixel": [1454.0, 1392.5], "value": 100.0},
                            "y1": {"pixel": [939.0, 1392.5], "value": 1000.0},
                            "y2": {"pixel": [939.0, 1631.0], "value": 100.0},
                            "x_scale": "log10", "y_scale": "log10", "roi": [960, 1400, 1628, 1810],
                            "tick_verification": "Top border: sigma=10 at 1195-1198 px and sigma=100 at 1453-1455 px. Inside left border: PF=1000, 100 and 10 at 1392-1393, 1630-1632 and 1869-1870 px."},
        },
    }
    rows = {}
    for key, config in configs.items():
        (OUT / "crops").mkdir(parents=True, exist_ok=True)
        write_json(OUT / "crops" / f"min_{key}_calibration.json", config["calibration"])
        rows[key] = extract_panel(digitizer, image, key, config["roi"], config["calibration"])
    paths = match_candidates(rows["left"], rows["right"])
    joined = []
    if paths:
        cost, count, path = paths[0]
        for i, j, ds, dp, pf_calc in path:
            a, b = rows["left"][i], rows["right"][j]
            joined.append({
                "left_point_id": a["point_id"], "right_point_id": b["point_id"],
                "sigma_left_S_per_cm": a["electrical_conductivity_S_per_cm"],
                "sigma_right_S_per_cm": b["electrical_conductivity_S_per_cm"],
                "seebeck_left_microV_per_K": a["digitized_value"],
                "pf_right_microW_per_m_K2": b["digitized_value"],
                "pf_calculated_microW_per_m_K2": pf_calc,
                "recorded_pf_from_left_pair_is_derived_not_reported": True,
                "log10_sigma_difference": ds, "log10_pf_difference": dp,
                "sigma_relative_uncertainty_estimated": 0.06,
                "seebeck_relative_uncertainty_estimated": 0.04,
                "pf_relative_uncertainty_estimated": 0.06,
                "pf_calc_worst_case_relative_uncertainty": 0.14,
                "pairing_relation": "cross_panel_inference_condition_not_doping_time_label",
            })
    second_gap = None
    if len(paths) > 1 and paths[1][1] == paths[0][1]:
        second_gap = paths[1][0] - paths[0][0]
    unique_match = bool(paths) and len(joined) == len(rows["left"]) == len(rows["right"]) and (second_gap is None or second_gap > 0.002)
    coherent = unique_match and max(abs(r["log10_sigma_difference"]) for r in joined) <= 0.035 and max(abs(r["log10_pf_difference"]) for r in joined) <= 0.10
    report = {
        "source": {"doi": DOI, "pdf": str(SOURCE_PDF.relative_to(ROOT)), "page": 3,
                   "image": str(IMAGE.relative_to(ROOT)), "image_sha256": sha256(IMAGE)},
        "extraction": {"target_rgb": TARGET, "tolerance": TOLERANCE, "marker_size_px": MARKER_SIZE,
                       "left_components": len(raw_components(digitizer, image, configs["left"]["roi"])),
                       "right_components": len(raw_components(digitizer, image, configs["right"]["roi"])),
                       "left_digitized_points": len(rows["left"]), "right_digitized_points": len(rows["right"])},
        "matching": {"constraints": {"absolute_log10_sigma_tolerance": SIGMA_LOG_LIMIT,
                                     "absolute_log10_pf_tolerance": PF_LOG_LIMIT},
                     "matched_points": len(joined), "unique_ordered_full_match": unique_match,
                     "second_full_path_cost_gap": second_gap, "coherent_for_condition_inference": coherent,
                     "interpretation": "A coherent match supports correspondence between plotted states, not a doping-time label and not physical-specimen identity."},
        "uncertainty": "Digitized values are estimated from raster pixels. Nominal relative digitization budgets are 6% for sigma, 4% for S and 6% for PF; PF calculation uses a conservative worst-case 14% budget (6% + 2*4%). They are not authors' experimental error bars or original raw data.",
        "digitized_csv": [f"min_figure1d_{key}_digitized.csv" for key in ("left", "right")],
        "qa_overlays": [f"qa/min_figure1d_{key}_mask_overlay.png" for key in ("left", "right")]
                     + [f"qa/min_figure1d_{key}_split_centers.png" for key in ("left", "right")],
    }
    if joined:
        report["matching"]["maximum_absolute_log10_sigma_residual"] = max(abs(r["log10_sigma_difference"]) for r in joined)
        report["matching"]["maximum_absolute_log10_pf_residual"] = max(abs(r["log10_pf_difference"]) for r in joined)
        sigma_max = max(joined, key=lambda r: (r["sigma_left_S_per_cm"]+r["sigma_right_S_per_cm"])/2)
        pf_max = max(joined, key=lambda r: r["pf_right_microW_per_m_K2"])
        report["reported_extrema_comparison"] = {
            "sigma_190_candidate": sigma_max,
            "pf_351_5_candidate": pf_max,
            "sigma_max_and_pf_max_are_distinct_candidate_states": sigma_max["left_point_id"] != pf_max["left_point_id"],
            "interpretation_limit": "These are calibrated figure estimates. No doping time is inferred from rank, and reported values are not overwritten."
        }
    if joined:
        write_csv(OUT / "min_figure1d_dppdtt_candidate_pairs.csv", joined)
    write_json(OUT / "min_figure1d_audit.json", report)
    print(json.dumps(report["extraction"] | {"matching": report["matching"]}, ensure_ascii=False, indent=2))


if __name__=="__main__":
    main()
