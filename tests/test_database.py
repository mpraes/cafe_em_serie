import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from cafe_em_serie.catalog import PRICE_CONDITION, PRODUCT
from cafe_em_serie.pipeline import collect_once
from cafe_em_serie.quality import OBSERVATION_CONTRACT, decide, verify_observation
from cafe_em_serie.store import (
    DuplicateRun,
    apply_schema,
    connect,
    database_name,
    insert_observation,
    update_quality,
)
from tests.sample_page import sample_page

SCHEMA = "cafe_em_serie_test"


@pytest.fixture(scope="module")
def soda_db(tmp_path_factory):
    try:
        conn = connect()
        conn.execute("SELECT 1")
    except Exception as exc:
        pytest.skip(f"PostgreSQL indisponível para o teste isolado: {exc}")

    conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
    conn.commit()
    apply_schema(conn, SCHEMA)
    contract = tmp_path_factory.mktemp("soda") / "observation_contract.yml"
    text = OBSERVATION_CONTRACT.read_text(encoding="utf-8")
    text = text.replace("cofee_series", database_name())
    text = text.replace("/staging/", f"/{SCHEMA}/")
    text = text.replace("staging.coffee_price_observation", f"{SCHEMA}.coffee_price_observation")
    contract.write_text(text, encoding="utf-8")
    yield conn, contract
    conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
    conn.commit()
    conn.close()


def test_coleta_valida_fica_aprovada_e_visivel(soda_db):
    conn, contract = soda_db
    result = collect_once(conn, html=sample_page(), schema=SCHEMA, contract_path=contract)

    assert result["collection_status"] == "success"
    assert result["quality_status"] == "approved"
    assert result["price"] == Decimal("23.99")
    assert result["list_price"] == Decimal("32.49")
    assert result["pix_price"] == Decimal("22.79")
    assert result["seller_name"] == "Mercafé"
    assert result["review_count"] == 168
    assert _in_history(conn, result["run_id"]) is True


def test_preco_ausente_em_coleta_sucesso_nao_entra_no_historico(soda_db):
    conn, contract = soda_db
    run_id = _insert_variant(conn, price=None, list_price=None, pix_price=None, subscription_reference_price=None)
    status = _classify(conn, contract, run_id, "success")

    assert status == "rejected"
    assert _in_history(conn, run_id) is False


def test_preco_negativo_e_preservado_fora_do_historico(soda_db):
    conn, contract = soda_db
    run_id = _insert_variant(conn, price=Decimal("-1.00"))
    status = _classify(conn, contract, run_id, "success")

    assert status == "rejected"
    assert _stored_price(conn, run_id) == Decimal("-1.00")
    assert _in_history(conn, run_id) is False


def test_marca_diferente_e_rejeitada(soda_db):
    conn, contract = soda_db
    run_id = _insert_variant(conn, brand="Outra Marca")

    assert _classify(conn, contract, run_id, "success") == "rejected"
    assert _in_history(conn, run_id) is False


def test_peso_diferente_e_rejeitado(soda_db):
    conn, contract = soda_db
    run_id = _insert_variant(conn, weight_g=500)

    assert _classify(conn, contract, run_id, "success") == "rejected"


def test_moeda_diferente_de_brl_e_rejeitada(soda_db):
    conn, contract = soda_db
    run_id = _insert_variant(conn, currency="USD")

    assert _classify(conn, contract, run_id, "success") == "rejected"
    assert _in_history(conn, run_id) is False


def test_mesma_tentativa_nao_e_gravada_duas_vezes(soda_db):
    conn, _contract = soda_db
    row = _row()
    insert_observation(conn, row, schema=SCHEMA)
    with pytest.raises(DuplicateRun):
        insert_observation(conn, row, schema=SCHEMA)

    count = conn.execute(
        f"SELECT count(*) FROM {SCHEMA}.coffee_price_observation WHERE run_id = %s",
        (row["run_id"],),
    ).fetchone()[0]
    assert count == 1


def test_mesmo_preco_em_execucoes_diferentes_e_permitido(soda_db):
    conn, contract = soda_db
    first = collect_once(conn, html=sample_page(), schema=SCHEMA, contract_path=contract)
    second = collect_once(conn, html=sample_page(), schema=SCHEMA, contract_path=contract)

    assert first["run_id"] != second["run_id"]
    assert first["price"] == second["price"]
    assert first["quality_status"] == "approved"
    assert second["quality_status"] == "approved"
    assert _in_history(conn, first["run_id"]) is True
    assert _in_history(conn, second["run_id"]) is True


def test_erro_do_soda_nao_aprova(soda_db):
    conn, _contract = soda_db
    result = collect_once(
        conn,
        html=sample_page(),
        schema=SCHEMA,
        contract_path=Path("/tmp/contrato-soda-inexistente.yml"),
    )

    assert result["quality_status"] == "pending"
    assert _in_history(conn, result["run_id"]) is False


def test_rejeicao_antiga_nao_bloqueia_execucao_nova(soda_db):
    conn, contract = soda_db
    rejected = _insert_variant(conn, currency="USD")
    assert _classify(conn, contract, rejected, "success") == "rejected"

    fresh = collect_once(conn, html=sample_page(), schema=SCHEMA, contract_path=contract)

    assert fresh["quality_status"] == "approved"
    assert _in_history(conn, fresh["run_id"]) is True


def test_preco_zero_e_recusado(soda_db):
    conn, _contract = soda_db
    with pytest.raises(Exception):
        conn.execute(
            f"""
            INSERT INTO {SCHEMA}.coffee_price_observation (
                run_id, collected_at, collection_status, quality_status, price
            ) VALUES (%s, %s, 'error', 'pending', 0)
            """,
            (str(uuid.uuid4()), datetime.now(timezone.utc)),
        )
        conn.commit()
    conn.rollback()


def _classify(conn, contract, run_id, collection_status) -> str:
    report = verify_observation(run_id, contract)
    status = decide(collection_status, report)
    observation_id = conn.execute(
        f"SELECT id FROM {SCHEMA}.coffee_price_observation WHERE run_id = %s",
        (run_id,),
    ).fetchone()[0]
    update_quality(conn, observation_id, status, schema=SCHEMA)
    return status


def _insert_variant(conn, **changes) -> str:
    row = _row()
    row.update(changes)
    insert_observation(conn, row, schema=SCHEMA)
    return row["run_id"]


def _row() -> dict:
    now = datetime.now(timezone.utc)
    price = Decimal("23.99")
    list_price = Decimal("32.49")
    return {
        "run_id": str(uuid.uuid4()),
        "product_name": PRODUCT["product_name"],
        "brand": PRODUCT["brand"],
        "variant": PRODUCT["variant"],
        "weight_g": PRODUCT["weight_g"],
        "site_name": PRODUCT["site_name"],
        "product_url": PRODUCT["product_url"],
        "seller_name": "Mercafé",
        "price": price,
        "currency": "BRL",
        "price_condition": PRICE_CONDITION,
        "list_price": list_price,
        "discount_percent": 26,
        "pix_price": Decimal("22.79"),
        "pix_discount_percent": 5,
        "subscription_reference_price": price,
        "subscription_extra_discount_percent": 5,
        "subscription_offer_text": "R$ 23,99 + 5% de desconto",
        "rating_value": Decimal("5.0"),
        "review_count": 168,
        "unit_quantity": 1,
        "collected_at": now,
        "raw_price_text": "listPrice=32.49;price=23.99;lowPrice=23.99",
        "extraction_method": "teste",
        "parser_version": "1",
        "evidence_path": "evidence/teste.json",
        "evidence_sha256": "a" * 64,
        "collection_status": "success",
        "quality_status": "pending",
        "error_message": None,
    }


def _in_history(conn, run_id) -> bool:
    count = conn.execute(
        f"SELECT count(*) FROM {SCHEMA}.coffee_price_history WHERE run_id = %s",
        (run_id,),
    ).fetchone()[0]
    return count == 1


def _stored_price(conn, run_id):
    return conn.execute(
        f"SELECT price FROM {SCHEMA}.coffee_price_observation WHERE run_id = %s",
        (run_id,),
    ).fetchone()[0]
