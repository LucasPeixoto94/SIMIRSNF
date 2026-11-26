"""Auditor Participativo de Pontos (PEVs e Ecopontos) com TTL de 7 Dias e LGPD by Design.

- Cobre todos os 27 pontos (7 Ecopontos + 20 locais de PEVs).
- Classifica em 4 níveis oficiais + contexto sazonal/climático.
- Expira automaticamente relatos após 7 dias, retornando o status vigente para
  'Aguardando verificação' para acompanhar o ciclo semanal de coleta.
- Processa fotos opcionais apenas em memória RAM (nunca salva imagens de rua em disco).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from src.config import (
    DATA_PROCESSED_DIR,
    DEFAULT_GEMINI_MODEL,
    MAX_GEMINI_CALLS_SESSION,
    RELATOS_CAMPO_CSV,
    STATUS_AUDITORIA_OPCOES,
    STATUS_EXPIRADO_PADRAO,
    TTL_DIAS_RELATO,
    get_gemini_api_key,
    get_seasonal_context,
)

RELATOS_COLUMNS = [
    "id_relato",
    "timestamp_iso",
    "id_ponto",
    "local_padronizado",
    "bairro",
    "distrito_oficial",
    "status_reportado",
    "contexto_sazonal",
    "observacao",
    "analise_ia_resumo",
    "fonte_relato",
]


def ensure_reports_file(
    relatos_path: Path = RELATOS_CAMPO_CSV,
    now: datetime | None = None,
) -> pd.DataFrame:
    """Garante existência de relatos_campo.csv com registros de auditoria inicial."""
    DATA_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    if relatos_path.exists():
        df = pd.read_csv(relatos_path)
        if set(RELATOS_COLUMNS).issubset(df.columns):
            return df

    ref = now or datetime.now(timezone.utc)
    # 3 relatos ativos (<= 7 dias) + 1 relato com 10 dias para demonstrar expiração TTL automática
    seed = [
        {
            "id_relato": "SEED-001",
            "timestamp_iso": (ref - timedelta(days=1, hours=4)).isoformat(),
            "id_ponto": "ECO_01",
            "local_padronizado": "Praça Dermerval Barbosa Moreira",
            "bairro": "Centro",
            "distrito_oficial": "1º Distrito - Sede",
            "status_reportado": "Contaminação Leve",
            "contexto_sazonal": get_seasonal_context(ref - timedelta(days=1)),
            "observacao": "Presença de caixas de pizza engorduradas misturadas a papelão seco.",
            "analise_ia_resumo": "Auditoria inicial: sinalização educativa recomendada.",
            "fonte_relato": "Auditoria Inicial / Demo",
        },
        {
            "id_relato": "SEED-002",
            "timestamp_iso": (ref - timedelta(days=2, hours=2)).isoformat(),
            "id_ponto": "ECO_02",
            "local_padronizado": "Praça Primeiro de Maio",
            "bairro": "Olaria",
            "distrito_oficial": "1º Distrito - Sede",
            "status_reportado": "Transbordando / Sem coleta",
            "contexto_sazonal": get_seasonal_context(ref - timedelta(days=2), "Fluxo Intenso de Fim de Semana"),
            "observacao": "Volume de embalagens acima da boca do Ecoponto de 2.500 L.",
            "analise_ia_resumo": "Saturação compatível com alta densidade populacional de Olaria.",
            "fonte_relato": "Auditoria Inicial / Demo",
        },
        {
            "id_relato": "SEED-003",
            "timestamp_iso": (ref - timedelta(days=3)).isoformat(),
            "id_ponto": "PEV_14",
            "local_padronizado": "Subprefeitura de Lumiar",
            "bairro": "Lumiar",
            "distrito_oficial": "5º Distrito - Lumiar",
            "status_reportado": "Reciclável Limpo",
            "contexto_sazonal": get_seasonal_context(ref - timedelta(days=3), "Feriado / Fluxo Turístico"),
            "observacao": "Garrafas PET, latas e vidros inteiros bem separados.",
            "analise_ia_resumo": "Boa adesão comunitária na UTP Rio Macaé.",
            "fonte_relato": "Auditoria Inicial / Demo",
        },
        {
            "id_relato": "SEED-004",
            "timestamp_iso": (ref - timedelta(days=10)).isoformat(),
            "id_ponto": "ECO_06",
            "local_padronizado": "Praça Lafayette Bravo",
            "bairro": "Conselheiro Paulino",
            "distrito_oficial": "6º Distrito - Conselheiro Paulino",
            "status_reportado": "Descaracterizado / Lixo Comum",
            "contexto_sazonal": get_seasonal_context(ref - timedelta(days=10)),
            "observacao": "Registro anterior ao ciclo semanal (>7 dias) — expirado automaticamente pelo TTL.",
            "analise_ia_resumo": "Histórico mantido para diagnóstico; ponto aguarda nova verificação.",
            "fonte_relato": "Auditoria Inicial / Demo",
        },
    ]
    df = pd.DataFrame(seed, columns=RELATOS_COLUMNS)
    df.to_csv(relatos_path, index=False)
    return df


def analyze_pev_photo_in_memory(
    image_bytes: bytes,
    mime_type: str = "image/jpeg",
    calls_used_in_session: int = 0,
) -> dict[str, Any]:
    """Analisa foto de um PEV/Ecoponto em memória (LGPD: não grava imagem em disco)."""
    api_key = get_gemini_api_key()
    if not api_key:
        return {
            "status_sugerido": None,
            "resumo": "Modo offline (sem GEMINI_API_KEY): foto descartada da memória; utilize a classificação manual.",
            "gemini_called": False,
        }
    if calls_used_in_session >= MAX_GEMINI_CALLS_SESSION:
        return {
            "status_sugerido": None,
            "resumo": f"Limite de {MAX_GEMINI_CALLS_SESSION} análises IA/sessão atingido; utilize a classificação manual.",
            "gemini_called": False,
        }

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        prompt = (
            "Você está auditando um Ponto de Entrega Voluntária (PEV) ou Ecoponto de Nova Friburgo. "
            "Avalie APENAS o equipamento e os resíduos visíveis (ignore qualquer pessoa/veículo por LGPD). "
            "Responda em JSON estrito com chaves 'status_sugerido' e 'resumo' (até 220 caracteres). "
            f"'status_sugerido' deve ser exatamente um de: {STATUS_AUDITORIA_OPCOES}."
        )
        response = client.models.generate_content(
            model=DEFAULT_GEMINI_MODEL,
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                prompt,
            ],
            config=types.GenerateContentConfig(
                temperature=0.1,
                response_mime_type="application/json",
            ),
        )
        data = json.loads(response.text)
        status = data.get("status_sugerido")
        if status not in STATUS_AUDITORIA_OPCOES:
            status = None
        return {
            "status_sugerido": status,
            "resumo": str(data.get("resumo", "Análise visual concluída sem retenção da imagem.")),
            "gemini_called": True,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "status_sugerido": None,
            "resumo": f"Não foi possível analisar a imagem ({type(exc).__name__}); classificação manual mantida.",
            "gemini_called": False,
        }


def register_field_report(
    id_ponto: str,
    local_padronizado: str,
    bairro: str,
    distrito_oficial: str,
    status_reportado: str,
    evento_climatico: str = "Normal",
    observacao: str = "",
    analise_ia_resumo: str = "",
    fonte_relato: str = "Relato Cidadão",
    timestamp: datetime | None = None,
    relatos_path: Path = RELATOS_CAMPO_CSV,
) -> dict[str, Any]:
    """Registra um novo relato participativo em relatos_campo.csv."""
    if status_reportado not in STATUS_AUDITORIA_OPCOES:
        raise ValueError(
            f"Status inválido '{status_reportado}'. Opções: {STATUS_AUDITORIA_OPCOES}"
        )

    ensure_reports_file(relatos_path)
    ts = timestamp or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    record = {
        "id_relato": f"REL-{uuid.uuid4().hex[:8].upper()}",
        "timestamp_iso": ts.isoformat(),
        "id_ponto": id_ponto,
        "local_padronizado": local_padronizado,
        "bairro": bairro,
        "distrito_oficial": distrito_oficial,
        "status_reportado": status_reportado,
        "contexto_sazonal": get_seasonal_context(ts, evento_extra=evento_climatico),
        "observacao": (observacao or "").strip()[:300],
        "analise_ia_resumo": (analise_ia_resumo or "").strip()[:300],
        "fonte_relato": fonte_relato,
    }
    pd.DataFrame([record], columns=RELATOS_COLUMNS).to_csv(
        relatos_path, mode="a", header=False, index=False
    )
    return record


def get_current_pev_statuses(
    pevs_df: pd.DataFrame,
    now: datetime | None = None,
    ttl_days: int = TTL_DIAS_RELATO,
    relatos_path: Path = RELATOS_CAMPO_CSV,
) -> pd.DataFrame:
    """Hidrata os 27 pontos com o status vigente respeitando expiração automática de 7 dias."""
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)

    relatos_df = ensure_reports_file(relatos_path, now=ref)
    result = pevs_df.copy()
    result["status_atual"] = STATUS_EXPIRADO_PADRAO
    result["ultimo_relato_em"] = ""
    result["contexto_sazonal"] = ""
    result["dias_desde_relato"] = None
    result["ttl_expirado"] = False
    result["relato_ativo"] = False

    if relatos_df.empty:
        return result

    relatos_df = relatos_df.copy()
    relatos_df["ts_parsed"] = pd.to_datetime(
        relatos_df["timestamp_iso"], format="ISO8601", utc=True, errors="coerce"
    )
    relatos_df = relatos_df.dropna(subset=["ts_parsed"]).sort_values("ts_parsed", ascending=False)
    latest_by_point = relatos_df.drop_duplicates(subset=["id_ponto"], keep="first").set_index("id_ponto")

    ttl_delta = timedelta(days=ttl_days)
    for idx, row in result.iterrows():
        pid = row["id_ponto"]
        if pid not in latest_by_point.index:
            continue
        rep = latest_by_point.loc[pid]
        age = ref - rep["ts_parsed"].to_pydatetime()
        age_days = round(age.total_seconds() / 86400.0, 2)
        result.at[idx, "ultimo_relato_em"] = rep["timestamp_iso"]
        result.at[idx, "contexto_sazonal"] = str(rep["contexto_sazonal"])
        result.at[idx, "dias_desde_relato"] = age_days

        if age <= ttl_delta:
            result.at[idx, "status_atual"] = str(rep["status_reportado"])
            result.at[idx, "ttl_expirado"] = False
            result.at[idx, "relato_ativo"] = True
        else:
            result.at[idx, "status_atual"] = STATUS_EXPIRADO_PADRAO
            result.at[idx, "ttl_expirado"] = True
            result.at[idx, "relato_ativo"] = False

    return result
