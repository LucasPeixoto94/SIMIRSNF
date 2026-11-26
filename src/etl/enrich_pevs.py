"""ETL Geoespacial dos 27 PEVs e Ecopontos de Nova Friburgo (Modo File-First).

Calcula distâncias métricas em SIRGAS 2000 / UTM 23S (EPSG:31983) até a Usina de
Triagem de Córrego Dantas com fator de tortuosidade serrana (1,38x), consulta
altimetria via Open-Elevation com timeout curto e fallback hipsométrico local,
gera `data/processed/pevs_enriquecidos.geojson` (EPSG:4326) e a matriz dos 8
Distritos Oficiais em `data/processed/diagnostico_distritos.parquet`.
"""

from __future__ import annotations

import logging
from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests
from shapely.geometry import Point

from src.config import (
    ALTITUDE_FALLBACK_BAIRRO_M,
    CICLOS_MES_2X_SEMANA,
    CRS_GEOGRAPHIC,
    CRS_METRIC,
    DATA_PROCESSED_DIR,
    DENSIDADE_APARENTE_KG_L,
    DIAGNOSTICO_DISTRITOS_PARQUET,
    DISTRITOS_OFICIAIS,
    ENRICHED_PEVS_GEOJSON,
    FATOR_TORTUOSIDADE_SERRANA,
    RAW_PEVS_CSV,
    STATUS_EXPIRADO_PADRAO,
    USINA_CORREGO_DANTAS,
)

logger = logging.getLogger(__name__)

OPEN_ELEVATION_URL = "https://api.open-elevation.com/api/v1/lookup"
OFERTA_TOTAL_SECOS_EBMA_T_MES = 2314.71  # 33,60% de 6.889,03 t/mês


def fetch_elevations_with_fallback(
    df: pd.DataFrame,
    timeout_seconds: float = 4.0,
) -> tuple[list[float], float, str]:
    """Consulta Open-Elevation em lote único; cai no fallback hipsométrico se offline."""
    district_alt_map = {d["distrito_oficial"]: d["altitude_ref_m"] for d in DISTRITOS_OFICIAIS}

    fallback_elevations: list[float] = []
    for _, row in df.iterrows():
        alt = ALTITUDE_FALLBACK_BAIRRO_M.get(
            str(row["bairro"]),
            district_alt_map.get(str(row["distrito_oficial"]), 850.0),
        )
        fallback_elevations.append(float(alt))

    usina_alt_fallback = float(USINA_CORREGO_DANTAS["altitude_fallback_m"])

    locations = [
        {"latitude": float(row["latitude"]), "longitude": float(row["longitude"])}
        for _, row in df.iterrows()
    ]
    locations.append(
        {
            "latitude": float(USINA_CORREGO_DANTAS["latitude"]),
            "longitude": float(USINA_CORREGO_DANTAS["longitude"]),
        }
    )

    try:
        resp = requests.post(
            OPEN_ELEVATION_URL,
            json={"locations": locations},
            timeout=timeout_seconds,
        )
        resp.raise_for_status()
        results = resp.json().get("results", [])
        if len(results) == len(locations) and all("elevation" in r for r in results):
            point_elevs = [float(r["elevation"]) for r in results[:-1]]
            usina_elev = float(results[-1]["elevation"])
            return point_elevs, usina_elev, "open-elevation"
    except Exception as exc:  # noqa: BLE001
        logger.info("Open-Elevation indisponível (%s); usando fallback hipsométrico local.", exc)

    return fallback_elevations, usina_alt_fallback, "fallback_hipsometrico_local"


def validate_seed_dataset(df: pd.DataFrame) -> None:
    """Garante integridade exata da base semente auditada (27 locais, 31 equip., 41.500 L)."""
    if len(df) != 27:
        raise ValueError(f"Esperados 27 locais auditados, encontrados {len(df)}.")
    total_equip = int(df["quantidade_equipamentos"].sum())
    total_litros = int(df["capacidade_total_litros"].sum())
    if total_equip != 31 or total_litros != 41_500:
        raise ValueError(
            f"Totais da semente divergentes: {total_equip} equipamentos / {total_litros} L "
            "(esperado: 31 / 41.500 L)."
        )


def build_district_matrix(pevs_gdf: gpd.GeoDataFrame) -> pd.DataFrame:
    """Consolida o diagnóstico territorial dos 8 Distritos Oficiais e 3 UTPs."""
    total_pop_2022 = sum(d["populacao_ibge_2022"] for d in DISTRITOS_OFICIAIS)
    total_litros_mun = float(pevs_gdf["capacidade_total_litros"].sum())

    rows: list[dict] = []
    for dist_info in DISTRITOS_OFICIAIS:
        dist_name = dist_info["distrito_oficial"]
        sub = pevs_gdf[pevs_gdf["distrito_oficial"] == dist_name]
        sub_pub = sub[sub["publico_aberto"]]

        qtd_locais = int(len(sub))
        qtd_locais_pub = int(len(sub_pub))
        qtd_equip = int(sub["quantidade_equipamentos"].sum()) if qtd_locais else 0
        qtd_ecopontos = int((sub["tipo_estrutura"] == "Ecoponto (2500L)").sum()) if qtd_locais else 0
        qtd_pevs = qtd_locais - qtd_ecopontos
        cap_total_l = int(sub["capacidade_total_litros"].sum()) if qtd_locais else 0
        cap_pub_l = int(sub_pub["capacidade_total_litros"].sum()) if qtd_locais_pub else 0
        cap_t_mes = round(float(sub["capacidade_t_mes_2x_sem"].sum()) if qtd_locais else 0.0, 3)

        pop_2022 = int(dist_info["populacao_ibge_2022"])
        pop_2026 = int(dist_info["populacao_pmgirs_2026"])
        oferta_secos = round(OFERTA_TOTAL_SECOS_EBMA_T_MES * (pop_2022 / total_pop_2022), 2)
        cobertura_l_mil_hab = round((cap_total_l / pop_2022) * 1000.0, 2) if pop_2022 else 0.0
        cobertura_pub_l_mil_hab = round((cap_pub_l / pop_2022) * 1000.0, 2) if pop_2022 else 0.0
        pct_cap_mun = round((cap_total_l / total_litros_mun) * 100.0, 2) if total_litros_mun else 0.0
        dist_media = round(float(sub["dist_viaria_estimada_km"].mean()), 2) if qtd_locais else None
        alt_media = (
            round(float(sub["altitude_m"].mean()), 1)
            if qtd_locais
            else float(dist_info["altitude_ref_m"])
        )

        if cap_total_l == 0:
            classificacao = "Deserto Total"
        elif cap_pub_l == 0:
            classificacao = "Deserto Público (Apenas Restrito)"
        elif cobertura_pub_l_mil_hab < 160.0:
            classificacao = "Subatendido Crítico"
        elif cobertura_pub_l_mil_hab < 260.0:
            classificacao = "Subatendido"
        else:
            classificacao = "Atendimento Relativo (Saturado)"

        rows.append(
            {
                "distrito_oficial": dist_name,
                "utp_bacia_predominante": dist_info["utp_bacia_predominante"],
                "populacao_ibge_2022": pop_2022,
                "populacao_pmgirs_2026": pop_2026,
                "qtd_locais": qtd_locais,
                "qtd_locais_publicos": qtd_locais_pub,
                "qtd_ecopontos": qtd_ecopontos,
                "qtd_pevs": qtd_pevs,
                "qtd_equipamentos": qtd_equip,
                "capacidade_total_litros": cap_total_l,
                "capacidade_publica_litros": cap_pub_l,
                "percentual_capacidade_municipal": pct_cap_mun,
                "capacidade_t_mes_2x_sem": cap_t_mes,
                "oferta_secos_t_mes": oferta_secos,
                "cobertura_litros_por_mil_hab": cobertura_l_mil_hab,
                "cobertura_publica_litros_por_mil_hab": cobertura_pub_l_mil_hab,
                "dist_media_usina_km": dist_media,
                "altitude_media_m": alt_media,
                "classificacao_cobertura": classificacao,
            }
        )

    return pd.DataFrame(rows)


def run_etl(
    raw_csv_path: Path = RAW_PEVS_CSV,
    output_geojson_path: Path = ENRICHED_PEVS_GEOJSON,
    output_parquet_path: Path = DIAGNOSTICO_DISTRITOS_PARQUET,
    skip_external_elevation: bool = False,
) -> tuple[gpd.GeoDataFrame, pd.DataFrame]:
    """Executa o pipeline completo de enriquecimento geoespacial e exporta os artefatos."""
    DATA_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(raw_csv_path)
    validate_seed_dataset(df)

    # Cria GeoDataFrame em EPSG:4326 e projeta para SIRGAS 2000 / UTM 23S (EPSG:31983)
    geometry = [Point(lon, lat) for lon, lat in zip(df["longitude"], df["latitude"])]
    gdf = gpd.GeoDataFrame(df.copy(), geometry=geometry, crs=CRS_GEOGRAPHIC)
    gdf_utm = gdf.to_crs(CRS_METRIC)

    usina_geom_utm = (
        gpd.GeoSeries(
            [Point(USINA_CORREGO_DANTAS["longitude"], USINA_CORREGO_DANTAS["latitude"])],
            crs=CRS_GEOGRAPHIC,
        )
        .to_crs(CRS_METRIC)
        .iloc[0]
    )

    dist_euclid_km = gdf_utm.geometry.distance(usina_geom_utm) / 1000.0
    gdf["dist_euclidiana_km"] = dist_euclid_km.round(3)
    gdf["dist_viaria_estimada_km"] = (dist_euclid_km * FATOR_TORTUOSIDADE_SERRANA).round(3)
    gdf["dist_ida_volta_km"] = (gdf["dist_viaria_estimada_km"] * 2.0).round(3)

    if skip_external_elevation:
        elevs, usina_alt, fonte_alt = fetch_elevations_with_fallback(df, timeout_seconds=0.001)
    else:
        elevs, usina_alt, fonte_alt = fetch_elevations_with_fallback(df, timeout_seconds=4.0)

    gdf["altitude_m"] = [round(e, 1) for e in elevs]
    gdf["desnivel_usina_m"] = [round(e - usina_alt, 1) for e in elevs]
    gdf["fonte_altimetria"] = fonte_alt

    # Classificação de acesso e capacidade volumétrica real
    gdf["publico_aberto"] = gdf["acesso"].eq("Público Aberto")
    gdf["capacidade_kg_ciclo"] = (gdf["capacidade_total_litros"] * DENSIDADE_APARENTE_KG_L).round(2)
    gdf["capacidade_t_mes_2x_sem"] = (
        (gdf["capacidade_kg_ciclo"] / 1000.0) * CICLOS_MES_2X_SEMANA
    ).round(4)
    gdf["url_google_maps"] = [
        f"https://www.google.com/maps/dir/?api=1&destination={lat:.6f},{lon:.6f}"
        for lat, lon in zip(gdf["latitude"], gdf["longitude"])
    ]

    # Campos padrão de status TTL (hidratados dinamicamente em tempo real pelo pev_auditor)
    gdf["status_atual"] = STATUS_EXPIRADO_PADRAO
    gdf["ultimo_relato_em"] = ""
    gdf["contexto_sazonal"] = ""
    gdf["ttl_dias_validade"] = 7

    # Exporta em EPSG:4326 para compatibilidade direta com Folium e PostGIS
    gdf.to_crs(CRS_GEOGRAPHIC).to_file(output_geojson_path, driver="GeoJSON")

    distritos_df = build_district_matrix(gdf)
    distritos_df.to_parquet(output_parquet_path, index=False)

    return gdf, distritos_df


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
    pevs_gdf, dist_df = run_etl()
    print(
        f"ETL concluído: {len(pevs_gdf)} pontos enriquecidos "
        f"({int(pevs_gdf['capacidade_total_litros'].sum())} L totais | "
        f"{int(pevs_gdf['publico_aberto'].sum())} públicos abertos) e "
        f"{len(dist_df)} distritos salvos em {DATA_PROCESSED_DIR}."
    )
