# AGENTS.md — Observatório Geoespacial de Reciclagem de Nova Friburgo (Protótipo SIMIRS)

## 1. Visão Geral, Propósito e Governança
Plataforma pública de **Engenharia de Dados, Engenharia Ambiental e Inteligência Artificial** concebida como protótipo do **SIMIRS (Sistema Municipal de Informações de Resíduos Sólidos)** previsto no PMGIRS de Nova Friburgo (Relatório 07 FIPE, Março/2024).

O projeto combina **educação ambiental, conscientização cidadã e auditoria territorial** para atacar um gargalo central comprovado em campo e no relatório oficial: a **contaminação na fonte (*wishcycling*) e a descaracterização de pontos de entrega**, responsáveis por desperdiçar **40% de tudo o que chega à Usina de Triagem de Córrego Dantas** (8,0 t/mês ou 96 t/ano devolvidos à vala do aterro sanitário).

### Regras de Governança, Transparência e LGPD (Obrigatórias na Interface)
1. **Aviso Institucional Claro:** Exibir banner discreto e visível na tela inicial informando que este é um **observatório independente de orientação cidadã e controle social**, e **não um canal oficial de despacho operacional da Prefeitura ou da EBMA** (relatos alimentam diagnósticos periódicos e não acionam coleta imediata).
2. **Nota Fixa de Metodologia e Auditoria:** Exibir rodapé ou expander técnico com as fontes oficiais (Base operacional EBMA auditada + Relatório 07 FIPE Março/2024 + IBGE Censo 2022), data da última verificação e transparência sobre as divergências encontradas.
3. **Privacidade em Fotos (LGPD):** No envio de imagens para auditoria de pontos na rua, exibir instrução explícita para fotografar apenas o equipamento/resíduo, evitando capturar rostos de pessoas ou placas de veículos.
4. **Validade Temporal de Relatos (TTL):** Todo status reportado de um ponto (`Reciclável Limpo`, `Contaminação Leve`, `Descaracterizado / Lixo Comum`, `Transbordando / Sem coleta`) deve registrar **data, hora e contexto sazonal/climático** (período chuvoso de outubro a abril ou feriados turísticos) e **expirar automaticamente após 7 dias**, retornando para `Aguardando verificação` para acompanhar o ciclo semanal de coleta.

---

## 2. Modo de Operação Atual: Portátil (File-First) -> Máquina Principal (Docker/PostGIS)
**INSTRUÇÃO CRÍTICA PARA O AGENTE:** Estamos em uma máquina temporária para adiantar o desenvolvimento.
1. **NÃO tente iniciar containers Docker nem conectar na porta 5432 agora.**
2. Todo o pipeline ETL, modelos de IA, telemetria de dúvidas/relatos e o app Streamlit devem operar em modo **File-First**, lendo e gravando em arquivos locais (`CSV`, `GeoJSON` e `Parquet`) dentro de `data/processed/`.
3. No `.gitignore`, ignore `.venv/`, `__pycache__/`, `.env`, `*.pyc` e `.DS_Store`, mas **MANTENHA `data/processed/` rastreada no Git** para portabilidade total via `git push`.
4. Deixe gerados e prontos na raiz o `docker-compose.yml` (imagem `postgis/postgis:16-3.4-alpine`), `database/init/01_schema.sql` e `src/etl/load_to_postgis.py` para ativação futura em casa (via variável `USE_POSTGIS=false` no `.env`).
5. **Instalação Enxuta e Fallback Offline:** Priorize pacotes leves e confiáveis no `requirements.txt` (deixe `osmnx` opcional para expansão futura). Consultas externas como a API `Open-Elevation` devem ter timeout curto e fallback automático sem quebrar o pipeline.

---

## 3. Stack Tecnológica e Estrutura de Diretórios
- **Linguagem:** Python 3.11+ (`.venv`)
- **Dados e Geoprocessamento:** `pandas`, `geopandas`, `shapely`, `pyarrow`, `pyproj` (`EPSG:31983` SIRGAS 2000 / UTM 23S para cálculos métricos e `EPSG:4326` para visualização), `requests`
- **IA e Machine Learning:** `scikit-learn` (Weighted K-Means), `google-genai` (Gemini 2.5 Flash multimodal com proteção de cota via cache local e fallback sem chave de API)
- **Frontend e Compartilhamento:** `streamlit`, `folium`, `streamlit-folium`, `plotly`, `qrcode[pil]` (para gerar cartões educativos compartilháveis com QR Code)
- **Banco (Preparação PostGIS):** `sqlalchemy`, `geoalchemy2`, `psycopg2-binary`, `python-dotenv`

### Pastas do Projeto
- `data/raw/pevs_nova_friburgo.csv` -> Base semente auditada dos 27 pontos da EBMA
- `data/processed/pevs_enriquecidos.geojson` -> Pontos enriquecidos com altitude, distância até Córrego Dantas, capacidade e status TTL
- `data/processed/diagnostico_distritos.parquet` -> Matriz dos 8 Distritos Oficiais e 3 Bacias (UTPs)
- `data/processed/sugestoes_novos_pevs.geojson` -> 8 novos Ecopontos recomendados por IA
- `data/processed/relatos_campo.csv` -> Log participativo de auditoria de contaminação dos pontos (com data, status, clima e TTL)
- `data/processed/telemetria_duvidas.csv` -> Log anônimo de itens consultados no verificador anti-contaminação ("Mapa da Contaminação")
- `src/etl/enrich_pevs.py` -> ETL geoespacial, altimetria e cálculo logístico
- `src/etl/load_to_postgis.py` -> Carga futura para PostGIS em Docker
- `src/environmental/fipe_cross_analysis.py` -> Motor ambiental (EBMA vs. FIPE 2024, metas 2026, catadores, ICMS Ecológico RJ, IMRS/IMHC)
- `src/ai/waste_classifier.py` -> Verificador anti-contaminação ("Fiscal Amigo") com dicionário local de 50 itens + Gemini Multimodal + limite de sessão
- `src/ai/pev_auditor.py` -> Auditor visual de contaminação de PEVs/Ecopontos (4 níveis + regra de expiração de 7 dias)
- `src/ai/spatial_optimizer.py` -> Otimizador espacial para novos Ecopontos
- `src/utils/edu_card.py` -> Gerador de cartão educativo / QR Code por bairro ou ponto
- `app/main.py` -> Aplicação pública mobile-first em Streamlit
- `database/init/01_schema.sql` e `docker-compose.yml` -> Infraestrutura pronta para casa

---

## 4. Base Semente Auditada (Criar em `data/raw/pevs_nova_friburgo.csv`)
O Agente deve gerar `data/raw/pevs_nova_friburgo.csv` exatamente com os 27 locais auditados abaixo (7 Ecopontos de 2.500 L nas praças = 17.500 L; 20 locais de PEVs de 1.000 L = 24 equipamentos / 24.000 L; Total: **31 equipamentos / 41.500 L**, sendo **21 pontos públicos abertos com 35.500 L** e **6 pontos restritos/condominiais/operacionais com 6.000 L**):

    id_ponto,local_padronizado,endereco_original_ebma,bairro,distrito_oficial,utp_bacia,tipo_estrutura,acesso,capacidade_unit_litros,quantidade_equipamentos,capacidade_total_litros,latitude,longitude,iniciativa,residuos_aceitos
    ECO_01,Praça Dermerval Barbosa Moreira,PRAÇA DEMERVAL - CENTRO,Centro,1º Distrito - Sede,UTP Rio Bengalas,Ecoponto (2500L),Público Aberto,2500,1,2500,-22.281962,-42.531554,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    ECO_02,Praça Primeiro de Maio,PRAÇA PRIMEIRO DE MAIO - OLARIA,Olaria,1º Distrito - Sede,UTP Rio Bengalas,Ecoponto (2500L),Público Aberto,2500,1,2500,-22.304306,-42.541049,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    ECO_03,Praça do Cônego,PRAÇA DO CONEGO - CONEGO,Cônego,1º Distrito - Sede,UTP Rio Bengalas,Ecoponto (2500L),Público Aberto,2500,1,2500,-22.319427,-42.546943,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    ECO_04,Praça do Suspiro,PRAÇA DO SUSPIRO - CENTRO,Centro,1º Distrito - Sede,UTP Rio Bengalas,Ecoponto (2500L),Público Aberto,2500,1,2500,-22.278986,-42.535851,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    ECO_05,Praça da Vilage,PRAÇA DA VILAGE - VILAGE,Vilage,1º Distrito - Sede,UTP Rio Bengalas,Ecoponto (2500L),Público Aberto,2500,1,2500,-22.274060,-42.532651,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    ECO_06,Praça Lafayette Bravo,PRAÇA LAFAYETE BRAVO - CONSELHEIRO,Conselheiro Paulino,6º Distrito - Conselheiro Paulino,UTP Rio Bengalas,Ecoponto (2500L),Público Aberto,2500,1,2500,-22.228384,-42.522172,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    ECO_07,Praça Lino Alves,PRAÇA LINO ALVES - CHACARA DO PARAISO,Chácara do Paraíso,1º Distrito - Sede,UTP Rio Bengalas,Ecoponto (2500L),Público Aberto,2500,1,2500,-22.261837,-42.522019,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_01,Rua São Paulo,RUA SÃO PAULO- BELA VISTA,Bela Vista,1º Distrito - Sede,UTP Rio Bengalas,PEV (1000L),Público Aberto,1000,1,1000,-22.297361,-42.535139,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_02,Condomínio Remanso,CONDOMINIO REMANSO - PERISSE,Perissê,1º Distrito - Sede,UTP Rio Bengalas,PEV (1000L),Restrito / Condomínio,1000,1,1000,-22.298500,-42.530056,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_03,Rua Emília Roschemant,Emília Roschemant - Perisse,Perissê,1º Distrito - Sede,UTP Rio Bengalas,PEV (1000L),Público Aberto,1000,1,1000,-22.293944,-42.532778,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_04,Rua Antônio Lopes Sertã,RUA ANTONIO LOPES SERTÃ - YPU,Ypu,1º Distrito - Sede,UTP Rio Bengalas,PEV (1000L),Público Aberto,1000,1,1000,-22.294361,-42.522667,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_05,Fazenda Bela Vista,FAZENDA BELA VISTA,Fazenda Bela Vista,4º Distrito - Amparo,UTP Rio Bengalas,PEV (1000L),Restrito / Rural,1000,1,1000,-22.290667,-42.491028,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_06,Condomínio Verde Vale,CONDOMINIO VERDE VALE - NOVA SUIÇA,Nova Suíça,1º Distrito - Sede,UTP Rio Bengalas,PEV (1000L),Restrito / Condomínio,1000,1,1000,-22.276417,-42.495889,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_07,Condomínio Country Ville,CONDOMINIO COUNTRY VILE - CHACARA DO PARAÍSO,Chácara do Paraíso,1º Distrito - Sede,UTP Rio Bengalas,PEV (1000L),Restrito / Condomínio,1000,1,1000,-22.267306,-42.505861,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_08,Estrada do Tinguily,ESTRADA DO TINGILY - TINGILY,Tinguily,1º Distrito - Sede,UTP Rio Bengalas,PEV (1000L),Público Aberto,1000,1,1000,-22.278306,-42.523389,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_09,Praça Dermerval Barbosa Moreira (Ponto A),PRAÇA DEMERVAL CENTRO,Centro,1º Distrito - Sede,UTP Rio Bengalas,PEV (1000L),Público Aberto,1000,2,2000,-22.281778,-42.531194,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_10,Praça Dermerval Barbosa Moreira (Ponto B),PRAÇA DEMERVAL CENTRO,Centro,1º Distrito - Sede,UTP Rio Bengalas,PEV (1000L),Público Aberto,1000,2,2000,-22.281667,-42.531611,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_11,Sede da Prefeitura Municipal,PREFEITURA CENTRO,Centro,1º Distrito - Sede,UTP Rio Bengalas,PEV (1000L),Público Aberto,1000,1,1000,-22.288250,-42.531583,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_12,Garagem EBMA Córrego Dantas,EBMA CORREGO DANTAS,Córrego Dantas,1º Distrito - Sede,UTP Rio Grande,PEV (1000L),Operacional Interno,1000,1,1000,-22.265056,-42.567194,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_13,Rodovia RJ-116 (Mury),RJ 166 MURY,Mury,8º Distrito - Mury,UTP Rio Bengalas,PEV (1000L),Público Aberto,1000,1,1000,-22.341417,-42.512722,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_14,Subprefeitura de Lumiar,SUB PREFEITURA DE LUMIAR - LUMIAR,Lumiar,5º Distrito - Lumiar,UTP Rio Macaé,PEV (1000L),Público Aberto,1000,2,2000,-22.347861,-42.325083,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_15,Rua Rodrigo Alves,RODRIGO ALVES - SÃO PEDRO DA SERRA,São Pedro da Serra,7º Distrito - São Pedro da Serra,UTP Rio Macaé,PEV (1000L),Público Aberto,1000,2,2000,-22.317667,-42.330722,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_16,Rua Helena Coutinho,HELENA COUTINHO - BRAUNES,Braunes,1º Distrito - Sede,UTP Rio Bengalas,PEV (1000L),Público Aberto,1000,1,1000,-22.285556,-42.522639,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_17,Condomínio Sans Souci,CONDOMINIO SANS SOUCI - BRAUNES,Braunes,1º Distrito - Sede,UTP Rio Bengalas,PEV (1000L),Restrito / Condomínio,1000,1,1000,-22.283917,-42.518667,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_18,Rua Maria Adelaide Amorim,MARIA ADELAIDE AMORIN - RUY SANGLARD,Ruy Sanglard,6º Distrito - Conselheiro Paulino,UTP Rio Bengalas,PEV (1000L),Público Aberto,1000,1,1000,-22.252111,-42.523333,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_19,Rua Luís Carestiato,LUIS CARESTIATO - PARQUE MARIA TERESA,Parque Maria Teresa,6º Distrito - Conselheiro Paulino,UTP Rio Bengalas,PEV (1000L),Público Aberto,1000,1,1000,-22.211694,-42.512500,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)
    PEV_20,Estrada Cardinot,ESTRADA CARDINOT - CARDINOT,Cardinot,3º Distrito - Campo do Coelho,UTP Rio Grande,PEV (1000L),Público Aberto,1000,1,1000,-22.321639,-42.598583,EBMA / Prefeitura de Nova Friburgo,Resíduos Secos Recicláveis (Plástico;Papel;Metal;Vidro)

---

## 5. Parâmetros Oficiais de Engenharia Ambiental (Auditoria EBMA vs. FIPE 2024)
Implementar em `src/environmental/fipe_cross_analysis.py` com seletor de cenário na interface (**Base Real Medida EBMA** vs. **Projeção Contratual PMGIRS/FIPE**):

1. **Demografia e Geração de RSU:**
   - População Censo IBGE 2022: 189.939 hab | Projeção PMGIRS 2026: 191.316 hab (Urbana: 167.488 | Rural: 23.827).
   - **Série Histórica Real (Quadro 4-9 FIPE, 2017–2021):** Média de **6.889,03 t/mês** (mediana 6.752,06 t/mês; mín. 6.643,05 t/mês; máx. 7.255,31 t/mês), equivalente a **1,21 kg/hab/dia** de RSU total.
   - **Divergência Auditada no Relatório FIPE:** Expor no painel que o Quadro 5-8 atribuiu 1,21 kg/hab/dia apenas a RSD e somou +0,183 kg/hab/dia de RPU (dupla contagem levando a 1,39 kg/hab/dia na entrada); que a tabela do Quadro 5-10 aplicou **33,60% de recicláveis, 45,30% orgânicos e 21,10% rejeitos** apesar de declarar 39,98% no Quadro 5-8; e que o Quadro 4-15 omitiu os 7 Ecopontos de 2.500 L e teve 8 endereços embaralhados e erro de ~309 m na longitude do PEV 12.
2. **Operação Real, Contaminação e Usina de Triagem:**
   - **Usina de Triagem / Aterro de Córrego Dantas:** Coordenadas `-22.266078, -42.564644` (RJ-130, Km 63). Opera com 1 esteira, 3 prensas e 5 colaboradores.
   - **Capacidade Volumétrica Instalada:** Densidade aparente de $0,06\text{ kg/L}$ ($60\text{ kg/m}^3$). Os 41.500 L comportam **2,49 t/ciclo** (21,56 t/mês coletando 2x/semana = 8,66 ciclos/mês). A coleta real é de **20,00 t/mês** (230,8 t/ano no Quadro 5-8), indicando **92,75% de saturação física**.
   - **Gargalo dos 40% de Rejeito:** Aproveitamento real na esteira = **60%** (**12,00 t/mês efetivamente recuperadas** e **8,00 t/mês ou 96 t/ano de rejeito devolvido ao aterro**). Simular o ganho imediato de elevar a pureza de 60% para 80% (+4,0 t/mês ou +48 t/ano recuperadas sem custo de frota/equipamentos).
   - **Gravimetria Recuperada na Seletiva Local (Quadro 5-8):** Plásticos **64,3%**, Papel/Papelão **32,1%**, Metais **2,7%** e Vidro **0,9%** (reforçar alertas específicos sobre vidro quebrado e papel engordurado na IA).
3. **Metas 2026, Inclusão Social, Distritos e ICMS Ecológico RJ:**
   - **Oferta de Secos (33,60%):** 2.314,71 t/mês (base EBMA) | **Meta Líquida PMGIRS 2026 (Quadro 5-10):** 281,91 t/mês (exige 469,85 t/mês brutas a 60% de triagem; hoje cumpre apenas **4,26%**).
   - **Inclusão de Catadores (Quadro 4-18 CadÚnico):** 84 famílias cadastradas (83 com renda até 1 S.M.). Com produtividade de 4,0 t brutas (2,4 t líquidas) por trabalhador/mês, atingir a meta de 2026 gera demanda para ~117 triadores, viabilizando a formalização das 84 famílias.
   - **8 Distritos Oficiais & 3 Bacias (UTPs):** 1º Sede (30.000 L), 6º Conselheiro Paulino (4.500 L), 5º Lumiar (2.000 L), 7º São Pedro da Serra (2.000 L), 3º Campo do Coelho (1.000 L), 4º Amparo (1.000 L), 8º Mury (1.000 L) e **2º Riograndina (0 L — Deserto Total)**. Bacias: UTP Rio Bengalas (85,54%), UTP Rio Macaé (9,64% — APA Macaé de Cima / nascentes) e UTP Rio Grande (4,82%).
   - **ICMS Ecológico RJ (Lei 5.100/2007 - INEA/CEPERJ) e Indicadores FIPE:** Integrar painel de impacto no subíndice de Coleta Seletiva (IFCA), no **IMRS** (Redução de Secos no Aterro) e no **IMHC** (Manutenção e Higienização de Contêineres), além da estimativa de emissões evitadas em $\text{tCO}_2\text{e}$.

---

## 6. Módulos de Inteligência Artificial Anti-Contaminação e Educação
1. **Verificador "Fiscal Amigo" (`src/ai/waste_classifier.py`):**
   - **Proteção de Cota (Cache Local Obrigatório):** Criar um dicionário JSON/Python local com os **50 itens que mais causam dúvida e contaminação** em Nova Friburgo (ex.: caixa de pizza engordurada, pote de margarina sujo, embalagem longa vida, isopor, vidro quebrado, papel toalha/guardanapo, esponja, fralda, retalho têxtil, blister de remédio, lâmpada, pilha, óleo de cozinha, papel carbono/nota fiscal térmica). Buscas por texto consultam primeiro o cache local instantaneamente a custo zero.
   - **Gemini 2.5 Flash Multimodal (Fotos e Casos Inéditos):** Quando o usuário envia foto ou item fora do cache (e houver `GEMINI_API_KEY` configurada, com limite de 15 chamadas/sessão), o modelo responde estritamente no formato calibrado para a Usina de Córrego Dantas: **Veredito (`Vai para o PEV` / `Não vai — Rejeito` / `Logística Reversa Especial`)**, **Por quê?** (risco de contaminar papel/plástico ou ferir os 5 triadores) e **Como preparar em 10 segundos**.
   - **Telemetria do Erro:** Cada consulta grava anonimamente em `data/processed/telemetria_duvidas.csv` (`data`, `bairro`, `item`, `veredito`, `risco_contaminacao`), alimentando o **Mapa da Contaminação**.
   - **Fallback Sem Chave de API:** Se `GEMINI_API_KEY` não estiver definida no `.env`, o app continua 100% funcional usando o dicionário local de 50 itens + busca espacial no GeoPandas.
2. **Auditor Participativo de Pontos (`src/ai/pev_auditor.py`):**
   - Permite reportar qualquer um dos **27 pontos (tanto Ecopontos quanto PEVs)** em 4 estados: `Reciclável Limpo`, `Contaminação Leve`, `Descaracterizado / Lixo Comum` ou `Transbordando / Sem coleta`.
   - Aceita foto opcional (analisada pelo Gemini Multimodal se a chave estiver ativa, com aviso LGPD) e registra em `data/processed/relatos_campo.csv` com timestamp, estação/clima e expiração automática de **7 dias (TTL)**.
3. **Otimizador Espacial (`src/ai/spatial_optimizer.py`):**
   - Recomenda **8 novos Ecopontos de 2.500 L** com bocais restritivos priorizando os desertos de coleta (Riograndina, Conselheiro Paulino Norte, Olaria Sul, Duas Pedras/São Geraldo, Ponte da Saudade/Varginha, Amparo, Campo do Coelho e corredor Mury/Lumiar), salvando em `data/processed/sugestoes_novos_pevs.geojson`.

---

## 7. Interface Pública em Streamlit (`app/main.py`) — 3 Abas Principais
- **Aba 1 — Guia do Cidadão & Verificador Anti-Contaminação (Mobile-First):**
  - Banner de aviso independente (não é despacho oficial da Prefeitura/EBMA).
  - **Busca Rápida em 10 Segundos:** Seletor de bairro/endereço exibindo apenas os **21 pontos públicos abertos por padrão** (ocultando os 6 pontos restritos de condomínios/garagem para evitar viagem perdida), diferenciando visualmente Ecopontos (2.500 L) e PEVs (1.000 L), exibindo o status recente (com validade TTL de 7 dias) e um **botão direto de rota no Google Maps** (`https://www.google.com/maps/dir/?api=1&destination=LAT,LON`).
  - **Verificador "Isso vai pro PEV?"** (texto + foto) conectado ao cache local e Gemini Multimodal.
  - **Reportar Situação do Ponto** (formulário rápido + foto opcional com aviso LGPD) e **Gerador de Cartão Educativo com QR Code** pronto para compartilhar no WhatsApp ou imprimir em condomínios e escolas.
- **Aba 2 — Diagnóstico Cruzado (EBMA vs. FIPE 2024) & Controle Social:**
  - Seletor entre **Base Real EBMA** e **Projeção PMGIRS/FIPE**.
  - Gráficos Plotly: Funil de Saturação (Oferta 2.314,7 t/mês -> Meta 2026 281,9 t/mês -> Teto Físico 21,56 t/mês -> Coleta Real 20,0 t/mês -> Triagem 12,0 t/mês), Simulador de Redução de Contaminação (60% -> 80%), Distribuição nos 8 Distritos e 3 UTPs, Distância até Córrego Dantas e **Mapa da Contaminação** (ranking das dúvidas e relatos de campo).
  - Tabela transparente das divergências auditadas no relatório da FIPE + **botão de download em CSV** da matriz consolidada para uso no COMMAM e associações de bairro.
- **Aba 3 — Simulador de Expansão, Catadores & ICMS Ecológico:**
  - Sliders interativos para taxa de pureza da triagem (60% a 90%), frequência semanal de coleta (1x a 6x/semana) e número de novos Ecopontos de 2.500 L (0 a 30), calculando em tempo real: cumprimento da Meta 2026 (IMRS), impacto na renda/formalização das **84 famílias de catadores do CadÚnico**, emissões evitadas ($\text{tCO}_2\text{e}$) e ganho no **ICMS Ecológico RJ**.

---

## 8. Roteiro de Execução Automatizada para o Agente
1. **Setup Portátil:** Executar `git init`, criar `.gitignore` (preservando `data/processed/`), criar a estrutura de diretórios, `requirements.txt`, `.venv` e instalar as dependências.
2. **ETL Geoespacial:** Criar `data/raw/pevs_nova_friburgo.csv`, implementar e executar `src/etl/enrich_pevs.py` (calculando distância em `EPSG:31983` com fator de tortuosidade serrana 1,38x até `-22.266078, -42.564644`, altitude com fallback e métricas volumétricas), gerando `data/processed/pevs_enriquecidos.geojson` e `data/processed/diagnostico_distritos.parquet`.
3. **Módulos Ambientais, IA e Cartão Educativo:** Implementar `src/environmental/fipe_cross_analysis.py`, `src/ai/waste_classifier.py` (com dicionário local de 50 itens), `src/ai/pev_auditor.py` (com TTL de 7 dias), `src/ai/spatial_optimizer.py` (executando para gerar `sugestoes_novos_pevs.geojson`) e `src/utils/edu_card.py`.
4. **App Streamlit & Validação:** Implementar `app/main.py` com as 3 abas, cache (`st.cache_data`), fallback sem API key e botão de exportação CSV. Subir o app localmente e validar se todas as abas, mapas e filtros renderizam sem erros de runtime.
5. **Infraestrutura para Casa:** Gerar `docker-compose.yml`, `database/init/01_schema.sql`, `.env.example` e `src/etl/load_to_postgis.py` prontos para execução futura na máquina principal.