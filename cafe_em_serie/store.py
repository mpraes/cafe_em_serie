"""Persistência parametrizada. Não cria banco, usuário nem preço zero."""

from __future__ import annotations

import os
import re
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg import ClientCursor, sql
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parent.parent
IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]*$")

OBSERVATION_COLUMNS = (
    "run_id",
    "product_name",
    "brand",
    "variant",
    "weight_g",
    "site_name",
    "product_url",
    "seller_name",
    "price",
    "currency",
    "price_condition",
    "list_price",
    "discount_percent",
    "pix_price",
    "pix_discount_percent",
    "subscription_reference_price",
    "subscription_extra_discount_percent",
    "subscription_offer_text",
    "rating_value",
    "review_count",
    "unit_quantity",
    "collected_at",
    "raw_price_text",
    "extraction_method",
    "parser_version",
    "evidence_path",
    "evidence_sha256",
    "collection_status",
    "quality_status",
    "error_message",
)


class DuplicateRun(Exception):
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        super().__init__(f"A execução {run_id} já foi persistida")


def connect() -> psycopg.Connection:
    load_dotenv(ROOT / ".env")
    missing = [name for name in ("PSQL_HOST", "PSQL_PORT", "PSQL_USER", "PSQL_PASSWORD", "PSQL_DB") if not os.getenv(name)]
    if missing:
        raise RuntimeError(f"Variáveis ausentes: {', '.join(missing)}")
    return psycopg.connect(
        host=os.environ["PSQL_HOST"],
        port=int(os.environ["PSQL_PORT"]),
        user=os.environ["PSQL_USER"],
        password=os.environ["PSQL_PASSWORD"],
        dbname=os.environ["PSQL_DB"],
        connect_timeout=10,
    )


def database_name() -> str:
    load_dotenv(ROOT / ".env")
    return os.environ["PSQL_DB"]


def target_schema() -> str:
    load_dotenv(ROOT / ".env")
    return os.getenv("PSQL_SCHEMA", "staging")


def apply_schema(conn: psycopg.Connection, schema: str | None = None) -> None:
    schema = schema or target_schema()
    _check_identifier(schema)
    conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
    script = (ROOT / "schema.sql").read_text(encoding="utf-8")
    script = script.replace("staging.", f"{schema}.")
    with ClientCursor(conn) as cursor:
        cursor.execute(script)
    conn.commit()


def insert_observation(conn: psycopg.Connection, row: dict, schema: str | None = None) -> int:
    schema = schema or target_schema()
    _check_identifier(schema)
    for column in ("price", "list_price", "pix_price", "subscription_reference_price"):
        if row.get(column) == 0:
            raise ValueError(f"{column} não pode ser zero")
    table = sql.Identifier(schema, "coffee_price_observation")
    statement = sql.SQL(
        "INSERT INTO {table} ({columns}) VALUES ({values}) RETURNING id"
    ).format(
        table=table,
        columns=sql.SQL(", ").join(sql.Identifier(column) for column in OBSERVATION_COLUMNS),
        values=sql.SQL(", ").join(sql.Placeholder() for _ in OBSERVATION_COLUMNS),
    )
    try:
        cursor = conn.execute(statement, [row.get(column) for column in OBSERVATION_COLUMNS])
        inserted = cursor.fetchone()
        conn.commit()
    except psycopg.errors.UniqueViolation as exc:
        conn.rollback()
        raise DuplicateRun(str(row["run_id"])) from exc
    return int(inserted[0])


def update_quality(
    conn: psycopg.Connection,
    observation_id: int,
    quality_status: str,
    schema: str | None = None,
) -> None:
    schema = schema or target_schema()
    _check_identifier(schema)
    conn.execute(
        sql.SQL(
            "UPDATE {table} SET quality_status = %s WHERE id = %s"
        ).format(table=sql.Identifier(schema, "coffee_price_observation")),
        (quality_status, observation_id),
    )
    conn.commit()


def insert_scan(
    conn: psycopg.Connection,
    row: dict,
    schema: str | None = None,
) -> None:
    schema = schema or target_schema()
    _check_identifier(schema)
    conn.execute(
        sql.SQL(
            """
            INSERT INTO {table}
                (run_id, observation_id, scanned_at, scan_status, result_json)
            VALUES (%s, %s, %s, %s, %s)
            """
        ).format(table=sql.Identifier(schema, "dq_scan_result")),
        (
            row["run_id"],
            row["observation_id"],
            row["scanned_at"],
            row["scan_status"],
            Jsonb(row["result_json"]),
        ),
    )
    conn.commit()


def approved_count(conn: psycopg.Connection, product_url: str, schema: str | None = None) -> int:
    schema = schema or target_schema()
    _check_identifier(schema)
    cursor = conn.execute(
        sql.SQL(
            """
            SELECT count(*)
            FROM {table}
            WHERE product_url = %s
              AND collection_status = 'success'
              AND quality_status = 'approved'
            """
        ).format(table=sql.Identifier(schema, "coffee_price_observation")),
        (product_url,),
    )
    return int(cursor.fetchone()[0])


def _check_identifier(name: str) -> None:
    if not IDENTIFIER.fullmatch(name):
        raise ValueError(f"Identificador SQL inválido: {name}")
