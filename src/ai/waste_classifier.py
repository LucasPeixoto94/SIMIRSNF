"""Verificador Anti-Contaminação ("Fiscal Amigo") com Cache Local de 50 Itens e Gemini Multimodal.

- Consulta primeiro o dicionário local curado de 50 itens críticos (custo zero, instantâneo).
- Aciona Gemini 2.5 Flash Multimodal (google-genai) para fotos ou itens inéditos quando
  GEMINI_API_KEY estiver configurada (com trava de 15 chamadas por sessão).
- Opera 100% em modo Fallback Offline quando GEMINI_API_KEY não estiver definida.
- Grava telemetria anônima em data/processed/telemetria_duvidas.csv.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from src.config import (
    DATA_PROCESSED_DIR,
    DEFAULT_GEMINI_MODEL,
    MAX_GEMINI_CALLS_SESSION,
    TELEMETRIA_DUVIDAS_CSV,
    get_gemini_api_key,
)

VEREDITO_PEV = "Vai para o PEV"
VEREDITO_REJEITO = "Não vai — Rejeito"
VEREDITO_LOG_REVERSA = "Logística Reversa Especial"

TELEMETRIA_COLUMNS = ["data", "bairro", "item", "veredito", "risco_contaminacao"]

# Dicionário curado com exatamente 50 itens críticos de dúvida e contaminação em Nova Friburgo
LOCAL_WASTE_DB: list[dict[str, Any]] = [
    {
        "item": "Caixa de pizza engordurada",
        "aliases": ["caixa de pizza", "pizza engordurada", "papelao com gordura", "caixa de pizza suja"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "A gordura impregna as fibras de celulose, impede a reciclagem e contamina os 32,1% de papel/papelão limpos na esteira de Córrego Dantas.",
        "como_preparar_10s": "Rasgue a tampa se estiver 100% seca e sem gordura para o PEV; jogue o fundo engordurado no lixo comum.",
        "risco_contaminacao": "Alto",
    },
    {
        "item": "Pote de margarina ou requeijão sujo",
        "aliases": ["pote de margarina sujo", "pote de manteiga sujo", "pote de requeijao sujo", "embalagem gordurosa"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Restos de gordura atraem vetores nos contêineres e melam fardos de papel e plástico na prensa, gerando os 40% de rejeito na usina.",
        "como_preparar_10s": "Se puder, passe um guardanapo usado ou água de reúso da louça em 10s para tirar o excesso — limpo, ele vira reciclável!",
        "risco_contaminacao": "Alto",
    },
    {
        "item": "Pote de margarina ou requeijão limpo",
        "aliases": ["pote de margarina limpo", "pote de margarina", "pote de iogurte limpo", "pote plastico limpo"],
        "veredito": VEREDITO_PEV,
        "por_que": "É plástico rígido (PP) de alto valor na gravimetria local (plásticos respondem por 64,3% do recuperado em Nova Friburgo).",
        "como_preparar_10s": "Retire restos de alimento com papel/água de reúso, escorra bem e coloque com a tampa no PEV.",
        "risco_contaminacao": "Baixo",
    },
    {
        "item": "Embalagem longa vida (Tetra Pak)",
        "aliases": ["longa vida", "tetra pak", "caixinha de leite", "caixa de leite", "caixa de suco", "creme de leite"],
        "veredito": VEREDITO_PEV,
        "por_que": "É composta por papel, plástico e alumínio recicláveis, mas leite ou suco azedo no interior estraga todo o lote na triagem.",
        "como_preparar_10s": "Esvazie totalmente, dê uma leve enxaguada com pouca água, achate a caixinha e feche a tampinha.",
        "risco_contaminacao": "Médio",
    },
    {
        "item": "Isopor limpo (eletrodoméstico ou bandeja limpa)",
        "aliases": ["isopor limpo", "isopor", "eps", "isopor de tv", "bandeja de isopor limpa"],
        "veredito": VEREDITO_PEV,
        "por_que": "O poliestireno expandido (EPS) limpo e seco é plástico reciclável, desde que não esteja engordurado nem molhado.",
        "como_preparar_10s": "Confirme que está seco e sem restos de carne/comida; quebre em pedaços menores para não lotar o bocal do PEV.",
        "risco_contaminacao": "Médio",
    },
    {
        "item": "Marmita ou bandeja de isopor suja de comida/carne",
        "aliases": ["marmita de isopor", "isopor sujo", "bandeja de carne", "isopor engordurado", "bandeja suja"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "O isopor poroso absorve sangue de carne e óleo de comida, contaminando os demais materiais secos no PEV.",
        "como_preparar_10s": "Descarte no lixo comum. Só envie bandejas de isopor ao PEV se estiverem perfeitamente limpas e secas.",
        "risco_contaminacao": "Alto",
    },
    {
        "item": "Vidro quebrado (garrafa ou pote quebrado)",
        "aliases": ["vidro quebrado", "caco de vidro", "garrafa quebrada", "pote quebrado"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Cacos soltos representam risco grave de corte para os 5 colaboradores da esteira manual de Córrego Dantas (vidro hoje é apenas 0,9% da triagem).",
        "como_preparar_10s": "Embrulhe bem em jornal grosso ou coloque dentro de uma garrafa PET cortada/caixa de leite lacrada, escreva 'VIDRO QUEBRADO' e envie na coleta comum.",
        "risco_contaminacao": "Crítico — Segurança dos Triadores",
    },
    {
        "item": "Garrafa ou pote de vidro inteiro",
        "aliases": ["garrafa de vidro", "pote de vidro", "vidro inteiro", "vidro de conserva", "garrafa de vinho", "long neck"],
        "veredito": VEREDITO_PEV,
        "por_que": "Vidro de embalagem inteiro é 100% reciclável infinitas vezes e seguro quando depositado sem quebrar.",
        "como_preparar_10s": "Esvazie o líquido, passe uma água rápida, recoloque a tampa e deposite com cuidado no Ecoponto/PEV para não estilhaçar.",
        "risco_contaminacao": "Médio",
    },
    {
        "item": "Espelho, copo de vidro, pirex ou vidro temperado",
        "aliases": ["espelho", "copo de vidro", "pirex", "refratario", "vidro temperado", "vidro de janela", "cristal"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Possuem composição química e ponto de fusão diferentes dos vidros de embalagem, inutilizando fornos de reciclagem além de risco de corte.",
        "como_preparar_10s": "Embale de forma rígida (caixa de papelão ou jornal grosso), identifique como material cortante e envie ao lixo comum.",
        "risco_contaminacao": "Crítico — Segurança dos Triadores",
    },
    {
        "item": "Papel toalha ou guardanapo usado",
        "aliases": ["papel toalha", "guardanapo", "guardanapo usado", "guardanapo sujo"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Fibras muito curtas e contaminadas por gordura ou umidade não reciclam e mofam os fardos de papelão na usina.",
        "como_preparar_10s": "Descarte direto no lixo comum (ou composteira doméstica se apenas úmido sem gordura/químicos).",
        "risco_contaminacao": "Alto",
    },
    {
        "item": "Papel higiênico ou lenço umedecido",
        "aliases": ["papel higienico", "lenco umedecido", "lixo de banheiro", "cotonete", "algodao usado"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Resíduo sanitário contamina biologicamente todo o lote do contêiner e obriga os triadores a descartar cargas inteiras no aterro.",
        "como_preparar_10s": "Nunca misture lixo de banheiro na coleta seletiva; descarte em saco fechado no lixo comum.",
        "risco_contaminacao": "Crítico — Segurança dos Triadores",
    },
    {
        "item": "Esponja de louça sintética",
        "aliases": ["esponja", "esponja de louca", "bucha", "esponja de aco", "bombril"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Mistura poliuretano e fibra abrasiva impregnados de gordura e detergente; não possui triagem viável na esteira municipal.",
        "como_preparar_10s": "Descarte no lixo comum (ou procure pontos voluntários específicos de logística reversa de esponjas).",
        "risco_contaminacao": "Médio",
    },
    {
        "item": "Fralda descartável ou absorvente higiênico",
        "aliases": ["fralda", "fralda descartavel", "absorvente", "fralda geriatrica"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Contém rejeitos biológicos e gel absorvente não reciclável; é uma das principais causas de descaracterização de PEVs.",
        "como_preparar_10s": "Enrole bem e descarte exclusivamente na coleta de lixo comum.",
        "risco_contaminacao": "Crítico — Segurança dos Triadores",
    },
    {
        "item": "Retalho têxtil / sobra de confecção / moda íntima",
        "aliases": ["retalho", "retalho textil", "tecido", "roupa velha", "moda intima", "sobra de confeccao", "lingerie", "pano"],
        "veredito": VEREDITO_LOG_REVERSA,
        "por_que": "Aparas de tecido e elastano do polo têxtil de Nova Friburgo enroscam nos roletes da esteira e prensas de Córrego Dantas.",
        "como_preparar_10s": "Roupas boas: doação. Aparas industriais/facções: destinar a coletor têxtil licenciado ou projetos de reaproveitamento (nunca em PEVs de rua).",
        "risco_contaminacao": "Alto",
    },
    {
        "item": "Blister / cartela de remédio vazia",
        "aliases": ["blister", "cartela de remedio", "embalagem de remedio", "cartela de comprimido"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "A fusão de alumínio com plástico PVC em cartelas pequenas não se separa na triagem manual local e pode conter resíduos farmacêuticos.",
        "como_preparar_10s": "Envie apenas a caixinha de papelão e a bula limpa para o PEV; a cartela vazia vai no lixo comum (se tiver comprimidos, devolva na farmácia).",
        "risco_contaminacao": "Médio",
    },
    {
        "item": "Medicamento vencido ou sobra de remédio",
        "aliases": ["remedio vencido", "medicamento", "comprimido vencido", "xarope vencido"],
        "veredito": VEREDITO_LOG_REVERSA,
        "por_que": "Substâncias químicas contaminam o solo, as nascentes das UTPs Rio Bengalas/Macaé e colocam os triadores em risco tóxico.",
        "como_preparar_10s": "Entregue nos coletores obrigatórios de farmácias e drogarias de Nova Friburgo (Decreto 10.388/2020).",
        "risco_contaminacao": "Perigoso / Logística Reversa",
    },
    {
        "item": "Lâmpada fluorescente ou LED",
        "aliases": ["lampada", "lampada fluorescente", "lampada led", "lampada quebrada"],
        "veredito": VEREDITO_LOG_REVERSA,
        "por_que": "Lâmpadas fluorescentes contêm mercúrio tóxico e estilhaçam facilmente dentro do PEV, ferindo e intoxicando os triadores.",
        "como_preparar_10s": "Embale na caixa original e entregue em pontos de coleta de lojas de material elétrico, supermercados ou rede Reciclus.",
        "risco_contaminacao": "Perigoso / Logística Reversa",
    },
    {
        "item": "Pilhas e baterias",
        "aliases": ["pilha", "pilhas", "bateria", "bateria de celular", "bateria de carro"],
        "veredito": VEREDITO_LOG_REVERSA,
        "por_que": "Contêm metais pesados (chumbo, cádmio, lítio) que vazam com a chuva serrana e podem causar incêndio na prensa da usina.",
        "como_preparar_10s": "Guarde em pote seco separado e entregue em pontos de coleta de supermercados, bancos ou lojas de eletrônicos.",
        "risco_contaminacao": "Perigoso / Logística Reversa",
    },
    {
        "item": "Óleo de cozinha usado",
        "aliases": ["oleo de cozinha", "oleo usado", "oleo de fritura", "azeite vencido"],
        "veredito": VEREDITO_LOG_REVERSA,
        "por_que": "Se vazar no PEV, um único litro de óleo inutiliza dezenas de quilos de papelão e plástico e polui 25 mil litros de água.",
        "como_preparar_10s": "Espere esfriar, envase em garrafa PET bem fechada e entregue em pontos de coleta de óleo (mercados, escolas ou ONGs de sabão/biodiesel).",
        "risco_contaminacao": "Alto",
    },
    {
        "item": "Nota fiscal térmica / cupom fiscal",
        "aliases": ["nota fiscal", "cupom fiscal", "papel termico", "recibo de cartao", "comprovante de maquina"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "O papel térmico possui camada química (bisfenol) que não recicla e contamina a polpa de papel branco.",
        "como_preparar_10s": "Descarte no lixo comum; sempre que possível, dispense a via impressa no caixa.",
        "risco_contaminacao": "Médio",
    },
    {
        "item": "Papel carbono, celofane, plastificado ou etiqueta adesiva",
        "aliases": ["papel carbono", "celofane", "papel adesivo", "etiqueta adesiva", "papel plastificado", "fita adesiva", "papel vegetal"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Cola, cera, parafina e camadas plásticas aderidas impedem a desagregação das fibras na indústria papeleira.",
        "como_preparar_10s": "Descarte no lixo comum; retire fitas adesivas largas em excesso das caixas de papelão quando possível.",
        "risco_contaminacao": "Médio",
    },
    {
        "item": "Garrafa PET (refrigerante ou água)",
        "aliases": ["garrafa pet", "pet", "garrafa de refrigerante", "garrafa de agua", "garrafa plastica"],
        "veredito": VEREDITO_PEV,
        "por_que": "É um dos materiais mais valorizados na Usina de Córrego Dantas, compondo o carro-chefe dos 64,3% de plásticos recuperados.",
        "como_preparar_10s": "Esvazie todo o líquido, amasse a garrafa para economizar espaço no PEV e recoloque a tampinha.",
        "risco_contaminacao": "Baixo",
    },
    {
        "item": "Lata de alumínio (refrigerante ou cerveja)",
        "aliases": ["lata de aluminio", "latinha", "lata de cerveja", "lata de refrigerante"],
        "veredito": VEREDITO_PEV,
        "por_que": "Altíssimo valor de mercado e economia de 95% de energia elétrica na reciclagem, fortalecendo a renda da triagem.",
        "como_preparar_10s": "Esvazie totalmente o líquido para não melar o papelão no PEV e, se quiser, amasse suavemente.",
        "risco_contaminacao": "Baixo",
    },
    {
        "item": "Lata de aço / conserva (milho, sardinha, leite em pó)",
        "aliases": ["lata de conserva", "lata de milho", "lata de sardinha", "lata de aco", "lata de leite", "lata de extrato"],
        "veredito": VEREDITO_PEV,
        "por_que": "Aço é 100% reciclável, mas a borda cortante aberta e restos de molho podem machucar os triadores e atrair roedores.",
        "como_preparar_10s": "Passe uma água rápida para tirar o alimento, escorra e dobre a tampa para dentro da lata para proteger as mãos dos triadores.",
        "risco_contaminacao": "Médio",
    },
    {
        "item": "Papelão limpo e seco (caixas)",
        "aliases": ["papelao", "caixa de papelao", "papelao limpo", "caixa de encomenda", "caixa de sapato"],
        "veredito": VEREDITO_PEV,
        "por_que": "Papel e papelão representam 32,1% da massa recuperada na seletiva local, mas perdem valor se molharem ou sujarem.",
        "como_preparar_10s": "Desmonte e achate a caixa para não obstruir a boca do contêiner (em dias de chuva, coloque dentro do equipamento, nunca ao lado).",
        "risco_contaminacao": "Baixo",
    },
    {
        "item": "Papel branco, caderno, jornal ou revista",
        "aliases": ["papel", "papel branco", "jornal", "revista", "caderno", "folha sulfite", "panfleto", "livro"],
        "veredito": VEREDITO_PEV,
        "por_que": "Fibras secas e limpas têm reciclagem rápida e excelente aproveitamento na prensagem da usina.",
        "como_preparar_10s": "Mantenha seco, retire espirais metálicas se possível e deposite sem amassar em bolinhas minúsculas.",
        "risco_contaminacao": "Baixo",
    },
    {
        "item": "Sacola plástica limpa ou plástico filme limpo",
        "aliases": ["sacola plastica", "sacola de mercado", "saco plastico", "plastico limpo", "embalagem de arroz", "embalagem de feijao"],
        "veredito": VEREDITO_PEV,
        "por_que": "Plásticos flexíveis (PEBD/PEAD) limpos são recicláveis e ajudam a acondicionar os demais recicláveis secos.",
        "como_preparar_10s": "Certifique-se de que não há migalhas, líquidos ou restos de carne; reúna várias sacolas dentro de uma só.",
        "risco_contaminacao": "Baixo",
    },
    {
        "item": "Plástico filme (PVC) engordurado ou sujo",
        "aliases": ["plastico filme sujo", "papel filme sujo", "pvc sujo", "plastico com gordura"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Filme fino aderido de gordura é impossível de lavar economicamente na usina e contamina outros plásticos.",
        "como_preparar_10s": "Descarte no lixo comum.",
        "risco_contaminacao": "Médio",
    },
    {
        "item": "Frasco de produto de limpeza (PEAD: amaciante, detergente, água sanitária)",
        "aliases": ["amaciante", "agua sanitaria", "detergente", "sabao liquido", "produto de limpeza", "embalagem de limpeza"],
        "veredito": VEREDITO_PEV,
        "por_que": "Plástico PEAD rígido tem excelente valor de revenda e compõe parcela importante dos plásticos recuperados em Nova Friburgo.",
        "como_preparar_10s": "Use até a última gota (não precisa lavar com água limpa!), escorra e feche a tampa antes de levar ao PEV.",
        "risco_contaminacao": "Baixo",
    },
    {
        "item": "Frasco de xampu, condicionador ou cosmético",
        "aliases": ["xampu", "shampoo", "condicionador", "hidratante", "creme", "sabonete liquido"],
        "veredito": VEREDITO_PEV,
        "por_que": "Embalagens rígidas de PEAD/PP são amplamente recicláveis na cadeia regional de plásticos.",
        "como_preparar_10s": "Esvazie bem o frasco, encaixe a tampa e coloque junto aos recicláveis secos.",
        "risco_contaminacao": "Baixo",
    },
    {
        "item": "Embalagem metalizada de biscoito, salgadinho ou café (BOPP)",
        "aliases": ["pacote de salgadinho", "pacote de biscoito", "embalagem metalizada", "pacote de cafe", "bopp", "chips"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Filmes multicamadas (plástico + alumínio) com restos de farelo/gordura têm baixíssima reciclabilidade local e costumam virar rejeito na esteira.",
        "como_preparar_10s": "Descarte no lixo comum (exceto quando houver campanha específica de coleta de BOPP na cidade).",
        "risco_contaminacao": "Médio",
    },
    {
        "item": "Cápsula de café usada",
        "aliases": ["capsula de cafe", "nespresso", "dolce gusto", "tres coracoes"],
        "veredito": VEREDITO_LOG_REVERSA,
        "por_que": "A borra úmida interna contamina papel/papelão no PEV e o tamanho pequeno faz a cápsula passar direto pela triagem manual.",
        "como_preparar_10s": "Entregue nos programas de logística reversa das marcas ou abra, composte a borra e recicle o alumínio limpo separadamente.",
        "risco_contaminacao": "Médio",
    },
    {
        "item": "Copo descartável plástico limpo",
        "aliases": ["copo descartavel", "copo plastico", "copinho de agua"],
        "veredito": VEREDITO_PEV,
        "por_que": "Copos de polipropileno/poliestireno limpos e secos podem ser reciclados quando agrupados sem restos de bebida.",
        "como_preparar_10s": "Retire todo o líquido, empilhe uns dentro dos outros e descarte no PEV (melhor ainda: prefira caneca reutilizável).",
        "risco_contaminacao": "Baixo",
    },
    {
        "item": "Copo descartável sujo de café/gordura ou talher sujo",
        "aliases": ["copo de cafe sujo", "talher descartavel sujo", "canudo sujo", "canudo plastico"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Itens minúsculos ou melados de café/óleo caem fora da triagem manual e mancham o papel no contêiner.",
        "como_preparar_10s": "Descarte no lixo comum se não estiver limpo e seco.",
        "risco_contaminacao": "Médio",
    },
    {
        "item": "Lata de tinta, verniz ou solvente",
        "aliases": ["lata de tinta", "tinta", "verniz", "solvente", "thinner"],
        "veredito": VEREDITO_LOG_REVERSA,
        "por_que": "Resíduos químicos inflamáveis/tóxicos contaminam o fardo metálico e oferecem risco à saúde dos operadores.",
        "como_preparar_10s": "Verifique pontos de recebimento de lojas de tintas ou descarte especial licenciado; nunca deposite no PEV.",
        "risco_contaminacao": "Perigoso / Logística Reversa",
    },
    {
        "item": "Lata de aerossol (desodorante ou inseticida)",
        "aliases": ["aerossol", "desodorante spray", "inseticida", "spray"],
        "veredito": VEREDITO_LOG_REVERSA,
        "por_que": "Recipientes pressurizados podem explodir dentro das 3 prensas hidráulicas de Córrego Dantas, ameaçando a equipe.",
        "como_preparar_10s": "Nunca perfure nem jogue com gás no PEV; procure pontos de logística reversa de aerossóis ou descarte especial.",
        "risco_contaminacao": "Crítico — Segurança dos Triadores",
    },
    {
        "item": "Pneu inservível",
        "aliases": ["pneu", "pneu velho", "camara de ar"],
        "veredito": VEREDITO_LOG_REVERSA,
        "por_que": "Pneus são resíduo de logística reversa obrigatória (Reciclanip) e não entram na coleta seletiva de secos.",
        "como_preparar_10s": "Entregue em borracharias credenciadas ou no Ecoponto municipal específico de pneus/volumosos.",
        "risco_contaminacao": "Perigoso / Logística Reversa",
    },
    {
        "item": "Lixo eletrônico (celular, cabo, carregador, computador)",
        "aliases": ["eletronico", "lixo eletronico", "celular", "carregador", "cabo usb", "computador", "teclado", "fone de ouvido", "eletrodomestico"],
        "veredito": VEREDITO_LOG_REVERSA,
        "por_que": "Contém metais pesados e componentes que exigem desmontagem especializada e não passam pela esteira de resíduos domiciliares.",
        "como_preparar_10s": "Leve a pontos de entrega de eletroeletrônicos (Green Eletron / campanhas municipais / lojas de tecnologia).",
        "risco_contaminacao": "Perigoso / Logística Reversa",
    },
    {
        "item": "Embalagem de agrotóxico / defensivo agrícola",
        "aliases": ["agrotoxico", "defensivo", "veneno agricola", "herbicida", "embalagem agricola"],
        "veredito": VEREDITO_LOG_REVERSA,
        "por_que": "Resíduo perigoso regido pela Lei 9.974/2000; contamina solo, água (UTP Rio Grande / Campo do Coelho) e intoxica triadores.",
        "como_preparar_10s": "Realize a tríplice lavagem no campo e devolva obrigatoriamente na revenda ou central do inpEV.",
        "risco_contaminacao": "Perigoso / Logística Reversa",
    },
    {
        "item": "Seringa, agulha ou resíduo perfurocortante/hospitalar",
        "aliases": ["seringa", "agulha", "insulina", "lanceta", "lixo hospitalar", "perfurocortante", "gaze com sangue"],
        "veredito": VEREDITO_LOG_REVERSA,
        "por_que": "Risco gravíssimo de acidente biológico e infecção para os 5 colaboradores da usina e coletores.",
        "como_preparar_10s": "Acondicione em recipiente rígido com tampa (ex.: garrafa de amaciante) e entregue na UBS / posto de saúde mais próximo.",
        "risco_contaminacao": "Crítico — Segurança dos Triadores",
    },
    {
        "item": "Restos de comida, cascas de frutas ou borra de café",
        "aliases": ["resto de comida", "comida", "organico", "casca de fruta", "borra de cafe", "alimento estragado"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Matéria orgânica (45,3% do RSU) gera chorume dentro do PEV e destrói instantaneamente o papelão e os plásticos limpos.",
        "como_preparar_10s": "Faça compostagem doméstica ou descarte exclusivamente na coleta de lixo comum.",
        "risco_contaminacao": "Alto",
    },
    {
        "item": "Cerâmica, porcelana, prato ou xícara quebrada",
        "aliases": ["ceramica", "porcelana", "prato quebrado", "xicara", "vaso de barro", "azulejo"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Não é vidro e não funde em recicladoras; além disso, cacos cortantes ferem os trabalhadores da esteira.",
        "como_preparar_10s": "Embrulhe em papelão/jornal resistente, identifique como cortante e envie na coleta comum.",
        "risco_contaminacao": "Crítico — Segurança dos Triadores",
    },
    {
        "item": "Entulho de obra, gesso ou madeira tratada",
        "aliases": ["entulho", "gesso", "tijolo", "madeira", "madeira tratada", "resto de obra", "cimento"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Resíduos da construção civil (RCC) danificam os equipamentos de 1.000 L / 2.500 L e não pertencem à coleta seletiva seca.",
        "como_preparar_10s": "Contrate caçamba licenciada ou consulte a Secretaria de Serviços Públicos para pequenos volumes.",
        "risco_contaminacao": "Alto",
    },
    {
        "item": "Chapa de radiografia (Raio-X)",
        "aliases": ["radiografia", "raio x", "chapa de raio x", "exame de imagem"],
        "veredito": VEREDITO_LOG_REVERSA,
        "por_que": "Contém prata e compostos químicos tóxicos que exigem reciclagem especializada fora da triagem domiciliar.",
        "como_preparar_10s": "Entregue em clínicas de imagem, hospitais ou campanhas de coleta de radiografias.",
        "risco_contaminacao": "Perigoso / Logística Reversa",
    },
    {
        "item": "Escova de dente ou fio dental",
        "aliases": ["escova de dente", "fio dental", "escova dental"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Mistura múltiplos polímeros (cabo, borracha, cerdas de nylon) e tem uso sanitário, sem separação viável na usina local.",
        "como_preparar_10s": "Descarte no lixo comum (ou em pontos voluntários específicos de logística reversa de higiene bucal).",
        "risco_contaminacao": "Médio",
    },
    {
        "item": "Tubo de pasta de dente",
        "aliases": ["pasta de dente", "tubo de creme dental", "creme dental"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Embalagem multicamada (plástico + alumínio) com resíduo pastoso que raramente é separada na triagem manual municipal.",
        "como_preparar_10s": "Descarte a caixinha de papelão no PEV e o tubo usado no lixo comum.",
        "risco_contaminacao": "Médio",
    },
    {
        "item": "Sachê de ketchup, maionese ou molho",
        "aliases": ["sache", "ketchup", "maionese", "mostarda", "sache de molho", "embalagem de molho"],
        "veredito": VEREDITO_REJEITO,
        "por_que": "Pequeno, engordurado e multicamada; vaza molho no PEV e contamina lotes inteiros de papelão limpo.",
        "como_preparar_10s": "Descarte diretamente no lixo comum.",
        "risco_contaminacao": "Alto",
    },
    {
        "item": "Tampa plástica ou metálica (garrafas e potes)",
        "aliases": ["tampa", "tampinha", "tampa plastica", "tampa metalica", "tampa de garrafa"],
        "veredito": VEREDITO_PEV,
        "por_que": "Tampinhas de PP/PEAD e tampas metálicas têm alto valor na reciclagem e projetos solidários.",
        "como_preparar_10s": "Mantenha rosqueada na garrafa vazia (ou guarde várias juntas em um pote/garrafa PET fechada para não se perderem na esteira).",
        "risco_contaminacao": "Baixo",
    },
    {
        "item": "Caixa de ovos de papelão limpa",
        "aliases": ["caixa de ovo", "bandeja de ovo", "cartela de ovo"],
        "veredito": VEREDITO_PEV,
        "por_que": "Polpa moldada de celulose limpa é reciclável junto à fração de papelão (desde que seca e sem ovo quebrado).",
        "como_preparar_10s": "Se estiver limpa e seca, empilhe e leve ao PEV; se suja de gema/clara, envie ao lixo comum ou composteira.",
        "risco_contaminacao": "Baixo",
    },
    {
        "item": "Cabide plástico rígido ou brinquedo plástico sem pilha",
        "aliases": ["cabide", "cabide plastico", "brinquedo plastico", "balde quebrado", "bacia plastica"],
        "veredito": VEREDITO_PEV,
        "por_que": "Plásticos rígidos (PP/PEAD) limpos e sem peças eletrônicas são facilmente aproveitados na triagem local.",
        "como_preparar_10s": "Retire pilhas, fios ou partes de tecido; se estiver bom, prefira doar antes de reciclar.",
        "risco_contaminacao": "Baixo",
    },
]

assert len(LOCAL_WASTE_DB) == 50, f"Esperados 50 itens locais, encontrados {len(LOCAL_WASTE_DB)}"


def normalize_text(text: str) -> str:
    """Remove acentos, pontuação excessiva e padroniza em minúsculas."""
    nfkd = unicodedata.normalize("NFKD", text or "")
    ascii_str = "".join(c for c in nfkd if not unicodedata.combining(c))
    cleaned = re.sub(r"[^a-z0-9\s]", " ", ascii_str.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def lookup_local_dictionary(query: str) -> dict[str, Any] | None:
    """Consulta instantânea e a custo zero no dicionário local de 50 itens."""
    norm_q = normalize_text(query)
    if not norm_q:
        return None

    q_tokens = set(norm_q.split())
    best_entry: dict[str, Any] | None = None
    best_score = 0.0

    for entry in LOCAL_WASTE_DB:
        candidates = [entry["item"], *entry["aliases"]]
        for cand in candidates:
            norm_c = normalize_text(cand)
            if not norm_c:
                continue
            if norm_q == norm_c:
                return {**entry, "origem": "Cache Local (50 itens — custo R$ 0)", "confianca": 1.0}

            score = 0.0
            if norm_c in norm_q:
                score = 0.85 + 0.14 * (len(norm_c) / max(len(norm_q), 1))
            elif norm_q in norm_c and len(norm_q) >= 4:
                score = 0.72 + 0.20 * (len(norm_q) / max(len(norm_c), 1))
            else:
                c_tokens = set(norm_c.split())
                stop = {"de", "da", "do", "e", "ou", "com", "sem", "para", "em", "na", "no"}
                q_sig = q_tokens - stop
                c_sig = c_tokens - stop
                if q_sig and c_sig:
                    inter = len(q_sig & c_sig)
                    if inter > 0:
                        score = (2 * inter) / (len(q_sig) + len(c_sig)) * 0.82

            if score > best_score:
                best_score = score
                best_entry = entry

    if best_entry and best_score >= 0.58:
        return {
            **best_entry,
            "origem": "Cache Local (50 itens — custo R$ 0)",
            "confianca": round(best_score, 2),
        }
    return None


def _classify_with_gemini(
    query_text: str,
    image_bytes: bytes | None,
    mime_type: str | None,
    api_key: str,
) -> dict[str, Any]:
    """Chama Gemini 2.5 Flash Multimodal calibrado para a Usina de Córrego Dantas."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    system_prompt = (
        "Você é o 'Fiscal Amigo' do Observatório de Reciclagem de Nova Friburgo (SIMIRS). "
        "A coleta seletiva local aceita apenas Resíduos Secos Recicláveis (Plástico, Papel, "
        "Metal e Vidro inteiro) levados à Usina de Triagem de Córrego Dantas (1 esteira manual, "
        "3 prensas, 5 colaboradores, atualmente com 40% de rejeito por contaminação). "
        "Responda EXCLUSIVAMENTE em JSON válido com as chaves exatas: "
        '"item", "veredito", "por_que", "como_preparar_10s", "risco_contaminacao". '
        f'O campo "veredito" DEVE ser exatamente um destes três valores: '
        f'"{VEREDITO_PEV}", "{VEREDITO_REJEITO}" ou "{VEREDITO_LOG_REVERSA}". '
        'O campo "risco_contaminacao" deve ser: "Baixo", "Médio", "Alto", '
        '"Crítico — Segurança dos Triadores" ou "Perigoso / Logística Reversa". '
        "Seja direto, educativo e considere risco de gordura/umidade ou corte para os 5 triadores."
    )

    contents: list[Any] = []
    if image_bytes:
        contents.append(
            types.Part.from_bytes(
                data=image_bytes,
                mime_type=mime_type or "image/jpeg",
            )
        )
    user_msg = (
        f"Classifique este resíduo para descarte nos PEVs/Ecopontos de Nova Friburgo: "
        f"{query_text.strip() if query_text else 'Analise o resíduo mostrado na imagem.'}"
    )
    contents.append(user_msg)

    response = client.models.generate_content(
        model=DEFAULT_GEMINI_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.1,
            response_mime_type="application/json",
        ),
    )

    payload = json.loads(response.text)
    veredito = payload.get("veredito", VEREDITO_REJEITO)
    if veredito not in {VEREDITO_PEV, VEREDITO_REJEITO, VEREDITO_LOG_REVERSA}:
        veredito = VEREDITO_REJEITO

    return {
        "item": str(payload.get("item") or query_text or "Item fotografado"),
        "veredito": veredito,
        "por_que": str(payload.get("por_que", "Avaliação calibrada para a Usina de Córrego Dantas.")),
        "como_preparar_10s": str(
            payload.get("como_preparar_10s", "Na dúvida, não misture itens úmidos ou sujos no PEV.")
        ),
        "risco_contaminacao": str(payload.get("risco_contaminacao", "Médio")),
        "origem": f"Gemini Multimodal ({DEFAULT_GEMINI_MODEL})",
        "gemini_called": True,
    }


def _offline_heuristic_fallback(query_text: str, has_image: bool) -> dict[str, Any]:
    """Fallback conservador anti-contaminação quando offline ou sem GEMINI_API_KEY."""
    norm = normalize_text(query_text)
    if any(k in norm for k in ("suj", "gordur", "molh", "comida", "organ", "banheir", "quebrad", "caco")):
        return {
            "item": query_text.strip() or "Item consultado",
            "veredito": VEREDITO_REJEITO,
            "por_que": (
                "Sinais de gordura, umidade, resíduo orgânico ou material cortante: na dúvida, "
                "evite o wishcycling para não contaminar os fardos nem ferir os 5 triadores de Córrego Dantas."
            ),
            "como_preparar_10s": "Descarte na coleta comum (protegendo pontas cortantes se houver).",
            "risco_contaminacao": "Alto",
            "origem": "Regra Preventiva Offline (Sem chave Gemini ativa)",
            "gemini_called": False,
        }
    if any(k in norm for k in ("pilh", "bater", "lampad", "remedi", "medicam", "oleo", "tinta", "eletron")):
        return {
            "item": query_text.strip() or "Item consultado",
            "veredito": VEREDITO_LOG_REVERSA,
            "por_que": "Indício de resíduo especial/perigoso que exige ponto de logística reversa próprio.",
            "como_preparar_10s": "Separe em recipiente seguro e entregue em farmácia, mercado ou ponto licenciado.",
            "risco_contaminacao": "Perigoso / Logística Reversa",
            "origem": "Regra Preventiva Offline (Sem chave Gemini ativa)",
            "gemini_called": False,
        }
    msg = (
        "Análise por foto requer GEMINI_API_KEY configurada no .env. "
        "Enquanto isso, digite o nome do item (ex.: 'caixa de pizza', 'isopor', 'vidro quebrado') "
        "para consultar o dicionário local de 50 itens."
        if has_image and not query_text.strip()
        else (
            "Item fora do dicionário local de 50 itens e sem GEMINI_API_KEY ativa. "
            "Regra de ouro anti-contaminação de Córrego Dantas: só vai ao PEV se for Plástico, "
            "Papel, Metal ou Vidro INTEIRO, 100% seco e livre de gordura/comida."
        )
    )
    return {
        "item": query_text.strip() or "Foto enviada (modo offline)",
        "veredito": VEREDITO_REJEITO,
        "por_que": msg,
        "como_preparar_10s": "Na dúvida, não deposite no PEV para não aumentar os 40% de rejeito na usina.",
        "risco_contaminacao": "Médio",
        "origem": "Fallback Offline Seguro",
        "gemini_called": False,
    }


def ensure_telemetry_file(telemetry_path: Path = TELEMETRIA_DUVIDAS_CSV) -> pd.DataFrame:
    """Garante existência do arquivo de telemetria com carga inicial identificada."""
    DATA_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    if telemetry_path.exists():
        df = pd.read_csv(telemetry_path)
        if set(TELEMETRIA_COLUMNS).issubset(df.columns):
            return df

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    seed_rows = [
        {
            "data": now_str,
            "bairro": "Centro",
            "item": "Caixa de pizza engordurada",
            "veredito": VEREDITO_REJEITO,
            "risco_contaminacao": "Alto",
        },
        {
            "data": now_str,
            "bairro": "Olaria",
            "item": "Vidro quebrado (garrafa ou pote quebrado)",
            "veredito": VEREDITO_REJEITO,
            "risco_contaminacao": "Crítico — Segurança dos Triadores",
        },
        {
            "data": now_str,
            "bairro": "Conselheiro Paulino",
            "item": "Pote de margarina ou requeijão sujo",
            "veredito": VEREDITO_REJEITO,
            "risco_contaminacao": "Alto",
        },
        {
            "data": now_str,
            "bairro": "Cônego",
            "item": "Embalagem longa vida (Tetra Pak)",
            "veredito": VEREDITO_PEV,
            "risco_contaminacao": "Médio",
        },
        {
            "data": now_str,
            "bairro": "Lumiar",
            "item": "Óleo de cozinha usado",
            "veredito": VEREDITO_LOG_REVERSA,
            "risco_contaminacao": "Alto",
        },
        {
            "data": now_str,
            "bairro": "Centro",
            "item": "Retalho têxtil / sobra de confecção / moda íntima",
            "veredito": VEREDITO_LOG_REVERSA,
            "risco_contaminacao": "Alto",
        },
    ]
    df = pd.DataFrame(seed_rows, columns=TELEMETRIA_COLUMNS)
    df.to_csv(telemetry_path, index=False)
    return df


def log_doubt_telemetry(
    bairro: str,
    item: str,
    veredito: str,
    risco_contaminacao: str,
    telemetry_path: Path = TELEMETRIA_DUVIDAS_CSV,
) -> None:
    """Persiste consulta anônima no Mapa da Contaminação (CSV local)."""
    ensure_telemetry_file(telemetry_path)
    new_row = pd.DataFrame(
        [
            {
                "data": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                "bairro": bairro.strip() if bairro else "Não informado",
                "item": item.strip()[:120],
                "veredito": veredito,
                "risco_contaminacao": risco_contaminacao,
            }
        ],
        columns=TELEMETRIA_COLUMNS,
    )
    new_row.to_csv(telemetry_path, mode="a", header=False, index=False)


def classify_waste(
    query_text: str = "",
    bairro: str = "Não informado",
    image_bytes: bytes | None = None,
    mime_type: str | None = None,
    calls_used_in_session: int = 0,
    record_telemetry: bool = True,
    telemetry_path: Path = TELEMETRIA_DUVIDAS_CSV,
) -> dict[str, Any]:
    """Classifica um resíduo (texto ou foto) priorizando cache local de 50 itens."""
    # 1. Consulta local instantânea (sempre prioritária para texto sem foto)
    if query_text.strip() and not image_bytes:
        hit = lookup_local_dictionary(query_text)
        if hit:
            result = {**hit, "gemini_called": False}
            if record_telemetry:
                log_doubt_telemetry(
                    bairro=bairro,
                    item=result["item"],
                    veredito=result["veredito"],
                    risco_contaminacao=result["risco_contaminacao"],
                    telemetry_path=telemetry_path,
                )
            return result

    # 2. Gemini 2.5 Flash Multimodal (se houver chave e cota de sessão disponível)
    api_key = get_gemini_api_key()
    if api_key and calls_used_in_session < MAX_GEMINI_CALLS_SESSION:
        try:
            result = _classify_with_gemini(
                query_text=query_text,
                image_bytes=image_bytes,
                mime_type=mime_type,
                api_key=api_key,
            )
            if record_telemetry:
                log_doubt_telemetry(
                    bairro=bairro,
                    item=result["item"],
                    veredito=result["veredito"],
                    risco_contaminacao=result["risco_contaminacao"],
                    telemetry_path=telemetry_path,
                )
            return result
        except Exception as exc:  # noqa: BLE001
            fallback = _offline_heuristic_fallback(query_text, has_image=bool(image_bytes))
            fallback["origem"] = f"Fallback Seguro (Erro temporário API: {type(exc).__name__})"
            return fallback

    # 3. Se cota esgotada ou sem chave, tenta ainda o cache local caso haja texto + foto
    if query_text.strip():
        hit = lookup_local_dictionary(query_text)
        if hit:
            result = {**hit, "gemini_called": False}
            if record_telemetry:
                log_doubt_telemetry(
                    bairro=bairro,
                    item=result["item"],
                    veredito=result["veredito"],
                    risco_contaminacao=result["risco_contaminacao"],
                    telemetry_path=telemetry_path,
                )
            return result

    result = _offline_heuristic_fallback(query_text, has_image=bool(image_bytes))
    if api_key and calls_used_in_session >= MAX_GEMINI_CALLS_SESSION:
        result["origem"] = f"Limite de sessão atingido ({MAX_GEMINI_CALLS_SESSION} chamadas) — Modo Local"

    if record_telemetry and query_text.strip():
        log_doubt_telemetry(
            bairro=bairro,
            item=result["item"],
            veredito=result["veredito"],
            risco_contaminacao=result["risco_contaminacao"],
            telemetry_path=telemetry_path,
        )
    return result
