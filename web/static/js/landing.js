/**
 * landing.js — Lógica da Landing Page Híbrida Moderna e Acolhedora (Recicla Friburgo · SIMIRS).
 * Zero emojis, paleta iluminada (#1D6342, #E7F3EC, #D4623A, #C48329, #3B6278), Bricolage + DM Sans.
 */

let mapInstance = null;
let markersLayer = null;
let userMarker = null;
let userCoords = null;
let activeCategory = '';
let currentPoints = [];
let allDirectory = [];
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

function pinStyleForPoint(pt) {
  if (pt.restrito) return { fill: '#55625A', radius: 7, stroke: '#FFFFFF' };
  if (pt.pev_atencao) return { fill: '#D4623A', radius: 8, stroke: '#FFFFFF' };

  const cat = (pt.categoria_principal || '').toLowerCase();
  if (cat.includes('eletro')) return { fill: '#3B6278', radius: 9, stroke: '#FFFFFF' };
  if (cat.includes('vidro') || cat.includes('lâmpada') || cat.includes('lampada')) {
    return { fill: '#C48329', radius: 10, stroke: '#FFFFFF' };
  }
  if (cat.includes('orgânic') || cat.includes('organic') || cat.includes('cooperativa')) {
    return { fill: '#55625A', radius: 9, stroke: '#FFFFFF' };
  }
  return { fill: '#1D6342', radius: 11, stroke: '#FFFFFF' };
}

function createEditorialSvgMarker(pt) {
  const s = pinStyleForPoint(pt);
  const size = (s.radius + 3) * 2;
  const c = size / 2;
  const svg = `
    <svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" xmlns="http://www.w3.org/2000/svg">
      <circle cx="${c}" cy="${c}" r="${s.radius}" fill="${s.fill}" stroke="${s.stroke}" stroke-width="2" />
    </svg>
  `;
  return L.divIcon({
    className: 'editorial-pin-wrapper',
    html: `<div class="editorial-pin">${svg}</div>`,
    iconSize: [size, size],
    iconAnchor: [c, c],
  });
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
  const partnerHeader = document.getElementById('drawer-partner-mono');
  const body = document.getElementById('drawer-body');
  if (!drawer || !body) return;

  if (partnerHeader) {
    partnerHeader.textContent = pt.iniciativa_parceira || pt.categoria_principal || 'Ponto de descarte';
  }

  const verifIsOfficial = String(pt.status_verificacao || '').includes('Base Oficial');
  const verifTag = verifIsOfficial
    ? `<span class="inline-block rounded-full bg-forest-soft text-forest px-2.5 py-0.5 text-xs font-medium">Verificado na base oficial</span>`
    : `<span class="inline-block rounded-full bg-ochre-soft text-ochre px-2.5 py-0.5 text-xs font-medium">Mapeado Abr/2026 · Confirmar em campo</span>`;

  const statusText =
    pt.relato_ativo && pt.dias_desde_relato !== null
      ? `${pt.status_atual} (há ${Number(pt.dias_desde_relato).toFixed(1).replace('.', ',')}d)`
      : 'Aguardando confirmação semanal';

  const attentionCallout = pt.pev_atencao
    ? `<div class="rounded-xl bg-terracotta-soft border border-terracotta/25 px-3.5 py-3 text-[13px] text-ink leading-relaxed">
         <strong class="font-semibold text-terracotta block mb-0.5">Atenção antes de descartar</strong>
         Este PEV de 1.000 L fica aberto na via pública. Confira se não há lixo comum misturado antes de colocar seus recicláveis limpos.
       </div>`
    : '';

  const userDistHtml =
    userCoords && pt.latitude && pt.longitude
      ? `<div class="text-xs font-semibold text-forest mt-1">A cerca de ${haversineKm(userCoords.lat, userCoords.lon, pt.latitude, pt.longitude).toFixed(1).replace('.', ',')} km de você</div>`
      : '';

  body.innerHTML = `
    <div class="space-y-1.5">
      ${verifTag}
      <h3 class="font-display text-xl font-bold text-ink leading-snug pt-0.5">${pt.nome_local}</h3>
      <p class="text-sm text-muted">${pt.endereco || pt.bairro}</p>
      <div class="text-xs font-medium text-muted">${pt.bairro} · ${pt.distrito_oficial}</div>
      ${userDistHtml}
    </div>

    <div class="rounded-xl bg-paper border border-hairline p-3.5 space-y-2 text-[13px]">
      <div class="flex justify-between gap-2">
        <span class="text-muted">Categoria</span>
        <span class="text-ink font-medium text-right">${pt.categoria_principal}</span>
      </div>
      <div class="flex justify-between gap-2">
        <span class="text-muted">Estrutura</span>
        <span class="text-ink font-medium text-right">${pt.tipo_estrutura}</span>
      </div>
      <div class="flex justify-between gap-2">
        <span class="text-muted">Situação recente</span>
        <span class="text-ink font-medium text-right">${statusText}</span>
      </div>
      <div class="flex justify-between gap-2">
        <span class="text-muted">Horário</span>
        <span class="text-ink text-right">${pt.horario_funcionamento || 'Confirmar no local'}</span>
      </div>
    </div>

    ${attentionCallout}

    <div class="text-sm text-ink leading-relaxed">
      <div class="text-xs font-semibold text-muted mb-1">Regras práticas</div>
      <p>${pt.regras_descarte}</p>
    </div>

    <div class="space-y-2 pt-1">
      ${
        pt.url_google_maps
          ? `<a href="${pt.url_google_maps}" target="_blank" rel="noopener"
               class="w-full py-2.5 px-4 bg-forest hover:bg-forest-dark text-surface rounded-xl text-sm font-semibold flex items-center justify-center gap-2 transition-colors">
               <i data-lucide="navigation" class="w-4 h-4" stroke-width="1.75"></i>
               <span>Traçar rota</span>
             </a>`
          : ''
      }
      <div class="grid grid-cols-2 gap-2">
        <a href="${pt.whatsapp_url || '#'}" target="_blank" rel="noopener"
          class="py-2 px-3 rounded-xl bg-forest-soft hover:bg-forest hover:text-surface text-forest text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors">
          <i data-lucide="share-2" class="w-3.5 h-3.5" stroke-width="1.75"></i>
          <span>WhatsApp</span>
        </a>
        <a href="/api/points/${encodeURIComponent(pt.id_ponto)}/card.png" download
          class="py-2 px-3 rounded-xl border border-hairline hover:bg-paper text-ink bg-surface text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors">
          <i data-lucide="qr-code" class="w-3.5 h-3.5 text-forest" stroke-width="1.75"></i>
          <span>Cartão QR</span>
        </a>
      </div>
    </div>

    <!-- Confirmação comunitária (TTL 7 dias) -->
    <div class="pt-4 border-t border-hairline space-y-2.5">
      <div>
        <div class="text-xs font-semibold text-ink">Confirmar situação hoje (vale 7 dias)</div>
        <p class="text-xs text-muted mt-0.5">Ajude quem vai descartar depois de você.</p>
      </div>
      <div class="grid grid-cols-2 gap-2">
        <button type="button" data-quick-status="Reciclável Limpo" class="quick-verify-btn py-2 px-2.5 rounded-xl bg-forest-soft hover:bg-forest hover:text-surface text-forest text-xs font-semibold transition-colors">Limpo e ativo</button>
        <button type="button" data-quick-status="Contaminação Leve" class="quick-verify-btn py-2 px-2.5 rounded-xl bg-ochre-soft hover:bg-ochre hover:text-surface text-ochre text-xs font-semibold transition-colors">Misturado</button>
        <button type="button" data-quick-status="Transbordando / Sem coleta" class="quick-verify-btn py-2 px-2.5 rounded-xl bg-terracotta-soft hover:bg-terracotta hover:text-surface text-terracotta text-xs font-semibold transition-colors">Cheio / lotado</button>
        <button type="button" data-quick-status="Descaracterizado / Lixo Comum" class="quick-verify-btn py-2 px-2.5 rounded-xl bg-terracotta-soft hover:bg-terracotta hover:text-surface text-terracotta text-xs font-semibold transition-colors">Com lixo comum</button>
      </div>
      <label class="inline-flex items-center gap-1.5 text-xs font-medium text-muted hover:text-forest cursor-pointer">
        <i data-lucide="camera" class="w-3.5 h-3.5" stroke-width="1.75"></i>
        <span>Analisar foto em memória (LGPD: não salva)</span>
        <input id="drawer-photo-input" type="file" accept="image/*" capture="environment" class="hidden" />
      </label>
      <div id="drawer-verify-feedback" class="hidden text-xs rounded-xl border border-hairline bg-paper p-3 text-ink"></div>
    </div>
  `;

  drawer.classList.remove('drawer-closed');
  if (window.lucide) window.lucide.createIcons();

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
          ? `Sugestão: "${data.status_sugerido}" — ${data.resumo}`
          : data.resumo;
      }
    } catch {
      if (fb) fb.textContent = 'Não foi possível analisar a imagem. Utilize os botões acima.';
    }
  });
}

function closeDrawer() {
  document.getElementById('point-drawer')?.classList.add('drawer-closed');
}

function renderMarkers(points, usina) {
  if (!markersLayer) return;
  markersLayer.clearLayers();

  if (usina) {
    const usinaSvg = `
      <svg width="24" height="24" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
        <rect x="3" y="3" width="18" height="18" rx="4" fill="#16211B" stroke="#FFFFFF" stroke-width="2" />
      </svg>
    `;
    const usinaIcon = L.divIcon({
      className: 'editorial-pin-wrapper',
      html: `<div class="editorial-pin">${usinaSvg}</div>`,
      iconSize: [24, 24],
      iconAnchor: [12, 12],
    });
    L.marker([usina.latitude, usina.longitude], { icon: usinaIcon })
      .bindPopup(`<div class="text-xs"><strong>${usina.nome}</strong><br/>RJ-130, Km 63 · Triagem dos recicláveis secos.</div>`)
      .addTo(markersLayer);
  }

  points.forEach((pt) => {
    if (pt.latitude === null || pt.longitude === null) return;
    const marker = L.marker([pt.latitude, pt.longitude], { icon: createEditorialSvgMarker(pt) });
    marker.bindTooltip(`${pt.nome_local} (${pt.bairro})`, { direction: 'top', offset: [0, -10] });
    marker.on('click', () => openDrawer(pt));
    marker.addTo(markersLayer);
  });
}

function renderListView(points) {
  const listEl = document.getElementById('points-list-view');
  if (!listEl) return;

  if (!points.length) {
    listEl.innerHTML = `<div class="p-8 text-center text-sm text-muted">Nenhum ponto encontrado para os filtros selecionados.</div>`;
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
      return `
        <button type="button" data-list-pt="${pt.id_ponto}"
          class="w-full px-5 py-3.5 text-left hover:bg-paper flex items-center justify-between gap-4 transition-colors">
          <div class="min-w-0">
            <div class="text-xs font-medium text-muted">${pt.bairro} · ${pt.categoria_principal}</div>
            <div class="font-display text-base font-semibold text-ink truncate mt-0.5">${pt.nome_local}</div>
          </div>
          <div class="text-xs font-semibold text-forest shrink-0">${distText}</div>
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
    btnMap.classList.toggle('bg-forest', !isList);
    btnMap.classList.toggle('text-surface', !isList);
    btnMap.classList.toggle('font-semibold', !isList);
    btnMap.classList.toggle('text-muted', isList);

    btnList.classList.toggle('bg-forest', isList);
    btnList.classList.toggle('text-surface', isList);
    btnList.classList.toggle('font-semibold', isList);
    btnList.classList.toggle('text-muted', !isList);
  }
  if (!isList) setTimeout(() => mapInstance?.invalidateSize(), 80);
}

function populateQrSelector(points) {
  const sel = document.getElementById('qr-point-select');
  if (!sel || sel.dataset.populated === 'true') return;
  const publicPts = points.filter((p) => !p.restrito);
  if (!publicPts.length) return;

  sel.innerHTML = publicPts
    .map((p) => `<option value="${p.id_ponto}">${p.nome_local} — ${p.bairro} (${p.tipo_estrutura})</option>`)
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

function renderEcosystem() {
  const grid = document.getElementById('ecosystem-grid');
  if (!grid || grid.dataset.rendered === 'true') return;

  const items = [
    {
      tag: 'Vidro e especiais · Paissandu',
      tagClass: 'bg-ochre-soft text-ochre',
      name: 'SustentARP',
      desc: 'Ecoponto parceiro no Espaço Arp ligado ao Projeto Ciclo do Vidro e descarte de itens especiais.',
      accepts: 'Vidro, eletrônicos, óleo de cozinha, cápsulas de café, tampinhas e higiene bucal.',
      filter: 'vidro',
    },
    {
      tag: 'Eletroeletrônicos · 17 pontos',
      tagClass: 'bg-slate-blue-soft text-slate-blue',
      name: 'Reciclotron (UFF)',
      desc: 'Rede de totens e contêineres coordenada pela UFF com acúmulo de pontos no aplicativo.',
      accepts: 'Celulares, cabos, carregadores, computadores, TVs de LED e eletroportáteis.',
      filter: 'eletronicos',
    },
    {
      tag: 'Orgânicos · Horto Municipal',
      tagClass: 'bg-forest-soft text-forest',
      name: 'Organokits / Clube do Húmus',
      desc: 'Compostagem comunitária e oficinas de educação ambiental para desviar restos de alimentos do aterro.',
      accepts: 'Restos de alimentos e resíduos orgânicos (assinatura e consulta).',
      filter: 'organicos',
    },
    {
      tag: 'Rede solidária · Sede',
      tagClass: 'bg-forest-soft text-forest',
      name: 'Cooperativa Recicla Friburgo',
      desc: 'Coletivo local de catadores que depende da doação de recicláveis limpos e bem separados.',
      accepts: 'Plástico, papel, papelão e metal limpos (confirmar entrega diretamente).',
      filter: '',
    },
    {
      tag: 'Moda circular · Centro',
      tagClass: 'bg-forest-soft text-forest',
      name: 'EcoModas',
      desc: 'Coleta de garrafas PET nas matas do teleférico, oficinas educativas e parceiro de troca do Reciclotron.',
      accepts: 'Garrafas PET e ações educativas locais (sob consulta).',
      filter: '',
    },
    {
      tag: 'Lâmpadas, remédios e sucata',
      tagClass: 'bg-ochre-soft text-ochre',
      name: 'Reciclus, Farmácias e Recicladoras',
      desc: 'Atacadão (Duas Pedras) recebe lâmpadas; Drogarias Pacheco e Droga Raia recebem medicamentos vencidos.',
      accepts: 'Lâmpadas, medicamentos e recicláveis (Irmãos Moraes: (22) 2522-2566).',
      filter: 'lampadas',
    },
  ];

  grid.innerHTML = items
    .map(
      (item) => `
      <article class="rounded-xl border border-hairline p-6 bg-surface flex flex-col justify-between">
        <div>
          <span class="inline-block rounded-full ${item.tagClass} px-2.5 py-0.5 text-xs font-medium">${item.tag}</span>
          <h3 class="font-display text-xl font-bold text-ink mt-3">${item.name}</h3>
          <p class="text-sm text-muted mt-2 leading-relaxed">${item.desc}</p>
        </div>
        <div class="mt-5 pt-3.5 border-t border-hairline space-y-2">
          <p class="text-xs text-ink leading-relaxed"><strong class="font-semibold">Recebe:</strong> ${item.accepts}</p>
          ${
            item.filter
              ? `<button type="button" data-eco-filter="${item.filter}" class="text-xs font-semibold text-forest hover:underline inline-flex items-center gap-1">Ver no mapa →</button>`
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
  renderEcosystem();
}

function setActiveCategory(cat) {
  activeCategory = cat || '';
  document.querySelectorAll('.cat-pill').forEach((btn) => {
    const active = (btn.dataset.cat || '') === activeCategory;
    btn.classList.toggle('border-forest', active);
    btn.classList.toggle('bg-forest', active);
    btn.classList.toggle('text-surface', active);
    btn.classList.toggle('font-semibold', active);
    btn.classList.toggle('border-hairline', !active);
    btn.classList.toggle('bg-surface', !active);
    btn.classList.toggle('text-ink', !active);
  });
  fetchAndRenderPoints();
}

function semanticAccent(dest) {
  const d = (dest || '').toLowerCase();
  if (d.includes('rejeito') || d.includes('lixo comum')) {
    return { border: '#D4623A', tag: 'bg-terracotta-soft text-terracotta' };
  }
  if (d.includes('eletrôn') || d.includes('reciclotron')) {
    return { border: '#3B6278', tag: 'bg-slate-blue-soft text-slate-blue' };
  }
  if (d.includes('vidro') || d.includes('lâmpada') || d.includes('medicament') || d.includes('logística')) {
    return { border: '#C48329', tag: 'bg-ochre-soft text-ochre' };
  }
  return { border: '#1D6342', tag: 'bg-forest-soft text-forest' };
}

function renderAskResult(data) {
  const container = document.getElementById('ask-result');
  if (!container) return;

  const res = data.result;
  const pts = data.recommended_points || [];
  const sem = semanticAccent(res.destino_unificado);
  const componentes = res.componentes || [];
  const selectedBairro = document.getElementById('ask-bairro')?.value || '';

  const prepSteps = componentes.length
    ? componentes
        .map(
          (c, idx) =>
            `<li class="flex items-start gap-2.5"><span class="w-5 h-5 rounded-full bg-paper border border-hairline text-xs font-semibold text-ink inline-flex items-center justify-center shrink-0 mt-0.5">${idx + 1}</span><span><strong class="font-semibold text-ink">${c.parte}:</strong> <span class="text-muted">${c.destino}</span></span></li>`
        )
        .join('')
    : `<li class="flex items-start gap-2.5"><span class="w-5 h-5 rounded-full bg-paper border border-hairline text-xs font-semibold text-ink inline-flex items-center justify-center shrink-0 mt-0.5">1</span><span class="text-ink">${res.como_preparar_10s}</span></li>`;

  const demandHtml = res.demanda_feedback
    ? `<div class="mt-4 rounded-xl bg-ochre-soft border border-ochre/25 px-4 py-3 text-xs text-ink flex flex-col sm:flex-row sm:items-center justify-between gap-2">
         <span>${res.demanda_feedback}</span>
         <button type="button" id="demand-suggest-btn" class="font-semibold text-ochre underline shrink-0 text-left">Indicar ponto</button>
       </div>`
    : '';

  const pointsHtml = pts.length
    ? pts
        .map(
          (pt) => `
          <div class="p-3.5 rounded-xl bg-paper/70 border border-hairline flex flex-col gap-1">
            <div class="flex items-center justify-between gap-2 text-xs text-muted">
              <span class="font-medium">${pt.bairro}</span>
              ${
                pt.dist_viaria_estimada_km !== null && pt.dist_viaria_estimada_km !== undefined
                  ? `<span>${Number(pt.dist_viaria_estimada_km).toFixed(1).replace('.', ',')} km da usina</span>`
                  : ''
              }
            </div>
            <div class="font-display text-base font-semibold text-ink">${pt.nome_local}</div>
            <div class="flex items-center gap-4 pt-1 text-xs font-semibold">
              ${
                pt.url_google_maps
                  ? `<a href="${pt.url_google_maps}" target="_blank" rel="noopener" class="text-forest hover:underline">Traçar rota →</a>`
                  : `<span class="text-muted font-normal">Confirmar unidade local</span>`
              }
              ${
                pt.latitude && pt.longitude
                  ? `<button type="button" data-focus-pt="${pt.id_ponto}" class="text-muted hover:text-ink font-medium">Ver no mapa</button>`
                  : ''
              }
            </div>
          </div>`
        )
        .join('')
    : `<p class="text-sm text-muted py-2">Este item não deve ser depositado nos pontos de coleta seletiva. Siga a orientação de preparo ao lado.</p>`;

  container.innerHTML = `
    <div class="p-5 sm:p-6 bg-surface rounded-b-2xl" style="border-left: 4px solid ${sem.border};">
      <div class="flex flex-wrap items-start justify-between gap-4 pb-4 border-b border-hairline">
        <div>
          <span class="inline-block rounded-full ${sem.tag} px-3 py-0.5 text-xs font-semibold">${res.destino_unificado}</span>
          <h2 class="font-display text-2xl font-bold text-ink mt-2">${res.item}</h2>
          <p class="text-sm text-muted mt-1.5 max-w-2xl leading-relaxed">${res.por_que}</p>
        </div>
        <a href="${res.whatsapp_url}" target="_blank" rel="noopener"
          class="px-4 py-2 rounded-full bg-forest-soft hover:bg-forest hover:text-surface text-forest text-xs font-semibold inline-flex items-center gap-1.5 transition-colors shrink-0">
          <i data-lucide="share-2" class="w-3.5 h-3.5" stroke-width="1.75"></i>
          <span>Enviar no WhatsApp</span>
        </a>
      </div>

      ${demandHtml}

      <div class="grid grid-cols-1 lg:grid-cols-2 gap-6 pt-5">
        <div>
          <div class="text-xs font-semibold text-muted mb-3">Como preparar</div>
          <ol class="space-y-2.5 text-sm leading-relaxed">${prepSteps}</ol>
          ${
            componentes.length
              ? `<p class="text-xs text-muted mt-3.5 pt-3 border-t border-hairline">${res.como_preparar_10s}</p>`
              : ''
          }
        </div>
        <div class="space-y-2.5">
          <div class="text-xs font-semibold text-muted">Onde entregar com confiança</div>
          <div class="space-y-2.5">${pointsHtml}</div>
        </div>
      </div>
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
    showToast('Digite um item ou anexe uma foto para consultar.');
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
      submitBtn.textContent = 'Consultar destino';
    }
  }
}

function hideAutocomplete() {
  document.getElementById('ask-autocomplete')?.classList.add('hidden');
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
        class="autocomplete-item px-3.5 py-2.5 cursor-pointer hover:bg-forest-soft flex items-center justify-between gap-2 text-sm text-ink transition-colors">
        <span class="truncate font-medium">${s.item}</span>
        <span class="text-xs text-muted shrink-0">${s.veredito}</span>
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

function initMobileMenu() {
  const toggle = document.getElementById('mobile-menu-toggle');
  const drawer = document.getElementById('mobile-nav-drawer');
  toggle?.addEventListener('click', () => {
    const isHidden = drawer?.classList.toggle('hidden');
    toggle.setAttribute('aria-expanded', String(!isHidden));
  });
  document.querySelectorAll('.mobile-nav-link').forEach((link) => {
    link.addEventListener('click', () => drawer?.classList.add('hidden'));
  });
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
      showToast(data.message || 'Indicação recebida para verificação.');
    } catch (err) {
      showToast(err.message || 'Erro ao enviar indicação.');
    } finally {
      if (btn) btn.disabled = false;
    }
  });
}

async function bootstrap() {
  if (window.lucide) window.lucide.createIcons();
  initMobileMenu();
  initAutocomplete();
  initSuggestModal();

  mapInstance = L.map('unified-map', { zoomControl: false }).setView([-22.2819, -42.5315], 12);
  L.control.zoom({ position: 'bottomright' }).addTo(mapInstance);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 19,
  }).addTo(mapInstance);
  markersLayer = L.layerGroup().addTo(mapInstance);

  document.getElementById('view-mode-map')?.addEventListener('click', () => setMapOrListMode('map'));
  document.getElementById('view-mode-list')?.addEventListener('click', () => setMapOrListMode('list'));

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
          radius: 7,
          color: '#FFFFFF',
          fillColor: '#16211B',
          fillOpacity: 1,
          weight: 2,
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
          showToast(`Ponto mais próximo: ${nearest.nome_local}`);
        }
      },
      () => showToast('Não foi possível obter sua localização. Use o filtro por bairro.'),
      { timeout: 8000 }
    );
  });

  await fetchAndRenderPoints();
}

document.addEventListener('DOMContentLoaded', bootstrap);
