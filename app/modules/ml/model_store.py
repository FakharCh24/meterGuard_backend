"""Load , pre-trained ML artifacts from the artifacts directory."""

from __future__ import annotations

import hashlib
import json
import pickle
from pathlib import Path
from typing import Any

from app.core.config import settings

_cache: dict[str, tuple[float, Any]] = {}


class ModelUnavailable(Exception):
    """Raised when a model artifact is missing or invalid."""


def artifact_dir() -> Path:
    return Path(settings.artifact_dir)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)

    return digest.hexdigest()


def get_metadata() -> dict:
    path = artifact_dir() / "metadata.json"

    if not path.exists():
        return {}

    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise ModelUnavailable("metadata.json is invalid") from exc


def _load_pickle(name: str) -> Any:
    path = artifact_dir() / name

    if not path.exists():
        raise ModelUnavailable(f"{name} is missing")

    metadata = get_metadata()

    # Verify artifact integrity before loading it.
    for section in ("consumption", "anomaly"):
        entry = metadata.get(section, {})

        if entry.get("artifact") == name:
            expected_hash = entry.get("sha256")

            if expected_hash and _sha256(path) != expected_hash:
                raise ModelUnavailable(f"{name} failed its SHA-256 integrity check")

    modified_time = path.stat().st_mtime
    cached = _cache.get(name)

    if cached and cached[0] == modified_time:
        return cached[1]

    try:
        # Only load pickle files produced by our trusted Colab training process.
        with path.open("rb") as handle:
            model = pickle.load(handle)
    except Exception as exc:
        raise ModelUnavailable(f"Could not load {name}") from exc

    _cache[name] = (modified_time, model)

    return model


def get_consumption_model():
    return _load_pickle("consumption_model.pkl")


def get_anomaly_bundle() -> dict:
    bundle = _load_pickle("anomaly_model.pkl")

    if not isinstance(bundle, dict):
        raise ModelUnavailable("Anomaly artifact must be a dictionary")

    required_keys = {
        "model",
        "seasonal_factors",
        "feature_names",
        "contamination",
        "version",
    }

    if not required_keys.issubset(bundle.keys()):
        raise ModelUnavailable("Anomaly artifact has an invalid structure")

    return bundle


def model_status() -> dict:
    metadata = get_metadata()

    try:
        get_consumption_model()
        consumption_available = True
    except ModelUnavailable:
        consumption_available = False

    try:
        get_anomaly_bundle()
        anomaly_available = True
    except ModelUnavailable:
        anomaly_available = False

    return {
        "consumption_model": {
            "available": consumption_available,
            "version": metadata.get("consumption", {}).get("version"),
        },
        "anomaly_model": {
            "available": anomaly_available,
            "version": metadata.get("anomaly", {}).get("version"),
        },
    }
