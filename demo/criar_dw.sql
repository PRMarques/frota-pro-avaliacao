BEGIN;

-- Protecao contra execucao no banco operacional.
DO $$
BEGIN
    IF current_database() <> 'frota_demo' THEN
        RAISE EXCEPTION 'Banco incorreto. Carga cancelada.';
    END IF;
END $$;

CREATE SCHEMA IF NOT EXISTS dw;

-- Remove somente as tabelas dimensionais desta demonstracao.
-- Permite executar novamente o processo de carga.

DROP TABLE IF EXISTS dw.fato_peps;
DROP TABLE IF EXISTS dw.fato_mobilizacao;
DROP TABLE IF EXISTS dw.fato_alocacao;
DROP TABLE IF EXISTS dw.fato_estoque;
DROP TABLE IF EXISTS dw.fato_movimento;
DROP TABLE IF EXISTS dw.fato_producao;
DROP TABLE IF EXISTS dw.fato_operacao;

DROP TABLE IF EXISTS dw.dim_local_estoque;
DROP TABLE IF EXISTS dw.dim_equipamento;
DROP TABLE IF EXISTS dw.dim_unidade;
DROP TABLE IF EXISTS dw.dim_data;

-- ==========================================
-- 1. DIMENSAO DATA
-- ==========================================

CREATE TABLE dw.dim_data (
    data_id INTEGER PRIMARY KEY,
    data DATE NOT NULL UNIQUE,
    ano SMALLINT NOT NULL,
    mes SMALLINT NOT NULL,
    dia SMALLINT NOT NULL,
    trimestre SMALLINT NOT NULL,
    semana SMALLINT NOT NULL,
    dia_semana SMALLINT NOT NULL,
    dia_programado BOOLEAN NOT NULL
);

INSERT INTO dw.dim_data
SELECT
    TO_CHAR(d, 'YYYYMMDD')::integer,
    d::date,
    EXTRACT(YEAR FROM d),
    EXTRACT(MONTH FROM d),
    EXTRACT(DAY FROM d),
    EXTRACT(QUARTER FROM d),
    EXTRACT(WEEK FROM d),
    EXTRACT(ISODOW FROM d),
    EXTRACT(ISODOW FROM d) <> 7
FROM generate_series(
    '2025-01-01'::date,
    '2026-12-28'::date,
    INTERVAL '1 day'
) AS g(d);

-- ==========================================
-- 2. DIMENSAO UNIDADE
-- ==========================================

CREATE TABLE dw.dim_unidade (
    unidade_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo VARCHAR(20) NOT NULL UNIQUE,
    nome VARCHAR(100) NOT NULL,
    meta_mensal NUMERIC(14,2)
);

INSERT INTO dw.dim_unidade
    (codigo, nome, meta_mensal)
VALUES
    ('UN-01', 'Unidade 01', 30000),
    ('UN-02', 'Unidade 02', 40000),
    ('UN-03', 'Unidade 03', 50000),
    ('UN-04', 'Unidade 04', 65000),
    ('UN-05', 'Unidade 05', 80000),
    ('CENTRAL', 'Frota Compartilhada', NULL);

-- ==========================================
-- 3. DIMENSAO EQUIPAMENTO
-- ==========================================

CREATE TABLE dw.dim_equipamento (
    equipamento_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo VARCHAR(30) NOT NULL UNIQUE,
    modelo VARCHAR(100) NOT NULL,
    categoria VARCHAR(100) NOT NULL,
    tipo VARCHAR(10) NOT NULL,
    metrica VARCHAR(20) NOT NULL,
    consumo_referencia NUMERIC(12,4),
    unidade_base_id INTEGER REFERENCES dw.dim_unidade,
    fonte_referencia VARCHAR(100) NOT NULL
);

INSERT INTO dw.dim_equipamento (
    codigo, modelo, categoria, tipo,
    metrica, consumo_referencia,
    unidade_base_id, fonte_referencia
)
SELECT
    e.id,
    e.modelo,
    CASE e.tipo
        WHEN 'CR' THEN 'Caminhao de Rocha'
        WHEN 'ES' THEN 'Escavadeira de Rocha'
        WHEN 'CA' THEN 'Carregadeira'
        WHEN 'RO' THEN 'Rompedor Hidraulico'
        WHEN 'PH' THEN 'Perfuratriz Hidraulica'
        WHEN 'PN' THEN 'Perfuratriz Pneumatica'
        WHEN 'CP' THEN 'Compressor'
        WHEN 'CO' THEN 'Comboio'
        WHEN 'TR' THEN 'Trator de Esteiras'
        WHEN 'PR' THEN 'Cavalo Mecanico'
        ELSE 'Outros'
    END,
    e.tipo,
    e.metrica,
    e.referencia::numeric,
    u.unidade_id,
    'PREMISSA SINTETICA'
FROM gold.equipamentos e
JOIN dw.dim_unidade u
    ON u.codigo = e.unidade;

-- ==========================================
-- 4. DIMENSAO LOCAL DE ESTOQUE
-- ==========================================

CREATE TABLE dw.dim_local_estoque (
    local_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo VARCHAR(20) NOT NULL UNIQUE,
    unidade_id INTEGER NOT NULL REFERENCES dw.dim_unidade,
    tipo VARCHAR(20) NOT NULL,
    capacidade_litros NUMERIC(12,2) NOT NULL
        CHECK (capacidade_litros > 0)
);

INSERT INTO dw.dim_local_estoque (
    codigo, unidade_id, tipo, capacidade_litros
)
SELECT
    x.codigo,
    u.unidade_id,
    x.tipo,
    x.capacidade
FROM (
    VALUES
        ('T1','UN-01','FIXO',15000),
        ('T2','UN-02','FIXO',15000),
        ('T3','UN-03','FIXO',20000),
        ('T4','UN-04','FIXO',25000),
        ('T5','UN-05','FIXO',25000),
        ('C1','UN-01','COMBOIO',2000),
        ('C2','UN-02','COMBOIO',2000),
        ('C3','UN-03','COMBOIO',2000),
        ('C4','UN-04','COMBOIO',2000),
        ('C5','UN-05','COMBOIO',2000)
) AS x(codigo, unidade, tipo, capacidade)
JOIN dw.dim_unidade u
    ON u.codigo = x.unidade;

-- ==========================================
-- 5. FATO OPERACAO
-- Grao: equipamento por dia
-- ==========================================

CREATE TABLE dw.fato_operacao (
    data_id INTEGER NOT NULL REFERENCES dw.dim_data,
    equipamento_id INTEGER NOT NULL REFERENCES dw.dim_equipamento,
    unidade_id INTEGER NOT NULL REFERENCES dw.dim_unidade,
    horas_programadas NUMERIC(8,2) NOT NULL,
    horas_trabalhadas NUMERIC(8,2) NOT NULL,
    horas_corretiva NUMERIC(8,2) NOT NULL,
    horas_ociosas NUMERIC(8,2) NOT NULL,
    km NUMERIC(14,2) NOT NULL,
    medidor_inicio NUMERIC(16,2) NOT NULL,
    medidor_fim NUMERIC(16,2) NOT NULL,
    litros NUMERIC(14,2) NOT NULL,
    litros_referencia NUMERIC(14,2) NOT NULL,
    custo NUMERIC(16,2) NOT NULL,
    motivo VARCHAR(100),
    PRIMARY KEY (data_id, equipamento_id),

    CHECK (horas_programadas BETWEEN 0 AND 9),
    CHECK (horas_trabalhadas BETWEEN 0 AND horas_programadas),
    CHECK (horas_corretiva >= 0),
    CHECK (horas_ociosas >= 0),
    CHECK (medidor_fim >= medidor_inicio),
    CHECK (litros >= 0),
    CHECK (custo >= 0)
);

INSERT INTO dw.fato_operacao
SELECT
    d.data_id,
    e.equipamento_id,
    u.unidade_id,
    o.programadas::numeric,
    o.horas::numeric,
    o.corretiva::numeric,
    o.ociosas::numeric,
    o.km::numeric,
    o.medidor_inicio::numeric,
    o.medidor_fim::numeric,
    o.litros::numeric,
    o.referencia_litros::numeric,
    o.custo::numeric,
    o.motivo
FROM gold.operacao o
JOIN dw.dim_data d ON d.data = o.data::date
JOIN dw.dim_equipamento e ON e.codigo = o.equipamento
JOIN dw.dim_unidade u ON u.codigo = o.unidade;

-- ==========================================
-- 6. FATO PRODUCAO
-- Grao: unidade por dia
-- ==========================================

CREATE TABLE dw.fato_producao (
    data_id INTEGER NOT NULL REFERENCES dw.dim_data,
    unidade_id INTEGER NOT NULL REFERENCES dw.dim_unidade,
    meta_toneladas NUMERIC(14,2) NOT NULL,
    toneladas NUMERIC(14,2) NOT NULL,
    PRIMARY KEY (data_id, unidade_id),
    CHECK (meta_toneladas >= 0),
    CHECK (toneladas >= 0)
);

INSERT INTO dw.fato_producao
SELECT
    d.data_id,
    u.unidade_id,
    p.meta::numeric,
    p.toneladas::numeric
FROM gold.producao p
JOIN dw.dim_data d ON d.data = p.data::date
JOIN dw.dim_unidade u ON u.codigo = p.unidade;

-- ==========================================
-- 7. FATO MOVIMENTO
-- Grao: uma movimentacao de combustivel
-- ==========================================

CREATE TABLE dw.fato_movimento (
    movimento_id BIGINT PRIMARY KEY,
    data_id INTEGER NOT NULL REFERENCES dw.dim_data,
    tipo VARCHAR(30) NOT NULL,
    origem_id INTEGER REFERENCES dw.dim_local_estoque,
    destino_id INTEGER REFERENCES dw.dim_local_estoque,
    equipamento_id INTEGER REFERENCES dw.dim_equipamento,
    litros NUMERIC(14,2) NOT NULL CHECK (litros > 0),
    valor NUMERIC(16,2) NOT NULL CHECK (valor >= 0),
    referencia VARCHAR(100),

    CHECK (
        (tipo IN ('ABERTURA','COMPRA')
            AND origem_id IS NULL
            AND destino_id IS NOT NULL
            AND equipamento_id IS NULL)
        OR
        (tipo = 'TRANSFERENCIA'
            AND origem_id IS NOT NULL
            AND destino_id IS NOT NULL
            AND origem_id <> destino_id
            AND equipamento_id IS NULL)
        OR
        (tipo = 'CONSUMO'
            AND origem_id IS NOT NULL
            AND destino_id IS NULL
            AND equipamento_id IS NOT NULL)
    )
);

INSERT INTO dw.fato_movimento
SELECT
    m.id::bigint,
    d.data_id,
    m.tipo,
    lo.local_id,
    ld.local_id,
    e.equipamento_id,
    m.litros::numeric,
    m.valor::numeric,
    m.referencia
FROM gold.movimentos m
JOIN dw.dim_data d ON d.data = m.data::date
LEFT JOIN dw.dim_local_estoque lo ON lo.codigo = m.origem
LEFT JOIN dw.dim_local_estoque ld ON ld.codigo = m.destino
LEFT JOIN dw.dim_equipamento e ON e.codigo = m.destino;

-- ==========================================
-- 8. FATO ESTOQUE
-- Grao: local de estoque por dia
-- ==========================================

CREATE TABLE dw.fato_estoque (
    data_id INTEGER NOT NULL REFERENCES dw.dim_data,
    local_id INTEGER NOT NULL REFERENCES dw.dim_local_estoque,
    saldo_litros NUMERIC(14,2) NOT NULL,
    saldo_valor NUMERIC(16,2) NOT NULL,
    PRIMARY KEY (data_id, local_id),
    CHECK (saldo_litros >= 0),
    CHECK (saldo_valor >= 0)
);

INSERT INTO dw.fato_estoque
SELECT
    d.data_id,
    l.local_id,
    s.litros::numeric,
    s.valor::numeric
FROM gold.estoque s
JOIN dw.dim_data d ON d.data = s.data::date
JOIN dw.dim_local_estoque l ON l.codigo = s.tanque;

-- ==========================================
-- 9. FATO PEPS
-- Grao: apropriacao de lote por consumo
-- ==========================================

CREATE TABLE dw.fato_peps (
    peps_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    movimento_id BIGINT NOT NULL REFERENCES dw.fato_movimento,
    lote VARCHAR(100) NOT NULL,
    litros NUMERIC(14,2) NOT NULL CHECK (litros > 0),
    preco_unitario NUMERIC(14,4) NOT NULL CHECK (preco_unitario >= 0),
    custo NUMERIC(16,2) GENERATED ALWAYS AS
        (litros * preco_unitario) STORED
);

INSERT INTO dw.fato_peps (
    movimento_id, lote, litros, preco_unitario
)
SELECT
    movimento::bigint,
    nota,
    litros::numeric,
    preco::numeric
FROM gold.peps_lotes;

-- ==========================================
-- 10. HISTORICO DE ALOCACAO
-- ==========================================

CREATE TABLE dw.fato_alocacao (
    alocacao_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    equipamento_id INTEGER NOT NULL REFERENCES dw.dim_equipamento,
    unidade_id INTEGER NOT NULL REFERENCES dw.dim_unidade,
    inicio DATE NOT NULL,
    fim DATE NOT NULL,
    CHECK (fim >= inicio),
    UNIQUE (equipamento_id, inicio)
);

INSERT INTO dw.fato_alocacao (
    equipamento_id, unidade_id, inicio, fim
)
SELECT
    e.equipamento_id,
    u.unidade_id,
    a.inicio::date,
    a.fim::date
FROM gold.alocacoes a
JOIN dw.dim_equipamento e ON e.codigo = a.equipamento
JOIN dw.dim_unidade u ON u.codigo = a.unidade;

-- ==========================================
-- 11. FATO MOBILIZACAO
-- ==========================================

CREATE TABLE dw.fato_mobilizacao (
    mobilizacao_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    data_id INTEGER NOT NULL REFERENCES dw.dim_data,
    equipamento_id INTEGER NOT NULL REFERENCES dw.dim_equipamento,
    veiculo_id INTEGER NOT NULL REFERENCES dw.dim_equipamento,
    origem_id INTEGER NOT NULL REFERENCES dw.dim_unidade,
    destino_id INTEGER NOT NULL REFERENCES dw.dim_unidade,
    km_carregado NUMERIC(12,2) NOT NULL,
    km_vazio NUMERIC(12,2) NOT NULL,
    CHECK (origem_id <> destino_id),
    CHECK (km_carregado >= 0),
    CHECK (km_vazio >= 0)
);

INSERT INTO dw.fato_mobilizacao (
    data_id, equipamento_id, veiculo_id,
    origem_id, destino_id, km_carregado, km_vazio
)
SELECT
    d.data_id,
    e.equipamento_id,
    v.equipamento_id,
    o.unidade_id,
    u.unidade_id,
    m.km_carregado::numeric,
    m.km_vazio::numeric
FROM gold.mobilizacoes m
JOIN dw.dim_data d ON d.data = m.data::date
JOIN dw.dim_equipamento e ON e.codigo = m.equipamento
JOIN dw.dim_equipamento v ON v.codigo = m.veiculo
JOIN dw.dim_unidade o ON o.codigo = m.origem
JOIN dw.dim_unidade u ON u.codigo = m.destino;

-- ==========================================
-- 12. INDICES PARA CONSULTAS ANALITICAS
-- ==========================================

CREATE INDEX idx_operacao_unidade_data
    ON dw.fato_operacao (unidade_id, data_id);

CREATE INDEX idx_operacao_equipamento_data
    ON dw.fato_operacao (equipamento_id, data_id);

CREATE INDEX idx_movimento_data_tipo
    ON dw.fato_movimento (data_id, tipo);

CREATE INDEX idx_peps_movimento
    ON dw.fato_peps (movimento_id);

CREATE INDEX idx_estoque_local_data
    ON dw.fato_estoque (local_id, data_id);

-- ==========================================
-- 13. TESTES DE ACEITE DA CARGA
-- ==========================================

DO $$
DECLARE
    tabela TEXT;
    origem TEXT;
    qtd_origem BIGINT;
    qtd_destino BIGINT;
BEGIN

    FOR tabela, origem IN
        SELECT * FROM (
            VALUES
                ('dim_equipamento','equipamentos'),
                ('fato_operacao','operacao'),
                ('fato_producao','producao'),
                ('fato_movimento','movimentos'),
                ('fato_estoque','estoque'),
                ('fato_peps','peps_lotes'),
                ('fato_alocacao','alocacoes'),
                ('fato_mobilizacao','mobilizacoes')
        ) AS t(destino, fonte)
    LOOP
        EXECUTE format(
            'SELECT COUNT(*) FROM gold.%I', origem
        ) INTO qtd_origem;

        EXECUTE format(
            'SELECT COUNT(*) FROM dw.%I', tabela
        ) INTO qtd_destino;

        IF qtd_origem <> qtd_destino THEN
            RAISE EXCEPTION
                'Divergencia em %: origem %, destino %',
                tabela, qtd_origem, qtd_destino;
        END IF;
    END LOOP;

    -- Confere custo e volume dos lotes PEPS.
    IF EXISTS (
        SELECT 1
        FROM dw.fato_movimento m
        LEFT JOIN (
            SELECT movimento_id,
                   SUM(custo) AS custo,
                   SUM(litros) AS litros
            FROM dw.fato_peps
            GROUP BY movimento_id
        ) p ON p.movimento_id = m.movimento_id
        WHERE m.tipo = 'CONSUMO'
          AND (
              p.custo IS DISTINCT FROM m.valor
              OR p.litros IS DISTINCT FROM m.litros
          )
    ) THEN
        RAISE EXCEPTION 'Divergencia PEPS';
    END IF;

    -- Confere capacidade dos locais de estoque.
    IF EXISTS (
        SELECT 1
        FROM dw.fato_estoque f
        JOIN dw.dim_local_estoque l USING (local_id)
        WHERE f.saldo_litros > l.capacidade_litros
    ) THEN
        RAISE EXCEPTION 'Estoque acima da capacidade';
    END IF;

    -- Confere consumo entre operacao e movimentacao.
    IF (
        SELECT SUM(litros) FROM dw.fato_operacao
    ) IS DISTINCT FROM (
        SELECT SUM(litros)
        FROM dw.fato_movimento
        WHERE tipo = 'CONSUMO'
    ) THEN
        RAISE EXCEPTION 'Divergencia de consumo';
    END IF;

    RAISE NOTICE 'DATA WAREHOUSE: TESTES APROVADOS';

END $$;

COMMIT;

ANALYZE dw.fato_operacao;
ANALYZE dw.fato_producao;
ANALYZE dw.fato_movimento;
ANALYZE dw.fato_estoque;

-- ==========================================
-- 14. RELATORIO DE ACEITE
-- ==========================================

SELECT 'dim_data' AS tabela, COUNT(*) AS registros
FROM dw.dim_data
UNION ALL
SELECT 'dim_unidade', COUNT(*) FROM dw.dim_unidade
UNION ALL
SELECT 'dim_equipamento', COUNT(*) FROM dw.dim_equipamento
UNION ALL
SELECT 'dim_local_estoque', COUNT(*) FROM dw.dim_local_estoque
UNION ALL
SELECT 'fato_operacao', COUNT(*) FROM dw.fato_operacao
UNION ALL
SELECT 'fato_producao', COUNT(*) FROM dw.fato_producao
UNION ALL
SELECT 'fato_movimento', COUNT(*) FROM dw.fato_movimento
UNION ALL
SELECT 'fato_estoque', COUNT(*) FROM dw.fato_estoque
UNION ALL
SELECT 'fato_peps', COUNT(*) FROM dw.fato_peps
UNION ALL
SELECT 'fato_alocacao', COUNT(*) FROM dw.fato_alocacao
UNION ALL
SELECT 'fato_mobilizacao', COUNT(*) FROM dw.fato_mobilizacao;

