import copy
import importlib.util
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "import_oecheck_reviewed", ROOT / "scripts" / "import_oecheck_reviewed.py"
)
oecheck = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(oecheck)


def synthetic_row(**changes):
    estimate = {
        "estimate_id": "synthetic-estimate-a",
        "quantity": "synthetic-conductance",
        "value": 0.02,
        "unit": "S",
        "method": "synthetic-linear-fit",
        "eligible": True,
        "assumptions": ["synthetic four-terminal geometry"],
        "valid_window": {"voltage_V": [-0.1, 0.1]},
        "uncertainty": {"standard_error": 0.001},
        "caveat": "Synthetic fixture only.",
        "as_reported": 0.04,
    }
    row = {
        "record_id": "synthetic-record-a",
        "source": {
            "doi": "10.0000/synthetic-fixture",
            "material": "synthetic-material",
        },
        "technique": "synthetic-four-terminal",
        "verdict": "CAUTION",
        "reported": {
            "quantity": "synthetic-conductance",
            "value": 0.04,
            "unit": "S",
        },
        "estimates": [
            estimate,
            {
                "estimate_id": "synthetic-estimate-b",
                "quantity": "synthetic-conductance",
                "value": 0.03,
                "unit": "S",
                "method": "synthetic-two-point-fit",
                "eligible": False,
                "assumptions": [],
                "valid_window": None,
                "uncertainty": None,
                "caveat": "Not eligible for correction.",
                "as_reported": None,
            },
        ],
        "corrected": copy.deepcopy(estimate),
        "check_ids": ["synthetic-check-geometry", "synthetic-check-contact"],
        "package": {
            "name": "OECheck",
            "version": "1.0.0",
            "framework": "synthetic-framework",
        },
        "provenance": {
            "input_sha256": "a" * 64,
            "ruleset_version": "synthetic-ruleset-1",
            "reviewer_assertion": "synthetic-upstream-review",
        },
        "review_status": "approved",
    }
    row.update(changes)
    return row


def producer_shaped_row():
    """Synthetic FET row with the exact shape emitted by oecheck.pipeline."""
    return {
        "record_id": "synthetic_fet_linear",
        "source": {
            "generator": "GCA constant mobility, no contact resistance; mu=3.4 cm2/Vs",
            "location": "examples/record_2p.json",
            "type": "synthetic",
        },
        "technique": "fet_2p",
        "verdict": "PASS",
        "reported": {
            "method": "synthetic ground truth",
            "quantity": "mobility",
            "value_cm2_Vs": 3.4,
        },
        "estimates": [
            {
                "estimate_id": "fet.2p_linear_apparent",
                "quantity": "mobility",
                "value": 3.4000000000000004,
                "unit": "cm2_Vs",
                "method": "2P_linear_fit",
                "eligible": False,
                "assumptions": [],
                "valid_window": {"drain_V": -0.3, "gate_V": [-100.0, -10.0]},
                "uncertainty": None,
                "caveat": "Apparent mobility; not a contact correction.",
                "as_reported": 3.4,
            },
            {
                "estimate_id": "fet.2p_effective",
                "quantity": "effective_mobility",
                "value": 3.4000000000000004,
                "unit": "cm2_Vs",
                "method": "2P_linear_fit_x_reliability",
                "eligible": True,
                "assumptions": ["GCA", "explicit accumulation and deep-linear window"],
                "valid_window": {"drain_V": -0.3, "gate_V": [-100.0, -10.0]},
                "uncertainty": None,
                "caveat": (
                    "Reliability-adjusted effective mobility, not intrinsic or "
                    "contact-corrected mobility."
                ),
                "as_reported": 3.4,
            },
        ],
        "corrected": None,
        "check_ids": [
            "fet.gca",
            "fet.curves",
            "fet.geometry_risk",
            "fet.reporting",
            "fet.deep_linear",
            "fet.reliability_factor",
            "fet.linear_saturation_consistency",
            "fet.bias_dependence",
        ],
        "package": {
            "name": "fetcheck",
            "version": "0.2.1",
            "framework": "Zhang 2025 aelm.202400924 / Choi 2018 nmat5035",
        },
        "provenance": {
            "input_sha256": "cb79f0762f5407f4224a746d6fea1c11a988766be77b3663365c217f33727856",
            "ruleset_version": "0.2.1",
            "configuration": {
                "carrier_type": "hole",
                "fit_range_lin": [-100, -10],
                "gca_valid": True,
                "model_evidence": "Synthetic GCA generator, exact by construction.",
                "vth_V": 0.0,
            },
        },
        "review_status": "rejected",
    }


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
        newline="\n",
    )


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def store(tmp_path):
    input_path = tmp_path / "reviewed.jsonl"
    sidecar_path = tmp_path / "qa" / "oecheck_reliability_reports.jsonl"
    observations_path = tmp_path / "science" / "horates_observations.jsonl"
    observations = [
        {
            "observation_id": "synthetic-observation-a",
            "record_id": "synthetic-record-a",
            "property_id": "synthetic-property",
        },
        {
            "observation_id": "synthetic-observation-other",
            "record_id": "synthetic-record-other",
            "source": {"doi": "10.0000/synthetic-fixture"},
            "sample": {"polymer": "synthetic-material"},
            "property_id": "synthetic-conductance",
        },
    ]
    write_jsonl(observations_path, observations)
    return input_path, sidecar_path, observations_path


def run_import(input_path, sidecar_path, observations_path, **kwargs):
    return oecheck.import_reports(
        input_path,
        sidecar_path=sidecar_path,
        observations_path=observations_path,
        **kwargs,
    )


def test_schema_has_exact_eleven_root_fields_and_valid_draft():
    schema = json.loads(
        (ROOT / "schemas" / "oecheck_reviewed_export.schema.json").read_text(encoding="utf-8")
    )
    Draft202012Validator.check_schema(schema)
    assert schema["additionalProperties"] is False
    assert tuple(schema["required"]) == oecheck.INPUT_FIELDS
    assert set(schema["properties"]) == set(oecheck.INPUT_FIELDS)
    assert schema["properties"]["verdict"]["enum"] == [
        "PASS",
        "CAUTION",
        "UNRELIABLE",
        "INSUFFICIENT DATA",
        "NOT APPLICABLE",
        "INVALID DATA",
        "ERROR",
    ]
    Draft202012Validator(schema).validate(synthetic_row())


@pytest.mark.parametrize(
    "verdict",
    ["PASS", "CAUTION", "UNRELIABLE", "INSUFFICIENT DATA", "NOT APPLICABLE", "INVALID DATA", "ERROR"],
)
def test_all_oecheck_verdicts_are_accepted(store, verdict):
    input_path, sidecar_path, observations_path = store
    row = synthetic_row(verdict=verdict, corrected=None)
    write_jsonl(input_path, [row])

    result = run_import(input_path, sidecar_path, observations_path, dry_run=True)

    assert result["would_append"] == 1
    assert not sidecar_path.exists()


def test_import_preserves_export_and_links_only_exact_record_id(store):
    input_path, sidecar_path, observations_path = store
    row = synthetic_row()
    write_jsonl(input_path, [row])
    observation_bytes = observations_path.read_bytes()

    result = run_import(input_path, sidecar_path, observations_path)

    assert result["appended"] == 1
    assert result["linked_record_rows"] == 1
    assert result["canonical_observations_modified"] is False
    assert result["review_authenticated"] is False
    stored = read_jsonl(sidecar_path)[0]
    assert {field: stored[field] for field in oecheck.INPUT_FIELDS} == row
    assert set(stored) == set(oecheck.INPUT_FIELDS) | {"linkage"}
    assert stored["linkage"] == {
        "status": "linked",
        "scope": "record_only",
        "matched_record_id": "synthetic-record-a",
        "observation_link_established": False,
    }
    assert "observation_id" not in stored
    assert "property_id" not in stored
    assert observations_path.read_bytes() == observation_bytes


def test_real_producer_shaped_row_is_accepted_and_preserved_without_observation_store(store):
    input_path, sidecar_path, _ = store
    row = producer_shaped_row()
    write_jsonl(input_path, [row])

    result = run_import(input_path, sidecar_path, None)

    assert result["appended"] == 1
    assert result["observation_store_available"] is False
    stored = read_jsonl(sidecar_path)[0]
    assert {field: stored[field] for field in oecheck.INPUT_FIELDS} == row
    assert stored["verdict"] == "PASS"
    assert stored["record_id"] == "synthetic_fet_linear"
    assert stored["estimates"][1]["valid_window"] == {
        "drain_V": -0.3,
        "gate_V": [-100.0, -10.0],
    }
    assert stored["estimates"][1]["as_reported"] == 3.4
    assert stored["linkage"]["reason"] == "observation_store_unavailable"


@pytest.mark.parametrize("field", ["source", "reported"])
def test_source_and_reported_may_be_null(store, field):
    input_path, sidecar_path, observations_path = store
    row = synthetic_row(corrected=None, **{field: None})
    write_jsonl(input_path, [row])

    result = run_import(input_path, sidecar_path, observations_path)

    assert result["appended"] == 1
    assert read_jsonl(sidecar_path)[0][field] is None


def test_unmatched_record_id_is_explicitly_unlinked_without_doi_join(store):
    input_path, sidecar_path, observations_path = store
    unmatched = synthetic_row(record_id="synthetic-record-not-present", corrected=None)
    write_jsonl(input_path, [unmatched])

    run_import(input_path, sidecar_path, observations_path)

    stored = read_jsonl(sidecar_path)[0]
    assert stored["linkage"]["status"] == "unlinked"
    assert stored["linkage"]["reason"] == "record_id_not_found"
    assert stored["linkage"]["scope"] == "record_only"
    assert stored["linkage"]["matched_record_id"] is None


@pytest.mark.parametrize("record_id", [None, "", 0, []])
def test_null_empty_and_nonstring_record_ids_are_rejected(store, record_id):
    input_path, sidecar_path, observations_path = store
    write_jsonl(input_path, [synthetic_row(record_id=record_id, corrected=None)])

    with pytest.raises(oecheck.OECheckImportError, match="schema validation"):
        run_import(input_path, sidecar_path, observations_path)

    assert not sidecar_path.exists()


def test_missing_observation_store_is_unlinked_not_an_error(store):
    input_path, sidecar_path, observations_path = store
    write_jsonl(input_path, [synthetic_row(corrected=None)])
    observations_path.unlink()

    result = run_import(input_path, sidecar_path, observations_path)

    assert result["observation_store_available"] is False
    stored = read_jsonl(sidecar_path)[0]
    assert stored["linkage"]["status"] == "unlinked"
    assert stored["linkage"]["reason"] == "observation_store_unavailable"


@pytest.mark.parametrize(
    "content",
    [
        b'{"record_id":',
        b"\xff\xfe",
        b"\n",
        b'{"record_id":"duplicate","record_id":"again"}',
    ],
    ids=["malformed-json", "invalid-utf8", "blank-row", "duplicate-object-key"],
)
def test_strict_jsonl_rejections_leave_observation_bytes_unchanged(store, content):
    input_path, sidecar_path, observations_path = store
    input_path.write_bytes(content)
    observation_bytes = observations_path.read_bytes()

    with pytest.raises(oecheck.OECheckImportError):
        run_import(input_path, sidecar_path, observations_path)

    assert not sidecar_path.exists()
    assert observations_path.read_bytes() == observation_bytes


@pytest.mark.parametrize("number", [float("nan"), float("inf"), float("-inf")])
def test_nested_nonfinite_numbers_are_rejected(store, number):
    input_path, sidecar_path, observations_path = store
    row = synthetic_row()
    row["source"]["nested"] = [{"number": number}]
    write_jsonl(input_path, [row])

    with pytest.raises(oecheck.OECheckImportError, match="non-finite|malformed"):
        run_import(input_path, sidecar_path, observations_path)

    assert not sidecar_path.exists()


def test_overflow_to_infinity_is_rejected_recursively(store):
    input_path, sidecar_path, observations_path = store
    content = json.dumps(synthetic_row()).replace(
        '"material": "synthetic-material"', '"material": 1e999'
    )
    input_path.write_text(content, encoding="utf-8")

    with pytest.raises(oecheck.OECheckImportError, match="non-finite"):
        run_import(input_path, sidecar_path, observations_path)

    assert not sidecar_path.exists()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("verdict", "pass"),
        ("verdict", "warn"),
        ("verdict", "fail"),
        ("verdict", "inconclusive"),
        ("verdict", "unclassified"),
        ("review_status", "pending"),
        ("review_status", "verified"),
    ],
)
def test_verdict_and_review_enums_fail_closed(store, field, value):
    input_path, sidecar_path, observations_path = store
    write_jsonl(input_path, [synthetic_row(**{field: value})])

    with pytest.raises(oecheck.OECheckImportError, match="schema validation"):
        run_import(input_path, sidecar_path, observations_path)

    assert not sidecar_path.exists()


@pytest.mark.parametrize(
    ("section", "field"),
    [
        ("package", "name"),
        ("package", "version"),
        ("package", "framework"),
        ("provenance", "input_sha256"),
        ("provenance", "ruleset_version"),
    ],
)
def test_required_package_and_provenance_members(store, section, field):
    input_path, sidecar_path, observations_path = store
    row = synthetic_row()
    del row[section][field]
    write_jsonl(input_path, [row])

    with pytest.raises(oecheck.OECheckImportError, match="schema validation"):
        run_import(input_path, sidecar_path, observations_path)

    assert not sidecar_path.exists()


@pytest.mark.parametrize(
    "field",
    [
        "estimate_id",
        "quantity",
        "value",
        "unit",
        "method",
        "eligible",
        "assumptions",
        "valid_window",
        "uncertainty",
        "caveat",
        "as_reported",
    ],
)
def test_estimates_require_every_oecheck_field(store, field):
    input_path, sidecar_path, observations_path = store
    row = synthetic_row(corrected=None)
    del row["estimates"][0][field]
    write_jsonl(input_path, [row])

    with pytest.raises(oecheck.OECheckImportError, match="schema validation"):
        run_import(input_path, sidecar_path, observations_path)

    assert not sidecar_path.exists()


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), "0.02", None, True])
def test_estimate_value_must_be_a_finite_number(store, value):
    input_path, sidecar_path, observations_path = store
    row = synthetic_row(corrected=None)
    row["estimates"][0]["value"] = value
    write_jsonl(input_path, [row])

    with pytest.raises(oecheck.OECheckImportError, match="non-finite|malformed|schema validation"):
        run_import(input_path, sidecar_path, observations_path)

    assert not sidecar_path.exists()


def test_input_hash_must_be_a_lowercase_sha256(store):
    input_path, sidecar_path, observations_path = store
    row = synthetic_row()
    row["provenance"]["input_sha256"] = "A" * 64
    write_jsonl(input_path, [row])

    with pytest.raises(oecheck.OECheckImportError, match="schema validation"):
        run_import(input_path, sidecar_path, observations_path)

    assert not sidecar_path.exists()


@pytest.mark.parametrize("identifier", ["check_ids", "estimates"])
def test_check_and_estimate_ids_must_be_unique_within_a_row(store, identifier):
    input_path, sidecar_path, observations_path = store
    row = synthetic_row(corrected=None)
    if identifier == "check_ids":
        row["check_ids"][1] = row["check_ids"][0]
    else:
        duplicate = copy.deepcopy(row["estimates"][1])
        duplicate["estimate_id"] = row["estimates"][0]["estimate_id"]
        row["estimates"].append(duplicate)
    write_jsonl(input_path, [row])

    with pytest.raises(oecheck.OECheckImportError):
        run_import(input_path, sidecar_path, observations_path)

    assert not sidecar_path.exists()


@pytest.mark.parametrize(
    "correction_kind",
    ["rejected_nonnull", "ineligible", "changed_estimate", "other_row_estimate"],
)
def test_correction_must_be_approved_and_exactly_match_same_row_eligible_estimate(
    store, correction_kind
):
    input_path, sidecar_path, observations_path = store
    row = synthetic_row()
    if correction_kind == "rejected_nonnull":
        row["review_status"] = "rejected"
    elif correction_kind == "ineligible":
        row["corrected"] = copy.deepcopy(row["estimates"][1])
    elif correction_kind == "changed_estimate":
        row["corrected"]["value"] = 0.021
    else:
        row["corrected"] = {
            "estimate_id": "estimate-from-another-row",
            "eligible": True,
            "value": 0.02,
        }
    write_jsonl(input_path, [row])
    observation_bytes = observations_path.read_bytes()

    with pytest.raises(oecheck.OECheckImportError):
        run_import(input_path, sidecar_path, observations_path)

    assert not sidecar_path.exists()
    assert observations_path.read_bytes() == observation_bytes


def test_approved_without_correction_and_rejected_with_null_are_valid(store):
    input_path, sidecar_path, observations_path = store
    approved = synthetic_row(corrected=None)
    rejected = synthetic_row(
        review_status="rejected",
        corrected=None,
        package={"name": "OECheck", "version": "1.0.1", "framework": "synthetic-framework"},
    )
    write_jsonl(input_path, [approved, rejected])

    result = run_import(input_path, sidecar_path, observations_path)

    assert result["appended"] == 2
    assert [row["review_status"] for row in read_jsonl(sidecar_path)] == ["approved", "rejected"]


def test_history_is_idempotent_appends_versions_and_rejects_conflicts(store):
    input_path, sidecar_path, observations_path = store
    original = synthetic_row()
    write_jsonl(input_path, [original])
    run_import(input_path, sidecar_path, observations_path)
    initial_bytes = sidecar_path.read_bytes()
    observation_bytes = observations_path.read_bytes()

    repeated = run_import(input_path, sidecar_path, observations_path)
    assert repeated["appended"] == 0
    assert repeated["identical"] == 1
    assert sidecar_path.read_bytes() == initial_bytes

    new_version = synthetic_row(
        package={"name": "OECheck", "version": "2.0.0", "framework": "synthetic-framework"}
    )
    write_jsonl(input_path, [new_version])
    versioned = run_import(input_path, sidecar_path, observations_path)
    assert versioned["appended"] == 1
    assert versioned["history_rows"] == 2
    versioned_bytes = sidecar_path.read_bytes()

    conflict = copy.deepcopy(original)
    conflict["reported"]["value"] = 99
    write_jsonl(input_path, [conflict])
    with pytest.raises(oecheck.OECheckImportError, match="conflicting content"):
        run_import(input_path, sidecar_path, observations_path)
    assert sidecar_path.read_bytes() == versioned_bytes
    assert observations_path.read_bytes() == observation_bytes


def test_identical_duplicate_rows_in_one_input_are_idempotent(store):
    input_path, sidecar_path, observations_path = store
    row = synthetic_row()
    write_jsonl(input_path, [row, copy.deepcopy(row)])

    result = run_import(input_path, sidecar_path, observations_path)

    assert result["input_rows"] == 2
    assert result["appended"] == 1
    assert result["identical"] == 1
    assert len(read_jsonl(sidecar_path)) == 1


def test_invalid_later_row_leaves_existing_sidecar_and_observations_unchanged(store):
    input_path, sidecar_path, observations_path = store
    write_jsonl(input_path, [synthetic_row()])
    run_import(input_path, sidecar_path, observations_path)
    sidecar_bytes = sidecar_path.read_bytes()
    observation_bytes = observations_path.read_bytes()

    valid_new_version = synthetic_row(
        package={"name": "OECheck", "version": "2.0.0", "framework": "synthetic-framework"}
    )
    invalid = synthetic_row(
        package={"name": "OECheck", "version": "3.0.0", "framework": "synthetic-framework"},
        corrected=None,
    )
    invalid["check_ids"] = ["duplicate", "duplicate"]
    write_jsonl(input_path, [valid_new_version, invalid])

    with pytest.raises(oecheck.OECheckImportError):
        run_import(input_path, sidecar_path, observations_path)

    assert sidecar_path.read_bytes() == sidecar_bytes
    assert observations_path.read_bytes() == observation_bytes


def test_sidecar_cannot_alias_observation_store(store):
    input_path, sidecar_path, observations_path = store
    write_jsonl(input_path, [synthetic_row()])
    observation_bytes = observations_path.read_bytes()

    with pytest.raises(oecheck.OECheckImportError, match="must not overwrite"):
        run_import(input_path, observations_path, observations_path)

    assert observations_path.read_bytes() == observation_bytes
    assert not sidecar_path.exists()


def test_atomic_replace_failure_preserves_target_and_removes_temporary(store, monkeypatch):
    input_path, sidecar_path, observations_path = store
    write_jsonl(input_path, [synthetic_row()])
    run_import(input_path, sidecar_path, observations_path)
    sidecar_bytes = sidecar_path.read_bytes()
    observation_bytes = observations_path.read_bytes()
    write_jsonl(
        input_path,
        [synthetic_row(package={"name": "OECheck", "version": "2", "framework": "synthetic"})],
    )

    def fail_replace(source, target):
        raise OSError("synthetic replace failure")

    monkeypatch.setattr(oecheck.os, "replace", fail_replace)
    with pytest.raises(OSError, match="synthetic replace failure"):
        run_import(input_path, sidecar_path, observations_path)

    assert sidecar_path.read_bytes() == sidecar_bytes
    assert observations_path.read_bytes() == observation_bytes
    assert list(sidecar_path.parent.glob("*.tmp")) == []


def test_dry_run_validates_without_creating_sidecar(store):
    input_path, sidecar_path, observations_path = store
    write_jsonl(input_path, [synthetic_row()])

    result = run_import(input_path, sidecar_path, observations_path, dry_run=True)

    assert result["would_append"] == 1
    assert result["appended"] == 0
    assert not sidecar_path.exists()
