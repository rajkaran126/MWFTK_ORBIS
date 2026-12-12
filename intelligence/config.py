"""Shared configuration for the VYOMA CDM intelligence pipeline."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_CSV = ROOT / "data" / "raw" / "kelvins" / "train_data.csv"
SPACE_WEATHER_CSV = ROOT / "data" / "raw" / "space_weather" / "SW-All.csv"  # public CelesTrak record, for dating events
PROCESSED = ROOT / "data" / "processed"
MODELS_DIR = ROOT / "intelligence" / "trained_models"
DATASET_VERSION = "kelvins-cac-train-2019 (sha256 68362fe5…3edc)"

HORIZONS_DAYS = (6.0, 5.0, 4.0, 3.0, 2.0)  # 2.0 (48 h) is mandatory
MANDATORY_HORIZON = 2.0

ES_FRACTION = 1 / 7  # latest ~14 % (by date) of each training window: early stopping only
CV_BLOCKS = 4  # forward-chaining selection: train+val split into 4 date-ordered blocks -> 3 folds

RISK_FLOOR = -30.0  # dataset floor value for log10 risk
REG_FLOOR = -6.001  # regression target/predictions clipped here: risks below 1e-6 treated as negligible
HIGH_RISK_LOG10 = -6.0  # dangerous-event class: final log10 risk >= -6
TARGET_MAX_FINAL_TTCA = 1.0  # keep events whose final CDM is < 1 day before TCA (reliable final-risk target)

SPLIT_FRACTIONS = (0.70, 0.15, 0.15)  # train / validation / test, by event, in recovered-date order
SEED = 2026
OBJECT_TYPES = ("DEBRIS", "UNKNOWN", "PAYLOAD", "ROCKET BODY", "TBA")
