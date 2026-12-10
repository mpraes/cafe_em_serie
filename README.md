# Café em Série

Coleta manual de uma oferta e validação local com Soda Core 4. Não há API, dashboard, ORM nem orquestrador.

A página da loja mostra várias condições ao mesmo tempo. A coleta guarda todas:

| O que aparece na página | Coluna |
| --- | --- |
| Vendido e entregue por Mercafé | `seller_name` |
| R$ 32,49 | `list_price` |
| R$ 23,99, compra única, 26% OFF | `price` e `discount_percent` |
| Pague no Pix: R$ 22,79 (5%) | `pix_price` e `pix_discount_percent` |
| Assinatura: R$ 23,99 + 5% de desconto | `subscription_reference_price`, `subscription_extra_discount_percent`, `subscription_offer_text` |
| 5 estrelas e 168 avaliações | `rating_value`, `review_count` |
| Quantidade 1 | `unit_quantity` |

`price` continua sendo o preço público de uma unidade, sem frete, cupom, assinatura ou kit. Os outros valores ficam ao lado para o histórico não perder a oferta.

## Soda

Este MVP usa **contratos do Soda Core 4**, pacote `soda-postgres==4.26.0`. Não usa SodaCL, que é a sintaxe da versão 3. A verificação roda na máquina, com `publish=False`. Não precisa de conta no Soda Cloud.

O limite nativo de freshness desta versão só aceita número. Por isso a janela de 24 horas fica em `soda/history_contract.yml`, não no Python. O aviso de variação de preço fica desligado com `PRICE_CHANGE_WARN_RATIO=0`.

## Instalação

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

Preencha `.env` com o PostgreSQL que já existe. O arquivo não entra no Git.

O `.env` aponta o banco e o schema. A coleta grava primeiro em `staging`. Os contratos do Soda usam o mesmo caminho: `cafe_postgres/cofee_series/staging/...`. O banco criado no servidor se chama `cofee_series`.

## Coletar

As tabelas de staging já existem. Não rode `--init-db` de novo.

O cadastro tem quatro ofertas de 250 g. Sem SKU, a coleta percorre todas. Para uma ou algumas, passe o código do fim da URL:

```bash
.venv/bin/python scrape_product.py
.venv/bin/python scrape_product.py 20039354 20039355 20040621
```

`20039354` é Cerrado Mineiro, `20039355` é Sul de Minas e `20040621` é Dark Roast. As duas primeiras mostram a mesma vitrine de assinatura da Mogiana Paulista. O Dark Roast não tem `activeSubscriptions`, então a assinatura fica nula e o restante da oferta é gravado.

O Savegnago entra com o item da vitrine: `20182` Dark Roast, `512` Sul de Minas, `2982` Cerrado Mineiro e `9985` Mogiana Paulista. A loja é o próprio supermercado. O preço da unidade é o `Price` da oferta, não o preço cheio riscado. A página não publica nota, então nota e contagem ficam nulas juntas.

A observação nasce com `quality_status = pending`. Só depois do Soda ela vira `approved` ou `rejected`. Se o Soda quebrar, ela permanece `pending` e não entra no histórico.

Repetir o mesmo `--run-id` não grava outra linha. Uma execução nova, mesmo com o mesmo preço, é histórico legítimo.

## Checks manuais

Observação da execução atual:

```bash
SODA_CORE_TELEMETRY_ENABLED=false .venv/bin/soda contract verify \
  -ds soda/configuration.yml \
  -c soda/observation_contract.yml \
  --set RUN_ID=coloque-o-uuid \
  --set EXPECTED_PRODUCT_NAME="Café Torrado e Moído Mogiana Paulista Gourmet 3 Corações Pacote 250g" \
  --set EXPECTED_BRAND="Tres Coracoes" \
  --set EXPECTED_VARIANT="Torrado e Moido" \
  --set EXPECTED_WEIGHT_G=250 \
  --set EXPECTED_SITE_NAME=mercafe \
  --set EXPECTED_PRODUCT_URL="https://www.mercafe.com.br/cafe-torrado-e-moido-3-coracoes-gourmet-mogiana-paulista-pacote-250g-20039353/p" \
  --set EXPECTED_PRICE_CONDITION="preço público de uma unidade, sem frete, cupom personalizado, assinatura ou kit"
```

Histórico aprovado e freshness, fora da coleta manual:

```bash
.venv/bin/python scrape_product.py --history
```

Para exigir outra janela, mude `must_be_less_than` em `soda/history_contract.yml`. Para passar a avisar variação de preço, defina por exemplo `PRICE_CHANGE_WARN_RATIO=0.30` no `.env`. Zero desliga o aviso. O aviso não rejeita a observação.

## Consultas

Histórico aprovado:

```sql
SELECT collected_at, seller_name, list_price, price, discount_percent,
       pix_price, subscription_offer_text, rating_value, review_count
FROM staging.coffee_price_history
ORDER BY collected_at;
```

Rejeitadas e pendentes:

```sql
SELECT id, run_id, collection_status, quality_status, price, error_message
FROM staging.coffee_price_observation
WHERE quality_status <> 'approved'
ORDER BY collected_at;
```

Scans:

```sql
SELECT run_id, scanned_at, scan_status, result_json
FROM staging.dq_scan_result
ORDER BY scanned_at;
```

## Testes

```bash
.venv/bin/python -m pytest
```

Os testes de banco usam o schema `cafe_em_serie_test` e apagam esse schema no final. Eles não escrevem no histórico real.

## Limites

O Pix de 5% e o acréscimo da assinatura estão no JavaScript da vitrine, não no JSON do produto. A assinatura não mostra um preço líquido; a coleta guarda o texto `R$ 23,99 + 5% de desconto`.

O Soda confere a linha gravada. Ele não abre a página de novo e não prova, sozinho, que o preço é o da oferta real. A primeira coleta aprovada pede conferência manual. A evidência em `evidence/` guarda os números de origem e o hash, sem texto de avaliações, cookies ou tokens.

A matriz de qualidade está em `docs/data-quality.md`.
