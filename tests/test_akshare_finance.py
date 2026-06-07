"""Tests for minimal AkShare finance query helpers."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = ROOT / "tools" / "finance" / "akshare_finance.py"

spec = importlib.util.spec_from_file_location("akshare_finance", MODULE_PATH)
akshare_finance = importlib.util.module_from_spec(spec)
assert spec is not None
assert spec.loader is not None
sys.modules[spec.name] = akshare_finance
spec.loader.exec_module(akshare_finance)

akshare_finance_query = akshare_finance.akshare_finance_query
records_from_dataframe = akshare_finance.records_from_dataframe


def test_records_from_dataframe_limits_rows() -> None:
    pytest.importorskip("pandas")
    import pandas as pd

    df = pd.DataFrame([{"name": "a"}, {"name": "b"}, {"name": "c"}])

    assert records_from_dataframe(df, limit=2) == [{"name": "a"}, {"name": "b"}]


def test_missing_akshare_returns_json_error() -> None:
    # This path is covered naturally in environments without akshare. In
    # environments with akshare installed, the integration test below is the
    # meaningful connectivity check.
    if importlib.util.find_spec("akshare") is not None:
        pytest.skip("akshare is installed")

    payload = json.loads(akshare_finance_query())

    assert payload["success"] is False
    assert payload["source"] == "akshare.stock_sse_summary"
    assert "AkShare is not installed" in payload["error"]


def test_stock_sse_summary_fetches_data_from_akshare() -> None:
    pytest.importorskip("akshare")

    module_path = json.dumps(str(MODULE_PATH))
    code = f"""
import importlib.util
import sys

module_path = {module_path}
spec = importlib.util.spec_from_file_location("akshare_finance", module_path)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

print(module.akshare_finance_query(limit=20))
"""

    try:
        completed = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("AkShare stock_sse_summary query timed out after 20 seconds")

    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)

    assert payload["success"] is True, payload.get("error")
    assert payload["source"] == "akshare.stock_sse_summary"
    assert payload["row_count"] > 0
    assert len(payload["records"]) > 0
