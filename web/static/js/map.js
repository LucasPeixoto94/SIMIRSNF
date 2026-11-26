/**
 * map.js — Mapa Leaflet full-bleed (CartoDB Positron), filtros, Geolocation e Drawer de detalhes.
 */

import { state, showToast, statusColorHex, statusBadgeClasses, formatBR } from '/static/js/app.js';

let mapInstance = null;
let markersLayer = null;
let userMarker = null;
let userCoords = null;
let activeTypeFilter = '';
let currentPoints = [];
let onGoAuditCallback = null;

function haversineKm(lat1, lon1, lat2, lon2) {
  const R = 6371;
  const dLat = ((lat2 - lat1) * Math.PI) / 180;
  const dLon = ((lon2 - lon1) * Math.PI) / 180;
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos((lat1 * Math.PI) / 180) * Math.cos((lat2 * Math.PI) / 180) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

function createPinIcon(point) {
  const isEco = String(point.tipo_estrutura).includes('Ecoponto');
  const isRestricted = !point.publico_aberto;
  const baseClass = isRestricted
    ? 'simirs-pin simirs-pin-pev simirs-pin-restricted'
    : isEco
    ? 'simirs-pin simirs-pin-eco'
    : 'simirs-pin simirs-pin-pev';
  const label = isEco ? '2.5k' : '1k';
  const dotColor = statusColorHex(point.status_atual);

  return L.divIcon({
    className: 'simirs-pin-wrapper',
    html: `<div class="${baseClass}"><span>${label}</span><span class="simirs-status-dot" style="background:${dotColor}"></span></div>`,
    iconSize: isEco ? [34, 34] : [28, 28],
    iconAnchor: isEco ? [17, 17] : [14, 14],
  });
}

function createUsinaIcon() {
  return L.divIcon({
    className: 'simirs-pin-wrapper',
    html: `<div class="simirs-pin simirs-pin-usina" title="Usina de Triagem de Córrego Dantas"><span>USINA</span></div>`,
    iconSize: [38, 38],
    iconAnchor: [19, 19],
  });
}

function openDrawer(point) {
  const drawer = document.getElementById('point-drawer');
  const headerBadges = document.getElementById('drawer-header-badges');
  const body = document.getElementById('drawer-body');
  if (!drawer || !headerBadges || !body) return;

  const isEco = String(point.tipo_estrutura).includes('Ecoponto');
  const typeBadge = isEco
    ? `<span class="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-civic-700 border border-emerald-200">${point.tipo_estrutura}</span>`
    : `<span class="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-blue-50 text-blue-700 border border-blue-200">${point.tipo_estrutura}</span>`;

  const accessBadge = point.publico_aberto
    ? `<span class="px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-700">Público Aberto</span>`
    : `<span class="px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-200 text-slate-700">${point.acesso}</span>`;

  const statusBadge = `<span class="px-2.5 py-0.5 rounded-full text-xs font-semibold border ${statusBadgeClasses(point.status_atual)}">${point.status_atual}</span>`;

  headerBadges.innerHTML = `${typeBadge}${accessBadge}${statusBadge}`;

  const ttlText =
    point.relato_ativo && point.dias_desde_relato !== null
      ? `Atualizado há ${formatBR(point.dias_desde_relato, 1)} dias (válido por 7 dias)`
      : 'Sem relato nos últimos 7 dias — aguardando verificação';

  const userDistHtml =
    userCoords !== null
      ? `<div class="bg-emerald-50 border border-emerald-200 rounded-xl p-2.5 text-xs text-emerald-900 flex items-center justify-between">
           <span>Distância aproximada de você</span>
           <strong>${formatBR(haversineKm(userCoords.lat, userCoords.lon, point.latitude, point.longitude), 1)} km</strong>
         </div>`
      : '';

  body.innerHTML = `
    <div>
      <h2 class="font-display text-lg font-extrabold text-slate-900 leading-snug">${point.local_padronizado}</h2>
      <p class="text-sm text-slate-600 mt-0.5">${point.bairro} · ${point.distrito_oficial}</p>
      <p class="text-xs text-slate-500 mt-1">${ttlText}</p>
    </div>

    ${userDistHtml}

    <div class="grid grid-cols-2 gap-2.5 text-xs">
      <div class="bg-slate-50 border border-slate-200 rounded-xl p-2.5">
        <div class="text-slate-500">Capacidade</div>
        <div class="font-bold text-slate-900 text-sm mt-0.5">${Number(point.capacidade_total_litros).toLocaleString('pt-BR')} L</div>
      </div>
      <div class="bg-slate-50 border border-slate-200 rounded-xl p-2.5">
        <div class="text-slate-500">Distância até a Usina</div>
        <div class="font-bold text-slate-900 text-sm mt-0.5">${formatBR(point.dist_viaria_estimada_km, 1)} km</div>
      </div>
    </div>

    <div class="bg-slate-50 border border-slate-200 rounded-xl p-3 text-xs text-slate-600">
      <strong class="text-slate-800 block mb-1">O que levar neste ponto:</strong>
      Plástico, papel, papelão, metal e vidro inteiro — sempre limpos e secos (sem comida ou gordura).
    </div>

    <div class="space-y-2 pt-1">
      <a href="${point.url_google_maps}" target="_blank" rel="noopener"
        class="w-full py-2.5 px-4 rounded-xl bg-civic-700 hover:bg-civic-800 text-white text-sm font-semibold flex items-center justify-center gap-2 shadow-sm transition">
        <i data-lucide="navigation" class="w-4 h-4"></i> Traçar rota no Google Maps
      </a>
      <a href="/api/points/${encodeURIComponent(point.id_ponto)}/card.png" download
        class="w-full py-2.5 px-4 rounded-xl bg-white hover:bg-slate-50 text-slate-800 border border-slate-200 text-sm font-semibold flex items-center justify-center gap-2 transition">
        <i data-lucide="qr-code" class="w-4 h-4 text-civic-700"></i> Baixar Cartão QR Code (PNG)
      </a>
      <button id="drawer-audit-btn" type="button"
        class="w-full py-2 px-4 rounded-xl text-xs font-semibold text-slate-600 hover:text-civic-700 hover:bg-emerald-50 flex items-center justify-center gap-1.5 transition">
        <i data-lucide="flag" class="w-3.5 h-3.5"></i> Avisar status deste ponto
      </button>
    </div>
  `;

  drawer.classList.remove('drawer-closed');
  if (window.lucide) window.lucide.createIcons();

  document.getElementById('drawer-audit-btn')?.addEventListener('click', () => {
    closeDrawer();
    if (onGoAuditCallback) onGoAuditCallback(point.id_ponto);
  });
}

function closeDrawer() {
  document.getElementById('point-drawer')?.classList.add('drawer-closed');
}

function renderListPanel(points) {
  const panel = document.getElementById('map-list-panel');
  if (!panel) return;

  if (!points.length) {
    panel.innerHTML = `<div class="p-4 text-xs text-slate-500 text-center">Nenhum ponto encontrado para este filtro.</div>`;
    return;
  }

  panel.innerHTML = points
    .map((p) => {
      const distBadge =
        userCoords !== null
          ? `<span class="text-[11px] font-semibold text-civic-700">${formatBR(haversineKm(userCoords.lat, userCoords.lon, p.latitude, p.longitude), 1)} km</span>`
          : `<span class="text-[11px] text-slate-400">${Number(p.capacidade_total_litros).toLocaleString('pt-BR')} L</span>`;
      return `
        <button data-list-point="${p.id_ponto}" class="w-full px-3.5 py-2.5 text-left hover:bg-slate-50 flex items-center justify-between gap-2 transition">
          <div class="min-w-0">
            <div class="text-sm font-semibold text-slate-900 truncate">${p.local_padronizado}</div>
            <div class="text-xs text-slate-500 truncate">${p.bairro} · ${p.status_atual}</div>
          </div>
          ${distBadge}
        </button>
      `;
    })
    .join('');

  panel.querySelectorAll('[data-list-point]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const found = currentPoints.find((pt) => pt.id_ponto === btn.dataset.listPoint);
      if (found) {
        mapInstance.flyTo([found.latitude, found.longitude], 15, { duration: 0.6 });
        openDrawer(found);
        panel.classList.add('hidden');
      }
    });
  });
}

function renderMarkers(points, usina) {
  if (!markersLayer) return;
  markersLayer.clearLayers();

  if (usina) {
    L.marker([usina.latitude, usina.longitude], { icon: createUsinaIcon() })
      .bindPopup(
        `<div class="text-xs"><strong>${usina.nome}</strong><br/>RJ-130, Km 63 · 1 esteira, 3 prensas, 5 triadores.<br/>40% de rejeito atual por contaminação.</div>`
      )
      .addTo(markersLayer);
  }

  points.forEach((pt) => {
    const marker = L.marker([pt.latitude, pt.longitude], { icon: createPinIcon(pt) });
    marker.bindTooltip(`${pt.local_padronizado} (${pt.bairro})`, { direction: 'top', offset: [0, -14] });
    marker.on('click', () => {
      openDrawer(pt);
    });
    marker.addTo(markersLayer);
  });
}

export async function refreshMapPoints() {
  const search = document.getElementById('map-search')?.value.trim() || '';
  const bairro = document.getElementById('map-bairro')?.value || '';
  const includeRestricted = document.getElementById('toggle-restricted')?.checked || false;

  const params = new URLSearchParams({
    include_restricted: String(includeRestricted),
    bairro,
    search,
    tipo: activeTypeFilter,
  });

  const resp = await fetch(`/api/points?${params.toString()}`);
  const data = await resp.json();

  state.usina = data.usina;
  state.bairros = data.bairros || [];
  currentPoints = data.points || [];

  if (userCoords) {
    currentPoints.sort(
      (a, b) =>
        haversineKm(userCoords.lat, userCoords.lon, a.latitude, a.longitude) -
        haversineKm(userCoords.lat, userCoords.lon, b.latitude, b.longitude)
    );
  }

  const badge = document.getElementById('map-count-badge');
  if (badge) badge.textContent = `${currentPoints.length} ${currentPoints.length === 1 ? 'ponto' : 'pontos'}`;

  populateBairroSelects(state.bairros);
  renderMarkers(currentPoints, data.usina);
  renderListPanel(currentPoints);
}

function populateBairroSelects(bairros) {
  const mapSel = document.getElementById('map-bairro');
  if (mapSel && mapSel.options.length <= 1) {
    bairros.forEach((b) => {
      const opt = document.createElement('option');
      opt.value = b;
      opt.textContent = b;
      mapSel.appendChild(opt);
    });
  }
  const clfSel = document.getElementById('clf-bairro');
  if (clfSel && clfSel.options.length <= 1) {
    const extras = ['Riograndina', 'Duas Pedras', 'Ponte da Saudade', 'Amparo'];
    const merged = Array.from(new Set([...bairros, ...extras])).sort();
    merged.forEach((b) => {
      const opt = document.createElement('option');
      opt.value = b;
      opt.textContent = b;
      clfSel.appendChild(opt);
    });
  }
}

export function focusPointOnMap(idPonto) {
  setTimeout(() => {
    if (mapInstance) mapInstance.invalidateSize();
    const found = currentPoints.find((p) => p.id_ponto === idPonto);
    if (found && mapInstance) {
      mapInstance.flyTo([found.latitude, found.longitude], 15, { duration: 0.7 });
      openDrawer(found);
    }
  }, 120);
}

export async function initMapView({ onGoAudit }) {
  onGoAuditCallback = onGoAudit;

  mapInstance = L.map('leaflet-map', {
    zoomControl: false,
  }).setView([-22.2819, -42.5315], 12);

  L.control.zoom({ position: 'bottomright' }).addTo(mapInstance);

  // Tile 100% gratuito sem API key (OpenStreetMap estilizado via CSS para visual limpo)
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 19,
  }).addTo(mapInstance);

  markersLayer = L.layerGroup().addTo(mapInstance);

  // Eventos de filtros
  let debounceTimer = null;
  document.getElementById('map-search')?.addEventListener('input', () => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(refreshMapPoints, 220);
  });
  document.getElementById('map-bairro')?.addEventListener('change', refreshMapPoints);
  document.getElementById('toggle-restricted')?.addEventListener('change', refreshMapPoints);

  document.querySelectorAll('.type-pill').forEach((pill) => {
    pill.addEventListener('click', () => {
      activeTypeFilter = pill.dataset.typeFilter || '';
      document.querySelectorAll('.type-pill').forEach((el) => {
        const active = (el.dataset.typeFilter || '') === activeTypeFilter;
        el.classList.toggle('bg-civic-700', active);
        el.classList.toggle('text-white', active);
        el.classList.toggle('bg-slate-100', !active);
        el.classList.toggle('text-slate-700', !active);
      });
      refreshMapPoints();
    });
  });

  document.getElementById('toggle-list-btn')?.addEventListener('click', () => {
    document.getElementById('map-list-panel')?.classList.toggle('hidden');
  });

  document.getElementById('close-drawer-btn')?.addEventListener('click', closeDrawer);

  // Botão "Perto de mim" (Geolocation API)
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

        refreshMapPoints().then(() => {
          if (currentPoints.length > 0) {
            const nearest = currentPoints[0];
            mapInstance.flyTo([nearest.latitude, nearest.longitude], 14, { duration: 0.8 });
            openDrawer(nearest);
            showToast(`Ponto mais próximo: ${nearest.local_padronizado}`);
          }
        });
      },
      () => {
        showToast('Não foi possível obter sua localização. Use o filtro por bairro.');
      },
      { timeout: 8000 }
    );
  });

  window.addEventListener('simirs:map-visible', () => {
    setTimeout(() => mapInstance?.invalidateSize(), 100);
  });

  await refreshMapPoints();
}
