/**
 * classifier.js — Tela "Posso Reciclar?" (IA Anti-Contaminação + 50 itens locais).
 */

import { showToast } from '/static/js/app.js';

let onFocusMapCallback = null;

function verdictStyle(veredito) {
  if (veredito === 'Vai para o PEV') {
    return {
      border: 'border-emerald-500',
      badge: 'bg-emerald-100 text-emerald-800 border-emerald-200',
      icon: 'check-circle-2',
      label: 'Vai para o PEV (Reciclável)',
    };
  }
  if (veredito === 'Logística Reversa Especial') {
    return {
      border: 'border-amber-500',
      badge: 'bg-amber-100 text-amber-800 border-amber-200',
      icon: 'alert-triangle',
      label: 'Logística Reversa Especial',
    };
  }
  return {
    border: 'border-red-500',
    badge: 'bg-red-100 text-red-800 border-red-200',
    icon: 'x-circle',
    label: 'Não vai — Lixo Comum (Rejeito)',
  };
}

function renderResult(data) {
  const container = document.getElementById('clf-result-container');
  if (!container) return;

  const res = data.result;
  const style = verdictStyle(res.veredito);
  const points = data.recommended_points || [];

  const pointsHtml =
    res.veredito === 'Vai para o PEV' && points.length
      ? `
        <div class="pt-4 border-t border-slate-100">
          <div class="text-xs font-semibold text-slate-700 mb-2">Pontos públicos abertos mais indicados:</div>
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            ${points
              .map(
                (pt) => `
                <button type="button" data-jump-point="${pt.id_ponto}"
                  class="text-left p-3 rounded-xl bg-slate-50 hover:bg-emerald-50 border border-slate-200 hover:border-emerald-300 transition">
                  <div class="text-xs font-bold text-slate-900 truncate">${pt.local_padronizado}</div>
                  <div class="text-[11px] text-slate-500 truncate">${pt.bairro} · ${pt.tipo_estrutura}</div>
                  <div class="text-[11px] font-semibold text-civic-700 mt-1.5 inline-flex items-center gap-1">
                    <i data-lucide="map-pin" class="w-3 h-3"></i> Ver no mapa
                  </div>
                </button>`
              )
              .join('')}
          </div>
        </div>`
      : '';

  container.innerHTML = `
    <div class="bg-white rounded-2xl border-2 ${style.border} shadow-sm p-5 sm:p-6 space-y-4">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <span class="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs sm:text-sm font-bold border ${style.badge}">
          <i data-lucide="${style.icon}" class="w-4 h-4"></i> ${style.label}
        </span>
        <span class="text-xs text-slate-500">Risco: <strong class="text-slate-700">${res.risco_contaminacao}</strong></span>
      </div>

      <div>
        <h2 class="font-display text-lg font-extrabold text-slate-900">${res.item}</h2>
        <p class="text-sm text-slate-700 mt-1.5 leading-relaxed">${res.por_que}</p>
      </div>

      <div class="bg-slate-50 border border-slate-200 rounded-xl p-3.5 text-sm text-slate-800">
        <strong class="text-civic-700 block text-xs uppercase tracking-wide mb-1">Como preparar em 10 segundos</strong>
        ${res.como_preparar_10s}
      </div>

      ${pointsHtml}

      <div class="text-[11px] text-slate-400 flex flex-wrap justify-between gap-2 pt-1">
        <span>Fonte: ${res.origem}</span>
        <span>Consulta anônima registrada no Mapa da Contaminação</span>
      </div>
    </div>
  `;

  container.classList.remove('hidden');
  if (window.lucide) window.lucide.createIcons();

  container.querySelectorAll('[data-jump-point]').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (onFocusMapCallback) onFocusMapCallback(btn.dataset.jumpPoint);
    });
  });
}

async function submitClassification() {
  const queryEl = document.getElementById('clf-query');
  const bairroEl = document.getElementById('clf-bairro');
  const fileEl = document.getElementById('clf-image');
  const submitBtn = document.getElementById('clf-submit-btn');

  const queryText = queryEl?.value.trim() || '';
  const imageFile = fileEl?.files?.[0] || null;

  if (!queryText && !imageFile) {
    showToast('Digite o nome de um item ou envie uma foto.');
    return;
  }

  const formData = new FormData();
  formData.append('query_text', queryText);
  formData.append('bairro', bairroEl?.value || 'Não informado');
  if (imageFile) formData.append('image', imageFile);

  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.textContent = 'Analisando...';
  }

  try {
    const resp = await fetch('/api/classify', { method: 'POST', body: formData });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || 'Erro ao classificar item.');
    renderResult(data);
  } catch (err) {
    showToast(err.message || 'Erro ao consultar classificador.');
  } finally {
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.innerHTML = '<i data-lucide="search" class="w-4 h-4"></i> Verificar agora';
      if (window.lucide) window.lucide.createIcons();
    }
  }
}

export function initClassifierView({ onFocusMap }) {
  onFocusMapCallback = onFocusMap;

  document.getElementById('classifier-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    submitClassification();
  });

  // Chips clicáveis rápidos
  document.querySelectorAll('.quick-chip').forEach((chip) => {
    chip.addEventListener('click', () => {
      const input = document.getElementById('clf-query');
      if (input) input.value = chip.dataset.chip;
      submitClassification();
    });
  });

  // Preview de foto
  const fileInput = document.getElementById('clf-image');
  const previewWrap = document.getElementById('clf-preview-wrap');
  const previewImg = document.getElementById('clf-preview-img');
  const nameEl = document.getElementById('clf-image-name');

  fileInput?.addEventListener('change', () => {
    const file = fileInput.files?.[0];
    if (!file) return;
    if (nameEl) nameEl.textContent = file.name;
    const reader = new FileReader();
    reader.onload = (ev) => {
      if (previewImg) previewImg.src = ev.target.result;
      previewWrap?.classList.remove('hidden');
      previewWrap?.classList.add('flex');
    };
    reader.readAsDataURL(file);
  });

  document.getElementById('clf-clear-img')?.addEventListener('click', () => {
    if (fileInput) fileInput.value = '';
    if (nameEl) nameEl.textContent = 'Nenhuma foto selecionada';
    previewWrap?.classList.add('hidden');
    previewWrap?.classList.remove('flex');
  });
}
