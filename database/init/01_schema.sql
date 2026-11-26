-- =============================================================================
-- SIMIRS Nova Friburgo - Schema Espacial PostGIS (Ativação Futura em Docker)
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS postgis;

-- 1. Pontos de Entrega Voluntária (PEVs) e Ecopontos Auditados (27 locais / 31 equip.)
CREATE TABLE IF NOT EXISTS pevs_instalados (
    id_ponto VARCHAR(16) PRIMARY KEY,
    local_padronizado TEXT NOT NULL,
    endereco_original_ebma TEXT,
    bairro TEXT NOT NULL,
    distrito_oficial TEXT NOT NULL,
    utp_bacia TEXT NOT NULL,
    tipo_estrutura TEXT NOT NULL,
    acesso TEXT NOT NULL,
    publico_aberto BOOLEAN NOT NULL DEFAULT TRUE,
    capacidade_unit_litros INTEGER NOT NULL,
    quantidade_equipamentos INTEGER NOT NULL,
    capacidade_total_litros INTEGER NOT NULL,
    capacidade_kg_ciclo DOUBLE PRECISION,
    capacidade_t_mes_2x_sem DOUBLE PRECISION,
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    altitude_m DOUBLE PRECISION,
    desnivel_usina_m DOUBLE PRECISION,
    fonte_altimetria TEXT,
    dist_euclidiana_km DOUBLE PRECISION,
    dist_viaria_estimada_km DOUBLE PRECISION,
    dist_ida_volta_km DOUBLE PRECISION,
    iniciativa TEXT,
    residuos_aceitos TEXT,
    url_google_maps TEXT,
    status_atual TEXT DEFAULT 'Aguardando verificação',
    geom GEOMETRY(Point, 4326) NOT NULL,
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_pevs_instalados_geom ON pevs_instalados USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_pevs_instalados_distrito ON pevs_instalados (distrito_oficial);

-- 2. Diagnóstico Territorial Consolidado dos 8 Distritos Oficiais e 3 UTPs
CREATE TABLE IF NOT EXISTS diagnostico_distritos (
    distrito_oficial TEXT PRIMARY KEY,
    utp_bacia_predominante TEXT NOT NULL,
    populacao_ibge_2022 INTEGER NOT NULL,
    populacao_pmgirs_2026 INTEGER NOT NULL,
    qtd_locais INTEGER NOT NULL DEFAULT 0,
    qtd_locais_publicos INTEGER NOT NULL DEFAULT 0,
    qtd_equipamentos INTEGER NOT NULL DEFAULT 0,
    capacidade_total_litros INTEGER NOT NULL DEFAULT 0,
    capacidade_publica_litros INTEGER NOT NULL DEFAULT 0,
    capacidade_t_mes_2x_sem DOUBLE PRECISION NOT NULL DEFAULT 0,
    oferta_secos_t_mes DOUBLE PRECISION NOT NULL DEFAULT 0,
    cobertura_litros_por_mil_hab DOUBLE PRECISION NOT NULL DEFAULT 0,
    dist_media_usina_km DOUBLE PRECISION,
    altitude_media_m DOUBLE PRECISION,
    classificacao_cobertura TEXT NOT NULL,
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. Sugestões Espaciais de Novos Ecopontos (2.500 L com bocais restritivos)
CREATE TABLE IF NOT EXISTS sugestoes_novos_pevs (
    id_sugestao VARCHAR(16) PRIMARY KEY,
    polo_prioritario TEXT NOT NULL,
    distrito_oficial TEXT NOT NULL,
    utp_bacia TEXT NOT NULL,
    tipo_estrutura TEXT NOT NULL DEFAULT 'Ecoponto (2500L) com Bocal Restritivo',
    capacidade_total_litros INTEGER NOT NULL DEFAULT 2500,
    prioridade_rank INTEGER NOT NULL,
    score_deficit DOUBLE PRECISION NOT NULL,
    dist_pev_publico_atual_km DOUBLE PRECISION,
    dist_viaria_usina_km DOUBLE PRECISION,
    justificativa TEXT NOT NULL,
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    geom GEOMETRY(Point, 4326) NOT NULL,
    criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sugestoes_geom ON sugestoes_novos_pevs USING GIST (geom);

-- 4. Relatos Participativos de Auditoria de Campo (com expiração automática TTL = 7 dias)
CREATE TABLE IF NOT EXISTS relatos_campo (
    id_relato TEXT PRIMARY KEY,
    timestamp_iso TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ GENERATED ALWAYS AS (timestamp_iso + INTERVAL '7 days') STORED,
    id_ponto VARCHAR(16) NOT NULL REFERENCES pevs_instalados (id_ponto) ON DELETE CASCADE,
    local_padronizado TEXT NOT NULL,
    bairro TEXT NOT NULL,
    distrito_oficial TEXT NOT NULL,
    status_reportado TEXT NOT NULL CHECK (
        status_reportado IN (
            'Reciclável Limpo',
            'Contaminação Leve',
            'Descaracterizado / Lixo Comum',
            'Transbordando / Sem coleta'
        )
    ),
    contexto_sazonal TEXT NOT NULL,
    observacao TEXT,
    analise_ia_resumo TEXT,
    fonte_relato TEXT NOT NULL DEFAULT 'Relato Cidadão'
);

CREATE INDEX IF NOT EXISTS idx_relatos_ponto_ts ON relatos_campo (id_ponto, timestamp_iso DESC);

-- View operacional respeitando a regra de TTL de 7 dias
CREATE OR REPLACE VIEW vw_status_atual_pevs AS
SELECT
    p.id_ponto,
    p.local_padronizado,
    p.bairro,
    p.distrito_oficial,
    COALESCE(r.status_reportado, 'Aguardando verificação') AS status_vigente,
    r.timestamp_iso AS ultimo_relato_em,
    r.contexto_sazonal,
    CASE
        WHEN r.id_relato IS NULL THEN TRUE
        ELSE FALSE
    END AS aguardando_verificacao
FROM pevs_instalados p
LEFT JOIN LATERAL (
    SELECT rc.*
    FROM relatos_campo rc
    WHERE rc.id_ponto = p.id_ponto
      AND rc.timestamp_iso >= NOW() - INTERVAL '7 days'
    ORDER BY rc.timestamp_iso DESC
    LIMIT 1
) r ON TRUE;

-- 5. Telemetria Anônima de Dúvidas ("Mapa da Contaminação" - Fiscal Amigo)
CREATE TABLE IF NOT EXISTS telemetria_duvidas (
    id SERIAL PRIMARY KEY,
    data TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    bairro TEXT NOT NULL,
    item TEXT NOT NULL,
    veredito TEXT NOT NULL,
    risco_contaminacao TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_telemetria_data ON telemetria_duvidas (data DESC);
