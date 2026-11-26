"""Motor de Engenharia Ambiental: Auditoria Cruzada EBMA vs. FIPE 2024.

Implementa integralmente os parâmetros oficiais do PMGIRS de Nova Friburgo
(Relatório 07 FIPE, Março/2024), base operacional auditada da EBMA, inclusão
socioprodutiva de catadores (CadÚnico), emissões evitadas (tCO2e), indicadores
IMRS/IMHC e estimativa de impacto no ICMS Ecológico RJ (Lei 5.100/2007).
"""

from __future__ import annotations

import pandas as pd

from src.config import CICLOS_MES_POR_FREQUENCIA_SEMANAL, DENSIDADE_APARENTE_KG_L

# =============================================================================
# 1. PARÂMETROS DEMOGRÁFICOS E DE GERAÇÃO DE RSU
# =============================================================================
CENARIO_EBMA = "Base Real Medida EBMA"
CENARIO_FIPE = "Projeção Contratual PMGIRS/FIPE"

DEMOGRAFIA = {
    "pop_ibge_2022": 189_939,
    "pop_pmgirs_2026": 191_316,
    "pop_urbana_2026": 167_488,
    "pop_rural_2026": 23_827,
}

SERIE_HISTORICA_RSU_2017_2021 = {
    "media_t_mes": 6_889.03,
    "mediana_t_mes": 6_752.06,
    "min_t_mes": 6_643.05,
    "max_t_mes": 7_255.31,
    "per_capita_real_kg_hab_dia": 1.21,
    "per_capita_rpu_somado_fipe_kg_hab_dia": 0.183,
    "per_capita_fipe_dupla_contagem_kg_hab_dia": 1.393,
}

# Gravimetria aplicada na tabela do Quadro 5-10 vs texto do Quadro 5-8
GRAVIMETRIA_RSU_QUADRO_5_10 = {
    "Recicláveis Secos": 33.60,
    "Matéria Orgânica": 45.30,
    "Rejeitos": 21.10,
}
GRAVIMETRIA_SECOS_TEXTO_QUADRO_5_8_PCT = 39.98

# Gravimetria efetivamente recuperada na coleta seletiva local (Quadro 5-8)
GRAVIMETRIA_RECUPERADA_SELETIVA = {
    "Plásticos": 64.3,
    "Papel / Papelão": 32.1,
    "Metais": 2.7,
    "Vidro": 0.9,
}

# Fatores médios de emissões evitadas por tonelada reciclada (tCO2e / t material)
# Referência: EPA WARM / IPCC / MMA (incluindo ganho de substituição industrial + metano evitado)
FATOR_CO2E_POR_FRACAO = {
    "Plásticos": 1.65,
    "Papel / Papelão": 2.45,
    "Metais": 5.20,
    "Vidro": 0.31,
}
FATOR_CO2E_PONDERADO_NF = sum(
    (pct / 100.0) * FATOR_CO2E_POR_FRACAO[mat]
    for mat, pct in GRAVIMETRIA_RECUPERADA_SELETIVA.items()
)

# =============================================================================
# 2. OPERAÇÃO REAL, SATURAÇÃO E METAS PMGIRS 2026
# =============================================================================
OPERACAO_REAL = {
    "capacidade_total_litros": 41_500,
    "capacidade_publica_litros": 35_500,
    "capacidade_restrita_litros": 6_000,
    "qtd_locais_total": 27,
    "qtd_locais_publicos": 21,
    "qtd_locais_restritos": 6,
    "qtd_equipamentos_total": 31,
    "capacidade_t_ciclo": 2.49,  # 41.500 L * 0,06 kg/L / 1000
    "ciclos_mes_atual": 8.66,  # coleta 2x/semana
    "teto_fisico_t_mes": 21.56,  # 2,49 * 8,66 = 21,5634 t/mês
    "coleta_real_bruta_t_mes": 20.00,
    "coleta_real_anual_fipe_t": 230.80,
    "saturacao_fisica_pct": 92.75,  # 20,00 / 21,5634 * 100
    "taxa_aproveitamento_atual": 0.60,
    "taxa_rejeito_atual": 0.40,
    "recuperado_liquido_t_mes": 12.00,
    "rejeito_devolvido_aterro_t_mes": 8.00,
    "rejeito_devolvido_aterro_t_ano": 96.00,
    "meta_liquida_pmgirs_2026_t_mes": 281.91,
    "meta_bruta_2026_a_60pct_t_mes": 469.85,  # 281,91 / 0,60
    "cumprimento_meta_2026_pct": 4.26,  # 12,00 / 281,91 * 100
}

# Inclusão Social de Catadores (Quadro 4-18 CadÚnico)
CATADORES_CADUNICO = {
    "familias_cadastradas": 84,
    "familias_ate_1_sm": 83,
    "produtividade_bruta_t_mes_trabalhador": 4.0,
    "produtividade_liquida_t_mes_trabalhador": 2.4,
    "triadores_meta_2026": 117,  # ~281,91 / 2,4 = 117,46
    "renda_media_mensal_formalizada_brl": 1_850.0,
}

# Referência indicativa ICMS Ecológico RJ (Lei Estadual 5.100/2007 - INEA/CEPERJ)
# Subíndice de Coleta Seletiva dentro do IFCA (Índice Final de Conservação Ambiental)
ICMS_ECOLOGICO_REF = {
    "base_anual_potencial_coleta_seletiva_brl": 1_850_000.0,
    "nota_ifca_atual_seletiva": 0.14,  # escala 0 a 1 (baixa cobertura distrital e alta contaminação)
}


def get_scenario_metrics(cenario: str = CENARIO_EBMA) -> dict:
    """Retorna os indicadores consolidados conforme o cenário selecionado na interface."""
    if cenario == CENARIO_FIPE:
        # Projeção contratual PMGIRS/FIPE com entrada de 1,393 kg/hab/dia (dupla contagem RPU)
        rsu_total_t_mes = round(
            DEMOGRAFIA["pop_pmgirs_2026"]
            * SERIE_HISTORICA_RSU_2017_2021["per_capita_fipe_dupla_contagem_kg_hab_dia"]
            * 30.0
            / 1000.0,
            2,
        )
        pct_secos = GRAVIMETRIA_RSU_QUADRO_5_10["Recicláveis Secos"] / 100.0
        oferta_secos_t_mes = round(rsu_total_t_mes * pct_secos, 2)
        oferta_secos_texto_q58_t_mes = round(
            rsu_total_t_mes * (GRAVIMETRIA_SECOS_TEXTO_QUADRO_5_8_PCT / 100.0), 2
        )
        per_capita = SERIE_HISTORICA_RSU_2017_2021["per_capita_fipe_dupla_contagem_kg_hab_dia"]
        descricao = (
            "Projeção contratual PMGIRS/FIPE (2026): soma 1,21 kg/hab/dia (RSD) + "
            "0,183 kg/hab/dia (RPU) = 1,39 kg/hab/dia sobre 191.316 hab, aplicando "
            "33,60% de recicláveis na tabela do Quadro 5-10."
        )
    else:
        rsu_total_t_mes = SERIE_HISTORICA_RSU_2017_2021["media_t_mes"]
        oferta_secos_t_mes = round(
            rsu_total_t_mes * (GRAVIMETRIA_RSU_QUADRO_5_10["Recicláveis Secos"] / 100.0), 2
        )
        oferta_secos_texto_q58_t_mes = round(
            rsu_total_t_mes * (GRAVIMETRIA_SECOS_TEXTO_QUADRO_5_8_PCT / 100.0), 2
        )
        per_capita = SERIE_HISTORICA_RSU_2017_2021["per_capita_real_kg_hab_dia"]
        descricao = (
            "Base Real Medida EBMA (Quadro 4-9 FIPE 2017–2021): média histórica de "
            "6.889,03 t/mês (1,21 kg/hab/dia de RSU total) e 33,60% de recicláveis secos "
            "(2.314,71 t/mês), com 41.500 L auditados em campo."
        )

    coleta_bruta = OPERACAO_REAL["coleta_real_bruta_t_mes"]
    recuperado = OPERACAO_REAL["recuperado_liquido_t_mes"]
    meta_2026 = OPERACAO_REAL["meta_liquida_pmgirs_2026_t_mes"]

    return {
        "cenario": cenario,
        "descricao": descricao,
        "rsu_total_t_mes": rsu_total_t_mes,
        "per_capita_kg_hab_dia": per_capita,
        "oferta_secos_t_mes": oferta_secos_t_mes,
        "oferta_secos_texto_q58_t_mes": oferta_secos_texto_q58_t_mes,
        "meta_liquida_2026_t_mes": meta_2026,
        "meta_bruta_2026_t_mes": OPERACAO_REAL["meta_bruta_2026_a_60pct_t_mes"],
        "teto_fisico_t_mes": OPERACAO_REAL["teto_fisico_t_mes"],
        "coleta_real_t_mes": coleta_bruta,
        "recuperado_liquido_t_mes": recuperado,
        "rejeito_aterro_t_mes": OPERACAO_REAL["rejeito_devolvido_aterro_t_mes"],
        "rejeito_aterro_t_ano": OPERACAO_REAL["rejeito_devolvido_aterro_t_ano"],
        "saturacao_fisica_pct": round((coleta_bruta / OPERACAO_REAL["teto_fisico_t_mes"]) * 100.0, 2),
        "cumprimento_meta_2026_pct": round((recuperado / meta_2026) * 100.0, 2),
        "desvio_secos_aterro_pct": round((recuperado / oferta_secos_t_mes) * 100.0, 2),
    }


def get_saturation_funnel(cenario: str = CENARIO_EBMA) -> pd.DataFrame:
    """Retorna os 5 estágios do Funil de Saturação da Coleta Seletiva."""
    m = get_scenario_metrics(cenario)
    return pd.DataFrame(
        [
            {
                "etapa": "1. Oferta de Secos Recicláveis (33,6%)",
                "toneladas_mes": m["oferta_secos_t_mes"],
                "detalhe": f"{m['rsu_total_t_mes']:,.2f} t/mês RSU total ({m['cenario']})",
            },
            {
                "etapa": "2. Meta Líquida PMGIRS 2026",
                "toneladas_mes": m["meta_liquida_2026_t_mes"],
                "detalhe": "Exige 469,85 t/mês brutas a 60% de pureza",
            },
            {
                "etapa": "3. Teto Físico Instalado (41.500 L, 2x/sem)",
                "toneladas_mes": m["teto_fisico_t_mes"],
                "detalhe": "2,49 t/ciclo × 8,66 ciclos/mês (densidade 0,06 kg/L)",
            },
            {
                "etapa": "4. Coleta Bruta Real (EBMA)",
                "toneladas_mes": m["coleta_real_t_mes"],
                "detalhe": "92,75% de saturação física (230,8 t/ano no Q. 5-8)",
            },
            {
                "etapa": "5. Efetivamente Triado (60% pureza)",
                "toneladas_mes": m["recuperado_liquido_t_mes"],
                "detalhe": "40% de rejeito = 8,0 t/mês (96 t/ano) perdidos p/ aterro",
            },
        ]
    )


def get_purity_gain_comparison(
    coleta_bruta_t_mes: float = 20.0,
    pureza_atual: float = 0.60,
    pureza_alvo: float = 0.80,
) -> dict:
    """Simula o ganho imediato de elevar a pureza na fonte sem aumentar frota ou PEVs."""
    rec_atual = round(coleta_bruta_t_mes * pureza_atual, 2)
    rec_alvo = round(coleta_bruta_t_mes * pureza_alvo, 2)
    rej_atual = round(coleta_bruta_t_mes - rec_atual, 2)
    rej_alvo = round(coleta_bruta_t_mes - rec_alvo, 2)
    ganho_mes = round(rec_alvo - rec_atual, 2)
    ganho_ano = round(ganho_mes * 12.0, 2)
    co2e_ano = round(ganho_ano * FATOR_CO2E_PONDERADO_NF, 2)

    return {
        "coleta_bruta_t_mes": coleta_bruta_t_mes,
        "pureza_atual_pct": round(pureza_atual * 100.0, 1),
        "pureza_alvo_pct": round(pureza_alvo * 100.0, 1),
        "recuperado_atual_t_mes": rec_atual,
        "recuperado_alvo_t_mes": rec_alvo,
        "rejeito_atual_t_mes": rej_atual,
        "rejeito_alvo_t_mes": rej_alvo,
        "ganho_mensal_t": ganho_mes,
        "ganho_anual_t": ganho_ano,
        "co2e_evitado_anual_t": co2e_ano,
    }


def get_fipe_audit_discrepancies() -> pd.DataFrame:
    """Retorna tabela transparente das divergências auditadas no Relatório 07 FIPE (Mar/2024)."""
    return pd.DataFrame(
        [
            {
                "Referência FIPE": "Quadro 5-8 (Geração Per Capita)",
                "Registrado no Relatório FIPE": (
                    "Atribuiu 1,21 kg/hab/dia apenas a RSD e somou +0,183 kg/hab/dia de RPU, "
                    "elevando a entrada para 1,39 kg/hab/dia."
                ),
                "Auditoria Técnica (Base EBMA / Q. 4-9)": (
                    "A série histórica real (2017–2021) de 6.889,03 t/mês já equivale a "
                    "1,21 kg/hab/dia de RSU TOTAL (dupla contagem de RPU)."
                ),
                "Impacto no Controle Social / PMGIRS": (
                    "Superestima a massa de entrada projetada e distorce o denominador das metas "
                    "contratuais de desvio do aterro."
                ),
            },
            {
                "Referência FIPE": "Quadro 5-8 vs. Quadro 5-10 (Gravimetria)",
                "Registrado no Relatório FIPE": (
                    "Texto do Quadro 5-8 declara 39,98% de recicláveis secos, mas a tabela do "
                    "Quadro 5-10 aplica 33,60% recicláveis, 45,30% orgânicos e 21,10% rejeitos."
                ),
                "Auditoria Técnica (Base EBMA / Q. 4-9)": (
                    "Adotada a tabela efetivamente calculada do Quadro 5-10 (33,60% = "
                    "2.314,71 t/mês na base EBMA) mantendo rastreabilidade das duas cifras."
                ),
                "Impacto no Controle Social / PMGIRS": (
                    "Diferença de 6,38 pontos percentuais (~440 t/mês de oferta teórica de secos)."
                ),
            },
            {
                "Referência FIPE": "Quadro 4-15 (Inventário de Pontos)",
                "Registrado no Relatório FIPE": (
                    "Omitiu os 7 Ecopontos de 2.500 L instalados nas praças públicas "
                    "(17.500 L ausentes do inventário)."
                ),
                "Auditoria Técnica (Base EBMA / Q. 4-9)": (
                    "Auditados 27 locais reais: 7 Ecopontos (17.500 L) + 20 locais de PEVs "
                    "(24 equipamentos / 24.000 L) = 31 equipamentos / 41.500 L totais."
                ),
                "Impacto no Controle Social / PMGIRS": (
                    "Subestima em 42,2% a capacidade instalada real e oculta a infraestrutura "
                    "das principais praças."
                ),
            },
            {
                "Referência FIPE": "Quadro 4-15 (Geocodificação e Endereços)",
                "Registrado no Relatório FIPE": (
                    "8 endereços embaralhados entre linhas e erro longitudinal de ~309 m "
                    "na coordenada do PEV 12 (Garagem EBMA Córrego Dantas)."
                ),
                "Auditoria Técnica (Base EBMA / Q. 4-9)": (
                    "Todos os 27 pares latitude/longitude conferidos e padronizados, separando "
                    "os 21 pontos públicos abertos (35.500 L) dos 6 pontos restritos (6.000 L)."
                ),
                "Impacto no Controle Social / PMGIRS": (
                    "Evita que cidadãos façam viagens perdidas até condomínios fechados ou "
                    "coordenadas imprecisas."
                ),
            },
            {
                "Referência FIPE": "Cobertura Distrital e Eficiência da Usina",
                "Registrado no Relatório FIPE": (
                    "Coleta de 230,8 t/ano (~20 t/mês) frente à meta líquida de 281,91 t/mês em 2026 "
                    "sem quantificar a saturação física dos contêineres."
                ),
                "Auditoria Técnica (Base EBMA / Q. 4-9)": (
                    "Rede opera a 92,75% de saturação física com 40% de rejeito (8 t/mês perdidos) "
                    "e deixa o 2º Distrito (Riograndina) com 0 L (Deserto Total)."
                ),
                "Impacto no Controle Social / PMGIRS": (
                    "Demonstra que educação anti-wishcycling + novos Ecopontos em desertos "
                    "são pré-condições para atingir a meta de 2026."
                ),
            },
        ]
    )


def get_utp_summary(pevs_df: pd.DataFrame) -> pd.DataFrame:
    """Resume capacidade instalada e participação percentual por Bacia Hidrográfica (UTP)."""
    total_l = float(pevs_df["capacidade_total_litros"].sum())
    notas_utp = {
        "UTP Rio Bengalas": "Eixo urbano central (Sede, Conselheiro Paulino, Amparo e Mury)",
        "UTP Rio Macaé": "Área sensível — APA Macaé de Cima / nascentes e turismo serrano",
        "UTP Rio Grande": "Eixo agrícola/norte (Campo do Coelho, Córrego Dantas e Riograndina)",
    }

    grouped = (
        pevs_df.groupby("utp_bacia", as_index=False)
        .agg(
            qtd_locais=("id_ponto", "count"),
            qtd_publicos=("publico_aberto", "sum"),
            qtd_equipamentos=("quantidade_equipamentos", "sum"),
            capacidade_total_litros=("capacidade_total_litros", "sum"),
        )
        .sort_values("capacidade_total_litros", ascending=False)
    )
    grouped["participacao_pct"] = (grouped["capacidade_total_litros"] / total_l * 100.0).round(2)
    grouped["relevancia_ambiental"] = grouped["utp_bacia"].map(notas_utp)
    return grouped


def simulate_expansion(
    taxa_pureza: float = 0.60,
    freq_semanal: int = 2,
    novos_ecopontos_2500l: int = 0,
    cenario: str = CENARIO_EBMA,
) -> dict:
    """Simula expansão da rede, pureza na triagem, catadores, tCO2e e ICMS Ecológico RJ."""
    m = get_scenario_metrics(cenario)
    taxa_pureza = max(0.50, min(0.95, float(taxa_pureza)))
    freq_semanal = max(1, min(6, int(freq_semanal)))
    novos_ecopontos_2500l = max(0, min(30, int(novos_ecopontos_2500l)))

    # Volume e capacidade mensal (mantendo fator de ocupação operacional atual de 92,75%)
    fator_ocupacao = OPERACAO_REAL["coleta_real_bruta_t_mes"] / OPERACAO_REAL["teto_fisico_t_mes"]
    volume_novo_l = OPERACAO_REAL["capacidade_total_litros"] + (novos_ecopontos_2500l * 2_500)
    t_por_ciclo = (volume_novo_l * DENSIDADE_APARENTE_KG_L) / 1000.0
    ciclos_mes = freq_semanal * CICLOS_MES_POR_FREQUENCIA_SEMANAL
    teto_mensal_t = t_por_ciclo * ciclos_mes

    # A coleta bruta estimada não excede a oferta de secos do município
    coleta_bruta_sim_t_mes = min(teto_mensal_t * fator_ocupacao, m["oferta_secos_t_mes"])
    recuperado_liquido_t_mes = coleta_bruta_sim_t_mes * taxa_pureza
    rejeito_sim_t_mes = coleta_bruta_sim_t_mes * (1.0 - taxa_pureza)

    # Ganho líquido frente à linha de base (12,00 t/mês recuperadas hoje)
    delta_recuperado_t_mes = recuperado_liquido_t_mes - OPERACAO_REAL["recuperado_liquido_t_mes"]
    delta_recuperado_t_ano = delta_recuperado_t_mes * 12.0

    # Meta PMGIRS 2026 & IMRS (Redução de Secos no Aterro)
    meta_2026 = OPERACAO_REAL["meta_liquida_pmgirs_2026_t_mes"]
    cumprimento_meta_2026_pct = min(100.0, (recuperado_liquido_t_mes / meta_2026) * 100.0)
    cumprimento_meta_2026_bruto_pct = (recuperado_liquido_t_mes / meta_2026) * 100.0
    imrs_pct = (recuperado_liquido_t_mes / m["oferta_secos_t_mes"]) * 100.0

    # IMHC (Manutenção e Higienização de Contêineres - escala 0 a 100)
    # Melhora com frequência de coleta adequada e maior pureza (menos chorume/descaracterização)
    imhc_score = min(
        100.0,
        round(
            35.0
            + ((taxa_pureza - 0.60) / 0.30) * 35.0
            + ((min(freq_semanal, 4) - 1) / 3.0) * 20.0
            + min(novos_ecopontos_2500l / 15.0, 1.0) * 10.0,
            1,
        ),
    )

    # Inclusão de Catadores (Quadro 4-18 CadÚnico: 84 famílias, 2,4 t líquidas / trabalhador / mês)
    vagas_triagem = recuperado_liquido_t_mes / CATADORES_CADUNICO["produtividade_liquida_t_mes_trabalhador"]
    familias_formalizadas = min(CATADORES_CADUNICO["familias_cadastradas"], int(round(vagas_triagem)))
    cobertura_cadunico_pct = (
        familias_formalizadas / CATADORES_CADUNICO["familias_cadastradas"]
    ) * 100.0
    massa_renda_anual_brl = (
        vagas_triagem * CATADORES_CADUNICO["renda_media_mensal_formalizada_brl"] * 12.0
    )

    # Emissões evitadas (tCO2e/ano)
    co2e_total_anual_t = recuperado_liquido_t_mes * 12.0 * FATOR_CO2E_PONDERADO_NF
    co2e_adicional_anual_t = delta_recuperado_t_ano * FATOR_CO2E_PONDERADO_NF

    # ICMS Ecológico RJ (Lei Estadual 5.100/2007 - Subíndice Coleta Seletiva / IFCA)
    # Combina avanço no cumprimento da meta (60%), pureza/qualidade (20%) e capilaridade distrital (20%)
    capilaridade_fator = min(1.0, (21 + novos_ecopontos_2500l) / 35.0)
    nota_ifca_simulada = min(
        1.0,
        round(
            0.10
            + 0.55 * min(1.0, recuperado_liquido_t_mes / meta_2026)
            + 0.20 * ((taxa_pureza - 0.50) / 0.40)
            + 0.15 * capilaridade_fator,
            3,
        ),
    )
    delta_ifca = max(0.0, nota_ifca_simulada - ICMS_ECOLOGICO_REF["nota_ifca_atual_seletiva"])
    ganho_icms_anual_brl = round(
        delta_ifca * ICMS_ECOLOGICO_REF["base_anual_potencial_coleta_seletiva_brl"], 2
    )

    return {
        "cenario": cenario,
        "volume_total_litros": volume_novo_l,
        "t_por_ciclo": round(t_por_ciclo, 2),
        "ciclos_mes": round(ciclos_mes, 2),
        "teto_mensal_t": round(teto_mensal_t, 2),
        "coleta_bruta_t_mes": round(coleta_bruta_sim_t_mes, 2),
        "recuperado_liquido_t_mes": round(recuperado_liquido_t_mes, 2),
        "rejeito_aterro_t_mes": round(rejeito_sim_t_mes, 2),
        "delta_recuperado_t_mes": round(delta_recuperado_t_mes, 2),
        "delta_recuperado_t_ano": round(delta_recuperado_t_ano, 2),
        "cumprimento_meta_2026_pct": round(cumprimento_meta_2026_bruto_pct, 2),
        "cumprimento_meta_2026_cap_pct": round(cumprimento_meta_2026_pct, 2),
        "imrs_pct": round(imrs_pct, 2),
        "imhc_score": imhc_score,
        "vagas_triagem_estimadas": round(vagas_triagem, 1),
        "familias_cadunico_formalizadas": familias_formalizadas,
        "cobertura_cadunico_pct": round(cobertura_cadunico_pct, 1),
        "massa_renda_anual_brl": round(massa_renda_anual_brl, 2),
        "co2e_total_anual_t": round(co2e_total_anual_t, 2),
        "co2e_adicional_anual_t": round(co2e_adicional_anual_t, 2),
        "nota_ifca_seletiva": nota_ifca_simulada,
        "ganho_icms_ecologico_anual_brl": ganho_icms_anual_brl,
    }
