# Feast Oracle Offline Store Demo

Demo and test suite for the **ibis-based Oracle DB Offline Store** for [Feast](https://github.com/feast-dev/feast).

This offline store replaces the previous SQLAlchemy-based implementation with a ~300-line ibis-based version that reuses Feast's battle-tested shared ibis functions for point-in-time joins, deduplication, and batch retrieval.

## Repository Structure

```
feast-oracle-demo/
├── README.md
├── requirements.txt
├── .gitignore
├── load_data.py                  # Load sample data into Oracle
├── test_oracle.py                # Comprehensive test suite (8 tests)
└── feature_repo/                 # Feast feature repository
    ├── feature_store.yaml        # Feast config (Oracle offline store)
    ├── feature_views.py          # Feature view + entity definitions
    ├── feature_service.py        # Feature service definition
    └── data/                     # Registry & online store (auto-created)
```

## Prerequisites

- Python 3.11+
- Oracle Database accessible on `localhost:1521` (local, Docker, or port-forwarded)
- Feast with Oracle support installed (from the modified Feast SDK)

## Quick Start

### 1. Set Up Oracle Database

**Option A: Kubernetes (port-forward)**

```bash
# Deploy Oracle in a Kubernetes cluster (example yaml available in feast_demo/)
kubectl port-forward svc/oracle -n feast 1521:1521
```

**Option B: Local Docker**

```bash
docker run -d --name oracle-feast \
  -p 1521:1521 \
  -e ORACLE_PASSWORD=feast123 \
  -e APP_USER=feast \
  -e APP_USER_PASSWORD=feast \
  gvenzl/oracle-free:23-slim-faststart
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

Or if installing from a local Feast build:

```bash
cd /path/to/feast
pip install -e ".[oracle]"
pip install sqlalchemy oracledb numpy
```

### 3. Load Sample Data

The `load_data.py` script requires a SQLAlchemy connection string (the Oracle ibis `feature_store.yaml` uses individual fields, not a connection string).

Pass the connection string explicitly:

```bash
python load_data.py "oracle+oracledb://feast:feast@localhost:1521/?service_name=FREEPDB1"
```

This creates a `TRANSACTION_FEATURES` table in Oracle with 140 rows (5 users × 7 days × 4 time slots):

| Column | Oracle Type | Description |
|--------|-------------|-------------|
| `USER_ID` | NUMBER | User entity key |
| `FEATURE_TIME` | DATE | Event timestamp |
| `TXN_LAST_24H` | NUMBER | Transaction count (last 24h) |
| `TXN_TOTAL_AMOUNT_24H` | NUMBER(10,2) | Transaction total (last 24h) |

> **Note**: The script uses lowercase column names in the DataFrame (`user_id`, `feature_time`, etc.). Oracle's SQLAlchemy dialect treats these as case-insensitive identifiers, so Oracle stores them as UPPERCASE (`USER_ID`, `FEATURE_TIME`, etc.).

### 4. Run Tests

```bash
python test_oracle.py
```

## What Gets Tested

The test suite runs 8 tests covering all offline store operations:

| # | Test | What it verifies |
|---|------|------------------|
| 1 | **Oracle Connection** | `ibis.oracle.connect()` works, `TRANSACTION_FEATURES` table exists |
| 2 | **feast apply** | Feature views registered with `OracleSource` |
| 3 | **Historical Features** | Point-in-time join with entity DataFrame (5 rows) |
| 4 | **Materialization** | Offline → online store data transfer |
| 5 | **Online Features** | Retrieval from online store after materialization |
| 6 | **pull_all** | `pull_all_from_table_or_query` — batch retrieval of all rows in a date range |
| 7 | **Non-Entity Retrieval** | Date-range query without entity DataFrame (`entity_df=None`) |
| 8 | **to_pyarrow** | ibis native Apache Arrow transfer via `.to_arrow()` |

## Oracle Column Naming Convention

Oracle stores **unquoted** identifiers as UPPERCASE. The Oracle offline store uses a **passthrough** approach — column names are used exactly as Oracle stores them.

### Unquoted columns (99% of cases)

If a table was created with unquoted column names:

```sql
CREATE TABLE TRANSACTION_FEATURES (USER_ID NUMBER, FEATURE_TIME TIMESTAMP);
```

Oracle stores them as `USER_ID`, `FEATURE_TIME` (UPPERCASE). Use UPPERCASE in Feast:

```python
user = Entity(name="user", join_keys=["USER_ID"])

source = OracleSource(
    name="my_source",
    table_ref="TRANSACTION_FEATURES",
    event_timestamp_column="FEATURE_TIME",
)

fv = FeatureView(
    name="my_features",
    schema=[Field(name="TXN_LAST_24H", dtype=Int64)],
    source=source,
)
```

### Quoted columns (rare)

If a table was created with quoted identifiers:

```sql
CREATE TABLE "MyTable" ("userId" NUMBER, "eventTime" TIMESTAMP);
```

Oracle preserves the exact case. Use the exact case in Feast:

```python
source = OracleSource(
    name="my_source",
    table_ref='"MyTable"',
    event_timestamp_column="eventTime",
)
```

**Rule of thumb**: Look at the column names in your Oracle DB and use them exactly as-is.

## Feature Store Configuration

`feature_repo/feature_store.yaml`:

```yaml
project: feast_demo_oracle_ibis
provider: local
registry: data/registry_oracle_ibis.db

offline_store:
  type: oracle
  user: feast
  password: feast
  host: localhost
  port: 1521
  service_name: FREEPDB1

online_store:
  type: sqlite
  path: data/online_store_oracle_ibis.db

entity_key_serialization_version: 3
```

### Configuration Parameters

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| `type` | Yes | — | Must be `"oracle"` |
| `user` | Yes | `"system"` | Oracle database user |
| `password` | Yes | `"oracle123"` | Oracle database password |
| `host` | Yes | `"localhost"` | Oracle database host |
| `port` | No | `1521` | Oracle database port |
| `service_name` | No* | — | Oracle service name |
| `sid` | No* | — | Oracle SID (alternative to service_name) |
| `database` | No* | — | Oracle database name |

\* At least one of `service_name`, `sid`, or `database` should be provided.

## Related PR

This demo accompanies the Oracle ibis Offline Store PR in [feast-dev/feast](https://github.com/feast-dev/feast).
