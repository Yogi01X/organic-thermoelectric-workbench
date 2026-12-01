# Controlled evaluation protocol

## Current state

This directory defines the local, private evaluation contract. `tasks.json` currently contains five evidence-supported tasks; seven additional tasks require expert-selected papers and gold answers before the twelve-task comparison can run. `run_results.csv` intentionally contains only a header: no controlled Agent uplift has been measured.

The five-paper parser pilot covers six documents and 62 pages. Its per-document hashes, tokens, counts, scoped accuracy checks and limitations are recorded in `parser_pilot.json`. All documents had digital text layers, so scanned-document performance is untested. Manual correction time has not been measured.

No external-user invitations, surveys or behavioural tracking are part of this phase.

## Fixed arms

Use `workbench`, `blank_agent`, `simple_prompt` and `public_skill`. Keep the model, source files, permissions and time budget fixed within a comparison. The simple-prompt text is the exact text recorded in the repository README. Record the public SKILL repository and immutable revision in the run notes before execution.

Build or review gold answers before inspecting arm outputs. Score outputs without revealing the arm to the reviewer where practical. A numerically correct answer does not count as evidence-valid when its specimen, condition or source assignment is unsupported.

## Run-level CSV

Record every attempted run, including failure and timeout. Do not delete unfavourable rows.

- `expected_record_count`: number of expert-defined required records.
- `evidence_valid_record_count`: records with correct material, value, unit, conditions and source locator, without unsupported pairing.
- `critical_unit_error_count`: wrong prefixes, signs, superscripts or scientifically consequential unit symbols.
- `unsupported_pairing_count` and `unsupported_inference_count`: claims not supported by the supplied evidence.
- `completion_seconds`: system execution time, excluding human correction.
- `human_correction_seconds`: measured reviewer correction time; do not estimate it from output length.
- `output_path`: local evidence path. It remains private and is not copied to Pages.

## Score

From the repository root:

```powershell
.\.venv\Scripts\python.exe scripts/score_agent_evaluation.py evaluation/run_results.csv --output-dir evaluation/results
```

The scorer produces `summary.csv` and `comparisons.csv`. The primary endpoint is the task-success rate: all required records must be evidence-valid and the run must contain no unsupported pairing or inference. The secondary endpoints include record-level valid rate and human correction time.

For arm differences, the script first averages repeated runs within each task, then resamples tasks with replacement. Repetitions are not treated as independent tasks. The default seed and bootstrap count are recorded in the comparison output. Two or twelve tasks provide pilot estimates rather than broad statistical evidence; expand the task set when intervals are too wide for the intended claim.

## Parser evaluation

Keep parser comparisons separate from Agent uplift. For each PDF, preserve the source hash, parser settings, Bohr token where applicable, raw response, extracted table/figure locators, symbol errors and measured correction time. Compare Bohr output with the existing local parser on the same file. Parser accuracy is not evidence that a complete Agent workflow is superior.

## Privacy

Evaluation outputs, raw responses and reviewer notes remain local. Publish only approved aggregate results. Never place source PDFs, full parsed articles, local paths, standalone observation exports or private record identifiers in `docs/`.
