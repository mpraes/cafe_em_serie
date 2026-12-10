"""Coleta manual de uma oferta e validação local com Soda."""

import argparse

from cafe_em_serie.catalog import select_products
from cafe_em_serie.pipeline import collect_once, format_report
from cafe_em_serie.quality import verify_history
from cafe_em_serie.store import apply_schema, connect, target_schema


def main() -> None:
    parser = argparse.ArgumentParser(description="Coleta uma oferta do Café em Série")
    parser.add_argument("--init-db", action="store_true", help="Cria tabelas e view no schema de staging")
    parser.add_argument("--history", action="store_true", help="Roda o contrato opcional de freshness")
    parser.add_argument("--run-id", help="Reutiliza um UUID. Só vale com um SKU")
    parser.add_argument("skus", nargs="*", help="SKUs do cadastro. Sem argumento, coleta todos")
    args = parser.parse_args()

    conn = connect()
    try:
        if args.init_db:
            apply_schema(conn)
            print(f"Tabelas e view criadas em {target_schema()}.")
            return
        if args.history:
            report = verify_history()
            print(f"scan: {report.scan_status}")
            if report.error:
                print(f"erro do Soda: {report.error}")
            for check in report.checks:
                print(f"  - {check.outcome}: {check.name}")
            return
        products = select_products(args.skus)
        if args.run_id and len(products) != 1:
            raise SystemExit("--run-id vale para um SKU de cada vez")
        for index, product in enumerate(products):
            if index:
                print()
            print(format_report(collect_once(conn, run_id=args.run_id, catalog=product)))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
