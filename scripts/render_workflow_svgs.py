"""Render the Workbench diagrams as native SVG."""

import argparse
from pathlib import Path
from textwrap import wrap
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape


DOCS = Path(__file__).resolve().parents[1] / "docs"
WIDTH = 1080
INK = "#f1f7ff"
MUTED = "#c5d9e9"
TEAL = "#96e9dc"
AMBER = "#ffda91"
FONT = "Segoe UI, Arial, sans-serif"


def read_element(html: str, tag: str, css_class: str) -> ET.Element:
    start = html.index(f'<{tag} class="{css_class}"')
    closing = f"</{tag}>"
    end = html.index(closing, start) + len(closing)
    return ET.fromstring(html[start:end])


def copy_text(element: ET.Element, path: str) -> str:
    return "".join(element.find(path).itertext()).strip()


def label(x: int, y: int, text: str, size: int, color: str, bold: bool = False, center: bool = False) -> str:
    weight = 700 if bold else 400
    anchor = "middle" if center else "start"
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{escape(text)}</text>')


def paragraph(x: int, y: int, text: str, columns: int, size: int, leading: int, center: bool = False) -> list[str]:
    return [
        label(x, y + i * leading, line, size, MUTED, center=center)
        for i, line in enumerate(wrap(text, width=columns, break_long_words=False, break_on_hyphens=False))
    ]


def box(x: int, y: int, width: int, height: int, fill: str, stroke: str, radius: int = 12) -> str:
    return (f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" '
            f'fill="{fill}" stroke="{stroke}"/>')


def svg(title: str, description: str, height: int, graphics: list[str]) -> str:
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" '
        f'viewBox="0 0 {WIDTH} {height}" role="img" aria-labelledby="title description">',
        f'<title id="title">{escape(title)}</title>',
        f'<desc id="description">{escape(description)}</desc>',
        '<defs>',
        '<linearGradient id="background" x2="1" y2="1"><stop stop-color="#142d40"/><stop offset="1" stop-color="#10192c"/></linearGradient>',
        '<pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1" fill="#83c6d7" opacity=".18"/></pattern>',
        '</defs>',
        box(1, 1, WIDTH - 2, height - 2, "url(#background)", "#3c5870", 18),
        box(1, 1, WIDTH - 2, height - 2, "url(#dots)", "none", 18),
        f'<g font-family="{FONT}">',
        *graphics,
        "</g>",
        "</svg>",
        "",
    ])


def evidence_flow(nodes: list[ET.Element]) -> list[str]:
    graphics = []
    for y in (121, 254, 406, 852):
        graphics.append(
            f'<path d="M540 {y}v27m-6-7 6 7 6-7" fill="none" stroke="#83d1fc" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    for index, y, height in ((0, 18, 103), (1, 151, 103), (2, 284, 122), (4, 882, 105)):
        node = nodes[index].find("article")
        graphics.extend([
            box(116, y, 848, height, "#132c41", "#4c798e"),
            label(540, y + 26, copy_text(node, "p").upper(), 14, TEAL, True, True),
            label(540, y + 57, copy_text(node, "h3"), 25, INK, True, True),
        ])
        detail = node.find("p[2]")
        if detail is not None:
            graphics.append(label(540, y + 83, detail.text, 17, MUTED, center=True))
        for index, tag in enumerate(node.findall("ul/li")):
            x = 144 + index * 198
            graphics.extend([
                box(x, y + 74, 188, 31, "#19364a", "#4c798e", 6),
                label(x + 94, y + 95, tag.text, 15, MUTED, center=True),
            ])

    reliability = nodes[3].find("article")
    graphics.extend([
        box(18, 436, 1044, 416, "#233040", "#bc9753"),
        label(540, 465, copy_text(reliability, "p").upper(), 14, AMBER, True, True),
        label(540, 500, copy_text(reliability, "h3"), 27, INK, True, True),
        *paragraph(540, 528, copy_text(reliability, "p[2]"), 112, 16, 21, center=True),
    ])
    for index, card in enumerate(reliability.findall("div/div")):
        x = 34 + index * 204
        subtitle = card.find("span[2]")
        graphics.extend([
            box(x, 575, 196, 253, "#102739", "#668095", 9),
            box(x + 11, 587, 36, 35, "#43382f", "none", 6),
            label(x + 29, 611, ("Rₕ", "μ", "σ", "S", "…")[index], 23, AMBER, True, True),
            label(x + 11, 648, copy_text(card, "h4"), 17, INK, True),
            *paragraph(x + 11, 675, copy_text(card, "p"), 25, 15, 20),
        ])
        if subtitle is not None:
            color = AMBER if "planned" in subtitle.get("class", "") else TEAL
            graphics.append(label(x + 11, 810, subtitle.text, 14, color, True))
    return graphics


def research_roadmap(nodes: list[ET.Element]) -> list[str]:
    first_y, row_step, marker_offset = 22, 138, 29
    first_center = first_y + marker_offset
    last_center = first_center + (len(nodes) - 1) * row_step
    graphics = [f'<path d="M54 {first_center}V{last_center}" stroke="#5c9dba" stroke-width="2" fill="none"/>']
    for index, node in enumerate(nodes):
        y = first_y + index * row_step
        graphics.extend([
            f'<circle cx="54" cy="{y + marker_offset}" r="19" fill="#153a4c" stroke="#7cbfca"/>',
            label(54, y + marker_offset + 6, str(index + 1), 18, TEAL, True, True),
            box(89, y, 969, 128, "#132b40", "#52798d"),
            label(109, y + 24, copy_text(node, "p").upper(), 13, TEAL, True),
            label(109, y + 52, copy_text(node, "h3"), 24, INK, True),
            *paragraph(109, y + 77, copy_text(node, "p[2]"), 105, 17, 20),
        ])
    return graphics


def research_workflow(flow: list[str], roadmap: list[str], bridge: ET.Element) -> str:
    graphics = [
        label(540, 35, "EVIDENCE WORKFLOW", 16, TEAL, True, True),
        '<g transform="translate(0 44)">',
        *flow,
        '</g>',
        '<path d="M540 1031v30m-6-7 6 7 6-7" stroke="#83d1fc" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
        box(116, 1063, 848, 76, "#153849", "#7cbfca"),
        label(540, 1092, copy_text(bridge, "p").upper(), 16, TEAL, True, True),
        label(540, 1120, copy_text(bridge, "p[2]"), 17, INK, center=True),
        '<path d="M540 1139v21H54v41" stroke="#5c9dba" stroke-width="2" fill="none" stroke-linejoin="round"/>',
        '<g transform="translate(0 1167)">',
        *roadmap,
        '</g>',
    ]
    return svg(
        "From traceable measurements to materials design",
        "One workflow connects literature registration, evidence recovery, structured measurements and reliability checks to four research milestones: validate measurements across material families, test transport hypotheses, benchmark predictions and uncertainty, and pilot inverse design.",
        1751, graphics,
    )


def source_registration() -> str:
    graphics = [
        label(30, 47, "Add a paper", 29, INK, True),
        label(30, 77, "Register the source, then extract page text and its figure inventory.", 18, MUTED),
        label(30, 121, "PDF or supplementary PDF", 17, INK, True),
        box(30, 137, 1020, 66, "#132c40", "#52798d", 8),
        box(46, 153, 127, 34, "#8fdcf7", "none", 6),
        label(63, 176, "Choose file", 17, "#102938", True),
        label(187, 176, "No file chosen", 17, MUTED),
        box(920, 153, 114, 34, "#8fdcf7", "none", 6),
        label(936, 176, "Add paper", 17, "#102938", True),
        box(30, 225, 17, 17, "#8fdcf7", "none", 4),
        '<path d="m34 234 3 3 7-8" fill="none" stroke="#102938" stroke-width="2"/>',
        label(57, 240, "Parse after registration", 17, MUTED),
    ]
    return svg("Source Library registration example",
               "Illustration of the local Workbench form. Choose a paper or supplement and optionally parse it on registration.", 268, graphics)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check that the committed diagrams match the guide")
    args = parser.parse_args()
    html = (DOCS / "guide/index.html").read_text(encoding="utf-8")
    flow = evidence_flow(read_element(html, "ol", "evidence-map").findall("li"))
    roadmap = research_roadmap(read_element(html, "ol", "roadmap-stages").findall("li"))
    bridge = read_element(html, "div", "roadmap-bridge map-node")
    outputs = {
        "evidence-flow.svg": svg(
            "From literature to reusable measurements",
            "Five stages: register sources, recover evidence, connect sample and measurement records, check measurement reliability, and review and reuse. HallCheck and FETCheck are companion tools. Four-point probe conductivity and Seebeck checks are planned integrations.",
            1005, flow,
        ),
        "research-roadmap.svg": svg(
            "Organic thermoelectric materials research roadmap",
            "Four milestones: validate measurements across material families, test transport hypotheses, benchmark predictions and uncertainty, and pilot inverse design.",
            584, roadmap,
        ),
        "research-workflow.svg": research_workflow(flow, roadmap, bridge),
        "readme/source-registration.svg": source_registration(),
    }
    if args.check:
        stale = [
            name for name, content in outputs.items()
            if not (DOCS / name).is_file() or (DOCS / name).read_text(encoding="utf-8") != content
        ]
        if stale:
            parser.exit(1, "Stale SVGs: " + ", ".join(stale) + ". Run python scripts/render_workflow_svgs.py.\n")
        return
    for name, content in outputs.items():
        (DOCS / name).write_text(content, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
