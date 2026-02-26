"""
Feature view definitions for the Oracle ibis-based offline store.

Uses OracleSource instead of SQLAlchemySource.
Column names match exactly what Oracle returns — UPPERCASE for unquoted
identifiers, preserved case for quoted identifiers.
"""

from datetime import timedelta

from feast import Entity, FeatureView, Field, ValueType
from feast.types import Float64, Int64

from feast.infra.offline_stores.contrib.oracle_offline_store.oracle_source import OracleSource

# Entity with UPPERCASE join key matching the Oracle column name
user = Entity(
    name="user",
    join_keys=["USER_ID"],
    value_type=ValueType.INT64,
    description="A user who makes transactions",
)

# Oracle data source — column names match exactly what Oracle stores
transaction_source = OracleSource(
    name="transaction_features_source",
    table_ref="TRANSACTION_FEATURES",
    event_timestamp_column="FEATURE_TIME",
)

transaction_features = FeatureView(
    name="transaction_features",
    entities=[user],
    ttl=timedelta(days=7),
    schema=[
        Field(name="TXN_LAST_24H", dtype=Int64),
        Field(name="TXN_TOTAL_AMOUNT_24H", dtype=Float64),
    ],
    source=transaction_source,
    online=True,
)

