from __future__ import annotations

import os
from functools import lru_cache
from typing import Any, Dict, List, Optional, TypedDict

from gliner import GLiNER


class Entity(TypedDict):
    label: str
    start: int
    end: int
    score: float
    value: str


MODEL_DEFAULT = "nvidia/gliner-PII"
DEFAULT_LABELS = [
    "name",
    "first_name",
    "last_name",
    "address",
    "zip_code",
    "city",
    "state",
    "country",
    "email",
    "phone_number",
    "credit_card",
    "ssn",
    "date_of_birth",
    "passport_number",
    "driver_license_number",
    "medical_record_number",
    "vehicle_registration_number",
    "ip_address",
    "mac_address",
    "biometric_data",
    "account_number",
    "user_name",
    "password",
]


@lru_cache(maxsize=1)
def _pii_pipe():
    model_name = os.environ.get("PII_MODEL", MODEL_DEFAULT)
    return GLiNER.from_pretrained(model_name)


def detect_pii(text: str, score_threshold: Optional[float] = None) -> List[Entity]:
    if score_threshold is None:
        score_threshold = float(os.environ.get("PII_SCORE_THRESHOLD", "0.5"))

    if not text or not text.strip():
        return []
    labels = DEFAULT_LABELS

    raw: List[Dict[str, Any]] = _pii_pipe().predict_entities(
        text, labels, score_threshold
    )
    out: List[Entity] = []
    for r in raw:
        score = float(r.get("score", 0.0))
        if score < score_threshold:
            continue

        label = str(r.get("entity_group") or r.get("entity") or "PII")
        start = int(r.get("start", -1))
        end = int(r.get("end", -1))
        if start < 0 or end <= start:
            continue
        value = r.get("text")
        out.append(
            {"label": label, "start": start, "end": end, "score": score, "value": value}
        )

    out.sort(key=lambda e: (-(e["end"] - e["start"]), -e["score"]))
    return out
