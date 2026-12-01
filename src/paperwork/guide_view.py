"""Animated, screenshot-based guide to the real local Workbench views.

The scenes are captured from the local application rather than populated with
synthetic measurements. Each scene also links to its fully interactive live view.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

from .cli import WORKBENCH_ROOT


GUIDE_ROOT = WORKBENCH_ROOT / "docs" / "guide"
SCENE_IDS = ("source-library", "polymer-registry", "structure-registry", "property-matrix")


def load_guide_manifest() -> dict:
    manifest = json.loads((GUIDE_ROOT / "scenes.json").read_text(encoding="utf-8"))
    scenes = manifest.get("scenes", [])
    if tuple(scene.get("id") for scene in scenes) != SCENE_IDS:
        raise ValueError("The guide must contain the four ordered Workbench scenes.")
    for scene in scenes:
        for image_key in ("image", "before_image"):
            image = str(scene.get(image_key, ""))
            if image and (Path(image).name != image or not image.endswith(".png")):
                raise ValueError("Guide scenes must use local PNG assets.")
        target = scene.get("target", {})
        for key in ("x", "y", "width", "height"):
            value = target.get(key)
            if not isinstance(value, (int, float)) or not 0 <= value <= 100:
                raise ValueError("Guide target coordinates must be percentages from 0 to 100.")
    return manifest


def guide_asset(filename: str) -> tuple[bytes, str]:
    """Return only explicitly supported guide assets, never raw papers."""
    allowed = {
        "guide.css": "text/css; charset=utf-8",
        "guide.js": "text/javascript; charset=utf-8",
        "mindmap.png": "image/png",
        "workbench-overview.svg": "image/svg+xml; charset=utf-8",
    }
    paths = {name: GUIDE_ROOT / name for name in allowed}
    paths["workbench-overview.svg"] = WORKBENCH_ROOT / "docs" / "workbench-overview.svg"
    for scene in load_guide_manifest()["scenes"]:
        for image_key in ("image", "before_image"):
            if scene.get(image_key):
                allowed[scene[image_key]] = "image/png"
                paths[scene[image_key]] = GUIDE_ROOT / scene[image_key]
    if Path(filename).name != filename or filename not in allowed:
        raise FileNotFoundError(f"Guide asset not found: {filename}")
    path = paths[filename]
    if not path.is_file():
        raise FileNotFoundError(f"Guide asset not found: {filename}")
    return path.read_bytes(), allowed[filename]


def guide_page() -> str:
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
<meta name="description" content="A clickable animated guide to adding literature, inspecting material identity, verifying structures and comparing real organic thermoelectric observations.">
<link rel="icon" href="data:,">
<title>Workbench Guide · Organic Thermoelectric Database</title>
<link rel="stylesheet" href="/guide/assets/guide.css">
<script src="/guide/assets/guide.js" defer></script>
</head>
<body>
<a class="skip-link" href="#main">Skip to guide</a>
<header class="site-header">
  <a class="brand" href="/">Organic Thermoelectric Database</a>
  <nav aria-label="Workbench views"><a href="/">Source Library</a><a href="/polymers">Polymer Registry</a><a href="/structures">Structure Registry</a><a href="/properties">Property Matrix</a></nav>
</header>
<main id="main">
  <section class="intro">
    <div><p class="eyebrow">Interactive Workbench guide</p><h1>From a paper to evidence you can reuse</h1></div>
    <p>Four real Workbench views. Choose a chapter, follow the guided cursor, or open the live interface.</p>
  </section>
  <section class="tour" id="tour" aria-label="Workbench feature tour">
    <div class="tour-controls" aria-label="Tour playback controls">
      <button type="button" class="primary" id="tour-play">Play tour</button>
      <button type="button" id="tour-previous">Previous</button>
      <button type="button" id="tour-next">Next</button>
      <span id="tour-status" class="tour-status">Paused · choose any chapter</span>
    </div>
    <nav class="chapter-nav" aria-label="Guide chapters">{chapters}</nav>
    <div class="tour-layout">
      <div class="scene-column">
        <div class="scene-frame" id="scene-frame" aria-roledescription="slide" aria-label="1 of 4: {html.escape(first['title'], quote=True)}">
          <img id="scene-image" src="/guide/assets/{html.escape(first['image'], quote=True)}" alt="{html.escape(first['alt'], quote=True)}" width="1600" height="1000">
          <div id="scene-highlight" class="scene-highlight" hidden aria-hidden="true"></div>
          <div id="guide-cursor" class="guide-cursor" hidden aria-hidden="true">
            <span class="cursor-ring"></span>
            <svg viewBox="0 0 30 34" focusable="false"><path d="M4 2L25 20L15 21L10 31Z" stroke="#0f172a" stroke-width="2" fill="#ffffff"/><path d="M16 22L22 30" stroke="#0f172a" stroke-width="4"/></svg>
            <span class="cursor-label">guide</span>
          </div>
        </div>
        <a class="image-link" id="scene-image-link" href="/guide/assets/{html.escape(first['image'], quote=True)}" target="_blank" rel="noreferrer">Enlarge the current screenshot</a>
      </div>
      <aside class="scene-caption" id="scene-caption" aria-live="polite" aria-atomic="true">
        <span class="scene-count" id="scene-count">01 / 04</span>
        <h2 id="scene-title">{html.escape(first['title'])}</h2>
        <p id="scene-description">{html.escape(first['description'])}</p>
        <p class="scene-action"><strong>Follow the cursor</strong><span id="scene-action">{html.escape(first['action'])}</span></p>
        <a class="primary live-link" id="scene-live-link" href="{html.escape(first['live_url'], quote=True)}">Open live {html.escape(first['title'])}</a>
        <p class="fine-print">Recorded from current local data. The live page is fully interactive; the tour does not change records or review states.</p>
      </aside>
    </div>
  </section>
  <section class="mindmap-section" aria-labelledby="mindmap-title">
    <p class="eyebrow">How it works · what it is for</p>
    <h2 id="mindmap-title">One evidence chain, from literature to reusable data</h2>
    <figure class="mindmap"><img src="/guide/assets/mindmap.png" loading="lazy" alt="Mind map: add literature through PDF and supplementary files; build material, sample, measurement, condition and source-anchor records; check units, arithmetic, figure digitization and human review; then compare materials, trace every value and export approved data. The goal is reusable, condition-aware structure–property data.">
      <figcaption>The source, material identity, measurement conditions and review decision remain connected throughout.</figcaption>
    </figure>
  </section>
  <section class="import-workflow" aria-labelledby="import-title">
    <p class="eyebrow">Reading a new paper</p>
    <h2 id="import-title">Add it easily without turning unchecked extraction into fact</h2>
    <p class="section-intro">Use text and tables when they report the values directly. Use figure digitization when values exist only in plots. Both routes produce candidates for review, not automatic ground truth.</p>
    <ol class="import-steps">
      <li><span class="status available">Available now</span><h3>1. Register and parse</h3><p>Choose a PDF in Source Library. The Workbench stores the file hash and extracts page text and figure inventories.</p></li>
      <li><span class="status assisted">Assisted extraction</span><h3>2. Build candidate records</h3><p>Extract reported text or table values, or digitize a figure with its crop, axis calibration, point file and overlay.</p></li>
      <li><span class="status checks">Evidence checks</span><h3>3. Check while reading</h3><p>Check duplicate sources, material and sample identity, units, conditions and source coordinates. Recompute PF only for supported matching states.</p></li>
      <li><span class="status approval">Human approval</span><h3>4. Review and merge</h3><p>Accept, edit or reject candidates. Only approved observations enter the canonical data; original values, source files and review history remain traceable.</p></li>
    </ol>
    <div class="review-boundary"><strong>What “learning the paper” means here</strong><p>The assistant can help interpret a paper and propose candidates. It must not silently learn unchecked values as facts, infer missing doping conditions from a material name, pair independent extrema, or overwrite a published number. Automated checks flag issues for review; they do not replace scientific judgment.</p></div>
    <div class="workflow-actions"><a class="primary" href="/#add-paper">Add a paper in Source Library</a><a href="/quality">Inspect Science QA</a></div>
  </section>
</main>
<footer>Local-first research software · uploaded papers remain on this computer · raw papers are not guide assets</footer>
<script type="application/json" id="guide-data">{data}</script>
</body>
</html>"""
