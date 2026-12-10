"""Cadastro das ofertas do Mercafé e regras de exibição da loja."""

from decimal import Decimal

PARSER_VERSION = "1"
EXTRACTION_METHOD = "next_data_jsonld_storefront_rules"
HTTP_TIMEOUT_SECONDS = 20
USER_AGENT = "CafeEmSerie/0.1 (coleta manual de uma oferta)"

# A vitrine calcula o Pix como 95% do preço da oferta e escreve "5% de desconto".
# A assinatura mostra o mesmo preço da compra única seguido de "+ 5% de desconto".
# Esses percentuais estão no JavaScript da página, não no JSON do produto.
PIX_MULTIPLIER = Decimal("0.95")
PIX_DISCOUNT_PERCENT = 5
SUBSCRIPTION_EXTRA_DISCOUNT_PERCENT = 5
UNIT_QUANTITY = 1
DISPLAY_SELLER_FOR_IDENTIFIER_ONE = "Mercafé"

PRICE_CONDITION = (
    "preço público de uma unidade, sem frete, cupom personalizado, assinatura ou kit"
)

def _offer(name: str, sku: str, slug: str) -> dict:
    return {
        "product_name": name,
        "brand": "Tres Coracoes",
        "variant": "Torrado e Moido",
        "weight_g": 250,
        "sku": sku,
        "site_name": "mercafe",
        "product_url": f"https://www.mercafe.com.br/{slug}/p",
        "expected_host": "www.mercafe.com.br",
        "price_condition": PRICE_CONDITION,
    }


def _savegnago(name: str, sku: str, slug: str) -> dict:
    return {
        "product_name": name,
        "brand": "Tres Coracoes",
        "variant": "Em Po",
        "weight_g": 250,
        "sku": sku,
        "site_name": "savegnago",
        "product_url": f"https://www.savegnago.com.br/{slug}/p",
        "expected_host": "www.savegnago.com.br",
        "price_condition": PRICE_CONDITION,
    }


def _magalu(name: str, sku: str, slug: str) -> dict:
    return {
        "product_name": name,
        "brand": "Tres Coracoes",
        "variant": "Torrado e Moido",
        "weight_g": 250,
        "sku": sku,
        "site_name": "magalu",
        "product_url": f"https://www.magazineluiza.com.br/{slug}/p/{sku}/me/cfee/",
        "expected_host": "www.magazineluiza.com.br",
        "price_condition": PRICE_CONDITION,
    }


PRODUCTS = (
    _offer(
        "Café Torrado e Moído Mogiana Paulista Gourmet 3 Corações Pacote 250g",
        "20039353",
        "cafe-torrado-e-moido-3-coracoes-gourmet-mogiana-paulista-pacote-250g-20039353",
    ),
    _offer(
        "Café Torrado e Moído Cerrado Mineiro Gourmet 3 Corações Pacote 250g",
        "20039354",
        "cafe-torrado-e-moido-3-coracoes-gourmet-cerrado-mineiro-pacote-250g-20039354",
    ),
    _offer(
        "Café Torrado e Moído Sul de Minas Gourmet 3 Corações Pacote 250g",
        "20039355",
        "cafe-torrado-e-moido-3-coracoes-gourmet-sul-de-minas-pacote-250g-20039355",
    ),
    _offer(
        "Café Torrado e Moído Dark Roast Gourmet 3 Corações Pacote 250g",
        "20040621",
        "cafe-torrado-e-moido-3-coracoes-gourmet-dark-roast-pacote-250g-20040621",
    ),
    _magalu(
        "Café Torrado e Moído Mogiana Paulista Gourmet 3 Corações Pacote 250g",
        "kae67k6k09",
        "cafe-torrado-e-moido-mogiana-paulista-gourmet-3-coracoes-pacote-250g",
    ),
    _magalu(
        "Café Torrado e Moído Cerrado Mineiro Gourmet 3 Corações Pacote 250g",
        "fakhh736fj",
        "cafe-torrado-e-moido-cerrado-mineiro-gourmet-3-coracoes-pacote-250g",
    ),
    _magalu(
        "Café Torrado e Moído Sul de Minas Gourmet 3 Corações Pacote 250g",
        "aha9ha55kb",
        "cafe-torrado-e-moido-sul-de-minas-gourmet-3-coracoes-pacote-250g",
    ),
    _magalu(
        "Café Torrado e Moído Dark Roast Gourmet 3 Corações Pacote 250g",
        "ffha463314",
        "cafe-torrado-e-moido-dark-roast-gourmet-3-coracoes-pacote-250g",
    ),
    _savegnago(
        "Café 3 Corações Gourmet 250g Dark Roast",
        "20182",
        "cafe-3-coracoes-gourmet-250g-dark-roast",
    ),
    _savegnago(
        "Café 3 Corações 250g Gourmet Sul De Minas",
        "512",
        "cafe-3-coracoes-250g-gourmet-sul-de-minas",
    ),
    _savegnago(
        "Café 3 Corações 250g Gourmet Cerrado Mineiro",
        "2982",
        "cafe-3-coracoes-250g-gomert-cerrado-mineiro",
    ),
    _savegnago(
        "Café 3 Corações 250g Gourmet Mogiana Paulista",
        "9985",
        "cafe-3-coracoes-250g-gourmet-mogiana-paulista",
    ),
)
PRODUCT = PRODUCTS[0]


def select_products(skus: list[str] | None = None) -> tuple[dict, ...]:
    if not skus:
        return PRODUCTS
    by_sku = {item["sku"]: item for item in PRODUCTS}
    missing = [sku for sku in skus if sku not in by_sku]
    if missing:
        known = ", ".join(item["sku"] for item in PRODUCTS)
        raise SystemExit(f"SKU fora do cadastro: {', '.join(missing)}. Cadastrados: {known}")
    return tuple(by_sku[sku] for sku in skus)

DATA_SOURCE_NAME = "cafe_postgres"
STAGING_SCHEMA = "staging"
OBSERVATION_TABLE = "coffee_price_observation"
HISTORY_VIEW = "coffee_price_history"
SCAN_TABLE = "dq_scan_result"
