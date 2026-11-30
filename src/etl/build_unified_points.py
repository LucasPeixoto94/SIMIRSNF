"""ETL e Geocodificação da Base Unificada de Pontos de Descarte de Nova Friburgo.

Lê `data/raw/pontos_descarte_nova_friburgo_unificado.csv` (53 registros: EBMA,
Reciclotron/UFF, SustentARP, Reciclus, Farmácias, Organokits e Cooperativas/Empresas),
preserva intactas as 27 coordenadas auditadas da EBMA, geocodifica via Nominatim
(OpenStreetMap, 1 req/s, bounding box de Nova Friburgo/RJ) os pontos com endereço
específico pendente e exporta:
  - `data/processed/pontos_unificados.geojson` (pontos com coordenadas válidas)
  - `data/processed/diretorio_iniciativas.json` (todos os 53 registros)

Nunca inventa coordenadas: se o Nominatim não retornar resultado exato dentro da
bounding box de Nova Friburgo, o ponto permanece no diretório sem pino no mapa.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import time
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
import requests
from shapely.geometry import Point

from src.config import (
    CRS_GEOGRAPHIC,
    CRS_METRIC,
    DATA_PROCESSED_DIR,
    DATA_RAW_DIR,
    FATOR_TORTUOSIDADE_SERRANA,
    USINA_CORREGO_DANTAS,
)

logger = logging.getLogger(__name__)

UNIFIED_RAW_CSV = DATA_RAW_DIR / "pontos_descarte_nova_friburgo_unificado.csv"
PONTOS_UNIFICADOS_GEOJSON = DATA_PROCESSED_DIR / "pontos_unificados.geojson"
DIRETORIO_INICIATIVAS_JSON = DATA_PROCESSED_DIR / "diretorio_iniciativas.json"

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_USER_AGENT = "SIMIRS-NovaFriburgo/2.0 (ObservatorioReciclagemNF; https://github.com/LucasPeixoto94/SIMIRSNF)"

# Bounding box oficial aproximada do município de Nova Friburgo / RJ
NF_LAT_MIN, NF_LAT_MAX = -22.48, -22.12
NF_LON_MIN, NF_LON_MAX = -42.72, -42.22
NF_VIEWBOX = f"{NF_LON_MIN},{NF_LAT_MAX},{NF_LON_MAX},{NF_LAT_MIN}"


def _clean_str(val: Any) -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return ""
    s = str(val).strip()
    return "" if s.lower() == "nan" else s


def _clean_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return None


def _in_nova_friburgo_bbox(lat: float, lon: float) -> bool:
    return (NF_LAT_MIN <= lat <= NF_LAT_MAX) and (NF_LON_MIN <= lon <= NF_LON_MAX)


def _geocode_nominatim_query(
    query: str,
    session: requests.Session,
    timeout: float = 8.0,
) -> tuple[float, float] | None:
    """Consulta Nominatim restrita à bounding box de Nova Friburgo (respeitando 1 req/s)."""
    params = {
        "q": query,
        "format": "jsonv2",
        "limit": 3,
        "countrycodes": "br",
        "viewbox": NF_VIEWBOX,
        "bounded": 1,
    }
    try:
        resp = session.get(NOMINATIM_URL, params=params, timeout=timeout)
        resp.raise_for_status()
        results = resp.json()
        for item in results:
            lat = _clean_float(item.get("lat"))
            lon = _clean_float(item.get("lon"))
            if lat is not None and lon is not None and _in_nova_friburgo_bbox(lat, lon):
                return round(lat, 6), round(lon, 6)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Falha ao consultar Nominatim para '%s': %s", query, exc)
    return None


def geocode_pending_point(
    nome_local: str,
    endereco: str,
    bairro: str,
    session: requests.Session,
    rate_limit_seconds: float = 1.1,
) -> tuple[float, float] | None:
    """Tenta geocodificar um ponto específico via Nominatim sem inventar coordenadas."""
    import re

    clean_name = re.sub(r"\([^)]*\)", "", nome_local).strip()
    clean_name_parts = [p.strip() for p in re.split(r"[–—\-/]", clean_name) if len(p.strip()) >= 4]
    clean_addr_parts = [p.strip() for p in re.split(r"[–—\-]", endereco) if len(p.strip()) >= 4]

    candidates: list[str] = []
    if endereco and bairro and bairro.lower() != "a confirmar":
        candidates.append(f"{endereco}, {bairro}, Nova Friburgo, RJ, Brasil")
    if endereco:
        candidates.append(f"{endereco}, Nova Friburgo, RJ, Brasil")
    for part in clean_addr_parts:
        candidates.append(f"{part}, Nova Friburgo, RJ, Brasil")
    if clean_name:
        candidates.append(f"{clean_name}, Nova Friburgo, RJ, Brasil")
    for part in clean_name_parts:
        candidates.append(f"{part}, Nova Friburgo, RJ, Brasil")

    # Remove duplicatas preservando ordem
    unique_queries = list(dict.fromkeys(candidates))
    for q in unique_queries:
        coords = _geocode_nominatim_query(q, session=session)
        time.sleep(rate_limit_seconds)
        if coords is not None:
            return coords
    return None


def _build_whatsapp_text(row: dict[str, Any]) -> str:
    """Monta mensagem pronta e educada para compartilhar um ponto no WhatsApp."""
    nome = row["nome_local"]
    end = row["endereco"]
    bairro = row["bairro"]
    cat = row["categoria_principal"]
    iniciativa = row["iniciativa_parceira"]
    regras = row["regras_descarte"]
    maps_url = row.get("url_google_maps") or ""
    lines = [
        f"♻️ *Recicla Friburgo — Ponto de Descarte*",
        f"📍 *{nome}* ({bairro})",
        f"🏷️ Categoria: {cat} | Parceiro: {iniciativa}",
        f"📌 Endereço: {end}",
        f"✅ Como descartar: {regras}",
    ]
    if maps_url:
        lines.append(f"🗺️ Rota no Google Maps: {maps_url}")
    return "\n".join(lines)


def build_unified_dataset(
    raw_csv_path: Path = UNIFIED_RAW_CSV,
    output_geojson_path: Path = PONTOS_UNIFICADOS_GEOJSON,
    output_directory_json_path: Path = DIRETORIO_INICIATIVAS_JSON,
    skip_nominatim: bool = False,
    rate_limit_seconds: float = 1.1,
) -> tuple[gpd.GeoDataFrame, list[dict[str, Any]]]:
    """Processa a base unificada (53 registros), geocodifica pendentes e exporta artefatos."""
    DATA_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(raw_csv_path, encoding="utf-8-sig")

    # Reaproveita cache anterior de coordenadas já geocodificadas via Nominatim (evita chamadas repetidas)
    cached_coords: dict[str, tuple[float, float, str]] = {}
    if output_directory_json_path.exists():
        try:
            prev_payload = json.loads(output_directory_json_path.read_text(encoding="utf-8"))
            for item in prev_payload.get("items", []):
                pid = item.get("id_ponto")
                lat = _clean_float(item.get("latitude"))
                lon = _clean_float(item.get("longitude"))
                st_geo = _clean_str(item.get("status_georreferenciamento"))
                if pid and lat is not None and lon is not None and "Nominatim" in st_geo:
                    cached_coords[pid] = (lat, lon, st_geo)
        except Exception:  # noqa: BLE001
            pass

    session = requests.Session()
    session.headers.update({"User-Agent": NOMINATIM_USER_AGENT, "Accept-Language": "pt-BR,pt;q=0.9"})

    usina_utm = (
        gpd.GeoSeries(
            [Point(USINA_CORREGO_DANTAS["longitude"], USINA_CORREGO_DANTAS["latitude"])],
            crs=CRS_GEOGRAPHIC,
        )
        .to_crs(CRS_METRIC)
        .iloc[0]
    )

    records: list[dict[str, Any]] = []
    geocoded_rows: list[dict[str, Any]] = []

    for _, raw in df.iterrows():
        id_ponto = _clean_str(raw["id_ponto"])
        nome_local = _clean_str(raw["nome_local"])
        endereco = _clean_str(raw["endereco"])
        bairro = _clean_str(raw["bairro"])
        distrito = _clean_str(raw["distrito_oficial"])
        utp = _clean_str(raw["utp_bacia"])
        categoria = _clean_str(raw["categoria_principal"])
        tags_raw = _clean_str(raw["tags_residuos"])
        tags_list = [t.strip() for t in tags_raw.split("|") if t.strip()]
        tipo_estrutura = _clean_str(raw["tipo_estrutura"])
        nivel_confianca = _clean_str(raw["nivel_confianca_separacao"])
        acesso = _clean_str(raw["acesso"])
        exibir_padrao = _clean_str(raw["exibir_no_mapa_padrao"]).lower() in {"sim", "true", "1"}
        cap_litros = _clean_float(raw["capacidade_total_litros"])
        lat = _clean_float(raw["latitude"])
        lon = _clean_float(raw["longitude"])
        status_geo = _clean_str(raw["status_georreferenciamento"])
        iniciativa = _clean_str(raw["iniciativa_parceira"])
        regras = _clean_str(raw["regras_descarte"])
        horario = _clean_str(raw["horario_funcionamento"])
        contato = _clean_str(raw["contato_ou_referencia"])
        fonte_dado = _clean_str(raw["fonte_dado"])
        status_verificacao = _clean_str(raw["status_verificacao"])
        data_ref = _clean_str(raw["data_referencia"])

        # Preserva intactas as 27 coordenadas auditadas da EBMA
        if status_geo == "Auditado (EBMA)":
            pass
        elif status_geo == "Pendente Geocodificação" and (lat is None or lon is None):
            if id_ponto in cached_coords:
                lat, lon, status_geo = cached_coords[id_ponto]
            elif not skip_nominatim:
                found = geocode_pending_point(
                    nome_local=nome_local,
                    endereco=endereco,
                    bairro=bairro,
                    session=session,
                    rate_limit_seconds=rate_limit_seconds,
                )
                if found is not None:
                    lat, lon = found
                    status_geo = "Geocodificado (Nominatim OSM)"
                    logger.info("Geocodificado %s (%s): %s, %s", id_ponto, nome_local, lat, lon)
                else:
                    status_geo = "Pendente Geocodificação (Sem retorno Nominatim)"
                    logger.info("Sem retorno Nominatim para %s (%s); mantido no diretório.", id_ponto, nome_local)

        has_coords = lat is not None and lon is not None and _in_nova_friburgo_bbox(lat, lon)
        dist_euclid_km = None
        dist_viaria_km = None
        url_maps = ""

        if has_coords:
            pt_utm = gpd.GeoSeries([Point(lon, lat)], crs=CRS_GEOGRAPHIC).to_crs(CRS_METRIC).iloc[0]
            dist_euclid_km = round(float(pt_utm.distance(usina_utm)) / 1000.0, 2)
            dist_viaria_km = round(dist_euclid_km * FATOR_TORTUOSIDADE_SERRANA, 2)
            url_maps = f"https://www.google.com/maps/dir/?api=1&destination={lat:.6f},{lon:.6f}"

        is_restricted = "restrito" in acesso.lower() or "interno" in acesso.lower()
        is_high_trust = nivel_confianca.lower().startswith("alta")
        is_pev_attention = "atenção" in nivel_confianca.lower() or "atencao" in nivel_confianca.lower()

        rec: dict[str, Any] = {
            "id_ponto": id_ponto,
            "nome_local": nome_local,
            "local_padronizado": nome_local,
            "endereco": endereco,
            "bairro": bairro,
            "distrito_oficial": distrito,
            "utp_bacia": utp,
            "categoria_principal": categoria,
            "tags_residuos": tags_raw,
            "tags_lista": tags_list,
            "tipo_estrutura": tipo_estrutura,
            "nivel_confianca_separacao": nivel_confianca,
            "alta_confianca": is_high_trust,
            "pev_atencao": is_pev_attention,
            "acesso": acesso,
            "restrito": is_restricted,
            "publico_aberto": not is_restricted,
            "exibir_no_mapa_padrao": exibir_padrao,
            "capacidade_total_litros": int(cap_litros) if cap_litros is not None else None,
            "latitude": lat if has_coords else None,
            "longitude": lon if has_coords else None,
            "tem_coordenada": has_coords,
            "status_georreferenciamento": status_geo,
            "iniciativa_parceira": iniciativa,
            "regras_descarte": regras,
            "horario_funcionamento": horario,
            "contato_ou_referencia": contato,
            "fonte_dado": fonte_dado,
            "status_verificacao": status_verificacao,
            "data_referencia": data_ref,
            "dist_euclidiana_km": dist_euclid_km,
            "dist_viaria_estimada_km": dist_viaria_km,
            "url_google_maps": url_maps,
        }
        rec["whatsapp_share_text"] = _build_whatsapp_text(rec)
        records.append(rec)

        if has_coords:
            geo_rec = {k: v for k, v in rec.items() if k != "tags_lista"}
            geo_rec["geometry"] = Point(lon, lat)
            geocoded_rows.append(geo_rec)

    gdf = gpd.GeoDataFrame(geocoded_rows, crs=CRS_GEOGRAPHIC)
    gdf.to_file(output_geojson_path, driver="GeoJSON")

    summary = {
        "total_registros": len(records),
        "total_no_mapa": len(gdf),
        "total_sem_coordenada": len(records) - len(gdf),
        "por_categoria": pd.Series([r["categoria_principal"] for r in records]).value_counts().to_dict(),
        "items": records,
    }
    output_directory_json_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return gdf, records


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
    parser = argparse.ArgumentParser(description="Constrói a base unificada de pontos de descarte de Nova Friburgo.")
    parser.add_argument(
        "--skip-nominatim",
        action="store_true",
        help="Pula consultas externas ao Nominatim (útil para testes offline).",
    )
    args = parser.parse_args()
    geo, all_items = build_unified_dataset(skip_nominatim=args.skip_nominatim)
    print(
        f"Base unificada concluída: {len(all_items)} registros no diretório "
        f"({len(geo)} com coordenadas válidas no GeoJSON)."
    )
