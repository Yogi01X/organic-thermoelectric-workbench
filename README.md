# Organic Thermoelectric Database

![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-2e7d32)
![HTML, CSS and JavaScript](https://img.shields.io/badge/HTML%20%C2%B7%20CSS%20%C2%B7%20JavaScript-vanilla-2e7d32)
[![GitHub Pages deployed](https://img.shields.io/badge/GitHub%20Pages-deployed-2e7d32)](https://yogi01x.github.io/organic-thermoelectric-database/)
[![Software licence: MIT](https://img.shields.io/badge/Software%20licence-MIT-2e7d32)](LICENSE)

![Organic Thermoelectric Database overview showing the path from paper to evidence to measurement and the public snapshot counts.](docs/workbench-overview.svg)

Compare organic thermoelectric measurements and trace them to the supporting paper, figure or table where a locator is available.

**[Open the interactive explorer](https://yogi01x.github.io/organic-thermoelectric-database/#data-explorer)** · [DPP benchmark](#dpp-figure-benchmark) · [How it works](#how-it-works) · [Workbench functions](#workbench-functions) · [Run locally](#quick-start-powershell)

## Why this Workbench matters

Organic thermoelectric literature is difficult to reuse when a property value becomes separated from its material formulation, specimen, temperature, measurement geometry or source locator. Combining such values can produce misleading comparisons and unreliable machine-learning datasets. This Workbench addresses that data-reuse problem by keeping each observation connected to its available evidence and review state.

**Who it is for:**

- **Experimental researchers** who need to compare reported measurements without losing sample and processing conditions.
- **Materials-data and machine-learning researchers** who need explicit provenance, quality states and pairing restrictions before model development.
- **Reviewers and students** who need to inspect the paper, figure or table supporting a value and distinguish reported results from digitized or calculated estimates.

The immediate value is auditable literature-data curation and comparison. The machine-learning roadmap is future work; no predictive model is presented as deployed or validated.

## How it works

The core method is an evidence-preserving pipeline: **paper/source → material and sample identity → observation and measurement conditions → quality/review state → interactive comparison**. Original values, parsed numeric values, units, conditions and source coordinates remain distinct. Missing conditions are not imputed, and conductivity–Seebeck pairing starts from the same material and source record rather than independent extrema.

### From traceable measurements to materials design

The Workbench links literature measurements to their materials, samples, test conditions, and available paper locators. The research goal is to use reviewed, comparable measurements to explain charge transport and inform the design of organic thermoelectric materials.

[![The evidence workflow leads from literature registration through measurement reliability and review into four research milestones, starting with validation across material families and ending with a pilot of inverse design.](docs/research-workflow.svg)](https://yogi01x.github.io/organic-thermoelectric-database/research-workflow.svg)

**[Open the wide workflow view](https://yogi01x.github.io/organic-thermoelectric-database/?autoplay=0#pipeline)** and select **Full screen**. [Open the combined SVG](https://yogi01x.github.io/organic-thermoelectric-database/research-workflow.svg)

**Companion tools** include HallCheck for carrier-density inference and FETCheck for field-effect mobility. **Planned checks** cover four-point probe conductivity and Seebeck measurements.

<details>
<summary>Read the research milestones</summary>

1. **Validate measurements across material families.** Check reported and digitized values against their sources. Link each value to its sample, enable exact and similar-structure searches, and compare measurements under documented conditions.
2. **Test transport hypotheses.** Compare transport, structure and spectra across families. Test descriptors with monomer and oligomer DFT. Use finite-element models to quantify geometry effects on conductivity and Seebeck.
3. **Benchmark predictions and uncertainty.** Test structure, doping and processing models on held-out papers, material families and new measurements. Report uncertainty and extend calculations to polymers and aggregates as validation supports.
4. **Pilot inverse design.** Within validated material and processing ranges, propose candidates for target properties. Screen them computationally, test them experimentally, and add the results and evidence to the database.

</details>

### DPP figure benchmark

**[Compare the two peaks in the interactive audit](https://yogi01x.github.io/organic-thermoelectric-database/#dpp-benchmark).** Ten calibrated DPPDTT points match across the Seebeck and power-factor plots in Figure 1d. Peak conductivity and peak power factor occur at different points: point 10 has digitized estimates of approximately **186 S cm⁻¹**, **92.1 µV K⁻¹** and **158 µW m⁻¹ K⁻²**, whereas point 8 has approximately **100 S cm⁻¹**, **187 µV K⁻¹** and **351 µW m⁻¹ K⁻²**. These are figure-derived estimates, not new experimental measurements. Select either peak to see the corresponding state in both panels. The local Workbench also exposes the calibration overlays when the audit images are available. [Source paper](https://doi.org/10.1002/adfm.202212825)

The interactive audit records the figure, distinguishes digitized and calculated power factor, and reports estimated digitization uncertainty within its inline interactive snapshot. The match supports correspondence between plotted states. Specimen identity and doping time remain unresolved for the digitized points.

## Measured current results

These measurements describe the current project snapshot; they are **not** Agent-uplift estimates.

| Evidence | Current result |
| --- | --- |
| Interactive snapshot | 869 observations, 175 materials, 64 structure records and 36 offline depictions |
| Numeric coverage | 850 numeric observations and 19 nonnumeric observations retained for review |
| Comparison coverage | 226 conductivity–Seebeck candidates, including 36 DPP candidates |
| Source coverage | 808 observations with a DOI; 17 with a page, figure or table locator; 5 with a curated sample-condition ID |
| Quality coverage | 8 observations in a verified quality state; 861 retain a non-verified state |
| Pair-evidence state | 225 same-record candidates, one independent-extrema exclusion and no source-supported condition match currently claimed |
| Software verification | 117 tests plus 6 subtests, public-data validation and CI on Python 3.10 and 3.12 |
| Bohr parser pilot | Five papers / six documents / 62 pages produced 1,385 semantic objects and six tables; all remain under source review, with 58 advisory scientific-symbol flags |

The low verified and exact-locator counts are disclosed limitations, not hidden deficiencies. They define the remaining curation work and prevent the snapshot from being presented as a fully verified training set.

The parser pilot's scoped source checks found 28/28 numeric cells correct in P3HT Table 1 and 14/14 measurement values correct in SI Table S3, but only 3/6 exact cells in d0tc Table 2 because of reordered or surplus characters. Unit-prefix and exponent errors occurred across otherwise numerically correct paragraphs. All six documents had digital text layers; scanned-document performance and manual correction time remain unmeasured. See `evaluation/parser_pilot.json` for per-document evidence and limitations.

## Agent and Skill evaluation

### Comparative-effect status

No controlled experiment has yet measured performance against a blank Agent, a short prompt or another public SKILL. Accordingly, this README does **not** claim a percentage improvement for any of those comparisons. Snapshot counts, test counts and the DPP audit demonstrate implemented coverage and behavior, not comparative Agent accuracy.

### Controlled comparison protocol

Use the same model, tool permissions, source documents and time budget for every arm. Build an expert-reviewed answer key before running the comparison, include the P3HT condition-check and DPP peak-audit cases, and run each arm at least three times.

| Arm | Configuration | Current result |
| --- | --- | --- |
| Agent + Workbench | Access to the observation registry, evidence views, pairing rules and quality gates | Not yet measured |
| Blank Agent | No SKILL and no Workbench access | Not yet measured |
| Simple prompt | Only: “Use the supplied papers. Preserve values, units, conditions and source locators. Do not pair measurements unless specimen and measurement conditions are compatible.” | Not yet measured |
| Public domain SKILL | A documented thermoelectric research SKILL under the same task and tool constraints | Not yet measured |

Report material/value/unit accuracy, DOI and exact-locator accuracy, condition completeness, pairing precision, unsupported-inference rate, completion time and human-correction time. Publish both absolute percentage-point changes and relative gains, together with run-level variability. A result should not count as correct when it reaches the right number through unsupported specimen or condition matching.

The local evaluation contract and run-level CSV are provided in `evaluation/`. Five evidence-supported tasks are defined; the remaining seven tasks still require expert gold answers, and the run table is intentionally empty. `scripts/score_agent_evaluation.py` retains failed runs and compares arms using task-cluster bootstrap intervals rather than treating repeated runs as independent tasks.

### Public comparators and functional distinction

The following public projects were reviewed for scope. This is not a performance ranking; GitHub stars and skill counts do not measure accuracy on this Workbench's tasks.

| Project | Documented scope | Distinction of this Workbench |
| --- | --- | --- |
| [Research-Claw: research-thermoelectric-semiconductors](https://github.com/wentorai/Research-Claw/blob/5015be7a72387098f122cb3e7cc4aae32714d4fa/profiles/fixtures/thermoelectric-user-a/skills/research-thermoelectric-semiconductors/SKILL.md) | Thermoelectric research framing, literature audits, experiment design and device translation | Adds a persistent observation-level registry, explicit review states and interactive source-linked measurement exploration |
| [MatClaw: transport-properties](https://github.com/bjzgcai/MatClaw/blob/ad003aee683380118ebed926eeb5daa34bd94c7d/container/skills/transport-properties/SKILL.md) | DFT and BoltzTraP2 electronic-transport workflows | Curates literature measurements and their provenance rather than performing first-principles transport calculations |
| [thermoelectric-gen](https://github.com/MP-AI-20/mechanical-engineering-skills/blob/50434c7cdfe93d132534b7375a4c1d2d81d5029d/skills/thermoelectric-gen/SKILL.md) | TEG equations, module characterization and waste-heat system design | Focuses on organic-material observations, sample conditions and literature evidence rather than device sizing |
| [K-Dense scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills) | Broad scientific-agent skill and database catalog | A general reference rather than a like-for-like organic thermoelectric literature-curation baseline |

The main functional innovation is the integration of observation-level provenance, condition-aware pairing, review states and interactive inspection in one persistent domain Workbench. Quantitative superiority over these projects remains unmeasured.

## Workbench tour

<details>
<summary>Play the Workbench tour</summary>

<picture>
  <source media="(prefers-reduced-motion: no-preference)" srcset="docs/workbench-tour.gif">
  <img src="docs/guide/source-library.png" alt="Workbench tour through source registration, polymer and structure evidence, and conductivity–Seebeck filtering.">
</picture>

</details>

## Workbench functions

[Source Library](#source-library) · [Polymer Registry](#polymer-registry) · [Structure Registry](#structure-registry) · [Property Matrix](#property-matrix) · [Science QA](#science-qa)

### Source Library

**Register the paper behind a P3HT measurement.** Save the PDF from the linked publisher record, add it in **Source Library**, and select **Parse after registration**. The local Workbench records a file hash and prepares page text and a figure inventory for review. [Example paper DOI](https://doi.org/10.1021/acsami.3c15651)

![Vector illustration of the Add a paper form showing file selection and the Parse after registration option.](docs/readme/source-registration.svg)

#### Import a completed Bohr PDF parse

A completed Bohr parse can be imported without submitting another task or incurring another charge. Save both the submission response and the successful result with `objects` and `pages_dict`, then run:

```powershell
.\.venv\Scripts\python.exe -m paperwork import-bohr <paper-id> --version-id <version-id> --submission path\to\submission.json --result path\to\result.json
```

The importer verifies the registered PDF hash and response token, preserves both raw responses, converts zero-based page indices to PDF page numbers, and writes semantic objects, tables and advisory scientific-symbol checks into the local normalized layer. Everything enters `pending_source_review`; import never marks an observation verified. Use `--refresh-derived` only to regenerate derived files after an importer fix—the two raw responses are never overwritten. In Source Library, **Bohr review** opens the imported text, tables and per-page risk flags beside original-page renders without replacing the default PyMuPDF document.

### Polymer Registry

**Find P3HT by its abbreviation, full name, or material ID.** Open a measurement to see which sample and processing conditions it describes. The current P3HT candidate is also a worked source-conflict example.

| Field | Example record |
| --- | --- |
| Material | Poly(3-hexylthiophene) · P3HT · `poly:p3ht` |
| Current candidate | 222 S cm⁻¹ at 303 K; Seebeck 53.1 µV K⁻¹; FeCl₃/SEBS conditions |
| Source-table evidence | SI Table S3, PDF page 6 / printed S6: “P3HT-TCB treated” has 221.5 S cm⁻¹ and 53.1 µV K⁻¹, cited as Reference 4 |
| This-work table row | “P3HT/SEBS/FeCl₃” instead reports 140.9 S cm⁻¹ and 60.6 µV K⁻¹ |
| Review state | **Open critical source conflict**; see `data/curation/source_issues.json` |

The 222/53.1 candidate must not be treated as a verified FeCl₃/SEBS measurement until the cited Qu et al. (2016) source and the material-condition mapping have been reviewed. [Citing paper DOI](https://doi.org/10.1021/acsami.3c15651)

### Structure Registry

**Inspect the P3HT repeat unit.** The two attachment points mark polymer-chain connections. The structure record includes its machine-readable representation and review state.

<img src="docs/explorer/depictions/structure-poly-p3ht-9109702b8d.svg" width="300" alt="P3HT repeat unit with two polymer-chain attachment points and a hexyl side chain.">

| Field | Value |
| --- | --- |
| Canonical SMILES | `*c1cc(CCCCCC)c(*)s1` |
| Source type | Expert curated |
| Review status | Pending literature verification |

### Property Matrix

**Compare conductivity and Seebeck for DPP materials.** In the plot window, enter `DPP` under **Material search** and use **Pair evidence** to inspect condition matches or exclusions. Same-record candidates support exploration. Matches require explicitly compatible source-supported conditions, with specimen identity tracked separately. The captured views below show the original record-level grouping with shared axis limits and paper marker styles.

![Focused Workbench scatter plot for the 36 DPP candidates. Horizontal axis is conductivity in S per centimetre and vertical axis is Seebeck in microvolts per kelvin.](docs/readme/transport-dpp.svg)

<details>
<summary>See all 226 original pair candidates</summary>

![The same Workbench plot before the DPP filter is applied.](docs/readme/transport-all.svg)

</details>

#### Workbench preview

The **Property Matrix** also covers power factor, thermal conductivity, and ZT where reported. The [interactive snapshot summary](https://yogi01x.github.io/organic-thermoelectric-database/#data-explorer) reports DOI, exact locator and sample-condition coverage, alongside pair-evidence counts.

<details>
<summary>View transport and property coverage plots</summary>

![Three-panel database preview showing paired transport measurements, the reported power-factor distribution, and numerical coverage by property.](docs/database-preview.svg)

*a, Paired conductivity–Seebeck measurements. b, Reported power-factor distribution. c, Numerical coverage by property. Counts describe the plotted subset.*

</details>

### Science QA

**Check whether the P3HT candidate supports a power-factor calculation.** The current candidate records conductivity at **303 K** and Seebeck **53.1 µV K⁻¹**, but the source review now identifies a material-label and cited-source conflict. Do not calculate a verified power factor or reuse the FeCl₃/SEBS conditions until that conflict is resolved. [Review the citing paper](https://doi.org/10.1021/acsami.3c15651)

<details>
<summary>See a worked power-factor check and digitization review</summary>

- **Illustrative calculation.** At σ = 100 S cm⁻¹ and S = 50 µV K⁻¹, σS² = 25 µW m⁻¹ K⁻². A reported 0.025 µW m⁻¹ K⁻² would trigger a unit and source check.
- **Digitization review.** Where available in the local Workbench, compare recovered points with the original plot and verify the axis calibration and sample mapping.
- **Reuse.** Inspect observations, structures and transport pairs with their available provenance in the [interactive explorer](https://yogi01x.github.io/organic-thermoelectric-database/#data-explorer); standalone data downloads are not provided.

</details>

## Evidence-preserving design principles

The workbench is built around a simple rule: a value is only useful when its origin and uncertainty remain visible. It therefore keeps separate:

- the material or material family;
- the sample or formulation used in a paper;
- the measurement and device geometry;
- the reported, digitized, inferred, or computed nature of a value; and
- the paper, figure, page, table, and review state supporting it.

The project is intentionally conservative. It does not infer an oxidation level, merge samples merely because their abbreviations match, or mark a digitized value or chemical structure as verified without human review.

## Architecture and data layers

| Layer | Purpose | Typical location |
| --- | --- | --- |
| Raw | Immutable local source files or source registrations | `data/raw/` |
| Normalized | Page text, figures, tables, and Markdown-to-HTML reconstruction | `data/normalized/` |
| Curation | Human-maintained material families, structures, and extraction queues | `data/curation/` |
| Science | Materialized entities and observations for analysis | `data/science/` |
| QA | Parser, physics, digitization, and review prompts | `data/qa/`, `reports/` |
| Index | Optional DuckDB/full-text/vector projections | `index/` |

Markdown or Obsidian pages may be generated from these layers, but they are not the system of record.

### Structure-layer source vocabulary

Every machine-readable structure carries both `source_type` and `review_status`:

- `expert_curated`: a domain-informed candidate, not yet verified against the cited literature;
- `literature_extracted`: recovered from a paper structure image with a paper/figure/page/crop anchor;
- `paper_figure_crop`: the original structure crop is retained while encoding is pending.

Review states are `pending_literature_verification`, `verified`, and `rejected`. Verify and Reject update the structure registry at `data/curation/structures.json`.

## Quick start (PowerShell)

```powershell
cd "path\to\organic-thermoelectric-database"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[base,test]"
.\.venv\Scripts\python.exe -m paperwork doctor
.\.venv\Scripts\python.exe -m paperwork dashboard
```

Open `http://127.0.0.1:8765/workbench` for the compact overview, or `http://127.0.0.1:8765/` for the Source Library. From there use the links to the Polymer Registry, Structure Registry, Property Matrix, and Science QA views.

A fresh clone includes the curated structure registry and its illustrations. The full observation and source views require locally imported data.

To register a source without copying it:

```powershell
.\.venv\Scripts\python.exe -m paperwork ingest "E:\papers\paper.pdf"
```

Add `--copy` when the source should be copied into the local raw layer. Source files and normalized paper attachments are deliberately excluded from the Git repository; keep them in the local workspace and share only manifests, anchors, and approved demo exports.

## Rebuild the derived science layer

```powershell
$env:PYTHONPATH = "$PWD\src"
.\.venv\Scripts\python.exe scripts/depict_structures.py
.\.venv\Scripts\python.exe scripts/rebuild_science_layer.py
```

The importer retains the original value as `value_raw` and records parsing details in `value_parse_kind`, `value_low`, `value_high`, and `value_parse_flags`. Entries with multiple temperatures go to review with every reported temperature intact. Automatic `PF = S²σ` pairing requires matching records, geometry, method, and unambiguous temperature information.

The structure build performs `MolFromSmiles` validation, canonical-SMILES backfilling, and SVG rendering offline. Invalid records remain in the registry and are reported; they are never silently replaced with guessed structures.

## Tests and quality gates

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q src scripts
.\.venv\Scripts\python.exe scripts/validate_public_explorer.py
.\.venv\Scripts\python.exe scripts/render_readme_overview.py --check
```

Before sharing a curated release, run the observation validator and inspect the open QA queue. Plot values without a source crop, coordinate calibration, digitized file, and overlay check remain `not_started` or `page_only` rather than `verified`.

## Repository hygiene

This repository contains code, schemas, curated registries, and lightweight derived artifacts. Local PDF attachments, normalized page bundles, caches, logs, and machine-specific indexes are ignored by design. The local dashboard can still use those files when they are present in the workspace. This separation keeps the Git history reviewable and prevents accidental redistribution of copyrighted source documents or personal filesystem paths.

GitHub Pages presents a sanitized, literature-derived snapshot embedded in the interactive page. The browser receives the complete public snapshot for inspection. Run the local Workbench server on the loopback interface to keep its unauthenticated ingestion, parsing and review endpoints accessible only on your computer.

Upstream dataset attribution, the CC BY 4.0 license link, the changes notice and the non-endorsement statement are recorded in `NOTICE` and in the public interface's “Data sources, attribution & licensing” section.

## Project authorship, attribution and acknowledgements

### Project-authored implementation

The repository-specific observation model, material/sample separation, same-record pairing implementation, quality and review queues, interactive Workbench, public snapshot projection and validation scripts were developed for this project. “Project-authored” describes this implementation; it does not claim priority for thermoelectric equations or general principles of evidence-aware research.

### Third-party data, papers and software

- **HORATES_ITN (2025)** is the upstream dataset: *Database of Thermoelectric Data for Organic p- and n-Type Materials*, v02, [Zenodo DOI](https://doi.org/10.5281/zenodo.14866868), licensed under **CC BY 4.0**. The Workbench normalizes and projects these records, adds review and pairing layers, and includes independently curated records. This adaptation is not endorsed by HORATES; see [NOTICE](NOTICE).
- **Min et al.** authored the DPP source paper linked to the ten-point figure audit, [DOI](https://doi.org/10.1002/adfm.202212825). The source measurements and figure belong to the original work; the Workbench adds a separately labeled digitization and comparison audit.
- **[RDKit](https://github.com/rdkit/rdkit?tab=BSD-3-Clause-1-ov-file)** is the third-party cheminformatics library used for structure validation, canonicalization and depiction. Its authors and license remain distinct from this project's software license.
- Original research articles and supplementary files retain their respective rights. Available DOI links are provided; source PDFs and normalized source bundles are not redistributed.

No external Agent SKILL code or text is bundled in this repository. The public comparator projects listed above were reviewed for scope and attribution only. Development support included the **Bohr platform (Bohrium)** for scientific computing, data processing, validation and reproducible analysis, together with a shared Bohrium/Kimi workflow review. The project remains responsible for its code, curation decisions and scientific interpretation.

## Development priorities

1. Complete the five-paper structure-extraction pilot with ChemScraper/DECIMER candidates and manual verification.
2. Add figure crops, calibration metadata, digitized point files, and original-plot overlays as first-class evidence objects.
3. Add structure-aware similarity search while keeping exact material, sample, and family levels distinct.
4. Build uncertainty-aware transport analysis and physics-informed descriptors before attempting inverse design.
5. Execute the controlled blank-Agent, simple-prompt and public-SKILL comparisons before reporting quantitative uplift.

## License

The software in this repository is released under the MIT License. Source papers, supplementary files, and third-party datasets retain their original licenses and are not relicensed by this project.
