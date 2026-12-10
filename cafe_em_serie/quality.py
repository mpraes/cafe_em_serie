"""Executa o contrato Soda local e traduz o resultado em approved, rejected ou pending."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from cafe_em_serie.catalog import DATA_SOURCE_NAME, PRODUCT

ROOT = Path(__file__).resolve().parent.parent
DATA_SOURCE_FILE = ROOT / "soda" / "configuration.yml"
OBSERVATION_CONTRACT = ROOT / "soda" / "observation_contract.yml"
HISTORY_CONTRACT = ROOT / "soda" / "history_contract.yml"


@dataclass
class CheckReport:
    name: str
    outcome: str
    check_type: str


@dataclass
class ScanReport:
    executed: bool
    scan_status: str
    checks: list[CheckReport] = field(default_factory=list)
    error: str | None = None

    @property
    def failed(self) -> list[CheckReport]:
        return [check for check in self.checks if check.outcome == "FAILED"]

    @property
    def warned(self) -> list[CheckReport]:
        return [check for check in self.checks if check.outcome == "WARNED"]


def decide(collection_status: str, report: ScanReport) -> str:
    """Soda com erro nunca aprova. Aviso não rejeita. Coleta falha não entra no histórico."""
    if not report.executed or report.error or report.scan_status == "error":
        return "pending"
    if not report.checks or any(check.outcome == "NOT_EVALUATED" for check in report.checks):
        return "pending"
    if report.failed:
        return "rejected"
    if collection_status != "success":
        return "rejected"
    return "approved"


def contract_variables(
    run_id: str,
    *,
    product: dict | None = None,
    warn_ratio: str | None = None,
) -> dict[str, str]:
    ratio = warn_ratio
    if ratio is None:
        ratio = os.getenv("PRICE_CHANGE_WARN_RATIO", "0")
    catalog = product or PRODUCT
    return {
        "RUN_ID": run_id,
        "EXPECTED_PRODUCT_NAME": _sql_text(catalog["product_name"]),
        "EXPECTED_BRAND": _sql_text(catalog["brand"]),
        "EXPECTED_VARIANT": _sql_text(catalog["variant"]),
        "EXPECTED_WEIGHT_G": str(catalog["weight_g"]),
        "EXPECTED_SITE_NAME": _sql_text(catalog["site_name"]),
        "EXPECTED_PRODUCT_URL": _sql_text(catalog["product_url"]),
        "EXPECTED_PRICE_CONDITION": _sql_text(catalog["price_condition"]),
        "CLOCK_SKEW_SECONDS": os.getenv("CLOCK_SKEW_SECONDS", "120"),
        "PRICE_CHANGE_WARN_RATIO": ratio,
    }


def verify_observation(
    run_id: str,
    contract_path: Path | None = None,
    product: dict | None = None,
) -> ScanReport:
    return _verify(
        contract_path or OBSERVATION_CONTRACT,
        contract_variables(run_id, product=product),
    )


def verify_history(product_url: str | None = None) -> ScanReport:
    return _verify(
        HISTORY_CONTRACT,
        {"PRODUCT_URL": _sql_text(product_url or PRODUCT["product_url"])},
    )


def _verify(contract_path: Path, variables: dict[str, str]) -> ScanReport:
    os.environ.setdefault("SODA_CORE_TELEMETRY_ENABLED", "false")
    try:
        from soda_core.contracts import verify_contract_locally

        session = verify_contract_locally(
            data_source_file_path=str(DATA_SOURCE_FILE),
            contract_file_path=str(contract_path),
            variables=variables,
            publish=False,
        )
    except Exception as exc:
        return ScanReport(executed=False, scan_status="error", error=_redact(str(exc)))

    if getattr(session, "has_errors", False):
        return ScanReport(
            executed=True,
            scan_status="error",
            error=_redact(getattr(session, "get_errors_str", lambda: "erro ao executar o Soda")()),
        )

    results = list(getattr(session, "contract_verification_results", []) or [])
    if len(results) != 1:
        return ScanReport(executed=True, scan_status="error", error="O Soda não devolveu um contrato")

    contract_result = results[0]
    if getattr(contract_result, "has_errors", False):
        return ScanReport(
            executed=True,
            scan_status="error",
            error=_redact(contract_result.get_errors_str()),
        )

    checks = [_check_report(item) for item in contract_result.check_results]
    if any(check.outcome == "FAILED" for check in checks):
        status = "failed"
    elif any(check.outcome == "WARNED" for check in checks):
        status = "warned"
    elif checks and all(check.outcome == "PASSED" for check in checks):
        status = "passed"
    else:
        status = "error"
    return ScanReport(executed=True, scan_status=status, checks=checks)


def result_json(report: ScanReport) -> dict:
    return {
        "scan_status": report.scan_status,
        "error": report.error,
        "checks": [
            {"name": check.name, "type": check.check_type, "outcome": check.outcome}
            for check in report.checks
        ],
    }


def _check_report(item) -> CheckReport:
    check = item.check
    return CheckReport(
        name=str(getattr(check, "name", None) or getattr(check, "type", "check")),
        outcome=_outcome(item.outcome),
        check_type=str(getattr(check, "type", "")),
    )


def _outcome(value) -> str:
    raw = getattr(value, "name", None) or getattr(value, "value", None) or value
    return str(raw).split(".")[-1].upper()


def _sql_text(value: str) -> str:
    return value.replace("'", "''")


def _redact(message: str) -> str:
    secret = os.getenv("PSQL_PASSWORD", "")
    if secret:
        message = message.replace(secret, "***")
    return message[:1000]


def data_source_name() -> str:
    return DATA_SOURCE_NAME
