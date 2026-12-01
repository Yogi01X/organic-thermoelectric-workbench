"""Build the editable schematic and check label spacing at print size."""
from argparse import ArgumentParser
from itertools import combinations
from io import StringIO
from pathlib import Path

import matplotlib as mpl
from matplotlib import pyplot as plt
from matplotlib.font_manager import FontProperties, findfont
from matplotlib.patches import FancyArrowPatch, Rectangle

width_mm = 183
height_mm = 86
INK, TEAL = "#17232b", "#166a6b"
ROOT = Path(__file__).resolve().parents[1]

mpl.rcParams.update({
    "font.family": "Arial",
    "font.size": 6,
    "svg.fonttype": "none",
    "svg.hashsalt": "paper-workbench-architecture",
    "pdf.fonttype": 42,
})


def build(tiff: Path | None):
    findfont(FontProperties(family="Arial"), fallback_to_default=False)
    fig = plt.figure(figsize=(width_mm / 25.4, height_mm / 25.4))
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, width_mm), ylim=(height_mm, 0))
    ax.set_axis_off()
    labels = []

    def label(x, y, value, size=6, *, weight="normal", align="left"):
        item = ax.text(x, y, value, fontsize=size, weight=weight, color=INK,
                       ha=align, va="center", linespacing=1.35)
        labels.append(item)

    def arrow(x1, y, x2):
        ax.add_patch(FancyArrowPatch((x1, y), (x2, y), arrowstyle="-|>",
                                    mutation_scale=7, linewidth=0.7, color=TEAL))

    def line(x, y, **kwargs):
        ax.plot(x, y, color=TEAL, linewidth=0.7, **kwargs)

    label(5, 7, "a", 8, weight="bold")
    label(12, 7, "From literature to traceable observations", 7, weight="bold")
    stages = [
        ("Register", "Paper and SI\nDOI and file hash"),
        ("Parse", "Text and figures\nPage coordinates"),
        ("Curate", "Material and sample\nTest conditions"),
        ("Review", "Source matches\nManual checks"),
        ("Compare", "Transport properties\nLinked evidence"),
    ]
    for i, (title, details) in enumerate(stages):
        x = 5 + 35.5 * i
        ax.add_patch(Rectangle((x, 13), 31, 21, facecolor="#eaf4f3" if i == 2 else "#f2f5f6",
                               edgecolor="#b4c7cc", linewidth=0.55, gid=f"workflow-stage-{i + 1}"))
        label(x + 15.5, 18, title, 7, align="center", weight="bold")
        label(x + 15.5, 26.5, details, align="center")
        if i < len(stages) - 1:
            arrow(x + 31.3, 23.5, x + 35.2)
    label(91.5, 39.5, "Each observation retains its original value, unit and evidence locator.", align="center")

    line([5, 178], [45, 45])
    label(5, 51, "b", 8, weight="bold")
    label(12, 51, "Structure registry example", 7, weight="bold")
    label(25, 56, "P3HT repeat unit", 7, align="center", weight="bold")
    # Thiophene repeat unit with open alpha positions and a beta hexyl group.
    line([22, 25, 31, 34, 30.2], [68, 62, 62, 68, 71.0])
    line([22, 25.8], [68, 71.0])
    line([24, 26], [67.5, 63.5])
    line([30, 32], [63.5, 67.5])
    line([17, 22], [68, 68])
    line([34, 39], [68, 68])
    line([31, 34], [62, 58.8])
    label(28, 72.4, "S", 7, align="center")
    label(36, 59, "Hexyl")
    for x, direction in [(18, 1), (38, -1)]:
        line([x + 1.5 * direction, x, x, x + 1.5 * direction], [60, 60, 76, 76])
    label(40, 77, "n")
    arrow(47, 68, 55)

    label(59, 58, "Machine-readable record", 7, weight="bold")
    label(59, 64, "Repeat-unit SMILES")
    label(59, 69, "[*]c1sc([*])cc1CCCCCC")
    label(59, 74, "[*] marks a connection point.")
    arrow(111, 68, 119)
    label(123, 58, "Provenance and review", 7, weight="bold")
    label(123, 64, "Source type: expert curated")
    label(123, 69, "Status: pending literature verification")
    label(123, 74, "RDKit checks SMILES syntax and valence.")
    label(5, 82, "SI, supplementary information. P3HT, poly(3-hexylthiophene).", 5.5)

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    bounds = [item.get_window_extent(renderer) for item in labels]
    for item, box in zip(labels, bounds):
        if not all(fig.bbox.contains(*point) for point in box.get_points()):
            raise ValueError(f"Label outside figure: {item.get_text()}")
    for left, right in combinations(range(len(bounds)), 2):
        if bounds[left].overlaps(bounds[right]):
            raise ValueError(f"Overlapping labels: {labels[left].get_text()} / {labels[right].get_text()}")
    print(f"Checked {len(labels)} label bounds at {width_mm} x {height_mm} mm")
    svg = StringIO()
    fig.savefig(svg, format="svg", metadata={"Date": None, "Title": "Paper Workbench architecture"})
    clean_svg = "\n".join(line.rstrip() for line in svg.getvalue().splitlines()) + "\n"
    (ROOT / "docs" / "architecture.svg").write_text(clean_svg, encoding="utf-8")
    fig.savefig(ROOT / "docs" / "architecture.pdf", metadata={"CreationDate": None})
    if tiff is not None:
        fig.savefig(tiff, format="tiff", dpi=600, pil_kwargs={"compression": "tiff_lzw"})
    plt.close(fig)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--tiff", type=Path, help="Also write a 600 dpi TIFF to this path.")
    build(parser.parse_args().tiff)
