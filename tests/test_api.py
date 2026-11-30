"""Testes automatizados da API REST FastAPI (web/api.py) do SIMIRS Nova Friburgo."""

from __future__ import annotations

from fastapi.testclient import TestClient

from web.api import app

client = TestClient(app)


def test_serve_index_html() -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "SIMIRS" in resp.text


def test_api_health() -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["mode"] == "file-first"
    assert data["total_points"] == 27
    assert data["public_open_points"] == 21
    assert data["local_dictionary_items"] == 50


def test_api_points_default_and_restricted() -> None:
    resp_pub = client.get("/api/points")
    assert resp_pub.status_code == 200
    pub_data = resp_pub.json()
    assert pub_data["total"] >= 21
    assert pub_data["total_directory"] == 53
    assert all(p["restrito"] is False for p in pub_data["points"])
    assert pub_data["usina"]["latitude"] == -22.266078

    resp_all = client.get("/api/points?include_restricted=true")
    assert resp_all.status_code == 200
    assert resp_all.json()["total"] == pub_data["total"] + 6


def test_api_classify_local_item() -> None:
    resp = client.post(
        "/api/classify",
        data={"query_text": "caixa de pizza engordurada", "bairro": "Centro"},
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["result"]["veredito"] == "Não vai — Rejeito"
    assert payload["recommended_points"] == []


def test_api_dashboard_overview_and_simulate() -> None:
    resp_ov = client.get("/api/dashboard/overview?cenario=EBMA")
    assert resp_ov.status_code == 200
    ov = resp_ov.json()
    assert ov["cenario_codigo"] == "EBMA"
    assert len(ov["distritos"]) == 8
    assert len(ov["sugestoes"]) == 8
    assert len(ov["discrepancies"]) >= 5

    resp_sim = client.get(
        "/api/dashboard/simulate?taxa_pureza=0.80&freq_semanal=3&novos_ecopontos=8&cenario=EBMA"
    )
    assert resp_sim.status_code == 200
    sim = resp_sim.json()
    assert sim["recuperado_liquido_t_mes"] > 12.0
    assert sim["familias_cadunico_formalizadas"] >= 1


def test_api_point_card_png_and_csv_export() -> None:
    resp_png = client.get("/api/points/ECO_01/card.png")
    assert resp_png.status_code == 200
    assert resp_png.headers["content-type"] == "image/png"
    assert resp_png.content[:8] == b"\x89PNG\r\n\x1a\n"

    resp_404 = client.get("/api/points/INEXISTENTE/card.png")
    assert resp_404.status_code == 404

    resp_csv = client.get("/api/dashboard/export-distritos.csv")
    assert resp_csv.status_code == 200
    assert "text/csv" in resp_csv.headers["content-type"]
    assert "Riograndina" in resp_csv.text
