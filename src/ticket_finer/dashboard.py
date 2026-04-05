from __future__ import annotations

from collections import defaultdict
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import time
from typing import Any
from urllib.parse import urlparse

from ticket_finer.config import RouteConfig, load_routes, load_settings
from ticket_finer.database import Database
from ticket_finer.monitor import PriceMonitor
from ticket_finer.scraper_client import ScrapingClient


SUPPORTED_SEARCH_SITES = [
    {"id": "google_flights", "label": "Google Flights"},
    {"id": "skyscanner", "label": "Skyscanner"},
    {"id": "kayak", "label": "Kayak"},
    {"id": "decolar", "label": "Decolar"},
    {"id": "viajanet", "label": "Viajanet"},
]


def site_label(site_id: str) -> str:
    for site in SUPPORTED_SEARCH_SITES:
        if site["id"] == site_id:
            return str(site["label"])
    return site_id.replace("_", " ") if site_id else "-"


def infer_source_site(row: dict[str, Any]) -> str:
    source_site = str(row.get("source_site", "") or "").strip()
    if source_site:
        return site_label(source_site)

    booking_url = str(row.get("booking_url", "") or "").lower()
    if "google.com/travel/flights" in booking_url:
        return "google flights"
    if "skyscanner" in booking_url:
        return "skyscanner"
    if "kayak" in booking_url:
        return "kayak"
    if "decolar" in booking_url:
        return "decolar"
    if "viajanet" in booking_url:
        return "viajanet"
    return "-"


DASHBOARD_HTML = """<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Ticket Finer</title>
  <style>
    :root {
      --bg: #f3efe6;
      --panel: #fffaf1;
      --ink: #1f2933;
      --muted: #6b7280;
      --line: #e5dccb;
      --accent: #0f766e;
      --accent-soft: #d9f3ef;
      --danger: #b91c1c;
      --shadow: 0 14px 40px rgba(31, 41, 51, 0.08);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "Segoe UI", sans-serif;
      color: var(--ink);
      background:
        radial-gradient(circle at top left, rgba(15,118,110,0.10), transparent 28%),
        radial-gradient(circle at top right, rgba(180,83,9,0.10), transparent 24%),
        var(--bg);
    }
    .wrap {
      width: min(1180px, calc(100% - 32px));
      margin: 32px auto 56px;
    }
    .hero {
      display: grid;
      gap: 12px;
      margin-bottom: 24px;
    }
    .hero h1 {
      margin: 0;
      font-size: clamp(2rem, 5vw, 3.5rem);
      line-height: 0.98;
      letter-spacing: -0.04em;
    }
    .hero p {
      margin: 0;
      color: var(--muted);
      max-width: 760px;
    }
    .meta {
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      color: var(--muted);
      font-size: 0.95rem;
    }
    .actions {
      display: flex;
      gap: 12px;
      margin: 8px 0 20px;
      flex-wrap: wrap;
    }
    .btn {
      border: 0;
      border-radius: 999px;
      padding: 12px 16px;
      background: var(--accent);
      color: #fff;
      font: inherit;
      font-weight: 700;
      cursor: pointer;
      box-shadow: var(--shadow);
    }
    .btn[disabled] {
      cursor: wait;
      opacity: 0.65;
    }
    .subtle {
      color: var(--muted);
      font-size: 0.9rem;
      align-self: center;
    }
    .stats, .routes {
      display: grid;
      gap: 16px;
    }
    .search-panel {
      display: grid;
      gap: 16px;
      margin-bottom: 24px;
      padding: 18px;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 22px;
      box-shadow: var(--shadow);
    }
    .search-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 12px;
    }
    .field {
      display: grid;
      gap: 6px;
    }
    .field label {
      font-size: 0.85rem;
      color: var(--muted);
    }
    .field input, .field select {
      width: 100%;
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 10px 12px;
      font: inherit;
      background: #fff;
    }
    .site-choices {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
    }
    .site-option {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 8px 12px;
      border: 1px solid var(--line);
      border-radius: 999px;
      background: rgba(255,255,255,0.75);
    }
    .search-results {
      display: grid;
      gap: 12px;
    }
    .pager {
      display: flex;
      gap: 10px;
      align-items: center;
      flex-wrap: wrap;
      margin-top: 10px;
    }
    .pager button {
      border: 1px solid var(--line);
      background: #fff;
      border-radius: 10px;
      padding: 8px 12px;
      cursor: pointer;
    }
    .pager button[disabled] {
      opacity: 0.5;
      cursor: default;
    }
    .search-result-card {
      background: rgba(255,255,255,0.65);
      border: 1px solid var(--line);
      border-radius: 18px;
      padding: 14px;
    }
    .status-badge {
      display: inline-flex;
      align-items: center;
      border-radius: 999px;
      padding: 5px 10px;
      font-size: 0.78rem;
      font-weight: 700;
      letter-spacing: 0.04em;
      text-transform: uppercase;
    }
    .status-ok {
      background: #d9f3ef;
      color: #0f766e;
    }
    .status-empty {
      background: #fef3c7;
      color: #92400e;
    }
    .status-error {
      background: #fee2e2;
      color: #b91c1c;
    }
    .status-meta {
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
      align-items: center;
      margin: 8px 0 12px;
      color: var(--muted);
      font-size: 0.9rem;
    }
    .log-panel {
      margin-top: 24px;
      background: #15202b;
      color: #d7e2ee;
      border-radius: 22px;
      padding: 18px;
      box-shadow: var(--shadow);
    }
    .log-panel h3 {
      margin: 0 0 12px;
      font-size: 1rem;
      letter-spacing: 0.02em;
    }
    .log-list {
      margin: 0;
      padding: 0;
      list-style: none;
      display: grid;
      gap: 8px;
      max-height: 280px;
      overflow: auto;
      font-family: "Consolas", "Menlo", monospace;
      font-size: 0.88rem;
      line-height: 1.4;
    }
    .log-list li {
      white-space: pre-wrap;
      border-bottom: 1px solid rgba(215, 226, 238, 0.08);
      padding-bottom: 8px;
    }
    .stats {
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      margin-bottom: 24px;
    }
    .card, .route-card {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 22px;
      box-shadow: var(--shadow);
    }
    .card {
      padding: 18px 20px;
    }
    .card .label {
      color: var(--muted);
      font-size: 0.85rem;
      margin-bottom: 6px;
    }
    .card .value {
      font-size: 1.8rem;
      font-weight: 700;
      letter-spacing: -0.04em;
    }
    .routes {
      grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
    }
    .route-card {
      padding: 18px;
      display: grid;
      gap: 14px;
    }
    .route-top {
      display: flex;
      align-items: start;
      justify-content: space-between;
      gap: 16px;
    }
    .route-title {
      margin: 0;
      font-size: 1.2rem;
    }
    .pill {
      display: inline-flex;
      align-items: center;
      border-radius: 999px;
      padding: 6px 10px;
      background: var(--accent-soft);
      color: var(--accent);
      font-size: 0.8rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
    }
    .route-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
    }
    .mini {
      border: 1px solid var(--line);
      border-radius: 16px;
      padding: 12px;
      background: rgba(255,255,255,0.55);
    }
    .mini .label {
      color: var(--muted);
      font-size: 0.8rem;
      margin-bottom: 4px;
    }
    .mini .value {
      font-weight: 700;
      font-size: 1rem;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.92rem;
    }
    th, td {
      text-align: left;
      padding: 8px 0;
      border-bottom: 1px solid var(--line);
    }
    th {
      color: var(--muted);
      font-size: 0.78rem;
      text-transform: uppercase;
      letter-spacing: 0.06em;
    }
    td:last-child, th:last-child {
      text-align: right;
    }
    .empty {
      color: var(--muted);
      padding: 28px;
      text-align: center;
      border: 1px dashed var(--line);
      border-radius: 20px;
      background: rgba(255,255,255,0.55);
    }
    .danger { color: var(--danger); }
    @media (max-width: 720px) {
      .route-grid { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="wrap">
    <section class="hero">
      <h1>Ticket Finer</h1>
      <p>Painel local para acompanhar as menores tarifas capturadas pelo monitor e ver a evolucao das rotas em tempo quase real.</p>
      <div class="meta">
        <span id="last-refresh">Atualizando...</span>
        <span id="collector-status"></span>
        <span id="source-path"></span>
      </div>
    </section>
    <section class="actions">
      <button class="btn" id="trigger-collect">Buscar Agora</button>
      <span class="subtle" id="trigger-status"></span>
    </section>
    <section class="search-panel">
      <div>
        <h3 style="margin:0 0 6px;">Busca Avulsa Multi-Site</h3>
        <div class="subtle">Escolha origem, destino, datas, passageiros e em quais sites suportados buscar.</div>
      </div>
      <form id="search-form">
        <div class="search-grid">
          <div class="field">
            <label for="search-origin">Origem</label>
            <input id="search-origin" name="origin" placeholder="GRU" required>
          </div>
          <div class="field">
            <label for="search-destination">Destino</label>
            <input id="search-destination" name="destination" placeholder="MIA" required>
          </div>
          <div class="field">
            <label for="search-departure">Data de ida</label>
            <input id="search-departure" name="departure_date" type="date" required>
          </div>
          <div class="field">
            <label for="search-return">Data de volta</label>
            <input id="search-return" name="return_date" type="date">
          </div>
          <div class="field">
            <label for="search-adults">Passageiros</label>
            <input id="search-adults" name="adults" type="number" min="1" value="1" required>
          </div>
          <div class="field">
            <label for="search-currency">Moeda</label>
            <select id="search-currency" name="currency_code">
              <option value="BRL">BRL</option>
              <option value="USD">USD</option>
              <option value="EUR">EUR</option>
            </select>
          </div>
        </div>
        <div class="field">
          <label>Sites para buscar</label>
          <div class="site-choices" id="search-sites"></div>
        </div>
        <div class="actions" style="margin:0;">
          <button class="btn" id="search-submit" type="submit">Buscar Nos Sites Selecionados</button>
          <span class="subtle" id="search-status"></span>
        </div>
      </form>
      <div class="search-results" id="search-results"></div>
      <div class="pager" id="search-pager"></div>
    </section>
    <section class="stats" id="stats"></section>
    <section class="routes" id="routes"></section>
    <div class="pager" id="routes-pager"></div>
    <section class="log-panel">
      <h3>Log Das Buscas</h3>
      <ul class="log-list" id="log-list"></ul>
    </section>
  </div>
  <script>
    const fmtPrice = (value, currency) => new Intl.NumberFormat('pt-BR', { style: 'currency', currency: currency || 'BRL' }).format(Number(value || 0));
    const fmtDateTime = (value) => value ? new Date(value).toLocaleString('pt-BR') : '-';
    let routesPage = 1;
    let searchPage = 1;
    const routesPageSize = 6;
    const searchPageSize = 4;

    function statCard(label, value) {
      return `<article class="card"><div class="label">${label}</div><div class="value">${value}</div></article>`;
    }

    function renderStats(data) {
      const stats = document.getElementById('stats');
      const best = data.global_best ? fmtPrice(data.global_best.price_total, data.global_best.currency) : '-';
      stats.innerHTML = [
        statCard('Rotas monitoradas', data.route_count),
        statCard('Observacoes salvas', data.observation_count),
        statCard('Melhor preco geral', best),
        statCard('Ultima leitura', data.last_capture_at ? fmtDateTime(data.last_capture_at) : '-'),
      ].join('');
    }

    function renderSiteOptions(data) {
      const container = document.getElementById('search-sites');
      if (container.dataset.ready === 'true') return;
      const sites = data.supported_sites || [];
      const options = [
        `<label class="site-option"><input type="checkbox" id="site-all" checked> Todos suportados</label>`
      ].concat(sites.map((site) => `
        <label class="site-option">
          <input type="checkbox" name="sites" value="${site.id}" checked>
          ${site.label}
        </label>
      `));
      container.innerHTML = options.join('');
      container.dataset.ready = 'true';
      const allBox = document.getElementById('site-all');
      allBox.addEventListener('change', () => {
        container.querySelectorAll('input[name="sites"]').forEach((el) => {
          el.checked = allBox.checked;
        });
      });
      container.querySelectorAll('input[name="sites"]').forEach((el) => {
        el.addEventListener('change', () => {
          const allChecked = Array.from(container.querySelectorAll('input[name="sites"]')).every((item) => item.checked);
          allBox.checked = allChecked;
        });
      });
    }

    function renderRoute(route) {
      const historyRows = route.recent_prices.map((item) => `
        <tr>
          <td>${fmtDateTime(item.captured_at)}</td>
          <td>${fmtPrice(item.price_total, item.currency)}</td>
          <td>${item.source_site || '-'}</td>
          <td>${item.booking_url ? `<a href="${item.booking_url}" target="_blank" rel="noreferrer">Abrir</a>` : '-'}</td>
        </tr>
      `).join('');

      return `
        <article class="route-card">
          <div class="route-top">
            <div>
              <h2 class="route-title">${route.origin} → ${route.destination}</h2>
              <div>${route.departure_date}${route.return_date ? ` / ${route.return_date}` : ''}</div>
            </div>
            <div class="pill">${route.provider || 'scraping'}</div>
          </div>
          <div class="route-grid">
            <div class="mini">
              <div class="label">Menor historico</div>
              <div class="value">${fmtPrice(route.best_price, route.currency)}</div>
            </div>
            <div class="mini">
              <div class="label">Ultimo preco observado</div>
              <div class="value">${fmtPrice(route.latest_observed_price, route.currency)}</div>
            </div>
            <div class="mini">
              <div class="label">Ultima captura</div>
              <div class="value">${fmtDateTime(route.last_capture_at)}</div>
            </div>
            <div class="mini">
              <div class="label">Companhias</div>
              <div class="value">${route.carrier_codes || '-'}</div>
            </div>
            <div class="mini">
              <div class="label">Site</div>
              <div class="value">${route.source_site || '-'}</div>
            </div>
          </div>
          <div>
            <table>
              <thead>
                <tr><th>Capturado em</th><th>Preco</th><th>Site</th><th>Link</th></tr>
              </thead>
              <tbody>${historyRows || '<tr><td colspan="4">Sem historico.</td></tr>'}</tbody>
            </table>
          </div>
        </article>
      `;
    }

    function renderRoutes(data) {
      const routes = document.getElementById('routes');
      if (!data.routes.length) {
        routes.innerHTML = '<div class="empty">Nenhum dado encontrado ainda. Rode o monitor para popular o painel.</div>';
        document.getElementById('routes-pager').innerHTML = '';
        return;
      }
      const totalPages = Math.max(1, Math.ceil(data.routes.length / routesPageSize));
      routesPage = Math.min(routesPage, totalPages);
      const start = (routesPage - 1) * routesPageSize;
      const items = data.routes.slice(start, start + routesPageSize);
      routes.innerHTML = items.map(renderRoute).join('');
      renderPager('routes-pager', routesPage, totalPages, (page) => { routesPage = page; renderRoutes(data); });
    }

    function renderLogs(data) {
      const logList = document.getElementById('log-list');
      const lines = (data.collector && data.collector.logs) ? data.collector.logs : [];
      if (!lines.length) {
        logList.innerHTML = '<li>Aguardando a primeira coleta...</li>';
        return;
      }
      logList.innerHTML = lines.map((line) => `<li>${line}</li>`).join('');
    }

    function renderSearchResults(data) {
      const container = document.getElementById('search-results');
      const pager = document.getElementById('search-pager');
      const search = data.search || { results: [] };
      const results = search.results || [];
      if (!results.length) {
        container.innerHTML = '<div class="empty">Nenhuma busca avulsa executada ainda.</div>';
        pager.innerHTML = '';
        return;
      }
      const totalPages = Math.max(1, Math.ceil(results.length / searchPageSize));
      searchPage = Math.min(searchPage, totalPages);
      const start = (searchPage - 1) * searchPageSize;
      const pagedResults = results.slice(start, start + searchPageSize);
      container.innerHTML = pagedResults.map((result) => {
        const badgeClass = result.status_kind === 'ok'
          ? 'status-ok'
          : (result.status_kind === 'empty' ? 'status-empty' : 'status-error');
        const offers = (result.offers || []).map((offer) => `
          <tr>
            <td>${fmtPrice(offer.price_total, offer.currency)}</td>
            <td>${offer.carrier_codes || '-'}</td>
            <td>${offer.stops}</td>
            <td>${offer.booking_url ? `<a href="${offer.booking_url}" target="_blank" rel="noreferrer">Abrir</a>` : '-'}</td>
          </tr>
        `).join('');
        return `
          <article class="search-result-card">
            <div class="route-top">
              <strong>${result.site}</strong>
              <span class="status-badge ${badgeClass}">${result.status}</span>
            </div>
            <div class="status-meta">
              <span>${result.offer_count || 0} ofertas</span>
              ${result.error ? `<span>Erro: ${result.error}</span>` : ''}
            </div>
            <div style="margin:8px 0 12px;font-size:1.1rem;font-weight:700;">
              ${result.best_price != null ? fmtPrice(result.best_price, result.currency) : '-'}
            </div>
            <table>
              <thead>
                <tr><th>Preco</th><th>Companhias</th><th>Escalas</th><th>Link</th></tr>
              </thead>
              <tbody>${offers || '<tr><td colspan="4">Sem ofertas.</td></tr>'}</tbody>
            </table>
          </article>
        `;
      }).join('');
      renderPager('search-pager', searchPage, totalPages, (page) => { searchPage = page; renderSearchResults(data); });
    }

    function renderPager(containerId, page, totalPages, onChange) {
      const container = document.getElementById(containerId);
      if (totalPages <= 1) {
        container.innerHTML = '';
        return;
      }
      container.innerHTML = `
        <button ${page <= 1 ? 'disabled' : ''} data-page="${page - 1}">Anterior</button>
        <span>Pagina ${page} de ${totalPages}</span>
        <button ${page >= totalPages ? 'disabled' : ''} data-page="${page + 1}">Proxima</button>
      `;
      container.querySelectorAll('button[data-page]').forEach((button) => {
        button.addEventListener('click', () => onChange(Number(button.dataset.page)));
      });
    }

    async function refresh() {
      try {
        const response = await fetch('/api/dashboard-data', { cache: 'no-store' });
        const data = await response.json();
        if (data.search && !data.search.running) {
          searchPage = 1;
        }
        renderSiteOptions(data);
        renderStats(data);
        renderRoutes(data);
        renderLogs(data);
        renderSearchResults(data);
        document.getElementById('last-refresh').textContent = `Atualizado em ${new Date().toLocaleTimeString('pt-BR')}`;
        if (data.collector) {
          const status = data.collector.enabled
            ? `Coleta automatica: a cada ${data.collector.poll_interval_seconds}s | ultima execucao: ${data.collector.last_run_at ? fmtDateTime(data.collector.last_run_at) : '-'}${data.collector.running ? ' | buscando agora' : ''}${data.collector.last_error ? ' | erro: ' + data.collector.last_error : ''}`
            : 'Coleta automatica desativada';
          document.getElementById('collector-status').textContent = status;
          document.getElementById('trigger-collect').disabled = Boolean(data.collector.running);
        }
        document.getElementById('source-path').textContent = data.source_path ? `Fonte: ${data.source_path}` : '';
        const searchStatus = data.search && data.search.running
          ? 'Busca avulsa em andamento...'
          : (data.search && data.search.last_error ? `Erro na busca avulsa: ${data.search.last_error}` : '');
        document.getElementById('search-status').textContent = searchStatus;
        document.getElementById('search-submit').disabled = Boolean(data.search && data.search.running);
      } catch (error) {
        document.getElementById('routes').innerHTML = `<div class="empty danger">Falha ao carregar dados: ${error.message}</div>`;
      }
    }

    async function triggerCollect() {
      const button = document.getElementById('trigger-collect');
      const status = document.getElementById('trigger-status');
      button.disabled = true;
      status.textContent = 'Disparando coleta...';
      try {
        const response = await fetch('/api/collect-now', { method: 'POST' });
        const data = await response.json();
        status.textContent = data.message || 'Coleta disparada.';
        await refresh();
      } catch (error) {
        status.textContent = `Falha ao disparar coleta: ${error.message}`;
      } finally {
        button.disabled = false;
      }
    }

    async function submitSearch(event) {
      event.preventDefault();
      const button = document.getElementById('search-submit');
      const status = document.getElementById('search-status');
      const selectedSites = Array.from(document.querySelectorAll('input[name="sites"]:checked')).map((el) => el.value);
      const payload = {
        origin: document.getElementById('search-origin').value,
        destination: document.getElementById('search-destination').value,
        departure_date: document.getElementById('search-departure').value,
        return_date: document.getElementById('search-return').value,
        adults: document.getElementById('search-adults').value,
        currency_code: document.getElementById('search-currency').value,
        sites: selectedSites,
      };

      button.disabled = true;
      status.textContent = 'Disparando busca avulsa...';
      try {
        const response = await fetch('/api/search', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const data = await response.json();
        status.textContent = data.message || 'Busca iniciada.';
        await refresh();
      } catch (error) {
        status.textContent = `Falha ao iniciar busca: ${error.message}`;
      }
    }

    refresh();
    setInterval(refresh, 15000);
    document.getElementById('trigger-collect').addEventListener('click', triggerCollect);
    document.getElementById('search-form').addEventListener('submit', submitSearch);
  </script>
</body>
</html>
"""


class DashboardService:
    def __init__(
        self,
        database_url: str,
        collector: "BackgroundCollector | None" = None,
        search_manager: "SearchManager | None" = None,
    ) -> None:
        self.database_url = database_url
        self.collector = collector
        self.search_manager = search_manager

    def build_payload(self) -> dict[str, Any]:
        database = Database(self.database_url)
        try:
            rows = database.list_offers()
        finally:
            database.close()

        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            key = "|".join(
                [
                    str(row.get("origin", "")),
                    str(row.get("destination", "")),
                    str(row.get("departure_date", "")),
                    str(row.get("return_date", "")),
                ]
            )
            grouped[key].append(row)

        routes: list[dict[str, Any]] = []
        for key_rows in grouped.values():
            ordered_rows = sorted(key_rows, key=lambda row: str(row.get("captured_at", "")), reverse=True)
            latest_capture_at = str(ordered_rows[0].get("captured_at", "")) if ordered_rows else ""
            best_row = min(ordered_rows, key=lambda row: float(row.get("price_total", 0)))

            routes.append(
                {
                    "provider": ordered_rows[0].get("provider", ""),
                    "origin": ordered_rows[0].get("origin", ""),
                    "destination": ordered_rows[0].get("destination", ""),
                    "departure_date": ordered_rows[0].get("departure_date", ""),
                    "return_date": ordered_rows[0].get("return_date"),
                    "source_site": infer_source_site(ordered_rows[0]),
                    "currency": ordered_rows[0].get("currency", "BRL"),
                    "carrier_codes": ordered_rows[0].get("carrier_codes", ""),
                    "last_capture_at": latest_capture_at,
                    "best_price": float(best_row.get("price_total", 0)),
                    "latest_observed_price": float(ordered_rows[0].get("price_total", 0)),
                    "recent_prices": [
                        {
                            "captured_at": row.get("captured_at"),
                            "price_total": float(row.get("price_total", 0)),
                            "currency": row.get("currency", "BRL"),
                            "source_site": infer_source_site(row),
                            "booking_url": row.get("booking_url"),
                        }
                        for row in ordered_rows[:8]
                    ],
                }
            )

        routes.sort(key=lambda route: (route["best_price"], route["origin"], route["destination"]))

        global_best = None
        if rows:
            best_row = min(rows, key=lambda row: float(row.get("price_total", 0)))
            global_best = {
                "price_total": float(best_row.get("price_total", 0)),
                "currency": best_row.get("currency", "BRL"),
            }

        return {
            "source_path": self._resolve_source_path(),
            "supported_sites": SUPPORTED_SEARCH_SITES,
            "route_count": len(routes),
            "observation_count": len(rows),
            "last_capture_at": rows[0].get("captured_at") if rows else None,
            "global_best": global_best,
            "collector": self.collector.snapshot() if self.collector else {"enabled": False},
            "search": self.search_manager.snapshot() if self.search_manager else {"running": False, "results": []},
            "routes": routes,
        }

    def _resolve_source_path(self) -> str:
        if self.database_url.startswith("json:///"):
            return self.database_url[len("json:///"):]
        if self.database_url.startswith("sqlite:///"):
            return self.database_url[len("sqlite:///"):]
        return self.database_url


class BackgroundCollector:
    def __init__(self, routes_file: str, poll_interval_seconds: int) -> None:
        self.routes_file = routes_file
        self.poll_interval_seconds = poll_interval_seconds
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._manual_thread: threading.Thread | None = None
        self.last_run_at: str | None = None
        self.last_error: str | None = None
        self.last_summary: list[str] = []
        self.logs: list[str] = []
        self.running = False

    def start(self) -> None:
        if self.poll_interval_seconds <= 0:
            return
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        if self._manual_thread is not None:
            self._manual_thread.join(timeout=5)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": self.poll_interval_seconds > 0,
                "poll_interval_seconds": self.poll_interval_seconds,
                "last_run_at": self.last_run_at,
                "last_error": self.last_error,
                "last_summary": list(self.last_summary),
                "logs": list(self.logs),
                "running": self.running,
            }

    def trigger_now(self) -> tuple[bool, str]:
        with self._lock:
            if self.running:
                return False, "Ja existe uma coleta em andamento."
            self.running = True

        self._manual_thread = threading.Thread(target=self._run_once, daemon=True)
        self._manual_thread.start()
        return True, "Coleta manual iniciada."

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                if self.running:
                    should_wait = True
                else:
                    self.running = True
                    should_wait = False
            if not should_wait:
                self._run_once()
            if self._stop_event.wait(self.poll_interval_seconds):
                break

    def _run_once(self) -> None:
        self._append_log("Iniciando coleta...")
        settings = load_settings()
        routes = load_routes(self.routes_file)
        monitor = PriceMonitor(settings)
        summary: list[str] = []
        error_message = None

        try:
            for route in routes:
                self._append_log(
                    f"Consultando {route.origin}->{route.destination} {route.departure_date}/{route.return_date or '-'}"
                )
                result = monitor.check_route(route)
                if result.cheapest_offer is None:
                    self._append_log(
                        f"Sem ofertas para {route.origin}->{route.destination} {route.departure_date}"
                    )
                    summary.append(
                        f"SEM OFERTAS {route.origin}->{route.destination} {route.departure_date}"
                    )
                    continue

                offer = result.cheapest_offer
                status = "NOVO MENOR PRECO" if result.is_new_lowest else "preco observado"
                self._append_log(
                    f"{status}: {offer.origin}->{offer.destination} {offer.price_total:.2f} {offer.currency}"
                )
                summary.append(
                    f"{status} {offer.origin}->{offer.destination} {offer.price_total:.2f} {offer.currency}"
                )
        except Exception as exc:
            error_message = str(exc)
            self._append_log(f"Erro na coleta: {error_message}")
        finally:
            monitor.close()

        with self._lock:
            self.last_run_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            self.last_error = error_message
            self.last_summary = summary
            self.running = False
        self._append_log("Coleta finalizada.")

    def _append_log(self, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        with self._lock:
            self.logs.append(f"[{timestamp}] {message}")
            self.logs = self.logs[-80:]


class SearchManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.running = False
        self.last_error: str | None = None
        self.last_run_at: str | None = None
        self.logs: list[str] = []
        self.results: list[dict[str, Any]] = []
        self.last_query: dict[str, Any] | None = None

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self.running,
                "last_error": self.last_error,
                "last_run_at": self.last_run_at,
                "logs": list(self.logs),
                "results": list(self.results),
                "last_query": dict(self.last_query) if self.last_query else None,
            }

    def trigger(self, payload: dict[str, Any]) -> tuple[bool, str]:
        with self._lock:
            if self.running:
                return False, "Ja existe uma busca avulsa em andamento."
            self.running = True
            self.last_error = None
            self.results = []
            self.last_query = dict(payload)

        self._thread = threading.Thread(target=self._run_search, args=(payload,), daemon=True)
        self._thread.start()
        return True, "Busca avulsa iniciada."

    def _run_search(self, payload: dict[str, Any]) -> None:
        self._append_log("Iniciando busca avulsa...")
        results: list[dict[str, Any]] = []
        error_message = None

        try:
            settings = load_settings()
            client = ScrapingClient(settings)
            routes = self._build_routes(payload)

            for route in routes:
                self._append_log(
                    f"Buscando em {site_label(route.site)}: {route.origin}->{route.destination} {route.departure_date}/{route.return_date or '-'}"
                )
                try:
                    offers = client.search_offers(route)
                    if not offers:
                        self._append_log(f"Sem ofertas em {site_label(route.site)}")
                        results.append(
                            {
                                "site": site_label(route.site),
                                "site_id": route.site,
                                "status": "Sem ofertas",
                                "status_kind": "empty",
                                "currency": route.currency_code,
                                "offer_count": 0,
                                "error": None,
                                "offers": [],
                            }
                        )
                        continue

                    cheapest = min(offers, key=lambda offer: offer.price_total)
                    self._append_log(
                        f"Melhor em {site_label(route.site)}: {cheapest.price_total:.2f} {cheapest.currency} | {len(offers)} ofertas"
                    )
                    results.append(
                        {
                            "site": site_label(route.site),
                            "site_id": route.site,
                            "status": "Funcionando",
                            "status_kind": "ok",
                            "currency": cheapest.currency,
                            "best_price": cheapest.price_total,
                            "booking_url": cheapest.booking_url,
                            "offer_count": len(offers),
                            "error": None,
                            "offers": [
                                {
                                    "price_total": offer.price_total,
                                    "currency": offer.currency,
                                    "carrier_codes": offer.carrier_codes,
                                    "stops": offer.stops,
                                    "booking_url": offer.booking_url,
                                }
                                for offer in offers[:5]
                            ],
                        }
                    )
                except Exception as site_exc:
                    site_error = str(site_exc)
                    self._append_log(f"Falha em {site_label(route.site)}: {site_error}")
                    results.append(
                        {
                            "site": site_label(route.site),
                            "site_id": route.site,
                            "status": "Falhou",
                            "status_kind": "error",
                            "currency": route.currency_code,
                            "offer_count": 0,
                            "error": site_error,
                            "offers": [],
                        }
                    )
        except Exception as exc:
            error_message = str(exc)
            self._append_log(f"Erro na busca avulsa: {error_message}")

        with self._lock:
            self.results = results
            self.last_error = error_message
            self.last_run_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            self.running = False

        self._append_log("Busca avulsa finalizada.")

    def _build_routes(self, payload: dict[str, Any]) -> list[RouteConfig]:
        origin = str(payload.get("origin", "")).strip().upper()
        destination = str(payload.get("destination", "")).strip().upper()
        departure_date = str(payload.get("departure_date", "")).strip()
        return_date = str(payload.get("return_date", "")).strip() or None
        adults = max(1, int(payload.get("adults", 1)))
        currency_code = str(payload.get("currency_code", "BRL")).strip().upper() or "BRL"
        sites = payload.get("sites", [])

        if not origin or not destination or not departure_date:
            raise ValueError("Origem, destino e data de ida sao obrigatorios.")

        normalized_sites = [str(site).strip().lower() for site in sites if str(site).strip()]
        supported_ids = {site["id"] for site in SUPPORTED_SEARCH_SITES}
        selected_sites = [site for site in normalized_sites if site in supported_ids]
        if not selected_sites:
            raise ValueError("Selecione pelo menos um site suportado.")

        return [
            RouteConfig(
                origin=origin,
                destination=destination,
                departure_date=departure_date,
                return_date=return_date,
                adults=adults,
                currency_code=currency_code,
                site=site,
                max_offers=5,
            )
            for site in selected_sites
        ]

    def _append_log(self, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        with self._lock:
            self.logs.append(f"[{timestamp}] {message}")
            self.logs = self.logs[-80:]


def run_dashboard_server(
    database_url: str,
    host: str,
    port: int,
    routes_file: str,
    poll_interval_seconds: int,
) -> None:
    collector = BackgroundCollector(routes_file=routes_file, poll_interval_seconds=poll_interval_seconds)
    search_manager = SearchManager()
    collector.start()
    service = DashboardService(database_url, collector=collector, search_manager=search_manager)

    class DashboardHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/":
                self._send_html(DASHBOARD_HTML)
                return

            if parsed.path == "/api/dashboard-data":
                payload = service.build_payload()
                self._send_json(payload)
                return

            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/collect-now":
                accepted, message = collector.trigger_now()
                self._send_json({"ok": accepted, "message": message}, status_code=202 if accepted else 409)
                return
            if parsed.path == "/api/search":
                payload = self._read_json_body()
                accepted, message = search_manager.trigger(payload)
                self._send_json({"ok": accepted, "message": message}, status_code=202 if accepted else 409)
                return

            self.send_response(404)
            self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_html(self, html: str) -> None:
            content = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def _send_json(self, payload: dict[str, Any], status_code: int = 200) -> None:
            content = json.dumps(payload, ensure_ascii=True).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def _read_json_body(self) -> dict[str, Any]:
            content_length = int(self.headers.get("Content-Length", "0") or "0")
            if content_length <= 0:
                return {}
            raw = self.rfile.read(content_length).decode("utf-8")
            return json.loads(raw) if raw.strip() else {}

    server = ThreadingHTTPServer((host, port), DashboardHandler)
    print(f"Dashboard disponivel em http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando dashboard...")
    finally:
        collector.stop()
        server.server_close()
