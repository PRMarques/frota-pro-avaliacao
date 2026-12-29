BEGIN;

DO $$
BEGIN
    IF current_database() <> 'frota_demo' THEN
        RAISE EXCEPTION 'Banco incorreto';
    END IF;
END $$;

CREATE SCHEMA IF NOT EXISTS analytics;

-- ==========================================
-- 1. PAINEL EXECUTIVO
-- Grao: unidade por dia
-- Agrega os fatos antes do JOIN.
-- ==========================================

CREATE OR REPLACE VIEW analytics.vw_executivo AS
WITH operacao AS (
    SELECT
        data_id,
        unidade_id,
        SUM(litros) AS litros,
        SUM(custo) AS custo,
        SUM(litros_referencia) AS referencia,
        SUM(horas_programadas) AS programadas,
        SUM(horas_trabalhadas) AS trabalhadas,
        SUM(horas_corretiva) AS corretiva,
        SUM(horas_ociosas) AS ociosas
    FROM dw.fato_operacao
    GROUP BY data_id, unidade_id
)
SELECT
    d.data,
    d.ano,
    d.mes,
    u.codigo AS unidade,
    p.meta_toneladas,
    p.toneladas,
    o.litros,
    o.custo,
    o.referencia,
    o.litros - o.referencia AS desvio_litros,
    o.programadas,
    o.trabalhadas,
    o.corretiva,
    o.ociosas,
    ROUND(
        100 * p.toneladas /
        NULLIF(p.meta_toneladas, 0), 2
    ) AS atingimento_pct,
    ROUND(
        o.litros / NULLIF(p.toneladas, 0), 3
    ) AS litros_tonelada,
    ROUND(
        o.custo / NULLIF(p.toneladas, 0), 2
    ) AS custo_tonelada,
    ROUND(
        o.custo / NULLIF(o.litros, 0), 4
    ) AS custo_litro
FROM dw.fato_producao p
JOIN dw.dim_data d USING (data_id)
JOIN dw.dim_unidade u USING (unidade_id)
LEFT JOIN operacao o
    ON o.data_id = p.data_id
    AND o.unidade_id = p.unidade_id;

-- ==========================================
-- 2. EFICIENCIA DOS EQUIPAMENTOS
-- Respeita a metrica de cada equipamento.
-- ==========================================

CREATE OR REPLACE VIEW analytics.vw_eficiencia AS
SELECT
    d.data,
    u.codigo AS unidade,
    e.codigo AS equipamento,
    e.modelo,
    e.categoria,
    e.tipo,
    e.metrica,
    e.fonte_referencia,
    o.horas_trabalhadas,
    o.km,
    o.litros,
    o.litros_referencia,
    o.custo,
    o.litros - o.litros_referencia AS desvio_litros,

    CASE
        WHEN e.metrica = 'h' THEN
            ROUND(
                o.litros /
                NULLIF(o.horas_trabalhadas, 0), 2
            )
        WHEN e.metrica = 'km' THEN
            ROUND(
                o.km / NULLIF(o.litros, 0), 2
            )
        ELSE NULL
    END AS consumo_especifico,

    ROUND(
        100 * (o.litros - o.litros_referencia) /
        NULLIF(o.litros_referencia, 0), 2
    ) AS desvio_pct,

    ROUND(
        GREATEST(o.litros - o.litros_referencia, 0)
        * o.custo / NULLIF(o.litros, 0), 2
    ) AS custo_excedente_estimado,

    CASE
        WHEN e.metrica = 'indireto'
            THEN 'CONSUMO INDIRETO'
        WHEN o.litros_referencia = 0
            THEN 'SEM REFERENCIA NO DIA'
        WHEN o.litros > o.litros_referencia * 1.10
            THEN 'CRITICO'
        WHEN o.litros > o.litros_referencia
            THEN 'ATENCAO'
        ELSE 'DENTRO DA REFERENCIA'
    END AS status_consumo

FROM dw.fato_operacao o
JOIN dw.dim_data d USING (data_id)
JOIN dw.dim_equipamento e USING (equipamento_id)
JOIN dw.dim_unidade u USING (unidade_id);

-- ==========================================
-- 3. DISPONIBILIDADE E UTILIZACAO
-- ==========================================

CREATE OR REPLACE VIEW analytics.vw_disponibilidade AS
SELECT
    d.data,
    u.codigo AS unidade,
    e.codigo AS equipamento,
    e.modelo,
    e.categoria,
    o.horas_programadas,
    o.horas_trabalhadas,
    o.horas_corretiva,
    o.horas_ociosas,

    o.horas_programadas - o.horas_corretiva
        AS horas_disponiveis,

    ROUND(
        100 * (
            o.horas_programadas - o.horas_corretiva
        ) / NULLIF(o.horas_programadas, 0), 2
    ) AS disponibilidade_pct,

    ROUND(
        100 * o.horas_trabalhadas /
        NULLIF(
            o.horas_programadas - o.horas_corretiva,
            0
        ), 2
    ) AS utilizacao_pct,

    o.motivo

FROM dw.fato_operacao o
JOIN dw.dim_data d USING (data_id)
JOIN dw.dim_equipamento e USING (equipamento_id)
JOIN dw.dim_unidade u USING (unidade_id);

-- ==========================================
-- 4. ESTOQUE DIARIO
-- ==========================================

CREATE OR REPLACE VIEW analytics.vw_estoque AS
SELECT
    d.data,
    u.codigo AS unidade,
    l.codigo AS tanque,
    l.tipo,
    l.capacidade_litros,
    f.saldo_litros,
    f.saldo_valor,

    ROUND(
        100 * f.saldo_litros /
        l.capacidade_litros, 2
    ) AS ocupacao_pct,

    ROUND(
        f.saldo_valor /
        NULLIF(f.saldo_litros, 0), 4
    ) AS custo_medio_estoque,

    CASE
        WHEN f.saldo_litros > l.capacidade_litros
            THEN 'INCONSISTENCIA'
        WHEN f.saldo_litros <= l.capacidade_litros * .15
            THEN 'CRITICO'
        WHEN f.saldo_litros <= l.capacidade_litros * .30
            THEN 'ATENCAO'
        ELSE 'NORMAL'
    END AS status_estoque

FROM dw.fato_estoque f
JOIN dw.dim_data d USING (data_id)
JOIN dw.dim_local_estoque l USING (local_id)
JOIN dw.dim_unidade u USING (unidade_id);

-- ==========================================
-- 5. MOVIMENTACOES DE COMBUSTIVEL
-- ==========================================

CREATE OR REPLACE VIEW analytics.vw_movimentacoes AS
SELECT
    m.movimento_id,
    d.data,
    m.tipo,
    lo.codigo AS origem,
    ld.codigo AS destino,
    e.codigo AS equipamento,
    uo.codigo AS unidade_origem,
    ud.codigo AS unidade_destino,
    m.litros,
    m.valor,
    m.referencia,

    ROUND(
        m.valor / NULLIF(m.litros, 0), 4
    ) AS valor_unitario

FROM dw.fato_movimento m
JOIN dw.dim_data d USING (data_id)
LEFT JOIN dw.dim_local_estoque lo
    ON lo.local_id = m.origem_id
LEFT JOIN dw.dim_local_estoque ld
    ON ld.local_id = m.destino_id
LEFT JOIN dw.dim_unidade uo
    ON uo.unidade_id = lo.unidade_id
LEFT JOIN dw.dim_unidade ud
    ON ud.unidade_id = ld.unidade_id
LEFT JOIN dw.dim_equipamento e
    ON e.equipamento_id = m.equipamento_id;

-- ==========================================
-- 6. MOBILIZACAO DE EQUIPAMENTOS
-- Custo de diesel do veiculo transportador.
-- ==========================================

CREATE OR REPLACE VIEW analytics.vw_mobilizacao AS
SELECT
    m.mobilizacao_id,
    d.data,
    e.codigo AS equipamento_transportado,
    v.codigo AS veiculo,
    uo.codigo AS origem,
    ud.codigo AS destino,
    m.km_carregado,
    m.km_vazio,
    m.km_carregado + m.km_vazio AS km_total,
    o.litros,
    o.custo AS custo_diesel,

    ROUND(
        (m.km_carregado + m.km_vazio) /
        NULLIF(o.litros, 0), 2
    ) AS km_litro,

    ROUND(
        o.custo /
        NULLIF(m.km_carregado + m.km_vazio, 0), 2
    ) AS custo_km

FROM dw.fato_mobilizacao m
JOIN dw.dim_data d USING (data_id)
JOIN dw.dim_equipamento e
    ON e.equipamento_id = m.equipamento_id
JOIN dw.dim_equipamento v
    ON v.equipamento_id = m.veiculo_id
JOIN dw.dim_unidade uo
    ON uo.unidade_id = m.origem_id
JOIN dw.dim_unidade ud
    ON ud.unidade_id = m.destino_id
LEFT JOIN dw.fato_operacao o
    ON o.data_id = m.data_id
    AND o.equipamento_id = m.veiculo_id
    AND o.unidade_id = m.destino_id;

-- ==========================================
-- 7. TESTES DE ACEITE
-- ==========================================

DO $$
BEGIN

    IF (SELECT SUM(litros)
        FROM analytics.vw_executivo)
    IS DISTINCT FROM
       (SELECT SUM(litros)
        FROM dw.fato_operacao)
    THEN
        RAISE EXCEPTION 'Divergencia no consumo executivo';
    END IF;

    IF (SELECT SUM(custo)
        FROM analytics.vw_executivo)
    IS DISTINCT FROM
       (SELECT SUM(custo)
        FROM dw.fato_operacao)
    THEN
        RAISE EXCEPTION 'Divergencia no custo executivo';
    END IF;

    IF (SELECT COUNT(*)
        FROM analytics.vw_eficiencia)
    <>
       (SELECT COUNT(*)
        FROM dw.fato_operacao)
    THEN
        RAISE EXCEPTION 'Divergencia na eficiencia';
    END IF;

    IF (SELECT COUNT(*)
        FROM analytics.vw_executivo)
    <>
       (SELECT COUNT(*)
        FROM dw.fato_producao)
    THEN
        RAISE EXCEPTION 'Divergencia na producao';
    END IF;

    RAISE NOTICE 'CAMADA ANALITICA: TESTES APROVADOS';

END $$;

COMMIT;

SELECT
    table_name AS view
FROM information_schema.views
WHERE table_schema = 'analytics'
ORDER BY table_name;

SELECT
    unidade,
    ROUND(SUM(toneladas), 0) AS producao,
    SUM(litros) AS consumo,
    ROUND(SUM(custo), 2) AS custo,
    ROUND(
        SUM(custo) / NULLIF(SUM(toneladas), 0), 2
    ) AS custo_tonelada
FROM analytics.vw_executivo
GROUP BY unidade
ORDER BY unidade;

SELECT
    status_consumo,
    COUNT(*) AS registros
FROM analytics.vw_eficiencia
GROUP BY status_consumo
ORDER BY status_consumo;

SELECT *
FROM analytics.vw_mobilizacao;

