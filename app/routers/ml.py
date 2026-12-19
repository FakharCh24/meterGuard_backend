from datetime import datetime, timezone

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from sklearn.ensemble import IsolationForest

from ..config import settings
from ..database import get_by_id, get_db
from ..deps import get_current_user
from ..models import AnomalyFlag, Bill, Prediction, User
from ..schemas import (
    AnomalyHistoryOut,
    AnomalyOut,
    AnomalyStatusUpdate,
    PredictionHistoryItem,
    PredictionResponse,
)
from ..services import features as feat
from ..services.model_store import (
    ModelUnavailable,
    get_anomaly_bundle,
    get_consumption_model,
    get_metadata,
    model_status,
)
from ..services.tariff import calculate_bill

router = APIRouter(tags=["ml"])


def _user_series(db: Session, user_id: int) -> list[tuple[str, float]]:
    bills = db.scalars(
        select(Bill).where(Bill.user_id == user_id).order_by(Bill.billing_month.asc())
    ).all()
    return feat.fill_month_series([(b.billing_month, b.units) for b in bills])


@router.get("/predictions/next-month", response_model=PredictionResponse)
def predict_next_month(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bills = db.scalars(
        select(Bill)
        .where(Bill.user_id == current_user.id)
        .order_by(Bill.billing_month.asc())
    ).all()
    if len(bills) < settings.min_history_months:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "insufficient_history",
                "message": (
                    f"At least {settings.min_history_months} monthly bills are required "
                    f"for a prediction; you have {len(bills)}."
                ),
                "required": settings.min_history_months,
                "available": len(bills),
            },
        )

    series = feat.fill_month_series([(b.billing_month, b.units) for b in bills])
    months = [m for m, _ in series]
    units = [u for _, u in series]
    target_month = feat.next_month(months[-1])

    try:
        model = get_consumption_model()
    except ModelUnavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "model_unavailable",
                "message": "The prediction model is not available right now",
            },
        )

    meta = get_metadata()
    model_version = meta.get("consumption", {}).get("version", "unknown")
    vector = feat.build_consumption_features(units, target_month, current_user.household_size)
    predicted = float(model.predict(np.array([vector], dtype=float))[0])
    predicted = max(0.0, round(predicted, 1))
    estimated_bill = calculate_bill(predicted)

    last_year_month = f"{int(target_month[:4]) - 1}-{target_month[5:]}"
    last_year_units = next((u for m, u in series if m == last_year_month), None)
    last_year = None
    if last_year_units is not None and last_year_units > 0:
        last_year = {
            "month": last_year_month,
            "units": last_year_units,
            "change_percent": round((predicted - last_year_units) / last_year_units * 100, 1),
        }

    prediction = db.scalar(
        select(Prediction).where(
            Prediction.user_id == current_user.id,
            Prediction.target_month == target_month,
        )
    )
    if prediction is None:
        prediction = Prediction(
            user_id=current_user.id,
            target_month=target_month,
            predicted_units=predicted,
            estimated_bill=estimated_bill["estimated_bill"],
            model_version=model_version,
        )
        db.add(prediction)
    else:
        prediction.predicted_units = predicted
        prediction.estimated_bill = estimated_bill["estimated_bill"]
        prediction.model_version = model_version
        prediction.created_at = datetime.now(timezone.utc)
        if prediction.actual_units is not None:
            prediction.prediction_error = round(prediction.actual_units - predicted, 3)
    db.commit()

    return PredictionResponse(
        target_month=target_month,
        predicted_units=predicted,
        estimated_bill=estimated_bill,
        model_version=model_version,
        baseline_units=round(units[-1], 1),
        last_month_units=round(units[-1], 1),
        last_year_same_month=last_year,
        history_months_used=len(units),
    )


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
        series = feat.fill_month_series([(b.billing_month, b.units) for b in earlier])
        months.append(month)
        vectors.append(
            feat.build_consumption_features([u for _, u in series], month, household_size)
        )
    if not months:
        return {}
    try:
        model = get_consumption_model()
    except ModelUnavailable:
        return {}
    predicted = model.predict(np.array(vectors, dtype=float))
    return {m: max(0.0, round(float(p), 1)) for m, p in zip(months, predicted)}


@router.get("/predictions/history", response_model=list[PredictionHistoryItem])
def prediction_history(
    months: int | None = Query(default=None, ge=1, le=120),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Actual and predicted units per month, oldest first, for the graph.

    Every month with a bill or a saved forecast is listed. Past months without a
    saved forecast get one calculated now and marked ``is_backfilled``.
    ``months`` keeps only the most recent entries.
    """
    bills = {
        b.billing_month: b
        for b in db.scalars(select(Bill).where(Bill.user_id == current_user.id)).all()
    }
    predictions = {
        p.target_month: p
        for p in db.scalars(
            select(Prediction).where(Prediction.user_id == current_user.id)
        ).all()
    }
    backfilled = _backfill_predictions(
        [bills[month] for month in sorted(bills)],
        set(predictions),
        current_user.household_size,
    )
    model_version = get_metadata().get("consumption", {}).get("version", "unknown")
    items = []
    for month in sorted(bills.keys() | predictions.keys()):
        bill, prediction = bills.get(month), predictions.get(month)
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


def _refresh_anomalies(db: Session, current_user: User) -> None:
    """Re-run detection on the user's bills and update the stored alerts."""
    series = _user_series(db, current_user.id)
    months = [m for m, _ in series]
    units = [u for _, u in series]

    try:
        bundle = get_anomaly_bundle()
    except ModelUnavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "model_unavailable",
                "message": "The anomaly model is not available right now",
            },
        )

    seasonal_factors: dict[str, float] = bundle.get("seasonal_factors", {})
    rows = feat.build_anomaly_rows(months, units, seasonal_factors)
    detected: dict[str, dict] = {}
    billed_months = set(
        db.scalars(select(Bill.billing_month).where(Bill.user_id == current_user.id)).all()
    )

    if rows:
        indexes = [index for index, _ in rows]
        matrix = np.array([vector for _, vector in rows], dtype=float)
        base_version = bundle.get("version", "unknown")
        if len(units) >= settings.min_anomaly_months:
            model = IsolationForest(
                n_estimators=100, contamination=0.1, random_state=42
            )
            model.fit(matrix)
            version = f"{base_version}-personal"
        else:
            model = bundle["model"]
            version = base_version

        labels = model.predict(matrix)
        scores = -model.decision_function(matrix)
        for position, index in enumerate(indexes):
            # Gaps between bills are filled with estimates; never alert on those.
            if labels[position] != -1 or months[index] not in billed_months:
                continue
            features = dict(zip(feat.ANOMALY_FEATURE_NAMES, matrix[position]))
            rolling3 = float(features["units"] - features["deviation_from_rolling3"])
            detected[months[index]] = {
                "units": float(units[index]),
                "score": round(float(scores[position]), 4),
                "zscore": float(features["zscore"]),
                "rolling3": rolling3,
                "version": version,
            }

    existing = {
        flag.billing_month: flag
        for flag in db.scalars(
            select(AnomalyFlag).where(AnomalyFlag.user_id == current_user.id)
        ).all()
    }
    for month, info in detected.items():
        explanation = feat.describe_anomaly(
            month, info["units"], info["rolling3"], info["zscore"]
        )
        flag = existing.get(month)
        if flag is None:
            db.add(
                AnomalyFlag(
                    user_id=current_user.id,
                    billing_month=month,
                    units=info["units"],
                    anomaly_score=info["score"],
                    status="unexplained",
                    explanation=explanation,
                    model_version=info["version"],
                )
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
            db.delete(flag)  # the bill itself is gone, so there is nothing to keep
        elif flag.resolved_at is None:
            flag.resolved_at = datetime.now(timezone.utc)
    db.commit()


@router.get("/anomalies", response_model=list[AnomalyOut])
def list_anomalies(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Alerts that are active right now."""
    _refresh_anomalies(db, current_user)
    return db.scalars(
        select(AnomalyFlag)
        .where(AnomalyFlag.user_id == current_user.id, AnomalyFlag.resolved_at.is_(None))
        .order_by(AnomalyFlag.billing_month.desc())
    ).all()


@router.get("/anomalies/history", response_model=list[AnomalyHistoryOut])
def anomaly_history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Active alerts plus past ones that later checks no longer flag."""
    _refresh_anomalies(db, current_user)
    return db.scalars(
        select(AnomalyFlag)
        .where(AnomalyFlag.user_id == current_user.id)
        .order_by(AnomalyFlag.billing_month.desc())
    ).all()


@router.patch("/anomalies/{anomaly_id}", response_model=AnomalyOut)
def update_anomaly_status(
    anomaly_id: int,
    payload: AnomalyStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    flag = get_by_id(db, AnomalyFlag, anomaly_id)
    if flag is None or flag.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "anomaly_not_found", "message": "Anomaly flag not found"},
        )
    flag.status = payload.status
    db.commit()
    db.refresh(flag)
    return flag


@router.get("/model-info")
def model_info():
    meta = get_metadata()
    status_info = model_status()
    return {
        "consumption_model": meta.get("consumption", {}) | {"available": status_info["consumption_model"]["available"]},
        "anomaly_model": meta.get("anomaly", {}) | {"available": status_info["anomaly_model"]["available"]},
        "last_training": meta.get("generated_at"),
    }


def health_payload(db: Session) -> dict:
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception:
        database = "unavailable"
    status_info = model_status()
    models_ok = (
        status_info["consumption_model"]["available"]
        and status_info["anomaly_model"]["available"]
    )
    return {
        "status": "ok" if database == "ok" and models_ok else "degraded",
        "database": database,
        "models": status_info,
    }


@router.get("/health")
def health(db: Session = Depends(get_db)):
    return health_payload(db)
