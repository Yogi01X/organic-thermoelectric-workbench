"""Task-oriented Workbench overview using the real guided-tour assets."""
from __future__ import annotations

import html
import json

from .guide_view import load_guide_manifest


def overview_page() -> str:
    """Render the categorized introduction without changing scientific records."""
    manifest = load_guide_manifest()
    scenes = manifest["scenes"]
    first = scenes[0]
    chapters = "".join(
        f"<button type='button' class='chapter' data-scene='{html.escape(scene['id'], quote=True)}' "
        f"aria-current='{str(scene['id'] == first['id']).lower()}' aria-controls='scene-frame'>"
        f"<span>{index:02d}</span><strong>{html.escape(scene['title'])}</strong>"
        f"<small>{html.escape(scene['short_description'])}</small></button>"
        for index, scene in enumerate(scenes, 1)
    )
    data = json.dumps(manifest, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="A categorized Workbench introduction, function map, paper-reading workflow and machine-learning research outlook.">
<link rel="icon" href="data:,">
<title>Workbench overview · Organic Thermoelectric Database</title>
<link rel="stylesheet" href="/guide/assets/guide.css">
<script src="/guide/assets/guide.js" defer></script>
<style>
  .overview-hero {{ margin-bottom: 24px; }}
  .overview-hero .section-intro {{ max-width: 78ch; }}
  .overview-actions {{ display: flex; flex-wrap: wrap; gap: 10px; margin-top: 16px; grid-column: 1 / -1; }}
  .overview-actions a {{ display: inline-flex; align-items: center; text-decoration: none; }}
  .site-header .bohr-button {{ display: inline-flex; align-items: center; justify-content: center; flex: 0 0 auto; padding: 8px 12px; border: 1px solid #55ad78; border-radius: 7px; background: #176b43; color: #fff; font-size: 12px; font-weight: 750; text-decoration: none; white-space: nowrap; }}
  .site-header .bohr-button:hover {{ background: #218354; color: #fff; }}
  .section-number {{ color: var(--amber); }}
  .function-groups {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin-top: 18px; }}
  .function-group {{ padding: 20px; border: 1px solid var(--line); border-radius: 15px; background: linear-gradient(145deg, #14263a, #0f1929); }}
  .function-group > h3 {{ margin: 4px 0 7px; font-size: 20px; }}
  .function-group > p {{ color: var(--muted); font-size: 13px; }}
  .function-links {{ display: grid; gap: 9px; margin-top: 15px; }}
  .function-link {{ display: grid; grid-template-columns: 34px 1fr auto; align-items: center; gap: 11px; padding: 12px; border: 1px solid #304760; border-radius: 10px; background: #101e30; color: var(--text); text-decoration: none; }}
  .function-link:hover {{ border-color: var(--accent); background: #132a3e; }}
  .function-link .symbol {{ display: grid; place-items: center; width: 32px; height: 32px; border-radius: 8px; background: #173b4d; color: #8de5dc; font-weight: 800; }}
  .function-link strong, .function-link small {{ display: block; }}
  .function-link small {{ margin-top: 3px; color: var(--muted); font-size: 11px; }}
  .function-link .arrow {{ color: var(--accent); }}
  .entry-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-top: 18px; }}
  .entry-panel {{ padding: 18px; border: 1px solid var(--line); border-radius: 12px; background: #101a2a; }}
  .entry-panel h3 {{ margin-bottom: 10px; }}
  .entry-panel p, .entry-panel li {{ color: var(--muted); font-size: 13px; }}
  .entry-checklist {{ margin: 0; padding-left: 20px; }}
  .entry-checklist li {{ margin-bottom: 7px; }}
  .ml-roadmap {{ margin-top: 54px; padding: 28px; border: 1px solid #735d2d; border-radius: 18px; background: radial-gradient(ellipse at 90% 0%, #3c321d88, transparent 48%), #111b2a; }}
  .future-label {{ display: inline-flex; padding: 4px 9px; border: 1px solid #a88a45; border-radius: 999px; color: #fde68a; font-size: 11px; font-weight: 750; text-transform: uppercase; letter-spacing: .06em; }}
  .ml-steps {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 22px 0 18px; padding: 0; list-style: none; }}
  .ml-step {{ padding: 17px; border: 1px solid #40516a; border-radius: 12px; background: #101a2ae8; }}
  .ml-step .phase {{ color: #fcd34d; font: 750 11px ui-monospace, monospace; }}
  .ml-step h3 {{ margin: 10px 0 8px; font-size: 16px; }}
  .ml-step p {{ margin: 0; color: var(--muted); font-size: 12px; }}
  .ultimate-goal {{ padding: 20px; border-left: 4px solid #fbbf24; border-radius: 0 12px 12px 0; background: #2b2619; }}
  .ultimate-goal h3 {{ margin-bottom: 7px; color: #fff3c4; }}
  .ultimate-goal p {{ margin: 0; color: #e5d9b9; }}
  .ml-boundary {{ margin: 15px 0 0; color: var(--muted); font-size: 12px; }}
  @media (max-width: 1050px) {{ .ml-steps {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
  @media (max-width: 720px) {{ .function-groups, .entry-grid {{ grid-template-columns: 1fr; }} .ml-roadmap {{ padding: 20px 16px; }} }}
  @media (max-width: 480px) {{ .ml-steps {{ grid-template-columns: 1fr; }} .function-link {{ grid-template-columns: 32px 1fr; }} .function-link .arrow {{ display: none; }} }}
</style>
</head>
<body>
<a class="skip-link" href="#main">Skip to Workbench overview</a>
<header class="site-header">
  <a class="brand" href="/workbench">Organic Thermoelectric Database</a>
  <nav aria-label="Workbench categories"><a href="/workbench" aria-current="page">Overview</a><a href="/">Add &amp; read</a><a href="/polymers">Curate &amp; verify</a><a href="/properties">Explore &amp; reuse</a><a href="#machine-learning">ML outlook</a></nav>
  <a class="bohr-button" href="https://www.bohrium.com/" target="_blank" rel="noopener noreferrer">Acknowledgement: Bohr platform</a>
</header>
<main id="main">
  <section class="intro overview-hero" id="introduction" aria-labelledby="introduction-title">
    <div><p class="eyebrow"><span class="section-number">01</span> · Introduction</p><h1 id="introduction-title">From a paper to reusable, condition-aware evidence</h1></div>
    <p class="section-intro">Use the Workbench to register literature, read the supporting evidence, curate material and structure identities, retain measurement conditions, and compare thermoelectric properties without losing provenance.</p>
    <div class="overview-actions"><a class="primary" href="#tour">Watch the four-view demonstration</a><a class="primary" href="/">Add a paper</a><a class="primary" href="/dashboard">Open the live data dashboard</a></div>
    <img class="summary-illustration" src="/guide/assets/workbench-overview.svg" width="920" height="248" alt="Overview of the path from source evidence to material, sample, condition and measurement records.">
  </section>

  <section class="tour" id="tour" aria-label="Workbench feature tour">
    <div class="tour-controls" aria-label="Tour playback controls"><button type="button" class="primary" id="tour-play">Play tour</button><button type="button" id="tour-previous">Previous</button><button type="button" id="tour-next">Next</button><span id="tour-status" class="tour-status">Paused · choose any chapter</span></div>
    <nav class="chapter-nav" aria-label="Guide chapters">{chapters}</nav>
    <div class="tour-layout">
      <div class="scene-column">
        <div class="scene-frame" id="scene-frame" aria-roledescription="slide" aria-label="1 of 4: {html.escape(first['title'], quote=True)}"><img id="scene-image" src="/guide/assets/{html.escape(first['image'], quote=True)}" alt="{html.escape(first['alt'], quote=True)}" width="1600" height="1000"><div id="scene-highlight" class="scene-highlight" hidden aria-hidden="true"></div><div id="guide-cursor" class="guide-cursor" hidden aria-hidden="true"><span class="cursor-ring"></span><svg viewBox="0 0 30 34" focusable="false"><path d="M4 2L25 20L15 21L10 31Z" stroke="#0f172a" stroke-width="2" fill="#ffffff"/><path d="M16 22L22 30" stroke="#0f172a" stroke-width="4"/></svg><span class="cursor-label">guide</span></div></div>
        <a class="image-link" id="scene-image-link" href="/guide/assets/{html.escape(first['image'], quote=True)}" target="_blank" rel="noreferrer">Enlarge the current screenshot</a>
      </div>
      <aside class="scene-caption" id="scene-caption" aria-live="polite" aria-atomic="true"><span class="scene-count" id="scene-count">01 / 04</span><h2 id="scene-title">{html.escape(first['title'])}</h2><p id="scene-description">{html.escape(first['description'])}</p><p class="scene-action"><strong>Follow the cursor</strong><span id="scene-action">{html.escape(first['action'])}</span></p><a class="primary live-link" id="scene-live-link" href="{html.escape(first['live_url'], quote=True)}">Open live {html.escape(first['title'])}</a><p class="fine-print">The replay uses real interface captures and does not change records. Each chapter opens the authoritative live view.</p></aside>
    </div>
  </section>

  <section class="mindmap-section" id="workflow" aria-labelledby="workflow-map-title">
    <div class="map-heading"><div><p class="eyebrow">Evidence workflow</p><h2 id="workflow-map-title">How a measurement becomes reusable evidence</h2></div><div class="map-actions"><button type="button" id="replay-map" hidden>Animate evidence flow</button><button type="button" id="fullscreen-map" hidden>Full screen</button></div></div>
    <p class="section-intro">The Workbench connects the paper, material identity, sample, conditions, value and review decision. Extraction produces candidates; approval remains a separate scientific decision.</p>
    <p class="map-status" id="fullscreen-map-status" role="status"></p>
    <figure class="mindmap"><ol class="evidence-map is-animating">
      <li class="map-layer" style="--step:0"><article class="map-node map-core"><p class="map-label">Literature</p><h3>Register the source</h3><p>Paper and supplementary information, linked by source ID, version and file hash.</p></article></li>
      <li class="map-layer" style="--step:1"><article class="map-node map-core"><p class="map-label">Read and extract</p><h3>Recover values with their coordinates</h3><p>Use text, tables or figure digitization while retaining page, panel, row and calibration evidence.</p></article></li>
      <li class="map-layer" style="--step:2"><article class="map-node map-core"><p class="map-label">Structured candidates</p><h3>Connect identity, conditions and measurements</h3><ul class="map-tags"><li>Material &amp; repeat unit</li><li>Sample &amp; dopants</li><li>Geometry &amp; conditions</li><li>Value &amp; source anchor</li></ul></article></li>
      <li class="map-layer" style="--step:3"><article class="map-node map-reliability"><p class="map-label">Evidence and method checks</p><h3>Review before reuse</h3><p>Check units, matching conditions and digitization overlays. Apply method-specific checks only when their required evidence is available.</p><div class="criteria-grid"><div class="criterion"><span class="criterion-symbol">R<sub>H</sub></span><h4>HallCheck</h4><p>Assess carrier-density inference and model applicability.</p><span class="criterion-status">Companion tool</span></div><div class="criterion"><span class="criterion-symbol">μ</span><h4>FETCheck</h4><p>Review mobility, contacts and probe geometry.</p><span class="criterion-status">Companion tool</span></div><div class="criterion"><span class="criterion-symbol">σ</span><h4>4PP conductivity</h4><p>Check probe placement, film geometry and conversion.</p><span class="criterion-status planned">Planned integration</span></div><div class="criterion"><span class="criterion-symbol">S</span><h4>Seebeck check</h4><p>Review probe placement, temperature difference and sign.</p><span class="criterion-status planned">Planned integration</span></div><div class="criterion future"><span class="criterion-symbol">…</span><h4>More criteria</h4><p>Add checks as evidence requirements are defined.</p></div></div></article></li>
      <li class="map-layer" style="--step:4"><article class="map-node map-core map-outcome"><p class="map-label">Approved evidence</p><h3>Compare, trace and export</h3><p>Original values, conditions, checks and reviewer decisions remain connected.</p><a href="#functions">See the Workbench functions ↓</a></article></li>
    </ol></figure>
  </section>

  <section class="function-showcase" id="functions" aria-labelledby="functions-title">
    <p class="eyebrow"><span class="section-number">02</span> · Workbench functions</p><h2 id="functions-title">Two working areas after literature intake</h2><p class="section-intro">The functions are grouped by the research task rather than by database table. Every link opens an existing authoritative Workbench view.</p>
    <div class="function-groups">
      <article class="function-group"><p class="eyebrow">Category A</p><h3>Curate &amp; verify</h3><p>Establish what was measured, on which sample and structure, and whether the evidence supports the record.</p><div class="function-links">
        <a class="function-link" href="/polymers"><span class="symbol">M</span><span><strong>Polymer Registry</strong><small>Names, aliases, samples, processing, dopants and linked observations</small></span><span class="arrow">→</span></a>
        <a class="function-link" href="/structures"><span class="symbol">⌬</span><span><strong>Structure Registry</strong><small>Repeat units, dopants, machine-readable structures and literature review</small></span><span class="arrow">→</span></a>
        <a class="function-link" href="/quality"><span class="symbol">✓</span><span><strong>Science QA</strong><small>Units, temperatures, geometry, pairing and power-factor consistency</small></span><span class="arrow">→</span></a>
      </div></article>
      <article class="function-group"><p class="eyebrow">Category B</p><h3>Explore &amp; reuse</h3><p>Compare only supported measurement states and retain the source context needed for subsequent analysis.</p><div class="function-links">
        <a class="function-link" href="/properties"><span class="symbol">σS</span><span><strong>Property Matrix</strong><small>Filter properties and compare transport measurements by pairing evidence</small></span><span class="arrow">→</span></a>
        <a class="function-link" href="/benchmark/"><span class="symbol">PF</span><span><strong>DPP Figure Audit</strong><small>Compare digitized points with Fig. 1d and inspect two distinct performance maxima</small></span><span class="arrow">→</span></a>
        <a class="function-link" href="/dashboard"><span class="symbol">▦</span><span><strong>Live data dashboard</strong><small>Current coverage, quality flags and source-linked analysis summaries</small></span><span class="arrow">→</span></a>
        <a class="function-link" href="/api/properties"><span class="symbol">{{ }}</span><span><strong>Export &amp; API</strong><small>Reuse property records and provenance in machine-readable form</small></span><span class="arrow">→</span></a>
      </div></article>
    </div>
  </section>

  <section class="import-workflow" id="add-data" aria-labelledby="add-data-title">
    <p class="eyebrow"><span class="section-number">03</span> · Add a paper or new data</p><h2 id="add-data-title">Add new evidence while reading a paper</h2><p class="section-intro">Work from the source to a candidate record, then review it before canonical reuse. Text and tables are preferred when they report values directly; figure digitization supplies the crop, calibration, points and overlay when values exist only in plots.</p>
    <ol class="import-steps">
      <li><span class="status available">Available now</span><h3>1. Register and parse</h3><p>Add the PDF and supplementary files in Source Library. Preserve the file hash and prepare page text and figure inventories.</p></li>
      <li><span class="status available">Available now</span><h3>2. Read the evidence</h3><p>Open the reconstructed source, identify the material and sample, and choose the exact text, table row or figure panel supporting the value.</p></li>
      <li><span class="status assisted">Candidate curation</span><h3>3. Create the new entry</h3><p>Record the property, original value and unit, conditions, geometry and source locator. Mark whether it was reported, digitized, inferred or computed.</p></li>
      <li><span class="status approval">Human approval</span><h3>4. Check, review and merge</h3><p>Resolve identity and unit checks, inspect ambiguous conditions, and approve or reject the candidate without overwriting the published source value.</p></li>
    </ol>
    <div class="entry-grid">
      <section class="entry-panel"><h3>Minimum information for a new observation</h3><ul class="entry-checklist"><li>Material identity and sample or formulation</li><li>Property, original value and original unit</li><li>Temperature, atmosphere, doping and processing where reported</li><li>Device geometry and measurement method where relevant</li><li>Paper, page, table, figure, panel or workbook-row locator</li><li>Value origin, uncertainty and review state</li></ul></section>
      <section class="entry-panel"><h3>What must not be filled by assumption</h3><p>Do not infer doping from a material abbreviation, merge samples solely because their names match, pair independent conductivity and Seebeck extrema, or treat missing temperature and geometry as shared defaults.</p><p>A calculated power factor requires supported matching conductivity and Seebeck states. Otherwise it remains incomplete or unpaired.</p></section>
    </div>
    <div class="review-boundary"><strong>What “learning the paper” means here</strong><p>Assistance can propose candidate records and identify missing evidence. It does not silently convert unchecked extraction into fact. Original values, source files and review history remain traceable.</p></div>
    <div class="workflow-actions"><a class="primary" href="/#add-paper">Add a paper in Source Library</a><a href="/quality">Inspect Science QA</a><a href="/polymers">Check material identity</a></div>
  </section>

  <section class="research-roadmap ml-roadmap" id="machine-learning" aria-labelledby="ml-title">
    <span class="future-label">Research roadmap · no ML predictor is currently deployed</span><h2 id="ml-title">Machine learning: from verified data to testable predictions</h2><p class="section-intro">The long-term purpose is not to generate untraceable values. It is to learn from reviewed structure–condition–property relationships, quantify uncertainty, and propose the next literature check or experiment.</p>
    <ol class="ml-steps">
      <li class="ml-step"><span class="phase">STEP 01 · DATA</span><h3>Build a verified learning set</h3><p>Use reviewed observations with explicit material, structure, doping, processing, temperature, geometry and source provenance. Keep missing values missing.</p></li>
      <li class="ml-step"><span class="phase">STEP 02 · BASELINES</span><h3>Establish leakage-aware evaluation</h3><p>Start with interpretable baselines. Hold out whole materials or papers rather than randomly splitting nearly identical measurements.</p></li>
      <li class="ml-step"><span class="phase">STEP 03 · MODELS</span><h3>Predict with uncertainty</h3><p>Compare structure- and condition-aware models only where data coverage supports them. Report intervals, domain applicability and held-out performance.</p></li>
      <li class="ml-step"><span class="phase">STEP 04 · FEEDBACK</span><h3>Propose, test and return evidence</h3><p>Use active learning to rank informative papers or candidate experiments, then return the validated measurements and provenance to the Workbench.</p></li>
    </ol>
    <div class="ultimate-goal"><h3>Ultimate goal</h3><p>Recommend promising structure–doping–processing combinations for target thermoelectric behavior, with calibrated uncertainty and an auditable path back to the supporting evidence. Experimental validation and human scientific judgment remain in the loop.</p></div>
    <p class="ml-boundary">Before ML claims are made, the project needs sufficient reviewed coverage, explicit train/test separation, baseline comparisons and prospective or held-out validation. The present Workbench supplies the evidence architecture for that research program, not evidence that accurate prediction has already been achieved.</p>
  </section>
</main>
<footer>Local-first research software · uploaded papers remain on this computer · guided replay never changes scientific records</footer>
<script type="application/json" id="guide-data">{data}</script>
</body></html>"""
