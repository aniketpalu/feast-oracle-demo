#!/usr/bin/env python
"""
Unified data loader for all SQL databases via SQLAlchemy.

This script reads the connection_string from feature_store.yaml (or uses CLI arg),
detects the SQL dialect, and loads test data with appropriate table naming conventions.

Usage:
    # Use connection_string from feature_store.yaml:
    python load_data.py

    # Or pass connection_string explicitly:
    python load_data.py "postgresql+psycopg://feast:feast@localhost:5432/feast"
    python load_data.py "oracle+oracledb://feast:feast@localhost:1521/?service_name=FREEPDB1"
    python load_data.py "mysql+pymysql://feast:feast@localhost:3306/feast"
    python load_data.py "sqlite:///feast_sqlite.db"
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text

SCRIPT_DIR = Path(__file__).parent
FEATURE_REPO_DIR = SCRIPT_DIR / "feature_repo"
DATA_DIR = SCRIPT_DIR / "data"
FEATURES_PARQUET = DATA_DIR / "transaction_features.parquet"

TABLE_NAME = "transaction_features"


def get_dialect(connection_string: str) -> str:
    """Extract SQL dialect from connection string."""
    prefix = connection_string.split("://")[0].split("+")[0].lower()
    dialects = {
        "postgresql": "postgresql",
        "postgres": "postgresql",
        "oracle": "oracle",
        "mysql": "mysql",
        "sqlite": "sqlite",
    }
    return dialects.get(prefix, "generic")


def get_connection_string_from_yaml() -> str:
    """Read connection_string from feature_store.yaml."""
    import yaml

    yaml_path = FEATURE_REPO_DIR / "feature_store.yaml"
    if not yaml_path.exists():
        raise FileNotFoundError(f"feature_store.yaml not found at {yaml_path}")

    with open(yaml_path) as f:
        config = yaml.safe_load(f)

    conn_str = config.get("offline_store", {}).get("connection_string")
    if not conn_str:
        raise ValueError("No connection_string found in feature_store.yaml offline_store config")
    return conn_str


def create_sample_data() -> pd.DataFrame:
    """Create sample transaction features data for testing."""
    np.random.seed(42)

    users = [1, 2, 3, 4, 5]
    base_time = datetime(2024, 1, 1, 0, 0, 0)

    records = []
    for user_id in users:
        for day in range(7):
            for hour in [0, 6, 12, 18]:
                feature_time = base_time + timedelta(days=day, hours=hour)
                records.append({
                    "user_id": user_id,
                    "feature_time": feature_time,
                    "txn_last_24h": int(np.random.randint(0, 20)),
                    "txn_total_amount_24h": round(float(np.random.uniform(0, 500)), 2),
                })

    return pd.DataFrame(records)


def load_data(connection_string: str):
    """Load test data into the target database."""

    dialect = get_dialect(connection_string)
    print(f"Detected dialect: {dialect}")
    print(f"Connection: {connection_string[:60]}...")

    # --- Build engine kwargs ---
    engine_kwargs = {}
    if dialect == "mysql":
        # MySQL needs ANSI_QUOTES for double-quoted identifiers
        engine_kwargs["connect_args"] = {"init_command": "SET sql_mode='ANSI_QUOTES'"}

    # For SQLite with relative paths, resolve relative to feature_repo/
    # so the DB file is at the same location that feast apply will look for it.
    if dialect == "sqlite" and connection_string.startswith("sqlite:///") and not connection_string.startswith("sqlite:////"):
        rel_path = connection_string[len("sqlite:///"):]
        abs_path = str((FEATURE_REPO_DIR / rel_path).resolve())
        connection_string = f"sqlite:///{abs_path}"

    engine = create_engine(connection_string, **engine_kwargs)

    # --- Test connection ---
    with engine.connect() as conn:
        if dialect == "postgresql":
            ver = conn.execute(text("SELECT version()")).scalar()
        elif dialect == "oracle":
            ver = conn.execute(text("SELECT banner FROM v$version WHERE ROWNUM = 1")).scalar()
        elif dialect == "mysql":
            ver = conn.execute(text("SELECT VERSION()")).scalar()
        elif dialect == "sqlite":
            ver = conn.execute(text("SELECT sqlite_version()")).scalar()
        else:
            ver = "unknown"
        print(f"Connected to: {str(ver)[:60]}")

    # --- Get or create data ---
    if FEATURES_PARQUET.exists():
        print(f"\nLoading data from: {FEATURES_PARQUET}")
        df = pd.read_parquet(FEATURES_PARQUET)
    else:
        print("\nParquet not found, creating sample data...")
        df = create_sample_data()
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        df.to_parquet(FEATURES_PARQUET, index=False)
        print(f"Saved to: {FEATURES_PARQUET}")

    print(f"Data shape: {df.shape}")
    print(f"Columns: {list(df.columns)}")
    print(f"\nSample:\n{df.head()}")

    # --- Determine table name ---
    # Oracle stores unquoted identifiers as UPPERCASE.
    # We create with UPPERCASE so that unquoted references in SQL match.
    # For all other databases, lowercase works natively.
    effective_table = TABLE_NAME.upper() if dialect == "oracle" else TABLE_NAME

    # --- dtype mapping for Oracle ---
    dtype_mapping = None
    if dialect == "oracle":
        from sqlalchemy import Integer, DateTime, Numeric
        dtype_mapping = {
            "user_id": Integer,
            "feature_time": DateTime,
            "txn_last_24h": Integer,
            "txn_total_amount_24h": Numeric(10, 2),
        }

    # --- Load into DB ---
    print(f"\nLoading into table: {effective_table}")

    # Oracle: manually drop existing table first to avoid pandas reflection issues
    if dialect == "oracle":
        with engine.connect() as conn:
            try:
                conn.execute(text(f"DROP TABLE {effective_table}"))
                conn.commit()
                print(f"  Dropped existing table {effective_table}")
            except Exception:
                pass  # Table doesn't exist yet

    df.to_sql(
        effective_table,
        engine,
        if_exists="replace" if dialect != "oracle" else "fail",
        index=False,
        **({"schema": "public"} if dialect == "postgresql" else {}),
        **({"dtype": dtype_mapping} if dtype_mapping else {}),
    )

    # --- Verify ---
    with engine.connect() as conn:
        if dialect == "oracle":
            result = conn.execute(text(f'SELECT COUNT(*) FROM "{effective_table}"'))
        else:
            result = conn.execute(text(f"SELECT COUNT(*) FROM {effective_table}"))
        count = result.scalar()
        print(f"\nLoaded {count} rows into {effective_table}")

    print("Done!")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        conn_str = sys.argv[1]
    else:
        conn_str = get_connection_string_from_yaml()

    load_data(conn_str)
