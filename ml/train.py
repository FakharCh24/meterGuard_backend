"""Train, evaluate and (if the promotion gate passes) publish both models.

Usage (from the backend/ directory):
    python -m ml.train
    python -m ml.train --data data/synthetic_monthly.csv
    python -m ml.train --db-url postgresql://... --artifact-dir artifacts

Pipeline steps: load data (synthetic + optional DB export) -> preprocess/feature
engineering -> chronological split -> train RandomForestRegressor and
IsolationForest -> evaluate against baselines/known anomalies -> promotion gate
-> write artifacts + metadata + report.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest, RandomForestRegressor

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.modules.ml.features import (  # noqa: E402
    ANOMALY_FEATURE_NAMES,
    CONSUMPTION_FEATURE_NAMES,
    build_anomaly_rows,
    build_consumption_training_rows,
    compute_seasonal_factors,
    fill_month_series,
    month_ordinal,
)
from ml.generate_data import (  # noqa: E402
    flatten,
    generate_synthetic_households,
    read_csv,
    write_csv,
)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_rows(data_path: str | None, db_url: str | None, data_dir: Path, seed: int) -> tuple[list[dict], str]:
    rows: list[dict] = []
    sources: list[str] = []

    if data_path:
        rows.extend(read_csv(Path(data_path)))
        sources.append(f"csv:{data_path}")
    else:
        households = generate_synthetic_households(seed=seed)
        rows.extend(flatten(households))
        csv_path = data_dir / "synthetic_monthly.csv"
        write_csv(rows, csv_path)
        sources.append(f"synthetic:{csv_path.name}")

    if db_url:
        try:
            from sqlalchemy import create_engine, text

            # Name the psycopg2 driver: SQLAlchemy 2.1 would otherwise look for psycopg (v3).
            url = db_url
            for prefix in ("postgres://", "postgresql://"):
                if url.startswith(prefix):
                    url = "postgresql+psycopg2://" + url[len(prefix):]
                    break
            engine = create_engine(url, future=True)
            with engine.connect() as conn:
                users = conn.execute(text("SELECT id, household_size FROM users")).all()
                bills = conn.execute(
                    text("SELECT user_id, billing_month, units FROM bills ORDER BY billing_month")
                ).all()
            sizes = {uid: size for uid, size in users}
            grouped: dict[int, list[tuple[str, float]]] = {}
            for uid, month, units in bills:
                grouped.setdefault(uid, []).append((month, float(units)))
            added = 0
            for uid, pairs in grouped.items():
                if len(pairs) < 5:
                    continue
                for month, units in pairs:
                    rows.append(
                        {
                            "household_id": f"DB{uid}",
                            "month": month,
                            "units": units,
                            "household_size": int(sizes.get(uid, 4)),
                        }
                    )
                    added += 1
            sources.append(f"database:+{added}rows")
        except Exception as exc:  # pragma: no cover - depends on external DB
            sources.append(f"database:skipped({type(exc).__name__})")

    return rows, "+".join(sources)


def group_series(rows: list[dict]) -> list[dict]:
    grouped: dict[str, dict] = {}
    for row in rows:
        entry = grouped.setdefault(
            row["household_id"],
            {"household_id": row["household_id"], "household_size": row["household_size"], "pairs": []},
        )
        entry["pairs"].append((row["month"], row["units"]))
    series = []
    for entry in grouped.values():
        filled = fill_month_series(entry["pairs"])
        if len(filled) < 5:
            continue
        series.append(
            {
                "household_id": entry["household_id"],
                "household_size": entry["household_size"],
                "months": [m for m, _ in filled],
                "units": [u for _, u in filled],
            }
        )
    return series


def regression_metrics(actual: np.ndarray, predicted: np.ndarray) -> dict:
    error = actual - predicted
    mae = float(np.mean(np.abs(error)))
    rmse = float(np.sqrt(np.mean(error**2)))
    nonzero = actual != 0
    mape = float(np.mean(np.abs(error[nonzero] / actual[nonzero])) * 100) if nonzero.any() else 0.0
    return {
        "mae": round(mae, 3),
        "rmse": round(rmse, 3),
        "mape": round(mape, 3),
        "n": int(len(actual)),
    }


def classification_metrics(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def evaluate_anomaly_model(model: IsolationForest, series_list: list[dict], seasonal_factors: dict, seed: int) -> dict:
    rng = random.Random(seed)
    tp = fp = fn = 0
    for item in series_list:
        months, units = list(item["months"]), list(item["units"])
        if len(units) < 9:
            continue
        candidates = list(range(4, len(units)))
        injected = set(rng.sample(candidates, k=min(2, max(1, len(candidates) // 4))))
        modified = list(units)
        for index in injected:
            modified[index] = round(units[index] * rng.uniform(1.6, 2.0), 1)
        rows = build_anomaly_rows(months, modified, seasonal_factors)
        if not rows:
            continue
        matrix = np.array([vector for _, vector in rows], dtype=float)
        labels = model.predict(matrix)
        for position, (index, _) in enumerate(rows):
            predicted_anomaly = labels[position] == -1
            actual_anomaly = index in injected
            if predicted_anomaly and actual_anomaly:
                tp += 1
            elif predicted_anomaly and not actual_anomaly:
                fp += 1
            elif not predicted_anomaly and actual_anomaly:
                fn += 1
    return classification_metrics(tp, fp, fn)


def bump_minor(version: str) -> str:
    parts = version.split(".")
    try:
        major, minor = int(parts[0]), int(parts[1])
    except (ValueError, IndexError):
        return "1.0.0"
    return f"{major}.{minor + 1}.0"


def train(artifact_dir: Path, data_path: str | None, db_url: str | None, data_dir: Path, seed: int, force: bool) -> dict:
    artifact_dir.mkdir(parents=True, exist_ok=True)
    (artifact_dir / "reports").mkdir(parents=True, exist_ok=True)

    metadata_path = artifact_dir / "metadata.json"
    existing = {}
    if metadata_path.exists():
        with open(metadata_path, "r", encoding="utf-8") as handle:
            existing = json.load(handle)

    rows, source = load_rows(data_path, db_url, data_dir, seed)
    series_list = group_series(rows)
    if not series_list:
        raise RuntimeError("Not enough data to train: no household has 5+ monthly records")

    # --- Consumption prediction -------------------------------------------
    training_rows = []
    for item in series_list:
        training_rows.extend(
            build_consumption_training_rows(item["months"], item["units"], item["household_size"])
        )
    if len(training_rows) < 20:
        raise RuntimeError("Not enough history to build training rows")

    ordinals = sorted({row["month_ordinal"] for row in training_rows})
    cutoff = ordinals[max(1, int(len(ordinals) * 0.8) - 1)]
    train_rows = [row for row in training_rows if row["month_ordinal"] <= cutoff]
    val_rows = [row for row in training_rows if row["month_ordinal"] > cutoff]
    if not val_rows:
        split = max(1, int(len(training_rows) * 0.8))
        train_rows, val_rows = training_rows[:split], training_rows[split:]

    X_train = np.array([r["features"] for r in train_rows], dtype=float)
    y_train = np.array([r["target"] for r in train_rows], dtype=float)
    X_val = np.array([r["features"] for r in val_rows], dtype=float)
    y_val = np.array([r["target"] for r in val_rows], dtype=float)
    persistence = np.array([r["persistence"] for r in val_rows], dtype=float)

    model = RandomForestRegressor(
        n_estimators=200,
        min_samples_leaf=2,
        random_state=seed,
        n_jobs=-1,
    )
    model.fit(X_train, y_train)
    predicted = model.predict(X_val)
    val_metrics = regression_metrics(y_val, predicted)
    baseline_metrics = regression_metrics(y_val, persistence)

    # --- Anomaly detection ------------------------------------------------
    seasonal_factors = compute_seasonal_factors([list(zip(i["months"], i["units"])) for i in series_list])
    anomaly_X = []
    for item in series_list:
        for _, vector in build_anomaly_rows(item["months"], item["units"], seasonal_factors):
            anomaly_X.append(vector)
    anomaly_X_arr = np.array(anomaly_X, dtype=float)

    anomaly_model = IsolationForest(n_estimators=200, contamination=0.08, random_state=seed)
    anomaly_model.fit(anomaly_X_arr)

    validation_households = [item for idx, item in enumerate(series_list) if idx % 4 == 0]
    if not validation_households:
        validation_households = series_list[:1]
    anomaly_metrics = evaluate_anomaly_model(anomaly_model, validation_households, seasonal_factors, seed)

    # --- Promotion gate ---------------------------------------------------
    old_consumption = existing.get("consumption", {})
    old_anomaly = existing.get("anomaly", {})
    old_val = old_consumption.get("metrics", {}).get("validation", {})

    beats_baseline = val_metrics["mae"] < baseline_metrics["mae"]
    if force or not old_val:
        consumption_passes = beats_baseline
        reason_c = "initial model" if consumption_passes else "candidate does not beat the persistence baseline"
    else:
        improves_mae = val_metrics["mae"] < old_val.get("mae", float("inf")) * 0.99
        rmse_ok = val_metrics["rmse"] <= old_val.get("rmse", float("inf"))
        consumption_passes = beats_baseline and improves_mae and rmse_ok
        reason_c = (
            "improves validation MAE by >1% without worsening RMSE"
            if consumption_passes
            else "candidate did not improve MAE by >1% or worsened RMSE vs deployed model"
        )

    old_f1 = old_anomaly.get("metrics", {}).get("f1")
    if old_f1 is None or force:
        anomaly_passes = True
        reason_a = "initial model"
    else:
        anomaly_passes = anomaly_metrics["f1"] >= old_f1
        reason_a = "F1 at least matches deployed model" if anomaly_passes else "F1 below deployed model"

    promote = consumption_passes and anomaly_passes
    decision_reasons = {"consumption": reason_c, "anomaly": reason_a}

    old_c_version = old_consumption.get("version")
    old_a_version = old_anomaly.get("version")
    if promote:
        new_c_version = bump_minor(old_c_version) if old_c_version else "1.0.0"
        new_a_version = bump_minor(old_a_version) if old_a_version else "1.0.0"
    else:
        new_c_version = old_c_version or "0.0.0"
        new_a_version = old_a_version or "0.0.0"

    report = {
        "timestamp": now_iso(),
        "dataset_source": source,
        "households": len(series_list),
        "training_rows": len(train_rows),
        "validation_rows": len(val_rows),
        "consumption": {
            "algorithm": "RandomForestRegressor",
            "validation": val_metrics,
            "persistence_baseline": baseline_metrics,
            "beats_baseline": beats_baseline,
        },
        "anomaly": {
            "algorithm": "IsolationForest",
            "metrics": anomaly_metrics,
        },
        "promotion": {
            "decision": "promoted" if promote else "rejected",
            "reasons": decision_reasons,
            "consumption_version": new_c_version if promote else old_c_version,
            "anomaly_version": new_a_version if promote else old_a_version,
        },
    }

    if promote:
        c_path = artifact_dir / "consumption_model.joblib"
        a_path = artifact_dir / "anomaly_model.joblib"
        joblib.dump(model, c_path, compress=3)
        joblib.dump(
            {
                "model": anomaly_model,
                "seasonal_factors": seasonal_factors,
                "feature_names": ANOMALY_FEATURE_NAMES,
                "contamination": 0.08,
                "version": new_a_version,
            },
            a_path,
            compress=3,
        )
        trained_at = now_iso()
        history = old_consumption.get("history", [])
        history.append({"version": new_c_version, "trained_at": trained_at, **val_metrics})
        metadata = {
            "generated_at": trained_at,
            "dataset_source": source,
            "consumption": {
                "version": new_c_version,
                "algorithm": "RandomForestRegressor",
                "trained_at": trained_at,
                "features": CONSUMPTION_FEATURE_NAMES,
                "dataset_rows": len(train_rows) + len(val_rows),
                "artifact": c_path.name,
                "sha256": sha256_of(c_path),
                "metrics": {
                    "validation": val_metrics,
                    "persistence_baseline": baseline_metrics,
                    "history": history,
                },
            },
            "anomaly": {
                "version": new_a_version,
                "algorithm": "IsolationForest",
                "trained_at": trained_at,
                "features": ANOMALY_FEATURE_NAMES,
                "dataset_rows": len(anomaly_X_arr),
                "artifact": a_path.name,
                "sha256": sha256_of(a_path),
                "metrics": anomaly_metrics,
            },
        }
        with open(metadata_path, "w", encoding="utf-8") as handle:
            json.dump(metadata, handle, indent=2)

    report_name = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + ".json"
    for path in (artifact_dir / "reports" / report_name, artifact_dir / "last_report.json"):
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Train MeterGuard ML models")
    parser.add_argument("--data", help="CSV with columns household_id,month,units,household_size")
    parser.add_argument("--db-url", help="SQLAlchemy URL to export real bills from")
    parser.add_argument("--artifact-dir", default=os.getenv("MODEL_ARTIFACT_DIR", str(BACKEND_DIR / "artifacts")))
    parser.add_argument("--data-dir", default=os.getenv("DATA_DIR", str(BACKEND_DIR / "data")))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--force", action="store_true", help="Force promotion without comparing to the deployed model")
    args = parser.parse_args()

    report = train(
        artifact_dir=Path(args.artifact_dir),
        data_path=args.data,
        db_url=args.db_url,
        data_dir=Path(args.data_dir),
        seed=args.seed,
        force=args.force,
    )

    summary_lines = [
        "# MeterGuard ML pipeline report",
        "",
        f"- Dataset: {report['dataset_source']} ({report['households']} households, "
        f"{report['training_rows']} train rows, {report['validation_rows']} validation rows)",
        f"- Consumption RF validation: MAE {report['consumption']['validation']['mae']}, "
        f"RMSE {report['consumption']['validation']['rmse']}, MAPE {report['consumption']['validation']['mape']}%",
        f"- Persistence baseline: MAE {report['consumption']['persistence_baseline']['mae']}, "
        f"RMSE {report['consumption']['persistence_baseline']['rmse']}",
        f"- Anomaly IsolationForest: precision {report['anomaly']['metrics']['precision']}, "
        f"recall {report['anomaly']['metrics']['recall']}, F1 {report['anomaly']['metrics']['f1']}",
        f"- Promotion decision: **{report['promotion']['decision']}** "
        f"(consumption: {report['promotion']['reasons']['consumption']}; "
        f"anomaly: {report['promotion']['reasons']['anomaly']})",
    ]
    text = "\n".join(summary_lines)
    print(text)
    summary_path = os.getenv("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
