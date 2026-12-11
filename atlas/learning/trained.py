"""The trained models' registry records, so model review shows what was actually trained.

The radar and report weights stay outside git and off the server, so those versions are registered as
candidates and never bound to a predictor: predict() keeps answering "no model", and the agents keep their
rules. The river forecast is small and ships in data/models; live mode shows it to the officer, and it
feeds no agent.
The metrics are the held-out results in docs/evaluation.md. Each test set was scored once.

Registering is idempotent, so it runs on every start. Turned on with ATLAS_REGISTER_TRAINED_MODELS=1
(set in the Docker image).
"""

from __future__ import annotations

from atlas.learning.contracts import (
    RADAR_FLOOD,
    RADAR_FLOOD_FEATURES,
    REPORT_CLASSIFIER,
    REPORT_CLASSIFIER_FEATURES,
)
from atlas.learning.registry import FeatureSpec, ModelSpec
from atlas.learning.river_forecast import FEATURES as RIVER_FEATURES

NOT_DEPLOYED = "not-deployed:weights-kept-outside-git"
MMFLOOD = {"mmflood": "1.0.0, MMFlood event splits (54 train, 7 val, 34 test events)"}
NEWS = {"disaster-news": "data/splits/disaster-news.json (770 test articles, English only)"}

TRAINED = (
    ModelSpec(
        name=RADAR_FLOOD,
        version="d2-ensemble-3",
        task=(
            "Sentinel-1 flood mapping, per pixel: three U-Nets averaged (two ResNet-34, one ResNet-50), "
            "no flood on slopes over 10 degrees, temperature-calibrated. Threshold is a pixel "
            "probability; the road-edge wrapper is not written yet."
        ),
        feature_schema=RADAR_FLOOD_FEATURES,
        dataset_versions=MMFLOOD,
        metrics={
            "val_mean_event_f1": 0.4108,
            "test_mean_event_f1": 0.3403,
            "test_pixel_f1": 0.4965,
            "test_pixel_iou": 0.3303,
            "test_baseline_mean_event_f1": 0.215,
            "test_baseline_pixel_f1": 0.301,
            "test_calibration_error": 0.0195,
        },
        operating_threshold=0.034,
        artifact_uri=NOT_DEPLOYED,
    ),
    ModelSpec(
        name=RADAR_FLOOD,
        version="d2-unet-r34",
        task=(
            "Sentinel-1 flood mapping, per pixel: one U-Net (ResNet-34) on VV, VH, elevation, "
            "hydrography and permanent water. Threshold is a pixel probability; the road-edge wrapper "
            "is not written yet."
        ),
        feature_schema=RADAR_FLOOD_FEATURES,
        dataset_versions=MMFLOOD,
        metrics={
            "val_mean_event_f1": 0.4029,
            "val_pixel_f1": 0.4625,
            "val_pixel_iou": 0.3008,
            "val_baseline_mean_event_f1": 0.1976,
        },
        operating_threshold=0.034,
        artifact_uri=NOT_DEPLOYED,
    ),
    ModelSpec(
        name=REPORT_CLASSIFIER,
        version="d4-hybrid",
        task=(
            "Disaster-news reading: keyword rules or the transformer per hazard, chosen on validation, "
            "with the transformer for location and impact sentences."
        ),
        feature_schema=REPORT_CLASSIFIER_FEATURES,
        dataset_versions=NEWS,
        metrics={
            "val_hazard_macro_f1": 0.878,
            "test_hazard_macro_f1": 0.862,
            "test_location_sentence_f1": 0.948,
            "test_impact_sentence_f1": 0.988,
        },
        operating_threshold=None,
        artifact_uri=NOT_DEPLOYED,
    ),
    ModelSpec(
        name=REPORT_CLASSIFIER,
        version="d4-xlmr",
        task=(
            "Disaster-news reading: XLM-RoBERTa scoring eight hazards per article, and location and "
            "impact sentences. Labels appear machine-generated, so scores measure agreement with them."
        ),
        feature_schema=REPORT_CLASSIFIER_FEATURES,
        dataset_versions=NEWS,
        metrics={
            "test_hazard_macro_f1": 0.667,
            "test_location_sentence_f1": 0.948,
            "test_impact_sentence_f1": 0.988,
            "test_keyword_baseline_hazard_macro_f1": 0.866,
        },
        operating_threshold=None,
        artifact_uri=NOT_DEPLOYED,
    ),
)


RIVER_FORECAST = ModelSpec(
    name="river_forecast",
    version="river-forecast-20261211",
    task=(
        "Kalu Ganga level at Ratnapura 1, 3, 6 and 12 hours ahead, as an 80% range and a middle "
        "estimate, from the gauge's recent levels and the last 48 hours of rain. Version 2: retrained "
        "on train + validation, range widened by split-conformal calibration. Shown to the officer in "
        "live mode; it feeds no agent and never raises or holds back an alarm, so it does not go "
        "through predict()."
    ),
    feature_schema={name: FeatureSpec(type="float", nullable=True) for name in RIVER_FEATURES},
    dataset_versions={
        "lk-irrigation-ratnapura": "data/splits/lk-irrigation-ratnapura.json; fresh test 6 to 11 Dec 2026",
        "open-meteo-historical-forecast": "hourly precipitation, best-match models",
    },
    metrics={
        "fresh_mae_1h_m": 0.022,
        "fresh_mae_1h_persistence_m": 0.044,
        "fresh_mae_3h_m": 0.067,
        "fresh_mae_3h_persistence_m": 0.125,
        "fresh_mae_6h_m": 0.134,
        "fresh_mae_6h_persistence_m": 0.221,
        "fresh_mae_12h_m": 0.198,
        "fresh_mae_12h_persistence_m": 0.297,
        "fresh_coverage_80_6h": 0.957,
        "fresh_mae_6h_version1_m": 0.125,
        "v1_test_mae_6h_m": 0.33,
        "v1_test_coverage_80_6h": 0.666,
    },
    operating_threshold=None,
    artifact_uri="data/models/river_forecast.json.gz",
)


def register_trained(registry) -> list:
    return [registry.register(spec) for spec in (*TRAINED, RIVER_FORECAST)]
