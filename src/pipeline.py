"""Orquestrador principal da newsletter Queimadas & Fogo News."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any

from src.collectors.arxiv import collect_arxiv
from src.collectors.github_tracker import collect_github
from src.collectors.openalex import collect_crossref, collect_openalex, collect_semantic_scholar
from src.collectors.rss_feeds import collect_rss_feeds
from src.collectors.scholar_alerts import collect_scholar_alerts
from src.curator import curate_items, load_seen_state, mark_items_as_seen, save_seen_state
from src.mailer import dispatch_email
from src.models import CATEGORY_LABELS, Edition, NewsItem
from src.renderer import write_edition_outputs
from src.summarizer import enrich_summaries


def load_config(config_path: Path) -> dict[str, Any]:
    return json.loads(config_path.read_text(encoding="utf-8"))


def format_week_window(edition_date: str, window_days: int = 7) -> str:
    """Formata a janela semanal apreciada na edição (ex.: '10 a 17/12/2026' ou '28/11 a 05/12/2026')."""
    end_dt = datetime.strptime(edition_date[:10], "%Y-%m-%d")
    start_dt = end_dt - timedelta(days=max(1, int(window_days)))
    if start_dt.year == end_dt.year and start_dt.month == end_dt.month:
        return f"{start_dt.strftime('%d')} a {end_dt.strftime('%d/%m/%Y')}"
    if start_dt.year == end_dt.year:
        return f"{start_dt.strftime('%d/%m')} a {end_dt.strftime('%d/%m/%Y')}"
    return f"{start_dt.strftime('%d/%m/%Y')} a {end_dt.strftime('%d/%m/%Y')}"


def build_edition_subtitle(edition_date: str, window_days: int = 7) -> str:
    """Padroniza o subtítulo de todas as edições com a semana apreciada."""
    window_label = format_week_window(edition_date, window_days=window_days)
    return (
        f"Somente novidades da semana ({window_label}), atualizações com justificativa explícita "
        "e próximos eventos/chamadas com datas futuras"
    )


def build_plain_text(edition: Edition) -> str:
    lines = [
        f"{edition.title} — Edição #{edition.number:02d} ({edition.date})",
        edition.subtitle,
        "",
        f"Nota editorial: {edition.editorial_note}",
        "",
    ]
    grouped = edition.items_by_category()
    for cat_key, meta in CATEGORY_LABELS.items():
        items = grouped.get(cat_key, [])
        if not items:
            continue
        lines.append(f"=== {meta['title']} ===")
        for it in items:
            lines.append(f"- {it.title} ({it.source}, {it.published_at})")
            lines.append(f"  {it.summary or it.raw_snippet}")
            lines.append(f"  Link: {it.url}")
        lines.append("")
    return "\n".join(lines)


def collect_upcoming_events(config: dict[str, Any]) -> list[NewsItem]:
    """Carrega lembretes de eventos/chamadas futuras configurados (expiram automaticamente após event_date)."""
    out: list[NewsItem] = []
    for raw in config.get("upcoming_events", []):
        if isinstance(raw, dict) and raw.get("title") and raw.get("url"):
            data = dict(raw)
            data.setdefault("category", "events")
            out.append(NewsItem.from_dict(data))
    return out


def run_live_collection(config: dict[str, Any]) -> tuple[list[NewsItem], list[str]]:
    lookback = int(config.get("newsletter", {}).get("lookback_days", 5))
    items: list[NewsItem] = []
    sources_checked = [
        "OpenAlex (IEEE, Elsevier, Nature, MDPI, SciELO, IJWF, GMD, Grupos BR)",
        "Crossref",
        "Semantic Scholar",
        "arXiv",
        "Feeds RSS (IEEE, MDPI, Nature, Elsevier, SciELO, IJWF, GMD, LASA, IPAM, CSR/UFMG, Rede Fogo, NASA, Mídia BR)",
        "GitHub (WRF-SFIRE, ELMFIRE, Cell2Fire, ForeFire, TerraBrasilis)",
        "Google Scholar Alerts (se configurado via IMAP)",
        "Agenda de Eventos & Chamadas Futuras (lembretes ativos com expiração automática)",
    ]
    items.extend(collect_openalex(config, lookback_days=lookback))
    items.extend(collect_crossref(config, lookback_days=lookback))
    items.extend(collect_semantic_scholar(config, lookback_days=max(lookback, 14)))
    items.extend(collect_arxiv(config))
    items.extend(collect_rss_feeds(config))
    items.extend(collect_github(config, lookback_days=max(lookback, 14)))
    items.extend(collect_scholar_alerts(config))
    items.extend(collect_upcoming_events(config))
    return items, sources_checked


def collect_active_events_from_latest_edition(output_dir: Path, today: str) -> list[NewsItem]:
    """Carrega da edição mais recente todos os eventos futuros (event_date >= today) para mantê-los na agenda."""
    index_path = output_dir / "editions.json"
    if not index_path.exists():
        return []
    try:
        editions = json.loads(index_path.read_text(encoding="utf-8"))
        if not editions:
            return []
        latest_slug = editions[0].get("slug")
        if not latest_slug:
            return []
        ed_file = output_dir / "editions" / f"{latest_slug}.json"
        if not ed_file.exists():
            return []
        latest = Edition.from_dict(json.loads(ed_file.read_text(encoding="utf-8")))
    except Exception:
        return []

    return [
        item
        for item in latest.items
        if item.category == "events" and item.event_date and item.event_date[:10] >= today[:10]
    ]


def _find_same_day_edition(output_dir: Path, today: str) -> Edition | None:
    """Se já existe uma edição publicada na mesma data, carrega-a para consolidar em vez de duplicar."""
    index_path = output_dir / "editions.json"
    if not index_path.exists():
        return None
    try:
        editions = json.loads(index_path.read_text(encoding="utf-8"))
        for entry in editions:
            if entry.get("date") == today and entry.get("slug"):
                ed_file = output_dir / "editions" / f"{entry['slug']}.json"
                if ed_file.exists():
                    return Edition.from_dict(json.loads(ed_file.read_text(encoding="utf-8")))
    except Exception:
        return None
    return None


def run_pipeline(
    config_path: Path,
    state_path: Path,
    output_dir: Path,
    mode: str = "live",
    seed_file: Path | None = None,
    send_email: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    config = load_config(config_path)
    state = load_seen_state(state_path)
    nl_cfg = config.get("newsletter", {})

    max_age_days = int(nl_cfg.get("max_age_days", 7))

    if mode == "seed":
        if not seed_file or not seed_file.exists():
            raise FileNotFoundError(f"Arquivo seed não encontrado: {seed_file}")
        seed_data = json.loads(seed_file.read_text(encoding="utf-8"))
        edition = Edition.from_dict(seed_data)
        edition.subtitle = build_edition_subtitle(edition.date, window_days=max_age_days)
        curated = curate_items(edition.items, config, state, ignore_seen=True, reference_date=edition.date)
        edition.items = enrich_summaries(curated)
    else:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        raw_items, sources_checked = run_live_collection(config)
        raw_items.extend(collect_active_events_from_latest_edition(output_dir, today))
        same_day = _find_same_day_edition(output_dir, today)
        if same_day is not None:
            combined_raw = list(same_day.items) + raw_items
            curated = curate_items(combined_raw, config, state, ignore_seen=True, reference_date=today)
            next_num = same_day.number
        else:
            curated = curate_items(raw_items, config, state, ignore_seen=False, reference_date=today)
            next_num = int(state.get("last_edition_number", 0)) + 1
        if not curated:
            return {
                "status": "no_new_items",
                "edition_number": int(state.get("last_edition_number", 0)),
                "slug": "",
                "item_count": 0,
                "email_status": "skipped",
                "outputs": {},
            }
        curated = enrich_summaries(curated)
        week_window = format_week_window(today, window_days=max_age_days)
        edition = Edition(
            number=next_num,
            date=today,
            title=nl_cfg.get("title", "Queimadas & Fogo News"),
            subtitle=build_edition_subtitle(today, window_days=max_age_days),
            editorial_note=(
                f"Janela estrita da semana ({week_window}): seleção automática de {len(curated)} destaques recentes "
                "em ciência do fogo, modelagem, softwares open-source, satélites e sensoriamento remoto, "
                "ocorrências no Brasil, MIF e próximos eventos/cursos."
            ),
            highlights=[
                {"label": "Itens Curados", "value": str(len(curated)), "detail": f"Janela {week_window} · deduplicados"},
                {"label": "Ciência & Preprints", "value": str(sum(1 for i in curated if i.category == 'science')), "detail": "IEEE, Elsevier, Nature, MDPI, SciELO, IJWF, arXiv"},
                {"label": "Software & Satélites", "value": str(sum(1 for i in curated if i.category in ('software', 'remote_sensing'))), "detail": "Modelos GitHub, sensores e grupos BR"},
                {"label": "Brasil, MIF & Eventos", "value": str(sum(1 for i in curated if i.category in ('brazil_news', 'policy_mif', 'events'))), "detail": "Ocorrências, política e agenda geo/IA/dev"},
            ],
            items=curated,
            sources_checked=sources_checked,
        )

    outputs = write_edition_outputs(edition, output_dir, config)

    if not dry_run:
        mark_items_as_seen(edition.items, state, edition.number)
        save_seen_state(state_path, state)

    email_status = "disabled"
    if send_email and not dry_run:
        email_html = outputs["email_html"].read_text(encoding="utf-8")
        plain = build_plain_text(edition)
        subject = f"[{nl_cfg.get('title', 'Queimadas & Fogo News')}] Edição #{edition.number:02d} ({edition.date})"
        email_status = dispatch_email(subject, email_html, plain)

    return {
        "edition_number": edition.number,
        "slug": edition.slug,
        "item_count": len(edition.items),
        "email_status": email_status,
        "outputs": {k: str(v) for k, v in outputs.items()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Queimadas & Fogo News — Pipeline 2x/semana")
    parser.add_argument("--config", default="config/sources.json", help="Caminho para sources.json")
    parser.add_argument("--state", default="state/seen.json", help="Arquivo de deduplicação")
    parser.add_argument("--output-dir", default="docs", help="Diretório do portal estático (GitHub Pages)")
    parser.add_argument("--mode", choices=["live", "seed"], default="live", help="Modo live (APIs/RSS) ou seed (piloto)")
    parser.add_argument("--seed-file", default="data/seed_edition_00.json", help="JSON seed no modo piloto")
    parser.add_argument("--send-email", action="store_true", help="Dispara envio por e-mail (SMTP ou Resend)")
    parser.add_argument("--dry-run", action="store_true", help="Não grava state/seen.json nem envia e-mail")
    args = parser.parse_args()

    result = run_pipeline(
        config_path=Path(args.config),
        state_path=Path(args.state),
        output_dir=Path(args.output_dir),
        mode=args.mode,
        seed_file=Path(args.seed_file),
        send_email=args.send_email,
        dry_run=args.dry_run,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
