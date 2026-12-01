import csv
from decimal import Decimal
from pathlib import Path


def test_demo_power_factor_and_review_flags():
    path = Path(__file__).resolve().parents[1] / "docs" / "demo" / "example-measurements.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        records = list(csv.DictReader(stream))

    assert [record["sample_id"] for record in records] == ["A", "B", "C"]
    for record in records:
        assert record["data_origin"] == "synthetic_demo"
        sigma = Decimal(record["conductivity_S_cm"])
        seebeck = Decimal(record["seebeck_uV_K"])
        recomputed = sigma * seebeck**2 * Decimal("0.0001")
        assert recomputed == Decimal(record["recomputed_pf_uW_m_K2"])
        matches = Decimal(record["reported_pf_uW_m_K2"]) == recomputed
        assert record["qa_flag"] == ("pf_consistent" if matches else "pf_inconsistent")
