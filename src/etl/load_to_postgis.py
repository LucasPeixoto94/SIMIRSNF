"""Carga futura dos artefatos File-First para PostGIS em Docker (Máquina Principal).

NÃO executa conexão com a porta 5432 quando USE_POSTGIS=false no .env.
Para ativar na máquina principal:
  1. Copie .env.example para .env e defina USE_POSTGIS=true
  2. Execute: docker compose up -d
  3. Execute: python -m src.etl.load_to_postgis
"""

from __future__ import annotations

import argparse
import os
import sys

import geopandas as gpd
import pandas as pd
from sqlalchemy import create_engine, text

from src.config import (
    CRS_GEOGRAPHIC,
    DIAGNOSTICO_DISTRITOS_PARQUET,
    ENRICHED_PEVS_GEOJSON,
    RELATOS_CAMPO_CSV,
    ROOT_DIR,
    SUGESTOES_NOVOS_PEVS_GEOJSON,
    TELEMETRIA_DUVIDAS_CSV,
    is_postgis_enabled,
)


def build_connection_url() -> str:
    """Monta a string de conexão SQLAlchemy para PostgreSQL/PostGIS."""
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "simirs_nova_friburgo")
    user = os.getenv("POSTGRES_USER", "simirs_user")
    password = os.getenv("POSTGRES_PASSWORD", "simirs_local_dev")
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"


def load_all_to_postgis(force: bool = False) -> None:
    """Carrega todas as camadas espaciais e tabulares para o banco PostGIS."""
    if not force and not is_postgis_enabled():
        print(
            "Modo portátil (File-First) ativo: USE_POSTGIS=false. "
            "Nenhuma conexão com a porta 5432 foi iniciada. "
            "Na máquina principal com Docker ativo, defina USE_POSTGIS=true no .env "
            "ou execute com --force."
        )
        return

    engine = create_engine(build_connection_url())
    schema_sql = (ROOT_DIR / "database" / "init" / "01_schema.sql").read_text(encoding="utf-8")

    with engine.begin() as conn:
        conn.execute(text(schema_sql))

    if ENRICHED_PEVS_GEOJSON.exists():
        pevs_gdf = gpd.read_file(ENRICHED_PEVS_GEOJSON).to_crs(CRS_GEOGRAPHIC)
        pevs_gdf = pevs_gdf.rename_geometry("geom")
        pevs_gdf.to_postgis("pevs_instalados", engine, if_exists="replace", index=False)
        print(f"Carregados {len(pevs_gdf)} registros em pevs_instalados.")

    if DIAGNOSTICO_DISTRITOS_PARQUET.exists():
        dist_df = pd.read_parquet(DIAGNOSTICO_DISTRITOS_PARQUET)
        dist_df.to_sql("diagnostico_distritos", engine, if_exists="replace", index=False)
        print(f"Carregados {len(dist_df)} registros em diagnostico_distritos.")

    if SUGESTOES_NOVOS_PEVS_GEOJSON.exists():
        sug_gdf = gpd.read_file(SUGESTOES_NOVOS_PEVS_GEOJSON).to_crs(CRS_GEOGRAPHIC)
        sug_gdf = sug_gdf.rename_geometry("geom")
        sug_gdf.to_postgis("sugestoes_novos_pevs", engine, if_exists="replace", index=False)
        print(f"Carregados {len(sug_gdf)} registros em sugestoes_novos_pevs.")

    if RELATOS_CAMPO_CSV.exists():
        rel_df = pd.read_csv(RELATOS_CAMPO_CSV)
        if not rel_df.empty:
            rel_df.to_sql("relatos_campo", engine, if_exists="replace", index=False)
            print(f"Carregados {len(rel_df)} registros em relatos_campo.")

    if TELEMETRIA_DUVIDAS_CSV.exists():
        tel_df = pd.read_csv(TELEMETRIA_DUVIDAS_CSV)
        if not tel_df.empty:
            tel_df.to_sql("telemetria_duvidas", engine, if_exists="replace", index=False)
            print(f"Carregados {len(tel_df)} registros em telemetria_duvidas.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Carrega bases SIMIRS para PostGIS.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Executa mesmo se USE_POSTGIS estiver como false no .env.",
    )
    args = parser.parse_args()
    try:
        load_all_to_postgis(force=args.force)
    except Exception as exc:  # noqa: BLE001
        print(f"Erro ao conectar/carregar no PostGIS: {exc}", file=sys.stderr)
        sys.exit(1)
