"""Grava a evidência mínima da oferta, sem texto de avaliações nem segredos."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from cafe_em_serie.parse import OfferSnapshot

FORBIDDEN_EVIDENCE_KEYS = {
    "reviews",
    "review",
    "cookie",
    "cookies",
    "token",
    "pricetoken",
    "authorization",
    "password",
}


def evidence_document(snapshot: OfferSnapshot, collected_at: datetime, product_url: str) -> dict[str, Any]:
    document = {
        "collected_at": collected_at.isoformat(),
        "product_url": product_url,
        "extraction_method": snapshot.extraction_method,
        "parser_version": snapshot.parser_version,
        **snapshot.evidence,
    }
    _reject_sensitive_keys(document)
    return document


def write_evidence(directory: Path, run_id: str, document: dict[str, Any]) -> tuple[str, str]:
    directory.mkdir(parents=True, exist_ok=True)
    payload = canonical_bytes(document)
    digest = hashlib.sha256(payload).hexdigest()
    path = directory / f"{run_id}.json"
    path.write_bytes(payload)
    return str(path), digest


def canonical_bytes(document: dict[str, Any]) -> bytes:
    return json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _reject_sensitive_keys(document: dict[str, Any]) -> None:
    for key in document:
        if key.casefold() in FORBIDDEN_EVIDENCE_KEYS:
            raise ValueError(f"A evidência não pode guardar {key}")
