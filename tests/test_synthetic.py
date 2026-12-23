"""The demonstration data is reproducible, fictional and complete enough to show each fault."""

import hashlib

import pytest

from remitcost import db
from remitcost.analysis import add_costs, comparable_amounts, quality_counts
from remitcost.cli import main
from remitcost.ingest import import_csv
from remitcost.synthetic import generate_csv, write_demo

EXPECTED_SHA256 = "874be14736da8f2e1c118bba9c1e9e025cc443333a1ff47a009d88e35e356d5a"


@pytest.fixture
def demo(conn, tmp_path):
    result = import_csv(conn, write_demo(tmp_path))
    assert result.rejected == result.duplicate == 0
    return add_costs(db.fetch_observations(conn, "synthetic"))


def test_same_bytes_on_every_run_and_python_version():
    assert hashlib.sha256(generate_csv().encode()).hexdigest() == EXPECTED_SHA256
    assert generate_csv(seed=1) != generate_csv()


def test_six_months_of_fictional_daily_data(demo):
    assert demo["is_synthetic"].unique().tolist() == [1]
    assert demo["provider_name"].str.startswith("Demo ").all()
    assert demo["provider_id"].nunique() == 12
    assert (demo["observed_on"].min(), demo["observed_on"].max()) == ("2026-01-01", "2026-06-30")
    assert demo["observed_on"].nunique() == 181
    assert 4200 < len(demo) < 181 * 24
    assert comparable_amounts(demo, "outlay") == [500, 2000]
    assert demo["reference_rate_e6"].dropna().between(78_000_000, 82_000_000).all()


def test_each_planned_fault_is_detected(conn, demo):
    counts = quality_counts(demo, db.fetch_issues(conn, "synthetic"))
    found = counts.groupby("problem")["count"].sum()
    assert set(found.index) == {
        "expired_reference",
        "implausible_rate",
        "missing_fee",
        "missing_reference",
        "stale_reference",
    }
    assert found["implausible_rate"] == 4  # two slipped decimals, at two amounts each


def test_command_line_is_idempotent(tmp_path, capsys):
    database = ["--db", str(tmp_path / "new" / "demo.db")]
    assert main([*database, "demo"]) == 1
    assert "init" in capsys.readouterr().err
    assert main([*database, "init"]) == 0
    assert main([*database, "demo"]) == 0
    assert "0 rejected" in capsys.readouterr().out
    assert main([*database, "demo"]) == 0
    assert "nothing changed" in capsys.readouterr().out


def test_command_line_reports_rejected_rows_and_refused_files(tmp_path, write_csv, capsys):
    database = ["--db", str(tmp_path / "demo.db")]
    main([*database, "init"])
    path = write_csv({}, {"fee_aed": "21"})
    assert main([*database, "import", str(path)]) == 2
    assert "line 3: conflict (fee_fils)" in capsys.readouterr().out
    assert main([*database, "import", str(tmp_path / "absent.csv")]) == 1
    assert "error:" in capsys.readouterr().err


def test_demo_never_overwrites_a_file_with_other_content(tmp_path, capsys):
    database = ["--db", str(tmp_path / "x.db")]
    assert main([*database, "init"]) == 0
    for name in ("synthetic_demo.csv", "synthetic_demo.meta.toml"):
        mine = tmp_path / name
        mine.write_text("my own notes", encoding="utf-8")
        assert main([*database, "demo"]) == 1
        assert "It was not changed" in capsys.readouterr().err
        assert mine.read_text(encoding="utf-8") == "my own notes"
        assert len(list(tmp_path.iterdir())) == 2  # the database and this file
        mine.unlink()
    assert main([*database, "demo"]) == 0
    assert main([*database, "demo"]) == 0
