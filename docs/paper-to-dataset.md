# Paper-to-dataset workflow

This document defines how a newly read paper can enter the Organic Thermoelectric Database without losing provenance or turning an assisted extraction into an unreviewed fact.

## Current capability and review boundary

The local **Source Library** accepts a PDF up to 100 MB, stores it under the raw source layer, computes its SHA-256 identity, reuses an identical registered source, and optionally runs the existing text and figure-inventory parser. Uploaded files remain on the local computer. Measurement records enter the science layer after review.

Text/table candidate generation, general-purpose figure digitization, and an assisted merge interface are separate extraction and curation steps. Their outputs remain candidates until a reviewer accepts them. The current Property Matrix can visualize observations already present in the canonical science layer; it is not an approval queue for arbitrary uploaded values.

The assistant may help interpret a paper, locate evidence, propose records, and run consistency checks. Unchecked values must not be learned as ground truth, and a missing material identity or sample condition must not be inferred merely to complete a row.

## 1. Register and read the source

1. Open **Source Library → Add a paper** and choose the article PDF or a supplementary PDF. Keep **Parse after registration** selected when text and page images are wanted immediately.
2. Record the paper, version and source identities returned by registration. The same file hash reuses the stored source record. A different version or supplement requires its own source identity.
3. Check bibliographic identity and DOI separately. Identical-file detection does not establish that two different files are different papers, and a file hash alone does not detect two PDFs representing the same DOI.
4. Inspect the parsed pages and figure inventory against the PDF. Parsing availability does not establish that a table cell, symbol, figure axis or footnote was interpreted correctly.

## 2. Create candidates from text, tables or figures

Every candidate should retain at least the following fields when applicable:

- source, paper and version IDs;
- material/entity ID and a separate sample ID;
- property ID, reported numeric value, original unit and original wording;
- sample composition, treatment or doping condition, measurement temperature, method and device geometry;
- source anchor: PDF page plus table cell, quotation, or figure and panel;
- extraction method (`reported_text`, `reported_table`, `digitized_figure`, or `derived`), extraction timestamp and reviewer state;
- uncertainty, qualifiers, and any reviewer decision or rejection reason.

A number read directly from prose or a table remains an author-reported observation. A number recovered from pixels is a digitized estimate even when the figure was created by the authors. A computed power factor is a derived observation and must not overwrite an independently reported power factor.

### Figure digitization package

When a value exists only in a plot, preserve the complete digitization package:

1. original source hash, page, figure and panel;
2. cropped source figure without altering the original PDF;
3. axis definitions, linear/logarithmic scales, calibration points and unit labels;
4. point coordinates and any series/style-to-sample mapping in CSV or JSON;
5. overlay comparing recovered points with the original figure;
6. coverage QA showing which panels and series were processed or omitted;
7. estimated digitization uncertainty and reviewer approval.

A rank or sequence axis is not a treatment time unless the paper defines it as such. Similarly, an optimized conductivity point and an optimized Seebeck point are not automatically a paired transport state.

## 3. Run evidence-aware checks

These checks identify questions for review; they do not silently repair the scientific record.

- **Duplicate source:** compare file hash, DOI and bibliographic metadata. Preserve distinct supplements and versions.
- **Material and sample identity:** resolve names and aliases to an existing entity or create an explicitly new candidate. Keep sample-level dopant, side chain, regioregularity, molecular weight and processing information when reported.
- **Structure:** compare the repeat-unit depiction and SMILES with the paper. A material abbreviation alone is insufficient to infer a side chain, linker configuration or dopant structure.
- **Source anchor:** verify the quoted text, table cell or figure panel against the source. An automatic text match is only a candidate locator.
- **Units and value types:** retain original units, approximations, ranges and uncertainty. Distinguish reported, digitized and derived values.
- **Conditions:** keep oxidation/doping time, vapor or solution exposure, temperature, atmosphere, measurement geometry and other reported state variables. Do not fill missing conditions from a related sample.
- **Condition-aware pairing:** pair conductivity and Seebeck coefficient only when the source supports the same material, sample and measurement state. Do not pair independent extrema or nearest values on a rank axis.
- **Arithmetic:** for a supported matching state, check the power factor using

$$
PF = S^2\sigma.
$$

Use consistent SI units during calculation, retain the reported power factor separately, and refer discrepancies for review rather than overwriting either observation.
- **Plausibility and coverage:** flag implausible magnitudes, sign changes, missing temperature, missing sample identity, partially digitized panels and unprocessed supplementary evidence. A flag is not itself a rejection.
- **Figure digitization:** inspect calibration, recovered points, overlay and panel/series coverage before accepting estimates.

## 4. Review, merge and rebuild

1. A reviewer accepts, edits or rejects each candidate and records the decision. Rejected candidates and their evidence remain available for audit rather than disappearing.
2. Only approved observations enter the canonical observation store. Preserve original reported values and units; place any normalized or derived value in its designated field with its method and review state.
3. Rebuild material projections, structure depictions, property matrices and QA reports from the canonical records. Do not hand-edit a derived view to make it agree with the intended result.
4. Compare the source manifest, observation diff, review history and QA output. Confirm that observation IDs remain unique and that unrelated observations, pairings and structure decisions did not change.
5. Run the test suite and a rebuild-idempotence check before treating the addition as complete:

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe scripts\rebuild_science_layer.py
Get-ChildItem -Path data\science\*_observations.jsonl -File | Get-FileHash -Algorithm SHA256
```

The canonical store is the scientific source of truth. Dashboard cards, plots, screenshots and guide scenes are derived presentations and must never be edited to introduce a measurement.

## Local and public deployments

PDF upload, source registration, parsing and review updates are local write operations. A static public deployment may contain the read-only guide and non-sensitive screenshots, but it cannot provide these local filesystem operations. Raw PDFs, supplementary files, private manifests, absolute local paths and unlicensed paper screenshots must not be published as guide assets.
