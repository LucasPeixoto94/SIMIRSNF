/**
 * dashboard.js — Tela "Raio-X da Cidade" (Chart.js, 8 Distritos, Simulador em tempo real e Mapa de Expansão).
 */

import { formatBR } from '/static/js/app.js';

let currentCenario = 'EBMA';
let overviewData = null;
let charts = {};
let expansionMap = null;
let expansionLoaded = false;

function destroyChart(key) {
  if (charts[key]) {
    charts[key].destroy();
    charts[key] = null;
  }
}

function kpiCardHtml(label, value, sub, tooltip, accent = 'text-slate-900') {
  return `
    <div class="bg-white rounded-2xl border border-slate-200 shadow-sm p-4 flex flex-col justify-between">
      <div class="flex items-start justify-between gap-2">
        <span class="text-xs font-semibold text-slate-500">${label}</span>
        <span tabindex="0" class="kpi-tip text-slate-400 hover:text-slate-700 cursor-help shrink-0">
          <i data-lucide="help-circle" class="w-3.5 h-3.5"></i>
          <span class="kpi-tip-text">${tooltip}</span>
        </span>
      </div>
      <div class="font-display text-2xl font-extrabold ${accent} mt-2">${value}</div>
      <div class="text-xs text-slate-500 mt-1">${sub}</div>
    </div>
  `;
}

function renderAtualPanel(data) {
  const m = data.metrics;
  const pg = data.purity_gain;

  const kpiGrid = document.getElementById('kpi-atual-grid');
  if (kpiGrid) {
    kpiGrid.innerHTML = [
      kpiCardHtml(
        'Desperdício por Contaminação',
        '4 de cada 10',
        '8,0 t/mês (96 t/ano) vão para o aterro',
        '40% do material recolhido nos pontos verdes chega sujo de comida ou lixo comum e é descartado na Usina de Córrego Dantas.',
        'text-red-600'
      ),
      kpiCardHtml(
        'Lotação dos Pontos Atuais',
        `${formatBR(m.saturacao_fisica_pct, 1)}%`,
        '20,0 t coletadas de 21,56 t possíveis/mês',
        'Os 31 contêineres da cidade (41.500 L) já operam quase no limite físico coletando 2x por semana.',
        'text-amber-600'
      ),
      kpiCardHtml(
        'Meta Oficial de 2026',
        `${formatBR(m.cumprimento_meta_2026_pct, 2)}%`,
        '12,0 t/mês limpas vs. 281,9 t/mês de meta',
        'Compara as 12 toneladas realmente recicladas hoje com a meta do Plano Municipal de Resíduos (FIPE 2024).',
        'text-civic-700'
      ),
      kpiCardHtml(
        'Recicláveis Disponíveis / Mês',
        `${formatBR(m.oferta_secos_t_mes, 0)} t`,
        `33,6% de ${formatBR(m.rsu_total_t_mes, 0)} t de lixo total`,
        'Parcela de plástico, papel, metal e vidro presente no lixo gerado mensalmente em Nova Friburgo.',
        'text-slate-900'
      ),
    ].join('');
  }

  // Gráfico 1: Funil de capacidade (barra horizontal limpa)
  destroyChart('funnel');
  const ctxFunnel = document.getElementById('chart-funnel');
  if (ctxFunnel) {
    const labels = [
      'Recicláveis no lixo da cidade',
      'Meta oficial 2026',
      'Teto físico dos pontos hoje',
      'Coletado pelos caminhões',
      'Efetivamente reciclado',
    ];
    const values = data.funnel.map((f) => f.toneladas_mes);
    charts.funnel = new Chart(ctxFunnel, {
      type: 'bar',
      data: {
        labels,
        datasets: [
          {
            label: 'Toneladas / mês',
            data: values,
            backgroundColor: ['#cbd5e1', '#3b82f6', '#f59e0b', '#16a34a', '#15803d'],
            borderRadius: 6,
          },
        ],
      },
      options: {
        indexAxis: 'y',
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: { type: 'logarithmic', grid: { color: '#f1f5f9' }, title: { display: true, text: 'Escala logarítmica (t/mês)' } },
          y: { grid: { display: false } },
        },
      },
    });
  }

  // Gráfico 2: Ganho imediato 60% -> 80%
  destroyChart('purity');
  const ctxPurity = document.getElementById('chart-purity');
  if (ctxPurity) {
    charts.purity = new Chart(ctxPurity, {
      type: 'bar',
      data: {
        labels: ['Hoje (60% limpo)', 'Educação na fonte (80% limpo)'],
        datasets: [
          {
            label: 'Salvo e reciclado (t/mês)',
            data: [pg.recuperado_atual_t_mes, pg.recuperado_alvo_t_mes],
            backgroundColor: '#16a34a',
            borderRadius: 6,
          },
          {
            label: 'Perdido no aterro por sujeira (t/mês)',
            data: [pg.rejeito_atual_t_mes, pg.rejeito_alvo_t_mes],
            backgroundColor: '#ef4444',
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { stacked: true, grid: { display: false } },
          y: { stacked: true, grid: { color: '#f1f5f9' }, title: { display: true, text: 'Toneladas / mês' } },
        },
      },
    });
  }

  // Tabela de divergências FIPE (no accordion de rodapé)
  const tbody = document.getElementById('discrepancies-tbody');
  if (tbody) {
    tbody.innerHTML = (data.discrepancies || [])
      .map(
        (d) => `
        <tr>
          <td class="py-2.5 pr-3 font-semibold text-slate-900 align-top">${d['Referência FIPE']}</td>
          <td class="py-2.5 pr-3 align-top">${d['Registrado no Relatório FIPE']}</td>
          <td class="py-2.5 pr-3 align-top">${d['Auditoria Técnica (Base EBMA / Q. 4-9)']}</td>
          <td class="py-2.5 align-top">${d['Impacto no Controle Social / PMGIRS']}</td>
        </tr>`
      )
      .join('');
  }

  if (window.lucide) window.lucide.createIcons();
}

function renderDistrictsPanel(data) {
  const distritos = [...(data.distritos || [])].sort((a, b) => b.capacidade_total_litros - a.capacidade_total_litros);

  destroyChart('districts');
  const ctxDist = document.getElementById('chart-districts');
  if (ctxDist) {
    charts.districts = new Chart(ctxDist, {
      type: 'bar',
      data: {
        labels: distritos.map((d) => d.distrito_oficial.replace(/^\dº Distrito - /, '')),
        datasets: [
          {
            label: 'Capacidade instalada (Litros)',
            data: distritos.map((d) => d.capacidade_total_litros),
            backgroundColor: distritos.map((d) =>
              d.capacidade_total_litros === 0
                ? '#dc2626'
                : d.capacidade_publica_litros === 0
                ? '#ea580c'
                : '#15803d'
            ),
            borderRadius: 6,
          },
        ],
      },
      options: {
        indexAxis: 'y',
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: { grid: { color: '#f1f5f9' }, title: { display: true, text: 'Litros instalados' } },
          y: { grid: { display: false } },
        },
      },
    });
  }

  destroyChart('utps');
  const ctxUtp = document.getElementById('chart-utps');
  if (ctxUtp) {
    const utps = data.utp_summary || [];
    charts.utps = new Chart(ctxUtp, {
      type: 'doughnut',
      data: {
        labels: utps.map((u) => u.utp_bacia.replace('UTP ', 'Bacia ')),
        datasets: [
          {
            data: utps.map((u) => u.capacidade_total_litros),
            backgroundColor: ['#15803d', '#0ea5e9', '#f59e0b'],
            borderWidth: 2,
            borderColor: '#ffffff',
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '62%',
        plugins: {
          legend: { position: 'bottom' },
        },
      },
    });
  }
}

async function runSimulation() {
  const purity = Number(document.getElementById('sim-purity')?.value || 80);
  const freq = Number(document.getElementById('sim-freq')?.value || 3);
  const eco = Number(document.getElementById('sim-eco')?.value || 8);

  document.getElementById('sim-purity-val').textContent = `${purity}% limpo`;
  document.getElementById('sim-freq-val').textContent = `${freq}x / semana`;
  document.getElementById('sim-eco-val').textContent = `+${eco} Ecopontos`;

  const params = new URLSearchParams({
    taxa_pureza: String(purity / 100),
    freq_semanal: String(freq),
    novos_ecopontos: String(eco),
    cenario: currentCenario,
  });

  const resp = await fetch(`/api/dashboard/simulate?${params.toString()}`);
  const sim = await resp.json();

  const banner = document.getElementById('sim-summary-banner');
  if (banner) {
    banner.innerHTML = `
      Com esse cenário, Nova Friburgo passa a atender <strong>${formatBR(sim.cumprimento_meta_2026_pct, 1)}% da meta de 2026</strong>
      (reciclando <strong>${formatBR(sim.recuperado_liquido_t_mes, 1)} t/mês</strong>), pode gerar trabalho formal para
      <strong>${sim.familias_cadunico_formalizadas} das 84 famílias de catadores</strong> do CadÚnico, evita
      <strong>${formatBR(sim.co2e_total_anual_t, 0)} tCO₂e/ano</strong> e pode atrair cerca de
      <strong>R$ ${Math.round(sim.ganho_icms_ecologico_anual_brl).toLocaleString('pt-BR')}/ano</strong> extras via ICMS Ecológico RJ.
    `;
  }

  const grid = document.getElementById('sim-kpi-grid');
  if (grid) {
    grid.innerHTML = [
      kpiCardHtml(
        'Material Limpo / Mês',
        `${formatBR(sim.recuperado_liquido_t_mes, 1)} t`,
        `${sim.delta_recuperado_t_mes >= 0 ? '+' : ''}${formatBR(sim.delta_recuperado_t_mes, 1)} t frente às 12 t atuais`,
        'Massa de recicláveis efetivamente aproveitada na esteira após triagem.',
        'text-civic-700'
      ),
      kpiCardHtml(
        'Meta 2026 Atingida',
        `${formatBR(sim.cumprimento_meta_2026_pct, 1)}%`,
        `Higienização / conservação: ${formatBR(sim.imhc_score, 0)}/100`,
        'Progresso em relação às 281,91 toneladas líquidas mensais previstas para 2026.',
        'text-blue-700'
      ),
      kpiCardHtml(
        'Catadores Formalizados',
        `${sim.familias_cadunico_formalizadas} / 84`,
        `${formatBR(sim.vagas_triagem_estimadas, 0)} postos (~R$ ${formatBR(sim.massa_renda_anual_brl / 1000, 0)} mil/ano)`,
        'Famílias do CadÚnico de Nova Friburgo (83 com renda até 1 salário mínimo) absorvidas pela triagem.',
        'text-slate-900'
      ),
      kpiCardHtml(
        'ICMS Ecológico RJ (Est.)',
        `+R$ ${Math.round(sim.ganho_icms_ecologico_anual_brl).toLocaleString('pt-BR')}`,
        `${formatBR(sim.co2e_total_anual_t, 0)} tCO₂e evitadas/ano`,
        'Estimativa anual de repasse estadual adicional (Lei 5.100/2007) conforme avanço na coleta seletiva.',
        'text-emerald-700'
      ),
    ].join('');
    if (window.lucide) window.lucide.createIcons();
  }
}

async function ensureExpansionMap() {
  if (!overviewData) return;
  if (!expansionMap) {
    expansionMap = L.map('leaflet-expansion-map').setView([-22.285, -42.515], 11);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(expansionMap);
  }

  if (!expansionLoaded) {
    const ptResp = await fetch('/api/points?include_restricted=true');
    const ptData = await ptResp.json();
    (ptData.points || []).forEach((p) => {
      L.circleMarker([p.latitude, p.longitude], {
        radius: p.publico_aberto ? 5 : 4,
        color: p.publico_aberto ? '#15803d' : '#94a3b8',
        fillOpacity: 0.7,
      })
        .bindTooltip(`Atual: ${p.local_padronizado} (${p.bairro})`)
        .addTo(expansionMap);
    });

    (overviewData.sugestoes || []).forEach((s) => {
      const icon = L.divIcon({
        className: 'simirs-pin-wrapper',
        html: `<div class="simirs-pin simirs-pin-suggestion"><span>★${s.prioridade_rank}</span></div>`,
        iconSize: [32, 32],
        iconAnchor: [16, 16],
      });
      L.marker([s.latitude, s.longitude], { icon })
        .bindPopup(
          `<div class="text-xs"><strong>#${s.prioridade_rank} · ${s.polo_prioritario}</strong><br/>${s.distrito_oficial}<br/>${s.justificativa}</div>`
        )
        .addTo(expansionMap);
    });
    expansionLoaded = true;
  }

  setTimeout(() => expansionMap?.invalidateSize(), 120);
}

async function loadOverview(cenario = 'EBMA') {
  currentCenario = cenario;
  const resp = await fetch(`/api/dashboard/overview?cenario=${encodeURIComponent(cenario)}`);
  overviewData = await resp.json();
  renderAtualPanel(overviewData);
  renderDistrictsPanel(overviewData);
  await runSimulation();
}

export function onDashboardVisible() {
  if (!overviewData) {
    loadOverview(currentCenario);
  } else {
    setTimeout(() => expansionMap?.invalidateSize(), 120);
  }
}

export function initDashboardView() {
  // Sub-abas internas
  document.querySelectorAll('.dash-subtab').forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = btn.dataset.subtab;
      document.querySelectorAll('.dash-subtab').forEach((el) => {
        const active = el.dataset.subtab === target;
        el.classList.toggle('bg-white', active);
        el.classList.toggle('text-slate-900', active);
        el.classList.toggle('shadow-sm', active);
        el.classList.toggle('font-semibold', active);
        el.classList.toggle('text-slate-600', !active);
      });
      document.querySelectorAll('.dash-panel').forEach((panel) => {
        panel.classList.toggle('hidden', panel.id !== `subtab-${target}`);
      });
      if (target === 'simulador') {
        ensureExpansionMap();
      }
    });
  });

  // Seletor de cenário EBMA vs FIPE
  document.querySelectorAll('.cenario-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const cen = btn.dataset.cenario;
      document.querySelectorAll('.cenario-btn').forEach((el) => {
        const active = el.dataset.cenario === cen;
        el.classList.toggle('bg-civic-700', active);
        el.classList.toggle('text-white', active);
        el.classList.toggle('font-semibold', active);
        el.classList.toggle('text-slate-600', !active);
      });
      loadOverview(cen);
    });
  });

  // Sliders do simulador (debounced)
  let simTimer = null;
  ['sim-purity', 'sim-freq', 'sim-eco'].forEach((id) => {
    document.getElementById(id)?.addEventListener('input', () => {
      clearTimeout(simTimer);
      simTimer = setTimeout(runSimulation, 80);
    });
  });
}
