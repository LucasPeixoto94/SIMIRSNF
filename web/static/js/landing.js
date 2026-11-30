/**
 * landing.js — Landing Page Scrapp-inspired do Recicla Friburgo · SIMIRS.
 * Conecta o agente tira-dúvidas (/api/ask), mapa unificado (/api/points),
 * ecossistema local (diretorio_iniciativas) e colaboração comunitária (/api/suggest-point).
 */

let mapInstance = null;
let markersLayer = null;
let userMarker = null;
let userCoords = null;
let activeCategory = '';
let currentPoints = [];
let allDirectory = [];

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

function openDrawer(pt) {
  const drawer = document.getElementById('point-drawer');
  const catLine = document.getElementById('drawer-category-line');
  const body = document.getElementById('drawer-body');
  if (!drawer || !body) return;

  if (catLine) {
    catLine.textContent = `${pt.categoria_principal} · ${pt.tipo_estrutura}`;
  }

  const verifLabel = String(pt.status_verificacao || '').includes('Base Oficial')
    ? 'Verificado na base oficial'
    : 'Mapeado Abr/2026 · Confirmar em campo';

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

    <div class="grid grid-cols-1 gap-2 py-3 border-y border-slate-100 text-[13px] text-slate-600">
      <div><strong class="text-slate-900">Iniciativa parceira:</strong> ${pt.iniciativa_parceira}</div>
      <div><strong class="text-slate-900">Verificação:</strong> ${verifLabel}</div>
      <div><strong class="text-slate-900">Horário:</strong> ${pt.horario_funcionamento || 'Confirmar no local'}</div>
      ${pt.contato_ou_referencia ? `<div><strong class="text-slate-900">Referência:</strong> ${pt.contato_ou_referencia}</div>` : ''}
    </div>

    ${attentionCallout}

    <div class="text-[14px] text-slate-700 leading-relaxed">
      <strong class="block text-[13px] text-slate-900 mb-1">Regras práticas de entrega</strong>
      ${pt.regras_descarte}
    </div>

    <div class="space-y-2 pt-2">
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
  `;

  drawer.classList.remove('drawer-closed');
  if (window.lucide) window.lucide.createIcons();
}

function closeDrawer() {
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
    const icon = L.divIcon({
      className: 'simirs-pin-wrapper',
      html: `<div class="${cfg.cls}"><span>${cfg.label}</span></div>`,
      iconSize: [cfg.size, cfg.size],
      iconAnchor: [cfg.size / 2, cfg.size / 2],
    });
    const marker = L.marker([pt.latitude, pt.longitude], { icon });
    marker.bindTooltip(`${pt.nome_local} (${pt.bairro})`, { direction: 'top', offset: [0, -14] });
    marker.on('click', () => openDrawer(pt));
    marker.addTo(markersLayer);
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
  renderMarkers(currentPoints, data.usina);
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

function renderAskResult(data) {
  const container = document.getElementById('ask-result');
  if (!container) return;

  const res = data.result;
  const pts = data.recommended_points || [];
  const style = destinationAccent(res.destino_unificado);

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

      <div class="rounded-xl ${style.bgTint} p-4 text-[14px] text-slate-800 leading-relaxed">
        <strong class="block text-[13px] ${style.titleColor} mb-1">Como preparar em 10 segundos</strong>
        ${res.como_preparar_10s}
      </div>

      ${ptsHtml}
    </div>
  `;

  container.classList.remove('hidden');
  if (window.lucide) window.lucide.createIcons();

  container.querySelectorAll('[data-focus-pt]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const targetId = btn.dataset.focusPt;
      const found = currentPoints.find((p) => p.id_ponto === targetId);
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

function initScrollHeader() {
  const header = document.getElementById('site-header');
  if (!header) return;
  const onScroll = () => header.classList.toggle('is-scrolled', window.scrollY > 12);
  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();
}

function initSuggestModal() {
  const modal = document.getElementById('suggest-modal');
  document.getElementById('open-suggest-btn')?.addEventListener('click', () => modal?.classList.remove('hidden'));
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
  initSuggestModal();

  // Mapa Leaflet gratuito (OpenStreetMap estilizado via CSS para visual limpo)
  mapInstance = L.map('unified-map', { zoomControl: false }).setView([-22.2819, -42.5315], 12);
  L.control.zoom({ position: 'bottomright' }).addTo(mapInstance);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 19,
  }).addTo(mapInstance);
  markersLayer = L.layerGroup().addTo(mapInstance);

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
