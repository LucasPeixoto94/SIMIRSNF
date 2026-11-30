"""Backend REST FastAPI do Recicla Friburgo / SIMIRS-NF.

Reaproveita 100% dos módulos de engenharia ambiental, geoprocessamento, IA e geração de
cartão PNG existentes em `src/` no modo portátil File-First, integrando a base unificada
de 53 pontos/iniciativas de Nova Friburgo (EBMA + Reciclotron/UFF + SustentARP + Reciclus +
Farmácias + Organokits + Cooperativas/Empresas).
"""

from __future__ import annotations

import json
import math
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import geopandas as gpd
import numpy as np
import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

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
    normalize_text,
)
from src.config import (
    DATA_PROCESSED_DIR,
    DATA_ULTIMA_VERIFICACAO,
    DIAGNOSTICO_DISTRITOS_PARQUET,
    ENRICHED_PEVS_GEOJSON,
    MAX_GEMINI_CALLS_SESSION,
    RELATOS_CAMPO_CSV,
    STATUS_AUDITORIA_OPCOES,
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
    ICMS_ECOLOGICO_REF,
    OPERACAO_REAL,
    SERIE_HISTORICA_RSU_2017_2021,
    get_fipe_audit_discrepancies,
    get_purity_gain_comparison,
    get_saturation_funnel,
    get_scenario_metrics,
    get_utp_summary,
    simulate_expansion,
)
from src.etl.build_unified_points import (
    DIRETORIO_INICIATIVAS_JSON,
    PONTOS_UNIFICADOS_GEOJSON,
    build_unified_dataset,
)
from src.etl.enrich_pevs import run_etl
from src.utils.edu_card import generate_educational_card_png

WEB_DIR = Path(__file__).resolve().parent
STATIC_DIR = WEB_DIR / "static"

DEMANDA_CIDADA_CSV = DATA_PROCESSED_DIR / "demanda_cidada.csv"
SUGESTOES_COMUNIDADE_CSV = DATA_PROCESSED_DIR / "sugestoes_comunidade.csv"

DEMANDA_COLUMNS = [
    "timestamp",
    "item_consultado",
    "categoria_detectada",
    "bairro",
    "encontrou_ponto_no_bairro",
]
SUGESTOES_COMUNIDADE_COLUMNS = [
    "id_sugestao",
    "timestamp",
    "nome_local",
    "endereco",
    "bairro",
    "residuos",
    "observacao",
    "status",
]

app = FastAPI(
    title="Recicla Friburgo · SIMIRS-NF",
    description="API REST File-First para descarte consciente, mapa unificado e transparência de dados em Nova Friburgo.",
    version="3.0.0",
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

_SESSION_GEMINI_CALLS: dict[str, int] = {}

# Decomposição peça por peça para embalagens compostas (inspirada na experiência cidadã Scrapp)
COMPONENT_BREAKDOWN: dict[str, list[dict[str, str]]] = {
    "caixa de pizza": [
        {"parte": "Tampa limpa e sem gordura", "destino": "Ecoponto / PEV", "tipo": "recycle"},
        {"parte": "Base engordurada com queijo ou óleo", "destino": "Lixo Comum", "tipo": "trash"},
    ],
    "blister": [
        {"parte": "Caixinha de papelão e bula", "destino": "Ecoponto / PEV", "tipo": "recycle"},
        {"parte": "Cartela vazia (alumínio + plástico)", "destino": "Lixo Comum", "tipo": "trash"},
        {"parte": "Comprimidos vencidos ou sobras", "destino": "Farmácias Parceiras", "tipo": "special"},
    ],
    "medicamento": [
        {"parte": "Caixinha de papelão e bula", "destino": "Ecoponto / PEV", "tipo": "recycle"},
        {"parte": "Remédio vencido, frasco ou cartela", "destino": "Farmácias Parceiras", "tipo": "special"},
    ],
    "longa vida": [
        {"parte": "Caixinha escorrida e achatada", "destino": "Ecoponto / PEV", "tipo": "recycle"},
        {"parte": "Tampinha plástica fechada na embalagem", "destino": "Ecoponto / PEV", "tipo": "recycle"},
        {"parte": "Restos de leite ou suco", "destino": "Escorrer antes na pia", "tipo": "trash"},
    ],
    "pote de margarina": [
        {"parte": "Pote e tampa sem restos de gordura", "destino": "Ecoponto / PEV", "tipo": "recycle"},
        {"parte": "Guardanapo usado para limpar o excesso", "destino": "Lixo Comum", "tipo": "trash"},
    ],
    "garrafa ou pote de vidro": [
        {"parte": "Garrafa ou pote inteiro e escorrido", "destino": "SustentARP / Ecoponto", "tipo": "special"},
        {"parte": "Tampa metálica ou plástica", "destino": "Ecoponto / PEV", "tipo": "recycle"},
    ],
    "vidro quebrado": [
        {"parte": "Cacos embrulhados em caixa ou garrafa PET lacrada", "destino": "Lixo Comum (identificar 'VIDRO')", "tipo": "trash"},
        {"parte": "Tampa intacta separada", "destino": "Ecoponto / PEV", "tipo": "recycle"},
    ],
    "lata de aco": [
        {"parte": "Lata enxaguada com tampa dobrada para dentro", "destino": "Ecoponto / PEV", "tipo": "recycle"},
        {"parte": "Restos de molho ou alimento", "destino": "Lixo Comum", "tipo": "trash"},
    ],
    "capsula de cafe": [
        {"parte": "Borra de café úmida", "destino": "Lixo Comum ou Composteira", "tipo": "trash"},
        {"parte": "Cápsula vazia", "destino": "SustentARP / Logística Reversa", "tipo": "special"},
    ],
    "garrafa pet": [
        {"parte": "Garrafa vazia e amassada", "destino": "Ecoponto / PEV", "tipo": "recycle"},
        {"parte": "Tampinha rosqueada", "destino": "Ecoponto / PEV", "tipo": "recycle"},
    ],
    "oleo de cozinha": [
        {"parte": "Óleo frio dentro de garrafa PET bem fechada", "destino": "SustentARP / Coleta de Óleo", "tipo": "special"},
        {"parte": "Nunca jogar na pia ou solto no PEV", "destino": "Evita poluir 25 mil litros de água", "tipo": "trash"},
    ],
}


def _get_component_breakdown(query_text: str, item_name: str) -> list[dict[str, str]]:
    """Retorna decomposição peça por peça quando o item for embalagem composta."""
    norm = normalize_text(f"{query_text} {item_name}")
    for key, parts in COMPONENT_BREAKDOWN.items():
        if key in norm:
            return parts
    if "remedio" in norm:
        return COMPONENT_BREAKDOWN["medicamento"]
    if "tetra pak" in norm or "caixa de leite" in norm or "caixinha de leite" in norm:
        return COMPONENT_BREAKDOWN["longa vida"]
    if "vidro" in norm and "quebrad" not in norm and "espelho" not in norm and "pirex" not in norm:
        return COMPONENT_BREAKDOWN["garrafa ou pote de vidro"]
    return []


# =============================================================================
# HELPERS DE SERIALIZAÇÃO E CARREGAMENTO
# =============================================================================
def _clean_value(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, (np.bool_, bool)):
        return bool(val)
    if isinstance(val, (np.integer,)):
        return int(val)
    if isinstance(val, (np.floating, float)):
        fval = float(val)
        return None if (math.isnan(fval) or math.isinf(fval)) else fval
    if isinstance(val, (pd.Timestamp, datetime)):
        return val.isoformat()
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    return val


def _df_to_records(df: pd.DataFrame) -> list[dict[str, Any]]:
    clean_df = df.drop(columns=["geometry"], errors="ignore")
    return [
        {str(k): _clean_value(v) for k, v in raw.items()}
        for raw in clean_df.to_dict(orient="records")
    ]


def _load_hydrated_ebma_pevs() -> pd.DataFrame:
    if not ENRICHED_PEVS_GEOJSON.exists() or not DIAGNOSTICO_DISTRITOS_PARQUET.exists():
        run_etl(skip_external_elevation=True)
    pevs = gpd.read_file(ENRICHED_PEVS_GEOJSON)
    pevs["publico_aberto"] = pevs["publico_aberto"].astype(bool)
    return get_current_pev_statuses(pevs, relatos_path=RELATOS_CAMPO_CSV)


def _load_unified_data() -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Carrega pontos_unificados.geojson e diretorio_iniciativas.json hidratados com TTL."""
    if not PONTOS_UNIFICADOS_GEOJSON.exists() or not DIRETORIO_INICIATIVAS_JSON.exists():
        build_unified_dataset(skip_nominatim=True)

    gdf = gpd.read_file(PONTOS_UNIFICADOS_GEOJSON)
    dir_payload = json.loads(DIRETORIO_INICIATIVAS_JSON.read_text(encoding="utf-8"))
    directory_items: list[dict[str, Any]] = dir_payload.get("items", [])

    # Hidrata status participativo (TTL de 7 dias) nos pontos com relatos
    hydrated = get_current_pev_statuses(gdf, relatos_path=RELATOS_CAMPO_CSV)
    for col in ("alta_confianca", "pev_atencao", "restrito", "publico_aberto", "exibir_no_mapa_padrao", "tem_coordenada"):
        if col in hydrated.columns:
            hydrated[col] = hydrated[col].astype(bool)

    return hydrated, directory_items


def _load_districts() -> pd.DataFrame:
    if not DIAGNOSTICO_DISTRITOS_PARQUET.exists():
        run_etl(skip_external_elevation=True)
    return pd.read_parquet(DIAGNOSTICO_DISTRITOS_PARQUET)


def _load_suggestions() -> pd.DataFrame:
    if not SUGESTOES_NOVOS_PEVS_GEOJSON.exists():
        run_spatial_optimizer()
    return gpd.read_file(SUGESTOES_NOVOS_PEVS_GEOJSON)


def _resolve_cenario(cenario: str) -> str:
    norm = (cenario or "EBMA").strip().upper()
    if "FIPE" in norm or "PMGIRS" in norm:
        return CENARIO_FIPE
    return CENARIO_EBMA


def _get_session_id(request: Request, response: Response) -> str:
    sid = request.headers.get("X-Session-Id") or request.cookies.get("simirs_sid")
    if not sid:
        sid = uuid.uuid4().hex
        response.set_cookie("simirs_sid", sid, httponly=True, samesite="lax")
    return sid


def _append_demanda_cidada(
    item_consultado: str,
    categoria_detectada: str,
    bairro: str,
    encontrou_ponto_no_bairro: bool,
    csv_path: Path = DEMANDA_CIDADA_CSV,
) -> None:
    """Registra telemetria anônima de demanda reprimida em data/processed/demanda_cidada.csv."""
    DATA_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    write_header = not csv_path.exists()
    row = pd.DataFrame(
        [
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "item_consultado": (item_consultado or "").strip()[:120],
                "categoria_detectada": categoria_detectada,
                "bairro": bairro.strip() if bairro else "Não informado",
                "encontrou_ponto_no_bairro": bool(encontrou_ponto_no_bairro),
            }
        ],
        columns=DEMANDA_COLUMNS,
    )
    row.to_csv(csv_path, mode="a", header=write_header, index=False)


def _detect_destination_and_points(
    query_text: str,
    result: dict[str, Any],
    bairro: str,
    unified_df: pd.DataFrame,
    directory_items: list[dict[str, Any]],
) -> tuple[str, str, list[dict[str, Any]], bool]:
    """Mapeia o resultado da IA para o destino real em Nova Friburgo e seleciona até 3 pontos confiáveis."""
    combined = normalize_text(f"{query_text} {result.get('item', '')}")
    veredito = result.get("veredito", VEREDITO_REJEITO)
    public_df = unified_df[~unified_df["restrito"]].copy()

    def _pick_top3(subset: pd.DataFrame) -> tuple[list[dict[str, Any]], bool]:
        if subset.empty:
            return [], False
        b_norm = normalize_text(bairro)
        found_in_bairro = False
        if b_norm and b_norm != normalize_text("Não informado"):
            same = subset[subset["bairro"].map(normalize_text) == b_norm]
            found_in_bairro = not same.empty
            rest = subset[subset["bairro"].map(normalize_text) != b_norm]
            ordered = pd.concat(
                [
                    same.sort_values(["alta_confianca", "dist_viaria_estimada_km"], ascending=[False, True]),
                    rest.sort_values(["alta_confianca", "dist_viaria_estimada_km"], ascending=[False, True]),
                ],
                ignore_index=True,
            )
        else:
            ordered = subset.sort_values(
                ["alta_confianca", "dist_viaria_estimada_km"], ascending=[False, True]
            )
        return _df_to_records(ordered.head(3)), found_in_bairro

    # 1. Eletroeletrônicos -> Reciclotron (UFF) + SustentARP
    if any(k in combined for k in ("eletron", "celular", "cabo", "carregador", "notebook", "computador", "impressora", "tablet", "tv", "fone", "modem", "roteador", "pilha", "bateria")):
        sub = public_df[
            public_df["categoria_principal"].str.contains("Eletro", case=False, na=False)
            | public_df["tags_residuos"].str.contains("eletronicos", case=False, na=False)
        ]
        pts, in_b = _pick_top3(sub)
        return "Eletrônicos / Reciclotron", "Eletroeletrônicos (REEE)", pts, in_b

    # 2. Lâmpadas -> Ponto Reciclus (Atacadão Duas Pedras)
    if "lampad" in combined:
        sub = public_df[public_df["categoria_principal"].str.contains("Lâmpada", case=False, na=False)]
        pts, in_b = _pick_top3(sub)
        if not pts:
            pts = [d for d in directory_items if "Lâmpada" in d.get("categoria_principal", "")][:3]
        return "Lâmpadas / Reciclus", "Lâmpadas", pts, in_b

    # 3. Medicamentos vencidos -> Farmácias Parceiras (diretório)
    if any(k in combined for k in ("remedio", "medicament", "comprimido", "xarope", "blister")) and veredito == VEREDITO_LOG_REVERSA:
        med_items = [d for d in directory_items if "Medicamentos" in d.get("categoria_principal", "")]
        return "Medicamentos / Farmácias Parceiras", "Medicamentos", med_items[:3], False

    # 4. Vidro inteiro, óleo de cozinha, cápsulas de café, higiene bucal, maquiagem -> SustentARP
    if any(k in combined for k in ("oleo", "capsula", "escova de dente", "maquiagem")) or (
        "vidro" in combined and "quebrad" not in combined and "espelho" not in combined and "pirex" not in combined
    ):
        sub = public_df[
            public_df["id_ponto"].eq("ESP_01")
            | public_df["tags_residuos"].str.contains("vidro|oleo_cozinha|capsulas_cafe", case=False, na=False)
        ]
        esp = sub[sub["id_ponto"] == "ESP_01"]
        others = sub[sub["id_ponto"] != "ESP_01"].sort_values(["alta_confianca", "dist_viaria_estimada_km"], ascending=[False, True])
        combined_sub = pd.concat([esp, others], ignore_index=True)
        pts = _df_to_records(combined_sub.head(3))
        if not any(p.get("id_ponto") == "ESP_01" for p in pts):
            esp_dir = [d for d in directory_items if d.get("id_ponto") == "ESP_01"]
            pts = (esp_dir + pts)[:3]
        in_b = any(normalize_text(p.get("bairro", "")) == normalize_text(bairro) for p in pts) if bairro != "Não informado" else False
        return "Vidro e Especiais / SustentARP", "Vidro e Especiais", pts, in_b

    # 5. Orgânicos / compostagem -> Organokits / Clube do Húmus
    if any(k in combined for k in ("comida", "organico", "casca", "borra de cafe", "compost")):
        sub = public_df[public_df["categoria_principal"].str.contains("Orgânic", case=False, na=False)]
        pts, in_b = _pick_top3(sub)
        if not pts:
            pts = [d for d in directory_items if "Orgânic" in d.get("categoria_principal", "")][:3]
        return "Orgânicos / Compostagem (Organokits)", "Orgânicos (Compostagem)", pts, in_b

    # 6. Recicláveis secos -> Ecopontos estruturados (Alta Confiança primeiro)
    if veredito == VEREDITO_PEV:
        sub = public_df[public_df["categoria_principal"].str.contains("Recicláveis Secos", case=False, na=False)]
        pts, in_b = _pick_top3(sub)
        return "Vai para Ecoponto", "Recicláveis Secos", pts, in_b

    # 7. Demais casos de Logística Reversa
    if veredito == VEREDITO_LOG_REVERSA:
        sub = public_df[public_df["id_ponto"].isin(["ESP_01", "LAM_01"])]
        pts, in_b = _pick_top3(sub)
        return "Logística Reversa Especial", "Logística Reversa Especial", pts, in_b

    # 8. Rejeito / Lixo comum (não recomenda levar ao PEV)
    return "Lixo Comum / Rejeito", "Lixo Comum / Rejeito", [], False


# =============================================================================
# SCHEMAS PYDANTIC
# =============================================================================
class FieldReportCreate(BaseModel):
    id_ponto: str = Field(..., min_length=3, max_length=20)
    status_reportado: str = Field(..., min_length=3, max_length=80)
    evento_climatico: str = Field(default="Normal", max_length=80)
    observacao: str = Field(default="", max_length=300)
    analise_ia_resumo: str = Field(default="", max_length=300)


class CommunitySuggestionCreate(BaseModel):
    nome_local: str = Field(..., min_length=2, max_length=140)
    endereco: str = Field(..., min_length=3, max_length=200)
    bairro: str = Field(..., min_length=2, max_length=100)
    residuos: str = Field(..., min_length=2, max_length=200)
    observacao: str = Field(default="", max_length=300)


# =============================================================================
# ROTAS HTML (LANDING PAGE + PÁGINA SECUNDÁRIA /dados)
# =============================================================================
@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Landing page index.html não encontrada.")
    return FileResponse(index_path)


@app.get("/dados", include_in_schema=False)
def serve_dados() -> FileResponse:
    dados_path = STATIC_DIR / "dados.html"
    if not dados_path.exists():
        raise HTTPException(status_code=404, detail="Página dados.html não encontrada.")
    return FileResponse(dados_path)


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    ebma = _load_hydrated_ebma_pevs()
    unified_df, directory_items = _load_unified_data()
    return {
        "status": "ok",
        "mode": "postgis" if is_postgis_enabled() else "file-first",
        "gemini_configured": bool(get_gemini_api_key()),
        "last_verified": DATA_ULTIMA_VERIFICACAO,
        "total_points": int(len(ebma)),
        "public_open_points": int(ebma["publico_aberto"].sum()),
        "unified_directory_total": int(len(directory_items)),
        "unified_mapped_total": int(len(unified_df)),
        "total_liters": int(ebma["capacidade_total_litros"].sum()),
        "ttl_days": TTL_DIAS_RELATO,
        "max_gemini_calls_session": MAX_GEMINI_CALLS_SESSION,
        "local_dictionary_items": len(LOCAL_WASTE_DB),
    }


# =============================================================================
# PONTOS UNIFICADOS, FILTROS & CARTÃO QR CODE
# =============================================================================
@app.get("/api/points")
def api_points(
    categoria: str = Query(default=""),
    bairro: str = Query(default=""),
    search: str = Query(default=""),
    include_restricted: bool = Query(default=False),
    only_high_trust: bool = Query(default=False),
    include_pev_attention: bool = Query(default=True),
) -> dict[str, Any]:
    """Retorna pontos unificados com confiança, regras práticas, rota Google Maps e WhatsApp."""
    unified_df, directory_items = _load_unified_data()

    all_bairros = sorted(
        {
            str(b).strip()
            for b in unified_df["bairro"].dropna().tolist()
            if str(b).strip() and str(b).strip().lower() != "a confirmar"
        }
    )
    all_categorias = sorted(unified_df["categoria_principal"].dropna().unique().tolist())

    filtered = unified_df.copy()
    if not include_restricted:
        filtered = filtered[~filtered["restrito"]]
    if only_high_trust:
        filtered = filtered[filtered["alta_confianca"]]
    if not include_pev_attention:
        filtered = filtered[~filtered["pev_atencao"]]

    if categoria.strip():
        cat_norm = normalize_text(categoria)
        if cat_norm in {"ecopontos", "secos", "reciclaveis secos"}:
            filtered = filtered[filtered["categoria_principal"].str.contains("Recicláveis Secos", case=False, na=False)]
        elif cat_norm in {"eletronicos", "reciclotron", "reee"}:
            filtered = filtered[
                filtered["categoria_principal"].str.contains("Eletro", case=False, na=False)
                | filtered["tags_residuos"].str.contains("eletronicos", case=False, na=False)
            ]
        elif cat_norm in {"vidro", "especiais", "sustentarp", "vidro e especiais"}:
            filtered = filtered[
                filtered["categoria_principal"].str.contains("Vidro", case=False, na=False)
                | filtered["id_ponto"].eq("ESP_01")
            ]
        elif cat_norm in {"lampadas", "reciclus"}:
            filtered = filtered[filtered["categoria_principal"].str.contains("Lâmpada", case=False, na=False)]
        elif cat_norm in {"organicos", "compostagem", "organokits"}:
            filtered = filtered[filtered["categoria_principal"].str.contains("Orgânic", case=False, na=False)]
        elif cat_norm in {"cooperativas", "empresas"}:
            filtered = filtered[filtered["categoria_principal"].str.contains("Cooperativa", case=False, na=False)]
        else:
            filtered = filtered[
                filtered["categoria_principal"].map(normalize_text).str.contains(cat_norm, na=False)
            ]

    if bairro.strip():
        b_norm = normalize_text(bairro)
        filtered = filtered[filtered["bairro"].map(normalize_text) == b_norm]

    if search.strip():
        q = normalize_text(search)
        mask = (
            filtered["nome_local"].map(normalize_text).str.contains(q, na=False)
            | filtered["endereco"].map(normalize_text).str.contains(q, na=False)
            | filtered["bairro"].map(normalize_text).str.contains(q, na=False)
            | filtered["iniciativa_parceira"].map(normalize_text).str.contains(q, na=False)
            | filtered["tags_residuos"].map(normalize_text).str.contains(q, na=False)
            | filtered["categoria_principal"].map(normalize_text).str.contains(q, na=False)
        )
        filtered = filtered[mask]

    filtered = filtered.sort_values(["alta_confianca", "categoria_principal", "bairro"], ascending=[False, True, True])
    points_records = _df_to_records(filtered)

    # Garante link wa.me pronto em cada ponto
    for pt in points_records:
        txt = pt.get("whatsapp_share_text") or f"Recicla Friburgo: {pt.get('nome_local')} ({pt.get('bairro')})"
        pt["whatsapp_url"] = f"https://wa.me/?text={quote(str(txt))}"

    return {
        "points": points_records,
        "directory": directory_items,
        "total": len(points_records),
        "total_mapped": int(len(unified_df)),
        "total_directory": len(directory_items),
        "usina": USINA_CORREGO_DANTAS,
        "bairros": all_bairros,
        "categorias": all_categorias,
        "ttl_days": TTL_DIAS_RELATO,
    }


@app.get("/api/points/{id_ponto}/card.png")
def api_point_card_png(id_ponto: str) -> Response:
    """Gera e retorna cartão educativo PNG com QR Code para qualquer ponto da base unificada."""
    unified_df, directory_items = _load_unified_data()
    pid_upper = id_ponto.strip().upper()
    match = unified_df[unified_df["id_ponto"].str.upper() == pid_upper]

    if not match.empty:
        row = match.iloc[0]
        cap = int(row["capacidade_total_litros"]) if pd.notna(row["capacidade_total_litros"]) else 0
        url_dest = str(row["url_google_maps"]) or "https://www.google.com/maps/search/Nova+Friburgo+RJ"
        png_bytes = generate_educational_card_png(
            local_padronizado=str(row["nome_local"]),
            bairro=str(row["bairro"]),
            distrito_oficial=str(row["distrito_oficial"]),
            tipo_estrutura=str(row["tipo_estrutura"]),
            capacidade_total_litros=cap if cap > 0 else 2500,
            url_destino=url_dest,
            status_atual=str(row.get("status_atual") or row.get("status_verificacao") or "Aguardando verificação"),
        )
    else:
        item = next((d for d in directory_items if str(d.get("id_ponto", "")).upper() == pid_upper), None)
        if not item:
            raise HTTPException(status_code=404, detail=f"Ponto '{id_ponto}' não encontrado.")
        png_bytes = generate_educational_card_png(
            local_padronizado=str(item["nome_local"]),
            bairro=str(item["bairro"]),
            distrito_oficial=str(item["distrito_oficial"]),
            tipo_estrutura=str(item["tipo_estrutura"]),
            capacidade_total_litros=int(item.get("capacidade_total_litros") or 1000),
            url_destino=str(item.get("url_google_maps") or "https://www.google.com/maps/search/Nova+Friburgo+RJ"),
            status_atual=str(item.get("status_verificacao") or "Confirmar em campo"),
        )

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Content-Disposition": f'attachment; filename="cartao_recicla_friburgo_{pid_upper.lower()}.png"'
        },
    )


# =============================================================================
# AUTOCOMPLETE E AGENTE TIRA-DÚVIDAS (/api/ask) + TELEMETRIA DE DEMANDA REPRIMIDA
# =============================================================================
@app.get("/api/items/suggestions")
def api_item_suggestions(
    q: str = Query(default="", max_length=80),
    limit: int = Query(default=8, ge=1, le=20),
) -> dict[str, Any]:
    """Retorna sugestões instantâneas do dicionário local de 50 itens para autocomplete."""
    norm_q = normalize_text(q)
    matches: list[dict[str, str]] = []

    if not norm_q:
        for entry in LOCAL_WASTE_DB[:limit]:
            matches.append(
                {
                    "item": entry["item"],
                    "veredito": entry["veredito"],
                    "risco_contaminacao": entry["risco_contaminacao"],
                }
            )
        return {"suggestions": matches, "total": len(matches)}

    scored: list[tuple[int, dict[str, str]]] = []
    for entry in LOCAL_WASTE_DB:
        norm_item = normalize_text(entry["item"])
        norm_aliases = [normalize_text(a) for a in entry.get("aliases", [])]
        score = 0
        if norm_item.startswith(norm_q):
            score = 3
        elif norm_q in norm_item:
            score = 2
        elif any(norm_q in a for a in norm_aliases):
            score = 1
        if score > 0:
            scored.append(
                (
                    score,
                    {
                        "item": entry["item"],
                        "veredito": entry["veredito"],
                        "risco_contaminacao": entry["risco_contaminacao"],
                    },
                )
            )

    scored.sort(key=lambda pair: (-pair[0], pair[1]["item"]))
    matches = [item for _, item in scored[:limit]]
    return {"suggestions": matches, "total": len(matches)}


@app.post("/api/ask")
@app.post("/api/classify")
async def api_ask(
    request: Request,
    response: Response,
    query_text: str = Form(default=""),
    bairro: str = Form(default="Não informado"),
    image: UploadFile | None = File(default=None),
) -> dict[str, Any]:
    """Classifica um resíduo, cruza com a base unificada (3 pontos confiáveis) e grava demanda reprimida."""
    image_bytes: bytes | None = None
    mime_type: str | None = None
    if image is not None and image.filename:
        image_bytes = await image.read()
        mime_type = image.content_type or "image/jpeg"
        if len(image_bytes) > 8 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Imagem excede o limite de 8 MB.")

    if not query_text.strip() and not image_bytes:
        raise HTTPException(status_code=400, detail="Digite um item ou envie uma foto para consultar.")

    sid = _get_session_id(request, response)
    calls_used = _SESSION_GEMINI_CALLS.get(sid, 0)

    result = classify_waste(
        query_text=query_text,
        bairro=bairro,
        image_bytes=image_bytes,
        mime_type=mime_type,
        calls_used_in_session=calls_used,
        record_telemetry=True,
        telemetry_path=TELEMETRIA_DUVIDAS_CSV,
    )
    if result.get("gemini_called"):
        calls_used += 1
        _SESSION_GEMINI_CALLS[sid] = calls_used

    unified_df, directory_items = _load_unified_data()
    destino_label, categoria_detectada, recommended_points, encontrou_no_bairro = (
        _detect_destination_and_points(
            query_text=query_text,
            result=result,
            bairro=bairro,
            unified_df=unified_df,
            directory_items=directory_items,
        )
    )

    # Telemetria de demanda reprimida (anônima)
    _append_demanda_cidada(
        item_consultado=str(result.get("item") or query_text or "Foto enviada"),
        categoria_detectada=categoria_detectada,
        bairro=bairro,
        encontrou_ponto_no_bairro=encontrou_no_bairro,
    )

    componentes = _get_component_breakdown(query_text, str(result.get("item", "")))
    demanda_feedback = ""
    if (
        bairro.strip()
        and bairro.strip() != "Não informado"
        and not encontrou_no_bairro
        and categoria_detectada != "Lixo Comum / Rejeito"
    ):
        demanda_feedback = (
            f"Ainda não há ponto público cadastrado para {categoria_detectada.lower()} em {bairro.strip()}. "
            "Sua consulta anônima foi somada ao mapa de demanda cidadã para priorizar novos Ecopontos."
        )

    first_pt_line = ""
    if recommended_points:
        p0 = recommended_points[0]
        first_pt_line = f"\n📍 Onde levar: {p0.get('nome_local')} ({p0.get('bairro')})"
        if p0.get("url_google_maps"):
            first_pt_line += f"\n🗺️ Rota: {p0['url_google_maps']}"

    wa_text = (
        f"♻️ *Recicla Friburgo — Tira-Dúvidas*\n"
        f"🔎 Item: *{result.get('item')}*\n"
        f"🏷️ Destino: *{destino_label}*\n"
        f"💡 {result.get('por_que')}\n"
        f"⏱️ Preparo em 10s: {result.get('como_preparar_10s')}"
        f"{first_pt_line}"
    )

    clean_res = {k: _clean_value(v) for k, v in result.items()}
    clean_res["destino_unificado"] = destino_label
    clean_res["categoria_detectada"] = categoria_detectada
    clean_res["componentes"] = componentes
    clean_res["demanda_feedback"] = demanda_feedback
    clean_res["whatsapp_share_text"] = wa_text
    clean_res["whatsapp_url"] = f"https://wa.me/?text={quote(wa_text)}"

    return {
        "result": clean_res,
        "recommended_points": recommended_points,
        "encontrou_ponto_no_bairro": encontrou_no_bairro,
        "session_calls_used": calls_used,
        "max_calls_session": MAX_GEMINI_CALLS_SESSION,
    }


# =============================================================================
# COLABORAÇÃO COMUNITÁRIA ("CONHECE OUTRO PONTO?")
# =============================================================================
@app.post("/api/suggest-point", status_code=201)
def api_suggest_point(payload: CommunitySuggestionCreate) -> dict[str, Any]:
    """Salva indicações da comunidade em data/processed/sugestoes_comunidade.csv."""
    DATA_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    write_header = not SUGESTOES_COMUNIDADE_CSV.exists()
    rec = {
        "id_sugestao": f"COM-{uuid.uuid4().hex[:8].upper()}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "nome_local": payload.nome_local.strip(),
        "endereco": payload.endereco.strip(),
        "bairro": payload.bairro.strip(),
        "residuos": payload.residuos.strip(),
        "observacao": payload.observacao.strip(),
        "status": "Pendente Verificação",
    }
    pd.DataFrame([rec], columns=SUGESTOES_COMUNIDADE_COLUMNS).to_csv(
        SUGESTOES_COMUNIDADE_CSV, mode="a", header=write_header, index=False
    )
    return {
        "suggestion": rec,
        "message": "Indicação recebida! Nossa curadoria comunitária vai verificar o endereço antes de publicar no mapa.",
    }


# =============================================================================
# AUDITORIA PARTICIPATIVA (PRESERVADA PARA COMPATIBILIDADE)
# =============================================================================
@app.post("/api/audit/analyze-photo")
async def api_audit_analyze_photo(
    request: Request,
    response: Response,
    image: UploadFile = File(...),
) -> dict[str, Any]:
    image_bytes = await image.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Arquivo de imagem vazio.")
    if len(image_bytes) > 8 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Imagem excede o limite de 8 MB.")

    sid = _get_session_id(request, response)
    calls_used = _SESSION_GEMINI_CALLS.get(sid, 0)

    analysis = analyze_pev_photo_in_memory(
        image_bytes=image_bytes,
        mime_type=image.content_type or "image/jpeg",
        calls_used_in_session=calls_used,
    )
    if analysis.get("gemini_called"):
        calls_used += 1
        _SESSION_GEMINI_CALLS[sid] = calls_used

    return {
        **analysis,
        "session_calls_used": calls_used,
        "max_calls_session": MAX_GEMINI_CALLS_SESSION,
    }


@app.get("/api/audit/reports")
def api_list_reports(limit: int = Query(default=25, ge=1, le=100)) -> dict[str, Any]:
    df = ensure_reports_file(RELATOS_CAMPO_CSV).copy()
    now = datetime.now(timezone.utc)
    ttl_delta = timedelta(days=TTL_DIAS_RELATO)

    df["ts_parsed"] = pd.to_datetime(df["timestamp_iso"], format="ISO8601", utc=True, errors="coerce")
    df = df.sort_values("ts_parsed", ascending=False).head(limit)

    records: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        ts = row["ts_parsed"]
        is_active = bool(pd.notna(ts) and (now - ts.to_pydatetime()) <= ttl_delta)
        age_days = round((now - ts.to_pydatetime()).total_seconds() / 86400.0, 1) if pd.notna(ts) else None
        fonte = str(row.get("fonte_relato") or "")
        is_seed = ("demo" in fonte.lower()) or ("inicial" in fonte.lower())

        rec = {str(k): _clean_value(v) for k, v in row.drop(labels=["ts_parsed"]).to_dict().items()}
        rec["is_active"] = is_active
        rec["is_seed"] = is_seed
        rec["age_days"] = age_days
        records.append(rec)

    return {
        "reports": records,
        "ttl_days": TTL_DIAS_RELATO,
        "status_options": STATUS_AUDITORIA_OPCOES,
    }


@app.post("/api/audit/reports", status_code=201)
def api_create_report(payload: FieldReportCreate) -> dict[str, Any]:
    """Registra relato participativo (TTL 7 dias) para qualquer um dos 47 pontos no mapa."""
    if payload.status_reportado not in STATUS_AUDITORIA_OPCOES:
        raise HTTPException(
            status_code=400,
            detail=f"Status inválido. Use um de: {STATUS_AUDITORIA_OPCOES}",
        )

    unified_df, directory_items = _load_unified_data()
    pid_upper = payload.id_ponto.strip().upper()
    match = unified_df[unified_df["id_ponto"].str.upper() == pid_upper]

    if not match.empty:
        row = match.iloc[0]
        id_ponto = str(row["id_ponto"])
        nome_local = str(row["nome_local"])
        bairro = str(row["bairro"])
        distrito = str(row["distrito_oficial"])
    else:
        item = next((d for d in directory_items if str(d.get("id_ponto", "")).upper() == pid_upper), None)
        if not item:
            raise HTTPException(status_code=404, detail=f"Ponto '{payload.id_ponto}' não encontrado.")
        id_ponto = str(item["id_ponto"])
        nome_local = str(item["nome_local"])
        bairro = str(item["bairro"])
        distrito = str(item["distrito_oficial"])

    created = register_field_report(
        id_ponto=id_ponto,
        local_padronizado=nome_local,
        bairro=bairro,
        distrito_oficial=distrito,
        status_reportado=payload.status_reportado,
        evento_climatico=payload.evento_climatico,
        observacao=payload.observacao,
        analise_ia_resumo=payload.analise_ia_resumo,
        fonte_relato="Relato Cidadão",
        relatos_path=RELATOS_CAMPO_CSV,
    )
    return {"report": created, "message": "Confirmação registrada! O status no mapa foi atualizado por 7 dias."}


# =============================================================================
# DADOS DA CIDADE (/dados) & SIMULADOR EM TEMPO REAL
# =============================================================================
@app.get("/api/dashboard/overview")
def api_dashboard_overview(cenario: str = Query(default="EBMA")) -> dict[str, Any]:
    cenario_nome = _resolve_cenario(cenario)
    pevs = _load_hydrated_ebma_pevs()
    distritos = _load_districts()
    sugestoes = _load_suggestions()
    telemetria = ensure_telemetry_file(TELEMETRIA_DUVIDAS_CSV)

    top_duvidas = (
        telemetria.groupby(["item", "veredito"], as_index=False)
        .size()
        .rename(columns={"size": "consultas"})
        .sort_values("consultas", ascending=False)
        .head(8)
        if not telemetria.empty
        else pd.DataFrame(columns=["item", "veredito", "consultas"])
    )

    return {
        "cenario_codigo": "FIPE" if cenario_nome == CENARIO_FIPE else "EBMA",
        "metrics": get_scenario_metrics(cenario_nome),
        "funnel": _df_to_records(get_saturation_funnel(cenario_nome)),
        "purity_gain": get_purity_gain_comparison(20.0, 0.60, 0.80),
        "discrepancies": _df_to_records(get_fipe_audit_discrepancies()),
        "utp_summary": _df_to_records(get_utp_summary(pevs)),
        "serie_historica_rsu": SERIE_HISTORICA_RSU_2017_2021,
        "gravimetria_recuperada": GRAVIMETRIA_RECUPERADA_SELETIVA,
        "catadores_cadunico": CATADORES_CADUNICO,
        "icms_ecologico_ref": ICMS_ECOLOGICO_REF,
        "demografia": DEMOGRAFIA,
        "operacao_real": OPERACAO_REAL,
        "distritos": _df_to_records(distritos),
        "sugestoes": _df_to_records(sugestoes),
        "telemetry_top": _df_to_records(top_duvidas),
    }


@app.get("/api/dashboard/simulate")
def api_dashboard_simulate(
    taxa_pureza: float = Query(default=0.80, ge=0.50, le=0.95),
    freq_semanal: int = Query(default=3, ge=1, le=6),
    novos_ecopontos: int = Query(default=8, ge=0, le=30),
    cenario: str = Query(default="EBMA"),
) -> dict[str, Any]:
    cenario_nome = _resolve_cenario(cenario)
    return simulate_expansion(
        taxa_pureza=taxa_pureza,
        freq_semanal=freq_semanal,
        novos_ecopontos_2500l=novos_ecopontos,
        cenario=cenario_nome,
    )


@app.get("/api/dashboard/export-distritos.csv")
def api_export_distritos_csv() -> Response:
    distritos = _load_districts()
    csv_bytes = distritos.to_csv(index=False).encode("utf-8-sig")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="diagnostico_8_distritos_simirs_nf.csv"'
        },
    )
