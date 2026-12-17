"""Curadoria inteligente: janela semanal estrita, filtro de eventos futuros, deduplicação e ranking."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any

from src.models import CATEGORY_LABELS, NewsItem


NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def normalize_title(title: str) -> str:
    return NON_ALNUM_RE.sub("", title.lower())[:80]


def _parse_iso_date(value: str) -> datetime | None:
    if not value or len(value) < 10:
        return None
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except Exception:
        return None


def is_fresh_and_valid(
    item: NewsItem,
    reference_dt: datetime,
    max_age_days: int = 7,
    events_only_future: bool = True,
) -> bool:
    """Garante que só entram novidades da semana e eventos futuros (nunca eventos encerrados).

    Regras:
    - Eventos (`category == 'events'`): se tiverem `event_date`, ela precisa ser >= hoje
      (salvo quando `update_reason` indicar explicitamente novidade pós-evento, ex.: anais/gravação).
    - Demais itens: `published_at` precisa estar dentro de `max_age_days` da data de referência,
      salvo se `update_reason` justificar explicitamente uma novidade real na semana.
    """
    if item.category == "events" and events_only_future:
        ev_dt = _parse_iso_date(item.event_date)
        if ev_dt is not None:
            if ev_dt.date() < reference_dt.date() and not item.update_reason.strip():
                return False
            # Evento futuro válido: permite mesmo que o anúncio tenha sido feito antes da janela semanal
            if ev_dt.date() >= reference_dt.date():
                return True

    if item.update_reason.strip():
        return True

    pub_dt = _parse_iso_date(item.published_at)
    if pub_dt is None:
        return False

    age_days = (reference_dt.date() - pub_dt.date()).days
    return -1 <= age_days <= max_age_days


def load_seen_state(state_path: Path) -> dict[str, Any]:
    if state_path.exists():
        try:
            return json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"seen_uids": [], "seen_urls": [], "seen_dois": [], "seen_titles": [], "last_edition_number": 0}


def save_seen_state(state_path: Path, state: dict[str, Any]) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    for key in ("seen_uids", "seen_urls", "seen_dois", "seen_titles"):
        if isinstance(state.get(key), list) and len(state[key]) > 4000:
            state[key] = state[key][-4000:]
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def score_item(item: NewsItem, config: dict[str, Any], reference_dt: datetime | None = None) -> float:
    """Pontua relevância com foco em atualidade semanal, modelagem, sensores térmicos, Brasil e periódicos-alvo."""
    ref = reference_dt or datetime.now(timezone.utc)
    text = f"{item.title} {item.raw_snippet} {item.summary} {item.source} {item.publisher} {' '.join(item.tags)}".lower()
    score = 10.0

    priority_publishers = {
        "google scholar": 3.5,
        "elsevier": 3.5,
        "nature portfolio": 4.0,
        "mdpi": 3.0,
        "scielo": 4.0,
        "csiro / ijwf": 4.0,
        "copernicus": 4.0,
        "arxiv": 3.0,
        "nasa": 6.5,
        "censipam": 8.0,
        "ipam": 8.0,
        "icmbio": 8.0,
        "ibama": 8.0,
        "prevfogo": 8.0,
        "mma": 8.0,
        "mapbiomas": 8.0,
        "csr / ufmg": 8.5,
        "lasa / ufrj": 8.0,
        "terrabrasilis": 8.5,
        "deter": 8.5,
        "prodes": 8.5,
        "ciman": 8.5,
        "trees / inpe": 8.5,
    }
    pub_low = item.publisher.lower()
    for key, bonus in priority_publishers.items():
        if key in pub_low or key in item.source.lower():
            score += bonus
            break

    boost_terms = config.get("keywords", {}).get("boost_terms", [])
    hits = sum(1 for term in boost_terms if term.lower() in text)
    score += min(hits * 2.5, 18.0)

    if item.doi:
        score += 2.0
    if item.pdf_url:
        score += 1.5
    if item.code_url:
        score += 2.5

    pub_dt = _parse_iso_date(item.published_at)
    if pub_dt is not None:
        age_days = max(0, (ref.date() - pub_dt.date()).days)
        score += max(0.0, 8.0 - age_days * 1.0)

    return round(score, 2)


def curate_items(
    raw_items: list[NewsItem],
    config: dict[str, Any],
    state: dict[str, Any],
    ignore_seen: bool = False,
    reference_date: str | None = None,
) -> list[NewsItem]:
    """Aplica filtro estrito de atualidade semanal + eventos futuros, deduplica e seleciona por categoria."""
    nl_cfg = config.get("newsletter", {})
    max_age_days = int(nl_cfg.get("max_age_days", 7))
    events_only_future = bool(nl_cfg.get("events_only_future", True))
    ref_dt = _parse_iso_date(reference_date or "") or datetime.now(timezone.utc)

    seen_uids = set() if ignore_seen else set(state.get("seen_uids", []))
    seen_urls = set() if ignore_seen else set(state.get("seen_urls", []))
    seen_dois = set() if ignore_seen else set(state.get("seen_dois", []))
    seen_titles = set() if ignore_seen else set(state.get("seen_titles", []))

    batch_uids: set[str] = set()
    batch_urls: set[str] = set()
    batch_dois: set[str] = set()
    batch_titles: set[str] = set()

    deduped: list[NewsItem] = []
    for item in raw_items:
        if not is_fresh_and_valid(item, ref_dt, max_age_days=max_age_days, events_only_future=events_only_future):
            continue

        url_norm = item.url.strip().lower().rstrip("/")
        doi_norm = item.doi.strip().lower()
        title_norm = normalize_title(item.title)

        if (
            item.uid in seen_uids
            or url_norm in seen_urls
            or (doi_norm and doi_norm in seen_dois)
            or (title_norm and title_norm in seen_titles)
        ):
            continue
        if (
            item.uid in batch_uids
            or url_norm in batch_urls
            or (doi_norm and doi_norm in batch_dois)
            or (title_norm and title_norm in batch_titles)
        ):
            continue

        batch_uids.add(item.uid)
        batch_urls.add(url_norm)
        if doi_norm:
            batch_dois.add(doi_norm)
        if title_norm:
            batch_titles.add(title_norm)

        item.score = score_item(item, config, reference_dt=ref_dt)
        deduped.append(item)

    max_per_cat = int(nl_cfg.get("max_items_per_category", 8))
    selected: list[NewsItem] = []
    for cat in CATEGORY_LABELS:
        cat_items = [i for i in deduped if i.category == cat]
        cat_items.sort(key=lambda x: (x.published_at, x.score), reverse=True)
        selected.extend(cat_items[:max_per_cat])

    return selected


def mark_items_as_seen(items: list[NewsItem], state: dict[str, Any], edition_number: int) -> None:
    """Registra itens publicados no estado persistente para evitar repetição."""
    for item in items:
        if item.uid not in state["seen_uids"]:
            state["seen_uids"].append(item.uid)
        url_norm = item.url.strip().lower().rstrip("/")
        if url_norm not in state["seen_urls"]:
            state["seen_urls"].append(url_norm)
        if item.doi:
            doi_norm = item.doi.strip().lower()
            if doi_norm not in state["seen_dois"]:
                state["seen_dois"].append(doi_norm)
        tn = normalize_title(item.title)
        if tn and tn not in state["seen_titles"]:
            state["seen_titles"].append(tn)
    state["last_edition_number"] = edition_number
