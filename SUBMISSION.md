# AIgnition Hackathon Submission

## Evaluator command

```bash
./run.sh ./data ./pickle/model.pkl ./output/predictions.csv
```

The command accepts three positional arguments in this order:

```text
./run.sh <DATA_DIR> <MODEL_PATH> <OUTPUT_PATH>
```

All arguments are optional for local use. Defaults are `./data`, `./pickle/model.pkl`, and `./output/predictions.csv` relative to the repository root.

## Automated-scoring contract

| Required item | Repository implementation |
| --- | --- |
| Root shell entry point | [`run.sh`](run.sh), executable, non-interactive, and protected by `set -euo pipefail`. |
| Pinned dependency file | [`requirements.txt`](requirements.txt). The runner uses Python 3.11+ standard library only, so there are no third-party runtime packages to install. |
| Replaceable input directory | [`data/`](data/) includes a small committed CSV example. The runner recursively discovers CSV files at runtime and never hardcodes a filename. |
| Committed trained artifact | [`pickle/model.pkl`](pickle/model.pkl), a pre-trained portable `RevenueRoasForecaster` pickle. Inference never retrains it. |
| Fresh output | The runner overwrites the requested CSV on every invocation and removes its temporary feature payload on exit. |
| No runtime network / prompts | The submission path uses local files and Python standard library only. |
| Reproducibility | The model and interval calculation are deterministic; no random sampling is used during inference. |

## Prediction output schema

`OUTPUT_PATH` receives UTF-8 CSV data with one prediction per input row:

| Column | Meaning |
| --- | --- |
| `row_id` | Original row ID when supplied, otherwise a stable source-file/row identifier. |
| `date`, `channel`, `campaign`, `campaign_group` | Preserved normalized identifiers for channel, campaign-type, and campaign-level review. |
| `predicted_revenue`, `revenue_p05`, `revenue_p50`, `revenue_p95` | Expected revenue and calibrated 90% log-residual interval. `predicted_revenue` equals `revenue_p50`. |
| `predicted_roas`, `roas_p05`, `roas_p50`, `roas_p95` | Expected blended row-level ROAS and range. `predicted_roas` equals `roas_p50`. |

The project brief requests revenue and ROAS ranges at channel/campaign-type/campaign level. These identifiers are carried with every prediction row so an evaluator can aggregate the supplied periods without losing lineage. If organizers provide a stricter scorer-only column layout, adjust only `OUTPUT_COLUMNS` in [`src/predict.py`](src/predict.py) while preserving the requested output path.

## Clean-clone verification

Run this on a machine or environment that has not previously installed the project:

```bash
git clone https://github.com/Aryan-s16/Forecast-OS.git
cd Forecast-OS
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
./run.sh ./data ./pickle/model.pkl ./output/predictions.csv
python -c "import csv; rows = list(csv.DictReader(open('output/predictions.csv', newline=''))); assert rows; print(f'{len(rows)} predictions ready')"
```

The included GitHub Actions job repeats this contract on Python 3.11 for every push and pull request.

## Submission form / email details

Provide these values separately in the organizer's submission form or email:

1. Public repository: `https://github.com/Aryan-s16/Forecast-OS`
2. Exact command: `./run.sh ./data ./pickle/model.pkl ./output/predictions.csv`
3. Team name, members, and college name

The final item is intentionally not invented or stored in the repository. Submit it to the organizer using the contact and deadline in the official guide.
