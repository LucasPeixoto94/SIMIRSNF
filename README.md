# Observatório Geoespacial de Reciclagem de Nova Friburgo (Protótipo SIMIRS)

Plataforma pública de **Engenharia de Dados Geoespaciais, Engenharia Ambiental e Inteligência Artificial** concebida como protótipo do **SIMIRS (Sistema Municipal de Informações de Resíduos Sólidos)** previsto no PMGIRS de Nova Friburgo (Relatório 07 FIPE, Março/2024).

> **Aviso Institucional:** Este é um observatório independente de orientação cidadã, educação ambiental e controle social, e **não substitui os canais oficiais de despacho operacional da Prefeitura de Nova Friburgo ou da EBMA**.

## Arquitetura Portátil (File-First → Docker/PostGIS)

- **Modo Portátil Atual (`USE_POSTGIS=false`):** Todas as camadas geoespaciais (`GeoJSON`), matrizes territoriais (`Parquet`) e logs participativos (`CSV`) ficam em `data/processed/` e são **rastreados no Git** para portabilidade imediata via `git push`.
- **Ativação Futura na Máquina Principal (`USE_POSTGIS=true`):** `docker-compose.yml`, `database/init/01_schema.sql` e `src/etl/load_to_postgis.py` estão prontos para subir o PostGIS 16-3.4 sem alterar o código da aplicação.

## Como Executar Localmente (Windows / PowerShell)

```powershell
# 1. Criar ambiente virtual e instalar dependências
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt

# 2. (Opcional) Copiar .env.example para .env para configurar GEMINI_API_KEY
Copy-Item .env.example .env

# 3. Executar ETL Geoespacial (EPSG:31983 -> EPSG:4326) e Otimizador Espacial
.\.venv\Scripts\python.exe -m src.etl.enrich_pevs
.\.venv\Scripts\python.exe -m src.ai.spatial_optimizer

# 4. Rodar suíte completa de testes automatizados
.\.venv\Scripts\pytest.exe -v tests/test_observatorio.py tests/test_api.py

# 5. Iniciar a aplicação Web Moderna (FastAPI + Leaflet + Chart.js — Recomendado)
.\.venv\Scripts\uvicorn.exe web.api:app --host 127.0.0.1 --port 8000

# (Alternativa Legada) Iniciar interface em Streamlit
.\.venv\Scripts\streamlit.exe run app/main.py
```

## Como Ativar o PostGIS em Docker (Máquina Principal)

```powershell
# Defina USE_POSTGIS=true no arquivo .env e execute:
docker compose up -d
.\.venv\Scripts\python.exe -m src.etl.load_to_postgis
```

## Estrutura do Projeto

- `data/raw/pevs_nova_friburgo.csv` — Base semente auditada (27 locais, 31 equipamentos, 41.500 L)
- `data/processed/pevs_enriquecidos.geojson` — Pontos enriquecidos (distância viária 1,38× em `EPSG:31983`, altitude e TTL)
- `data/processed/diagnostico_distritos.parquet` — Matriz consolidada dos 8 Distritos Oficiais e 3 UTPs
- `data/processed/sugestoes_novos_pevs.geojson` — 8 novos Ecopontos (2.500 L) recomendados por Weighted K-Means
- `data/processed/relatos_campo.csv` — Log participativo de auditoria de pontos com expiração TTL de 7 dias
- `data/processed/telemetria_duvidas.csv` — Telemetria anônima do verificador anti-contaminação ("Mapa da Contaminação")
- `src/etl/` — `enrich_pevs.py` e `load_to_postgis.py`
- `src/environmental/fipe_cross_analysis.py` — Motor ambiental EBMA vs. FIPE 2024, catadores e ICMS Ecológico RJ
- `src/ai/` — `waste_classifier.py` (50 itens locais + Gemini 2.5 Flash), `pev_auditor.py` e `spatial_optimizer.py`
- `src/utils/edu_card.py` — Gerador de Cartão Educativo PNG com QR Code
- `app/main.py` — Interface pública mobile-first em Streamlit (3 abas)
