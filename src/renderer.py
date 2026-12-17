"""Renderização da newsletter: E-mail HTML inline-CSS, Portal Web (GitHub Pages) e Feed RSS 2.0."""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import format_datetime
import html
import json
from pathlib import Path
from typing import Any

from src.models import CATEGORY_LABELS, Edition, NewsItem


def _esc(text: str) -> str:
    return html.escape(text or "", quote=True)


def _format_date_br(iso_date: str) -> str:
    try:
        dt = datetime.strptime(iso_date[:10], "%Y-%m-%d")
        return dt.strftime("%d/%m/%Y")
    except Exception:
        return iso_date


def _action_links_email(item: NewsItem) -> str:
    links = [
        f'<a href="{_esc(item.url)}" style="color:#c2410c;font-weight:600;text-decoration:none;">Ler original ↗</a>'
    ]
    if item.doi:
        doi_href = item.doi if item.doi.startswith("http") else f"https://doi.org/{item.doi}"
        links.append(
            f'<a href="{_esc(doi_href)}" style="color:#0f766e;font-weight:600;text-decoration:none;">DOI</a>'
        )
    if item.pdf_url:
        links.append(
            f'<a href="{_esc(item.pdf_url)}" style="color:#1d4ed8;font-weight:600;text-decoration:none;">PDF</a>'
        )
    if item.code_url:
        links.append(
            f'<a href="{_esc(item.code_url)}" style="color:#6d28d9;font-weight:600;text-decoration:none;">Código</a>'
        )
    return " &nbsp;·&nbsp; ".join(links)


def render_email_html(edition: Edition, config: dict[str, Any]) -> str:
    """Gera HTML compatível com clientes de e-mail (Gmail, Outlook, Apple Mail)."""
    nl = config.get("newsletter", {})
    site_url = nl.get("site_url", "").rstrip("/")
    grouped = edition.items_by_category()

    highlights_html = ""
    if edition.highlights:
        cells = []
        for h in edition.highlights[:4]:
            cells.append(
                f"""
                <td style="width:25%;padding:10px;background:#fff7ed;border:1px solid #fed7aa;border-radius:8px;vertical-align:top;">
                  <div style="font-size:11px;color:#9a3412;text-transform:uppercase;letter-spacing:0.4px;font-weight:700;">{_esc(h.get('label',''))}</div>
                  <div style="font-size:18px;font-weight:800;color:#7c2d12;margin:4px 0 2px;">{_esc(h.get('value',''))}</div>
                  <div style="font-size:11px;color:#57534e;line-height:1.35;">{_esc(h.get('detail',''))}</div>
                </td>
                """
            )
        highlights_html = (
            '<table role="presentation" width="100%" cellspacing="6" cellpadding="0" style="margin:14px 0 6px;">'
            f"<tr>{''.join(cells)}</tr></table>"
        )

    sections_html = []
    email_limit = int(nl.get("items_per_page", 6))
    for cat_key, meta in CATEGORY_LABELS.items():
        cat_items = grouped.get(cat_key, [])
        if not cat_items:
            continue
        sorted_cat = sorted(cat_items, key=lambda x: (x.score, x.published_at), reverse=True)
        visible_items = sorted_cat[:email_limit]
        overflow_count = max(0, len(sorted_cat) - len(visible_items))
        cards = []
        for idx, item in enumerate(visible_items, start=1):
            authors_line = (
                f'<div style="font-size:12px;color:#57534e;margin:2px 0 6px;">{_esc(item.authors)}</div>'
                if item.authors
                else ""
            )
            extra_badges = ""
            if item.event_date:
                extra_badges += (
                    f'<div style="font-size:12px;color:#0f766e;font-weight:700;margin:4px 0;">'
                    f'📅 Data / Prazo: {_format_date_br(item.event_date)}</div>'
                )
            if item.update_reason:
                extra_badges += (
                    f'<div style="font-size:11px;color:#9a3412;background:#fff7ed;border:1px solid #fed7aa;'
                    f'padding:4px 8px;border-radius:6px;margin:4px 0 6px;">'
                    f'🔄 <strong>Por que entrou nesta semana:</strong> {_esc(item.update_reason)}</div>'
                )
            tags_str = " ".join(
                f'<span style="display:inline-block;background:#f5f5f4;border:1px solid #e7e5e4;color:#44403c;font-size:11px;padding:2px 7px;border-radius:999px;margin-right:4px;">{_esc(t)}</span>'
                for t in item.tags[:4]
            )
            cards.append(
                f"""
                <div style="padding:14px 16px;margin-bottom:12px;border:1px solid #e7e5e4;border-radius:10px;background:#ffffff;">
                  <div style="font-size:11px;color:#78716c;margin-bottom:4px;">
                    <span style="display:inline-block;background:#fff7ed;border:1px solid #fed7aa;color:#9a3412;font-weight:700;padding:0 5px;border-radius:999px;margin-right:4px;">#{idx}</span>
                    <strong style="color:#9a3412;">{_esc(item.source)}</strong>
                    {f" · {_esc(item.publisher)}" if item.publisher and item.publisher != item.source else ""}
                    · {_format_date_br(item.published_at)}
                  </div>
                  <div style="font-size:15px;font-weight:700;line-height:1.35;margin-bottom:4px;">
                    <a href="{_esc(item.url)}" style="color:#1c1917;text-decoration:none;">{_esc(item.title)}</a>
                  </div>
                  {authors_line}
                  {extra_badges}
                  <p style="font-size:13px;line-height:1.55;color:#292524;margin:6px 0 10px;">{_esc(item.summary or item.raw_snippet)}</p>
                  <div style="font-size:12px;margin-bottom:6px;">{_action_links_email(item)}</div>
                  <div>{tags_str}</div>
                </div>
                """
            )
        overflow_note = (
            f'<div style="font-size:12px;color:#78716c;margin-top:4px;">'
            f'+ {overflow_count} publicações adicionais ranqueadas nas próximas páginas do '
            f'<a href="{_esc(site_url)}/editions/{edition.slug}.html" style="color:#c2410c;font-weight:600;text-decoration:none;">portal web ↗</a>.</div>'
            if overflow_count and site_url
            else ""
        )
        sections_html.append(
            f"""
            <div style="margin:24px 0 10px;">
              <div style="border-left:4px solid #ea580c;padding-left:10px;margin-bottom:12px;">
                <h2 style="margin:0;font-size:17px;color:#1c1917;">{_esc(meta['title'])}</h2>
                <div style="font-size:12px;color:#78716c;margin-top:2px;">{_esc(meta['subtitle'])}</div>
              </div>
              {''.join(cards)}
              {overflow_note}
            </div>
            """
        )

    web_link = (
        f'<a href="{_esc(site_url)}/editions/{edition.slug}.html" style="color:#fed7aa;">Abrir versão web ↗</a>'
        if site_url
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{_esc(nl.get('title', 'Queimadas & Fogo News'))} — Edição #{edition.number:02d}</title>
</head>
<body style="margin:0;padding:0;background:#f5f5f4;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#1c1917;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f5f5f4;padding:20px 10px;">
    <tr>
      <td align="center">
        <table role="presentation" width="680" cellspacing="0" cellpadding="0" style="max-width:680px;width:100%;background:#fafaf9;border:1px solid #e7e5e4;border-radius:14px;overflow:hidden;">
          <tr>
            <td style="background:linear-gradient(135deg,#7c2d12 0%,#c2410c 55%,#ea580c 100%);padding:24px 26px;color:#ffffff;">
              <div style="font-size:11px;letter-spacing:1px;text-transform:uppercase;color:#ffedd5;font-weight:700;">
                EDIÇÃO #{edition.number:02d} · {_format_date_br(edition.date)} · 2x POR SEMANA
              </div>
              <h1 style="margin:6px 0 4px;font-size:24px;line-height:1.2;color:#ffffff;">{_esc(nl.get('title', 'Queimadas & Fogo News'))}</h1>
              <div style="font-size:13px;color:#ffedd5;line-height:1.45;">{_esc(edition.subtitle or nl.get('subtitle', ''))}</div>
              <div style="font-size:12px;margin-top:10px;">{web_link}</div>
            </td>
          </tr>
          <tr>
            <td style="padding:20px 24px;">
              <div style="background:#ffffff;border:1px solid #fed7aa;border-radius:10px;padding:14px 16px;font-size:13px;line-height:1.55;color:#292524;">
                <strong style="color:#9a3412;">Resumo Editorial:</strong> {_esc(edition.editorial_note)}
              </div>
              {highlights_html}
              {''.join(sections_html)}
            </td>
          </tr>
          <tr>
            <td style="padding:16px 24px;background:#f5f5f4;border-top:1px solid #e7e5e4;font-size:11px;color:#78716c;line-height:1.5;">
              <strong>Fontes monitoradas:</strong> Google Scholar, OpenAlex, Crossref, Semantic Scholar, arXiv, IEEE, Elsevier, Nature Portfolio, MDPI, SciELO, IJWF, Copernicus GMD/ESSD, GitHub (WRF-SFIRE, ELMFIRE, Cell2Fire, ForeFire, TerraBrasilis), NASA FIRMS, GWIS/EFFIS, FireSat, TREES/INPE, LASA/UFRJ, CENSIPAM, IPAM e mídia BR.<br />
              Projeto pessoal automatizado de acompanhamento técnico-científico sobre fogo, geotecnologias e modelagem.
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""


def render_web_edition_html(
    edition: Edition,
    all_editions: list[dict[str, Any]],
    config: dict[str, Any],
    is_root_index: bool = False,
) -> str:
    """Gera página web interativa e responsiva (GitHub Pages) com busca e filtros por seção/editora."""
    nl = config.get("newsletter", {})
    groups = config.get("brazil_reference_groups", [])
    prefix = "" if is_root_index else "../"

    edition_json = json.dumps(edition.to_dict(), ensure_ascii=False)
    archive_links = "".join(
        f'<a class="archive-pill{" active" if e["slug"] == edition.slug else ""}" href="{prefix}editions/{e["slug"]}.html">'
        f'#{int(e["number"]):02d} · {_format_date_br(e["date"])}</a>'
        for e in all_editions[:12]
    )

    groups_cards = "".join(
        f"""
        <a href="{_esc(g.get('portal', '#'))}" target="_blank" rel="noopener" class="group-card">
          <div class="group-name">{_esc(g.get('name', ''))} ↗</div>
          <div class="group-focus">{_esc(g.get('focus', ''))}</div>
        </a>
        """
        for g in groups
    )

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{_esc(nl.get('title', 'Queimadas & Fogo News'))} — Edição #{edition.number:02d}</title>
  <link rel="alternate" type="application/rss+xml" title="{_esc(nl.get('title', 'Queimadas & Fogo News'))} RSS" href="{prefix}feed.xml" />
  <style>
    :root {{
      --bg: #0f1115;
      --surface: #171a21;
      --surface-2: #1f242e;
      --border: #2c3342;
      --text: #f3f4f6;
      --muted: #9ca3af;
      --accent: #f97316;
      --accent-soft: rgba(249, 115, 22, 0.14);
      --teal: #2dd4bf;
      --blue: #60a5fa;
      --purple: #c084fc;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.55;
    }}
    .container {{ max-width: 1080px; margin: 0 auto; padding: 24px 18px 56px; }}
    .hero {{
      background: linear-gradient(135deg, #431407 0%, #9a3412 52%, #ea580c 100%);
      border-radius: 16px;
      padding: 26px 28px;
      border: 1px solid rgba(255,255,255,0.12);
      margin-bottom: 20px;
    }}
    .eyebrow {{ font-size: 12px; letter-spacing: 0.08em; text-transform: uppercase; color: #ffedd5; font-weight: 700; }}
    h1 {{ margin: 6px 0 6px; font-size: clamp(24px, 4vw, 32px); line-height: 1.15; }}
    .subtitle {{ color: #ffedd5; font-size: 14px; max-width: 780px; }}
    .hero-meta {{ display: flex; flex-wrap: wrap; gap: 10px; margin-top: 14px; font-size: 12px; }}
    .hero-badge {{ background: rgba(0,0,0,0.28); padding: 4px 10px; border-radius: 999px; color: #fff; text-decoration: none; }}
    .editorial {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-left: 4px solid var(--accent);
      border-radius: 12px;
      padding: 16px 18px;
      margin-bottom: 18px;
      font-size: 14px;
    }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 12px;
      margin-bottom: 20px;
    }}
    .kpi {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px 16px;
    }}
    .kpi-label {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--accent); font-weight: 700; }}
    .kpi-value {{ font-size: 22px; font-weight: 800; margin: 4px 0 2px; }}
    .kpi-detail {{ font-size: 12px; color: var(--muted); }}
    .toolbar {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 18px;
      padding: 12px 14px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
    }}
    .tabs {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .tab {{
      background: var(--surface-2);
      border: 1px solid var(--border);
      color: var(--text);
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 12px;
      cursor: pointer;
      font-weight: 600;
    }}
    .tab.active {{ background: var(--accent); border-color: var(--accent); color: #fff; }}
    .toolbar-controls {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }}
    .search-input {{
      background: var(--bg);
      border: 1px solid var(--border);
      color: var(--text);
      padding: 7px 12px;
      border-radius: 8px;
      min-width: 240px;
      font-size: 13px;
    }}
    .page-size-select {{
      background: var(--bg);
      border: 1px solid var(--border);
      color: var(--text);
      padding: 7px 10px;
      border-radius: 8px;
      font-size: 12px;
      cursor: pointer;
    }}
    .section-header {{
      margin: 26px 0 12px;
      padding-left: 12px;
      border-left: 4px solid var(--accent);
      display: flex;
      flex-wrap: wrap;
      align-items: flex-end;
      justify-content: space-between;
      gap: 8px;
    }}
    .section-header h2 {{ margin: 0; font-size: 19px; }}
    .section-header p {{ margin: 2px 0 0; font-size: 13px; color: var(--muted); }}
    .section-count {{
      font-size: 12px;
      color: var(--muted);
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 3px 10px;
      white-space: nowrap;
    }}
    .cards {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(310px, 1fr)); gap: 14px; }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
    }}
    .card-meta {{ font-size: 12px; color: var(--muted); margin-bottom: 6px; display: flex; flex-wrap: wrap; align-items: center; gap: 5px; }}
    .card-meta strong {{ color: #fdba74; }}
    .rank-pill {{
      display: inline-flex;
      align-items: center;
      font-size: 11px;
      font-weight: 700;
      padding: 1px 7px;
      border-radius: 999px;
      background: var(--surface-2);
      border: 1px solid var(--border);
      color: #cbd5e1;
    }}
    .rank-pill.top {{
      background: var(--accent-soft);
      border-color: rgba(249, 115, 22, 0.45);
      color: #fdba74;
    }}
    .pagination {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-top: 14px;
      padding: 10px 14px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
    }}
    .pagination-info {{ font-size: 12px; color: var(--muted); }}
    .pagination-buttons {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }}
    .page-btn {{
      background: var(--surface-2);
      border: 1px solid var(--border);
      color: var(--text);
      padding: 5px 10px;
      border-radius: 8px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
    }}
    .page-btn:hover:not(:disabled) {{ border-color: var(--accent); color: #fdba74; }}
    .page-btn.active {{ background: var(--accent); border-color: var(--accent); color: #fff; }}
    .page-btn:disabled {{ opacity: 0.4; cursor: not-allowed; }}
    .card-title {{ font-size: 15px; font-weight: 700; margin: 0 0 6px; line-height: 1.35; }}
    .card-title a {{ color: var(--text); text-decoration: none; }}
    .card-title a:hover {{ color: var(--accent); text-decoration: underline; }}
    .card-authors {{ font-size: 12px; color: var(--muted); margin-bottom: 8px; }}
    .card-summary {{ font-size: 13px; color: #d1d5db; margin: 0 0 12px; }}
    .card-links {{ display: flex; flex-wrap: wrap; gap: 10px; font-size: 12px; margin-bottom: 10px; }}
    .card-links a {{ font-weight: 600; text-decoration: none; }}
    .lnk-orig {{ color: var(--accent); }}
    .lnk-doi {{ color: var(--teal); }}
    .lnk-pdf {{ color: var(--blue); }}
    .lnk-code {{ color: var(--purple); }}
    .tags {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .tag {{
      background: var(--surface-2);
      border: 1px solid var(--border);
      color: #cbd5e1;
      font-size: 11px;
      padding: 2px 8px;
      border-radius: 999px;
    }}
    .groups-box {{
      margin-top: 34px;
      padding: 18px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
    }}
    .groups-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; margin-top: 12px; }}
    .group-card {{
      display: block;
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 12px;
      text-decoration: none;
      color: var(--text);
    }}
    .group-card:hover {{ border-color: var(--accent); }}
    .group-name {{ font-size: 13px; font-weight: 700; color: #fdba74; margin-bottom: 4px; }}
    .group-focus {{ font-size: 12px; color: var(--muted); }}
    .archive {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; align-items: center; }}
    .archive-pill {{
      font-size: 12px;
      padding: 4px 10px;
      border-radius: 999px;
      background: var(--surface-2);
      border: 1px solid var(--border);
      color: var(--text);
      text-decoration: none;
    }}
    .archive-pill.active {{ border-color: var(--accent); color: #fdba74; }}
    footer {{ margin-top: 32px; font-size: 12px; color: var(--muted); text-align: center; }}
  </style>
</head>
<body>
  <div class="container">
    <header class="hero">
      <div class="eyebrow">EDIÇÃO #{edition.number:02d} · {_format_date_br(edition.date)} · {_esc(nl.get('schedule', '2x por semana'))}</div>
      <h1>{_esc(nl.get('title', 'Queimadas & Fogo News'))}</h1>
      <div class="subtitle">{_esc(edition.subtitle or nl.get('subtitle', ''))}</div>
      <div class="hero-meta">
        <span class="hero-badge">🎯 {_esc(nl.get('audience', 'Projeto pessoal — Fogo & Geotecnologias'))}</span>
        <span class="hero-badge">📚 {len(edition.items)} itens curados</span>
        <a class="hero-badge" href="{prefix}feed.xml">📡 Feed RSS</a>
        <a class="hero-badge" href="{prefix}editions/{edition.slug}-email.html">✉️ Versão E-mail</a>
      </div>
    </header>

    <div class="editorial">
      <strong>Nota Editorial:</strong> {_esc(edition.editorial_note)}
    </div>

    <section id="kpis" class="kpi-grid"></section>

    <div class="toolbar">
      <div class="tabs" id="categoryTabs"></div>
      <div class="toolbar-controls">
        <input id="searchBox" class="search-input" type="search" placeholder="Filtrar por IEEE, Elsevier, cicatrizes de fogo, VIIRS, IA..." />
        <select id="pageSizeSelect" class="page-size-select" aria-label="Itens por página">
          <option value="6">6 / página</option>
          <option value="9">9 / página</option>
          <option value="12">12 / página</option>
          <option value="999">Todos</option>
        </select>
      </div>
    </div>

    <main id="content"></main>

    <section class="groups-box">
      <h3 style="margin:0 0 4px;font-size:16px;">🇧🇷 Radares & Grupos Brasileiros Monitorados</h3>
      <div style="font-size:12px;color:var(--muted);">Acesso rápido aos portais de referência em monitoramento e pesquisa do fogo no Brasil</div>
      <div class="groups-grid">{groups_cards}</div>
      <div class="archive">
        <span style="font-size:12px;color:var(--muted);font-weight:600;">Arquivo de edições:</span>
        {archive_links}
      </div>
    </section>

    <footer>
      Queimadas &amp; Fogo News · Automação 2x/semana (Google Scholar, OpenAlex, Crossref, Semantic Scholar, arXiv, IEEE, Elsevier, Nature, MDPI, SciELO, IJWF, GMD, GitHub, NASA FIRMS, GWIS, FireSat, INPE/TerraBrasilis, TREES, LASA, CENSIPAM, IPAM e Mídia BR)
    </footer>
  </div>

  <script>
    const EDITION = {edition_json};
    const CATEGORIES = {json.dumps(CATEGORY_LABELS, ensure_ascii=False)};
    const DEFAULT_PAGE_SIZE = {int(nl.get('items_per_page', 6))};
    let activeCategory = "all";
    let searchTerm = "";
    let pageSize = DEFAULT_PAGE_SIZE;
    const sectionPages = {{}};

    function esc(s) {{
      return (s || "").replace(/[&<>"']/g, m => ({{"&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;","'":"&#39;"}})[m]);
    }}
    function fmtDate(d) {{
      if (!d || d.length < 10) return d || "";
      const [y, m, day] = d.slice(0, 10).split("-");
      return `${{day}}/${{m}}/${{y}}`;
    }}
    function resetPages() {{
      for (const k of Object.keys(sectionPages)) delete sectionPages[k];
    }}

    function renderKpis() {{
      const el = document.getElementById("kpis");
      el.innerHTML = (EDITION.highlights || []).map(h => `
        <div class="kpi">
          <div class="kpi-label">${{esc(h.label)}}</div>
          <div class="kpi-value">${{esc(h.value)}}</div>
          <div class="kpi-detail">${{esc(h.detail)}}</div>
        </div>
      `).join("");
    }}

    function renderTabs() {{
      const counts = {{ all: EDITION.items.length }};
      for (const k of Object.keys(CATEGORIES)) counts[k] = 0;
      for (const item of EDITION.items) counts[item.category] = (counts[item.category] || 0) + 1;
      const tabsEl = document.getElementById("categoryTabs");
      const allBtn = `<button class="tab ${{activeCategory==='all'?'active':''}}" data-cat="all">Todas (${{counts.all}})</button>`;
      const catBtns = Object.entries(CATEGORIES).map(([k, m]) =>
        `<button class="tab ${{activeCategory===k?'active':''}}" data-cat="${{k}}">${{esc(m.badge)}} (${{counts[k]||0}})</button>`
      ).join("");
      tabsEl.innerHTML = allBtn + catBtns;
      tabsEl.querySelectorAll(".tab").forEach(btn => {{
        btn.addEventListener("click", () => {{
          activeCategory = btn.dataset.cat;
          resetPages();
          renderTabs();
          renderContent();
        }});
      }});
    }}

    function renderPaginationControls(catKey, currentPage, totalPages, startIdx, endIdx, totalItems) {{
      if (totalPages <= 1) return "";
      const pageButtons = [];
      for (let p = 1; p <= totalPages; p++) {{
        pageButtons.push(
          `<button class="page-btn ${{p === currentPage ? 'active' : ''}}" data-page-cat="${{catKey}}" data-page="${{p}}">${{p}}</button>`
        );
      }}
      return `
        <nav class="pagination" aria-label="Paginação de ${{esc(catKey)}}">
          <span class="pagination-info">Página ${{currentPage}} de ${{totalPages}} · exibindo #${{startIdx + 1}}–#${{endIdx}} de ${{totalItems}} (mais ranqueados primeiro)</span>
          <div class="pagination-buttons">
            <button class="page-btn" data-page-cat="${{catKey}}" data-page="${{currentPage - 1}}" ${{currentPage <= 1 ? "disabled" : ""}}>← Anterior</button>
            ${{pageButtons.join("")}}
            <button class="page-btn" data-page-cat="${{catKey}}" data-page="${{currentPage + 1}}" ${{currentPage >= totalPages ? "disabled" : ""}}>Próxima →</button>
          </div>
        </nav>
      `;
    }}

    function renderContent(scrollToCat = null) {{
      const q = searchTerm.trim().toLowerCase();
      const filtered = EDITION.items.filter(it => {{
        if (activeCategory !== "all" && it.category !== activeCategory) return false;
        if (!q) return true;
        const hay = `${{it.title}} ${{it.summary}} ${{it.raw_snippet}} ${{it.source}} ${{it.publisher}} ${{it.authors}} ${{(it.tags||[]).join(" ")}}`.toLowerCase();
        return hay.includes(q);
      }});

      const container = document.getElementById("content");
      if (!filtered.length) {{
        container.innerHTML = `<div class="editorial">Nenhum item encontrado para o filtro atual.</div>`;
        return;
      }}

      const sections = [];
      for (const [catKey, meta] of Object.entries(CATEGORIES)) {{
        const list = filtered
          .filter(i => i.category === catKey)
          .sort((a, b) => (Number(b.score || 0) - Number(a.score || 0)) || String(b.published_at || "").localeCompare(String(a.published_at || "")));
        if (!list.length) continue;

        const effectiveSize = pageSize >= 999 ? list.length : Math.max(1, pageSize);
        const totalPages = Math.max(1, Math.ceil(list.length / effectiveSize));
        const currentPage = Math.min(Math.max(1, sectionPages[catKey] || 1), totalPages);
        sectionPages[catKey] = currentPage;
        const startIdx = (currentPage - 1) * effectiveSize;
        const endIdx = Math.min(startIdx + effectiveSize, list.length);
        const pageItems = list.slice(startIdx, endIdx);

        const cards = pageItems.map((it, offset) => {{
          const rank = startIdx + offset + 1;
          const scoreTitle = typeof it.score === "number" ? `Score de relevância: ${{it.score.toFixed(1)}}` : "Ordenado por relevância";
          const rankBadge = `<span class="rank-pill ${{rank <= 3 ? 'top' : ''}}" title="${{esc(scoreTitle)}}">#${{rank}}</span>`;
          const links = [`<a class="lnk-orig" href="${{esc(it.url)}}" target="_blank" rel="noopener">Abrir fonte ↗</a>`];
          if (it.doi) {{
            const href = it.doi.startsWith("http") ? it.doi : `https://doi.org/${{it.doi}}`;
            links.push(`<a class="lnk-doi" href="${{esc(href)}}" target="_blank" rel="noopener">DOI</a>`);
          }}
          if (it.pdf_url) links.push(`<a class="lnk-pdf" href="${{esc(it.pdf_url)}}" target="_blank" rel="noopener">PDF</a>`);
          if (it.code_url) links.push(`<a class="lnk-code" href="${{esc(it.code_url)}}" target="_blank" rel="noopener">Código</a>`);
          const tags = (it.tags || []).slice(0, 5).map(t => `<span class="tag">${{esc(t)}}</span>`).join("");
          const eventLine = it.event_date ? `<div style="font-size:12px;color:var(--teal);font-weight:700;margin-bottom:6px;">📅 Data / Prazo: ${{fmtDate(it.event_date)}}</div>` : "";
          const updateLine = it.update_reason ? `<div style="font-size:11px;color:#fdba74;background:var(--accent-soft);border:1px solid rgba(249,115,22,0.35);border-radius:8px;padding:6px 8px;margin-bottom:8px;">🔄 <strong>Atualização na semana:</strong> ${{esc(it.update_reason)}}</div>` : "";
          return `
            <article class="card">
              <div>
                <div class="card-meta">${{rankBadge}}<span><strong>${{esc(it.source)}}</strong>${{it.publisher && it.publisher !== it.source ? " · " + esc(it.publisher) : ""}} · ${{fmtDate(it.published_at)}}</span></div>
                <h3 class="card-title"><a href="${{esc(it.url)}}" target="_blank" rel="noopener">${{esc(it.title)}}</a></h3>
                ${{it.authors ? `<div class="card-authors">${{esc(it.authors)}}</div>` : ""}}
                ${{eventLine}}
                ${{updateLine}}
                <p class="card-summary">${{esc(it.summary || it.raw_snippet)}}</p>
              </div>
              <div>
                <div class="card-links">${{links.join("")}}</div>
                <div class="tags">${{tags}}</div>
              </div>
            </article>
          `;
        }}).join("");

        const paginationHtml = renderPaginationControls(catKey, currentPage, totalPages, startIdx, endIdx, list.length);
        const countBadge = totalPages > 1
          ? `Top #${{startIdx + 1}}–#${{endIdx}} de ${{list.length}} · Pág. ${{currentPage}}/${{totalPages}}`
          : `${{list.length}} ${{list.length === 1 ? "publicação" : "publicações"}} · por relevância`;

        sections.push(`
          <section data-section="${{catKey}}">
            <div class="section-header">
              <div>
                <h2>${{esc(meta.title)}}</h2>
                <p>${{esc(meta.subtitle)}}</p>
              </div>
              <span class="section-count">${{countBadge}}</span>
            </div>
            <div class="cards">${{cards}}</div>
            ${{paginationHtml}}
          </section>
        `);
      }}
      container.innerHTML = sections.join("");

      container.querySelectorAll(".page-btn[data-page-cat]").forEach(btn => {{
        btn.addEventListener("click", () => {{
          const cat = btn.dataset.pageCat;
          const nextPage = Number(btn.dataset.page);
          if (!Number.isFinite(nextPage) || nextPage < 1) return;
          sectionPages[cat] = nextPage;
          renderContent(cat);
        }});
      }});

      if (scrollToCat) {{
        const sec = container.querySelector(`section[data-section="${{scrollToCat}}"]`);
        if (sec) sec.scrollIntoView({{ behavior: "smooth", block: "start" }});
      }}
    }}

    const pageSizeSelect = document.getElementById("pageSizeSelect");
    if ([...pageSizeSelect.options].some(o => Number(o.value) === DEFAULT_PAGE_SIZE)) {{
      pageSizeSelect.value = String(DEFAULT_PAGE_SIZE);
    }}
    pageSizeSelect.addEventListener("change", e => {{
      pageSize = Number(e.target.value) || DEFAULT_PAGE_SIZE;
      resetPages();
      renderContent();
    }});

    document.getElementById("searchBox").addEventListener("input", e => {{
      searchTerm = e.target.value;
      resetPages();
      renderContent();
    }});

    renderKpis();
    renderTabs();
    renderContent();
  </script>
</body>
</html>
"""


def render_rss_feed(editions: list[dict[str, Any]], config: dict[str, Any]) -> str:
    """Gera feed RSS 2.0 das edições publicadas no portal web."""
    nl = config.get("newsletter", {})
    site_url = nl.get("site_url", "https://example.github.io/queimadas-news").rstrip("/")
    now_rfc = format_datetime(datetime.now(timezone.utc))

    items_xml = []
    for ed in editions[:20]:
        slug = ed["slug"]
        link = f"{site_url}/editions/{slug}.html"
        items_xml.append(
            f"""    <item>
      <title>{_esc(f"Edição #{int(ed['number']):02d} — {ed['title']}")}</title>
      <link>{_esc(link)}</link>
      <guid>{_esc(link)}</guid>
      <description>{_esc(ed.get('editorial_note', ''))}</description>
    </item>"""
        )

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>{_esc(nl.get('title', 'Queimadas & Fogo News'))}</title>
    <link>{_esc(site_url)}</link>
    <description>{_esc(nl.get('subtitle', ''))}</description>
    <language>pt-br</language>
    <lastBuildDate>{now_rfc}</lastBuildDate>
{chr(10).join(items_xml)}
  </channel>
</rss>
"""


def write_edition_outputs(edition: Edition, output_dir: Path, config: dict[str, Any]) -> dict[str, Path]:
    """Escreve portal web (index.html + editions/ + feed.xml + JSON) e HTML de e-mail."""
    editions_dir = output_dir / "editions"
    editions_dir.mkdir(parents=True, exist_ok=True)

    # Atualiza catálogo de edições
    index_json_path = output_dir / "editions.json"
    all_editions: list[dict[str, Any]] = []
    if index_json_path.exists():
        try:
            all_editions = json.loads(index_json_path.read_text(encoding="utf-8"))
        except Exception:
            all_editions = []

    all_editions = [e for e in all_editions if e.get("slug") != edition.slug]
    all_editions.insert(
        0,
        {
            "number": edition.number,
            "slug": edition.slug,
            "date": edition.date,
            "title": edition.title,
            "editorial_note": edition.editorial_note,
            "item_count": len(edition.items),
        },
    )
    all_editions.sort(key=lambda e: int(e["number"]), reverse=True)
    index_json_path.write_text(json.dumps(all_editions, ensure_ascii=False, indent=2), encoding="utf-8")

    # Salva JSON da edição
    ed_json_path = editions_dir / f"{edition.slug}.json"
    ed_json_path.write_text(json.dumps(edition.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    # Salva HTML de e-mail
    email_html = render_email_html(edition, config)
    email_path = editions_dir / f"{edition.slug}-email.html"
    email_path.write_text(email_html, encoding="utf-8")

    # Salva página da edição e index.html raiz
    web_ed_path = editions_dir / f"{edition.slug}.html"
    web_ed_path.write_text(
        render_web_edition_html(edition, all_editions, config, is_root_index=False),
        encoding="utf-8",
    )

    root_index_path = output_dir / "index.html"
    root_index_path.write_text(
        render_web_edition_html(edition, all_editions, config, is_root_index=True),
        encoding="utf-8",
    )

    # Salva feed RSS 2.0
    feed_path = output_dir / "feed.xml"
    feed_path.write_text(render_rss_feed(all_editions, config), encoding="utf-8")

    return {
        "index_html": root_index_path,
        "edition_html": web_ed_path,
        "email_html": email_path,
        "edition_json": ed_json_path,
        "rss_feed": feed_path,
    }
