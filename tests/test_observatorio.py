"""Suíte de testes automatizados do Observatório SIMIRS Nova Friburgo."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest

from src.ai.pev_auditor import get_current_pev_statuses, register_field_report
from src.ai.spatial_optimizer import run_spatial_optimizer
from src.ai.waste_classifier import (
    LOCAL_WASTE_DB,
    VEREDITO_LOG_REVERSA,
    VEREDITO_PEV,
    VEREDITO_REJEITO,
    classify_waste,
    lookup_local_dictionary,
)
from src.config import (
    DIAGNOSTICO_DISTRITOS_PARQUET,
    ENRICHED_PEVS_GEOJSON,
    RAW_PEVS_CSV,
    STATUS_EXPIRADO_PADRAO,
    SUGESTOES_NOVOS_PEVS_GEOJSON,
)
from src.environmental.fipe_cross_analysis import (
    CENARIO_EBMA,
    CENARIO_FIPE,
    get_fipe_audit_discrepancies,
    get_purity_gain_comparison,
    get_scenario_metrics,
    get_utp_summary,
    simulate_expansion,
)
from src.etl.enrich_pevs import run_etl
from src.utils.edu_card import generate_educational_card_png


def test_seed_csv_exact_audit_totals() -> None:
    """Confirma todos os números exatos da base semente auditada (Seção 4)."""
    df = pd.read_csv(RAW_PEVS_CSV)
    assert len(df) == 27
    assert int(df["quantidade_equipamentos"].sum()) == 31
    assert int(df["capacidade_total_litros"].sum()) == 41_500

    publicos = df[df["acesso"] == "Público Aberto"]
    restritos = df[df["acesso"] != "Público Aberto"]
    assert len(publicos) == 21
    assert int(publicos["capacidade_total_litros"].sum()) == 35_500
    assert len(restritos) == 6
    assert int(restritos["capacidade_total_litros"].sum()) == 6_000


def test_etl_geospatial_and_districts() -> None:
    """Valida ETL em EPSG:31983, tortuosidade 1,38x, 8 distritos e 3 UTPs."""
    gdf, dist_df = run_etl(skip_external_elevation=True)
    assert ENRICHED_PEVS_GEOJSON.exists()
    assert DIAGNOSTICO_DISTRITOS_PARQUET.exists()
    assert len(gdf) == 27
    assert gdf.crs.to_string() == "EPSG:4326"
    assert (gdf["dist_viaria_estimada_km"] >= gdf["dist_euclidiana_km"]).all()
    assert gdf["altitude_m"].notna().all()

    # Todos os 8 Distritos Oficiais presentes, com Riograndina = 0 L
    assert len(dist_df) == 8
    riograndina = dist_df[dist_df["distrito_oficial"] == "2º Distrito - Riograndina"].iloc[0]
    assert int(riograndina["capacidade_total_litros"]) == 0
    assert riograndina["classificacao_cobertura"] == "Deserto Total"

    # Proporções exatas das 3 Bacias (UTPs)
    utp = get_utp_summary(gdf).set_index("utp_bacia")
    assert utp.loc["UTP Rio Bengalas", "participacao_pct"] == pytest.approx(85.54, abs=0.05)
    assert utp.loc["UTP Rio Macaé", "participacao_pct"] == pytest.approx(9.64, abs=0.05)
    assert utp.loc["UTP Rio Grande", "participacao_pct"] == pytest.approx(4.82, abs=0.05)


def test_environmental_engine_fipe_ebma() -> None:
    """Valida indicadores ambientais, saturação 92,75%, pureza 60->80% e simulador."""
    ebma = get_scenario_metrics(CENARIO_EBMA)
    fipe = get_scenario_metrics(CENARIO_FIPE)
    assert ebma["oferta_secos_t_mes"] == pytest.approx(2314.71, abs=0.1)
    assert ebma["saturacao_fisica_pct"] == pytest.approx(92.75, abs=0.05)
    assert ebma["cumprimento_meta_2026_pct"] == pytest.approx(4.26, abs=0.05)
    assert fipe["rsu_total_t_mes"] > ebma["rsu_total_t_mes"]

    purity = get_purity_gain_comparison(20.0, 0.60, 0.80)
    assert purity["ganho_mensal_t"] == pytest.approx(4.0, abs=0.01)
    assert purity["ganho_anual_t"] == pytest.approx(48.0, abs=0.01)

    sim_base = simulate_expansion(taxa_pureza=0.60, freq_semanal=2, novos_ecopontos_2500l=0)
    sim_exp = simulate_expansion(taxa_pureza=0.80, freq_semanal=4, novos_ecopontos_2500l=8)
    assert sim_exp["recuperado_liquido_t_mes"] > sim_base["recuperado_liquido_t_mes"]
    assert sim_exp["familias_cadunico_formalizadas"] >= sim_base["familias_cadunico_formalizadas"]
    assert sim_exp["ganho_icms_ecologico_anual_brl"] >= sim_base["ganho_icms_ecologico_anual_brl"]
    assert len(get_fipe_audit_discrepancies()) >= 5


def test_fiscal_amigo_50_items_and_offline_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Garante 50 itens no cache local, fallback sem GEMINI_API_KEY e telemetria CSV."""
    assert len(LOCAL_WASTE_DB) == 50
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    hit_pizza = lookup_local_dictionary("caixa de pizza engordurada")
    assert hit_pizza is not None
    assert hit_pizza["veredito"] == VEREDITO_REJEITO

    hit_pet = lookup_local_dictionary("garrafa pet")
    assert hit_pet is not None
    assert hit_pet["veredito"] == VEREDITO_PEV

    hit_oleo = lookup_local_dictionary("óleo de cozinha usado")
    assert hit_oleo is not None
    assert hit_oleo["veredito"] == VEREDITO_LOG_REVERSA

    tel_file = tmp_path / "telemetria_test.csv"
    res = classify_waste(
        query_text="vidro quebrado",
        bairro="Olaria",
        record_telemetry=True,
        telemetry_path=tel_file,
    )
    assert res["veredito"] == VEREDITO_REJEITO
    assert res["gemini_called"] is False
    df_tel = pd.read_csv(tel_file)
    assert list(df_tel.columns) == ["data", "bairro", "item", "veredito", "risco_contaminacao"]
    assert df_tel.iloc[-1]["bairro"] == "Olaria"

    # Fallback para item inédito sem chave Gemini
    res_unknown = classify_waste(
        query_text="objeto espacial desconhecido xyz",
        bairro="Centro",
        record_telemetry=False,
    )
    assert res_unknown["veredito"] == VEREDITO_REJEITO
    assert res_unknown["gemini_called"] is False


def test_pev_auditor_ttl_7_days_expiration(tmp_path: Path) -> None:
    """Confirma que relatos <=7 dias ficam ativos e >7 dias expiram para 'Aguardando verificação'."""
    pevs = gpd.read_file(ENRICHED_PEVS_GEOJSON)
    relatos_file = tmp_path / "relatos_ttl.csv"
    now = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)

    # Relato recente (3 dias atrás) -> DEVE permanecer ativo
    register_field_report(
        id_ponto="ECO_01",
        local_padronizado="Praça Dermerval Barbosa Moreira",
        bairro="Centro",
        distrito_oficial="1º Distrito - Sede",
        status_reportado="Contaminação Leve",
        timestamp=now - timedelta(days=3),
        relatos_path=relatos_file,
    )
    # Relato expirado (8 dias atrás) -> DEVE expirar para 'Aguardando verificação'
    register_field_report(
        id_ponto="ECO_03",
        local_padronizado="Praça do Cônego",
        bairro="Cônego",
        distrito_oficial="1º Distrito - Sede",
        status_reportado="Descaracterizado / Lixo Comum",
        timestamp=now - timedelta(days=8),
        relatos_path=relatos_file,
    )

    hydrated = get_current_pev_statuses(pevs, now=now, ttl_days=7, relatos_path=relatos_file).set_index("id_ponto")
    assert hydrated.loc["ECO_01", "status_atual"] == "Contaminação Leve"
    assert bool(hydrated.loc["ECO_01", "relato_ativo"]) is True

    assert hydrated.loc["ECO_03", "status_atual"] == STATUS_EXPIRADO_PADRAO
    assert bool(hydrated.loc["ECO_03", "ttl_expirado"]) is True


def test_spatial_optimizer_and_edu_card() -> None:
    """Valida geração dos 8 novos Ecopontos recomendados e PNG com QR Code."""
    sug_gdf = run_spatial_optimizer()
    assert SUGESTOES_NOVOS_PEVS_GEOJSON.exists()
    assert len(sug_gdf) == 8
    assert int(sug_gdf["capacidade_total_litros"].sum()) == 20_000
    assert "2º Distrito - Riograndina" in set(sug_gdf["distrito_oficial"])

    png_bytes = generate_educational_card_png(
        local_padronizado="Praça Dermerval Barbosa Moreira",
        bairro="Centro",
        distrito_oficial="1º Distrito - Sede",
        tipo_estrutura="Ecoponto (2500L)",
        capacidade_total_litros=2500,
        url_destino="https://www.google.com/maps/dir/?api=1&destination=-22.281962,-42.531554",
    )
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(png_bytes) > 15_000


def test_streamlit_app_renders_without_runtime_errors() -> None:
    """Executa app/main.py em modo headless via Streamlit AppTest garantindo zero exceções."""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file("app/main.py", default_timeout=30)
    at.run()
    assert not at.exception, f"Exceção inesperada no Streamlit: {at.exception}"
    assert len(at.tabs) == 3
