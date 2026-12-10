from decimal import Decimal

import pytest

from cafe_em_serie.parse import CollectionProblem, parse_offer
from tests.sample_page import sample_page


def test_pagina_valida_guarda_cada_condicao_da_oferta():
    offer = parse_offer(sample_page())

    assert offer.price == Decimal("23.99")
    assert offer.list_price == Decimal("32.49")
    assert offer.discount_percent == 26
    assert offer.pix_price == Decimal("22.79")
    assert offer.pix_discount_percent == 5
    assert offer.subscription_reference_price == Decimal("23.99")
    assert offer.subscription_extra_discount_percent == 5
    assert offer.subscription_offer_text == "R$ 23,99 + 5% de desconto"
    assert offer.seller_name == "Mercafé"
    assert offer.rating_value == Decimal("5.0")
    assert offer.review_count == 168
    assert offer.unit_quantity == 1
    assert offer.currency == "BRL"
    assert "listPrice=32.49" in offer.raw_price_text
    assert "price=23.99" in offer.raw_price_text
    assert "Texto de avaliação" not in str(offer.evidence)


def test_pagina_sem_assinatura_nao_inventa_essa_oferta():
    offer = parse_offer(
        sample_page(**{"props.pageProps.product.additionalProperty": []})
    )

    assert offer.price == Decimal("23.99")
    assert offer.pix_price == Decimal("22.79")
    assert offer.subscription_reference_price is None
    assert offer.subscription_extra_discount_percent is None
    assert offer.subscription_offer_text is None
    assert offer.evidence["subscription_shown"] is False


def test_preco_de_tabela_nao_substitui_a_compra_unica():
    offer = parse_offer(sample_page())

    assert offer.price != offer.list_price


def test_precos_divergentes_nao_sao_escolhidos():
    with pytest.raises(CollectionProblem, match="ambígua") as caught:
        parse_offer(sample_page(**{"props.pageProps.product.offers.lowPrice": 20}))

    assert caught.value.status == "error"


def test_produto_indisponivel_nao_recebe_preco():
    with pytest.raises(CollectionProblem, match="indisponível") as caught:
        parse_offer(
            sample_page(
                **{
                    "props.pageProps.product.offers.offers.0.availability": "https://schema.org/OutOfStock"
                }
            )
        )

    assert caught.value.status == "unavailable"


def test_nota_divergente_nao_e_escolhida():
    page = sample_page().replace('"ratingValue": 5', '"ratingValue": 4')

    with pytest.raises(CollectionProblem, match="nota") as caught:
        parse_offer(page)

    assert caught.value.status == "error"


def test_preco_zero_nao_entra_no_lugar_de_preco_ausente():
    with pytest.raises(CollectionProblem, match="zero"):
        parse_offer(sample_page(**{"props.pageProps.product.offers.offers.0.price": 0}))


def test_magalu_registra_a_loja_e_nao_o_frete():
    from cafe_em_serie.catalog import PRODUCTS

    catalog = next(item for item in PRODUCTS if item["sku"] == "kae67k6k09")
    offer = parse_offer(_magalu_page(), catalog)

    assert offer.seller_name == "Mercafé por 3corações"
    assert offer.price == Decimal("23.99")
    assert offer.list_price == Decimal("23.99")
    assert offer.pix_price == Decimal("23.99")
    assert offer.pix_discount_percent == 0
    assert offer.discount_percent == 0
    assert offer.rating_value == Decimal("5.0")
    assert offer.review_count == 12
    assert offer.subscription_offer_text is None
    assert offer.evidence["seller_id"] == "mercafepor3coracoes"
    assert offer.evidence["seller_sku"] == "20039353"
    assert "10.39" not in offer.raw_price_text


def test_magalu_peso_sem_formato_usa_o_nome_e_arredonda_a_nota():
    from cafe_em_serie.catalog import PRODUCTS

    catalog = next(item for item in PRODUCTS if item["sku"] == "ffha463314")
    offer = parse_offer(
        _magalu_page(
            sku="ffha463314",
            title="Café Torrado e Moído Dark Roast Gourmet 3 Corações Pacote 250g",
            seller_sku="20040621",
            rating=4.88,
            reviews=32,
            peso="250g",
        ),
        catalog,
    )

    assert offer.rating_value == Decimal("4.9")
    assert offer.evidence["rating_source"] == "4.88"
    assert offer.variant == "Torrado e Moido"


def test_magalu_nao_escolhe_entre_duas_lojas():
    from cafe_em_serie.catalog import PRODUCTS

    catalog = next(item for item in PRODUCTS if item["sku"] == "kae67k6k09")
    with pytest.raises(CollectionProblem, match="2 lojas") as caught:
        parse_offer(_magalu_page(extra_seller=True), catalog)

    assert caught.value.status == "error"


def _magalu_page(
    extra_seller: bool = False,
    sku: str = "kae67k6k09",
    title: str = "Café Torrado e Moído Mogiana Paulista Gourmet 3 Corações Pacote 250g",
    seller_sku: str = "20039353",
    rating: float = 5,
    reviews: int = 12,
    peso: str | None = None,
) -> str:
    import json

    offer = {
        "price": 23.99,
        "listPrice": 23.99,
        "currency": "BRL",
        "bestPrice": {"paymentMethodId": "pix", "totalAmount": 23.99, "discount": 0},
        "bestInstallmentPlan": {"installment": 1, "totalAmount": 23.99, "interestAmount": 0},
        "seller": {
            "id": "mercafepor3coracoes",
            "name": "Mercafé por 3corações",
            "description": "Mercafé por 3corações",
            "sku": seller_sku,
            "available": True,
        },
    }
    offers = [offer]
    if extra_seller:
        other = json.loads(json.dumps(offer))
        other["seller"] = {
            "id": "outra",
            "name": "Outra Loja",
            "description": "Outra Loja",
            "sku": "1",
            "available": True,
        }
        other["price"] = 21.5
        other["listPrice"] = 21.5
        offers.append(other)
    payload = {
        "props": {
            "pageProps": {
                "data": {
                    "item": {
                        "id": sku,
                        "title": title,
                        "available": True,
                        "brand": {"label": "3 Corações"},
                        "minimumOrderQuantity": 1,
                        "offers": offers,
                        "factsheet": [
                            {
                                "elements": (
                                    [{"keyName": "Peso", "elements": [{"value": peso}]}]
                                    if peso
                                    else [
                                        {"keyName": "formato", "elements": [{"value": "Torrado e Moído"}]},
                                        {"keyName": "embalagem", "elements": [{"value": "250grs"}]},
                                    ]
                                )
                            }
                        ],
                    },
                    "productRating": {"general": {"rating": rating, "reviewCount": reviews}},
                }
            }
        }
    }
    json_ld = {
        "@type": "Product",
        "offers": {"price": "23.99", "priceCurrency": "BRL", "availability": "InStock"},
        "aggregateRating": {"ratingValue": str(rating), "reviewCount": reviews},
    }
    return (
        "<html><head>"
        f'<script type="application/ld+json">{json.dumps(json_ld)}</script>'
        f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(payload)}</script>'
        "</head></html>"
    )


def test_savegnago_usa_o_preco_da_unidade_e_nao_inventa_nota():
    from cafe_em_serie.catalog import PRODUCTS

    catalog = next(item for item in PRODUCTS if item["sku"] == "20182")
    offer = parse_offer(_savegnago_page(), catalog)

    assert offer.seller_name == "SUPERMERCADO SAVEGNAGO"
    assert offer.price == Decimal("20.95")
    assert offer.list_price == Decimal("28.50")
    assert offer.discount_percent == 26
    assert offer.pix_price == Decimal("20.95")
    assert offer.pix_discount_percent == 0
    assert offer.variant == "Em Po"
    assert offer.rating_value is None
    assert offer.review_count is None
    assert offer.subscription_offer_text is None
    assert "priceToken" not in str(offer.evidence)
    assert "28.50" not in offer.raw_price_text.split("price=")[1].split(";")[0]


def test_savegnago_nao_escolhe_entre_dois_vendedores():
    from cafe_em_serie.catalog import PRODUCTS

    catalog = next(item for item in PRODUCTS if item["sku"] == "20182")
    with pytest.raises(CollectionProblem, match="vendedor") as caught:
        parse_offer(_savegnago_page(extra_seller=True), catalog)

    assert caught.value.status == "error"


def _savegnago_page(extra_seller: bool = False) -> str:
    import json

    base = "Product:cafe-3-coracoes-gourmet-250g-dark-roast"
    state = {
        base: {"productName": "Café 3 Corações Gourmet 250g Dark Roast", "brand": "3 CORACOES"},
        f"{base}.items.0": {"itemId": "20182", "unitMultiplier": 1, "measurementUnit": "un"},
        f"{base}.items.0.sellers.0": {"sellerId": "1", "sellerName": "SUPERMERCADO SAVEGNAGO"},
        f"${base}.items.0.sellers.0.commertialOffer": {
            "Price": 20.95,
            "ListPrice": 28.5,
            "spotPrice": 20.95,
            "AvailableQuantity": 10,
            "priceToken": "nao-gravar",
        },
        f"${base}.priceRange.sellingPrice": {"lowPrice": 20.95, "highPrice": 20.95},
        f"${base}.priceRange.listPrice": {"lowPrice": 28.5, "highPrice": 28.5},
        f"{base}.properties.0": {"name": "TIPO DE CAFE", "values": {"json": ["EM PÓ"]}},
        f"${base}.items.0.sellers.0.commertialOffer.Installments.0": {
            "PaymentSystemName": "Pix",
            "NumberOfInstallments": 1,
            "InterestRate": 0,
            "TotalValuePlusInterestRate": 20.95,
        },
    }
    if extra_seller:
        state[f"{base}.items.0.sellers.1"] = {"sellerId": "2", "sellerName": "Outra loja"}
    json_ld = {
        "@type": "Product",
        "offers": {
            "@type": "AggregateOffer",
            "lowPrice": 20.95,
            "highPrice": 20.95,
            "priceCurrency": "BRL",
            "offerCount": 1,
            "offers": [
                {
                    "@type": "Offer",
                    "price": 20.95,
                    "priceCurrency": "BRL",
                    "availability": "http://schema.org/InStock",
                    "sku": "00020182",
                    "seller": {"@type": "Organization", "name": "SUPERMERCADO SAVEGNAGO"},
                }
            ],
        },
    }
    return (
        "<html><head>"
        f'<script type="application/ld+json">{json.dumps(json_ld)}</script>'
        f"<script>__STATE__ = {json.dumps(state)};</script>"
        "</head></html>"
    )
