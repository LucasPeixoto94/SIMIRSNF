"""Otimizador Espacial para Expansão da Rede de Ecopontos (Weighted K-Means).

Recomenda 8 novos Ecopontos de 2.500 L com bocais restritivos priorizando os
desertos territoriais de coleta seletiva de Nova Friburgo, utilizando métricas
em SIRGAS 2000 / UTM 23S (EPSG:31983), padronização de atributos e avaliação
de qualidade de clusterização (silhouette_score), exportando
`data/processed/sugestoes_novos_pevs.geojson`.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from src.config import (
    CICLOS_MES_2X_SEMANA,
    CRS_GEOGRAPHIC,
    CRS_METRIC,
    DATA_PROCESSED_DIR,
    DENSIDADE_APARENTE_KG_L,
    ENRICHED_PEVS_GEOJSON,
    FATOR_TORTUOSIDADE_SERRANA,
    SUGESTOES_NOVOS_PEVS_GEOJSON,
    USINA_CORREGO_DANTAS,
)

# Polos de demanda não atendidos (malha territorial dos 8 corredores prioritários)
# Cada corredor possui múltiplos subpolos residenciais/comerciais ponderados para Weighted K-Means
CANDIDATE_DEMAND_POLES = [
    # 1. Riograndina (2º Distrito — Deserto Total: 0 L)
    {
        "corredor": "Riograndina",
        "polo": "Centro de Riograndina (Praça / Eixo RJ-148)",
        "distrito_oficial": "2º Distrito - Riograndina",
        "utp_bacia": "UTP Rio Grande",
        "latitude": -22.248500,
        "longitude": -42.581200,
        "peso_demanda": 9.8,
        "justificativa": "Elimina o único Deserto Total do município (2º Distrito: 0 L instalados para ~13 mil hab).",
    },
    {
        "corredor": "Riograndina",
        "polo": "Riograndina — Banquete / Entrada Distrital",
        "distrito_oficial": "2º Distrito - Riograndina",
        "utp_bacia": "UTP Rio Grande",
        "latitude": -22.245100,
        "longitude": -42.578600,
        "peso_demanda": 6.5,
        "justificativa": "Atende eixo residencial e comercial de Riograndina.",
    },
    # 2. Conselheiro Paulino Norte (6º Distrito — alta densidade populacional)
    {
        "corredor": "Conselheiro Paulino Norte",
        "polo": "Conselheiro Paulino Norte (Jardim Califórnia / Prado)",
        "distrito_oficial": "6º Distrito - Conselheiro Paulino",
        "utp_bacia": "UTP Rio Bengalas",
        "latitude": -22.217900,
        "longitude": -42.526800,
        "peso_demanda": 9.2,
        "justificativa": "2º distrito mais populoso (~32 mil hab) com apenas 1 Ecoponto; desafoga Praça Lafayette Bravo.",
    },
    {
        "corredor": "Conselheiro Paulino Norte",
        "polo": "Conselheiro Paulino — São Jorge / Floresta",
        "distrito_oficial": "6º Distrito - Conselheiro Paulino",
        "utp_bacia": "UTP Rio Bengalas",
        "latitude": -22.221600,
        "longitude": -42.529500,
        "peso_demanda": 6.4,
        "justificativa": "Expande cobertura na zona norte adensada de Conselheiro Paulino.",
    },
    # 3. Olaria Sul (1º Distrito — bairro mais populoso da zona sul)
    {
        "corredor": "Olaria Sul",
        "polo": "Olaria Sul (Cônego/Olaria — Eixo Av. Júlio Antônio Thurler)",
        "distrito_oficial": "1º Distrito - Sede",
        "utp_bacia": "UTP Rio Bengalas",
        "latitude": -22.310600,
        "longitude": -42.544800,
        "peso_demanda": 8.9,
        "justificativa": "Desafoga o Ecoponto saturado da Praça Primeiro de Maio no bairro mais populoso da Sede.",
    },
    {
        "corredor": "Olaria Sul",
        "polo": "Olaria — Cascatinha / Acesso Sul",
        "distrito_oficial": "1º Distrito - Sede",
        "utp_bacia": "UTP Rio Bengalas",
        "latitude": -22.313400,
        "longitude": -42.542200,
        "peso_demanda": 6.0,
        "justificativa": "Cobre adensamento residencial da porção sul de Olaria.",
    },
    # 4. Duas Pedras / São Geraldo (1º Distrito — corredor norte)
    {
        "corredor": "Duas Pedras / São Geraldo",
        "polo": "Duas Pedras / São Geraldo (Eixo RJ-116 / Via Expressa)",
        "distrito_oficial": "1º Distrito - Sede",
        "utp_bacia": "UTP Rio Bengalas",
        "latitude": -22.257400,
        "longitude": -42.533900,
        "peso_demanda": 8.5,
        "justificativa": "Corredor populoso e de serviços entre Centro e Conselheiro Paulino sem Ecoponto público aberto.",
    },
    {
        "corredor": "Duas Pedras / São Geraldo",
        "polo": "São Geraldo — Eixo Comercial/Residencial",
        "distrito_oficial": "1º Distrito - Sede",
        "utp_bacia": "UTP Rio Bengalas",
        "latitude": -22.254200,
        "longitude": -42.531200,
        "peso_demanda": 5.8,
        "justificativa": "Atende demanda residencial do vetor norte da Sede.",
    },
    # 5. Ponte da Saudade / Varginha (1º Distrito — eixo sul/leste)
    {
        "corredor": "Ponte da Saudade / Varginha",
        "polo": "Ponte da Saudade / Varginha (Rotatória RJ-116)",
        "distrito_oficial": "1º Distrito - Sede",
        "utp_bacia": "UTP Rio Bengalas",
        "latitude": -22.309500,
        "longitude": -42.521800,
        "peso_demanda": 8.3,
        "justificativa": "Eixo de entrada sul da cidade e bairros residenciais sem nenhum ponto de entrega pública.",
    },
    {
        "corredor": "Ponte da Saudade / Varginha",
        "polo": "Varginha — Núcleo Urbano",
        "distrito_oficial": "1º Distrito - Sede",
        "utp_bacia": "UTP Rio Bengalas",
        "latitude": -22.305800,
        "longitude": -42.517900,
        "peso_demanda": 5.6,
        "justificativa": "Reduz deslocamento de moradores de Varginha e Ponte da Saudade.",
    },
    # 6. Amparo (4º Distrito — hoje 0 L públicos abertos)
    {
        "corredor": "Amparo",
        "polo": "Centro de Amparo (Praça Principal / Subprefeitura)",
        "distrito_oficial": "4º Distrito - Amparo",
        "utp_bacia": "UTP Rio Bengalas",
        "latitude": -22.275200,
        "longitude": -42.456500,
        "peso_demanda": 8.7,
        "justificativa": "4º Distrito hoje tem 0 L públicos abertos (apenas 1 PEV restrito em área rural).",
    },
    {
        "corredor": "Amparo",
        "polo": "Amparo — Acesso Urbano / Tiradentes",
        "distrito_oficial": "4º Distrito - Amparo",
        "utp_bacia": "UTP Rio Bengalas",
        "latitude": -22.278800,
        "longitude": -42.460800,
        "peso_demanda": 5.4,
        "justificativa": "Amplia acesso público no núcleo urbano do 4º Distrito.",
    },
    # 7. Campo do Coelho (3º Distrito — eixo agrícola RJ-130)
    {
        "corredor": "Campo do Coelho",
        "polo": "Campo do Coelho (Núcleo Urbano RJ-130 / Conquista)",
        "distrito_oficial": "3º Distrito - Campo do Coelho",
        "utp_bacia": "UTP Rio Grande",
        "latitude": -22.307800,
        "longitude": -42.637500,
        "peso_demanda": 8.6,
        "justificativa": "Distrito com ~11,5 mil hab e apenas 1 PEV de 1.000 L em Cardinot; estrategicamente próximo à RJ-130.",
    },
    {
        "corredor": "Campo do Coelho",
        "polo": "Campo do Coelho — Floricultura / Estrada Teresópolis-Friburgo",
        "distrito_oficial": "3º Distrito - Campo do Coelho",
        "utp_bacia": "UTP Rio Grande",
        "latitude": -22.303600,
        "longitude": -42.631200,
        "peso_demanda": 5.9,
        "justificativa": "Reforça a cobertura na UTP Rio Grande e reduz distância logística até Córrego Dantas.",
    },
    # 8. Corredor Mury / Lumiar (8º/5º Distritos — pressão turística e APA Macaé de Cima)
    {
        "corredor": "Corredor Mury / Lumiar",
        "polo": "Corredor Mury / Lumiar (Entroncamento RJ-142 — Estrada Serramar)",
        "distrito_oficial": "8º Distrito - Mury",
        "utp_bacia": "UTP Rio Macaé",
        "latitude": -22.353200,
        "longitude": -42.448600,
        "peso_demanda": 8.4,
        "justificativa": "Absorve picos de resíduos em feriados turísticos e protege nascentes da APA Macaé de Cima (UTP Rio Macaé).",
    },
    {
        "corredor": "Corredor Mury / Lumiar",
        "polo": "Stucky / Corredor Turístico RJ-142",
        "distrito_oficial": "8º Distrito - Mury",
        "utp_bacia": "UTP Rio Macaé",
        "latitude": -22.350400,
        "longitude": -42.456200,
        "peso_demanda": 5.5,
        "justificativa": "Complementa o corredor turístico entre Mury e Lumiar com bocal restritivo anti-lixo comum.",
    },
]


def run_spatial_optimizer(
    enriched_pevs_path: Path = ENRICHED_PEVS_GEOJSON,
    output_geojson_path: Path = SUGESTOES_NOVOS_PEVS_GEOJSON,
    n_clusters: int = 8,
) -> gpd.GeoDataFrame:
    """Executa Weighted K-Means em EPSG:31983 e exporta os 8 novos Ecopontos recomendados."""
    DATA_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    pevs_gdf = gpd.read_file(enriched_pevs_path)
    pevs_public_utm = pevs_gdf[pevs_gdf["publico_aberto"].astype(bool)].to_crs(CRS_METRIC)

    cand_df = pd.DataFrame(CANDIDATE_DEMAND_POLES)
    cand_gdf = gpd.GeoDataFrame(
        cand_df,
        geometry=[Point(lon, lat) for lon, lat in zip(cand_df["longitude"], cand_df["latitude"])],
        crs=CRS_GEOGRAPHIC,
    )
    cand_utm = cand_gdf.to_crs(CRS_METRIC)

    # Distância de cada subpolo candidato ao ponto público aberto mais próximo
    min_dists_km = [
        float(pevs_public_utm.geometry.distance(geom).min()) / 1000.0
        for geom in cand_utm.geometry
    ]
    cand_utm["dist_pev_publico_atual_km"] = np.round(min_dists_km, 2)
    cand_utm["x_utm"] = cand_utm.geometry.x
    cand_utm["y_utm"] = cand_utm.geometry.y

    # Peso composto: demanda territorial × fator de distância a pontos existentes
    sample_weights = (
        cand_utm["peso_demanda"].to_numpy(dtype=float)
        * (1.0 + np.clip(cand_utm["dist_pev_publico_atual_km"].to_numpy(dtype=float) / 10.0, 0.1, 1.5))
    )

    # Padronização de coordenadas espaciais métricas (boas práticas de ML)
    scaler = StandardScaler()
    features_scaled = scaler.fit_transform(cand_utm[["x_utm", "y_utm"]].to_numpy(dtype=float))

    model = KMeans(n_clusters=n_clusters, random_state=42, n_init=20)
    labels = model.fit_predict(features_scaled, sample_weight=sample_weights)
    sil_score = float(round(silhouette_score(features_scaled, labels), 4))
    cand_utm["cluster_id"] = labels
    cand_utm["peso_composto"] = sample_weights

    # Usina de Córrego Dantas em EPSG:31983 para cálculo logístico
    usina_utm = (
        gpd.GeoSeries(
            [Point(USINA_CORREGO_DANTAS["longitude"], USINA_CORREGO_DANTAS["latitude"])],
            crs=CRS_GEOGRAPHIC,
        )
        .to_crs(CRS_METRIC)
        .iloc[0]
    )

    suggestions: list[dict] = []
    for cid in range(n_clusters):
        cluster_pts = cand_utm[cand_utm["cluster_id"] == cid]
        # Centróide ponderado no espaço métrico UTM
        w = cluster_pts["peso_composto"].to_numpy(dtype=float)
        cx = float(np.average(cluster_pts["x_utm"], weights=w))
        cy = float(np.average(cluster_pts["y_utm"], weights=w))
        centroid_utm = Point(cx, cy)

        # Associa metadados do polo líder do cluster
        leader = cluster_pts.sort_values("peso_composto", ascending=False).iloc[0]
        dist_pev_km = float(pevs_public_utm.geometry.distance(centroid_utm).min()) / 1000.0
        dist_usina_km = float(centroid_utm.distance(usina_utm)) / 1000.0
        dist_viaria_km = dist_usina_km * FATOR_TORTUOSIDADE_SERRANA

        score_deficit = round(float(leader["peso_demanda"]) * 10.0 + min(dist_pev_km * 2.5, 25.0), 1)
        suggestions.append(
            {
                "polo_prioritario": str(leader["corredor"]),
                "local_sugerido": str(leader["polo"]),
                "distrito_oficial": str(leader["distrito_oficial"]),
                "utp_bacia": str(leader["utp_bacia"]),
                "tipo_estrutura": "Ecoponto (2500L) com Bocal Restritivo",
                "capacidade_total_litros": 2500,
                "capacidade_t_mes_2x_sem": round((2500 * DENSIDADE_APARENTE_KG_L / 1000.0) * CICLOS_MES_2X_SEMANA, 3),
                "score_deficit": score_deficit,
                "dist_pev_publico_atual_km": round(dist_pev_km, 2),
                "dist_viaria_usina_km": round(dist_viaria_km, 2),
                "silhouette_score_modelo": sil_score,
                "justificativa": str(leader["justificativa"]),
                "geometry": centroid_utm,
            }
        )

    sug_utm = gpd.GeoDataFrame(suggestions, crs=CRS_METRIC)
    sug_utm = sug_utm.sort_values("score_deficit", ascending=False).reset_index(drop=True)
    sug_utm["prioridade_rank"] = np.arange(1, len(sug_utm) + 1)
    sug_utm["id_sugestao"] = [f"SUG_{i:02d}" for i in sug_utm["prioridade_rank"]]

    sug_wgs = sug_utm.to_crs(CRS_GEOGRAPHIC)
    sug_wgs["latitude"] = sug_wgs.geometry.y.round(6)
    sug_wgs["longitude"] = sug_wgs.geometry.x.round(6)
    sug_wgs["url_google_maps"] = [
        f"https://www.google.com/maps/dir/?api=1&destination={lat:.6f},{lon:.6f}"
        for lat, lon in zip(sug_wgs["latitude"], sug_wgs["longitude"])
    ]

    ordered_cols = [
        "id_sugestao",
        "prioridade_rank",
        "polo_prioritario",
        "local_sugerido",
        "distrito_oficial",
        "utp_bacia",
        "tipo_estrutura",
        "capacidade_total_litros",
        "capacidade_t_mes_2x_sem",
        "score_deficit",
        "dist_pev_publico_atual_km",
        "dist_viaria_usina_km",
        "silhouette_score_modelo",
        "justificativa",
        "latitude",
        "longitude",
        "url_google_maps",
        "geometry",
    ]
    sug_wgs = sug_wgs[ordered_cols]
    sug_wgs.to_file(output_geojson_path, driver="GeoJSON")
    return sug_wgs


if __name__ == "__main__":
    gdf = run_spatial_optimizer()
    print(
        f"Otimização concluída: {len(gdf)} novos Ecopontos (2.500 L) recomendados "
        f"(silhouette={gdf['silhouette_score_modelo'].iloc[0]:.3f}) salvos em {SUGESTOES_NOVOS_PEVS_GEOJSON}."
    )
