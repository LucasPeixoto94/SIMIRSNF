"""Backend REST FastAPI do Observatório Geoespacial de Reciclagem de Nova Friburgo (SIMIRS-NF).

Reaproveita 100% dos módulos de engenharia ambiental, geoprocessamento, IA e geração de
cartão PNG existentes em `src/` no modo portátil File-First.
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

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
from src.etl.enrich_pevs import run_etl
from src.utils.edu_card import generate_educational_card_png

WEB_DIR = Path(__file__).resolve().parent
STATIC_DIR = WEB_DIR / "static"

app = FastAPI(
    title="Observatório Geoespacial de Reciclagem de Nova Friburgo (SIMIRS-NF)",
    description="API REST File-First para orientação cidadã, auditoria participativa e diagnóstico ambiental.",
    version="2.0.0",
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Controle leve de cota Gemini por sessão (cookie/header)
_SESSION_GEMINI_CALLS: dict[str, int] = {}


# =============================================================================
# HELPERS DE SERIALIZAÇÃO E CARREGAMENTO
# =============================================================================
def _clean_value(val: Any) -> Any:
    """Converte tipos numpy/pandas e NaN/Inf para tipos Python nativos JSON-safe."""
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
    """Converte DataFrame/GeoDataFrame em lista de dicts JSON-safe (sem coluna geometry)."""
    clean_df = df.drop(columns=["geometry"], errors="ignore")
    records: list[dict[str, Any]] = []
    for raw in clean_df.to_dict(orient="records"):
        records.append({str(k): _clean_value(v) for k, v in raw.items()})
    return records


def _load_hydrated_pevs() -> pd.DataFrame:
    """Carrega PEVs enriquecidos e hidrata com status vigente (TTL de 7 dias)."""
    if not ENRICHED_PEVS_GEOJSON.exists() or not DIAGNOSTICO_DISTRITOS_PARQUET.exists():
        run_etl(skip_external_elevation=True)
    pevs = gpd.read_file(ENRICHED_PEVS_GEOJSON)
    pevs["publico_aberto"] = pevs["publico_aberto"].astype(bool)
    return get_current_pev_statuses(pevs, relatos_path=RELATOS_CAMPO_CSV)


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


# =============================================================================
# SCHEMAS PYDANTIC
# =============================================================================
class FieldReportCreate(BaseModel):
    id_ponto: str = Field(..., min_length=3, max_length=20)
    status_reportado: str = Field(..., min_length=3, max_length=80)
    evento_climatico: str = Field(default="Normal", max_length=80)
    observacao: str = Field(default="", max_length=300)
    analise_ia_resumo: str = Field(default="", max_length=300)


# =============================================================================
# ROTAS DE FRONTEND E SAÚDE
# =============================================================================
@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    """Serve a aplicação web SPA (index.html)."""
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Frontend index.html não encontrado.")
    return FileResponse(index_path)


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    """Retorna status do modo File-First, disponibilidade de IA e totais auditados."""
    pevs = _load_hydrated_pevs()
    return {
        "status": "ok",
        "mode": "postgis" if is_postgis_enabled() else "file-first",
        "gemini_configured": bool(get_gemini_api_key()),
        "last_verified": DATA_ULTIMA_VERIFICACAO,
        "total_points": int(len(pevs)),
        "public_open_points": int(pevs["publico_aberto"].sum()),
        "total_liters": int(pevs["capacidade_total_litros"].sum()),
        "ttl_days": TTL_DIAS_RELATO,
        "max_gemini_calls_session": MAX_GEMINI_CALLS_SESSION,
        "local_dictionary_items": len(LOCAL_WASTE_DB),
    }


# =============================================================================
# PONTOS DE ENTREGA & CARTÃO EDUCATIVO QR CODE
# =============================================================================
@app.get("/api/points")
def api_points(
    include_restricted: bool = Query(default=False),
    bairro: str = Query(default=""),
    search: str = Query(default=""),
    tipo: str = Query(default=""),
) -> dict[str, Any]:
    """Retorna pontos enriquecidos com status TTL (ocultando os 6 restritos por padrão)."""
    pevs = _load_hydrated_pevs()
    all_bairros = sorted(pevs["bairro"].dropna().unique().tolist())
    all_distritos = sorted(pevs["distrito_oficial"].dropna().unique().tolist())

    filtered = pevs.copy()
    if not include_restricted:
        filtered = filtered[filtered["publico_aberto"]]
    if bairro.strip():
        filtered = filtered[filtered["bairro"].str.lower() == bairro.strip().lower()]
    if tipo.strip():
        t_norm = tipo.strip().lower()
        if "eco" in t_norm:
            filtered = filtered[filtered["tipo_estrutura"].str.contains("Ecoponto", case=False, na=False)]
        elif "pev" in t_norm:
            filtered = filtered[filtered["tipo_estrutura"].str.contains("PEV", case=False, na=False)]
    if search.strip():
        q = search.strip().lower()
        mask = (
            filtered["local_padronizado"].str.lower().str.contains(q, na=False)
            | filtered["bairro"].str.lower().str.contains(q, na=False)
            | filtered["distrito_oficial"].str.lower().str.contains(q, na=False)
            | filtered["endereco_original_ebma"].str.lower().str.contains(q, na=False)
        )
        filtered = filtered[mask]

    filtered = filtered.sort_values(["tipo_estrutura", "bairro", "local_padronizado"])
    return {
        "points": _df_to_records(filtered),
        "total": int(len(filtered)),
        "total_all": int(len(pevs)),
        "public_open_total": int(pevs["publico_aberto"].sum()),
        "usina": USINA_CORREGO_DANTAS,
        "bairros": all_bairros,
        "distritos": all_distritos,
        "ttl_days": TTL_DIAS_RELATO,
    }


@app.get("/api/points/{id_ponto}/card.png")
def api_point_card_png(id_ponto: str) -> Response:
    """Gera e retorna o cartão educativo PNG com QR Code para o ponto selecionado."""
    pevs = _load_hydrated_pevs()
    match = pevs[pevs["id_ponto"].str.upper() == id_ponto.strip().upper()]
    if match.empty:
        raise HTTPException(status_code=404, detail=f"Ponto '{id_ponto}' não encontrado.")

    row = match.iloc[0]
    png_bytes = generate_educational_card_png(
        local_padronizado=str(row["local_padronizado"]),
        bairro=str(row["bairro"]),
        distrito_oficial=str(row["distrito_oficial"]),
        tipo_estrutura=str(row["tipo_estrutura"]),
        capacidade_total_litros=int(row["capacidade_total_litros"]),
        url_destino=str(row["url_google_maps"]),
        status_atual=str(row["status_atual"]),
    )
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Content-Disposition": f'attachment; filename="cartao_simirs_{str(row["id_ponto"]).lower()}.png"'
        },
    )


# =============================================================================
# IA ANTI-CONTAMINAÇÃO ("POSSO RECICLAR?")
# =============================================================================
@app.post("/api/classify")
async def api_classify(
    request: Request,
    response: Response,
    query_text: str = Form(default=""),
    bairro: str = Form(default="Não informado"),
    image: UploadFile | None = File(default=None),
) -> dict[str, Any]:
    """Classifica um resíduo via dicionário local (50 itens) ou Gemini 2.5 Flash multimodal."""
    image_bytes: bytes | None = None
    mime_type: str | None = None
    if image is not None and image.filename:
        image_bytes = await image.read()
        mime_type = image.content_type or "image/jpeg"
        if len(image_bytes) > 8 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Imagem excede o limite de 8 MB.")

    if not query_text.strip() and not image_bytes:
        raise HTTPException(status_code=400, detail="Informe o nome de um item ou envie uma foto.")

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

    # Sugere os 3 pontos públicos abertos mais relevantes (priorizando o bairro escolhido)
    pevs = _load_hydrated_pevs()
    publicos = pevs[pevs["publico_aberto"]].copy()
    if bairro and bairro != "Não informado":
        same_bairro = publicos[publicos["bairro"].str.lower() == bairro.strip().lower()]
        others = publicos[publicos["bairro"].str.lower() != bairro.strip().lower()].sort_values(
            ["capacidade_total_litros", "dist_viaria_estimada_km"], ascending=[False, True]
        )
        recommended = pd.concat([same_bairro, others], ignore_index=True).head(3)
    else:
        recommended = publicos.sort_values(
            ["capacidade_total_litros", "dist_viaria_estimada_km"], ascending=[False, True]
        ).head(3)

    return {
        "result": {k: _clean_value(v) for k, v in result.items()},
        "recommended_points": _df_to_records(recommended),
        "session_calls_used": calls_used,
        "max_calls_session": MAX_GEMINI_CALLS_SESSION,
    }


# =============================================================================
# AUDITORIA PARTICIPATIVA (LGPD BY DESIGN + TTL 7 DIAS)
# =============================================================================
@app.post("/api/audit/analyze-photo")
async def api_audit_analyze_photo(
    request: Request,
    response: Response,
    image: UploadFile = File(...),
) -> dict[str, Any]:
    """Analisa foto de um ponto apenas em memória RAM (LGPD: nunca salva em disco)."""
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
    """Lista relatos recentes sinalizando explicitamente registros ilustrativos/seed e validade TTL."""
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
    """Registra um novo relato participativo para qualquer um dos 27 pontos."""
    if payload.status_reportado not in STATUS_AUDITORIA_OPCOES:
        raise HTTPException(
            status_code=400,
            detail=f"Status inválido. Use um de: {STATUS_AUDITORIA_OPCOES}",
        )

    pevs = _load_hydrated_pevs()
    match = pevs[pevs["id_ponto"].str.upper() == payload.id_ponto.strip().upper()]
    if match.empty:
        raise HTTPException(status_code=404, detail=f"Ponto '{payload.id_ponto}' não encontrado.")

    row = match.iloc[0]
    created = register_field_report(
        id_ponto=str(row["id_ponto"]),
        local_padronizado=str(row["local_padronizado"]),
        bairro=str(row["bairro"]),
        distrito_oficial=str(row["distrito_oficial"]),
        status_reportado=payload.status_reportado,
        evento_climatico=payload.evento_climatico,
        observacao=payload.observacao,
        analise_ia_resumo=payload.analise_ia_resumo,
        fonte_relato="Relato Cidadão",
        relatos_path=RELATOS_CAMPO_CSV,
    )
    return {"report": created, "message": "Relato registrado com sucesso."}


# =============================================================================
# RAIO-X DA CIDADE (DADOS FIPE/EBMA) & SIMULADOR EM TEMPO REAL
# =============================================================================
@app.get("/api/dashboard/overview")
def api_dashboard_overview(cenario: str = Query(default="EBMA")) -> dict[str, Any]:
    """Consolida métricas ambientais, funil, distritos, UTPs, divergências FIPE e 8 sugestões IA."""
    cenario_nome = _resolve_cenario(cenario)
    pevs = _load_hydrated_pevs()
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
    """Simula em tempo real metas 2026, inclusão de catadores, tCO2e e ICMS Ecológico RJ."""
    cenario_nome = _resolve_cenario(cenario)
    return simulate_expansion(
        taxa_pureza=taxa_pureza,
        freq_semanal=freq_semanal,
        novos_ecopontos_2500l=novos_ecopontos,
        cenario=cenario_nome,
    )


@app.get("/api/dashboard/export-distritos.csv")
def api_export_distritos_csv() -> Response:
    """Exporta a matriz consolidada dos 8 distritos em CSV UTF-8-SIG para controle social."""
    distritos = _load_districts()
    csv_bytes = distritos.to_csv(index=False).encode("utf-8-sig")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="diagnostico_8_distritos_simirs_nf.csv"'
        },
    )
