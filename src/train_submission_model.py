"""Rebuild the committed hackathon artifact from the safe repository samples.

This utility is for maintainers only. The evaluator never calls it: ``run.sh``
loads the already-trained pickle and performs inference only.
"""

from __future__ import annotations

import argparse
import pickle
from pathlib import Path

from generate_features import feature_rows
from submission_model import RevenueRoasForecaster


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the portable ForecastOS hackathon model.")
    parser.add_argument(
        "--data",
        nargs="+",
        type=Path,
        default=[Path("examples/forecast-training-sample.csv"), Path("examples/budget-optimization-sample.csv")],
    )
    parser.add_argument("--model", type=Path, default=Path("pickle/model.pkl"))
    args = parser.parse_args()
    missing = [path for path in args.data if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"Training input does not exist: {missing[0]}")
    model = RevenueRoasForecaster.fit(feature_rows(args.data))
    args.model.parent.mkdir(parents=True, exist_ok=True)
    with args.model.open("wb") as handle:
        pickle.dump(model, handle, protocol=4)
    print(f"Wrote {args.model} from {model.training_rows} training rows.")


if __name__ == "__main__":
    main()
