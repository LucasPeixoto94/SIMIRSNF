"""Testes automatizados da Landing Page Scrapp + API unificada (web/api.py)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

from src.etl.build_unified_points import DIRETORIO_INICIATIVAS_JSON, PONTOS_UNIFICADOS_GEOJSON
from web.api import DEMANDA_CIDADA_CSV, SUGESTOES_COMUNIDADE_CSV, app

client = TestClient(app)


def test_landing_and_dados_pages() -> None:
    resp_home = client.get("/")
    assert resp_home.status_code == 200
    assert "text/html" in resp_home.headers["content-type"]
    assert "Saiba o que fazer com seu resíduo em Nova Friburgo." in resp_home.text

    resp_dados = client.get("/dados")
    assert resp_dados.status_code == 200
    assert "text/html" in resp_dados.headers["content-type"]
    assert "Raio-X da reciclagem em Nova Friburgo" in resp_dados.text


def test_unified_points_endpoint_and_filters() -> None:
    assert PONTOS_UNIFICADOS_GEOJSON.exists()
    assert DIRETORIO_INICIATIVAS_JSON.exists()

    resp = client.get("/api/points")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_directory"] == 53
    assert data["total"] >= 21
    assert all(p["restrito"] is False for p in data["points"])
    assert all("whatsapp_url" in p for p in data["points"])

    resp_high = client.get("/api/points?only_high_trust=true")
    assert resp_high.status_code == 200
    assert all(p["alta_confianca"] is True for p in resp_high.json()["points"])

    resp_elec = client.get("/api/points?categoria=eletronicos")
    assert resp_elec.status_code == 200
    for pt in resp_elec.json()["points"]:
        assert "eletro" in pt["categoria_principal"].lower() or "eletronicos" in pt["tags_residuos"].lower()


def test_ask_endpoint_crosses_unified_points_and_logs_demand() -> None:
    # Caso 1: Eletrônicos -> Reciclotron / UFF
    resp_elec = client.post(
        "/api/ask",
        data={"query_text": "celular velho", "bairro": "Centro"},
    )
    assert resp_elec.status_code == 200
    payload_elec = resp_elec.json()
    assert "Reciclotron" in payload_elec["result"]["destino_unificado"]
    assert "wa.me" in payload_elec["result"]["whatsapp_url"]
    assert len(payload_elec["recommended_points"]) >= 1

    # Caso 2: Caixa de pizza engordurada -> Lixo Comum / Rejeito
    resp_rej = client.post(
        "/api/ask",
        data={"query_text": "caixa de pizza engordurada", "bairro": "Olaria"},
    )
    assert resp_rej.status_code == 200
    assert "Rejeito" in resp_rej.json()["result"]["destino_unificado"]

    # Verifica gravação de demanda reprimida
    assert DEMANDA_CIDADA_CSV.exists()
    df_dem = pd.read_csv(DEMANDA_CIDADA_CSV)
    assert list(df_dem.columns) == [
        "timestamp",
        "item_consultado",
        "categoria_detectada",
        "bairro",
        "encontrou_ponto_no_bairro",
    ]
    assert len(df_dem) >= 2


def test_suggest_point_saves_to_community_csv(tmp_path: Path, monkeypatch) -> None:
    tmp_csv = tmp_path / "sugestoes_comunidade_test.csv"
    monkeypatch.setattr("web.api.SUGESTOES_COMUNIDADE_CSV", tmp_csv)

    resp = client.post(
        "/api/suggest-point",
        json={
            "nome_local": "Associação de Moradores de Riograndina",
            "endereco": "Praça Central, 10",
            "bairro": "Riograndina",
            "residuos": "Vidro e óleo de cozinha",
            "observacao": "Recebe aos sábados pela manhã",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["suggestion"]["status"] == "Pendente Verificação"
    assert tmp_csv.exists()
    df = pd.read_csv(tmp_csv)
    assert len(df) == 1
    assert df.iloc[0]["bairro"] == "Riograndina"


def test_dashboard_overview_and_card_png() -> None:
    resp_ov = client.get("/api/dashboard/overview?cenario=EBMA")
    assert resp_ov.status_code == 200
    ov = resp_ov.json()
    assert len(ov["distritos"]) == 8
    assert len(ov["sugestoes"]) == 8

    resp_png = client.get("/api/points/ECO_01/card.png")
    assert resp_png.status_code == 200
    assert resp_png.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_v11_autocomplete_component_breakdown_demand_and_partner_audit(tmp_path: Path, monkeypatch) -> None:
    # 1. Autocomplete instantâneo nos 50 itens locais
    resp_ac = client.get("/api/items/suggestions?q=pizza")
    assert resp_ac.status_code == 200
    sug = resp_ac.json()["suggestions"]
    assert len(sug) >= 1
    assert "pizza" in sug[0]["item"].lower()

    # 2. Decomposição peça por peça para caixa de pizza
    resp_pizza = client.post("/api/ask", data={"query_text": "caixa de pizza engordurada", "bairro": "Centro"})
    assert resp_pizza.status_code == 200
    comps = resp_pizza.json()["result"]["componentes"]
    assert len(comps) == 2

    # 3. Feedback transparente de demanda reprimida para bairro descoberto (Riograndina)
    resp_rio = client.post("/api/ask", data={"query_text": "garrafa pet", "bairro": "Riograndina"})
    assert resp_rio.status_code == 200
    assert resp_rio.json()["encontrou_ponto_no_bairro"] is False
    assert "Riograndina" in resp_rio.json()["result"]["demanda_feedback"]

    # 4. Verificação rápida (TTL 7d) habilitada também para pontos parceiros (ex.: REC_01 / ESP_01)
    tmp_rel = tmp_path / "relatos_partner_test.csv"
    monkeypatch.setattr("web.api.RELATOS_CAMPO_CSV", tmp_rel)
    resp_audit = client.post(
        "/api/audit/reports",
        json={
            "id_ponto": "ESP_01",
            "status_reportado": "Reciclável Limpo",
            "evento_climatico": "Normal",
            "observacao": "SustentARP recebendo vidro normalmente.",
        },
    )
    assert resp_audit.status_code == 201
    assert resp_audit.json()["report"]["id_ponto"] == "ESP_01"
