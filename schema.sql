-- Snapshot de uma oferta. O preço da compra única fica em price.
-- Preço cheio, Pix, assinatura, nota e quantidade ficam nas colunas ao lado.
-- Preço ausente é NULL. Zero não é usado como substituto.
-- Este banco não tinha o schema public; a coleta cria só o que está abaixo.

CREATE SCHEMA IF NOT EXISTS staging;

CREATE TABLE staging.coffee_price_observation (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id UUID NOT NULL,
    product_name TEXT,
    brand TEXT,
    variant TEXT,
    weight_g INTEGER,
    site_name TEXT,
    product_url TEXT,
    seller_name TEXT,
    price NUMERIC(12, 2),
    currency TEXT,
    price_condition TEXT,
    list_price NUMERIC(12, 2),
    discount_percent INTEGER,
    pix_price NUMERIC(12, 2),
    pix_discount_percent INTEGER,
    subscription_reference_price NUMERIC(12, 2),
    subscription_extra_discount_percent INTEGER,
    subscription_offer_text TEXT,
    rating_value NUMERIC(3, 1),
    review_count INTEGER,
    unit_quantity INTEGER,
    collected_at TIMESTAMPTZ NOT NULL,
    raw_price_text TEXT,
    extraction_method TEXT,
    parser_version TEXT,
    evidence_path TEXT,
    evidence_sha256 TEXT,
    collection_status TEXT NOT NULL,
    quality_status TEXT NOT NULL,
    error_message TEXT,
    CONSTRAINT coffee_price_observation_run_id_key UNIQUE (run_id),
    CONSTRAINT coffee_price_observation_collection_status_chk
        CHECK (collection_status IN ('success', 'unavailable', 'error')),
    CONSTRAINT coffee_price_observation_quality_status_chk
        CHECK (quality_status IN ('pending', 'approved', 'rejected')),
    CONSTRAINT coffee_price_observation_no_zero_price_chk
        CHECK (
            (price IS NULL OR price <> 0)
            AND (list_price IS NULL OR list_price <> 0)
            AND (pix_price IS NULL OR pix_price <> 0)
            AND (subscription_reference_price IS NULL OR subscription_reference_price <> 0)
        ),
    CONSTRAINT coffee_price_observation_approved_chk
        CHECK (
            quality_status <> 'approved'
            OR (
                collection_status = 'success'
                AND price > 0
                AND list_price > 0
                AND pix_price > 0
                AND currency = 'BRL'
                AND (
                    (
                        subscription_reference_price IS NULL
                        AND subscription_extra_discount_percent IS NULL
                        AND (
                            subscription_offer_text IS NULL
                            OR btrim(subscription_offer_text) = ''
                        )
                    )
                    OR (
                        subscription_reference_price > 0
                        AND subscription_extra_discount_percent IS NOT NULL
                        AND subscription_offer_text IS NOT NULL
                        AND btrim(subscription_offer_text) <> ''
                    )
                )
            )
        )
);

CREATE VIEW staging.coffee_price_history AS
SELECT
    id,
    run_id,
    product_name,
    brand,
    variant,
    weight_g,
    site_name,
    product_url,
    seller_name,
    price,
    currency,
    price_condition,
    list_price,
    discount_percent,
    pix_price,
    pix_discount_percent,
    subscription_reference_price,
    subscription_extra_discount_percent,
    subscription_offer_text,
    rating_value,
    review_count,
    unit_quantity,
    collected_at,
    raw_price_text,
    extraction_method,
    parser_version,
    evidence_path,
    evidence_sha256,
    collection_status,
    quality_status
FROM staging.coffee_price_observation
WHERE collection_status = 'success'
  AND quality_status = 'approved';

CREATE TABLE staging.dq_scan_result (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id UUID NOT NULL,
    observation_id BIGINT NOT NULL,
    scanned_at TIMESTAMPTZ NOT NULL,
    scan_status TEXT NOT NULL,
    result_json JSONB NOT NULL,
    CONSTRAINT dq_scan_result_observation_fkey
        FOREIGN KEY (observation_id)
        REFERENCES staging.coffee_price_observation (id),
    CONSTRAINT dq_scan_result_status_chk
        CHECK (scan_status IN ('passed', 'warned', 'failed', 'error'))
);
