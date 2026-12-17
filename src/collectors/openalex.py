"""Coletores acadêmicos via APIs abertas: OpenAlex, Crossref e Semantic Scholar.

Cobre de forma ética e sem scraping os periódicos da Elsevier, Nature Portfolio,
MDPI, SciELO, IJWF (CSIRO), Copernicus (GMD/ESSD/NHESS) e publicações dos grupos
brasileiros (TREES/INPE, LASA/UFRJ, TerraBrasilis/INPE).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from typing import Any
import urllib.parse
import urllib.request

from src.models import NewsItem


USER_AGENT = "QueimadasFogoNews/1.0 (https://github.com/queimadas-news; mailto:queimadas-news@example.org)"


def _http_get_json(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> dict[str, Any]:
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    if not inverted_index:
        return ""
    pairs: list[tuple[int, str]] = []
    for word, positions in inverted_index.items():
        for pos in positions:
            pairs.append((pos, word))
    pairs.sort(key=lambda p: p[0])
    return " ".join(w for _, w in pairs[:120])


def _detect_publisher(issn_list: list[str], journal_name: str, priority_publishers: dict[str, Any]) -> str:
    issn_set = {i.strip().upper() for i in issn_list if i}
    j_low = journal_name.lower()
    for pub_name, meta in priority_publishers.items():
        pub_issns = {i.strip().upper() for i in meta.get("issns", [])}
        if issn_set & pub_issns:
            return pub_name
        for j in meta.get("journals", []):
            if j.lower() in j_low:
                return pub_name
    return ""


def collect_openalex(config: dict[str, Any], lookback_days: int = 7) -> list[NewsItem]:
    """Busca artigos recentes na API aberta do OpenAlex."""
    cfg = config.get("openalex", {})
    if not cfg.get("enabled", True):
        return []

    since_date = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    mailto = cfg.get("mailto", "queimadas-news@example.org")
    priority_publishers = cfg.get("priority_publishers", {})
    items: list[NewsItem] = []

    all_queries = [(q, "science") for q in cfg.get("queries", [])]
    all_queries += [(q, "remote_sensing") for q in cfg.get("brazil_groups_queries", [])]

    for query, default_cat in all_queries:
        params = urllib.parse.urlencode(
            {
                "search": query,
                "filter": f"from_publication_date:{since_date}",
                "sort": "publication_date:desc",
                "per-page": "12",
                "mailto": mailto,
            }
        )
        url = f"https://api.openalex.org/works?{params}"
        try:
            payload = _http_get_json(url)
        except Exception:
            continue

        for work in payload.get("results", []):
            title = (work.get("display_name") or "").strip()
            if not title:
                continue
            primary = work.get("primary_location") or {}
            source_info = primary.get("source") or {}
            journal = source_info.get("display_name") or "OpenAlex"
            issns = source_info.get("issn") or []
            publisher = _detect_publisher(issns, journal, priority_publishers) or (
                source_info.get("host_organization_name") or "OpenAlex"
            )
            doi_url = work.get("doi") or ""
            landing = primary.get("landing_page_url") or doi_url or work.get("id", "")
            pdf_url = primary.get("pdf_url") or (work.get("open_access") or {}).get("oa_url") or ""
            authors_list = [
                (a.get("author") or {}).get("display_name", "")
                for a in (work.get("authorships") or [])[:4]
            ]
            authors = ", ".join(a for a in authors_list if a)
            if len(work.get("authorships") or []) > 4:
                authors += " et al."
            snippet = _reconstruct_abstract(work.get("abstract_inverted_index"))
            pub_date = work.get("publication_date") or ""
            tags = [publisher] if publisher else []
            if default_cat == "remote_sensing":
                tags.append("Grupos BR")

            items.append(
                NewsItem(
                    title=title,
                    url=landing,
                    category="science" if default_cat == "science" else "remote_sensing",
                    source=journal,
                    publisher=publisher,
                    published_at=pub_date,
                    authors=authors,
                    raw_snippet=snippet,
                    doi=doi_url.replace("https://doi.org/", ""),
                    pdf_url=pdf_url,
                    tags=tags,
                )
            )
    return items


def collect_crossref(config: dict[str, Any], lookback_days: int = 7) -> list[NewsItem]:
    """Busca publicações recentes na API oficial Crossref (DOIs de revistas prioritárias)."""
    cfg = config.get("crossref", {})
    if not cfg.get("enabled", True):
        return []

    since_date = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    mailto = cfg.get("mailto", "queimadas-news@example.org")
    priority_publishers = config.get("openalex", {}).get("priority_publishers", {})
    items: list[NewsItem] = []

    for query in cfg.get("queries", []):
        params = urllib.parse.urlencode(
            {
                "query.bibliographic": query,
                "filter": f"from-pub-date:{since_date},type:journal-article",
                "rows": "10",
                "sort": "published",
                "order": "desc",
                "mailto": mailto,
            }
        )
        url = f"https://api.crossref.org/works?{params}"
        try:
            payload = _http_get_json(url)
        except Exception:
            continue

        for work in (payload.get("message") or {}).get("items", []):
            titles = work.get("title") or []
            if not titles:
                continue
            title = titles[0].strip()
            doi = work.get("DOI") or ""
            link = work.get("URL") or (f"https://doi.org/{doi}" if doi else "")
            if not link:
                continue
            journal = (work.get("container-title") or ["Crossref"])[0]
            issns = work.get("ISSN") or []
            publisher = _detect_publisher(issns, journal, priority_publishers) or work.get("publisher", "Crossref")
            authors_raw = work.get("author") or []
            authors = ", ".join(
                f"{a.get('given', '')} {a.get('family', '')}".strip()
                for a in authors_raw[:4]
            )
            if len(authors_raw) > 4:
                authors += " et al."

            date_parts = ((work.get("published") or {}).get("date-parts") or [[]])[0]
            pub_date = "-".join(f"{int(p):02d}" for p in date_parts[:3]) if len(date_parts) >= 3 else ""
            abstract = (work.get("abstract") or "").replace("<jats:p>", "").replace("</jats:p>", "")

            items.append(
                NewsItem(
                    title=title,
                    url=link,
                    category="science",
                    source=journal,
                    publisher=publisher,
                    published_at=pub_date,
                    authors=authors,
                    raw_snippet=abstract[:500],
                    doi=doi,
                    tags=[publisher, "Crossref"],
                )
            )
    return items


def collect_semantic_scholar(config: dict[str, Any], lookback_days: int = 14) -> list[NewsItem]:
    """Busca papers recentes na Semantic Scholar Graph API (com suporte opcional a SEMANTIC_SCHOLAR_API_KEY)."""
    cfg = config.get("semantic_scholar", {})
    if not cfg.get("enabled", True):
        return []

    year = datetime.now(timezone.utc).year
    api_key = os.environ.get("SEMANTIC_SCHOLAR_API_KEY", "").strip()
    headers = {"x-api-key": api_key} if api_key else None
    max_per_query = int(cfg.get("max_per_query", 8))
    items: list[NewsItem] = []

    for query in cfg.get("queries", []):
        params = urllib.parse.urlencode(
            {
                "query": query,
                "year": f"{year - 1}-{year}",
                "limit": str(max_per_query),
                "fields": "title,url,venue,publicationDate,authors,abstract,openAccessPdf,externalIds",
            }
        )
        url = f"https://api.semanticscholar.org/graph/v1/paper/search?{params}"
        try:
            payload = _http_get_json(url, headers=headers)
        except Exception:
            continue

        for paper in payload.get("data", []):
            title = (paper.get("title") or "").strip()
            link = (paper.get("url") or "").strip()
            if not title or not link:
                continue
            ext = paper.get("externalIds") or {}
            doi = ext.get("DOI") or ""
            if doi:
                link = f"https://doi.org/{doi}"
            oa_pdf = (paper.get("openAccessPdf") or {}).get("url") or ""
            authors_raw = paper.get("authors") or []
            authors = ", ".join(a.get("name", "") for a in authors_raw[:4] if a.get("name"))
            if len(authors_raw) > 4:
                authors += " et al."

            items.append(
                NewsItem(
                    title=title,
                    url=link,
                    category="science",
                    source=paper.get("venue") or "Semantic Scholar",
                    publisher="Semantic Scholar",
                    published_at=paper.get("publicationDate") or "",
                    authors=authors,
                    raw_snippet=(paper.get("abstract") or "")[:500],
                    doi=doi,
                    pdf_url=oa_pdf,
                    tags=["Semantic Scholar"],
                )
            )
    return items
