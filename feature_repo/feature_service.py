"""
Feature service definition for the Oracle ibis-based offline store.
"""

from feast import FeatureService

from feature_views import transaction_features

fraud_detection_features = FeatureService(
    name="fraud_detection_features",
    features=[transaction_features],
    description="Features for fraud detection model training",
)

