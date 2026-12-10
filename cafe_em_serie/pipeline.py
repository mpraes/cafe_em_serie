"""Uma execução manual: consultar, gravar como pendente, validar e só então classificar."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from cafe_em_serie.catalog import PARSER_VERSION, PRODUCT
from cafe_em_serie.collect import fetch_html
from cafe_em_serie.evidence import evidence_document, write_evidence
from cafe_em_serie.parse import CollectionProblem, OfferSnapshot, parse_offer
from cafe_em_serie.quality import decide, result_json, verify_observation
from cafe_em_serie.store import (
    approved_count,
    insert_observation,
    insert_scan,
    target_schema,
    update_quality,
)

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = ROOT / "evidence"


def collect_once(
    conn,
    run_id: str | None = None,
    html: str | None = None,
    schema: str | None = None,
    contract_path: Path | None = None,
    catalog: dict | None = None,
) -> dict:
    catalog = catalog or PRODUCT
    schema = schema or target_schema()
    run_id = run_id or str(uuid.uuid4())
    collected_at = datetime.now(timezone.utc)
    try:
        page = html if html is not None else fetch_html(catalog["product_url"])
        snapshot = parse_offer(page, catalog)
        document = evidence_document(snapshot, collected_at, catalog["product_url"])
        evidence_path, evidence_hash = write_evidence(EVIDENCE_DIR, run_id, document)
        _check_evidence(snapshot, document)
        row = _success_row(run_id, snapshot, collected_at, evidence_path, evidence_hash)
    except CollectionProblem as exc:
        row = _failure_row(run_id, collected_at, exc.status, str(exc), catalog)
        evidence_path, evidence_hash = write_evidence(
            EVIDENCE_DIR,
            run_id,
            {
                "collected_at": collected_at.isoformat(),
                "product_url": catalog["product_url"],
                "collection_status": exc.status,
                "error_message": str(exc),
                "parser_version": PARSER_VERSION,
            },
        )
        row["evidence_path"] = evidence_path
        row["evidence_sha256"] = evidence_hash
    except Exception as exc:
        row = _failure_row(run_id, collected_at, "error", str(exc), catalog)

    observation_id = insert_observation(conn, row, schema=schema)
    report = verify_observation(run_id, contract_path, catalog)
    quality_status = decide(row["collection_status"], report)
    update_quality(conn, observation_id, quality_status, schema=schema)
    scanned_at = datetime.now(timezone.utc)
    insert_scan(
        conn,
        {
            "run_id": run_id,
            "observation_id": observation_id,
            "scanned_at": scanned_at,
            "scan_status": report.scan_status,
            "result_json": result_json(report),
        },
        schema=schema,
    )
    return {
        "run_id": run_id,
        "observation_id": observation_id,
        "collection_status": row["collection_status"],
        "quality_status": quality_status,
        "error_message": row["error_message"],
        "price": row["price"],
        "list_price": row["list_price"],
        "discount_percent": row["discount_percent"],
        "pix_price": row["pix_price"],
        "pix_discount_percent": row["pix_discount_percent"],
        "subscription_offer_text": row["subscription_offer_text"],
        "seller_name": row["seller_name"],
        "rating_value": row["rating_value"],
        "review_count": row["review_count"],
        "unit_quantity": row["unit_quantity"],
        "report": report,
        "schema": schema,
        "first_approved": quality_status == "approved"
        and approved_count(conn, catalog["product_url"], schema=schema) == 1,
    }


def format_report(result: dict) -> str:
    def money(value: Decimal | None) -> str:
        if value is None:
            return "ausente"
        whole, cents = f"{value:.2f}".split(".")
        return f"R$ {whole},{cents}"

    lines = [
        f"run_id: {result['run_id']}",
        f"observação: {result['observation_id']}",
        f"vendedor: {result['seller_name'] or 'ausente'}",
        (
            f"compra única: {money(result['price'])}"
            + (
                f" ({result['discount_percent']}% OFF sobre {money(result['list_price'])})"
                if result["discount_percent"] is not None
                else ""
            )
        ),
        (
            f"pix: {money(result['pix_price'])}"
            + (
                f" ({result['pix_discount_percent']}% de desconto)"
                if result["pix_discount_percent"] is not None
                else ""
            )
        ),
        f"assinatura: {result['subscription_offer_text'] or 'ausente'}",
        f"avaliação: {result['rating_value'] if result['rating_value'] is not None else 'ausente'}"
        f" ({result['review_count'] if result['review_count'] is not None else 'sem contagem'})",
        f"quantidade: {result['unit_quantity'] if result['unit_quantity'] is not None else 'ausente'}",
        f"coleta: {result['collection_status']}",
        f"qualidade: {result['quality_status']}",
        f"scan: {result['report'].scan_status}",
    ]
    if result["error_message"]:
        lines.append(f"erro: {result['error_message']}")
    if result["report"].error:
        lines.append(f"erro do Soda: {result['report'].error}")
    for check in result["report"].checks:
        lines.append(f"  - {check.outcome}: {check.name}")
    for check in result["report"].warned:
        lines.append(f"aviso: {check.name}")
    if result["quality_status"] == "approved":
        lines.append(f"histórico: visível em {result['schema']}.coffee_price_history")
    else:
        lines.append("histórico: esta observação não entra na view aprovada")
    if result["first_approved"]:
        lines.append(
            "conferência manual: compare esta primeira coleta com a página antes de confiar na série"
        )
    return "\n".join(lines)


def _success_row(run_id, snapshot: OfferSnapshot, collected_at, evidence_path, evidence_hash) -> dict:
    return {
        "run_id": run_id,
        "product_name": snapshot.product_name,
        "brand": snapshot.brand,
        "variant": snapshot.variant,
        "weight_g": snapshot.weight_g,
        "site_name": snapshot.site_name,
        "product_url": snapshot.product_url,
        "seller_name": snapshot.seller_name,
        "price": snapshot.price,
        "currency": snapshot.currency,
        "price_condition": snapshot.price_condition,
        "list_price": snapshot.list_price,
        "discount_percent": snapshot.discount_percent,
        "pix_price": snapshot.pix_price,
        "pix_discount_percent": snapshot.pix_discount_percent,
        "subscription_reference_price": snapshot.subscription_reference_price,
        "subscription_extra_discount_percent": snapshot.subscription_extra_discount_percent,
        "subscription_offer_text": snapshot.subscription_offer_text,
        "rating_value": snapshot.rating_value,
        "review_count": snapshot.review_count,
        "unit_quantity": snapshot.unit_quantity,
        "collected_at": collected_at,
        "raw_price_text": snapshot.raw_price_text,
        "extraction_method": snapshot.extraction_method,
        "parser_version": snapshot.parser_version,
        "evidence_path": evidence_path,
        "evidence_sha256": evidence_hash,
        "collection_status": "success",
        "quality_status": "pending",
        "error_message": None,
    }


def _failure_row(run_id, collected_at, status: str, message: str, catalog: dict | None = None) -> dict:
    catalog = catalog or PRODUCT
    return {
        "run_id": run_id,
        "product_name": catalog["product_name"],
        "brand": catalog["brand"],
        "variant": catalog["variant"],
        "weight_g": catalog["weight_g"],
        "site_name": catalog["site_name"],
        "product_url": catalog["product_url"],
        "seller_name": None,
        "price": None,
        "currency": None,
        "price_condition": catalog["price_condition"],
        "list_price": None,
        "discount_percent": None,
        "pix_price": None,
        "pix_discount_percent": None,
        "subscription_reference_price": None,
        "subscription_extra_discount_percent": None,
        "subscription_offer_text": None,
        "rating_value": None,
        "review_count": None,
        "unit_quantity": None,
        "collected_at": collected_at,
        "raw_price_text": None,
        "extraction_method": None,
        "parser_version": PARSER_VERSION,
        "evidence_path": None,
        "evidence_sha256": None,
        "collection_status": status,
        "quality_status": "pending",
        "error_message": message,
    }


def _check_evidence(snapshot: OfferSnapshot, document: dict) -> None:
    if document["one_time_price"] != f"{snapshot.price:.2f}" and document["one_time_price"] != str(snapshot.price):
        raise CollectionProblem("error", "A evidência não confere com o preço normalizado")
    if document["list_price"] != f"{snapshot.list_price:.2f}":
        raise CollectionProblem("error", "A evidência não confere com o preço cheio")
    if document["pix_price"] != f"{snapshot.pix_price:.2f}":
        raise CollectionProblem("error", "A evidência não confere com o preço no Pix")
    if snapshot.subscription_reference_price is None:
        if document.get("subscription_offer_text"):
            raise CollectionProblem("error", "A evidência inventou uma assinatura que a página não mostra")
        return
    if document["subscription_reference_price"] != f"{snapshot.subscription_reference_price:.2f}":
        raise CollectionProblem("error", "A evidência não confere com a referência da assinatura")
