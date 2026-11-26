"""Configurações centrais e constantes oficiais do Observatório SIMIRS Nova Friburgo."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

# Diretórios do projeto
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
DATA_RAW_DIR = DATA_DIR / "raw"
DATA_PROCESSED_DIR = DATA_DIR / "processed"

# Arquivos File-First (portáteis e versionados em data/processed/)
RAW_PEVS_CSV = DATA_RAW_DIR / "pevs_nova_friburgo.csv"
ENRICHED_PEVS_GEOJSON = DATA_PROCESSED_DIR / "pevs_enriquecidos.geojson"
DIAGNOSTICO_DISTRITOS_PARQUET = DATA_PROCESSED_DIR / "diagnostico_distritos.parquet"
SUGESTOES_NOVOS_PEVS_GEOJSON = DATA_PROCESSED_DIR / "sugestoes_novos_pevs.geojson"
RELATOS_CAMPO_CSV = DATA_PROCESSED_DIR / "relatos_campo.csv"
TELEMETRIA_DUVIDAS_CSV = DATA_PROCESSED_DIR / "telemetria_duvidas.csv"

# Carrega .env se existir na raiz
load_dotenv(ROOT_DIR / ".env")

# Sistemas de Referência Espacial
CRS_GEOGRAPHIC = "EPSG:4326"
CRS_METRIC = "EPSG:31983"  # SIRGAS 2000 / UTM Zone 23S

# Usina de Triagem / Aterro Sanitário de Córrego Dantas (RJ-130, Km 63)
USINA_CORREGO_DANTAS = {
    "nome": "Usina de Triagem / Aterro de Córrego Dantas",
    "endereco": "Rodovia RJ-130, Km 63 - Córrego Dantas, Nova Friburgo/RJ",
    "latitude": -22.266078,
    "longitude": -42.564644,
    "altitude_fallback_m": 795.0,
    "esteiras": 1,
    "prensas": 3,
    "colaboradores": 5,
}

# Parâmetros logísticos e operacionais oficiais
FATOR_TORTUOSIDADE_SERRANA = 1.38
DENSIDADE_APARENTE_KG_L = 0.06  # 60 kg/m³
CICLOS_MES_POR_FREQUENCIA_SEMANAL = 4.33  # 52 semanas / 12 meses
CICLOS_MES_2X_SEMANA = 8.66

# Regras de governança, TTL e cota de IA
TTL_DIAS_RELATO = 7
MAX_GEMINI_CALLS_SESSION = 15
DEFAULT_GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
DATA_ULTIMA_VERIFICACAO = "2026-11-26"

# Status oficiais do Auditor Participativo
STATUS_AUDITORIA_OPCOES = [
    "Reciclável Limpo",
    "Contaminação Leve",
    "Descaracterizado / Lixo Comum",
    "Transbordando / Sem coleta",
]
STATUS_EXPIRADO_PADRAO = "Aguardando verificação"

# Referência oficial dos 8 Distritos de Nova Friburgo
# Distribuição demográfica compatível com Censo IBGE 2022 (189.939 hab) e Projeção PMGIRS 2026 (191.316 hab)
DISTRITOS_OFICIAIS = [
    {
        "distrito_oficial": "1º Distrito - Sede",
        "utp_bacia_predominante": "UTP Rio Bengalas",
        "populacao_ibge_2022": 111_580,
        "populacao_pmgirs_2026": 112_389,
        "altitude_ref_m": 855.0,
    },
    {
        "distrito_oficial": "2º Distrito - Riograndina",
        "utp_bacia_predominante": "UTP Rio Grande",
        "populacao_ibge_2022": 12_950,
        "populacao_pmgirs_2026": 13_044,
        "altitude_ref_m": 760.0,
    },
    {
        "distrito_oficial": "3º Distrito - Campo do Coelho",
        "utp_bacia_predominante": "UTP Rio Grande",
        "populacao_ibge_2022": 11_480,
        "populacao_pmgirs_2026": 11_563,
        "altitude_ref_m": 1_055.0,
    },
    {
        "distrito_oficial": "4º Distrito - Amparo",
        "utp_bacia_predominante": "UTP Rio Bengalas",
        "populacao_ibge_2022": 4_920,
        "populacao_pmgirs_2026": 4_956,
        "altitude_ref_m": 890.0,
    },
    {
        "distrito_oficial": "5º Distrito - Lumiar",
        "utp_bacia_predominante": "UTP Rio Macaé",
        "populacao_ibge_2022": 5_680,
        "populacao_pmgirs_2026": 5_721,
        "altitude_ref_m": 695.0,
    },
    {
        "distrito_oficial": "6º Distrito - Conselheiro Paulino",
        "utp_bacia_predominante": "UTP Rio Bengalas",
        "populacao_ibge_2022": 32_140,
        "populacao_pmgirs_2026": 32_373,
        "altitude_ref_m": 835.0,
    },
    {
        "distrito_oficial": "7º Distrito - São Pedro da Serra",
        "utp_bacia_predominante": "UTP Rio Macaé",
        "populacao_ibge_2022": 4_390,
        "populacao_pmgirs_2026": 4_422,
        "altitude_ref_m": 725.0,
    },
    {
        "distrito_oficial": "8º Distrito - Mury",
        "utp_bacia_predominante": "UTP Rio Bengalas",
        "populacao_ibge_2022": 6_799,
        "populacao_pmgirs_2026": 6_848,
        "altitude_ref_m": 975.0,
    },
]

# Altimetria de referência serrana por bairro (fallback determinístico offline)
ALTITUDE_FALLBACK_BAIRRO_M = {
    "Centro": 846.0,
    "Olaria": 865.0,
    "Cônego": 912.0,
    "Vilage": 842.0,
    "Conselheiro Paulino": 835.0,
    "Chácara do Paraíso": 850.0,
    "Bela Vista": 885.0,
    "Perissê": 875.0,
    "Ypu": 860.0,
    "Fazenda Bela Vista": 895.0,
    "Nova Suíça": 910.0,
    "Tinguily": 872.0,
    "Córrego Dantas": 795.0,
    "Mury": 975.0,
    "Lumiar": 695.0,
    "São Pedro da Serra": 725.0,
    "Braunes": 895.0,
    "Ruy Sanglard": 840.0,
    "Parque Maria Teresa": 828.0,
    "Cardinot": 1_060.0,
}


def is_postgis_enabled() -> bool:
    """Retorna True somente se USE_POSTGIS estiver explicitamente ativado."""
    return os.getenv("USE_POSTGIS", "false").strip().lower() in {"1", "true", "yes", "sim"}


def get_gemini_api_key() -> str | None:
    """Retorna a chave da API Gemini se configurada e não vazia."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    return key if key else None


def get_seasonal_context(dt: datetime | None = None, evento_extra: str | None = None) -> str:
    """Determina o contexto sazonal/climático de Nova Friburgo (chuvas out-abr vs. estiagem)."""
    ref = dt or datetime.now(timezone.utc)
    if ref.month in (10, 11, 12, 1, 2, 3, 4):
        base = "Período Chuvoso Serrano (Out–Abr)"
    else:
        base = "Estiagem de Inverno (Mai–Set)"

    if evento_extra and evento_extra.strip() and evento_extra.strip().lower() != "normal":
        return f"{base} | {evento_extra.strip()}"
    return base
