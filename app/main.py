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
            f"<span><b>Situação (vale por {TTL_DIAS_RELATO} dias):</b> {status}</span><br>"
            f"<span><b>Distância até a Usina:</b> {row['dist_viaria_estimada_km']:.1f} km de estrada</span><br>"
            f"<a href='{row['url_google_maps']}' target='_blank' "
            f"style='display:inline-block;margin-top:6px;padding:4px 8px;background:#15803D;"
            f"color:#fff;text-decoration:none;border-radius:5px;'>Abrir caminho no Google Maps</a>"
            f"</div>"
        ).replace(",", ".")

        folium.Marker(
            location=[float(row["latitude"]), float(row["longitude"])],
            tooltip=f"{row['local_padronizado']} ({row['tipo_estrutura']}) — {status}",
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
            tooltip=f"Ponto atual: {row['local_padronizado']} ({row['tipo_estrutura']} — {row['acesso']})",
        ).add_to(m)

    for _, row in sug_df.iterrows():
        bacia_legivel = str(row["utp_bacia"]).replace("UTP ", "Bacia do ")
        popup_html = (
            f"<div style='min-width:230px;font-family:sans-serif;font-size:13px;'>"
            f"<b>#{int(row['prioridade_rank'])} • {row['polo_prioritario']}</b><br>"
            f"<span>{row['local_sugerido']}</span><br>"
            f"<span><b>Distrito:</b> {row['distrito_oficial']} | {bacia_legivel}</span><br>"
            f"<span><b>Estrutura:</b> {row['tipo_estrutura']}</span><br>"
            f"<span><b>Distância ao ponto público mais próximo:</b> {row['dist_pev_publico_atual_km']:.1f} km</span><br>"
            f"<span><b>Por que instalar aqui:</b> {row['justificativa']}</span>"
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
        <strong>Aviso Institucional (Transparência com o Cidadão):</strong>
        Este é um <strong>observatório independente de orientação cidadã, educação ambiental e controle social</strong>
        de Nova Friburgo, e <strong>NÃO é um canal oficial de atendimento ou chamada de caminhão da Prefeitura
        ou da empresa de coleta (EBMA)</strong>. Os relatos enviados aqui ajudam a mapear problemas e cobrar melhorias,
        mas não acionam coleta imediata.
    </div>
    """,
    unsafe_allow_html=True,
)

# Cabeçalho principal
st.markdown(
    """
    <div class="hero-box">
        <h1>♻️ Observatório de Reciclagem de Nova Friburgo</h1>
        <p>
            Guia prático para moradores e raio-x transparente da coleta seletiva • Hoje, <strong>4 de cada 10 sacolas
            que chegam à Usina de Triagem de Córrego Dantas se perdem por sujeira ou mistura (8 toneladas por mês)</strong>.
            Descubra onde descartar perto de você e como virar esse jogo nos 8 distritos da cidade.
        </p>
    </div>
    """,
    unsafe_allow_html=True,
)

# Indicador discreto de modo operacional e chave IA
api_ativa = bool(get_gemini_api_key())
modo_storage = "Banco Geográfico PostGIS" if is_postgis_enabled() else "Arquivos Locais Auditados (Modo Portátil)"
st.caption(
    f"Base de dados: **{modo_storage}** | "
    f"Tira-Dúvidas Inteligente: **50 itens locais instantâneos** + "
    f"{f'Análise por foto ativa ({st.session_state.gemini_calls_used}/{MAX_GEMINI_CALLS_SESSION} consultas na sessão)' if api_ativa else 'Modo local offline ativo'} | "
    f"Última verificação dos dados: **{DATA_ULTIMA_VERIFICACAO}**"
)

# =============================================================================
# 3 ABAS PRINCIPAIS
# =============================================================================
tab1, tab2, tab3 = st.tabs(
    [
        "📍 Guia do Cidadão: Onde Descartar e Tirar Dúvidas",
        "📊 Raio-X da Reciclagem",
        "🚀 Simulador: Novos Ecopontos, Renda e Verba para a Cidade",
    ]
)

# -----------------------------------------------------------------------------
# ABA 1 — GUIA DO CIDADÃO & VERIFICADOR ANTI-CONTAMINAÇÃO (MOBILE-FIRST)
# -----------------------------------------------------------------------------
with tab1:
    st.subheader("1. Onde entregar seus recicláveis em 10 segundos")
    st.caption(
        "Por padrão mostramos apenas os **21 pontos abertos ao público na rua (35.500 litros de capacidade)** — "
        "ocultando os 6 pontos fechados dentro de condomínios ou garagem para você não perder viagem."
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
            "Mostrar também os 6 pontos internos/restritos",
            value=False,
            help="Inclui contêineres que ficam dentro de condomínios fechados, propriedade rural ou garagem da empresa de coleta.",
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
    k1.metric(
        "Locais no mapa",
        f"{len(df_visivel)}",
        help="Quantidade de endereços de entrega de recicláveis que atendem ao filtro selecionado acima (fonte: levantamento auditado da operação local).",
    )
    k2.metric(
        "Ecopontos de Praça (2.500 L)",
        f"{int((df_visivel['tipo_estrutura'] == 'Ecoponto (2500L)').sum())}",
        help="Contêineres maiores (2.500 litros cada) instalados nas principais praças públicas de Nova Friburgo.",
    )
    k3.metric(
        "Pontos Verdes / PEVs (1.000 L)",
        f"{int((df_visivel['tipo_estrutura'] == 'PEV (1000L)').sum())}",
        help="Pontos de Entrega Voluntária menores (1.000 litros cada equipamento) espalhados pelos bairros.",
    )
    k4.metric(
        "Espaço total para recicláveis",
        f"{int(df_visivel['capacidade_total_litros'].sum()):,} L".replace(",", "."),
        help="Soma do volume em litros de todos os contêineres visíveis neste filtro antes de precisarem ser esvaziados pelo caminhão.",
    )

    col_map, col_list = st.columns([1.35, 1.0], gap="large")
    with col_map:
        st.caption(
            "Legenda: 🟢 Ecoponto Grande (2.500 L) / Limpo | 🔵 Ponto de Entrega (1.000 L) | 🟠 Com alguma mistura | "
            "🔴 Sujo com lixo comum ou cheio | 🏭 Usina de Triagem de Córrego Dantas"
        )
        mapa_cidadao = build_citizen_map(df_visivel)
        st_folium(mapa_cidadao, width=None, height=430, returned_objects=[])

    with col_list:
        st.markdown("**Pontos encontrados e botão de rota para o celular:**")
        if df_visivel.empty:
            st.info(
                "Nenhum ponto público encontrado para este filtro. Tente limpar a busca ou veja na terceira aba "
                "os 8 novos Ecopontos sugeridos para regiões hoje descobertas (como Riograndina)."
            )
        else:
            for _, pt in df_visivel.sort_values(["tipo_estrutura", "bairro"]).head(8).iterrows():
                is_eco = "Ecoponto" in str(pt["tipo_estrutura"])
                badge_tipo = "badge-eco" if is_eco else "badge-pev"
                badge_st = _status_badge_class(str(pt["status_atual"]))
                ttl_info = (
                    f"relato há {pt['dias_desde_relato']:.1f} dias (vale por 7 dias)"
                    if bool(pt["relato_ativo"]) and pd.notna(pt["dias_desde_relato"])
                    else "acompanha a coleta semanal — aguardando avaliação recente"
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
                    f"🗺️ Abrir caminho no Google Maps ({pt['local_padronizado']})",
                    str(pt["url_google_maps"]),
                    use_container_width=True,
                )
            if len(df_visivel) > 8:
                st.caption(f"Mostrando 8 de {len(df_visivel)} pontos. Escolha seu bairro acima para ver os mais próximos.")

    st.divider()

    # -------------------------------------------------------------------------
    # VERIFICADOR ANTI-CONTAMINAÇÃO ("FISCAL AMIGO")
    # -------------------------------------------------------------------------
    st.subheader('2. Tira-Dúvidas Rápido: "Isso pode ir para o ponto de reciclagem?"')
    st.caption(
        "Muitas vezes jogamos algo no contêiner achando que é reciclável, mas ele acaba estragando o material limpo "
        "dos vizinhos. Consulte abaixo entre os **50 itens que mais geram dúvida em Nova Friburgo** ou envie uma foto."
    )

    c_v1, c_v2 = st.columns([1.4, 1.0], gap="large")
    with c_v1:
        item_query = st.text_input(
            "Digite o item que você quer descartar:",
            placeholder="Ex.: caixa de pizza engordurada, vidro quebrado, isopor, retalho de tecido, nota fiscal...",
            key="fiscal_amigo_query",
        )
        bairro_duvida = st.selectbox(
            "Seu bairro (registro anônimo para mapear as maiores dúvidas da cidade):",
            ["Não informado"] + sorted(pevs_hydrated["bairro"].unique().tolist()) + ["Riograndina", "Duas Pedras", "Ponte da Saudade", "Amparo"],
            key="fiscal_amigo_bairro",
        )
        foto_item = st.file_uploader(
            "Ou envie uma foto do item (opcional — usa inteligência artificial se a chave estiver ativa):",
            type=["jpg", "jpeg", "png", "webp"],
            key="fiscal_amigo_foto",
        )
        btn_verificar = st.button("🔎 Consultar onde descartar este item", type="primary", use_container_width=True)

        with st.expander("📋 Ver a tabela completa dos 50 itens mais consultados na cidade"):
            st.dataframe(
                pd.DataFrame(LOCAL_WASTE_DB)[["item", "veredito", "risco_contaminacao"]].rename(
                    columns={
                        "item": "Item do dia a dia",
                        "veredito": "Para onde vai?",
                        "risco_contaminacao": "Risco de estragar outros recicláveis",
                    }
                ),
                use_container_width=True,
                hide_index=True,
            )

    with c_v2:
        if btn_verificar:
            if not item_query.strip() and foto_item is None:
                st.warning("Digite o nome de um item ou envie uma foto para receber a orientação.")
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
                    f"Risco de estragar a coleta ou ferir triadores: **{res['risco_contaminacao']}** | "
                    f"Respondido por: **{res['origem']}**"
                )
        else:
            st.info(
                "💡 **Teste agora com dúvidas campeãs:** *caixa de pizza engordurada*, *vidro quebrado*, "
                "*caixinha de leite (longa vida)*, *pote de margarina sujo*, *retalho de tecido* ou *cartela de remédio*."
            )

    st.divider()

    # -------------------------------------------------------------------------
    # AUDITORIA PARTICIPATIVA (27 PONTOS + LGPD + VALIDADE 7 DIAS) & CARTÃO QR CODE
    # -------------------------------------------------------------------------
    col_aud, col_qr = st.columns(2, gap="large")

    with col_aud:
        st.subheader("3. Avisar como está um ponto na rua (Fiscalização Cidadã)")
        st.markdown(
            """
            <div class="lgpd-box">
                <strong>Proteção de Privacidade (Lei Geral de Proteção de Dados):</strong> Ao enviar uma foto da rua,
                fotografe <strong>apenas o contêiner e os resíduos</strong>, sem mostrar rostos de pessoas nem placas
                de carros. A foto é lida apenas na memória e <strong>nunca fica gravada no sistema</strong>.
                Cada aviso vale por <strong>7 dias</strong> (acompanhando o ciclo semanal do caminhão).
            </div>
            """,
            unsafe_allow_html=True,
        )

        opcoes_27 = {
            f"{r['local_padronizado']} ({r['bairro']} — {r['tipo_estrutura']})": r["id_ponto"]
            for _, r in pevs_hydrated.sort_values("bairro").iterrows()
        }
        ponto_label = st.selectbox("Qual dos 27 pontos você está avaliando?", list(opcoes_27.keys()))
        ponto_id_sel = opcoes_27[ponto_label]
        ponto_row = pevs_hydrated[pevs_hydrated["id_ponto"] == ponto_id_sel].iloc[0]

        status_sel = st.radio(
            "Como está esse ponto hoje?",
            STATUS_AUDITORIA_OPCOES,
            horizontal=False,
        )
        evento_climatico = st.selectbox(
            "Como está o tempo ou movimento no bairro hoje?",
            [
                "Normal",
                "Chuva forte / Tempo úmido",
                "Feriado / Movimento de turistas",
                "Pós-fim de semana movimentado",
            ],
        )
        obs_relato = st.text_input(
            "Comentário rápido (opcional):",
            placeholder="Ex.: papelão molhado fora do contêiner, sacolas de lixo comum misturadas...",
        )
        foto_ponto = st.file_uploader(
            "Foto opcional do contêiner (sem rostos ou placas de veículos):",
            type=["jpg", "jpeg", "png", "webp"],
            key="auditoria_foto_ponto",
        )

        if st.button("📝 Enviar Avaliação do Ponto", use_container_width=True):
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
                f"Avaliação **{rec['id_relato']}** registrada para **{ponto_row['local_padronizado']}** "
                f"({rec['status_reportado']}). Este aviso ficará visível no mapa pelos próximos {TTL_DIAS_RELATO} dias."
            )

    with col_qr:
        st.subheader("4. Cartão Educativo com QR Code para WhatsApp e Condomínios")
        st.caption(
            "Baixe uma imagem pronta para postar no grupo da sua rua, condomínio ou escola. "
            "Ela traz o resumo do que pode ou não jogar e um código QR que abre a rota no celular."
        )
        opcoes_publicos = {
            f"{r['local_padronizado']} — {r['bairro']} ({r['tipo_estrutura']})": r["id_ponto"]
            for _, r in pevs_hydrated[pevs_hydrated["publico_aberto"]].sort_values("bairro").iterrows()
        }
        qr_label = st.selectbox("Escolha o ponto público para gerar o cartão:", list(opcoes_publicos.keys()))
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
        st.image(card_png, caption=f"Cartão educativo — {qr_row['local_padronizado']}", use_container_width=True)
        st.download_button(
            label="⬇️ Baixar Cartão em Imagem (PNG para WhatsApp / Impressão)",
            data=card_png,
            file_name=f"cartao_reciclagem_{qr_row['id_ponto'].lower()}.png",
            mime="image/png",
            use_container_width=True,
        )

# -----------------------------------------------------------------------------
# ABA 2 — RAIO-X DA RECICLAGEM (LINGUAGEM CIDADÃ ACESSÍVEL + RIGOR DOS DADOS)
# -----------------------------------------------------------------------------
with tab2:
    st.subheader("Raio-X da Reciclagem em Nova Friburgo: Onde Estamos e Para Onde Precisamos Ir")
    st.caption(
        "Todos os números abaixo vêm da operação real de coleta da cidade (auditada junto à empresa concessionária EBMA) "
        "cruzada com o diagnóstico oficial do Plano Municipal de Resíduos (elaborado pela fundação de pesquisas FIPE em 2024)."
    )

    cenario_sel = st.radio(
        "Escolha qual base de cálculo deseja visualizar:",
        [CENARIO_EBMA, CENARIO_FIPE],
        format_func=lambda x: (
            "Pesagem Real dos Caminhões na Cidade (Base Operacional EBMA — Recomendado)"
            if x == CENARIO_EBMA
            else "Estimativa Teórica do Plano Municipal (Projeção do Relatório FIPE 2024)"
        ),
        horizontal=True,
        key="cenario_diagnostico",
    )
    met = get_scenario_metrics(cenario_sel)

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric(
        "Lixo Total da Cidade / Mês",
        f"{met['rsu_total_t_mes']:,.1f} t".replace(",", "."),
        help="Peso total de todo o lixo (orgânico, reciclável e rejeito) gerado em Nova Friburgo por mês segundo a série histórica de pesagem da cidade (2017–2021).",
    )
    m2.metric(
        "Recicláveis que Poderiam Ser Salvos",
        f"{met['oferta_secos_t_mes']:,.1f} t/mês".replace(",", "."),
        help="Representa 33,6% de todo o lixo da cidade: plásticos, papéis, vidros e metais que hoje vão quase todos para o aterro sanitário.",
    )
    m3.metric(
        "Ocupação dos Contêineres Atuais",
        f"{met['saturacao_fisica_pct']:.2f}%",
        "20,0 de 21,56 t/mês possíveis",
        help="Mede o quão cheios ficam os 31 contêineres da cidade: eles aguentam no máximo 21,56 toneladas por mês (esvaziados 2x por semana) e já recebem 20 toneladas.",
    )
    m4.metric(
        "Reciclável Perdido por Sujeira",
        "8,0 t/mês",
        "96 t/ano (4 de cada 10 sacolas)",
        delta_color="inverse",
        help="De cada 20 toneladas coletadas nos pontos verdes por mês, 8 toneladas (40%) estão sujas de comida ou misturadas com lixo comum e acabam enterradas no aterro.",
    )
    m5.metric(
        "Meta de 2026 Alcançada Hoje",
        f"{met['cumprimento_meta_2026_pct']:.2f}%",
        "12,0 de 281,91 t/mês da meta",
        help="Compara as 12 toneladas realmente aproveitadas por mês na Usina de Córrego Dantas com a meta oficial de 281,91 toneladas/mês prometida pelo Plano Municipal para 2026.",
    )

    st.divider()

    col_g1, col_g2 = st.columns(2, gap="large")
    with col_g1:
        st.markdown("#### Quanto reciclamos hoje vs. o que a cidade precisa alcançar")
        funnel_raw = get_saturation_funnel(cenario_sel)
        etapas_simples = [
            "1. Tudo o que a cidade joga fora e poderia reciclar",
            "2. Meta oficial que Nova Friburgo precisa atingir em 2026",
            "3. Limite máximo que cabe nos contêineres instalados hoje",
            "4. O que os caminhões da coleta seletiva recolhem hoje",
            "5. O que realmente é reciclado (descontando o que chega sujo)",
        ]
        funnel_df = funnel_raw.copy()
        funnel_df["etapa_simples"] = etapas_simples
        fig_funnel = px.funnel(
            funnel_df,
            x="toneladas_mes",
            y="etapa_simples",
            hover_data=["detalhe"],
            labels={"toneladas_mes": "Toneladas por mês", "etapa_simples": ""},
            color_discrete_sequence=["#15803D"],
        )
        fig_funnel.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=350)
        st.plotly_chart(fig_funnel, use_container_width=True)
        st.info(
            "**O que isso significa na prática?** As casas e comércios de Nova Friburgo descartam mais de "
            "**2.300 toneladas por mês** de materiais recicláveis (plástico, papel, vidro e metal), mas toda a rede atual "
            "de contêineres só tem espaço físico para receber **21,5 toneladas por mês** — menos de 1% do total. "
            "Mesmo trabalhando quase na capacidade máxima (92,75% cheios), hoje a cidade só entrega **12 toneladas limpas por mês**, "
            "cumprindo apenas **4,26% da meta oficial de 2026**."
        )

    with col_g2:
        st.markdown("#### De cada 10 sacolas recicláveis, 4 se perdem por contaminação")
        pg = get_purity_gain_comparison(20.0, 0.60, 0.80)
        comp_df = pd.DataFrame(
            [
                {"Situação": "Hoje (6 limpas em cada 10)", "Resultado": "Salvo e Reciclado", "Toneladas por mês": pg["recuperado_atual_t_mes"]},
                {"Situação": "Hoje (6 limpas em cada 10)", "Resultado": "Perdido no Aterro por Sujeira", "Toneladas por mês": pg["rejeito_atual_t_mes"]},
                {"Situação": "Separando Melhor (8 limpas em cada 10)", "Resultado": "Salvo e Reciclado", "Toneladas por mês": pg["recuperado_alvo_t_mes"]},
                {"Situação": "Separando Melhor (8 limpas em cada 10)", "Resultado": "Perdido no Aterro por Sujeira", "Toneladas por mês": pg["rejeito_alvo_t_mes"]},
            ]
        )
        fig_pur = px.bar(
            comp_df,
            x="Situação",
            y="Toneladas por mês",
            color="Resultado",
            barmode="stack",
            text="Toneladas por mês",
            color_discrete_map={"Salvo e Reciclado": "#16A34A", "Perdido no Aterro por Sujeira": "#DC2626"},
        )
        fig_pur.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=350, legend_title="")
        st.plotly_chart(fig_pur, use_container_width=True)
        st.info(
            f"**O que isso significa na prática?** Hoje, **4 de cada 10 sacolas** depositadas nos pontos verdes têm "
            f"caixa de pizza engordurada, restos de comida ou lixo de banheiro, obrigando os 5 trabalhadores da Usina de "
            f"Córrego Dantas a jogar **8 toneladas por mês (96 toneladas por ano)** na vala do aterro. Se os moradores "
            f"usarem o tira-dúvidas e passarem de 6 para 8 sacolas limpas a cada 10, a cidade ganha **+{pg['ganho_mensal_t']:.0f} toneladas "
            f"recicladas todo mês (+{pg['ganho_anual_t']:.0f} toneladas por ano) a custo zero**, sem precisar comprar um único caminhão ou contêiner novo."
        )

    st.divider()
    st.markdown("#### Onde existem pontos de coleta — e quais bairros/distritos estão descobertos")

    col_d1, col_d2 = st.columns([1.35, 1.0], gap="large")
    with col_d1:
        dist_plot = distritos_df.sort_values("capacidade_total_litros", ascending=True).copy()
        mapa_rotulos_cobertura = {
            "Deserto Total": "Sem nenhum ponto (0 litros)",
            "Deserto Público (Apenas Restrito)": "Sem ponto aberto na rua (só interno)",
            "Subatendido Crítico": "Muito poucos pontos para a população",
            "Subatendido": "Cobertura abaixo do ideal",
            "Atendimento Relativo (Saturado)": "Concentra a maior parte dos pontos (mas já lotado)",
        }
        dist_plot["situacao_simples"] = dist_plot["classificacao_cobertura"].map(
            lambda c: mapa_rotulos_cobertura.get(c, c)
        )
        fig_dist = px.bar(
            dist_plot,
            x="capacidade_total_litros",
            y="distrito_oficial",
            color="situacao_simples",
            orientation="h",
            text="capacidade_total_litros",
            hover_data=["populacao_ibge_2022", "capacidade_publica_litros"],
            labels={
                "capacidade_total_litros": "Volume instalado em litros",
                "distrito_oficial": "Distrito",
                "populacao_ibge_2022": "População (Censo IBGE 2022)",
                "capacidade_publica_litros": "Litros abertos na rua",
            },
            color_discrete_map={
                "Sem nenhum ponto (0 litros)": "#DC2626",
                "Sem ponto aberto na rua (só interno)": "#EA580C",
                "Muito poucos pontos para a população": "#D97706",
                "Cobertura abaixo do ideal": "#0284C7",
                "Concentra a maior parte dos pontos (mas já lotado)": "#15803D",
            },
        )
        fig_dist.update_layout(
            xaxis_title="Capacidade instalada nos contêineres (Litros)",
            yaxis_title="",
            legend_title="Situação do Distrito",
            margin=dict(l=10, r=10, t=10, b=10),
            height=360,
        )
        st.plotly_chart(fig_dist, use_container_width=True)
        st.info(
            "**O que isso significa na prática?** Mais de 72% do espaço de coleta seletiva (30.000 litros) está concentrado "
            "no **1º Distrito (Sede)**, enquanto os quase 13 mil moradores do **2º Distrito (Riograndina) não têm nenhum "
            "contêiner para reciclar (0 litros)**. Além disso, no **4º Distrito (Amparo)** existe apenas 1 ponto dentro "
            "de área rural fechada, deixando o centro do distrito sem nenhuma opção aberta na rua."
        )

    with col_d2:
        utp_df = get_utp_summary(pevs_hydrated).copy()
        nomes_bacias = {
            "UTP Rio Bengalas": "Bacia do Rio Bengalas (Centro, Olaria, Conselheiro, Mury e Amparo)",
            "UTP Rio Macaé": "Bacia do Rio Macaé (Lumiar e São Pedro da Serra — Nascentes)",
            "UTP Rio Grande": "Bacia do Rio Grande (Campo do Coelho, Córrego Dantas e Riograndina)",
        }
        utp_df["bacia_legivel"] = utp_df["utp_bacia"].map(lambda x: nomes_bacias.get(x, x))
        fig_utp = px.pie(
            utp_df,
            values="capacidade_total_litros",
            names="bacia_legivel",
            hole=0.45,
            hover_data=["participacao_pct", "relevancia_ambiental"],
            color_discrete_sequence=["#15803D", "#0EA5E9", "#F59E0B"],
        )
        fig_utp.update_traces(textinfo="percent")
        fig_utp.update_layout(
            margin=dict(l=10, r=10, t=10, b=10),
            height=360,
            legend=dict(orientation="h", yanchor="bottom", y=-0.35, xanchor="center", x=0.5),
        )
        st.plotly_chart(fig_utp, use_container_width=True)
        st.info(
            "**O que isso significa na prática?** Quase 86% dos contêineres ficam ao longo da bacia urbana do **Rio Bengalas**. "
            "Já a região das águas que formam o **Rio Macaé (Lumiar e São Pedro da Serra)** conta com menos de 10% da estrutura "
            "(apenas 2 pontos): manter esses pontos limpos e instalar novos Ecopontos é essencial para a **proteção dos rios e "
            "nascentes em Lumiar e São Pedro da Serra**, especialmente nos feriados quando o turismo multiplica o volume de garrafas e latas."
        )

    st.divider()
    col_log, col_grav = st.columns([1.3, 1.0], gap="large")
    with col_log:
        st.markdown("#### Qual a distância de cada ponto pelas estradas da serra até a Usina")
        pevs_log_plot = pevs_hydrated.copy()
        pevs_log_plot["regiao_rio"] = pevs_log_plot["utp_bacia"].map(
            {
                "UTP Rio Bengalas": "Bacia do Rio Bengalas (Área Urbana/Sul)",
                "UTP Rio Macaé": "Bacia do Rio Macaé (Lumiar / São Pedro)",
                "UTP Rio Grande": "Bacia do Rio Grande (Campo do Coelho / Norte)",
            }
        )
        fig_log = px.scatter(
            pevs_log_plot,
            x="dist_viaria_estimada_km",
            y="altitude_m",
            size="capacidade_total_litros",
            color="regiao_rio",
            hover_name="local_padronizado",
            hover_data=["bairro", "distrito_oficial", "tipo_estrutura"],
            labels={
                "dist_viaria_estimada_km": "Distância estimada de estrada até a Usina de Córrego Dantas (km)",
                "altitude_m": "Altitude do bairro em relação ao mar (metros)",
                "regiao_rio": "Região dos Rios",
            },
            color_discrete_sequence=["#15803D", "#0284C7", "#D97706"],
        )
        fig_log.update_layout(
            margin=dict(l=10, r=10, t=10, b=10),
            height=330,
            legend=dict(orientation="h", yanchor="bottom", y=-0.38, xanchor="center", x=0.5),
        )
        st.plotly_chart(fig_log, use_container_width=True)
        st.info(
            "**O que isso significa na prática?** Por causa do relevo montanhoso de Nova Friburgo, o caminhão da coleta "
            "percorre cerca de **38% a mais de curvas e ladeiras** do que a distância em linha reta até a Usina de Córrego Dantas. "
            "Quando moradores de regiões distantes (como Lumiar, a mais de 35 km de estrada) jogam lixo comum no ponto verde, "
            "o caminhão gasta óleo diesel subindo a serra para transportar lixo que vai direto para o aterro."
        )

    with col_grav:
        st.markdown("#### De cada 100 kg salvos na Usina hoje, o que mais reciclamos?")
        grav_df = pd.DataFrame(
            [{"Material": k, "Porcentagem (%)": v} for k, v in GRAVIMETRIA_RECUPERADA_SELETIVA.items()]
        )
        fig_grav = px.bar(
            grav_df,
            x="Material",
            y="Porcentagem (%)",
            text="Porcentagem (%)",
            color="Material",
            color_discrete_sequence=["#2563EB", "#16A34A", "#F59E0B", "#0D9488"],
        )
        fig_grav.update_layout(showlegend=False, margin=dict(l=10, r=10, t=10, b=10), height=330)
        st.plotly_chart(fig_grav, use_container_width=True)
        st.info(
            "**O que isso significa na prática?** Quase tudo o que é salvo hoje na esteira de Córrego Dantas é **plástico (64,3%)** "
            "e **papel/papelão (32,1%)**. O **vidro representa menos de 1% (0,9%)** porque muitas pessoas jogam cacos de vidro "
            "soltos nos contêineres: além do risco grave de cortar as mãos dos 5 trabalhadores da triagem, o vidro quebrado se "
            "espalha no fundo do caminhão e não consegue ser separado na esteira."
        )

    st.divider()
    st.markdown("#### O que mais gera dúvida nos moradores e como estão os pontos na rua")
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
                labels={"consultas": "Quantidade de consultas", "item": "", "veredito": "Orientação"},
                color_discrete_map={
                    VEREDITO_PEV: "#16A34A",
                    VEREDITO_REJEITO: "#DC2626",
                    VEREDITO_LOG_REVERSA: "#D97706",
                },
            )
            fig_tel.update_layout(
                yaxis={"categoryorder": "total ascending"},
                xaxis_title="Consultas feitas pelos moradores",
                yaxis_title="",
                margin=dict(l=10, r=10, t=10, b=10),
                height=310,
                legend_title="",
            )
            st.plotly_chart(fig_tel, use_container_width=True)
        else:
            st.info("Ainda não há consultas registradas no tira-dúvidas.")

        st.info(
            "**O que isso significa na prática?** Os itens que mais deixam os moradores em dúvida (como caixa de pizza "
            "engordurada, vidro quebrado e pote sujo) são justamente os responsáveis por estragar **4 de cada 10 sacolas** "
            "da coleta seletiva. Esse ranking mostra onde a cidade precisa focar campanhas educativas em escolas e bairros."
        )

    with col_mc2:
        rel_atual = load_field_reports()
        st.markdown(f"**Últimas avaliações dos pontos feitas pela comunidade** (cada relato vale por {TTL_DIAS_RELATO} dias):")
        ativos_count = int(pevs_hydrated["relato_ativo"].sum())
        expirados_count = int(pevs_hydrated["ttl_expirado"].sum())
        st.caption(
            f"Pontos avaliados nos últimos {TTL_DIAS_RELATO} dias: **{ativos_count}** | "
            f"Avaliações antigas (> {TTL_DIAS_RELATO} dias) que voltaram para *{STATUS_EXPIRADO_PADRAO}*: **{expirados_count}**"
        )
        if not rel_atual.empty:
            cols_show = ["timestamp_iso", "local_padronizado", "bairro", "status_reportado", "contexto_sazonal"]
            st.dataframe(
                rel_atual.sort_values("timestamp_iso", ascending=False)[cols_show]
                .head(10)
                .rename(
                    columns={
                        "timestamp_iso": "Data/Hora",
                        "local_padronizado": "Local",
                        "bairro": "Bairro",
                        "status_reportado": "Situação Encontrada",
                        "contexto_sazonal": "Clima / Movimento",
                    }
                ),
                use_container_width=True,
                hide_index=True,
            )
        st.info(
            "**O que isso significa na prática?** Como o caminhão da coleta seletiva passa semanalmente, qualquer relato "
            "de contêiner cheio ou sujo perde a validade automaticamente após **7 dias** e volta para *Aguardando verificação*, "
            "garantindo que o mapa mostre sempre a situação real da semana."
        )

    st.divider()

    # Camada de profundidade sob demanda (Item 3 do pedido)
    with st.expander("🔍 Para técnicos e gestores: metodologia e auditoria dos dados", expanded=False):
        st.markdown(
            "Abaixo estão documentadas as divergências identificadas entre os dados operacionais reais medidos em campo "
            "(base da concessionária **EBMA**) e as tabelas do **Relatório 07 do Plano Municipal de Gestão Integrada de "
            "Resíduos Sólidos (FIPE, Março/2024)**, além das planilhas completas para download por conselheiros municipais "
            "e associações de moradores."
        )
        div_df = get_fipe_audit_discrepancies()
        st.dataframe(div_df, use_container_width=True, hide_index=True)

        col_exp1, col_exp2 = st.columns(2)
        with col_exp1:
            st.download_button(
                "📥 Baixar Auditoria Técnica EBMA vs. FIPE (Planilha CSV)",
                data=div_df.to_csv(index=False).encode("utf-8-sig"),
                file_name="auditoria_divergencias_fipe_nova_friburgo.csv",
                mime="text/csv",
                use_container_width=True,
            )
        with col_exp2:
            st.download_button(
                "📥 Baixar Diagnóstico Completo dos 8 Distritos (Planilha CSV)",
                data=distritos_df.to_csv(index=False).encode("utf-8-sig"),
                file_name="diagnostico_8_distritos_simirs_nova_friburgo.csv",
                mime="text/csv",
                use_container_width=True,
            )

# -----------------------------------------------------------------------------
# ABA 3 — SIMULADOR: NOVOS ECOPONTOS, RENDA PARA CATADORES E VERBA PARA A CIDADE
# -----------------------------------------------------------------------------
with tab3:
    st.subheader("Simulador: como mais Ecopontos geram renda para catadores e verba para a cidade")
    st.caption(
        "Mova os controles abaixo para testar o que acontece em Nova Friburgo se os moradores separarem melhor o lixo "
        "em casa, se o caminhão passar mais vezes na semana e se instalarmos novos Ecopontos nos bairros descobertos."
    )

    s1, s2, s3 = st.columns(3)
    with s1:
        pureza_slider = st.slider(
            "De cada 100 kg jogados nos pontos, quantos kg chegam limpos? (%)",
            min_value=60,
            max_value=90,
            value=80,
            step=5,
            help="Hoje apenas 60% (60 kg em cada 100 kg) chegam limpos à Usina de Córrego Dantas; os outros 40% se perdem por sujeira.",
        )
    with s2:
        freq_slider = st.slider(
            "Quantas vezes por semana o caminhão esvazia os pontos?",
            min_value=1,
            max_value=6,
            value=3,
            step=1,
            help="Hoje a coleta seletiva esvazia os contêineres em média 2 vezes por semana.",
        )
    with s3:
        novos_eco_slider = st.slider(
            "Quantos novos Ecopontos (2.500 L) instalar na cidade?",
            min_value=0,
            max_value=30,
            value=8,
            step=1,
            help="A inteligência artificial do projeto recomenda instalar pelo menos 8 novos Ecopontos grandes (2.500 litros cada) para cobrir Riograndina, Amparo e bairros populosos sem cobertura.",
        )

    sim = simulate_expansion(
        taxa_pureza=pureza_slider / 100.0,
        freq_semanal=freq_slider,
        novos_ecopontos_2500l=novos_eco_slider,
        cenario=CENARIO_EBMA,
    )

    # Frase-resumo clara e direta (Item 4 do pedido)
    st.success(
        f"🎯 **Resultado em linguagem direta:** Com esse cenário, a cidade passa a atender "
        f"**{sim['cumprimento_meta_2026_pct']:.1f}% da meta oficial de 2026** (reciclando "
        f"**{sim['recuperado_liquido_t_mes']:.1f} toneladas limpas por mês**) e pode gerar trabalho formal para "
        f"**{sim['familias_cadunico_formalizadas']} das {CATADORES_CADUNICO['familias_cadastradas']} famílias de catadores** "
        f"cadastradas no município, além de atrair cerca de **R$ {sim['ganho_icms_ecologico_anual_brl']:,.0f} por ano** "
        f"em verba extra do Estado via ICMS Ecológico.".replace(",", ".")
    )

    r1, r2, r3, r4 = st.columns(4)
    r1.metric(
        "Material Limpo Reciclado / Mês",
        f"{sim['recuperado_liquido_t_mes']:.1f} t/mês",
        f"{sim['delta_recuperado_t_mes']:+.1f} t/mês frente às 12,0 t de hoje",
        help="Quantidade de plástico, papel, vidro e metal efetivamente salva na Usina de Córrego Dantas por mês neste cenário simulado.",
    )
    r2.metric(
        "Meta Oficial de 2026 Atingida",
        f"{sim['cumprimento_meta_2026_pct']:.1f}%",
        f"Qualidade dos pontos: {sim['imhc_score']:.0f}/100",
        help="Mostra quanto da meta de 281,91 toneladas/mês do Plano Municipal para 2026 seria cumprida e a nota de conservação dos contêineres.",
    )
    r3.metric(
        "Famílias de Catadores com Renda",
        f"{sim['familias_cadunico_formalizadas']} de {CATADORES_CADUNICO['familias_cadastradas']} famílias",
        f"{sim['vagas_triagem_estimadas']:.0f} vagas (~R$ {sim['massa_renda_anual_brl']/1000:.0f} mil/ano em renda)",
        help="Quantidade de famílias de catadores inscritas no Cadastro Único de Nova Friburgo (84 famílias, sendo 83 com renda de até 1 salário mínimo) que poderiam ser formalizadas na triagem.",
    )
    r4.metric(
        "Verba Extra do Estado (ICMS Ecológico)",
        f"+R$ {sim['ganho_icms_ecologico_anual_brl']:,.0f}/ano".replace(",", "."),
        f"{sim['co2e_total_anual_t']:.0f} t de poluição evitada/ano",
        help="Estimativa de repasse financeiro extra do Governo do Estado do Rio de Janeiro (Lei do ICMS Ecológico) para a prefeitura investir em saneamento e meio ambiente, mais toneladas de gases do efeito estufa evitadas.",
    )

    col_sim_chart, col_sim_map = st.columns([1.0, 1.25], gap="large")
    with col_sim_chart:
        st.markdown("#### Quanto reciclamos hoje vs. quanto reciclaríamos neste cenário")
        fig_sim = go.Figure(
            data=[
                go.Bar(
                    name="Salvo e Reciclado (toneladas/mês)",
                    x=[
                        "Hoje (2x/sem, 60% limpo, +0 pontos)",
                        f"Simulado ({freq_slider}x/sem, {pureza_slider}% limpo, +{novos_eco_slider} Ecopontos)",
                    ],
                    y=[OPERACAO_REAL["recuperado_liquido_t_mes"], sim["recuperado_liquido_t_mes"]],
                    marker_color="#16A34A",
                ),
                go.Bar(
                    name="Perdido no Aterro por Sujeira (toneladas/mês)",
                    x=[
                        "Hoje (2x/sem, 60% limpo, +0 pontos)",
                        f"Simulado ({freq_slider}x/sem, {pureza_slider}% limpo, +{novos_eco_slider} Ecopontos)",
                    ],
                    y=[OPERACAO_REAL["rejeito_devolvido_aterro_t_mes"], sim["rejeito_aterro_t_mes"]],
                    marker_color="#DC2626",
                ),
            ]
        )
        fig_sim.add_hline(
            y=OPERACAO_REAL["meta_liquida_pmgirs_2026_t_mes"],
            line_dash="dot",
            line_color="#1D4ED8",
            annotation_text="Meta de Nova Friburgo para 2026 (281,9 toneladas/mês)",
        )
        fig_sim.update_layout(barmode="stack", height=360, margin=dict(l=10, r=10, t=20, b=10), legend_title="")
        st.plotly_chart(fig_sim, use_container_width=True)

        st.info(
            f"**O que isso significa na prática?** Hoje a Usina de Córrego Dantas opera com apenas **5 trabalhadores** "
            f"porque recebe pouco material limpo (12 toneladas/mês). Ao instalar novos Ecopontos, aumentar as viagens do "
            f"caminhão e reduzir as **4 de cada 10 sacolas perdidas por contaminação**, o volume limpo cresce para sustentar "
            f"o trabalho formal das **84 famílias de catadores da cidade** e ainda traz **verba extra do Estado via ICMS Ecológico**."
        )

    with col_sim_map:
        st.markdown("#### Onde instalar os 8 primeiros novos Ecopontos (2.500 L) nos bairros descobertos")
        mapa_exp = build_expansion_map(pevs_hydrated, sugestoes_gdf)
        st_folium(mapa_exp, width=None, height=390, returned_objects=[])
        st.info(
            "**O que isso significa na prática?** As **estrelas roxas** no mapa mostram os 8 locais calculados por "
            "inteligência artificial para acabar com a falta de coleta em **Riograndina (hoje com 0 litros)**, **Amparo**, "
            "**Conselheiro Paulino Norte**, **Olaria Sul**, **Duas Pedras / São Geraldo**, **Ponte da Saudade / Varginha**, "
            "**Campo do Coelho** e no corredor turístico **Mury / Lumiar** (ajudando na proteção dos rios e nascentes em "
            "Lumiar e São Pedro da Serra)."
        )

    st.markdown("#### Lista dos 8 Novos Ecopontos Recomendados (com aberturas que evitam sacos de lixo comum)")
    cols_sug = [
        "prioridade_rank",
        "polo_prioritario",
        "distrito_oficial",
        "dist_pev_publico_atual_km",
        "dist_viaria_usina_km",
        "justificativa",
    ]
    st.dataframe(
        sugestoes_gdf[cols_sug].rename(
            columns={
                "prioridade_rank": "Ordem de Prioridade",
                "polo_prioritario": "Bairro / Região Recomendada",
                "distrito_oficial": "Distrito",
                "dist_pev_publico_atual_km": "Distância até o ponto público mais próximo (km)",
                "dist_viaria_usina_km": "Distância de estrada até a Usina (km)",
                "justificativa": "Por que este local é prioritário?",
            }
        ),
        use_container_width=True,
        hide_index=True,
    )

# =============================================================================
# RODAPÉ: GLOSSÁRIO DE SIGLAS PARA O CIDADÃO + NOTA TÉCNICA DE METODOLOGIA
# =============================================================================
st.divider()
with st.expander("📖 Entenda as siglas (PEV, Ecoponto, FIPE, ICMS Ecológico)", expanded=False):
    st.markdown(
        """
        - **PEV (Ponto de Entrega Voluntária):** Contêiner verde menor (capacidade de 1.000 litros) instalado nas ruas para moradores depositarem recicláveis secos.
        - **Ecoponto:** Contêiner maior (capacidade de 2.500 litros) instalado nas principais praças públicas de Nova Friburgo para receber plástico, papel, metal e vidro inteiro.
        - **EBMA (Empresa Brasileira de Meio Ambiente):** Empresa concessionária responsável pela coleta de lixo e pela operação da Usina de Triagem de Córrego Dantas em Nova Friburgo.
        - **FIPE (Fundação Instituto de Pesquisas Econômicas):** Instituição contratada para elaborar os relatórios técnicos do Plano Municipal de Resíduos de Nova Friburgo (Março/2024).
        - **ICMS Ecológico:** Lei do Estado do Rio de Janeiro (Lei nº 5.100/2007) que repassa uma fatia maior dos impostos estaduais para prefeituras que cuidam das matas, rios e coleta seletiva.
        - **PMGIRS (Plano Municipal de Gestão Integrada de Resíduos Sólidos):** Plano oficial da cidade que define as metas de reciclagem e redução de lixo no aterro até 2026 e nos anos seguintes.
        - **SIMIRS (Sistema Municipal de Informações de Resíduos Sólidos):** Painel público previsto em lei para mostrar com transparência os dados de coleta e reciclagem do município (do qual este site é um protótipo independente).
        - **CadÚnico (Cadastro Único para Programas Sociais):** Registro oficial onde estão identificadas as 84 famílias de catadores de materiais recicláveis de Nova Friburgo.
        - **COMMAM (Conselho Municipal de Meio Ambiente):** Conselho formado por representantes da sociedade civil e do poder público que fiscaliza e debate as políticas ambientais de Nova Friburgo.
        - **APA de Macaé de Cima (Área de Proteção Ambiental):** Região de mata atlântica e nascentes em Lumiar e São Pedro da Serra protegida por lei ambiental.
        - **LGPD (Lei Geral de Proteção de Dados):** Lei brasileira que protege a privacidade dos cidadãos (por isso nosso sistema não guarda fotos com rostos de pessoas ou placas de veículos).
        """
    )

with st.expander("📚 Fontes Oficiais e Parâmetros de Engenharia (Resumo Técnico)", expanded=False):
    st.markdown(
        f"""
        - **Inventário Auditado de Campo (Base EBMA):** 27 locais (`7 Ecopontos de 2.500 L` = `17.500 L` +
          `20 locais de PEVs de 1.000 L` = `24 equipamentos / 24.000 L` → **31 equipamentos / 41.500 L**, sendo
          **21 pontos públicos abertos com 35.500 L** e **6 pontos restritos com 6.000 L**).
        - **Série Histórica e Metas (Relatório 07 FIPE, Março/2024 & Censo IBGE 2022):** População de `{DEMOGRAFIA['pop_ibge_2022']:,} hab`
          (projeção 2026: `{DEMOGRAFIA['pop_pmgirs_2026']:,} hab`), média histórica de `{SERIE_HISTORICA_RSU_2017_2021['media_t_mes']:,.2f} t/mês`
          e meta líquida de triagem para 2026 de `281,91 t/mês`.
        - **Cálculos Geoespaciais:** Distâncias calculadas na projeção métrica oficial **SIRGAS 2000 / UTM 23S (`EPSG:31983`)**
          até a Usina de Triagem de Córrego Dantas (`-22.266078, -42.564644`) com fator de tortuosidade viária serrana de **1,38×**
          e densidade aparente de **0,06 kg/L**.
        - **Data da última verificação:** `{DATA_ULTIMA_VERIFICACAO}` | **Janela de validade das avaliações de rua:** `{TTL_DIAS_RELATO} dias`.
        """.replace(",", ".")
    )
