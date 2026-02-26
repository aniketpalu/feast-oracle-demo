#!/usr/bin/env python
"""
Test suite for the ibis-based Oracle Offline Store.

Tests:
  1. Oracle connection via ibis
  2. feast apply (register feature definitions)
  3. Historical feature retrieval (point-in-time join)
  4. Materialization (offline → online)
  5. Online feature retrieval
  6. pull_all_from_table_or_query (batch retrieval)
  7. Non-entity retrieval (date-range only, no entity_df)
  8. to_pyarrow (ibis native Arrow transfer)

Prerequisites:
  - Oracle DB accessible on localhost:1521 (port-forward or local)
  - Data loaded via: python load_data.py
  - Feast installed with Oracle support: pip install feast[oracle]

Usage:
    python test_oracle.py
"""

import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

SCRIPT_DIR = Path(__file__).parent
FEATURE_REPO_DIR = SCRIPT_DIR / "feature_repo"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def print_header(title: str):
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


def print_sub(title: str):
    print("\n" + "-" * 60)
    print(title)
    print("-" * 60)


# ---------------------------------------------------------------------------
# Test 1: Connection (via ibis)
# ---------------------------------------------------------------------------

def test_connection() -> bool:
    """Verify Oracle connectivity via ibis."""
    print_header("1. Testing Oracle Connection (via ibis)")

    try:
        import ibis

        con = ibis.oracle.connect(
            user="feast",
            password="feast",
            host="localhost",
            port=1521,
            service_name="FREEPDB1",
        )
        tables = con.list_tables()
        print(f"  Connected via ibis.oracle")
        print(f"  Tables: {tables}")

        if "TRANSACTION_FEATURES" not in tables:
            print("  WARNING: TRANSACTION_FEATURES table not found!")
            print("  Load data first: python load_data.py")
            return False

        schema = con.get_schema("TRANSACTION_FEATURES")
        print(f"  Schema:")
        for name, dtype in schema.items():
            print(f"    {name}: {dtype}")

        row_count = con.table("TRANSACTION_FEATURES").count().execute()
        print(f"  Row count: {row_count}")
        return True

    except Exception as e:
        print(f"  Connection failed: {e}")
        import traceback; traceback.print_exc()
        return False


# ---------------------------------------------------------------------------
# Test 2: feast apply
# ---------------------------------------------------------------------------

def test_feast_apply() -> bool:
    """Run feast apply to register feature definitions."""
    print_header("2. Running feast apply")

    # Clean old registry
    for f in (FEATURE_REPO_DIR / "data").glob("registry*.db"):
        f.unlink()

    result = subprocess.run(
        [sys.executable, "-c", "from feast.cli.cli import cli; cli()", "apply"],
        cwd=str(FEATURE_REPO_DIR),
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(f"  feast apply FAILED:\n{result.stderr}")
        return False

    print("  feast apply succeeded")
    print(result.stdout.strip())
    return True


# ---------------------------------------------------------------------------
# Test 3: Historical Features
# ---------------------------------------------------------------------------

def test_historical_features() -> bool:
    """Test point-in-time correct historical feature retrieval."""
    print_header("3. Testing Historical Feature Retrieval")

    from feast import FeatureStore
    store = FeatureStore(repo_path=str(FEATURE_REPO_DIR))

    entity_df = pd.DataFrame({
        "USER_ID": [1, 2, 3, 1, 2],
        "event_timestamp": pd.to_datetime([
            "2024-01-03 10:00:00",
            "2024-01-03 10:00:00",
            "2024-01-03 10:00:00",
            "2024-01-05 14:00:00",
            "2024-01-05 14:00:00",
        ]),
    })

    print_sub("Entity DataFrame (request):")
    print(entity_df.to_string(index=False))

    print_sub("Fetching historical features...")

    try:
        training_df = store.get_historical_features(
            entity_df=entity_df,
            features=[
                "transaction_features:TXN_LAST_24H",
                "transaction_features:TXN_TOTAL_AMOUNT_24H",
            ],
        ).to_df()

        print("\n  Historical features retrieved:")
        print(training_df.to_string(index=False))

        assert len(training_df) == 5, f"Expected 5 rows, got {len(training_df)}"
        assert "TXN_LAST_24H" in training_df.columns
        assert "TXN_TOTAL_AMOUNT_24H" in training_df.columns
        print(f"\n  Rows: {len(training_df)} | Columns: {list(training_df.columns)}")
        print("  PASS")
        return True

    except Exception as e:
        print(f"\n  FAILED: {type(e).__name__}: {e}")
        import traceback; traceback.print_exc()
        return False


# ---------------------------------------------------------------------------
# Test 4: Materialization
# ---------------------------------------------------------------------------

def test_materialize() -> bool:
    """Materialize features from offline store into online store."""
    print_header("4. Testing Materialization (offline -> online)")

    from feast import FeatureStore
    store = FeatureStore(repo_path=str(FEATURE_REPO_DIR))

    start = datetime(2023, 12, 31)
    end   = datetime(2024, 1, 8)

    try:
        store.materialize(
            start_date=start,
            end_date=end,
            feature_views=["transaction_features"],
        )
        print("  Materialization succeeded")
        return True

    except Exception as e:
        print(f"\n  FAILED: {type(e).__name__}: {e}")
        import traceback; traceback.print_exc()
        return False


# ---------------------------------------------------------------------------
# Test 5: Online Features
# ---------------------------------------------------------------------------

def test_online_features() -> bool:
    """Retrieve features from the online store (after materialization)."""
    print_header("5. Testing Online Feature Retrieval")

    from feast import FeatureStore
    store = FeatureStore(repo_path=str(FEATURE_REPO_DIR))

    try:
        online_resp = store.get_online_features(
            features=[
                "transaction_features:TXN_LAST_24H",
                "transaction_features:TXN_TOTAL_AMOUNT_24H",
            ],
            entity_rows=[
                {"USER_ID": 1},
                {"USER_ID": 2},
                {"USER_ID": 3},
            ],
        )

        online_dict = online_resp.to_dict()

        print_sub("Online features:")
        for key, vals in online_dict.items():
            print(f"  {key}: {vals}")

        has_values = any(v is not None for v in online_dict.get("TXN_LAST_24H", []))
        if has_values:
            print("\n  Online store contains materialized feature values.")
            print("  PASS")
            return True
        else:
            print("\n  WARNING: all online feature values are None.")
            return False

    except Exception as e:
        print(f"\n  FAILED: {type(e).__name__}: {e}")
        import traceback; traceback.print_exc()
        return False


# ---------------------------------------------------------------------------
# Test 6: pull_all_from_table_or_query
# ---------------------------------------------------------------------------

def test_pull_all_from_table_or_query() -> bool:
    """Test pull_all_from_table_or_query — batch retrieval of all rows in a date range."""
    print_header("6. Testing pull_all_from_table_or_query (direct offline store)")

    from feast import FeatureStore
    from feast.infra.offline_stores.contrib.oracle_offline_store.oracle import (
        OracleOfflineStore,
    )

    store = FeatureStore(repo_path=str(FEATURE_REPO_DIR))

    fv = store.get_feature_view("transaction_features")
    data_source = fv.batch_source

    start = datetime(2024, 1, 1)
    end   = datetime(2024, 1, 7)

    print(f"  Data source : {data_source.name}")
    print(f"  Date range  : {start} -> {end}")
    print(f"  Join keys   : {[e.name for e in fv.entity_columns]}")
    print(f"  Features    : {[f.name for f in fv.schema if f.name not in [e.name for e in fv.entity_columns]]}")

    try:
        retrieval_job = OracleOfflineStore.pull_all_from_table_or_query(
            config=store.config,
            data_source=data_source,
            join_key_columns=[e.name for e in fv.entity_columns],
            feature_name_columns=[
                f.name for f in fv.schema
                if f.name not in [e.name for e in fv.entity_columns]
            ],
            timestamp_field=data_source.timestamp_field,
            created_timestamp_column=data_source.created_timestamp_column,
            start_date=start,
            end_date=end,
        )

        df = retrieval_job.to_df()

        print_sub("pull_all result:")
        print(df.head(10).to_string(index=False))
        print(f"\n  Rows: {len(df)} | Columns: {list(df.columns)}")

        assert len(df) > 0, "Expected at least 1 row from pull_all_from_table_or_query"

        col_names = list(df.columns)
        assert "USER_ID" in col_names, f"Missing USER_ID column, got {col_names}"
        assert "TXN_LAST_24H" in col_names, f"Missing TXN_LAST_24H column, got {col_names}"
        assert "TXN_TOTAL_AMOUNT_24H" in col_names, f"Missing TXN_TOTAL_AMOUNT_24H column, got {col_names}"
        assert "FEATURE_TIME" in col_names, f"Missing FEATURE_TIME column, got {col_names}"

        print(f"  All expected columns present. Total rows: {len(df)}")
        print("  PASS")
        return True

    except Exception as e:
        print(f"\n  FAILED: {type(e).__name__}: {e}")
        import traceback; traceback.print_exc()
        return False


# ---------------------------------------------------------------------------
# Test 7: Non-Entity Retrieval
# ---------------------------------------------------------------------------

def test_non_entity_retrieval() -> bool:
    """Test date-range based feature retrieval without providing an entity DataFrame."""
    print_header("7. Testing Non-Entity Feature Retrieval (start_date / end_date)")

    from feast import FeatureStore
    store = FeatureStore(repo_path=str(FEATURE_REPO_DIR))

    start = datetime(2024, 1, 1)
    end   = datetime(2024, 1, 7)

    print(f"  Date range: {start} -> {end}")
    print("  No entity_df provided — Feast should return all features in range.")

    try:
        retrieval_job = store.get_historical_features(
            entity_df=None,
            features=[
                "transaction_features:TXN_LAST_24H",
                "transaction_features:TXN_TOTAL_AMOUNT_24H",
            ],
            start_date=start,
            end_date=end,
        )

        df = retrieval_job.to_df()

        print_sub("Non-entity retrieval result:")
        print(df.head(10).to_string(index=False))
        print(f"\n  Rows: {len(df)} | Columns: {list(df.columns)}")

        assert len(df) > 0, "Expected at least 1 row from non-entity retrieval"
        assert "TXN_LAST_24H" in df.columns, "Missing TXN_LAST_24H column"
        assert "TXN_TOTAL_AMOUNT_24H" in df.columns, "Missing TXN_TOTAL_AMOUNT_24H column"

        non_null_count = df["TXN_LAST_24H"].notna().sum()
        print(f"  Non-null feature values: {non_null_count} / {len(df)}")

        print("  PASS")
        return True

    except Exception as e:
        print(f"\n  FAILED: {type(e).__name__}: {e}")
        import traceback; traceback.print_exc()
        return False


# ---------------------------------------------------------------------------
# Test 8: to_pyarrow
# ---------------------------------------------------------------------------

def test_to_pyarrow() -> bool:
    """Test that to_pyarrow() works (ibis native Arrow transfer)."""
    print_header("8. Testing to_pyarrow() (ibis Arrow transfer)")

    from feast import FeatureStore

    store = FeatureStore(repo_path=str(FEATURE_REPO_DIR))

    entity_df = pd.DataFrame({
        "USER_ID": [1, 2, 3],
        "event_timestamp": pd.to_datetime([
            "2024-01-03 10:00:00",
            "2024-01-03 10:00:00",
            "2024-01-03 10:00:00",
        ]),
    })

    try:
        arrow_table = store.get_historical_features(
            entity_df=entity_df,
            features=[
                "transaction_features:TXN_LAST_24H",
                "transaction_features:TXN_TOTAL_AMOUNT_24H",
            ],
        ).to_arrow()

        print(f"  PyArrow table: {arrow_table.num_rows} rows, {arrow_table.num_columns} columns")
        print(f"  Schema: {arrow_table.schema}")
        print(f"  Data:\n{arrow_table.to_pandas().to_string(index=False)}")
        print("  PASS")
        return True

    except Exception as e:
        print(f"\n  FAILED: {type(e).__name__}: {e}")
        import traceback; traceback.print_exc()
        return False


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print_header("Oracle ibis Offline Store — Test Suite")
    print("  Using ibis.oracle backend (NOT SQLAlchemy)")

    results = {}

    # 1  Connection
    results["Oracle Connection (ibis)"] = test_connection()
    if not results["Oracle Connection (ibis)"]:
        print("\nCannot proceed without database connection.")
        _summary(results)
        return

    # 2  feast apply
    results["feast apply"] = test_feast_apply()
    if not results["feast apply"]:
        _summary(results)
        return

    # 3  Historical features
    results["Historical Features"] = test_historical_features()

    # 4  Materialization
    results["Materialization"] = test_materialize()

    # 5  Online features
    if results["Materialization"]:
        results["Online Features"] = test_online_features()
    else:
        results["Online Features"] = False

    # 6  pull_all_from_table_or_query
    results["pull_all_from_table_or_query"] = test_pull_all_from_table_or_query()

    # 7  Non-entity retrieval
    results["Non-Entity Retrieval"] = test_non_entity_retrieval()

    # 8  to_pyarrow
    results["to_pyarrow"] = test_to_pyarrow()

    _summary(results)


def _summary(results: dict):
    print_header("Test Summary")
    all_ok = True
    for name, ok in results.items():
        print(f"  {'[PASS]' if ok else '[FAIL]'} {name}")
        if not ok:
            all_ok = False

    if all_ok:
        print("\n  All tests passed!")
    else:
        print("\n  Some tests failed.")
        sys.exit(1)


if __name__ == "__main__":
    main()

