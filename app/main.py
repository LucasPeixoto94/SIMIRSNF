"""Observatório Geoespacial de Reciclagem de Nova Friburgo (Protótipo SIMIRS).

Aplicação pública mobile-first em Streamlit com 3 abas principais:
1. Guia do Cidadão & Verificador Anti-Contaminação
2. Diagnóstico Cruzado (EBMA vs. FIPE 2024) & Controle Social
3. Simulador de Expansão, Catadores & ICMS Ecológico
"""

from __future__ import annotations

import sys
from pathlib import Path

# Garante resolução do pacote `src` ao executar `streamlit run app/main.py`
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import folium
import geopandas as gpd
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from streamlit_folium import st_folium

from src.ai.pev_auditor import (
    analyze_pev_photo_in_memory,
    ensure_reports_file,
    get_current_pev_statuses,
    register_field_report,
)
from src.ai.spatial_optimizer import run_spatial_optimizer
from src.ai.waste_classifier import (
    LOCAL_WASTE_DB,
    VEREDITO_LOG_REVERSA,
    VEREDITO_PEV,
    VEREDITO_REJEITO,
    classify_waste,
    ensure_telemetry_file,
)
from src.config import (
    DATA_ULTIMA_VERIFICACAO,
    DIAGNOSTICO_DISTRITOS_PARQUET,
    ENRICHED_PEVS_GEOJSON,
    MAX_GEMINI_CALLS_SESSION,
    RELATOS_CAMPO_CSV,
    STATUS_AUDITORIA_OPCOES,
    STATUS_EXPIRADO_PADRAO,
    SUGESTOES_NOVOS_PEVS_GEOJSON,
    TELEMETRIA_DUVIDAS_CSV,
    TTL_DIAS_RELATO,
    USINA_CORREGO_DANTAS,
    get_gemini_api_key,
    is_postgis_enabled,
)
from src.environmental.fipe_cross_analysis import (
    CATADORES_CADUNICO,
    CENARIO_EBMA,
    CENARIO_FIPE,
    DEMOGRAFIA,
    GRAVIMETRIA_RECUPERADA_SELETIVA,
    OPERACAO_REAL,
    SERIE_HISTORICA_RSU_2017_2021,
    get_fipe_audit_discrepancies,
    get_purity_gain_comparison,
    get_saturation_funnel,
    get_scenario_metrics,
    get_utp_summary,
    simulate_expansion,
)
from src.etl.enrich_pevs import run_etl
from src.utils.edu_card import generate_educational_card_png

# =============================================================================
# CONFIGURAÇÃO DA PÁGINA E ESTILO MOBILE-FIRST
# =============================================================================
st.set_page_config(
    page_title="Observatório de Reciclagem de Nova Friburgo • SIMIRS",
    page_icon="♻️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.2rem;
        padding-bottom: 2.5rem;
        max-width: 1260px;
    }
    .gov-banner {
        background: linear-gradient(90deg, #FEF9C3 0%, #FFFBEB 100%);
        border-left: 5px solid #D97706;
        border-radius: 10px;
        padding: 0.85rem 1.05rem;
        margin-bottom: 1rem;
        color: #78350F;
        font-size: 0.92rem;
        line-height: 1.45;
    }
    .hero-box {
        background: linear-gradient(135deg, #14532D 0%, #166534 55%, #15803D 100%);
        color: #FFFFFF;
        border-radius: 16px;
        padding: 1.35rem 1.5rem;
        margin-bottom: 1rem;
    }
    .hero-box h1 {
        color: #FFFFFF !important;
        margin: 0 0 0.35rem 0;
        font-size: 1.65rem;
    }
    .hero-box p {
        color: #DCFCE7;
        margin: 0;
        font-size: 0.96rem;
    }
    .pev-card {
        background: #FFFFFF;
        border: 1px solid #DCE7DF;
        border-radius: 12px;
        padding: 0.9rem 1rem;
        margin-bottom: 0.7rem;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
    }
    .badge {
        display: inline-block;
        padding: 0.18rem 0.55rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        margin-right: 0.35rem;
    }
    .badge-eco { background: #DCFCE7; color: #166534; }
    .badge-pev { background: #DBEAFE; color: #1E40AF; }
    .badge-restrito { background: #F1F5F9; color: #475569; }
    .badge-ok { background: #D1FAE5; color: #065F46; }
    .badge-warn { background: #FEF3C7; color: #92400E; }
    .badge-danger { background: #FEE2E2; color: #991B1B; }
    .badge-wait { background: #E2E8F0; color: #334155; }
    .lgpd-box {
        background: #EFF6FF;
        border-left: 4px solid #2563EB;
        border-radius: 8px;
        padding: 0.75rem 0.95rem;
        color: #1E3A8A;
        font-size: 0.88rem;
        margin: 0.5rem 0 0.75rem 0;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# =============================================================================
# CARREGAMENTO DE DADOS COM CACHE (FILE-FIRST)
# =============================================================================
@st.cache_data(ttl=120, show_spinner=False)
def load_pevs_and_districts() -> tuple[gpd.GeoDataFrame, pd.DataFrame]:
    """Carrega pevs_enriquecidos.geojson e diagnostico_distritos.parquet (gera se ausentes)."""
    if not ENRICHED_PEVS_GEOJSON.exists() or not DIAGNOSTICO_DISTRITOS_PARQUET.exists():
        run_etl(skip_external_elevation=True)
    pevs = gpd.read_file(ENRICHED_PEVS_GEOJSON)
    pevs["publico_aberto"] = pevs["publico_aberto"].astype(bool)
    distritos = pd.read_parquet(DIAGNOSTICO_DISTRITOS_PARQUET)
    return pevs, distritos


@st.cache_data(ttl=120, show_spinner=False)
def load_suggestions() -> gpd.GeoDataFrame:
    """Carrega sugestoes_novos_pevs.geojson (executa otimizador se ausente)."""
    if not SUGESTOES_NOVOS_PEVS_GEOJSON.exists():
        run_spatial_optimizer()
    return gpd.read_file(SUGESTOES_NOVOS_PEVS_GEOJSON)


@st.cache_data(ttl=30, show_spinner=False)
def load_field_reports() -> pd.DataFrame:
    """Carrega relatos participativos de campo."""
    return ensure_reports_file(RELATOS_CAMPO_CSV)


@st.cache_data(ttl=30, show_spinner=False)
def load_doubt_telemetry() -> pd.DataFrame:
    """Carrega telemetria anônima do verificador anti-contaminação."""
    return ensure_telemetry_file(TELEMETRIA_DUVIDAS_CSV)


def _status_badge_class(status: str) -> str:
    if status == "Reciclável Limpo":
        return "badge-ok"
    if status == "Contaminação Leve":
        return "badge-warn"
    if status in {"Descaracterizado / Lixo Comum", "Transbordando / Sem coleta"}:
        return "badge-danger"
    return "badge-wait"


def _folium_status_color(status: str, is_ecoponto: bool) -> str:
    if status in {"Descaracterizado / Lixo Comum", "Transbordando / Sem coleta"}:
        return "red"
    if status == "Contaminação Leve":
        return "orange"
    if status == "Reciclável Limpo":
        return "green"
    return "darkgreen" if is_ecoponto else "blue"


def build_citizen_map(df_points: pd.DataFrame) -> folium.Map:
    """Constrói mapa Folium diferenciando Ecopontos (2.500 L), PEVs (1.000 L) e status TTL."""
    center_lat = float(df_points["latitude"].mean()) if not df_points.empty else -22.2819
    center_lon = float(df_points["longitude"].mean()) if not df_points.empty else -42.5315
    m = folium.Map(location=[center_lat, center_lon], zoom_start=12, tiles="OpenStreetMap")

    # Marcador da Usina de Triagem / Aterro de Córrego Dantas
    folium.Marker(
        location=[USINA_CORREGO_DANTAS["latitude"], USINA_CORREGO_DANTAS["longitude"]],
        tooltip="Usina de Triagem / Aterro de Córrego Dantas (RJ-130, Km 63)",
        popup=(
            f"<b>{USINA_CORREGO_DANTAS['nome']}</b><br>"
            "1 esteira • 3 prensas • 5 colaboradores<br>"
            "40% de rejeito atual por contaminação na fonte"
        ),
        icon=folium.Icon(color="darkred", icon="industry", prefix="fa"),
    ).add_to(m)

    for _, row in df_points.iterrows():
        is_eco = "Ecoponto" in str(row["tipo_estrutura"])
        status = str(row["status_atual"])
        color = _folium_status_color(status, is_eco)
        icon_name = "recycle" if is_eco else "trash"
        acesso_tag = "Público Aberto" if bool(row["publico_aberto"]) else f"Restrito ({row['acesso']})"

        popup_html = (
            f"<div style='min-width:220px;font-family:sans-serif;font-size:13px;'>"
            f"<b>{row['local_padronizado']}</b><br>"
            f"<span>{row['tipo_estrutura']} • {int(row['capacidade_total_litros']):,} L</span><br>"
            f"<span><b>Bairro:</b> {row['bairro']} ({row['distrito_oficial']})</span><br>"
            f"<span><b>Acesso:</b> {acesso_tag}</span><br>"
            f"<span><b>Status (TTL {TTL_DIAS_RELATO}d):</b> {status}</span><br>"
            f"<span><b>Dist. Usina:</b> {row['dist_viaria_estimada_km']:.1f} km (viária est.)</span><br>"
            f"<a href='{row['url_google_maps']}' target='_blank' "
            f"style='display:inline-block;margin-top:6px;padding:4px 8px;background:#15803D;"
            f"color:#fff;text-decoration:none;border-radius:5px;'>Traçar rota no Google Maps</a>"
            f"</div>"
        ).replace(",", ".")

        folium.Marker(
            location=[float(row["latitude"]), float(row["longitude"])],
            tooltip=f"{row['id_ponto']} • {row['local_padronizado']} ({row['tipo_estrutura']}) — {status}",
            popup=folium.Popup(popup_html, max_width=290),
            icon=folium.Icon(color=color, icon=icon_name, prefix="fa"),
        ).add_to(m)

    return m


def build_expansion_map(pevs_df: pd.DataFrame, sug_df: pd.DataFrame) -> folium.Map:
    """Mapa comparando a rede atual de pontos com os 8 novos Ecopontos recomendados pela IA."""
    m = folium.Map(location=[-22.285, -42.515], zoom_start=11, tiles="OpenStreetMap")

    for _, row in pevs_df.iterrows():
        is_pub = bool(row["publico_aberto"])
        folium.CircleMarker(
            location=[float(row["latitude"]), float(row["longitude"])],
            radius=6 if "Ecoponto" in str(row["tipo_estrutura"]) else 4,
            color="#15803D" if is_pub else "#64748B",
            fill=True,
            fill_opacity=0.75,
            tooltip=f"Existente: {row['local_padronizado']} ({row['tipo_estrutura']} — {row['acesso']})",
        ).add_to(m)

    for _, row in sug_df.iterrows():
        popup_html = (
            f"<div style='min-width:230px;font-family:sans-serif;font-size:13px;'>"
            f"<b>#{int(row['prioridade_rank'])} • {row['polo_prioritario']}</b><br>"
            f"<span>{row['local_sugerido']}</span><br>"
            f"<span><b>Distrito:</b> {row['distrito_oficial']} | {row['utp_bacia']}</span><br>"
            f"<span><b>Estrutura:</b> {row['tipo_estrutura']}</span><br>"
            f"<span><b>Dist. PEV público mais próximo:</b> {row['dist_pev_publico_atual_km']:.1f} km</span><br>"
            f"<span><b>Justificativa:</b> {row['justificativa']}</span>"
            f"</div>"
        )
        folium.Marker(
            location=[float(row["latitude"]), float(row["longitude"])],
            tooltip=f"Sugestão #{int(row['prioridade_rank'])}: {row['polo_prioritario']} (2.500 L)",
            popup=folium.Popup(popup_html, max_width=300),
            icon=folium.Icon(color="purple", icon="star", prefix="fa"),
        ).add_to(m)

    return m


# =============================================================================
# INICIALIZAÇÃO DE ESTADO E CABEÇALHO DE GOVERNANÇA
# =============================================================================
if "gemini_calls_used" not in st.session_state:
    st.session_state["gemini_calls_used"] = 0

pevs_base, distritos_df = load_pevs_and_districts()
pevs_hydrated = get_current_pev_statuses(pevs_base, relatos_path=RELATOS_CAMPO_CSV)
sugestoes_gdf = load_suggestions()
relatos_df = load_field_reports()
telemetria_df = load_doubt_telemetry()

# Regra 1: Aviso Institucional Claro (Obrigatório na Tela Inicial)
st.markdown(
    """
    <div class="gov-banner">
        <strong>Aviso Institucional (Governança e Transparência):</strong>
        Este é um <strong>observatório independente de orientação cidadã, educação ambiental e controle social</strong>
        (Protótipo SIMIRS — Nova Friburgo), e <strong>NÃO constitui um canal oficial de despacho operacional da Prefeitura
        de Nova Friburgo ou da EBMA</strong>. Relatos enviados nesta plataforma alimentam diagnósticos periódicos e não
        acionam coleta imediata.
    </div>
    """,
    unsafe_allow_html=True,
)

# Cabeçalho principal
st.markdown(
    """
    <div class="hero-box">
        <h1>♻️ Observatório Geoespacial de Reciclagem de Nova Friburgo</h1>
        <p>
            Protótipo SIMIRS • Combate aos <strong>40% de rejeito por contaminação na fonte (8,0 t/mês ou 96 t/ano)</strong>
            na Usina de Triagem de Córrego Dantas e auditoria territorial da coleta seletiva nos 8 Distritos Oficiais.
        </p>
    </div>
    """,
    unsafe_allow_html=True,
)

# Indicador discreto de modo operacional e chave IA
api_ativa = bool(get_gemini_api_key())
modo_storage = "PostGIS (Docker)" if is_postgis_enabled() else "Portátil File-First (CSV/GeoJSON/Parquet)"
st.caption(
    f"Modo de dados: **{modo_storage}** | "
    f"IA Anti-Contaminação: **Cache Local (50 itens)** + "
    f"{f'Gemini 2.5 Flash ativo ({st.session_state.gemini_calls_used}/{MAX_GEMINI_CALLS_SESSION} chamadas na sessão)' if api_ativa else 'Fallback Offline (sem GEMINI_API_KEY)'} | "
    f"Última verificação da base: **{DATA_ULTIMA_VERIFICACAO}**"
)

# =============================================================================
# 3 ABAS PRINCIPAIS
# =============================================================================
tab1, tab2, tab3 = st.tabs(
    [
        "📍 Guia do Cidadão & Verificador Anti-Contaminação",
        "📊 Diagnóstico Cruzado (EBMA vs. FIPE 2024) & Controle Social",
        "🚀 Simulador de Expansão, Catadores & ICMS Ecológico",
    ]
)

# -----------------------------------------------------------------------------
# ABA 1 — GUIA DO CIDADÃO & VERIFICADOR ANTI-CONTAMINAÇÃO (MOBILE-FIRST)
# -----------------------------------------------------------------------------
with tab1:
    st.subheader("1. Onde descartar em 10 segundos (Nova Friburgo)")
    st.caption(
        "Por padrão exibimos apenas os **21 pontos públicos abertos (35.500 L)** — ocultando os 6 pontos "
        "restritos de condomínios/garagem para evitar viagens perdidas."
    )

    col_f1, col_f2, col_f3 = st.columns([2, 2, 1.5])
    with col_f1:
        bairros_disponiveis = ["Todos os bairros"] + sorted(pevs_hydrated["bairro"].unique().tolist())
        bairro_filtro = st.selectbox("Filtrar por Bairro", bairros_disponiveis, key="filtro_bairro_aba1")
    with col_f2:
        busca_texto = st.text_input(
            "Buscar por rua, praça ou distrito",
            placeholder="Ex.: Praça Demerval, Olaria, Lumiar...",
            key="busca_ponto_aba1",
        )
    with col_f3:
        mostrar_restritos = st.checkbox(
            "Incluir os 6 pontos restritos",
            value=False,
            help="Mostra também condomínios fechados, ponto rural restrito e garagem operacional EBMA.",
        )

    df_visivel = pevs_hydrated.copy()
    if not mostrar_restritos:
        df_visivel = df_visivel[df_visivel["publico_aberto"]]
    if bairro_filtro != "Todos os bairros":
        df_visivel = df_visivel[df_visivel["bairro"] == bairro_filtro]
    if busca_texto.strip():
        q = busca_texto.strip().lower()
        mask = (
            df_visivel["local_padronizado"].str.lower().str.contains(q, na=False)
            | df_visivel["bairro"].str.lower().str.contains(q, na=False)
            | df_visivel["distrito_oficial"].str.lower().str.contains(q, na=False)
        )
        df_visivel = df_visivel[mask]

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Pontos exibidos", f"{len(df_visivel)}")
    k2.metric("Ecopontos (2.500 L)", f"{int((df_visivel['tipo_estrutura'] == 'Ecoponto (2500L)').sum())}")
    k3.metric("PEVs (1.000 L)", f"{int((df_visivel['tipo_estrutura'] == 'PEV (1000L)').sum())}")
    k4.metric(
        "Capacidade visível",
        f"{int(df_visivel['capacidade_total_litros'].sum()):,} L".replace(",", "."),
    )

    col_map, col_list = st.columns([1.35, 1.0], gap="large")
    with col_map:
        st.caption(
            "Legenda: 🟢 Ecoponto 2.500 L / Limpo | 🔵 PEV 1.000 L | 🟠 Contaminação Leve | "
            "🔴 Descaracterizado ou Transbordando | 🏭 Usina Córrego Dantas"
        )
        mapa_cidadao = build_citizen_map(df_visivel)
        st_folium(mapa_cidadao, width=None, height=430, returned_objects=[])

    with col_list:
        st.markdown("**Pontos encontrados e rota direta:**")
        if df_visivel.empty:
            st.info(
                "Nenhum ponto público encontrado para este filtro. Tente limpar a busca ou verifique "
                "na Aba 3 os 8 novos Ecopontos recomendados para desertos de coleta (como Riograndina)."
            )
        else:
            for _, pt in df_visivel.sort_values(["tipo_estrutura", "bairro"]).head(8).iterrows():
                is_eco = "Ecoponto" in str(pt["tipo_estrutura"])
                badge_tipo = "badge-eco" if is_eco else "badge-pev"
                badge_st = _status_badge_class(str(pt["status_atual"]))
                ttl_info = (
                    f"há {pt['dias_desde_relato']:.1f}d (válido 7d)"
                    if bool(pt["relato_ativo"]) and pd.notna(pt["dias_desde_relato"])
                    else "ciclo semanal — aguarda relato recente"
                )
                restrito_badge = (
                    "" if bool(pt["publico_aberto"]) else f"<span class='badge badge-restrito'>{pt['acesso']}</span>"
                )
                st.markdown(
                    f"""
                    <div class="pev-card">
                        <div>
                            <span class="badge {badge_tipo}">{pt['tipo_estrutura']} • {int(pt['capacidade_total_litros']):,} L</span>
                            {restrito_badge}
                            <span class="badge {badge_st}">{pt['status_atual']}</span>
                        </div>
                        <div style="font-weight:700;font-size:1.0rem;margin-top:0.35rem;color:#0F172A;">
                            {pt['local_padronizado']}
                        </div>
                        <div style="font-size:0.85rem;color:#475569;margin-top:0.15rem;">
                            {pt['bairro']} • {pt['distrito_oficial']} • {ttl_info}
                        </div>
                    </div>
                    """.replace(",", "."),
                    unsafe_allow_html=True,
                )
                st.link_button(
                    f"🗺️ Traçar rota no Google Maps ({pt['id_ponto']})",
                    str(pt["url_google_maps"]),
                    use_container_width=True,
                )
            if len(df_visivel) > 8:
                st.caption(f"Mostrando 8 de {len(df_visivel)} pontos. Use o filtro de bairro acima para refinar.")

    st.divider()

    # -------------------------------------------------------------------------
    # VERIFICADOR ANTI-CONTAMINAÇÃO ("FISCAL AMIGO")
    # -------------------------------------------------------------------------
    st.subheader('2. Verificador "Isso vai pro PEV?" (Fiscal Amigo)')
    st.caption(
        "Evite o *wishcycling*: consulte em 1 segundo no dicionário local de **50 itens críticos** "
        "(custo zero) ou envie uma foto para análise calibrada à Usina de Córrego Dantas."
    )

    c_v1, c_v2 = st.columns([1.4, 1.0], gap="large")
    with c_v1:
        item_query = st.text_input(
            "Digite o resíduo que está na sua mão:",
            placeholder="Ex.: caixa de pizza engordurada, vidro quebrado, isopor, retalho têxtil, nota fiscal...",
            key="fiscal_amigo_query",
        )
        bairro_duvida = st.selectbox(
            "Seu bairro (anônimo — alimenta o Mapa da Contaminação):",
            ["Não informado"] + sorted(pevs_hydrated["bairro"].unique().tolist()) + ["Riograndina", "Duas Pedras", "Ponte da Saudade", "Amparo"],
            key="fiscal_amigo_bairro",
        )
        foto_item = st.file_uploader(
            "Ou envie uma foto do resíduo (opcional — requer GEMINI_API_KEY ativa):",
            type=["jpg", "jpeg", "png", "webp"],
            key="fiscal_amigo_foto",
        )
        btn_verificar = st.button("🔎 Verificar se vai pro PEV", type="primary", use_container_width=True)

        with st.expander("📋 Ver lista rápida dos 50 itens locais monitorados (consulta instantânea)"):
            st.dataframe(
                pd.DataFrame(LOCAL_WASTE_DB)[["item", "veredito", "risco_contaminacao"]],
                use_container_width=True,
                hide_index=True,
            )

    with c_v2:
        if btn_verificar:
            if not item_query.strip() and foto_item is None:
                st.warning("Digite o nome de um item ou envie uma imagem para consultar o Fiscal Amigo.")
            else:
                img_bytes = foto_item.getvalue() if foto_item is not None else None
                mime = foto_item.type if foto_item is not None else None
                res = classify_waste(
                    query_text=item_query,
                    bairro=bairro_duvida,
                    image_bytes=img_bytes,
                    mime_type=mime,
                    calls_used_in_session=st.session_state["gemini_calls_used"],
                    record_telemetry=True,
                    telemetry_path=TELEMETRIA_DUVIDAS_CSV,
                )
                if res.get("gemini_called"):
                    st.session_state["gemini_calls_used"] += 1
                load_doubt_telemetry.clear()

                veredito = res["veredito"]
                if veredito == VEREDITO_PEV:
                    st.success(f"### ✅ {veredito}")
                elif veredito == VEREDITO_REJEITO:
                    st.error(f"### ❌ {veredito}")
                else:
                    st.warning(f"### ⚠️ {veredito}")

                st.markdown(f"**Item identificado:** {res['item']}")
                st.markdown(f"**Por quê?** {res['por_que']}")
                st.info(f"**Como preparar em 10 segundos:** {res['como_preparar_10s']}")
                st.caption(
                    f"Risco de contaminação: **{res['risco_contaminacao']}** | "
                    f"Fonte da resposta: **{res['origem']}**"
                )
        else:
            st.info(
                "💡 **Exemplos rápidos para testar:** *caixa de pizza engordurada*, *vidro quebrado*, "
                "*embalagem longa vida*, *pote de margarina sujo*, *retalho têxtil* ou *blister de remédio*."
            )

    st.divider()

    # -------------------------------------------------------------------------
    # AUDITORIA PARTICIPATIVA (27 PONTOS + LGPD + TTL 7 DIAS) & CARTÃO QR CODE
    # -------------------------------------------------------------------------
    col_aud, col_qr = st.columns(2, gap="large")

    with col_aud:
        st.subheader("3. Reportar Situação do Ponto (Auditoria Cidadã)")
        st.markdown(
            """
            <div class="lgpd-box">
                <strong>Privacidade em Fotos (LGPD):</strong> Ao enviar uma imagem da rua, fotografe
                <strong>apenas o equipamento/resíduo</strong>, evitando capturar rostos de pessoas ou placas
                de veículos. A imagem é analisada apenas em memória e <strong>nunca é salva em disco</strong>.
                Relatos expiram automaticamente em <strong>7 dias (TTL)</strong>.
            </div>
            """,
            unsafe_allow_html=True,
        )

        opcoes_27 = {
            f"{r['id_ponto']} — {r['local_padronizado']} ({r['bairro']})": r["id_ponto"]
            for _, r in pevs_hydrated.sort_values("id_ponto").iterrows()
        }
        ponto_label = st.selectbox("Selecione qualquer um dos 27 pontos (Ecopontos e PEVs):", list(opcoes_27.keys()))
        ponto_id_sel = opcoes_27[ponto_label]
        ponto_row = pevs_hydrated[pevs_hydrated["id_ponto"] == ponto_id_sel].iloc[0]

        status_sel = st.radio(
            "Situação observada no local:",
            STATUS_AUDITORIA_OPCOES,
            horizontal=False,
        )
        evento_climatico = st.selectbox(
            "Contexto climático / sazonal do dia:",
            [
                "Normal",
                "Chuva forte / Tempo úmido",
                "Feriado / Fluxo Turístico",
                "Pós-fim de semana movimentado",
            ],
        )
        obs_relato = st.text_input(
            "Observação breve (opcional):",
            placeholder="Ex.: papelão molhado fora do contêiner, lixo comum misturado...",
        )
        foto_ponto = st.file_uploader(
            "Foto opcional do equipamento/resíduo (sem rostos ou placas):",
            type=["jpg", "jpeg", "png", "webp"],
            key="auditoria_foto_ponto",
        )

        if st.button("📝 Registrar Auditoria de Campo", use_container_width=True):
            ia_resumo = ""
            status_final = status_sel
            if foto_ponto is not None:
                analise = analyze_pev_photo_in_memory(
                    image_bytes=foto_ponto.getvalue(),
                    mime_type=foto_ponto.type or "image/jpeg",
                    calls_used_in_session=st.session_state["gemini_calls_used"],
                )
                if analise.get("gemini_called"):
                    st.session_state["gemini_calls_used"] += 1
                ia_resumo = analise["resumo"]
                if analise.get("status_sugerido"):
                    ia_resumo = f"[Sugestão IA: {analise['status_sugerido']}] {ia_resumo}"

            rec = register_field_report(
                id_ponto=str(ponto_row["id_ponto"]),
                local_padronizado=str(ponto_row["local_padronizado"]),
                bairro=str(ponto_row["bairro"]),
                distrito_oficial=str(ponto_row["distrito_oficial"]),
                status_reportado=status_final,
                evento_climatico=evento_climatico,
                observacao=obs_relato,
                analise_ia_resumo=ia_resumo,
                relatos_path=RELATOS_CAMPO_CSV,
            )
            load_field_reports.clear()
            st.success(
                f"Relato **{rec['id_relato']}** registrado para **{ponto_row['local_padronizado']}** "
                f"({rec['status_reportado']} | {rec['contexto_sazonal']}). Válido por {TTL_DIAS_RELATO} dias."
            )

    with col_qr:
        st.subheader("4. Cartão Educativo com QR Code (WhatsApp / Condomínios)")
        st.caption(
            "Gere um cartão pronto para enviar em grupos de moradores ou imprimir em condomínios e escolas, "
            "com QR Code direto para a rota no Google Maps e regras anti-contaminação."
        )
        opcoes_publicos = {
            f"{r['local_padronizado']} — {r['bairro']} ({r['tipo_estrutura']})": r["id_ponto"]
            for _, r in pevs_hydrated[pevs_hydrated["publico_aberto"]].sort_values("bairro").iterrows()
        }
        qr_label = st.selectbox("Escolha o ponto público para o cartão:", list(opcoes_publicos.keys()))
        qr_row = pevs_hydrated[pevs_hydrated["id_ponto"] == opcoes_publicos[qr_label]].iloc[0]

        card_png = generate_educational_card_png(
            local_padronizado=str(qr_row["local_padronizado"]),
            bairro=str(qr_row["bairro"]),
            distrito_oficial=str(qr_row["distrito_oficial"]),
            tipo_estrutura=str(qr_row["tipo_estrutura"]),
            capacidade_total_litros=int(qr_row["capacidade_total_litros"]),
            url_destino=str(qr_row["url_google_maps"]),
            status_atual=str(qr_row["status_atual"]),
        )
        st.image(card_png, caption=f"Pré-visualização — {qr_row['local_padronizado']}", use_container_width=True)
        st.download_button(
            label="⬇️ Baixar Cartão Educativo PNG (WhatsApp / Impressão)",
            data=card_png,
            file_name=f"cartao_simirs_{qr_row['id_ponto'].lower()}.png",
            mime="image/png",
            use_container_width=True,
        )

# -----------------------------------------------------------------------------
# ABA 2 — DIAGNÓSTICO CRUZADO (EBMA vs. FIPE 2024) & CONTROLE SOCIAL
# -----------------------------------------------------------------------------
with tab2:
    st.subheader("Auditoria Cruzada: Operação Real EBMA vs. Relatório 07 FIPE (Março/2024)")

    cenario_sel = st.radio(
        "Selecione o cenário de referência:",
        [CENARIO_EBMA, CENARIO_FIPE],
        horizontal=True,
        key="cenario_diagnostico",
    )
    met = get_scenario_metrics(cenario_sel)
    st.info(met["descricao"])

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("RSU Total Mensal", f"{met['rsu_total_t_mes']:,.1f} t".replace(",", "."))
    m2.metric("Oferta Secos (33,6%)", f"{met['oferta_secos_t_mes']:,.1f} t/mês".replace(",", "."))
    m3.metric("Saturação Física PEVs", f"{met['saturacao_fisica_pct']:.2f}%", "20,0 / 21,56 t/mês")
    m4.metric("Rejeito Devolvido ao Aterro", "8,0 t/mês", "96 t/ano (40% da coleta)", delta_color="inverse")
    m5.metric("Cumprimento Meta 2026", f"{met['cumprimento_meta_2026_pct']:.2f}%", "12,0 / 281,91 t/mês")

    col_g1, col_g2 = st.columns(2, gap="large")
    with col_g1:
        st.markdown("#### Funil de Saturação da Coleta Seletiva (t/mês)")
        funnel_df = get_saturation_funnel(cenario_sel)
        fig_funnel = px.funnel(
            funnel_df,
            x="toneladas_mes",
            y="etapa",
            hover_data=["detalhe"],
            color_discrete_sequence=["#15803D"],
        )
        fig_funnel.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=360)
        st.plotly_chart(fig_funnel, use_container_width=True)

    with col_g2:
        st.markdown("#### Ganho Imediato Anti-Contaminação (Pureza 60% → 80%)")
        pg = get_purity_gain_comparison(20.0, 0.60, 0.80)
        comp_df = pd.DataFrame(
            [
                {"Cenário": "Atual (60% pureza)", "Destino": "Recuperado na Usina", "t/mês": pg["recuperado_atual_t_mes"]},
                {"Cenário": "Atual (60% pureza)", "Destino": "Rejeito p/ Aterro", "t/mês": pg["rejeito_atual_t_mes"]},
                {"Cenário": "Educação na Fonte (80%)", "Destino": "Recuperado na Usina", "t/mês": pg["recuperado_alvo_t_mes"]},
                {"Cenário": "Educação na Fonte (80%)", "Destino": "Rejeito p/ Aterro", "t/mês": pg["rejeito_alvo_t_mes"]},
            ]
        )
        fig_pur = px.bar(
            comp_df,
            x="Cenário",
            y="t/mês",
            color="Destino",
            barmode="stack",
            text="t/mês",
            color_discrete_map={"Recuperado na Usina": "#16A34A", "Rejeito p/ Aterro": "#DC2626"},
        )
        fig_pur.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=300, legend_title="")
        st.plotly_chart(fig_pur, use_container_width=True)
        st.success(
            f"**Ganho a custo zero de frota/equipamentos:** +{pg['ganho_mensal_t']:.1f} t/mês "
            f"(**+{pg['ganho_anual_t']:.0f} t/ano**) recuperadas e **{pg['co2e_evitado_anual_t']:.1f} tCO₂e/ano** evitadas."
        )

    col_d1, col_d2 = st.columns([1.35, 1.0], gap="large")
    with col_d1:
        st.markdown("#### Desigualdade Territorial: Capacidade Instalada nos 8 Distritos Oficiais")
        dist_plot = distritos_df.sort_values("capacidade_total_litros", ascending=True)
        fig_dist = px.bar(
            dist_plot,
            x="capacidade_total_litros",
            y="distrito_oficial",
            color="classificacao_cobertura",
            orientation="h",
            text="capacidade_total_litros",
            hover_data=["populacao_ibge_2022", "capacidade_publica_litros", "utp_bacia_predominante"],
            color_discrete_map={
                "Deserto Total": "#DC2626",
                "Deserto Público (Apenas Restrito)": "#EA580C",
                "Subatendido Crítico": "#D97706",
                "Subatendido": "#0284C7",
                "Atendimento Relativo (Saturado)": "#15803D",
            },
        )
        fig_dist.update_layout(
            xaxis_title="Capacidade Total Instalada (Litros)",
            yaxis_title="",
            legend_title="Diagnóstico",
            margin=dict(l=10, r=10, t=10, b=10),
            height=360,
        )
        st.plotly_chart(fig_dist, use_container_width=True)
        st.caption(
            "⚠️ **2º Distrito - Riograndina** possui **0 L (Deserto Total)** e **4º Distrito - Amparo** "
            "possui apenas 1 PEV restrito em área rural (0 L públicos abertos)."
        )

    with col_d2:
        st.markdown("#### Distribuição por Bacia Hidrográfica (3 UTPs)")
        utp_df = get_utp_summary(pevs_hydrated)
        fig_utp = px.pie(
            utp_df,
            values="capacidade_total_litros",
            names="utp_bacia",
            hole=0.45,
            hover_data=["participacao_pct", "relevancia_ambiental"],
            color_discrete_sequence=["#15803D", "#0EA5E9", "#F59E0B"],
        )
        fig_utp.update_traces(textinfo="percent+label")
        fig_utp.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=320, showlegend=False)
        st.plotly_chart(fig_utp, use_container_width=True)
        st.caption("UTP Rio Macaé (9,64%) abriga a APA Macaé de Cima e nascentes estratégicas sob pressão turística.")

    col_log, col_grav = st.columns([1.3, 1.0], gap="large")
    with col_log:
        st.markdown("#### Logística Serrana: Distância Viária Estimada × Altitude até Córrego Dantas")
        fig_log = px.scatter(
            pevs_hydrated,
            x="dist_viaria_estimada_km",
            y="altitude_m",
            size="capacidade_total_litros",
            color="utp_bacia",
            hover_name="local_padronizado",
            hover_data=["bairro", "distrito_oficial", "tipo_estrutura", "desnivel_usina_m"],
            labels={
                "dist_viaria_estimada_km": "Distância viária estimada até a Usina (km, fator 1,38x)",
                "altitude_m": "Altitude estimada (m)",
                "utp_bacia": "Bacia (UTP)",
            },
            color_discrete_sequence=["#15803D", "#0284C7", "#D97706"],
        )
        fig_log.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=330)
        st.plotly_chart(fig_log, use_container_width=True)

    with col_grav:
        st.markdown("#### Gravimetria Recuperada na Seletiva Local (Quadro 5-8)")
        grav_df = pd.DataFrame(
            [{"Fração": k, "Participação (%)": v} for k, v in GRAVIMETRIA_RECUPERADA_SELETIVA.items()]
        )
        fig_grav = px.bar(
            grav_df,
            x="Fração",
            y="Participação (%)",
            text="Participação (%)",
            color="Fração",
            color_discrete_sequence=["#2563EB", "#16A34A", "#F59E0B", "#0D9488"],
        )
        fig_grav.update_layout(showlegend=False, margin=dict(l=10, r=10, t=10, b=10), height=330)
        st.plotly_chart(fig_grav, use_container_width=True)

    st.divider()
    st.markdown("#### 🗺️ Mapa da Contaminação (Telemetria de Dúvidas + Relatos de Campo)")
    col_mc1, col_mc2 = st.columns(2, gap="large")
    with col_mc1:
        tel_atual = load_doubt_telemetry()
        if not tel_atual.empty:
            top_duvidas = (
                tel_atual.groupby(["item", "veredito"], as_index=False)
                .size()
                .rename(columns={"size": "consultas"})
                .sort_values("consultas", ascending=False)
                .head(10)
            )
            fig_tel = px.bar(
                top_duvidas,
                x="consultas",
                y="item",
                color="veredito",
                orientation="h",
                color_discrete_map={
                    VEREDITO_PEV: "#16A34A",
                    VEREDITO_REJEITO: "#DC2626",
                    VEREDITO_LOG_REVERSA: "#D97706",
                },
            )
            fig_tel.update_layout(
                yaxis={"categoryorder": "total ascending"},
                xaxis_title="Consultas registradas",
                yaxis_title="",
                margin=dict(l=10, r=10, t=10, b=10),
                height=310,
            )
            st.plotly_chart(fig_tel, use_container_width=True)
        else:
            st.info("Ainda não há consultas registradas na telemetria de dúvidas.")

    with col_mc2:
        rel_atual = load_field_reports()
        st.markdown(f"**Últimos relatos de auditoria de campo** (TTL automático: {TTL_DIAS_RELATO} dias):")
        ativos_count = int(pevs_hydrated["relato_ativo"].sum())
        expirados_count = int(pevs_hydrated["ttl_expirado"].sum())
        st.caption(
            f"Pontos com status ativo (<={TTL_DIAS_RELATO}d): **{ativos_count}** | "
            f"Expirados retornados a *{STATUS_EXPIRADO_PADRAO}*: **{expirados_count}**"
        )
        if not rel_atual.empty:
            cols_show = ["timestamp_iso", "id_ponto", "bairro", "status_reportado", "contexto_sazonal", "fonte_relato"]
            st.dataframe(
                rel_atual.sort_values("timestamp_iso", ascending=False)[cols_show].head(10),
                use_container_width=True,
                hide_index=True,
            )

    st.divider()
    st.markdown("#### 🔍 Tabela Transparente das Divergências Auditadas no Relatório 07 FIPE (Março/2024)")
    div_df = get_fipe_audit_discrepancies()
    st.dataframe(div_df, use_container_width=True, hide_index=True)

    # Exportação CSV consolidada para o COMMAM e associações de bairro
    col_exp1, col_exp2 = st.columns(2)
    with col_exp1:
        st.download_button(
            "📥 Baixar Matriz de Divergências FIPE (CSV para COMMAM)",
            data=div_df.to_csv(index=False).encode("utf-8-sig"),
            file_name="auditoria_divergencias_fipe_nova_friburgo.csv",
            mime="text/csv",
            use_container_width=True,
        )
    with col_exp2:
        st.download_button(
            "📥 Baixar Diagnóstico Consolidado dos 8 Distritos (CSV)",
            data=distritos_df.to_csv(index=False).encode("utf-8-sig"),
            file_name="diagnostico_8_distritos_simirs_nova_friburgo.csv",
            mime="text/csv",
            use_container_width=True,
        )

# -----------------------------------------------------------------------------
# ABA 3 — SIMULADOR DE EXPANSÃO, CATADORES & ICMS ECOLÓGICO
# -----------------------------------------------------------------------------
with tab3:
    st.subheader("Simulador Integrado de Políticas Públicas: Expansão, Catadores & ICMS Ecológico RJ")
    st.caption(
        "Ajuste a pureza na triagem (educação anti-contaminação), a frequência de coleta e a instalação de novos "
        "Ecopontos de 2.500 L com bocais restritivos para projetar metas PMGIRS 2026, inclusão das **84 famílias de "
        "catadores do CadÚnico**, emissões evitadas e ganho no **ICMS Ecológico RJ (Lei 5.100/2007)**."
    )

    s1, s2, s3 = st.columns(3)
    with s1:
        pureza_slider = st.slider("Taxa de pureza na triagem (%)", min_value=60, max_value=90, value=80, step=5)
    with s2:
        freq_slider = st.slider("Frequência semanal de coleta", min_value=1, max_value=6, value=3, step=1)
    with s3:
        novos_eco_slider = st.slider(
            "Novos Ecopontos de 2.500 L (bocais restritivos)",
            min_value=0,
            max_value=30,
            value=8,
            step=1,
            help="O otimizador espacial recomenda prioritariamente 8 novos Ecopontos para eliminar desertos territoriais.",
        )

    sim = simulate_expansion(
        taxa_pureza=pureza_slider / 100.0,
        freq_semanal=freq_slider,
        novos_ecopontos_2500l=novos_eco_slider,
        cenario=CENARIO_EBMA,
    )

    r1, r2, r3, r4 = st.columns(4)
    r1.metric(
        "Recuperado Líquido Simulado",
        f"{sim['recuperado_liquido_t_mes']:.1f} t/mês",
        f"{sim['delta_recuperado_t_mes']:+.1f} t/mês vs. atual (12,0 t)",
    )
    r2.metric(
        "Cumprimento Meta 2026 (IMRS)",
        f"{sim['cumprimento_meta_2026_pct']:.1f}%",
        f"IMRS: {sim['imrs_pct']:.2f}% dos secos | IMHC: {sim['imhc_score']:.0f}/100",
    )
    r3.metric(
        "Catadores Formalizados (CadÚnico)",
        f"{sim['familias_cadunico_formalizadas']} / {CATADORES_CADUNICO['familias_cadastradas']} famílias",
        f"{sim['vagas_triagem_estimadas']:.0f} postos (~R$ {sim['massa_renda_anual_brl']/1000:.0f} mil/ano)",
    )
    r4.metric(
        "Clima & ICMS Ecológico RJ",
        f"{sim['co2e_total_anual_t']:.0f} tCO₂e/ano",
        f"+R$ {sim['ganho_icms_ecologico_anual_brl']:,.0f}/ano est. (IFCA {sim['nota_ifca_seletiva']:.2f})".replace(",", "."),
    )

    col_sim_chart, col_sim_map = st.columns([1.0, 1.25], gap="large")
    with col_sim_chart:
        st.markdown("#### Comparativo: Linha de Base Atual vs. Cenário Simulado")
        fig_sim = go.Figure(
            data=[
                go.Bar(
                    name="Recuperado Líquido (t/mês)",
                    x=["Atual (2x/sem, 60%, +0)", f"Simulado ({freq_slider}x/sem, {pureza_slider}%, +{novos_eco_slider})"],
                    y=[OPERACAO_REAL["recuperado_liquido_t_mes"], sim["recuperado_liquido_t_mes"]],
                    marker_color="#16A34A",
                ),
                go.Bar(
                    name="Rejeito Devolvido ao Aterro (t/mês)",
                    x=["Atual (2x/sem, 60%, +0)", f"Simulado ({freq_slider}x/sem, {pureza_slider}%, +{novos_eco_slider})"],
                    y=[OPERACAO_REAL["rejeito_devolvido_aterro_t_mes"], sim["rejeito_aterro_t_mes"]],
                    marker_color="#DC2626",
                ),
            ]
        )
        fig_sim.add_hline(
            y=OPERACAO_REAL["meta_liquida_pmgirs_2026_t_mes"],
            line_dash="dot",
            line_color="#1D4ED8",
            annotation_text="Meta Líquida PMGIRS 2026 (281,91 t/mês)",
        )
        fig_sim.update_layout(barmode="stack", height=360, margin=dict(l=10, r=10, t=20, b=10), legend_title="")
        st.plotly_chart(fig_sim, use_container_width=True)

        st.info(
            f"**Inclusão Social (Quadro 4-18 CadÚnico):** Das 84 famílias cadastradas (83 com renda até 1 S.M.), "
            f"o cenário atual de 12 t/mês sustenta apenas ~5 postos na esteira. Atingir a meta integral de 2026 "
            f"(281,91 t/mês) demanda **~{CATADORES_CADUNICO['triadores_meta_2026']} triadores**, viabilizando "
            f"100% da formalização das famílias cadastradas."
        )

    with col_sim_map:
        st.markdown("#### Mapa de Expansão Prioritária: 8 Novos Ecopontos (2.500 L) via Weighted K-Means")
        mapa_exp = build_expansion_map(pevs_hydrated, sugestoes_gdf)
        st_folium(mapa_exp, width=None, height=390, returned_objects=[])
        st.caption(
            f"🟣 Estrelas roxas: 8 novos Ecopontos recomendados pela IA (+20.000 L) | "
            f"🟢 Pontos públicos atuais | ⚪ Pontos restritos | "
            f"Silhouette Score do modelo espacial: **{sugestoes_gdf['silhouette_score_modelo'].iloc[0]:.3f}**"
        )

    st.markdown("#### Ranking Prioritário dos 8 Novos Ecopontos com Bocais Restritivos")
    cols_sug = [
        "prioridade_rank",
        "polo_prioritario",
        "distrito_oficial",
        "utp_bacia",
        "score_deficit",
        "dist_pev_publico_atual_km",
        "dist_viaria_usina_km",
        "justificativa",
    ]
    st.dataframe(sugestoes_gdf[cols_sug], use_container_width=True, hide_index=True)

# =============================================================================
# REGRA 2: NOTA FIXA DE METODOLOGIA E AUDITORIA (RODAPÉ TÉCNICO)
# =============================================================================
st.divider()
with st.expander("📚 Nota Técnica de Metodologia, Fontes Oficiais e Auditoria de Dados", expanded=False):
    st.markdown(
        f"""
        - **Fontes Oficiais Auditadas:**
          1. **Base Operacional EBMA Auditada em Campo:** 27 locais reais (`7 Ecopontos de 2.500 L` = `17.500 L` +
             `20 locais de PEVs de 1.000 L` = `24 equipamentos / 24.000 L` → **31 equipamentos / 41.500 L**, sendo
             **21 pontos públicos abertos com 35.500 L** e **6 pontos restritos com 6.000 L**).
          2. **PMGIRS Nova Friburgo — Relatório 07 FIPE (Março/2024):** Série histórica 2017–2021 (Quadro 4-9: média
             `{SERIE_HISTORICA_RSU_2017_2021['media_t_mes']:,.2f} t/mês`), gravimetria (Quadros 5-8 e 5-10),
             inclusão de catadores (Quadro 4-18 CadÚnico: 84 famílias) e metas 2026 (`281,91 t/mês` líquidas).
          3. **IBGE Censo Demográfico 2022:** `{DEMOGRAFIA['pop_ibge_2022']:,} hab` (Projeção PMGIRS 2026:
             `{DEMOGRAFIA['pop_pmgirs_2026']:,} hab`).
          4. **ICMS Ecológico RJ:** Lei Estadual nº 5.100/2007 (INEA/CEPERJ — Subíndice de Coleta Seletiva / IFCA) e
             indicadores contratuais **IMRS** e **IMHC**.
        - **Geoprocessamento e Parâmetros:** Distâncias métricas calculadas em **SIRGAS 2000 / UTM 23S (`EPSG:31983`)**
          até a Usina de Triagem de Córrego Dantas (`-22.266078, -42.564644`) com fator de tortuosidade serrana **1,38×**,
          densidade aparente de **0,06 kg/L (60 kg/m³)** e reprojectadas para **`EPSG:4326`** para visualização.
        - **Transparência sobre Divergências Encontradas:** As inconsistências documentadas no Relatório 07 FIPE
          (dupla contagem de RPU no Quadro 5-8, divergência 39,98% vs. 33,60% entre Quadros 5-8 e 5-10, omissão dos
          7 Ecopontos no Quadro 4-15, 8 endereços embaralhados e erro de ~309 m na longitude do PEV 12) estão
          expostas integralmente na Aba 2 e disponíveis para download em CSV.
        - **Data da última verificação:** `{DATA_ULTIMA_VERIFICACAO}` | **Validade temporal de relatos (TTL):** `{TTL_DIAS_RELATO} dias`.
        """.replace(",", ".")
    )
