# Contributing

Use Python 3.10 or newer. Follow the installation instructions in the [README](README.md), then run `python -m pytest -q` from the repository root. CI tests Python 3.10 and 3.12.

## Where to make changes

| Area | Location |
| --- | --- |
| Source registration and parsing | `src/paperwork/cli.py`, `src/paperwork/parser.py` |
| Material identity and evidence projection | `src/paperwork/entities.py`, `src/paperwork/structures.py` |
| Local web views | `src/paperwork/dashboard.py`, `src/paperwork/*_view.py` |
| Automatic standalone tour, mindmap and real scene assets | `docs/guide/` |
| Read-only public data explorer and sanitized JSON/SVG exports | `docs/explorer/` |
| Public-export regeneration and committed-artifact validation | `scripts/export_public_explorer.py`, `scripts/validate_public_explorer.py` |
| Data contracts, curation and ingestion review | `schemas/`, `data/curation/`, `docs/paper-to-dataset.md` |

A public-presentation update belongs in `docs/guide/`, `docs/explorer/` and their export/validation scripts; it must not change `src/paperwork/` or application behavior.

When changing a measurement or its source linkage, preserve the reported value, unit, conditions and source locator. Keep original `value` and `value_raw` fields distinct from the Workbench-compatible `parsed_value`. Record any recomputed value separately and keep candidate anchors distinguishable from reviewed anchors. Do not silently resolve placeholder materials, infer missing temperatures, pair independent extrema or upgrade pending structures. Use synthetic or redistributable fixtures in automated tests. Include reproduction steps and any data-contract changes in the pull request.

### Import a reviewed OECheck QA export

Keep OECheck results in the local QA sidecar rather than changing canonical observations. Validate first, then import the exact eleven-field JSONL contract in `schemas/oecheck_reviewed_export.schema.json`:

```powershell
python scripts/import_oecheck_reviewed.py path\to\reviewed_export.jsonl --dry-run
python scripts/import_oecheck_reviewed.py path\to\reviewed_export.jsonl
```

The default output is the ignored local file `data/qa/oecheck_reliability_reports.jsonl`. Import is append-only by `(record_id, package.name, package.version, provenance.ruleset_version, provenance.input_sha256)`: identical rows are skipped, new versions append, and conflicting content under one key aborts without changing the sidecar or observations. `--observations` can name another read-only observation JSONL for testing. Only an exact `record_id` match sets `linkage.status=linked`, with `scope=record_only`; unavailable stores and unmatched IDs remain explicitly unlinked. `record_id` must be a nonempty string and is never optional or null. DOI, material, technique and reported quantity never establish property or observation links.

The accepted verdicts are exactly `PASS`, `CAUTION`, `UNRELIABLE`, `INSUFFICIENT DATA`, `NOT APPLICABLE`, `INVALID DATA` and `ERROR`; generic lowercase statuses are not part of the OECheck export contract. `source` and `reported` may each be an object or null. Every estimate (and every non-null correction) must contain the complete OECheck fields `estimate_id`, `quantity`, finite numeric `value`, `unit`, `method`, `eligible`, `assumptions`, `valid_window`, `uncertainty`, `caveat` and `as_reported`; the importer preserves them in the sidecar.

This is an **upstream-reviewed export, not independently authenticated review**. The importer preserves the package, framework, ruleset and claimed input hash but does not execute plugins, recompute OECheck results, authenticate reviewers, use the network, create placeholder observations, or alter public exports/UI. A selected `corrected` estimate must exactly match an `eligible=true` estimate in the same approved row; rejected rows require `corrected=null`.

## GitHub Pages

The Pages workflow publishes the allowlisted guide assets and the full-size evidence-flow diagram at the site root, with the validated `docs/explorer/` tree under `/explorer/`. It does not package `src/`, canonical `data/` directories, PDFs, supplementary documents, raw source text, private manifests, review queues, credentials or application endpoints. Upload, parsing and review writes remain local-only; the public explorer is a sanitized static snapshot.

To enable deployment, select **GitHub Actions** under **Settings → Pages**, then run **Deploy public guide and explorer to Pages** from `main`. Subsequent public-asset changes on `main` deploy automatically. A private repository requires an account plan that permits Pages; the published guide and explorer may still be publicly accessible. Do not change repository visibility as part of deployment.

### Regenerate and validate the explorer

Regeneration reads local canonical observations, entity projections, material families, structure curation and offline depictions. Run it only in a local workspace containing those ignored source files:

```powershell
.\.venv\Scripts\python.exe scripts/export_public_explorer.py
.\.venv\Scripts\python.exe scripts/render_readme_overview.py
.\.venv\Scripts\python.exe scripts/export_public_explorer.py --check
.\.venv\Scripts\python.exe scripts/validate_public_explorer.py
node --check docs/guide/guide.js
node --check docs/explorer/explorer.js
```

The exporter must produce 42 deterministic JSON/SVG artifacts with 869 observations (850 numeric and 19 nonnumeric), 175 materials, 64 structures, 226 same-material/same-record pairs and 36 safe depictions. Every plot endpoint must link to an observation with the same material, record, property and parsed value.

`python scripts/validate_public_explorer.py` reads only committed public artifacts and is the fresh-clone CI check. Do not replace it with the exporter in CI: a fresh clone does not contain the ignored canonical source files required for regeneration.

The README overview reads the public snapshot manifest. Commit the regenerated `docs/workbench-overview.svg` when the manifest counts change.
After editing the guide’s evidence flow or research stages, run `python scripts/render_workflow_svgs.py` and commit the updated vector diagrams.

In a workspace with the canonical observations and Matplotlib, run `python scripts/draw_database_preview.py` to regenerate the overview figures and the matched-axis transport comparisons.

Public export schema 2.0 uses stable public identifiers and available paper locators. Use its observation and record IDs to join data within the public export.

### Local deployment-shaped preview

Serving `docs/guide/` alone is insufficient because its explorer links resolve to `/explorer/`. Stage both trees before previewing:

```powershell
$site = Join-Path $env:TEMP ("ote-public-preview-" + (New-Guid).Guid)
New-Item -ItemType Directory -Path (Join-Path $site "explorer") -Force
Copy-Item docs/guide/index.html,docs/guide/guide.css,docs/guide/guide.js,docs/guide/mindmap.png $site
Copy-Item docs/guide/source-library.png,docs/guide/polymer-registry.png,docs/guide/structure-registry.png $site
Copy-Item docs/guide/property-matrix.png,docs/guide/property-matrix-before.png $site
Copy-Item docs/evidence-flow.png,docs/evidence-flow.svg,docs/research-roadmap.svg,docs/research-workflow.svg,docs/workbench-overview.svg $site
Copy-Item docs/explorer/* (Join-Path $site "explorer") -Recurse
python -m http.server 8913 --bind 127.0.0.1 --directory $site
```

Open `http://127.0.0.1:8913/` and `http://127.0.0.1:8913/explorer/`. The root page embeds the explorer with `?embed=1&all=1`, hides duplicate headers and view tabs, expands all three workspaces simultaneously, and synchronizes the frame height so the root page supplies the scrolling. Compact homepage tables show five observation rows and five current material or structure matches; search and downloads still cover the complete export. Check default autoplay, Pause/Previous/Next/Replay, chapter and keyboard navigation, reduced motion, mobile framing, simultaneous Explore/Materials/Structures visibility, chapter-specific same-page scrolling, all filters and downloads, the animated mindmap and static reduced-motion state, and the browser console before deployment. Visitors must not need tabs or the standalone `/explorer/` page to reach a public read-only function.
