"""Render the database overview and paired-transport comparison figures."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
from io import StringIO
import json
import math
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.ticker import MaxNLocator

ROOT = Path(__file__).resolve().parents[1]
width_mm = 183
height_mm = 102
INK = "#233344"
MUTED = "#54677a"
GRID = "#dce5eb"
TEAL = "#24777b"
SOURCE_COLORS = ("#266b98", "#ad542e", "#24777b", "#78568f", "#8c4965", "#526a43")
SOURCE_MARKERS = ("o", "s", "^", "D", "v", "P")
SIGMA_LABEL = r"Electrical conductivity, σ (S cm$^{-1}$)"
SEEBECK_LABEL = r"Seebeck coefficient, S (µV K$^{-1}$)"
PROPERTIES = (
    ("electrical_conductivity", "Conductivity"),
    ("seebeck_coefficient", "Seebeck"),
    ("power_factor", "Power factor"),
    ("thermal_conductivity", "Thermal conductivity"),
    ("figure_of_merit", "Figure of merit (ZT)"),
)
UNITS = {
    "electrical_conductivity": {"S cm⁻¹", "S/cm", "S cm^-1"},
    "seebeck_coefficient": {"μV K⁻¹", "μV/K"},
    "power_factor": {"μW m⁻¹ K⁻²", "μW/(m K^2)"},
}


def select_data(observations):
    groups = defaultdict(lambda: defaultdict(list))
    power_factors = []
    for observation in observations:
        prop = observation.get("property_id")
        value = observation.get("value")
        if (observation.get("dataset") != "HORATES"
                or observation.get("value_type") != "reported"
                or observation.get("unit") not in UNITS.get(prop, ())
                or not isinstance(value, (int, float)) or not math.isfinite(value)):
            continue
        temperatures = observation.get("temperature_kelvins") or []
        if prop == "power_factor":
            if value > 0:
                power_factors.append(value)
            continue
        if (observation.get("record_id") and observation.get("geometry")
                and len(temperatures) == 1):
            key = observation["record_id"], observation["geometry"], temperatures[0], observation.get("dataset_type")
            groups[key][prop].append(value)

    pairs = []
    for (*_, workbook_group), group in groups.items():
        sigma = group["electrical_conductivity"]
        seebeck = group["seebeck_coefficient"]
        if len(sigma) == len(seebeck) == 1 and sigma[0] > 0:
            pairs.append((sigma[0], seebeck[0], workbook_group))
    return pairs, power_factors


def style_axes(axis):
    axis.spines[["top", "right"]].set_visible(False)
    axis.set_axisbelow(True)
    axis.tick_params(colors=INK, width=0.65, length=3)
    axis.tick_params(which="minor", width=0.4, length=1.5)


def style_transport(axis):
    style_axes(axis)
    axis.set(xscale="log", xlabel=SIGMA_LABEL, ylabel=SEEBECK_LABEL)
    axis.grid(axis="y", color=GRID, linewidth=0.55)
    axis.axhline(0, color="#8696a4", linewidth=0.65, linestyle=(0, (3, 3)), zorder=1)
    axis.yaxis.set_major_locator(MaxNLocator(nbins=6))


def save_svg(figure, path, title, description):
    output = StringIO()
    figure.savefig(output, format="svg", metadata={"Date": None, "Title": title, "Description": description})
    contents = "\n".join(line.rstrip() for line in output.getvalue().splitlines()) + "\n"
    path.write_text(contents, encoding="utf-8")


def paper_key(pair):
    anchors = [pair[name]["source_anchor"] for name in ("conductivity", "seebeck")]
    for key in ("doi", "source_id"):
        for anchor in anchors:
            value = anchor.get(key)
            if value:
                return value[0].casefold() if key == "doi" else value
    return pair["record_id"]


def plot_transport_comparisons(preview_dir=None):
    public_html = (ROOT / "docs/explorer/index.html").read_text(encoding="utf-8")
    match = re.search(r'<script type="application/json" id="public-data">(.*?)</script>', public_html, re.DOTALL)
    if not match:
        raise ValueError("The inline public interactive snapshot is missing.")
    snapshot = json.loads(match.group(1))
    pairs = snapshot["plot_pairs"]
    materials = {row["entity_id"]: row for row in snapshot["materials"]}
    source = json.dumps(pairs, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    dpp = [
        row for row in pairs
        if "dpp" in " ".join([
            row["material_name"], row["entity_id"], *(materials[row["entity_id"]]["aliases"] or []),
        ]).casefold()
    ]
    coordinates = {}
    for pair in pairs:
        sigma, seebeck = pair["conductivity"], pair["seebeck"]
        x, y = sigma["parsed_value"], seebeck["parsed_value"]
        dx, dy = sigma.get("uncertainty") or 0, seebeck.get("uncertainty") or 0
        if sigma["unit"] not in UNITS["electrical_conductivity"] or seebeck["unit"] not in UNITS["seebeck_coefficient"]:
            raise ValueError("Transport pairs must use the plotted units.")
        if not all(math.isfinite(item) for item in (x, y, dx, dy)) or x - dx <= 0 or min(dx, dy) < 0:
            raise ValueError("Invalid coordinates or uncertainty for the common log-conductivity scale.")
        coordinates[pair["pair_id"]] = x, y, dx, dy

    values = list(coordinates.values())
    xlim = (min(x - dx for x, _, dx, _ in values) / 1.5, max(x + dx for x, _, dx, _ in values) * 1.5)
    ymin, ymax = min(y - dy for _, y, _, dy in values), max(y + dy for _, y, _, dy in values)
    margin = (ymax - ymin) * 0.07
    ylim = (ymin - margin, ymax + margin)
    for slug, heading, selected in (
        ("transport-all", "All paired transport measurements", pairs),
        ("transport-dpp", "DPP materials", dpp),
    ):
        figure, axis = plt.subplots(figsize=(width_mm / 25.4, 90 / 25.4), layout="constrained")
        style_transport(axis)
        axis.set(xlim=xlim, ylim=ylim)
        axis.set_title(f"{heading} (n = {len(selected)})", loc="left", pad=8, fontsize=10, fontweight="bold")
        group_points = defaultdict(list)
        for pair in selected:
            group_points[paper_key(pair)].append(coordinates[pair["pair_id"]])
        for key, group in sorted(group_points.items()):
            digest = sha256(key.encode("utf-8")).digest()
            color = SOURCE_COLORS[digest[0] % len(SOURCE_COLORS)]
            marker = SOURCE_MARKERS[digest[1] % len(SOURCE_MARKERS)]
            x, y = zip(*(point[:2] for point in group))
            bars = [point for point in group if point[2] or point[3]]
            if bars:
                bar_x, bar_y, bar_dx, bar_dy = zip(*bars)
                axis.errorbar(bar_x, bar_y, xerr=bar_dx, yerr=bar_dy, fmt="none", ecolor=color,
                              elinewidth=0.7, capsize=1.4, alpha=0.65, zorder=2)
            axis.scatter(x, y, s=21, marker=marker, facecolors="white", edgecolors=color,
                         linewidths=0.9, alpha=0.93, zorder=3)
        description = (
            f"{len(selected)} pairs in the public snapshot. Shared limits and paper styles; error bars use recorded "
            f"uncertainties. Plot-pair snapshot SHA-256 {sha256(source).hexdigest()}."
        )
        save_svg(figure, ROOT / f"docs/readme/{slug}.svg", heading, description)
        if preview_dir:
            figure.savefig(preview_dir / f"{slug}.png", dpi=300)
        plt.close(figure)


def main(tiff=None, preview=None):
    source = (ROOT / "data/science/horates_observations.jsonl").read_bytes()
    observations = [json.loads(line) for line in source.splitlines() if line.strip()]
    pairs, power_factors = select_data(observations)
    if not pairs or not power_factors:
        raise ValueError("Both preview panels require eligible HORATES observations.")

    plt.rcParams.update({
        "font.family": "sans-serif", "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "font.size": 8, "text.color": INK, "axes.labelcolor": INK, "axes.edgecolor": INK,
        "axes.linewidth": 0.65, "xtick.labelsize": 7, "ytick.labelsize": 7,
        "legend.fontsize": 7, "legend.frameon": False, "figure.facecolor": "white",
        "axes.facecolor": "white", "svg.fonttype": "none", "svg.hashsalt": "ote-database-preview",
        "pdf.fonttype": 42,
    })
    figure = plt.figure(figsize=(width_mm / 25.4, height_mm / 25.4), layout="constrained")
    grid = figure.add_gridspec(2, 2, width_ratios=(1.5, 1))
    transport = figure.add_subplot(grid[:, 0])
    pf = figure.add_subplot(grid[0, 1])
    coverage = figure.add_subplot(grid[1, 1])
    style_transport(transport)
    for axis in (pf, coverage):
        style_axes(axis)

    styles = {
        "p_type": ("P-type entries", SOURCE_COLORS[0], "o"),
        "n_type": ("N-type entries", SOURCE_COLORS[1], "^"),
        "other": ("Other entries", MUTED, "s"),
    }
    for key, (label, color, marker) in styles.items():
        subset = [(sigma, seebeck) for sigma, seebeck, group in pairs
                  if (group if group in styles else "other") == key]
        if subset:
            transport.scatter(*zip(*subset), s=21, marker=marker, facecolors="white",
                              edgecolors=color, linewidths=0.9, label=f"{label} ({len(subset)})",
                              zorder=3)
    transport.legend(loc="lower right", handletextpad=0.4, borderaxespad=0.8)
    min_pf, max_pf = min(power_factors), max(power_factors)
    if min_pf <= 0:
        raise ValueError("Logarithmic power-factor bins require positive values.")
    low, high = math.floor(math.log10(min_pf)), math.ceil(math.log10(max_pf))
    high = max(high, low + 1)
    bins = [10 ** (low + i / 2) for i in range(2 * (high - low) + 1)]
    pf.hist(power_factors, bins=bins, color=TEAL, edgecolor="white", linewidth=0.4)
    pf.set(xscale="log", xlabel=r"Power factor (µW m$^{-1}$ K$^{-2}$)", ylabel="Count per bin")
    pf.grid(axis="y", color=GRID, linewidth=0.55)

    counts = Counter(
        row.get("property_id") for row in observations
        if row.get("dataset") == "HORATES" and row.get("value_type") == "reported"
        and isinstance(row.get("value"), (int, float)) and math.isfinite(row["value"])
    )
    labels, values = zip(*[(label, counts[prop]) for prop, label in PROPERTIES])
    bars = coverage.barh(labels, values, height=0.58, color=TEAL)
    coverage.bar_label(bars, padding=3, fontsize=7)
    coverage.set(xlim=(0, max(values) * 1.16), xlabel="Numeric observations")
    coverage.invert_yaxis()
    coverage.tick_params(axis="y", length=0)
    coverage.spines["left"].set_visible(False)

    for axis, letter, title in (
        (transport, "a", f"Paired transport measurements (n = {len(pairs)})"),
        (pf, "b", f"Reported power factor (n = {len(power_factors)})"),
        (coverage, "c", "Property coverage"),
    ):
        axis.set_title(f"{letter}   {title}", loc="left", pad=6, fontsize=8, fontweight="bold")
    save_svg(
        figure, ROOT / "docs/database-preview.svg", "Organic Thermoelectric Database preview",
        f"Observation snapshot SHA-256 {sha256(source).hexdigest()}.",
    )
    figure.savefig(ROOT / "docs/database-preview.pdf", metadata={"Title": "Organic Thermoelectric Database preview", "CreationDate": None})
    if tiff:
        figure.savefig(tiff, format="tiff", dpi=600, pil_kwargs={"compression": "tiff_lzw"})
    if preview:
        figure.savefig(preview, dpi=300)
    plt.close(figure)
    plot_transport_comparisons(preview.parent if preview else None)
    print(f"Exported {len(pairs)} matched pairs and {len(power_factors)} positive power factors.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--tiff", type=Path, help="Optional 600 dpi TIFF output.")
    parser.add_argument("--preview", type=Path, help="Optional 300 dpi PNG preview.")
    options = parser.parse_args()
    main(options.tiff, options.preview)
