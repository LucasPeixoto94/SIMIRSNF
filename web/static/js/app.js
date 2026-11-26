/**
 * app.js — Roteamento SPA sem reload, estado global, modal de governança e helpers.
 */

import { initMapView, focusPointOnMap, refreshMapPoints } from '/static/js/map.js';
import { initClassifierView } from '/static/js/classifier.js';
import { initAuditorView, preselectAuditPoint, refreshAuditReports } from '/static/js/auditor.js';
import { initDashboardView, onDashboardVisible } from '/static/js/dashboard.js';

export const state = {
  currentView: 'map',
  health: null,
  allPoints: [],
  bairros: [],
  usina: null,
};

export function showToast(message, durationMs = 3400) {
  const box = document.getElementById('toast-box');
  if (!box) return;
  box.textContent = message;
  box.classList.remove('hidden');
  clearTimeout(box._timer);
  box._timer = setTimeout(() => box.classList.add('hidden'), durationMs);
}

export function statusColorHex(status) {
  if (status === 'Reciclável Limpo') return '#10b981';
  if (status === 'Contaminação Leve') return '#f59e0b';
  if (status === 'Descaracterizado / Lixo Comum' || status === 'Transbordando / Sem coleta') return '#ef4444';
  return '#94a3b8';
}

export function statusBadgeClasses(status) {
  if (status === 'Reciclável Limpo') return 'bg-emerald-50 text-emerald-800 border-emerald-200';
  if (status === 'Contaminação Leve') return 'bg-amber-50 text-amber-800 border-amber-200';
  if (status === 'Descaracterizado / Lixo Comum' || status === 'Transbordando / Sem coleta') {
    return 'bg-red-50 text-red-800 border-red-200';
  }
  return 'bg-slate-100 text-slate-700 border-slate-200';
}

export function formatBR(num, decimals = 1) {
  if (num === null || num === undefined || Number.isNaN(Number(num))) return '—';
  return Number(num).toLocaleString('pt-BR', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function navigateTo(viewName, options = {}) {
  state.currentView = viewName;

  document.querySelectorAll('.spa-view').forEach((sec) => {
    sec.classList.toggle('hidden', sec.id !== `view-${viewName}`);
  });

  // Atualiza estado ativo na navbar desktop
  document.querySelectorAll('.nav-btn').forEach((btn) => {
    const active = btn.dataset.nav === viewName;
    btn.classList.toggle('bg-emerald-50', active);
    btn.classList.toggle('text-civic-700', active);
    btn.classList.toggle('font-semibold', active);
    btn.classList.toggle('text-slate-600', !active);
    btn.classList.toggle('hover:bg-slate-100', !active);
  });

  // Atualiza barra inferior mobile
  document.querySelectorAll('.mobile-nav-btn').forEach((btn) => {
    const active = btn.dataset.nav === viewName;
    btn.classList.toggle('text-civic-700', active);
    btn.classList.toggle('font-semibold', active);
    btn.classList.toggle('text-slate-500', !active);
  });

  if (viewName === 'map') {
    if (options.focusPointId) {
      focusPointOnMap(options.focusPointId);
    } else {
      window.dispatchEvent(new CustomEvent('simirs:map-visible'));
    }
  } else if (viewName === 'auditor') {
    if (options.pointId) {
      preselectAuditPoint(options.pointId);
    }
    refreshAuditReports();
  } else if (viewName === 'dashboard') {
    onDashboardVisible();
  }

  window.scrollTo({ top: 0, behavior: 'instant' });
}

async function loadHealth() {
  try {
    const resp = await fetch('/api/health');
    const data = await resp.json();
    state.health = data;
    const box = document.getElementById('about-health-box');
    if (box) {
      box.innerHTML = `
        <div><strong>Última verificação:</strong> ${data.last_verified}</div>
        <div><strong>Rede auditada:</strong> ${data.total_points} locais (${data.public_open_points} públicos abertos · ${data.total_liters.toLocaleString('pt-BR')} L)</div>
        <div><strong>Motor de IA:</strong> Dicionário local (${data.local_dictionary_items} itens) + ${data.gemini_configured ? 'Gemini 2.5 Flash ativo' : 'Modo offline seguro'}</div>
        <div><strong>Armazenamento:</strong> ${data.mode === 'postgis' ? 'PostGIS (Docker)' : 'Portátil File-First (CSV/GeoJSON/Parquet)'}</div>
      `;
    }
  } catch (err) {
    console.error('Erro ao consultar /api/health:', err);
  }
}

async function bootstrap() {
  if (window.lucide) window.lucide.createIcons();

  // Navegação
  document.querySelectorAll('[data-nav]').forEach((btn) => {
    btn.addEventListener('click', () => navigateTo(btn.dataset.nav));
  });
  document.getElementById('brand-home-btn')?.addEventListener('click', () => navigateTo('map'));

  // Modal Sobre / Governança
  const modal = document.getElementById('about-modal');
  document.getElementById('open-about-btn')?.addEventListener('click', () => modal?.classList.remove('hidden'));
  document.getElementById('close-about-btn')?.addEventListener('click', () => modal?.classList.add('hidden'));
  modal?.addEventListener('click', (e) => {
    if (e.target === modal) modal.classList.add('hidden');
  });

  // Inicializa telas
  await loadHealth();
  await initMapView({
    onGoAudit: (idPonto) => navigateTo('auditor', { pointId: idPonto }),
  });
  initClassifierView({
    onFocusMap: (idPonto) => navigateTo('map', { focusPointId: idPonto }),
  });
  await initAuditorView({
    onReportCreated: async () => {
      await refreshMapPoints();
    },
  });
  initDashboardView();

  navigateTo('map');
}

document.addEventListener('DOMContentLoaded', bootstrap);
