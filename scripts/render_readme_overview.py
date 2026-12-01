"""Render the repository overview from the committed public snapshot."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_INDEX = ROOT / "docs/explorer/index.html"
OUTPUT = ROOT / "docs/workbench-overview.svg"
METRICS = (
    ("observations", "Observations", "#8ce7d9"),
    ("materials", "Materials", "#a9cfff"),
    ("structures", "Structure records", "#cfc2ff"),
    ("plot_pairs", "σ–Seebeck candidates", "#f5d195"),
)


def render_overview(counts: dict[str, int]) -> str:
    description = (
        f"{counts['observations']:,} observations, {counts['materials']:,} materials, "
        f"{counts['structures']:,} structure records and "
        f"{counts['plot_pairs']:,} conductivity–Seebeck candidates"
    )
    cards = []
    for index, (key, label, color) in enumerate(METRICS):
        x = 30 + index * 218
        cards.append(f'''    <g transform="translate({x} 147)">
      <rect width="206" height="77" rx="10" fill="#182b3d" stroke="#38516a"/>
      <path d="M16 14h21" stroke="{color}" stroke-width="2.5" stroke-linecap="round"/>
      <text x="16" y="49" fill="{color}" font-size="30" font-weight="700">{counts[key]:,}</text>
      <text x="16" y="68" fill="#e2edf8" font-size="15">{label}</text>
    </g>''')
    card_markup = "\n".join(cards)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="920" height="248" viewBox="0 0 920 248" role="img" aria-labelledby="title description">
  <title id="title">Organic Thermoelectric Database · public snapshot</title>
  <desc id="description">From paper to evidence to measurement. Coverage includes {description}.</desc>
  <defs>
    <linearGradient id="background" x1="0" x2="1" y1="1" y2="0">
      <stop offset="0" stop-color="#101f32"/>
      <stop offset="1" stop-color="#1a3449"/>
    </linearGradient>
    <pattern id="dots" width="12" height="12" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1" fill="#a9cfff" opacity=".22"/>
    </pattern>
  </defs>
  <rect x=".5" y=".5" width="919" height="247" rx="16" fill="url(#background)" stroke="#39546f"/>
  <path d="M568 15h321v120H568z" fill="url(#dots)"/>
  <g font-family="Segoe UI, Arial, sans-serif">
    <text x="30" y="46" fill="#8ce7d9" font-size="14" font-weight="700" letter-spacing="1.8">PUBLIC DATA SNAPSHOT</text>
    <text x="30" y="86" fill="#f4f8fc" font-size="40" font-weight="700">Traceable measurements</text>
    <text x="31" y="116" fill="#c7dbed" font-size="19">Materials, sample conditions and reported properties</text>
    <g fill="#1d3d54" stroke="#6aacc3" stroke-width="1.5">
      <rect x="594" y="37" width="58" height="56" rx="11"/>
      <rect x="698" y="37" width="58" height="56" rx="11"/>
      <rect x="802" y="37" width="58" height="56" rx="11"/>
      <path d="M662 65h25m-5-5 5 5-5 5m84-5h25m-5-5 5 5-5 5" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
    </g>
    <g fill="none" stroke="#bbefe9" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <path d="M612 50h14l8 8v22h-22z m14 0v8h8m-17 8h12m-12 6h9"/>
      <path d="M712 52h30v26h-30z m6 6h12v10h-12z m17-7h3m-3 6h3m-20 6h20"/>
      <path d="M818 51v28h29m-25-6 7-8 6 3 10-12"/>
      <circle cx="845" cy="56" r="2" fill="#bbefe9"/>
    </g>
    <g text-anchor="middle" fill="#e2edf8" font-size="14" font-weight="600">
      <text x="623" y="115">Paper</text>
      <text x="727" y="115">Evidence</text>
      <text x="831" y="115">Measurement</text>
    </g>
{card_markup}
  </g>
</svg>
'''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the committed overview is stale")
    args = parser.parse_args()
    match = re.search(r'<script type="application/json" id="public-data">(.*?)</script>', PUBLIC_INDEX.read_text(encoding="utf-8"), re.DOTALL)
    if not match:
        parser.exit(1, "The public inline interactive snapshot is missing.\n")
    counts = json.loads(match.group(1))["manifest"]["counts"]
    svg = render_overview(counts)

    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding="utf-8") != svg:
            parser.exit(1, "The README overview is stale. Run python scripts/render_readme_overview.py.\n")
    else:
        OUTPUT.write_text(svg, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
