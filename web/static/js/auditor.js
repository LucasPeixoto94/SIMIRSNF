/**
 * auditor.js — Tela "Avisar Ponto" (Fiscalização Cidadã + foto em memória LGPD + relatos TTL 7d).
 */

import { showToast, statusBadgeClasses } from '/static/js/app.js';

let selectedStatus = 'Reciclável Limpo';
let aiSummaryText = '';
let onReportCreatedCallback = null;

function selectStatusButton(statusValue) {
  selectedStatus = statusValue;
  document.querySelectorAll('.status-choice-btn').forEach((btn) => {
    const active = btn.dataset.status === statusValue;
    btn.classList.toggle('border-civic-700', active);
    btn.classList.toggle('bg-emerald-50/70', active);
    btn.classList.toggle('border-slate-200', !active);
  });
}

export function preselectAuditPoint(idPonto) {
  const sel = document.getElementById('aud-point-select');
  if (sel && idPonto) {
    sel.value = idPonto;
  }
}

export async function refreshAuditReports() {
  const listEl = document.getElementById('aud-reports-list');
  if (!listEl) return;

  try {
    const resp = await fetch('/api/audit/reports?limit=20');
    const data = await resp.json();
    const reports = data.reports || [];

    if (!reports.length) {
      listEl.innerHTML = `<p class="text-sm text-slate-500">Nenhum relato registrado ainda.</p>`;
      return;
    }

    listEl.innerHTML = reports
      .map((r) => {
        const seedBadge = r.is_seed
          ? `<span class="text-[10px] font-medium px-2 py-0.5 rounded-full bg-slate-100 text-slate-500 border border-slate-200">(Exemplo ilustrativo)</span>`
          : '';
        const ttlBadge = r.is_active
          ? `<span class="text-[10px] font-semibold text-emerald-700">Ativo · há ${r.age_days ?? 0}d</span>`
          : `<span class="text-[10px] font-medium text-slate-400">Expirado (&gt;7d)</span>`;

        return `
          <div class="p-3.5 rounded-xl border border-slate-200 bg-slate-50/70 space-y-1.5">
            <div class="flex flex-wrap items-center justify-between gap-1.5">
              <span class="px-2 py-0.5 rounded-full text-[11px] font-semibold border ${statusBadgeClasses(r.status_reportado)}">${r.status_reportado}</span>
              ${ttlBadge}
            </div>
            <div class="text-sm font-semibold text-slate-900">${r.local_padronizado}</div>
            <div class="text-xs text-slate-500 flex flex-wrap items-center gap-1.5">
              <span>${r.bairro} · ${r.contexto_sazonal || ''}</span>
              ${seedBadge}
            </div>
            ${r.observacao ? `<p class="text-xs text-slate-600 pt-0.5">${r.observacao}</p>` : ''}
          </div>
        `;
      })
      .join('');
  } catch (err) {
    listEl.innerHTML = `<p class="text-xs text-red-600">Erro ao carregar relatos.</p>`;
  }
}

async function populateAll27Points() {
  const sel = document.getElementById('aud-point-select');
  if (!sel) return;
  const resp = await fetch('/api/points?include_restricted=true');
  const data = await resp.json();
  const points = (data.points || []).sort((a, b) => a.bairro.localeCompare(b.bairro));

  sel.innerHTML = points
    .map(
      (p) =>
        `<option value="${p.id_ponto}">${p.local_padronizado} — ${p.bairro} (${p.tipo_estrutura}${p.publico_aberto ? '' : ' · Restrito'})</option>`
    )
    .join('');
}

export async function initAuditorView({ onReportCreated }) {
  onReportCreatedCallback = onReportCreated;
  await populateAll27Points();
  selectStatusButton('Reciclável Limpo');

  document.querySelectorAll('.status-choice-btn').forEach((btn) => {
    btn.addEventListener('click', () => selectStatusButton(btn.dataset.status));
  });

  // Upload de foto e análise em memória (LGPD)
  const photoInput = document.getElementById('aud-photo');
  const photoName = document.getElementById('aud-photo-name');
  const analyzeBtn = document.getElementById('aud-analyze-btn');
  const aiFeedback = document.getElementById('aud-ai-feedback');

  photoInput?.addEventListener('change', () => {
    const file = photoInput.files?.[0];
    if (file) {
      if (photoName) photoName.textContent = file.name;
      analyzeBtn?.classList.remove('hidden');
    } else {
      if (photoName) photoName.textContent = 'Nenhuma foto';
      analyzeBtn?.classList.add('hidden');
    }
  });

  analyzeBtn?.addEventListener('click', async () => {
    const file = photoInput?.files?.[0];
    if (!file) return;

    analyzeBtn.disabled = true;
    analyzeBtn.textContent = 'Analisando...';

    const fd = new FormData();
    fd.append('image', file);

    try {
      const resp = await fetch('/api/audit/analyze-photo', { method: 'POST', body: fd });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || 'Erro na análise da imagem.');

      aiSummaryText = data.resumo || '';
      if (data.status_sugerido) {
        selectStatusButton(data.status_sugerido);
      }
      if (aiFeedback) {
        aiFeedback.textContent = data.status_sugerido
          ? `IA sugeriu "${data.status_sugerido}": ${data.resumo}`
          : data.resumo;
        aiFeedback.classList.remove('hidden');
      }
    } catch (err) {
      showToast(err.message || 'Erro ao analisar foto.');
    } finally {
      analyzeBtn.disabled = false;
      analyzeBtn.innerHTML = '<i data-lucide="sparkles" class="w-3.5 h-3.5"></i> Analisar foto com IA';
      if (window.lucide) window.lucide.createIcons();
    }
  });

  // Envio do relato
  document.getElementById('auditor-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const idPonto = document.getElementById('aud-point-select')?.value;
    const weather = document.getElementById('aud-weather')?.value || 'Normal';
    const note = document.getElementById('aud-note')?.value.trim() || '';

    if (!idPonto) {
      showToast('Selecione um ponto para registrar a avaliação.');
      return;
    }

    const submitBtn = document.getElementById('aud-submit-btn');
    if (submitBtn) submitBtn.disabled = true;

    try {
      const resp = await fetch('/api/audit/reports', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          id_ponto: idPonto,
          status_reportado: selectedStatus,
          evento_climatico: weather,
          observacao: note,
          analise_ia_resumo: aiSummaryText,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || 'Erro ao enviar relato.');

      showToast('Avaliação registrada! O status no mapa foi atualizado por 7 dias.');
      document.getElementById('aud-note').value = '';
      if (photoInput) photoInput.value = '';
      if (photoName) photoName.textContent = 'Nenhuma foto';
      analyzeBtn?.classList.add('hidden');
      aiFeedback?.classList.add('hidden');
      aiSummaryText = '';

      await refreshAuditReports();
      if (onReportCreatedCallback) await onReportCreatedCallback();
    } catch (err) {
      showToast(err.message || 'Erro ao salvar avaliação.');
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  await refreshAuditReports();
}
