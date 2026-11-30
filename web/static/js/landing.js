/**
 * landing.js — Landing Page v1.1.0 (Scrapp-inspired) do Recicla Friburgo · SIMIRS.
 *
 * Funcionalidades:
 * 1. Autocomplete instantâneo (/api/items/suggestions) + Busca IA (/api/ask) com guia peça a peça
 *    e feedback transparente de demanda reprimida.
 * 2. Mapa interativo + alternância Mapa / Lista ordenada por proximidade.
 * 3. Drawer de detalhes com verificação comunitária em 1 clique (TTL 7 dias) para todos os 47 pontos.
 * 4. Seção segmentada "Feito para toda a cidade" com gerador direto de Cartão QR Code PNG.
 * 5. Ecossistema local + indicação comunitária (/api/suggest-point).
 */

let mapInstance = null;
let markersLayer = null;
let userMarker = null;
let userCoords = null;
let activeCategory = '';
let currentPoints = [];
let allDirectory = [];
let openPointId = null;
let acItems = [];
let acIndex = -1;

function showToast(msg, duration = 3500) {
  const el = document.getElementById('toast-box');
  if (!el) return;
  el.textContent = msg;
  el.classList.remove('hidden');
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.add('hidden'), duration);
}

function haversineKm(lat1, lon1, lat2, lon2) {
  const R = 6371;
  const dLat = ((lat2 - lat1) * Math.PI) / 180;
  const dLon = ((lon2 - lon1) * Math.PI) / 180;
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos((lat1 * Math.PI) / 180) * Math.cos((lat2 * Math.PI) / 180) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

function communityStatusDot(status, active) {
  if (!active) return '';
  if (status === 'Reciclável Limpo') return '#10b981';
  if (status === 'Contaminação Leve') return '#f59e0b';
  if (status === 'Descaracterizado / Lixo Comum' || status === 'Transbordando / Sem coleta') return '#ef4444';
  return '';
}

function pinConfigForPoint(pt) {
  if (pt.restrito) return { cls: 'pin-marker pin-restricted', label: 'R', size: 24 };
  if (pt.pev_atencao) return { cls: 'pin-marker pin-pev-attention', label: '1k', size: 26 };

  const cat = (pt.categoria_principal || '').toLowerCase();
  if (cat.includes('eletro')) return { cls: 'pin-marker pin-reee', label: 'E', size: 32 };
  if (cat.includes('vidro')) return { cls: 'pin-marker pin-vidro', label: 'V', size: 34 };
  if (cat.includes('lâmpada') || cat.includes('lampada')) return { cls: 'pin-marker pin-lamp', label: 'L', size: 32 };
  if (cat.includes('orgânic') || cat.includes('organic')) return { cls: 'pin-marker pin-org', label: 'O', size: 32 };
  if (cat.includes('cooperativa')) return { cls: 'pin-marker pin-coop', label: 'C', size: 30 };
  return { cls: 'pin-marker pin-eco', label: '2.5k', size: 34 };
}

function openSuggestModal(prefillBairro = '') {
  const modal = document.getElementById('suggest-modal');
  const bairroInput = document.getElementById('sug-bairro');
  if (bairroInput && prefillBairro && prefillBairro !== 'Não informado') {
    bairroInput.value = prefillBairro;
  }
  modal?.classList.remove('hidden');
}

function openDrawer(pt) {
  const drawer = document.getElementById('point-drawer');
  const catLine = document.getElementById('drawer-category-line');
  const body = document.getElementById('drawer-body');
  if (!drawer || !body) return;

  openPointId = pt.id_ponto;

  if (catLine) {
    catLine.textContent = `${pt.categoria_principal} · ${pt.tipo_estrutura}`;
  }

  const verifLabel = String(pt.status_verificacao || '').includes('Base Oficial')
    ? 'Verificado na base oficial'
    : 'Mapeado Abr/2026 · Confirmar em campo';

  const statusText =
    pt.relato_ativo && pt.dias_desde_relato !== null
      ? `${pt.status_atual} (confirmado há ${Number(pt.dias_desde_relato).toFixed(1).replace('.', ',')}d · vale 7 dias)`
      : 'Aguardando confirmação recente (ciclo semanal)';

  const attentionCallout = pt.pev_atencao
    ? `<div class="rounded-xl bg-amber-50 border border-amber-200 p-3 text-[13px] text-amber-950 leading-relaxed">
         <strong>Atenção antes de descartar:</strong> Este PEV de 1.000 L fica aberto na rua. Confira rapidamente se o contêiner não está misturado com lixo comum antes de colocar seus recicláveis limpos.
       </div>`
    : '';

  const userDistHtml =
    userCoords && pt.latitude && pt.longitude
      ? `<div class="text-[13px] font-semibold text-civic-700">A cerca de ${haversineKm(userCoords.lat, userCoords.lon, pt.latitude, pt.longitude).toFixed(1).replace('.', ',')} km de você</div>`
      : '';

  body.innerHTML = `
    <div class="space-y-1">
      <h3 class="font-display text-lg font-extrabold text-slate-900 leading-snug">${pt.nome_local}</h3>
      <p class="text-[14px] text-slate-600">${pt.endereco || pt.bairro}</p>
      <p class="text-[13px] text-slate-500">${pt.bairro} · ${pt.distrito_oficial}</p>
      ${userDistHtml}
    </div>

    <div class="grid grid-cols-1 gap-1.5 py-3 border-y border-slate-100 text-[13px] text-slate-600">
      <div><strong class="text-slate-900">Iniciativa parceira:</strong> ${pt.iniciativa_parceira}</div>
      <div><strong class="text-slate-900">Situação recente:</strong> ${statusText}</div>
      <div><strong class="text-slate-900">Cadastro:</strong> ${verifLabel}</div>
      <div><strong class="text-slate-900">Horário:</strong> ${pt.horario_funcionamento || 'Confirmar no local'}</div>
      ${pt.contato_ou_referencia ? `<div><strong class="text-slate-900">Referência:</strong> ${pt.contato_ou_referencia}</div>` : ''}
    </div>

    ${attentionCallout}

    <div class="text-[14px] text-slate-700 leading-relaxed">
      <strong class="block text-[13px] text-slate-900 mb-1">Regras práticas de entrega</strong>
      ${pt.regras_descarte}
    </div>

    <div class="space-y-2 pt-1">
      ${
        pt.url_google_maps
          ? `<a href="${pt.url_google_maps}" target="_blank" rel="noopener"
               class="w-full py-2.5 px-4 rounded-xl bg-civic-700 hover:bg-civic-800 text-white text-[14px] font-semibold flex items-center justify-center gap-2 transition-colors">
               <i data-lucide="navigation" class="w-4 h-4"></i> Traçar rota no Google Maps
             </a>`
          : ''
      }
      <div class="grid grid-cols-2 gap-2">
        <a href="${pt.whatsapp_url || '#'}" target="_blank" rel="noopener"
          class="py-2.5 px-3 rounded-xl bg-emerald-50 hover:bg-emerald-100 text-civic-800 border border-emerald-200 text-[13px] font-semibold flex items-center justify-center gap-1.5 transition-colors">
          <i data-lucide="share-2" class="w-4 h-4"></i> WhatsApp
        </a>
        <a href="/api/points/${encodeURIComponent(pt.id_ponto)}/card.png" download
          class="py-2.5 px-3 rounded-xl bg-white hover:bg-slate-50 text-slate-800 border border-slate-200 text-[13px] font-semibold flex items-center justify-center gap-1.5 transition-colors">
          <i data-lucide="qr-code" class="w-4 h-4 text-civic-700"></i> Cartão QR
        </a>
      </div>
    </div>

    <!-- Ciclo Scrapp: Confirmar o que aconteceu no ponto em 1 clique (TTL 7 dias) -->
    <div class="pt-4 border-t border-slate-200 space-y-2.5">
      <div>
        <div class="text-[13px] font-bold text-slate-900">Você esteve aqui? Confirme como está o ponto</div>
        <p class="text-[12px] text-slate-500 mt-0.5">Sua confirmação vale por 7 dias e ajuda os próximos moradores.</p>
      </div>
      <div class="grid grid-cols-2 gap-2">
        <button type="button" data-quick-status="Reciclável Limpo" class="quick-verify-btn py-2 px-2.5 rounded-xl bg-emerald-50 hover:bg-emerald-100 text-emerald-900 border border-emerald-200 text-[12px] font-semibold transition-colors">
          Limpo e ativo
        </button>
        <button type="button" data-quick-status="Contaminação Leve" class="quick-verify-btn py-2 px-2.5 rounded-xl bg-amber-50 hover:bg-amber-100 text-amber-900 border border-amber-200 text-[12px] font-semibold transition-colors">
          Atenção / misturado
        </button>
        <button type="button" data-quick-status="Transbordando / Sem coleta" class="quick-verify-btn py-2 px-2.5 rounded-xl bg-red-50 hover:bg-red-100 text-red-900 border border-red-200 text-[12px] font-semibold transition-colors">
          Cheio / lotado
        </button>
        <button type="button" data-quick-status="Descaracterizado / Lixo Comum" class="quick-verify-btn py-2 px-2.5 rounded-xl bg-rose-50 hover:bg-rose-100 text-rose-900 border border-rose-200 text-[12px] font-semibold transition-colors">
          Com lixo comum
        </button>
      </div>
      <div class="flex items-center justify-between gap-2 pt-0.5">
        <label class="text-[12px] font-medium text-slate-600 hover:text-civic-700 inline-flex items-center gap-1.5 cursor-pointer">
          <i data-lucide="camera" class="w-3.5 h-3.5"></i>
          <span>Analisar foto do local (LGPD: não salva)</span>
          <input id="drawer-photo-input" type="file" accept="image/*" capture="environment" class="hidden" />
        </label>
      </div>
      <div id="drawer-verify-feedback" class="hidden text-[12px] rounded-lg bg-slate-50 border border-slate-200 p-2.5 text-slate-700"></div>
    </div>
  `;

  drawer.classList.remove('drawer-closed');
  if (window.lucide) window.lucide.createIcons();

  // Botões de confirmação rápida (1 clique)
  body.querySelectorAll('.quick-verify-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const statusVal = btn.dataset.quickStatus;
      btn.disabled = true;
      try {
        const resp = await fetch('/api/audit/reports', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            id_ponto: pt.id_ponto,
            status_reportado: statusVal,
            evento_climatico: 'Normal',
            observacao: 'Confirmação rápida via mapa Recicla Friburgo.',
          }),
        });
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.detail || 'Erro ao registrar confirmação.');
        showToast(`Status atualizado para "${statusVal}" por 7 dias.`);
        await fetchAndRenderPoints();
        const refreshed = currentPoints.find((p) => p.id_ponto === pt.id_ponto);
        if (refreshed) openDrawer(refreshed);
      } catch (err) {
        showToast(err.message || 'Não foi possível registrar.');
        btn.disabled = false;
      }
    });
  });

  // Foto opcional em memória no Drawer (LGPD)
  document.getElementById('drawer-photo-input')?.addEventListener('change', async (ev) => {
    const file = ev.target.files?.[0];
    if (!file) return;
    const fb = document.getElementById('drawer-verify-feedback');
    if (fb) {
      fb.textContent = 'Analisando foto em memória (sem gravar em disco)...';
      fb.classList.remove('hidden');
    }
    const fd = new FormData();
    fd.append('image', file);
    try {
      const resp = await fetch('/api/audit/analyze-photo', { method: 'POST', body: fd });
      const data = await resp.json();
      if (fb) {
        fb.textContent = data.status_sugerido
          ? `IA sugeriu "${data.status_sugerido}": ${data.resumo} — clique no botão acima para confirmar.`
          : data.resumo;
      }
    } catch {
      if (fb) fb.textContent = 'Não foi possível analisar a imagem agora. Use os botões acima.';
    }
  });
}

function closeDrawer() {
  openPointId = null;
  document.getElementById('point-drawer')?.classList.add('drawer-closed');
}

function renderMarkers(points, usina) {
  if (!markersLayer) return;
  markersLayer.clearLayers();

  if (usina) {
    const usinaIcon = L.divIcon({
      className: 'simirs-pin-wrapper',
      html: `<div class="pin-marker pin-usina"><span>USINA</span></div>`,
      iconSize: [38, 38],
      iconAnchor: [19, 19],
    });
    L.marker([usina.latitude, usina.longitude], { icon: usinaIcon })
      .bindPopup(`<div class="text-xs"><strong>${usina.nome}</strong><br/>RJ-130, Km 63 · Triagem dos recicláveis secos da cidade.</div>`)
      .addTo(markersLayer);
  }

  points.forEach((pt) => {
    if (pt.latitude === null || pt.longitude === null) return;
    const cfg = pinConfigForPoint(pt);
    const dot = communityStatusDot(pt.status_atual, pt.relato_ativo);
    const dotHtml = dot ? `<span class="pin-status-dot" style="background:${dot}"></span>` : '';
    const icon = L.divIcon({
      className: 'simirs-pin-wrapper',
      html: `<div class="${cfg.cls}"><span>${cfg.label}</span>${dotHtml}</div>`,
      iconSize: [cfg.size, cfg.size],
      iconAnchor: [cfg.size / 2, cfg.size / 2],
    });
    const marker = L.marker([pt.latitude, pt.longitude], { icon });
    marker.bindTooltip(`${pt.nome_local} (${pt.bairro})`, { direction: 'top', offset: [0, -14] });
    marker.on('click', () => openDrawer(pt));
    marker.addTo(markersLayer);
  });
}

function renderListView(points) {
  const listEl = document.getElementById('points-list-view');
  if (!listEl) return;

  if (!points.length) {
    listEl.innerHTML = `<div class="p-8 text-center text-[14px] text-slate-500">Nenhum ponto encontrado para os filtros selecionados.</div>`;
    return;
  }

  const ordered = [...points];
  if (userCoords) {
    ordered.sort(
      (a, b) =>
        haversineKm(userCoords.lat, userCoords.lon, a.latitude, a.longitude) -
        haversineKm(userCoords.lat, userCoords.lon, b.latitude, b.longitude)
    );
  }

  listEl.innerHTML = ordered
    .map((pt) => {
      const distText =
        userCoords && pt.latitude && pt.longitude
          ? `${haversineKm(userCoords.lat, userCoords.lon, pt.latitude, pt.longitude).toFixed(1).replace('.', ',')} km`
          : pt.tipo_estrutura;
      const statusTxt = pt.relato_ativo ? ` · ${pt.status_atual}` : '';
      return `
        <button type="button" data-list-pt="${pt.id_ponto}"
          class="w-full px-5 py-3.5 text-left hover:bg-slate-50 flex items-center justify-between gap-4 transition-colors">
          <div class="min-w-0">
            <div class="text-[14px] font-bold text-slate-900 truncate">${pt.nome_local}</div>
            <div class="text-[13px] text-slate-500 truncate">${pt.bairro} · ${pt.categoria_principal}${statusTxt}</div>
          </div>
          <div class="text-[13px] font-semibold text-civic-700 shrink-0">${distText}</div>
        </button>
      `;
    })
    .join('');

  listEl.querySelectorAll('[data-list-pt]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const found = currentPoints.find((p) => p.id_ponto === btn.dataset.listPt);
      if (found) {
        setMapOrListMode('map');
        setTimeout(() => {
          if (mapInstance && found.latitude && found.longitude) {
            mapInstance.flyTo([found.latitude, found.longitude], 15, { duration: 0.6 });
          }
          openDrawer(found);
        }, 120);
      }
    });
  });
}

function setMapOrListMode(mode) {
  const isList = mode === 'list';
  document.getElementById('points-list-view')?.classList.toggle('hidden', !isList);
  document.getElementById('map-legend')?.classList.toggle('sm:flex', !isList);

  const btnMap = document.getElementById('view-mode-map');
  const btnList = document.getElementById('view-mode-list');
  if (btnMap && btnList) {
    btnMap.setAttribute('aria-selected', String(!isList));
    btnList.setAttribute('aria-selected', String(isList));
    btnMap.classList.toggle('bg-white', !isList);
    btnMap.classList.toggle('text-slate-900', !isList);
    btnMap.classList.toggle('shadow-xs', !isList);
    btnMap.classList.toggle('font-semibold', !isList);
    btnMap.classList.toggle('text-slate-600', isList);

    btnList.classList.toggle('bg-white', isList);
    btnList.classList.toggle('text-slate-900', isList);
    btnList.classList.toggle('shadow-xs', isList);
    btnList.classList.toggle('font-semibold', isList);
    btnList.classList.toggle('text-slate-600', !isList);
  }
  if (!isList) {
    setTimeout(() => mapInstance?.invalidateSize(), 80);
  }
}

function populateQrSelector(points) {
  const sel = document.getElementById('qr-point-select');
  if (!sel || sel.dataset.populated === 'true') return;
  const publicHigh = points.filter((p) => !p.restrito);
  if (!publicHigh.length) return;

  sel.innerHTML = publicHigh
    .map((p) => `<option value="${p.id_ponto}">${p.nome_local} (${p.bairro} · ${p.tipo_estrutura})</option>`)
    .join('');
  sel.dataset.populated = 'true';

  sel.addEventListener('change', () => {
    const pid = sel.value;
    const url = `/api/points/${encodeURIComponent(pid)}/card.png`;
    const img = document.getElementById('qr-preview-img');
    const dl = document.getElementById('qr-download-link');
    if (img) img.src = url;
    if (dl) dl.href = url;
  });
}

function renderEcosystem(directory) {
  const grid = document.getElementById('ecosystem-grid');
  if (!grid || grid.dataset.rendered === 'true') return;

  const groups = [
    {
      title: 'Reciclotron (UFF)',
      subtitle: '17 totens e contêineres pela cidade',
      desc: 'Recebe celulares, cabos, carregadores, computadores, TVs de LED e eletroportáteis. O registro no app Reciclotron gera pontos de troca.',
      filter: 'eletronicos',
      meta: 'Centro, Duas Pedras, Ponte da Saudade, Cônego, Prado, Campo do Coelho e Lumiar',
    },
    {
      title: 'SustentARP · Projeto Ciclo do Vidro',
      subtitle: 'Espaço Arp, Paissandu',
      desc: 'Ponto parceiro especializado para garrafas e potes de vidro, eletroeletrônicos, óleo de cozinha em garrafa fechada, cápsulas de café, tampinhas e higiene bucal.',
      filter: 'vidro',
      meta: 'Horário de funcionamento do Espaço Arp',
    },
    {
      title: 'Ponto Reciclus de Lâmpadas',
      subtitle: 'Atacadão, Duas Pedras',
      desc: 'Ponto oficial de logística reversa de lâmpadas fluorescentes e LED em Nova Friburgo. Leve intactas e embaladas.',
      filter: 'lampadas',
      meta: 'Horário comercial do supermercado',
    },
    {
      title: 'Organokits / Clube do Húmus',
      subtitle: 'Horto Municipal, Centro',
      desc: 'Compostagem de restos de alimentos e oficinas educativas para famílias e empresas reduzirem a parcela orgânica do aterro.',
      filter: 'organicos',
      meta: 'Atendimento por assinatura e consulta',
    },
    {
      title: 'Farmácias Parceiras de Medicamentos',
      subtitle: 'Drogarias Pacheco e Droga Raia',
      desc: 'Descarte consciente de medicamentos vencidos ou sem uso, blisters e frascos (consulte a filial mais próxima no Centro).',
      filter: '',
      meta: 'Sem pino fixo no mapa · Confirmar filial',
    },
    {
      title: 'Cooperativa Recicla Friburgo, EcoModas e Recicladoras',
      subtitle: 'Rede solidária e compra de recicláveis',
      desc: 'Apoie catadores locais doando recicláveis limpos (Cooperativa Recicla Friburgo), oficinas da EcoModas ou recicladoras em Córrego Dantas.',
      filter: '',
      meta: 'Irmãos Moraes: (22) 2522-2566 · Aliança: (22) 98861-0556',
    },
  ];

  grid.innerHTML = groups
    .map(
      (g) => `
      <article class="rounded-2xl border border-slate-200 bg-white p-6 flex flex-col justify-between">
        <div>
          <div class="text-[13px] font-medium text-civic-700">${g.subtitle}</div>
          <h3 class="font-display font-bold text-lg text-slate-900 mt-1">${g.title}</h3>
          <p class="text-[14px] text-slate-600 mt-2 leading-relaxed">${g.desc}</p>
        </div>
        <div class="mt-4 pt-3.5 border-t border-slate-100 flex items-center justify-between gap-2 text-[13px]">
          <span class="text-slate-500">${g.meta}</span>
          ${
            g.filter
              ? `<button type="button" data-eco-filter="${g.filter}" class="font-semibold text-civic-700 hover:text-civic-800 shrink-0">Ver no mapa</button>`
              : ''
          }
        </div>
      </article>
    `
    )
    .join('');

  grid.dataset.rendered = 'true';

  grid.querySelectorAll('[data-eco-filter]').forEach((btn) => {
    btn.addEventListener('click', () => {
      setActiveCategory(btn.dataset.ecoFilter);
      setMapOrListMode('map');
      document.getElementById('mapa')?.scrollIntoView({ behavior: 'smooth' });
    });
  });
}

function populateBairros(bairros) {
  ['ask-bairro', 'map-bairro'].forEach((id) => {
    const sel = document.getElementById(id);
    if (!sel || sel.options.length > 1) return;
    const extras = ['Riograndina', 'Ponte da Saudade', 'Duas Pedras', 'Amparo'];
    const merged = Array.from(new Set([...bairros, ...extras])).sort();
    merged.forEach((b) => {
      const opt = document.createElement('option');
      opt.value = b;
      opt.textContent = b;
      sel.appendChild(opt);
    });
  });
}

async function fetchAndRenderPoints() {
  const search = document.getElementById('map-search')?.value.trim() || '';
  const bairro = document.getElementById('map-bairro')?.value || '';
  const includeRestricted = document.getElementById('toggle-restricted')?.checked || false;
  const includePevAttention = document.getElementById('toggle-pev-attention')?.checked ?? true;

  const params = new URLSearchParams({
    categoria: activeCategory,
    bairro,
    search,
    include_restricted: String(includeRestricted),
    include_pev_attention: String(includePevAttention),
  });

  const resp = await fetch(`/api/points?${params.toString()}`);
  const data = await resp.json();

  currentPoints = data.points || [];
  allDirectory = data.directory || [];

  const counter = document.getElementById('map-counter');
  if (counter) {
    counter.textContent = `${currentPoints.length} ${currentPoints.length === 1 ? 'ponto no mapa' : 'pontos no mapa'}`;
  }

  populateBairros(data.bairros || []);
  populateQrSelector(currentPoints);
  renderMarkers(currentPoints, data.usina);
  renderListView(currentPoints);
  renderEcosystem(allDirectory);
}

function setActiveCategory(cat) {
  activeCategory = cat || '';
  document.querySelectorAll('.cat-pill').forEach((btn) => {
    const active = (btn.dataset.cat || '') === activeCategory;
    btn.classList.toggle('bg-slate-900', active);
    btn.classList.toggle('text-white', active);
    btn.classList.toggle('font-semibold', active);
    btn.classList.toggle('bg-white', !active);
    btn.classList.toggle('text-slate-700', !active);
  });
  fetchAndRenderPoints();
}

function destinationAccent(dest) {
  const d = (dest || '').toLowerCase();
  if (d.includes('rejeito') || d.includes('lixo comum')) {
    return { border: 'border-red-300', titleColor: 'text-red-700', bgTint: 'bg-red-50' };
  }
  if (d.includes('eletrôn') || d.includes('reciclotron')) {
    return { border: 'border-blue-300', titleColor: 'text-blue-700', bgTint: 'bg-blue-50' };
  }
  if (d.includes('lâmpada') || d.includes('medicament') || d.includes('logística')) {
    return { border: 'border-amber-300', titleColor: 'text-amber-800', bgTint: 'bg-amber-50' };
  }
  return { border: 'border-emerald-300', titleColor: 'text-civic-700', bgTint: 'bg-emerald-50' };
}

function componentDotColor(tipo) {
  if (tipo === 'recycle') return 'bg-emerald-600';
  if (tipo === 'special') return 'bg-blue-600';
  return 'bg-red-500';
}

function renderAskResult(data) {
  const container = document.getElementById('ask-result');
  if (!container) return;

  const res = data.result;
  const pts = data.recommended_points || [];
  const style = destinationAccent(res.destino_unificado);
  const componentes = res.componentes || [];
  const selectedBairro = document.getElementById('ask-bairro')?.value || '';

  const compHtml = componentes.length
    ? `
      <div class="pt-3 border-t border-slate-100">
        <div class="text-[13px] font-semibold text-slate-800 mb-2">Separe cada parte (guia peça por peça)</div>
        <div class="divide-y divide-slate-100 rounded-xl border border-slate-200 overflow-hidden bg-slate-50/70">
          ${componentes
            .map(
              (c) => `
              <div class="px-3.5 py-2.5 flex flex-col sm:flex-row sm:items-center justify-between gap-1 text-[13px]">
                <span class="font-medium text-slate-800 inline-flex items-center gap-2">
                  <span class="w-2.5 h-2.5 rounded-full ${componentDotColor(c.tipo)} shrink-0"></span>
                  ${c.parte}
                </span>
                <span class="font-semibold text-slate-700 sm:text-right">${c.destino}</span>
              </div>`
            )
            .join('')}
        </div>
      </div>`
    : '';

  const demandHtml = res.demanda_feedback
    ? `
      <div class="rounded-xl bg-amber-50 border border-amber-200 p-3.5 text-[13px] text-amber-950 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
        <span>${res.demanda_feedback}</span>
        <button type="button" id="demand-suggest-btn" class="font-semibold text-amber-900 underline shrink-0 text-left">Indicar ponto no bairro</button>
      </div>`
    : '';

  const ptsHtml = pts.length
    ? `
      <div class="pt-4 border-t border-slate-100">
        <div class="text-[13px] font-semibold text-slate-800 mb-2.5">Pontos recomendados para entregar este material</div>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
          ${pts
            .map(
              (pt) => `
              <div class="rounded-xl bg-slate-50 border border-slate-200 p-3.5 flex flex-col justify-between gap-2.5">
                <div>
                  <div class="text-[14px] font-bold text-slate-900 leading-snug">${pt.nome_local}</div>
                  <div class="text-[13px] text-slate-500 mt-0.5">${pt.bairro} · ${pt.iniciativa_parceira}</div>
                </div>
                <div class="flex items-center gap-2">
                  ${
                    pt.url_google_maps
                      ? `<a href="${pt.url_google_maps}" target="_blank" rel="noopener" class="text-[13px] font-semibold text-civic-700 hover:text-civic-800">Rota no Maps</a>`
                      : `<span class="text-[13px] text-slate-500">Confirmar unidade local</span>`
                  }
                  ${
                    pt.latitude && pt.longitude
                      ? `<button type="button" data-focus-pt="${pt.id_ponto}" class="ml-auto text-[13px] font-medium text-slate-600 hover:text-slate-900">Ver no mapa</button>`
                      : ''
                  }
                </div>
              </div>`
            )
            .join('')}
        </div>
      </div>`
    : '';

  container.innerHTML = `
    <div class="rounded-2xl bg-white border-2 ${style.border} shadow-sm p-5 sm:p-6 space-y-4">
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div class="text-[13px] font-bold ${style.titleColor}">${res.destino_unificado}</div>
          <h2 class="font-display text-xl font-extrabold text-slate-900 mt-0.5">${res.item}</h2>
        </div>
        <a href="${res.whatsapp_url}" target="_blank" rel="noopener"
          class="px-3.5 py-2 rounded-xl bg-emerald-50 hover:bg-emerald-100 text-civic-800 border border-emerald-200 text-[13px] font-semibold inline-flex items-center gap-1.5 transition-colors shrink-0">
          <i data-lucide="share-2" class="w-4 h-4"></i> Compartilhar no WhatsApp
        </a>
      </div>

      <p class="text-[15px] text-slate-700 leading-relaxed">${res.por_que}</p>

      ${compHtml}

      <div class="rounded-xl ${style.bgTint} p-4 text-[14px] text-slate-800 leading-relaxed">
        <strong class="block text-[13px] ${style.titleColor} mb-1">Como preparar em 10 segundos</strong>
        ${res.como_preparar_10s}
      </div>

      ${demandHtml}
      ${ptsHtml}
    </div>
  `;

  container.classList.remove('hidden');
  if (window.lucide) window.lucide.createIcons();

  document.getElementById('demand-suggest-btn')?.addEventListener('click', () => {
    openSuggestModal(selectedBairro);
  });

  container.querySelectorAll('[data-focus-pt]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const targetId = btn.dataset.focusPt;
      const found = currentPoints.find((p) => p.id_ponto === targetId);
      setMapOrListMode('map');
      document.getElementById('mapa')?.scrollIntoView({ behavior: 'smooth' });
      if (found && mapInstance) {
        setTimeout(() => {
          mapInstance.flyTo([found.latitude, found.longitude], 15, { duration: 0.7 });
          openDrawer(found);
        }, 350);
      }
    });
  });
}

async function handleAskSubmit() {
  hideAutocomplete();
  const query = document.getElementById('ask-query')?.value.trim() || '';
  const bairro = document.getElementById('ask-bairro')?.value || 'Não informado';
  const fileInput = document.getElementById('ask-image');
  const file = fileInput?.files?.[0] || null;
  const submitBtn = document.getElementById('ask-submit-btn');

  if (!query && !file) {
    showToast('Digite um item ou envie uma foto para consultar.');
    return;
  }

  const fd = new FormData();
  fd.append('query_text', query);
  fd.append('bairro', bairro);
  if (file) fd.append('image', file);

  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.textContent = 'Consultando...';
  }

  try {
    const resp = await fetch('/api/ask', { method: 'POST', body: fd });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || 'Não foi possível consultar.');
    renderAskResult(data);
  } catch (err) {
    showToast(err.message || 'Erro ao consultar o guia.');
  } finally {
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.textContent = 'Consultar';
    }
  }
}

// =============================================================================
// AUTOCOMPLETE INSTANTÂNEO (/api/items/suggestions)
// =============================================================================
function hideAutocomplete() {
  const list = document.getElementById('ask-autocomplete');
  list?.classList.add('hidden');
  acItems = [];
  acIndex = -1;
}

function renderAutocomplete(suggestions) {
  const list = document.getElementById('ask-autocomplete');
  const inp = document.getElementById('ask-query');
  if (!list || !inp) return;

  acItems = suggestions;
  acIndex = -1;

  if (!suggestions.length) {
    list.classList.add('hidden');
    return;
  }

  list.innerHTML = suggestions
    .map(
      (s, i) => `
      <li role="option" data-ac-idx="${i}"
        class="autocomplete-item px-3.5 py-2.5 cursor-pointer hover:bg-emerald-50 flex items-center justify-between gap-2 text-[14px] text-slate-800 transition-colors">
        <span class="truncate font-medium">${s.item}</span>
        <span class="text-[12px] text-slate-500 shrink-0">${s.veredito}</span>
      </li>`
    )
    .join('');

  list.classList.remove('hidden');

  list.querySelectorAll('[data-ac-idx]').forEach((li) => {
    li.addEventListener('mousedown', (ev) => {
      ev.preventDefault();
      const idx = Number(li.dataset.acIdx);
      if (acItems[idx]) {
        inp.value = acItems[idx].item;
        handleAskSubmit();
      }
    });
  });
}

function initAutocomplete() {
  const inp = document.getElementById('ask-query');
  const list = document.getElementById('ask-autocomplete');
  if (!inp || !list) return;

  let acTimer = null;
  inp.addEventListener('input', () => {
    const val = inp.value.trim();
    clearTimeout(acTimer);
    if (val.length < 2) {
      hideAutocomplete();
      return;
    }
    acTimer = setTimeout(async () => {
      try {
        const resp = await fetch(`/api/items/suggestions?q=${encodeURIComponent(val)}&limit=6`);
        const data = await resp.json();
        renderAutocomplete(data.suggestions || []);
      } catch {
        hideAutocomplete();
      }
    }, 120);
  });

  inp.addEventListener('keydown', (e) => {
    if (list.classList.contains('hidden') || !acItems.length) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      acIndex = (acIndex + 1) % acItems.length;
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      acIndex = (acIndex - 1 + acItems.length) % acItems.length;
    } else if (e.key === 'Enter' && acIndex >= 0) {
      e.preventDefault();
      inp.value = acItems[acIndex].item;
      handleAskSubmit();
      return;
    } else if (e.key === 'Escape') {
      hideAutocomplete();
      return;
    } else {
      return;
    }

    list.querySelectorAll('.autocomplete-item').forEach((el, idx) => {
      el.classList.toggle('is-highlighted', idx === acIndex);
    });
  });

  inp.addEventListener('blur', () => setTimeout(hideAutocomplete, 150));
}

function initProfileTabs() {
  document.querySelectorAll('.profile-tab').forEach((tab) => {
    tab.addEventListener('click', () => {
      const target = tab.dataset.profile;
      document.querySelectorAll('.profile-tab').forEach((el) => {
        const active = el.dataset.profile === target;
        el.setAttribute('aria-selected', String(active));
        el.classList.toggle('bg-white', active);
        el.classList.toggle('text-slate-900', active);
        el.classList.toggle('shadow-xs', active);
        el.classList.toggle('font-semibold', active);
        el.classList.toggle('text-slate-600', !active);
      });
      document.querySelectorAll('.profile-panel').forEach((panel) => {
        panel.classList.toggle('hidden', panel.id !== `profile-panel-${target}`);
      });
    });
  });
}

function initScrollHeader() {
  const header = document.getElementById('site-header');
  if (!header) return;
  const onScroll = () => header.classList.toggle('is-scrolled', window.scrollY > 12);
  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();
}

function initSuggestModal() {
  const modal = document.getElementById('suggest-modal');
  document.getElementById('open-suggest-btn')?.addEventListener('click', () => openSuggestModal());
  document.getElementById('close-suggest-btn')?.addEventListener('click', () => modal?.classList.add('hidden'));
  modal?.addEventListener('click', (e) => {
    if (e.target === modal) modal.classList.add('hidden');
  });

  document.getElementById('suggest-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = document.getElementById('sug-submit-btn');
    if (btn) btn.disabled = true;

    try {
      const payload = {
        nome_local: document.getElementById('sug-nome').value.trim(),
        endereco: document.getElementById('sug-endereco').value.trim(),
        bairro: document.getElementById('sug-bairro').value.trim(),
        residuos: document.getElementById('sug-residuos').value.trim(),
        observacao: document.getElementById('sug-obs').value.trim(),
      };
      const resp = await fetch('/api/suggest-point', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || 'Erro ao enviar indicação.');

      e.target.reset();
      modal?.classList.add('hidden');
      showToast(data.message || 'Indicação enviada com sucesso!');
    } catch (err) {
      showToast(err.message || 'Erro ao enviar indicação.');
    } finally {
      if (btn) btn.disabled = false;
    }
  });
}

async function bootstrap() {
  if (window.lucide) window.lucide.createIcons();
  initScrollHeader();
  initAutocomplete();
  initProfileTabs();
  initSuggestModal();

  // Mapa Leaflet gratuito (OpenStreetMap estilizado via CSS para visual limpo)
  mapInstance = L.map('unified-map', { zoomControl: false }).setView([-22.2819, -42.5315], 12);
  L.control.zoom({ position: 'bottomright' }).addTo(mapInstance);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 19,
  }).addTo(mapInstance);
  markersLayer = L.layerGroup().addTo(mapInstance);

  // Alternância Mapa / Lista
  document.getElementById('view-mode-map')?.addEventListener('click', () => setMapOrListMode('map'));
  document.getElementById('view-mode-list')?.addEventListener('click', () => setMapOrListMode('list'));

  // Eventos do Buscador
  document.getElementById('ask-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    handleAskSubmit();
  });

  document.querySelectorAll('.ask-chip').forEach((chip) => {
    chip.addEventListener('click', () => {
      const inp = document.getElementById('ask-query');
      if (inp) inp.value = chip.dataset.askChip;
      handleAskSubmit();
    });
  });

  const imgInput = document.getElementById('ask-image');
  const previewBar = document.getElementById('ask-preview-bar');
  const previewImg = document.getElementById('ask-preview-img');
  const previewName = document.getElementById('ask-preview-name');

  imgInput?.addEventListener('change', () => {
    const file = imgInput.files?.[0];
    if (!file) return;
    if (previewName) previewName.textContent = file.name;
    const reader = new FileReader();
    reader.onload = (ev) => {
      if (previewImg) previewImg.src = ev.target.result;
      previewBar?.classList.remove('hidden');
    };
    reader.readAsDataURL(file);
  });

  document.getElementById('ask-clear-img')?.addEventListener('click', () => {
    if (imgInput) imgInput.value = '';
    previewBar?.classList.add('hidden');
  });

  // Eventos dos filtros do Mapa
  document.querySelectorAll('.cat-pill').forEach((pill) => {
    pill.addEventListener('click', () => setActiveCategory(pill.dataset.cat));
  });

  let searchTimer = null;
  document.getElementById('map-search')?.addEventListener('input', () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(fetchAndRenderPoints, 200);
  });
  document.getElementById('map-bairro')?.addEventListener('change', fetchAndRenderPoints);
  document.getElementById('toggle-pev-attention')?.addEventListener('change', fetchAndRenderPoints);
  document.getElementById('toggle-restricted')?.addEventListener('change', fetchAndRenderPoints);
  document.getElementById('close-drawer-btn')?.addEventListener('click', closeDrawer);

  // Geolocation ("Perto de mim")
  document.getElementById('btn-near-me')?.addEventListener('click', () => {
    if (!navigator.geolocation) {
      showToast('Seu navegador não suporta geolocalização.');
      return;
    }
    showToast('Buscando sua localização...');
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        userCoords = { lat: pos.coords.latitude, lon: pos.coords.longitude };
        if (userMarker) mapInstance.removeLayer(userMarker);
        userMarker = L.circleMarker([userCoords.lat, userCoords.lon], {
          radius: 8,
          color: '#1d4ed8',
          fillColor: '#3b82f6',
          fillOpacity: 0.9,
          weight: 3,
        })
          .bindTooltip('Você está aqui')
          .addTo(mapInstance);

        renderListView(currentPoints);
        const withCoords = currentPoints.filter((p) => p.latitude && p.longitude);
        if (withCoords.length) {
          withCoords.sort(
            (a, b) =>
              haversineKm(userCoords.lat, userCoords.lon, a.latitude, a.longitude) -
              haversineKm(userCoords.lat, userCoords.lon, b.latitude, b.longitude)
          );
          const nearest = withCoords[0];
          mapInstance.flyTo([nearest.latitude, nearest.longitude], 14, { duration: 0.7 });
          openDrawer(nearest);
          showToast(`Mais próximo: ${nearest.nome_local}`);
        }
      },
      () => showToast('Não foi possível acessar sua localização. Use o filtro de bairro.'),
      { timeout: 8000 }
    );
  });

  await fetchAndRenderPoints();
}

document.addEventListener('DOMContentLoaded', bootstrap);
