"""Forecasts, the actual-vs-predicted history, usage alerts and model status."""

from datetime import datetime, timezone

import numpy as np
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.modules.auth.models import User
from app.modules.bills import service as bills_service
from app.modules.bills.models import Bill
from app.modules.bills.tariff import calculate_bill
from app.modules.ml import features as feat
from app.modules.ml import repository
from app.modules.ml.model_store import (
    ModelUnavailable,
    get_anomaly_bundle,
    get_consumption_model,
    get_metadata,
    model_status,
)
from app.modules.ml.models import AnomalyFlag
from app.modules.ml.schemas import PredictionHistoryItem, PredictionResponse
from app.modules.predictions import service as predictions_service

# --- Forecast ---


def predict_next_month(db: Session, user: User) -> PredictionResponse:
    bills = bills_service.list_bills(db, user.id)
    if len(bills) < settings.min_history_months:
        raise AppError(
            422,
            "insufficient_history",
            f"At least {settings.min_history_months} monthly bills are required "
            f"for a prediction; you have {len(bills)}.",
            required=settings.min_history_months,
            available=len(bills),
        )

    series = _month_series(bills)
    units = [u for _, u in series]
    target_month = feat.next_month(series[-1][0])
    try:
        model = get_consumption_model()
    except ModelUnavailable:
        raise AppError(
            503, "model_unavailable", "The prediction model is not available right now"
        )

    vector = feat.build_consumption_features(units, target_month, user.household_size)
    predicted = _clean_prediction(model.predict(np.array([vector], dtype=float))[0])
    estimated_bill = calculate_bill(predicted)
    model_version = _consumption_version()
    predictions_service.save_forecast(
        db,
        user.id,
        target_month,
        predicted,
        estimated_bill["estimated_bill"],
        model_version,
    )
    db.commit()

    return PredictionResponse(
        target_month=target_month,
        predicted_units=predicted,
        estimated_bill=estimated_bill,
        model_version=model_version,
        baseline_units=round(units[-1], 1),
        last_month_units=round(units[-1], 1),
        last_year_same_month=_last_year_comparison(series, target_month, predicted),
        history_months_used=len(units),
    )


def prediction_history(
    db: Session, user: User, months: int | None = None
) -> list[PredictionHistoryItem]:
    """Actual and predicted units for every month with a bill or a saved forecast."""
    bill_list = bills_service.list_bills(db, user.id)
    bills = {b.billing_month: b for b in bill_list}
    saved = {p.target_month: p for p in predictions_service.list_for_user(db, user.id)}
    backfilled = _backfill_predictions(bill_list, set(saved), user.household_size)
    model_version = _consumption_version()

    items = []
    for month in sorted(bills.keys() | saved.keys()):
        bill, prediction = bills.get(month), saved.get(month)
        item = PredictionHistoryItem(month=month)
        if bill is not None:
            item.actual_units = bill.units
            item.actual_bill = bill.amount_paid
            item.is_confirmed = bill.is_confirmed
        if prediction is not None:
            item.predicted_units = prediction.predicted_units
            item.estimated_bill = prediction.estimated_bill
            item.model_version = prediction.model_version
        elif month in backfilled:
            item.predicted_units = backfilled[month]
            item.estimated_bill = calculate_bill(backfilled[month])["estimated_bill"]
            item.model_version = model_version
            item.is_backfilled = True
        if item.actual_units is not None and item.predicted_units is not None:
            item.difference = round(item.actual_units - item.predicted_units, 3)
        items.append(item)
    return items[-months:] if months else items


def _backfill_predictions(
    bills: list[Bill], known_months: set[str], household_size: int
) -> dict[str, float]:
    """Predict past months that have a bill but no saved forecast.

    Each month uses only the bills before it, under the same rules as the
    next-month forecast: enough bills, and the latest one from the month before.
    ``bills`` must be sorted by month. Nothing is saved.
    """
    months, vectors = [], []
    for index in range(max(1, settings.min_history_months), len(bills)):
        month = bills[index].billing_month
        earlier = bills[:index]
        if month in known_months or feat.next_month(earlier[-1].billing_month) != month:
            continue
        units = [u for _, u in _month_series(earlier)]
        months.append(month)
        vectors.append(feat.build_consumption_features(units, month, household_size))
    if not months:
        return {}
    try:
        model = get_consumption_model()
    except ModelUnavailable:
        return {}
    predicted = model.predict(np.array(vectors, dtype=float))
    return {m: _clean_prediction(p) for m, p in zip(months, predicted)}


def _month_series(bills: list[Bill]) -> list[tuple[str, float]]:
    return feat.fill_month_series([(b.billing_month, b.units) for b in bills])


def _clean_prediction(value: float) -> float:
    return max(0.0, round(float(value), 1))


def _consumption_version() -> str:
    return get_metadata().get("consumption", {}).get("version", "unknown")


def _last_year_comparison(
    series: list[tuple[str, float]], target_month: str, predicted: float
) -> dict | None:
    month = f"{int(target_month[:4]) - 1}-{target_month[5:]}"
    units = dict(series).get(month)
    if units is None or units <= 0:
        return None
    return {
        "month": month,
        "units": units,
        "change_percent": round((predicted - units) / units * 100, 1),
    }


# --- Usage alerts ---


def active_anomalies(db: Session, user_id: int) -> list[AnomalyFlag]:
    _refresh_anomalies(db, user_id)
    return repository.list_flags(db, user_id, active_only=True)


def anomaly_history(db: Session, user_id: int) -> list[AnomalyFlag]:
    _refresh_anomalies(db, user_id)
    return repository.list_flags(db, user_id)


def update_anomaly_status(
    db: Session, user_id: int, anomaly_id: int, status: str
) -> AnomalyFlag:
    flag = repository.get_flag(db, anomaly_id)
    if flag is None or flag.user_id != user_id:
        raise AppError(404, "anomaly_not_found", "Anomaly flag not found")
    flag.status = status
    db.commit()
    db.refresh(flag)
    return flag


def _refresh_anomalies(db: Session, user_id: int) -> None:
    """Re-run detection on the user's bills and update the stored alerts."""
    bills = bills_service.list_bills(db, user_id)
    billed_months = {b.billing_month for b in bills}
    detected = _detect_anomalies(_month_series(bills), billed_months)

    existing = {flag.billing_month: flag for flag in repository.list_flags(db, user_id)}
    for month, info in detected.items():
        explanation = feat.describe_anomaly(
            month, info["units"], info["rolling3"], info["zscore"]
        )
        flag = existing.get(month)
        if flag is None:
            repository.add(
                db,
                AnomalyFlag(
                    user_id=user_id,
                    billing_month=month,
                    units=info["units"],
                    anomaly_score=info["score"],
                    status="unexplained",
                    explanation=explanation,
                    model_version=info["version"],
                ),
            )
        else:
            flag.units = info["units"]
            flag.anomaly_score = info["score"]
            flag.explanation = explanation
            flag.model_version = info["version"]
            flag.resolved_at = None
    for month, flag in existing.items():
        if month in detected:
            continue
        if month not in billed_months:
            # The bill itself is gone, so there is nothing to keep.
            repository.delete(db, flag)
        elif flag.resolved_at is None:
            flag.resolved_at = datetime.now(timezone.utc)
    db.commit()


def _detect_anomalies(
    series: list[tuple[str, float]], billed_months: set[str]
) -> dict[str, dict]:
    """Detect unusual usage using the globally trained Colab model."""

    try:
        bundle = get_anomaly_bundle()
    except ModelUnavailable:
        raise AppError(
            503,
            "model_unavailable",
            "The anomaly model is not available right now",
        )

    model = bundle["model"]
    seasonal_factors = bundle["seasonal_factors"]
    version = bundle.get("version", "unknown")

    # Ensure backend feature order matches the order used during training.
    trained_features = bundle.get("feature_names", [])

    if trained_features != feat.ANOMALY_FEATURE_NAMES:
        raise AppError(
            503,
            "model_feature_mismatch",
            "The anomaly model features do not match the backend feature definitions",
        )

    months = [month for month, _ in series]
    units = [value for _, value in series]

    rows = feat.build_anomaly_rows(
        months,
        units,
        seasonal_factors,
    )

    if not rows:
        return {}

    matrix = np.asarray(
        [vector for _, vector in rows],
        dtype=float,
    )

    labels = model.predict(matrix)
    scores = -model.decision_function(matrix)

    detected = {}

    for position, (index, _) in enumerate(rows):

        # Ignore normal months.
        if labels[position] != -1:
            continue

        # Ignore interpolated months without an actual bill.
        if months[index] not in billed_months:
            continue

        values = dict(zip(feat.ANOMALY_FEATURE_NAMES, matrix[position]))

        detected[months[index]] = {
            "units": float(units[index]),
            "score": round(float(scores[position]), 4),
            "zscore": float(values["zscore"]),
            "rolling3": float(values["units"] - values["deviation_from_rolling3"]),
            "version": version,
        }

    return detected


# --- Model and service status ---


def model_info() -> dict:
    meta = get_metadata()
    status = model_status()
    return {
        "consumption_model": meta.get("consumption", {})
        | {"available": status["consumption_model"]["available"]},
        "anomaly_model": meta.get("anomaly", {})
        | {"available": status["anomaly_model"]["available"]},
        "last_training": meta.get("generated_at"),
    }


def health(db: Session) -> dict:
    database_ok = repository.database_is_up(db)
    models = model_status()
    models_ok = (
        models["consumption_model"]["available"]
        and models["anomaly_model"]["available"]
    )
    return {
        "status": "ok" if database_ok and models_ok else "degraded",
        "database": "ok" if database_ok else "unavailable",
        "models": models,
    }
