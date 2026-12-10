"""HTML mínimo com a mesma estrutura observada na página do Mercafé."""

from __future__ import annotations

import json
from copy import deepcopy


def sample_page(**overrides) -> str:
    payload = deepcopy(BASE)
    for key, value in overrides.items():
        _put(payload, key, value)
    next_data = json.dumps(payload, ensure_ascii=False)
    return (
        "<html><head>"
        f'<script type="application/ld+json">{json.dumps(JSON_LD, ensure_ascii=False)}</script>'
        f'<script id="__NEXT_DATA__" type="application/json">{next_data}</script>'
        "</head><body></body></html>"
    )


def _put(payload: dict, dotted: str, value) -> None:
    cursor = payload
    parts = dotted.split(".")
    for part in parts[:-1]:
        if part.isdigit():
            cursor = cursor[int(part)]
        else:
            cursor = cursor[part]
    last = parts[-1]
    if last.isdigit():
        cursor[int(last)] = value
    else:
        cursor[last] = value


BASE = {
    "props": {
        "pageProps": {
            "product": {
                "name": "Café Torrado e Moído Mogiana Paulista Gourmet 3 Corações Pacote 250g",
                "sku": "20039353",
                "brand": {"name": "3 Corações"},
                "additionalProperty": [
                    {
                        "name": "activeSubscriptions",
                        "value": "assinatura",
                        "valueReference": "SPECIFICATION",
                    }
                ],
                "offers": {
                    "lowPrice": 23.99,
                    "highPrice": 23.99,
                    "priceCurrency": "BRL",
                    "offers": [
                        {
                            "price": 23.99,
                            "listPrice": 32.49,
                            "priceCurrency": "BRL",
                            "availability": "https://schema.org/InStock",
                            "seller": {"identifier": "1"},
                        }
                    ],
                },
            },
            "productApiData": [
                {
                    "Formato": ["Torrado e Moído"],
                    "Embalagem": ["250grs"],
                    "items": [
                        {
                            "sellers": [
                                {
                                    "sellerName": "MercafeFastStore",
                                    "commertialOffer": {
                                        "Price": 23.99,
                                        "ListPrice": 32.49,
                                        "FullSellingPrice": 23.99,
                                        "Installments": [
                                            {"TotalValuePlusInterestRate": 23.99}
                                        ],
                                    },
                                }
                            ]
                        }
                    ],
                }
            ],
            "yourViews": {
                "Element": {
                    "Rating": 5,
                    "TotalRatings": 168,
                    "Reviews": [
                        {
                            "Review": "Texto de avaliação que não pode ir para a evidência."
                        }
                    ],
                }
            },
        }
    }
}

JSON_LD = {
    "@type": "Product",
    "name": "Café Torrado e Moído Mogiana Paulista Gourmet 3 Corações Pacote 250g",
    "offers": {
        "lowPrice": 23.99,
        "highPrice": 23.99,
        "priceCurrency": "BRL",
    },
    "aggregateRating": {"ratingValue": 5, "reviewCount": 168},
}
