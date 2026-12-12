"""Train and evaluate ORBIS's CDM risk models.

    python scripts/train-models.py                # all horizons (6,5,4,3,2 days)
    python scripts/train-models.py --horizons 2   # mandatory 48 h horizon only

Requires data/raw/kelvins/train_data.csv (see data/metadata/kelvins_cac_train.md).
Writes intelligence/trained_models/h*/ artifacts + registry.json, and docs/MODEL_EVALUATION.md.
"""
import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from intelligence.training.pipeline import main  # noqa: E402
from intelligence.evaluation.report import write_report  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--horizons", type=float, nargs="*", default=None)
args = ap.parse_args()
t = time.time()
reg = main(tuple(args.horizons) if args.horizons else None) if args.horizons else main()
write_report()
print(f"done in {time.time() - t:.0f}s; horizons: {list(reg['horizons'])}")
