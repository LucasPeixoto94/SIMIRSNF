/**
 * dados.js — Página secundária /dados ("Dados da Cidade"): Chart.js, simulador e auditoria FIPE.
 */

let currentCenario = 'EBMA';
let charts = {};
let expansionMap = null;
let mapLoaded = false;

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

function kpiHtml(label, value, detail, colorClass = 'text-slate-900') {
  return `
    <div class="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5">
      <div class="text-[13px] font-medium text-slate-500">${label}</div>
      <div class="font-display text-2xl font-extrabold ${colorClass} mt-1.5">${value}</div>
      <div class="text-[13px] text-slate-500 mt-1">${detail}</div>
    </div>
  `;
}

function renderOverview(data) {
  const m = data.metrics;
  const pg = data.purity_gain;

  const kpiGrid = document.getElementById('dados-kpi-grid');
  if (kpiGrid) {
    kpiGrid.innerHTML = [
      kpiHtml('Perda por contaminação', '40%', '8,0 t/mês (96 t/ano) devolvidas ao aterro', 'text-red-600'),
      kpiHtml('Lotação dos contêineres', `${formatBR(m.saturacao_fisica_pct, 1)}%`, '20,0 de 21,56 t/mês possíveis', 'text-amber-600'),
      kpiHtml('Meta oficial de 2026', `${formatBR(m.cumprimento_meta_2026_pct, 2)}%`, '12,0 t limpas vs. 281,9 t/mês de meta', 'text-civic-700'),
      kpiHtml('Recicláveis no lixo / mês', `${formatBR(m.oferta_secos_t_mes, 0)} t`, `33,6% de ${formatBR(m.rsu_total_t_mes, 0)} t de RSU`, 'text-slate-900'),
    ].join('');
  }

  // Funil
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
          x: { type: 'logarithmic', grid: { color: '#f1f5f9' } },
          y: { grid: { display: false } },
        },
      },
    });
  }

  // Pureza 60% -> 80%
  destroyChart('purity');
  const ctxPur = document.getElementById('chart-purity');
  if (ctxPur) {
    charts.purity = new Chart(ctxPur, {
      type: 'bar',
      data: {
        labels: ['Hoje (60% limpo)', 'Educação na fonte (80% limpo)'],
        datasets: [
          { label: 'Reciclado (t/mês)', data: [pg.recuperado_atual_t_mes, pg.recuperado_alvo_t_mes], backgroundColor: '#16a34a', borderRadius: 6 },
          { label: 'Perdido no aterro (t/mês)', data: [pg.rejeito_atual_t_mes, pg.rejeito_alvo_t_mes], backgroundColor: '#ef4444', borderRadius: 6 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: { x: { stacked: true, grid: { display: false } }, y: { stacked: true, grid: { color: '#f1f5f9' } } },
      },
    });
  }

  // 8 Distritos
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
              d.capacidade_total_litros === 0 ? '#dc2626' : d.capacidade_publica_litros === 0 ? '#ea580c' : '#15803d'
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
        scales: { x: { grid: { color: '#f1f5f9' } }, y: { grid: { display: false } } },
      },
    });
  }

  // Bacias (UTPs)
  destroyChart('utps');
  const ctxUtp = document.getElementById('chart-utps');
  if (ctxUtp) {
    const utps = data.utp_summary || [];
    charts.utps = new Chart(ctxUtp, {
      type: 'doughnut',
      data: {
        labels: utps.map((u) => u.utp_bacia.replace('UTP ', 'Bacia ')),
        datasets: [{ data: utps.map((u) => u.capacidade_total_litros), backgroundColor: ['#15803d', '#0ea5e9', '#f59e0b'], borderColor: '#ffffff', borderWidth: 2 }],
      },
      options: { responsive: true, maintainAspectRatio: false, cutout: '62%', plugins: { legend: { position: 'bottom' } } },
    });
  }

  // Tabela de divergências FIPE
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

  // Mapa de expansão (8 novos Ecopontos)
  if (!mapLoaded) {
    expansionMap = L.map('expansion-map').setView([-22.285, -42.515], 11);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(expansionMap);

    (data.sugestoes || []).forEach((s) => {
      const icon = L.divIcon({
        className: 'simirs-pin-wrapper',
        html: `<div class="pin-marker pin-suggestion"><span>★${s.prioridade_rank}</span></div>`,
        iconSize: [32, 32],
        iconAnchor: [16, 16],
      });
      L.marker([s.latitude, s.longitude], { icon })
        .bindPopup(`<div class="text-xs"><strong>#${s.prioridade_rank} · ${s.polo_prioritario}</strong><br/>${s.distrito_oficial}<br/>${s.justificativa}</div>`)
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
      Com esse cenário, Nova Friburgo atende <strong>${formatBR(sim.cumprimento_meta_2026_pct, 1)}% da meta de 2026</strong>
      (<strong>${formatBR(sim.recuperado_liquido_t_mes, 1)} t/mês</strong> recicladas), gera trabalho formal para
      <strong>${sim.familias_cadunico_formalizadas} das 84 famílias de catadores</strong> do CadÚnico, evita
      <strong>${formatBR(sim.co2e_total_anual_t, 0)} tCO₂e/ano</strong> e pode atrair cerca de
      <strong>R$ ${Math.round(sim.ganho_icms_ecologico_anual_brl).toLocaleString('pt-BR')}/ano</strong> extras via ICMS Ecológico RJ.
    `;
  }

  const grid = document.getElementById('sim-kpi-grid');
  if (grid) {
    grid.innerHTML = [
      kpiHtml('Reciclado líquido', `${formatBR(sim.recuperado_liquido_t_mes, 1)} t/mês`, `${sim.delta_recuperado_t_mes >= 0 ? '+' : ''}${formatBR(sim.delta_recuperado_t_mes, 1)} t vs. atual`, 'text-civic-700'),
      kpiHtml('Meta 2026 atingida', `${formatBR(sim.cumprimento_meta_2026_pct, 1)}%`, `Qualidade dos pontos: ${formatBR(sim.imhc_score, 0)}/100`, 'text-blue-700'),
      kpiHtml('Catadores formalizados', `${sim.familias_cadunico_formalizadas} / 84`, `${formatBR(sim.vagas_triagem_estimadas, 0)} postos de triagem`, 'text-slate-900'),
      kpiHtml('ICMS Ecológico RJ (est.)', `+R$ ${Math.round(sim.ganho_icms_ecologico_anual_brl).toLocaleString('pt-BR')}`, `${formatBR(sim.co2e_total_anual_t, 0)} tCO₂e evitadas/ano`, 'text-emerald-700'),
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
        el.classList.toggle('bg-white', active);
        el.classList.toggle('text-slate-900', active);
        el.classList.toggle('shadow-xs', active);
        el.classList.toggle('font-semibold', active);
        el.classList.toggle('text-slate-600', !active);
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
