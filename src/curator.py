"""Curadoria inteligente: relevância temática estrita, janela semanal, eventos futuros e deduplicação semântica."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any
import unicodedata

from src.models import CATEGORY_LABELS, NewsItem


NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

# Termos obrigatórios para garantir foco real em fogo na vegetação / queimadas / modelagem / monitoramento
FIRE_DOMAIN_TERMS: tuple[str, ...] = (
    "wildfire",
    "wildland fire",
    "forest fire",
    "bushfire",
    "vegetation fire",
    "burned area",
    "burnt area",
    "active fire",
    "fire spread",
    "fire behavior",
    "fire behaviour",
    "fire regime",
    "fire danger",
    "fire hazard",
    "fire risk",
    "fire severity",
    "fire radiative",
    "fire emissions",
    "fire weather",
    "firefront",
    "fire model",
    "fire models",
    "fire event",
    "fire events",
    "burn scar",
    "burn scars",
    "burnt scar",
    "burnt scars",
    "biomass burning",
    "fuel moisture",
    "prescribed fire",
    "prescribed burn",
    "wrf-fire",
    "wrf-sfire",
    "farsite",
    "flammap",
    "elmfire",
    "cell2fire",
    "c2f-w",
    "forefire",
    "firesat",
    "queimada",
    "incendio florestal",
    "incendios florestais",
    "manejo integrado do fogo",
    "manejo do fogo",
    "modelo de fogo",
    "modelos de fogo",
    "modelagem de fogo",
    "modelagem do fogo",
    "evento de fogo",
    "eventos de fogo",
    "foco de calor",
    "focos de calor",
    "area queimada",
    "risco de fogo",
    "cicatriz de fogo",
    "cicatrizes de fogo",
    "cicatriz de queimada",
    "cicatrizes de queimada",
    "brigadista",
    "prevfogo",
    "pnmif",
    "sisfogo",
    "comif",
    "cemif",
    "pmif",
    "ciman",
    "painel do fogo",
    "fisc brasil",
    "mapbiomas fogo",
    "monitor do fogo",
    "bdqueimadas",
    "alarmes",
)

# Termos adicionais válidos para monitoramento/desmatamento INPE (DETER/PRODES/TerraBrasilis), satélites e agenda Geo/Dev
GEO_MONITORING_TERMS: tuple[str, ...] = (
    "terrabrasilis",
    "prodes",
    "deter",
    "biomasbr",
    "sinaveg",
    "terraclass",
    "inpe",
    "firms",
    "gwis",
    "effis",
    "viirs",
    "goes-19",
    "goes-16",
    "satelite",
    "satelites",
    "sensoriamento remoto",
    "remote sensing",
)

EVENT_DOMAIN_TERMS: tuple[str, ...] = (
    "sbsr",
    "geoinfo",
    "foss4g",
    "mundogeo",
    "confogo",
    "rede fogo",
    "painel do fogo",
    "congresso nacional do fogo",
    "wildfire",
    "fire",
    "geoinformatica",
    "sensoriamento remoto",
    "geotecnologia",
    "geotecnologias",
    "geoai",
    "python brasil",
    "pydata",
    "scipy",
    "desenvolvimento de software",
    "engenharia de software",
    "software livre",
    "inteligencia artificial",
    "machine learning",
    "deep learning",
    "aprendizado de maquina",
    "ciencia de dados",
    "data science",
    "engenharia de dados",
)

EVENT_SHORT_DOMAIN_RE = re.compile(r"\b(?:ia|ai|ml|dl|llm|llms|gis|sig)\b")

EVENT_FORMAT_TERMS: tuple[str, ...] = (
    "conferencia",
    "conferencias",
    "simposio",
    "encontro",
    "videoconferencia",
    "reuniao",
    "apresentacao oral",
    "poster",
    "escola de verao",
    "escolas de verao",
    "escola",
    "escolas",
    "curso",
    "cursos",
    "workshop",
    "workshops",
    "webinario",
    "webinar",
    "congresso",
    "seminario",
    "chamada",
    "submissao",
    "inscricoes",
)

# Exclusões explícitas (ruído de incêndio industrial/bateria/materiais/política sem relação com fogo na vegetação)
NOISE_EXCLUDE_TERMS: tuple[str, ...] = (
    "lithium-ion",
    "battery module",
    "flame retardancy",
    "flame-retardant",
    "fire-retardant",
    "polyurethane",
    "calcium carbide",
    "furnace dust",
    "road tunnel",
    "textile and garment",
    "public hospitals",
    "wind turbine",
    "solar-thermal",
    "trail traffic",
    "tourist destination",
    "methane explosion",
    "big tech publica",
    "forca nacional do sus",
    "pagina inicial -",
    "marina silva",
    "lgpd",
    "dados pessoais",
    "garimpo ilegal",
    "escavadeiras",
    "pokemon go",
    "igreja atua",
    "comunidades de fe",
)

STOPWORDS: set[str] = {
    "a", "o", "os", "as", "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas",
    "para", "por", "com", "que", "e", "ou", "um", "uma", "sobre", "ao", "aos", "the", "of",
    "in", "on", "to", "for", "and", "or", "with", "from", "by", "an", "is", "are", "at",
}


def _strip_accents(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", text.lower())
        if unicodedata.category(ch) != "Mn"
    )


def normalize_title(title: str) -> str:
    return NON_ALNUM_RE.sub("", _strip_accents(title))[:80]


def title_tokens(title: str) -> set[str]:
    # Remove sufixo de veículo comum em títulos do Google News (" - Agência Brasil")
    base = title.rsplit(" - ", 1)[0] if " - " in title else title
    words = [w for w in NON_ALNUM_RE.split(_strip_accents(base)) if len(w) > 2 and w not in STOPWORDS]
    return set(words)


def is_similar_title(tokens_a: set[str], tokens_b: set[str], threshold: float = 0.42) -> bool:
    if not tokens_a or not tokens_b:
        return False
    inter = len(tokens_a & tokens_b)
    union = len(tokens_a | tokens_b)
    if union == 0:
        return False
    min_len = min(len(tokens_a), len(tokens_b))
    return (inter / union) >= threshold or (inter >= 3 and (inter / min_len) >= 0.60)


def is_domain_relevant(item: NewsItem) -> bool:
    """Garante precisão temática estrita (bloqueia falso-positivos de OpenAlex/Crossref/Google News)."""
    hay = _strip_accents(f"{item.title} {item.summary} {item.raw_snippet} {' '.join(item.tags)}")

    if any(bad in hay for bad in NOISE_EXCLUDE_TERMS):
        return False

    if item.category == "events":
        has_domain = (
            any(t in hay for t in FIRE_DOMAIN_TERMS + EVENT_DOMAIN_TERMS)
            or bool(EVENT_SHORT_DOMAIN_RE.search(hay))
        )
        has_format = any(t in hay for t in EVENT_FORMAT_TERMS)
        # Aceita se tiver domínio + formato de evento, ou se tiver data futura explícita + domínio
        return has_domain and (has_format or bool(item.event_date))

    if item.category == "software":
        return any(t in hay for t in FIRE_DOMAIN_TERMS + ("terrabrasilis", "firefront", "wildfirespread", "scfm"))

    if item.category == "remote_sensing":
        return any(t in hay for t in FIRE_DOMAIN_TERMS) or (
            any(t in hay for t in GEO_MONITORING_TERMS)
            and any(k in hay for k in ("desmatamento", "degradacao", "vegetacao", "queimada", "fogo", "satelite", "bioma"))
        )

    return any(t in hay for t in FIRE_DOMAIN_TERMS)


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
    """Garante que só entram novidades da semana e eventos futuros (nunca eventos encerrados)."""
    if item.category == "events" and events_only_future:
        ev_dt = _parse_iso_date(item.event_date)
        if ev_dt is not None:
            if ev_dt.date() < reference_dt.date() and not item.update_reason.strip():
                return False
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
    """Pontua relevância com foco em atualidade semanal, modelagem, sensores térmicos, Brasil e fontes confiáveis."""
    ref = reference_dt or datetime.now(timezone.utc)
    text = _strip_accents(f"{item.title} {item.raw_snippet} {item.summary} {item.source} {item.publisher} {' '.join(item.tags)}")
    score = 10.0

    priority_publishers = {
        "google scholar": 3.5,
        "ieee": 4.0,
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
    pub_low = _strip_accents(f"{item.publisher} {item.source}")
    for key, bonus in priority_publishers.items():
        if key in pub_low:
            score += bonus
            break

    # Bônus para veículos/portais primários confiáveis (desempate contra replicadores)
    for auth in ("gov.br", "agencia brasil", "folha", "g1", "camara", "the guardian", "oeco", "infoamazonia", "mongabay"):
        if auth in text or auth in item.url.lower():
            score += 3.0
            break

    boost_terms = config.get("keywords", {}).get("boost_terms", [])
    hits = sum(1 for term in boost_terms if _strip_accents(term) in text)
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
        score += max(0.0, 6.0 - age_days * 0.7)

    return round(score, 2)


def curate_items(
    raw_items: list[NewsItem],
    config: dict[str, Any],
    state: dict[str, Any],
    ignore_seen: bool = False,
    reference_date: str | None = None,
) -> list[NewsItem]:
    """Filtra precisão temática, janela semanal, eventos futuros e deduplica (inclusive notícias repetidas)."""
    nl_cfg = config.get("newsletter", {})
    max_age_days = int(nl_cfg.get("max_age_days", 7))
    events_only_future = bool(nl_cfg.get("events_only_future", True))
    ref_dt = _parse_iso_date(reference_date or "") or datetime.now(timezone.utc)

    seen_uids = set() if ignore_seen else set(state.get("seen_uids", []))
    seen_urls = set() if ignore_seen else set(state.get("seen_urls", []))
    seen_dois = set() if ignore_seen else set(state.get("seen_dois", []))
    seen_titles = set() if ignore_seen else set(state.get("seen_titles", []))

    # Primeiro pontua e ordena candidatos válidos para manter sempre a melhor fonte em caso de notícia duplicada
    candidates: list[NewsItem] = []
    for item in raw_items:
        if not is_domain_relevant(item):
            continue
        if not is_fresh_and_valid(item, ref_dt, max_age_days=max_age_days, events_only_future=events_only_future):
            continue
        item.score = score_item(item, config, reference_dt=ref_dt)
        candidates.append(item)

    candidates.sort(key=lambda x: (x.score, x.published_at), reverse=True)

    batch_uids: set[str] = set()
    batch_urls: set[str] = set()
    batch_dois: set[str] = set()
    batch_titles: set[str] = set()
    batch_token_sets: list[set[str]] = []

    deduped: list[NewsItem] = []
    for item in candidates:
        url_norm = item.url.strip().lower().rstrip("/")
        doi_norm = item.doi.strip().lower()
        title_norm = normalize_title(item.title)
        t_tokens = title_tokens(item.title)
        ev_dt = _parse_iso_date(item.event_date) if item.category == "events" else None
        is_active_future_event = ev_dt is not None and ev_dt.date() >= ref_dt.date()

        if not is_active_future_event and (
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
        if any(is_similar_title(t_tokens, existing) for existing in batch_token_sets):
            continue

        batch_uids.add(item.uid)
        batch_urls.add(url_norm)
        if doi_norm:
            batch_dois.add(doi_norm)
        if title_norm:
            batch_titles.add(title_norm)
        if t_tokens:
            batch_token_sets.append(t_tokens)

        deduped.append(item)

    max_per_cat = int(nl_cfg.get("max_items_per_category", 8))
    selected: list[NewsItem] = []
    for cat in CATEGORY_LABELS:
        cat_items = [i for i in deduped if i.category == cat]
        cat_items.sort(key=lambda x: (x.score, x.published_at), reverse=True)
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
