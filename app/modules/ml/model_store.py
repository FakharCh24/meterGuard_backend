"""Loads promoted model artifacts from disk (mounted into the container).

Artifacts are only loaded from the trusted artifact directory and, when the
metadata records a checksum, its SHA-256 is verified before deserializing.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import joblib

from app.core.config import settings

_cache: dict[str, tuple[float, object]] = {}


class ModelUnavailable(Exception):
    pass


def artifact_dir() -> Path:
    return Path(settings.artifact_dir)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def get_metadata() -> dict:
    path = artifact_dir() / "metadata.json"
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _load_joblib(name: str):
    path = artifact_dir() / name
    if not path.exists():
        raise ModelUnavailable(f"{name} has not been trained yet")
    meta = get_metadata()
    for section in ("consumption", "anomaly"):
        entry = meta.get(section, {})
        if entry.get("artifact") == name and entry.get("sha256"):
            if _sha256(path) != entry["sha256"]:
                raise ModelUnavailable(f"{name} failed its integrity check")
    stamp = path.stat().st_mtime
    cached = _cache.get(name)
    if cached and cached[0] == stamp:
        return cached[1]
    obj = joblib.load(path)
    _cache[name] = (stamp, obj)
    return obj


def get_consumption_model():
    return _load_joblib("consumption_model.joblib")


def get_anomaly_bundle() -> dict:
    return _load_joblib("anomaly_model.joblib")


def model_status() -> dict:
    meta = get_metadata()
    try:
        healthy = True
        get_consumption_model()
        get_anomaly_bundle()
    except ModelUnavailable:
        healthy = False
    return {
        "consumption_model": {
            "available": healthy and (artifact_dir() / "consumption_model.joblib").exists(),
            "version": meta.get("consumption", {}).get("version"),
        },
        "anomaly_model": {
            "available": healthy and (artifact_dir() / "anomaly_model.joblib").exists(),
            "version": meta.get("anomaly", {}).get("version"),
        },
    }
