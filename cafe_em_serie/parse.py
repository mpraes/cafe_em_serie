"""Lê a oferta estruturada da página e separa cada condição de preço."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from cafe_em_serie.catalog import (
    DISPLAY_SELLER_FOR_IDENTIFIER_ONE,
    EXTRACTION_METHOD,
    PARSER_VERSION,
    PIX_DISCOUNT_PERCENT,
    PIX_MULTIPLIER,
    PRODUCT,
    SUBSCRIPTION_EXTRA_DISCOUNT_PERCENT,
    UNIT_QUANTITY,
)

MONEY = Decimal("0.01")
IN_STOCK = "https://schema.org/InStock"


class CollectionProblem(Exception):
    def __init__(self, status: str, message: str) -> None:
        if status not in {"unavailable", "error"}:
            raise ValueError(status)
        self.status = status
        super().__init__(message)


@dataclass(frozen=True)
class OfferSnapshot:
    product_name: str
    brand: str
    variant: str
    weight_g: int
    site_name: str
    product_url: str
    seller_name: str
    price: Decimal
    currency: str
    price_condition: str
    list_price: Decimal
    discount_percent: int
    pix_price: Decimal
    pix_discount_percent: int
    subscription_reference_price: Decimal | None
    subscription_extra_discount_percent: int | None
    subscription_offer_text: str | None
    rating_value: Decimal | None
    review_count: int | None
    unit_quantity: int
    raw_price_text: str
    extraction_method: str
    parser_version: str
    evidence: dict[str, Any]


def parse_offer(html: str, catalog: dict[str, Any] | None = None) -> OfferSnapshot:
    catalog = catalog or PRODUCT
    if catalog.get("site_name") == "magalu":
        return _parse_magalu(html, catalog)
    if catalog.get("site_name") == "savegnago":
        return _parse_savegnago(html, catalog)
    next_data = _next_data(html)
    page = next_data["props"]["pageProps"]
    product = page["product"]
    api_product = _one(page.get("productApiData"), "productApiData")
    json_ld = _json_ld_product(html)

    sku = str(product.get("sku") or "")
    if sku != catalog["sku"] or not _url_has_sku(catalog["product_url"], catalog["sku"]):
        raise CollectionProblem("error", f"SKU da página ({sku}) não é o cadastro {catalog['sku']}")

    page_name = str(product.get("name") or "")
    if _fold(page_name) != _fold(catalog["product_name"]):
        raise CollectionProblem("error", "O nome na página não corresponde ao produto cadastrado")

    offers = product.get("offers") or {}
    offer_list = offers.get("offers") or []
    if len(offer_list) != 1:
        raise CollectionProblem("error", f"A página tem {len(offer_list)} ofertas; não escolhi uma")
    offer = offer_list[0]

    availability = str(offer.get("availability") or "")
    if availability != IN_STOCK:
        raise CollectionProblem("unavailable", f"Oferta indisponível: {availability or 'sem status'}")

    currency = str(offers.get("priceCurrency") or offer.get("priceCurrency") or "")
    if currency != "BRL" or str(offer.get("priceCurrency") or currency) != "BRL":
        raise CollectionProblem("error", f"Moeda inesperada: {currency!r}")

    list_price = _money(offer.get("listPrice"), "listPrice")
    offer_price = _money(offer.get("price"), "price")
    low_price = _money(offers.get("lowPrice"), "lowPrice")
    high_price = _money(offers.get("highPrice"), "highPrice")
    if low_price != offer_price or high_price != offer_price:
        raise CollectionProblem(
            "error",
            "lowPrice, highPrice e price divergem; a compra única ficaria ambígua",
        )

    commercial = _commercial_offer(api_product)
    if commercial["Price"] != offer_price or commercial["ListPrice"] != list_price:
        raise CollectionProblem("error", "O preço comercial da VTEX não confirma o preço da oferta")
    if commercial["FullSellingPrice"] != offer_price:
        raise CollectionProblem("error", "FullSellingPrice diverge do preço da oferta")
    _require_same_money(commercial["installment_totals"], offer_price, "parcela")

    ld_price = _money((json_ld.get("offers") or {}).get("lowPrice"), "json-ld lowPrice")
    ld_high = _money((json_ld.get("offers") or {}).get("highPrice"), "json-ld highPrice")
    if ld_price != offer_price or ld_high != offer_price:
        raise CollectionProblem("error", "O JSON-LD não confirma o preço da oferta")
    if str((json_ld.get("offers") or {}).get("priceCurrency") or "") != "BRL":
        raise CollectionProblem("error", "O JSON-LD não está em BRL")

    your_views = (page.get("yourViews") or {}).get("Element") or {}
    rating, reviews = _rating(your_views, json_ld.get("aggregateRating") or {})

    page_brand = str((product.get("brand") or {}).get("name") or "")
    if _fold(page_brand) != _fold(catalog["brand"]):
        raise CollectionProblem("error", f"Marca da página ({page_brand}) não é a cadastrada")

    variant = str(_first_spec(api_product, "Formato") or "")
    if _fold(variant) != _fold(catalog["variant"]):
        raise CollectionProblem("error", f"Variação da página ({variant}) não é a cadastrada")

    weight = _weight_grams(_first_spec(api_product, "Embalagem"))
    if weight != catalog["weight_g"] or weight != _weight_grams(page_name):
        raise CollectionProblem("error", f"Peso da página ({weight}) não é o cadastrado")

    seller_identifier = str((offer.get("seller") or {}).get("identifier") or "")
    source_seller = str(commercial["sellerName"] or "")
    if seller_identifier == "1":
        seller_name = DISPLAY_SELLER_FOR_IDENTIFIER_ONE
    elif source_seller:
        seller_name = source_seller
    else:
        raise CollectionProblem("error", "A página não informa quem vende a oferta")

    one_time = offer_price
    discount = _percent_off(list_price, one_time)
    pix_price = (one_time * PIX_MULTIPLIER).quantize(MONEY, rounding=ROUND_HALF_UP)
    _require_pix_on_screen(product)
    subscription = _subscription_offer(product, one_time)
    raw_price_text = (
        f"listPrice={_plain(list_price)};price={_plain(offer_price)};lowPrice={_plain(low_price)}"
    )

    evidence = {
        "sku": sku,
        "page_product_name": page_name,
        "page_brand": page_brand,
        "page_variant": variant,
        "seller_identifier": seller_identifier,
        "seller_name_displayed": seller_name,
        "source_seller_name": source_seller,
        "list_price": _plain(list_price),
        "offer_price": _plain(offer_price),
        "low_price": _plain(low_price),
        "one_time_price": _plain(one_time),
        "discount_percent": discount,
        "pix_price": _plain(pix_price),
        "pix_discount_percent": PIX_DISCOUNT_PERCENT,
        "pix_rule": "a vitrine multiplica offers.price por 0.95 e rotula 5% de desconto",
        "subscription_shown": subscription is not None,
        "subscription_reference_price": None if subscription is None else _plain(one_time),
        "subscription_extra_discount_percent": None
        if subscription is None
        else SUBSCRIPTION_EXTRA_DISCOUNT_PERCENT,
        "subscription_offer_text": None if subscription is None else subscription,
        "subscription_rule": (
            "a vitrine mostra o preço da compra única mais 5%; "
            "não publica um preço líquido de assinatura"
            if subscription is not None
            else "a página não tem activeSubscriptions; a vitrine não mostra assinatura"
        ),
        "rating_value": _plain(rating),
        "review_count": reviews,
        "unit_quantity": UNIT_QUANTITY,
        "unit_quantity_rule": "o seletor da compra inicia em 1",
        "currency": "BRL",
        "availability": availability,
        "installment_totals_match_offer_price": True,
    }

    return OfferSnapshot(
        product_name=catalog["product_name"],
        brand=catalog["brand"],
        variant=catalog["variant"],
        weight_g=catalog["weight_g"],
        site_name=catalog["site_name"],
        product_url=catalog["product_url"],
        seller_name=seller_name,
        price=one_time,
        currency="BRL",
        price_condition=catalog["price_condition"],
        list_price=list_price,
        discount_percent=discount,
        pix_price=pix_price,
        pix_discount_percent=PIX_DISCOUNT_PERCENT,
        subscription_reference_price=None if subscription is None else one_time,
        subscription_extra_discount_percent=None
        if subscription is None
        else SUBSCRIPTION_EXTRA_DISCOUNT_PERCENT,
        subscription_offer_text=subscription,
        rating_value=rating,
        review_count=reviews,
        unit_quantity=UNIT_QUANTITY,
        raw_price_text=raw_price_text,
        extraction_method=EXTRACTION_METHOD,
        parser_version=PARSER_VERSION,
        evidence=evidence,
    )


def _parse_savegnago(html: str, catalog: dict[str, Any]) -> OfferSnapshot:
    state = _vtex_state(html)
    products = [key for key in state if key.startswith("Product:") and "." not in key]
    if len(products) != 1:
        raise CollectionProblem("error", "A página não tem exatamente um produto")
    base = products[0]
    slug = base.split(":", 1)[1]
    if slug not in catalog["product_url"]:
        raise CollectionProblem("error", f"O produto {slug} não é o cadastro")
    items = [key for key in state if key.startswith(f"{base}.items.") and key.count(".") == 2]
    sellers = [key for key in state if key.startswith(f"{base}.items.0.sellers.") and key.count(".") == 4]
    if len(items) != 1 or len(sellers) != 1:
        raise CollectionProblem("error", "A página tem mais de um item ou vendedor")
    item = state[f"{base}.items.0"]
    seller = state[f"{base}.items.0.sellers.0"]
    offer = state[f"${base}.items.0.sellers.0.commertialOffer"]
    if str(item.get("itemId")) != catalog["sku"]:
        raise CollectionProblem("error", f"SKU da página ({item.get('itemId')}) não é o cadastro {catalog['sku']}")
    if item.get("unitMultiplier") != 1:
        raise CollectionProblem("error", "A unidade de venda não é 1")
    price = _money(offer.get("Price"), "preço")
    if _money(offer.get("spotPrice"), "preço à vista") != price:
        raise CollectionProblem("error", "O preço à vista diverge do preço da oferta")
    selling = state[f"${base}.priceRange.sellingPrice"]
    if _money(selling.get("lowPrice"), "faixa") != price or _money(selling.get("highPrice"), "faixa") != price:
        raise CollectionProblem("error", "A faixa de preço diverge da oferta")
    list_price = _money(offer.get("ListPrice"), "preço de lista")
    listing = state[f"${base}.priceRange.listPrice"]
    if _money(listing.get("lowPrice"), "lista") != list_price or _money(listing.get("highPrice"), "lista") != list_price:
        raise CollectionProblem("error", "A faixa de lista diverge da oferta")
    if list_price < price:
        raise CollectionProblem("error", "O preço de lista é menor que o preço da unidade")
    _require_interest_free_totals(state, base, price)
    pix = _pix_total(state, base)
    if pix != price:
        raise CollectionProblem("error", "O Pix diverge do preço da unidade")
    quantity = offer.get("AvailableQuantity")
    if not isinstance(quantity, int) or quantity < 0:
        raise CollectionProblem("error", "A quantidade disponível não veio como número")
    json_ld = _json_ld_product(html)
    aggregate = json_ld.get("offers")
    if not isinstance(aggregate, dict) or aggregate.get("@type") != "AggregateOffer":
        raise CollectionProblem("error", "O JSON-LD não trouxe uma oferta agregada")
    if aggregate.get("offerCount") != 1:
        raise CollectionProblem("error", "O JSON-LD tem mais de uma oferta")
    if _money(aggregate.get("lowPrice"), "mínimo") != price or _money(aggregate.get("highPrice"), "máximo") != price:
        raise CollectionProblem("error", "A faixa do JSON-LD diverge do preço da oferta")
    ld_offer = _one(aggregate.get("offers"), "offers")
    if _money(ld_offer.get("price"), "JSON-LD") != price:
        raise CollectionProblem("error", "O JSON-LD diverge do preço da oferta")
    ld_sku = str(ld_offer.get("sku") or "").lstrip("0")
    if ld_sku != catalog["sku"]:
        raise CollectionProblem("error", f"SKU do JSON-LD ({ld_offer.get('sku')}) não é o cadastro")
    in_stock = str(ld_offer.get("availability", "")).endswith("InStock")
    if bool(quantity) != in_stock:
        raise CollectionProblem("error", "O estoque do JSON-LD diverge da oferta")
    if not quantity:
        raise CollectionProblem("unavailable", "Produto indisponível")
    seller_name = str(seller.get("sellerName") or "")
    ld_seller = ld_offer.get("seller") or {}
    if seller_name != str(ld_seller.get("name") or ""):
        raise CollectionProblem("error", "O vendedor do JSON-LD diverge da oferta")
    name = str(state[base].get("productName") or "")
    if name != catalog["product_name"]:
        raise CollectionProblem("error", f"Nome da página ({name}) não é o cadastro")
    brand = str(state[base].get("brand") or "")
    if _fold(brand) != _fold(catalog["brand"]):
        raise CollectionProblem("error", f"Marca da página ({brand}) não é a cadastrada")
    kind = _property_value(state, base, "TIPO DE CAFE")
    if _fold(kind) != _fold(catalog["variant"]):
        raise CollectionProblem("error", f"Tipo da página ({kind}) não é o cadastro")
    weight = _weight_grams(name)
    if weight != catalog["weight_g"]:
        raise CollectionProblem("error", f"Peso da página ({weight} g) não é o cadastro")
    return OfferSnapshot(
        product_name=name,
        brand=catalog["brand"],
        variant=catalog["variant"],
        weight_g=weight,
        site_name=catalog["site_name"],
        product_url=catalog["product_url"],
        seller_name=seller_name,
        price=price,
        currency="BRL",
        price_condition=catalog["price_condition"],
        list_price=list_price,
        discount_percent=_percent_off(list_price, price),
        pix_price=pix,
        pix_discount_percent=0,
        subscription_reference_price=None,
        subscription_extra_discount_percent=None,
        subscription_offer_text=None,
        rating_value=None,
        review_count=None,
        unit_quantity=1,
        raw_price_text=f"listPrice={list_price};price={price};pix={pix}",
        extraction_method="savegnago_vtex_state",
        parser_version=PARSER_VERSION,
        evidence={
            "item_id": catalog["sku"],
            "seller_name": seller_name,
            "list_price": _plain(list_price),
            "one_time_price": _plain(price),
            "pix_price": _plain(pix),
            "available_quantity": quantity,
            "coffee_type": kind,
            "subscription_offer_text": None,
        },
    )


def _vtex_state(html: str) -> dict[str, Any]:
    marker = "__STATE__ = "
    start = html.find(marker)
    end = html.find("</script>", start)
    if start < 0 or end < 0:
        raise CollectionProblem("error", "A página não trouxe o estado da oferta")
    raw = html[start + len(marker):end].strip()
    if raw.endswith(";"):
        raw = raw[:-1]
    try:
        state = json.loads(raw, parse_float=Decimal)
    except json.JSONDecodeError as exc:
        raise CollectionProblem("error", "O estado da oferta não é JSON") from exc
    if not isinstance(state, dict):
        raise CollectionProblem("error", "O estado da oferta não é um objeto")
    return state


def _property_value(state: dict[str, Any], base: str, name: str) -> str | None:
    for key, value in state.items():
        if not key.startswith(f"{base}.properties.") or not isinstance(value, dict):
            continue
        if value.get("name") != name:
            continue
        values = value.get("values")
        if isinstance(values, dict):
            values = values.get("json")
        if isinstance(values, list) and values:
            return str(values[0])
    return None


def _pix_total(state: dict[str, Any], base: str) -> Decimal:
    prefix = f"${base}.items.0.sellers.0.commertialOffer.Installments."
    totals = [
        value.get("TotalValuePlusInterestRate")
        for key, value in state.items()
        if key.startswith(prefix) and isinstance(value, dict) and value.get("PaymentSystemName") == "Pix"
    ]
    if len(totals) != 1:
        raise CollectionProblem("error", "A página não tem exatamente um Pix")
    return _money(totals[0], "Pix")


def _require_interest_free_totals(state: dict[str, Any], base: str, price: Decimal) -> None:
    prefix = f"${base}.items.0.sellers.0.commertialOffer.Installments."
    seen = False
    for key, value in state.items():
        if not key.startswith(prefix) or not isinstance(value, dict):
            continue
        if value.get("InterestRate") not in (0, Decimal(0)):
            continue
        seen = True
        if _money(value.get("TotalValuePlusInterestRate"), "parcela") != price:
            raise CollectionProblem("error", "Uma parcela sem juros diverge do preço da unidade")
    if not seen:
        raise CollectionProblem("error", "A página não trouxe parcela sem juros")


def _parse_magalu(html: str, catalog: dict[str, Any]) -> OfferSnapshot:
    """Uma oferta da Magazine Luiza. Várias lojas no mesmo anúncio não são fundidas."""
    item = _next_data(html)["props"]["pageProps"]["data"]["item"]
    json_ld = _optional_json_ld_product(html)
    product_id = str(item.get("id") or "")
    if product_id != catalog["sku"] or f"/p/{catalog['sku']}/" not in catalog["product_url"]:
        raise CollectionProblem("error", f"SKU da página ({product_id}) não é o cadastro {catalog['sku']}")

    page_name = str(item.get("title") or "")
    if _fold(page_name) != _fold(catalog["product_name"]):
        raise CollectionProblem("error", "O nome na página não corresponde ao produto cadastrado")

    offers = item.get("offers") or []
    if len(offers) != 1:
        names = ", ".join(str((offer.get("seller") or {}).get("name") or "?") for offer in offers) or "nenhuma"
        raise CollectionProblem("error", f"A página tem {len(offers)} lojas ({names}); não escolhi uma")
    offer = offers[0]

    if item.get("available") is not True or (offer.get("seller") or {}).get("available") is not True:
        raise CollectionProblem("unavailable", "Oferta indisponível na Magazine Luiza")
    ld_availability = "InStock"
    if json_ld is not None:
        ld_availability = str((json_ld.get("offers") or {}).get("availability") or "")
        if ld_availability not in {"InStock", IN_STOCK}:
            raise CollectionProblem("unavailable", f"Oferta indisponível: {ld_availability or 'sem status'}")
        if str((json_ld.get("offers") or {}).get("priceCurrency") or "") != "BRL":
            raise CollectionProblem("error", "O JSON-LD não está em BRL")

    if str(offer.get("currency") or "") != "BRL":
        raise CollectionProblem("error", f"Moeda inesperada: {offer.get('currency')!r}")

    price = _money(offer.get("price"), "price")
    list_price = _money(offer.get("listPrice"), "listPrice")
    pix = offer.get("bestPrice") or {}
    if str(pix.get("paymentMethodId") or "") != "pix":
        raise CollectionProblem("error", "O menor preço da página não está identificado como Pix")
    pix_price = _money(pix.get("totalAmount"), "Pix")
    if pix.get("discount") is None:
        raise CollectionProblem("error", "A página não informou o desconto do Pix")
    pix_discount = int(pix["discount"])
    expected_pix = (price * (Decimal(100) - Decimal(pix_discount)) / Decimal(100)).quantize(
        MONEY, rounding=ROUND_HALF_UP
    )
    if pix_price != expected_pix:
        raise CollectionProblem("error", "O valor do Pix não fecha com o desconto informado")

    installment = offer.get("bestInstallmentPlan") or {}
    if int(installment.get("installment") or 0) != 1 or installment.get("interestAmount") is None:
        raise CollectionProblem("error", "A parcela em destaque não é 1x sem juros")
    if Decimal(str(installment["interestAmount"])) != 0:
        raise CollectionProblem("error", "A parcela em destaque não é 1x sem juros")
    if _money(installment.get("totalAmount"), "parcela") != price:
        raise CollectionProblem("error", "A parcela de 1x diverge do preço da oferta")

    if json_ld is not None:
        ld_price = _money((json_ld.get("offers") or {}).get("price"), "json-ld price")
        if ld_price != price:
            raise CollectionProblem("error", "O JSON-LD não confirma o preço da oferta")
    if list_price < price:
        raise CollectionProblem("error", "O preço cheio está abaixo do preço da oferta")

    seller = offer.get("seller") or {}
    seller_name = str(seller.get("name") or "")
    if not seller_name or seller_name != str(seller.get("description") or ""):
        raise CollectionProblem("error", "O nome da loja não está consistente na oferta")

    page_brand = str((item.get("brand") or {}).get("label") or "")
    if _fold(page_brand) != _fold(catalog["brand"]):
        raise CollectionProblem("error", f"Marca da página ({page_brand}) não é a cadastrada")

    facts = _magalu_facts(item)
    variant = facts.get("formato") or catalog["variant"]
    if _fold(variant) != _fold(catalog["variant"]):
        raise CollectionProblem("error", f"Variação da página ({variant}) não é a cadastrada")
    weight = _weight_grams(facts.get("embalagem") or facts.get("Peso"))
    if weight != catalog["weight_g"] or weight != _weight_grams(page_name):
        raise CollectionProblem("error", f"Peso da página ({weight}) não é o cadastrado")
    if item.get("minimumOrderQuantity") != UNIT_QUANTITY:
        raise CollectionProblem("error", "A quantidade mínima da oferta não é 1")

    rating_block = _next_data(html)["props"]["pageProps"]["data"].get("productRating") or {}
    general = rating_block.get("general") or {}
    if "rating" not in general or "reviewCount" not in general:
        raise CollectionProblem("error", "A página não trouxe a nota agregada")
    source_rating = Decimal(str(general["rating"]))
    rating = source_rating.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    reviews = int(general["reviewCount"])
    aggregate = (json_ld or {}).get("aggregateRating") or {}
    if json_ld is not None:
        if Decimal(str(aggregate.get("ratingValue"))) != source_rating:
            raise CollectionProblem("error", "A nota do JSON-LD diverge da nota da página")
        if int(aggregate.get("reviewCount")) != reviews:
            raise CollectionProblem("error", "A contagem do JSON-LD diverge da página")

    discount = 0 if list_price == price else _percent_off(list_price, price)
    raw_price_text = (
        f"listPrice={_plain(list_price)};price={_plain(price)};pix={_plain(pix_price)}"
    )
    evidence = {
        "sku": product_id,
        "seller_sku": str(seller.get("sku") or ""),
        "seller_id": str(seller.get("id") or ""),
        "page_product_name": page_name,
        "page_brand": page_brand,
        "page_variant": variant,
        "seller_name_displayed": seller_name,
        "list_price": _plain(list_price),
        "offer_price": _plain(price),
        "low_price": _plain(price),
        "one_time_price": _plain(price),
        "discount_percent": discount,
        "pix_price": _plain(pix_price),
        "pix_discount_percent": pix_discount,
        "pix_rule": "bestPrice da oferta, método pix; o frete não entra no preço",
        "subscription_shown": False,
        "subscription_reference_price": None,
        "subscription_extra_discount_percent": None,
        "subscription_offer_text": None,
        "subscription_rule": "a vitrine não mostra um preço de assinatura",
        "rating_value": _plain(rating),
        "rating_source": format(source_rating, "f"),
        "review_count": reviews,
        "unit_quantity": UNIT_QUANTITY,
        "unit_quantity_rule": "a quantidade mínima da oferta e o seletor começam em 1",
        "currency": "BRL",
        "availability": ld_availability,
        "offer_count": 1,
    }
    return OfferSnapshot(
        product_name=catalog["product_name"],
        brand=catalog["brand"],
        variant=catalog["variant"],
        weight_g=catalog["weight_g"],
        site_name=catalog["site_name"],
        product_url=catalog["product_url"],
        seller_name=seller_name,
        price=price,
        currency="BRL",
        price_condition=catalog["price_condition"],
        list_price=list_price,
        discount_percent=discount,
        pix_price=pix_price,
        pix_discount_percent=pix_discount,
        subscription_reference_price=None,
        subscription_extra_discount_percent=None,
        subscription_offer_text=None,
        rating_value=rating,
        review_count=reviews,
        unit_quantity=UNIT_QUANTITY,
        raw_price_text=raw_price_text,
        extraction_method="magalu_next_data_offer",
        parser_version=PARSER_VERSION,
        evidence=evidence,
    )


def _magalu_facts(item: dict[str, Any]) -> dict[str, str]:
    facts: dict[str, str] = {}
    for group in item.get("factsheet") or []:
        for element in group.get("elements") or []:
            values = [str(child.get("value")) for child in element.get("elements") or [] if child.get("value")]
            if element.get("keyName") and values:
                facts[str(element["keyName"])] = values[0]
    return facts


def _next_data(html: str) -> dict[str, Any]:
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        html,
        flags=re.DOTALL,
    )
    if not match:
        raise CollectionProblem("error", "A página não trouxe __NEXT_DATA__")
    return json.loads(match.group(1), parse_float=Decimal)


def _optional_json_ld_product(html: str) -> dict[str, Any] | None:
    products = []
    for raw in re.findall(
        r'<script type="application/ld\+json">(.*?)</script>',
        html,
        flags=re.DOTALL,
    ):
        data = json.loads(raw, parse_float=Decimal)
        if isinstance(data, dict) and data.get("@type") == "Product":
            products.append(data)
    if len(products) > 1:
        raise CollectionProblem("error", f"JSON-LD de produto: {len(products)} blocos")
    return products[0] if products else None


def _json_ld_product(html: str) -> dict[str, Any]:
    products = []
    for raw in re.findall(
        r'<script type="application/ld\+json">(.*?)</script>',
        html,
        flags=re.DOTALL,
    ):
        data = json.loads(raw, parse_float=Decimal)
        if isinstance(data, dict) and data.get("@type") == "Product":
            products.append(data)
    if len(products) != 1:
        raise CollectionProblem("error", f"JSON-LD de produto: {len(products)} blocos")
    return products[0]


def _commercial_offer(api_product: dict[str, Any]) -> dict[str, Any]:
    items = api_product.get("items") or []
    if len(items) != 1:
        raise CollectionProblem("error", f"A API do produto tem {len(items)} itens")
    sellers = items[0].get("sellers") or []
    if len(sellers) != 1:
        raise CollectionProblem("error", f"A oferta tem {len(sellers)} vendedores")
    commercial = sellers[0].get("commertialOffer") or {}
    totals = []
    for installment in commercial.get("Installments") or []:
        totals.append(_money(installment.get("TotalValuePlusInterestRate"), "parcela"))
    return {
        "sellerName": sellers[0].get("sellerName"),
        "Price": _money(commercial.get("Price"), "Price"),
        "ListPrice": _money(commercial.get("ListPrice"), "ListPrice"),
        "FullSellingPrice": _money(commercial.get("FullSellingPrice"), "FullSellingPrice"),
        "installment_totals": totals,
    }


def _rating(your_views: dict[str, Any], aggregate: dict[str, Any]) -> tuple[Decimal, int]:
    if "Rating" not in your_views or "TotalRatings" not in your_views:
        raise CollectionProblem("error", "A página não trouxe a nota agregada")
    rating = Decimal(str(your_views["Rating"])).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    reviews = int(your_views["TotalRatings"])
    ld_rating = aggregate.get("ratingValue")
    ld_count = aggregate.get("reviewCount")
    if ld_rating is None or ld_count is None:
        raise CollectionProblem("error", "O JSON-LD não trouxe a avaliação")
    if Decimal(str(ld_rating)) != Decimal(str(your_views["Rating"])) or int(ld_count) != reviews:
        raise CollectionProblem("error", "A nota do JSON-LD diverge da nota da página")
    return rating, reviews


def _subscription_offer(product: dict[str, Any], one_time: Decimal) -> str | None:
    properties = product.get("additionalProperty") or []
    shown = any(
        isinstance(item, dict) and _fold(str(item.get("name") or "")) == "activesubscriptions"
        for item in properties
    )
    if not shown:
        return None
    return f"{_brl(one_time)} + {SUBSCRIPTION_EXTRA_DISCOUNT_PERCENT}% de desconto"


def _require_pix_on_screen(product: dict[str, Any]) -> None:
    variants = (product.get("isVariantOf") or {}).get("hasVariant")
    if not isinstance(variants, list) or not variants:
        return
    for variant in variants:
        offers = ((variant.get("offers") or {}).get("offers") or []) if isinstance(variant, dict) else []
        if offers and str(offers[0].get("availability") or "") == IN_STOCK:
            return
    raise CollectionProblem("error", "Nenhuma variação em estoque; a vitrine não mostra o Pix")


def _percent_off(list_price: Decimal, spot: Decimal) -> int:
    if list_price <= 0 or spot <= 0 or spot > list_price:
        raise CollectionProblem("error", "Não dá para calcular o percentual exibido")
    ratio = (list_price - spot) / list_price * Decimal(100)
    return int(ratio.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _money(value: Any, label: str) -> Decimal:
    if value is None or value == "":
        raise CollectionProblem("error", f"Preço ausente em {label}")
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    if amount == 0:
        raise CollectionProblem("error", f"{label} veio zero; zero não substitui preço ausente")
    return amount.quantize(MONEY, rounding=ROUND_HALF_UP)


def _require_same_money(values: list[Decimal], expected: Decimal, label: str) -> None:
    if not values:
        raise CollectionProblem("error", f"Sem valores de {label} para conferir")
    if any(value != expected for value in values):
        raise CollectionProblem("error", f"Há {label} com valor diferente da oferta")


def _first_spec(api_product: dict[str, Any], name: str) -> str | None:
    values = api_product.get(name) or []
    if not values:
        return None
    return str(values[0])


def _weight_grams(text: str | None) -> int | None:
    if not text:
        return None
    match = re.search(r"(\d+)\s*g", text, flags=re.IGNORECASE)
    if not match:
        return None
    return int(match.group(1))


def _url_has_sku(url: str, sku: str) -> bool:
    return url.rstrip("/").endswith(f"-{sku}/p") or f"-{sku}/p" in url


def _one(values: Any, label: str) -> dict[str, Any]:
    if not isinstance(values, list) or len(values) != 1 or not isinstance(values[0], dict):
        raise CollectionProblem("error", f"{label} não tem um único objeto")
    return values[0]


def _fold(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    lowered = without_marks.casefold().replace("3 coracoes", "tres coracoes")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", lowered).split())


def _plain(amount: Decimal) -> str:
    return f"{amount.quantize(MONEY, rounding=ROUND_HALF_UP):f}"


def _brl(amount: Decimal) -> str:
    whole, cents = f"{amount.quantize(MONEY, rounding=ROUND_HALF_UP):.2f}".split(".")
    return f"R$ {whole},{cents}"
