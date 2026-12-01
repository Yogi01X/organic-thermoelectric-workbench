# Condition-aware pairing review

This stage changes curation metadata, not reported numerical values. A shared nominal condition is not proof of a shared physical specimen.

- Canonical observations: **869**
- Observations with explicit scope-checked condition/pairing metadata: **9**
- Pairing statuses: **{'paired': 4, 'condition_incomplete': 2, 'independent_extrema': 3}**
- Retired legacy record-only PF checks: **1**
- Observations changed in this run: **9**

## Protected data

Observation IDs, property IDs, reported values, value_raw, units, samples, legacy conditions and source anchors are checked for equality before writing. The Min arithmetic check remains in `physical_checks` with `active=false`; its published values and earlier value-dispute review remain recoverable.

## Reviewer guidance

Do not interpret `pf_cross_extrema_pairing_excluded` as a declaration that the reported optimum is wrong. It indicates that the optimum must not be treated as one of three simultaneously measured values. `condition_incomplete` similarly blocks unsupported cross-property assembly rather than replacing published values with PF arithmetic.
## Min Figure 1d digitization

The independent calibrated extractions have a unique complete ordered 10-point match. Figure-derived estimates place the PF-maximum candidate at rank 08 (sigma = 100.45 S/cm, S = 187.09 microV/K, calculated PF = 351.60 microW/m/K^2), distinct from the conductivity-maximum candidate at rank 10 (sigma = 186.17 S/cm, S = 92.13 microV/K, calculated PF = 158.03 microW/m/K^2).
These values and the 6%/4%/6%/14% budgets are digitization-derived estimates, not authors' raw measurements or experimental error bars. Their artifacts and SHA-256 values are bound into the two observations' pairing_evidence records. The independent-extrema status remains, no doping time has been inferred, and no reported numeric value was overwritten.
