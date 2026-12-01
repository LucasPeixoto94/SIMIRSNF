/**
 * dados.js — Página /dados no estilo Híbrido Moderno e Acolhedor (Bricolage Grotesque + DM Sans).
 */

let currentCenario = 'EBMA';
let charts = {};
let expansionMap = null;
let mapLoaded = false;

const CHART_FONT = { family: "'DM Sans', sans-serif", size: 12 };
const GRID_COLOR = '#E2DDD3';
const INK_COLOR = '#16211B';
const MUTED_COLOR = '#55625A';

function formatBR(num, decimals = 1) {
  if (num === null || num === undefined || Number.isNaN(Number(num))) return '0';
  return Number(num).toLocaleString('pt-BR', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function destroyChart(key) {
  if (charts[key]) {
    charts[key].destroy();
    charts[key] = null;
  }
}

function kpiCardHtml(tag, tagClass, value, detail, valueClass = 'text-ink') {
  return `
    <div class="rounded-xl border border-hairline bg-surface p-5 flex flex-col justify-between">
      <span class="inline-block self-start rounded-full ${tagClass} px-2.5 py-0.5 text-xs font-medium">${tag}</span>
      <div class="font-display text-3xl font-bold ${valueClass} mt-2.5">${value}</div>
      <div class="text-[13px] text-muted mt-1.5 leading-snug">${detail}</div>
    </div>
  `;
}

function renderOverview(data) {
  const m = data.metrics;
  const pg = data.purity_gain;

  const kpiGrid = document.getElementById('dados-kpi-grid');
  if (kpiGrid) {
    kpiGrid.innerHTML = [
      kpiCardHtml('Contaminação', 'bg-terracotta-soft text-terracotta', '40%', '8,0 t/mês (96 t/ano) devolvidas ao aterro', 'text-terracotta'),
      kpiCardHtml('Lotação atual', 'bg-ochre-soft text-ochre', `${formatBR(m.saturacao_fisica_pct, 1)}%`, '20,0 de 21,56 t/mês possíveis', 'text-ochre'),
      kpiCardHtml('Meta de 2026', 'bg-forest-soft text-forest', `${formatBR(m.cumprimento_meta_2026_pct, 2)}%`, '12,0 t limpas vs. 281,9 t/mês', 'text-forest'),
      kpiCardHtml('Secos disponíveis', 'bg-slate-blue-soft text-slate-blue', `${formatBR(m.oferta_secos_t_mes, 0)} t/mês`, `33,6% de ${formatBR(m.rsu_total_t_mes, 0)} t de RSU`, 'text-ink'),
    ].join('');
  }

  // Gráfico 1: Funil
  destroyChart('funnel');
  const ctxFunnel = document.getElementById('chart-funnel');
  if (ctxFunnel) {
    charts.funnel = new Chart(ctxFunnel, {
      type: 'bar',
      data: {
        labels: ['Recicláveis gerados', 'Meta 2026', 'Teto físico atual', 'Coletado bruto', 'Efetivamente reciclado'],
        datasets: [
          {
            label: 't/mês',
            data: data.funnel.map((f) => f.toneladas_mes),
            backgroundColor: ['#E2DDD3', '#3B6278', '#C48329', '#55625A', '#1D6342'],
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
          x: { type: 'logarithmic', grid: { color: GRID_COLOR }, ticks: { font: CHART_FONT, color: MUTED_COLOR } },
          y: { grid: { display: false }, ticks: { font: CHART_FONT, color: INK_COLOR } },
        },
      },
    });
  }

  // Gráfico 2: Pureza 60% -> 80%
  destroyChart('purity');
  const ctxPur = document.getElementById('chart-purity');
  if (ctxPur) {
    charts.purity = new Chart(ctxPur, {
      type: 'bar',
      data: {
        labels: ['Hoje (60% limpo)', 'Educação na fonte (80% limpo)'],
        datasets: [
          { label: 'Reciclado (t/mês)', data: [pg.recuperado_atual_t_mes, pg.recuperado_alvo_t_mes], backgroundColor: '#1D6342', borderRadius: 6 },
          { label: 'Perdido no aterro (t/mês)', data: [pg.rejeito_atual_t_mes, pg.rejeito_alvo_t_mes], backgroundColor: '#D4623A', borderRadius: 6 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { labels: { font: CHART_FONT, color: INK_COLOR } } },
        scales: {
          x: { stacked: true, grid: { display: false }, ticks: { font: CHART_FONT, color: INK_COLOR } },
          y: { stacked: true, grid: { color: GRID_COLOR }, ticks: { font: CHART_FONT, color: MUTED_COLOR } },
        },
      },
    });
  }

  // Gráfico 3: 8 Distritos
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
            label: 'Litros instalados',
            data: distritos.map((d) => d.capacidade_total_litros),
            backgroundColor: distritos.map((d) =>
              d.capacidade_total_litros === 0 ? '#D4623A' : d.capacidade_publica_litros === 0 ? '#C48329' : '#1D6342'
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
          x: { grid: { color: GRID_COLOR }, ticks: { font: CHART_FONT, color: MUTED_COLOR } },
          y: { grid: { display: false }, ticks: { font: CHART_FONT, color: INK_COLOR } },
        },
      },
    });
  }

  // Gráfico 4: Bacias (UTPs)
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
            backgroundColor: ['#1D6342', '#3B6278', '#C48329'],
            borderColor: '#FFFFFF',
            borderWidth: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '62%',
        plugins: { legend: { position: 'bottom', labels: { font: CHART_FONT, color: INK_COLOR } } },
      },
    });
  }

  // Tabela de divergências FIPE
  const tbody = document.getElementById('discrepancies-tbody');
  if (tbody) {
    tbody.innerHTML = (data.discrepancies || [])
      .map(
        (d) => `
        <tr>
          <td class="py-3 pr-3 font-semibold text-ink align-top">${d['Referência FIPE']}</td>
          <td class="py-3 pr-3 text-muted align-top">${d['Registrado no Relatório FIPE']}</td>
          <td class="py-3 pr-3 text-ink align-top">${d['Auditoria Técnica (Base EBMA / Q. 4-9)']}</td>
          <td class="py-3 text-muted align-top">${d['Impacto no Controle Social / PMGIRS']}</td>
        </tr>`
      )
      .join('');
  }

  // Mapa de expansão (8 novos Ecopontos)
  if (!mapLoaded) {
    expansionMap = L.map('expansion-map').setView([-22.285, -42.515], 11);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(expansionMap);

    (data.sugestoes || []).forEach((s) => {
      const svg = `
        <svg width="26" height="26" viewBox="0 0 26 26" xmlns="http://www.w3.org/2000/svg">
          <circle cx="13" cy="13" r="10" fill="#3B6278" stroke="#FFFFFF" stroke-width="2" />
          <text x="13" y="17" text-anchor="middle" fill="#FFFFFF" font-size="10" font-family="DM Sans, sans-serif" font-weight="600">${s.prioridade_rank}</text>
        </svg>
      `;
      const icon = L.divIcon({
        className: 'editorial-pin-wrapper',
        html: `<div class="editorial-pin">${svg}</div>`,
        iconSize: [26, 26],
        iconAnchor: [13, 13],
      });
      L.marker([s.latitude, s.longitude], { icon })
        .bindPopup(`<div class="text-xs"><strong>Prioridade ${s.prioridade_rank} · ${s.polo_prioritario}</strong><br/>${s.distrito_oficial}<br/>${s.justificativa}</div>`)
        .addTo(expansionMap);
    });
    mapLoaded = true;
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
      Com esse cenário, Nova Friburgo atende <strong class="text-forest font-semibold">${formatBR(sim.cumprimento_meta_2026_pct, 1)}% da meta de 2026</strong>
      (${formatBR(sim.recuperado_liquido_t_mes, 1)} t/mês recicladas), pode formalizar
      <strong class="text-ink font-semibold">${sim.familias_cadunico_formalizadas} das 84 famílias de catadores</strong> do CadÚnico, evita
      ${formatBR(sim.co2e_total_anual_t, 0)} tCO₂e por ano e estima um ganho de
      <strong class="text-forest font-semibold">R$ ${Math.round(sim.ganho_icms_ecologico_anual_brl).toLocaleString('pt-BR')}/ano</strong> via ICMS Ecológico RJ.
    `;
  }

  const grid = document.getElementById('sim-kpi-grid');
  if (grid) {
    grid.innerHTML = [
      kpiCardHtml('Reciclado líquido', 'bg-forest-soft text-forest', `${formatBR(sim.recuperado_liquido_t_mes, 1)} t`, `${sim.delta_recuperado_t_mes >= 0 ? '+' : ''}${formatBR(sim.delta_recuperado_t_mes, 1)} t/mês frente à base atual`, 'text-forest'),
      kpiCardHtml('Meta 2026 atingida', 'bg-slate-blue-soft text-slate-blue', `${formatBR(sim.cumprimento_meta_2026_pct, 1)}%`, `Conservação dos pontos: ${formatBR(sim.imhc_score, 0)}/100`, 'text-slate-blue'),
      kpiCardHtml('Catadores (CadÚnico)', 'bg-paper text-ink', `${sim.familias_cadunico_formalizadas} / 84`, `${formatBR(sim.vagas_triagem_estimadas, 0)} postos de triagem estimados`, 'text-ink'),
      kpiCardHtml('ICMS Ecológico (est.)', 'bg-ochre-soft text-ochre', `+R$ ${Math.round(sim.ganho_icms_ecologico_anual_brl).toLocaleString('pt-BR')}`, `${formatBR(sim.co2e_total_anual_t, 0)} tCO₂e evitadas por ano`, 'text-ochre'),
    ].join('');
  }
}

async function loadData(cenario = 'EBMA') {
  currentCenario = cenario;
  const resp = await fetch(`/api/dashboard/overview?cenario=${encodeURIComponent(cenario)}`);
  const data = await resp.json();
  renderOverview(data);
  await runSimulation();
}

document.addEventListener('DOMContentLoaded', () => {
  if (window.lucide) window.lucide.createIcons();

  document.querySelectorAll('.cenario-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const cen = btn.dataset.cenario;
      document.querySelectorAll('.cenario-btn').forEach((el) => {
        const active = el.dataset.cenario === cen;
        el.classList.toggle('bg-forest', active);
        el.classList.toggle('text-surface', active);
        el.classList.toggle('font-semibold', active);
        el.classList.toggle('text-muted', !active);
      });
      loadData(cen);
    });
  });

  let timer = null;
  ['sim-purity', 'sim-freq', 'sim-eco'].forEach((id) => {
    document.getElementById(id)?.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(runSimulation, 80);
    });
  });

  loadData('EBMA');
});
