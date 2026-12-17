"""Coletor oficial da API Atom do arXiv para modelagem de fogo, ML/DL e assimilação de dados."""

from __future__ import annotations

import re
from typing import Any
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from src.models import NewsItem


ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}
USER_AGENT = "QueimadasFogoNews/1.0 (+https://github.com/queimadas-news)"


def parse_arxiv_xml(xml_bytes: bytes) -> list[NewsItem]:
    """Faz parse da resposta Atom da API do arXiv."""
    root = ET.fromstring(xml_bytes)
    items: list[NewsItem] = []

    for entry in root.findall("atom:entry", ATOM_NS):
        title_el = entry.find("atom:title", ATOM_NS)
        id_el = entry.find("atom:id", ATOM_NS)
        summary_el = entry.find("atom:summary", ATOM_NS)
        pub_el = entry.find("atom:published", ATOM_NS)

        title = re.sub(r"\s+", " ", (title_el.text or "")).strip() if title_el is not None else ""
        abs_url = (id_el.text or "").strip() if id_el is not None else ""
        summary = re.sub(r"\s+", " ", (summary_el.text or "")).strip() if summary_el is not None else ""
        published_at = (pub_el.text or "")[:10] if pub_el is not None else ""

        if not title or not abs_url:
            continue

        authors_list = [
            (a.find("atom:name", ATOM_NS).text or "").strip()
            for a in entry.findall("atom:author", ATOM_NS)
            if a.find("atom:name", ATOM_NS) is not None
        ]
        authors = ", ".join(authors_list[:4])
        if len(authors_list) > 4:
            authors += " et al."

        pdf_url = abs_url.replace("/abs/", "/pdf/") if "/abs/" in abs_url else ""
        code_match = re.search(r"(https?://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", summary)
        code_url = code_match.group(1).rstrip(".,)") if code_match else ""

        items.append(
            NewsItem(
                title=title,
                url=abs_url,
                category="science",
                source="arXiv",
                publisher="arXiv",
                published_at=published_at,
                authors=authors,
                raw_snippet=summary[:550],
                pdf_url=pdf_url,
                code_url=code_url,
                tags=["arXiv", "Preprint"],
            )
        )
    return items


def collect_arxiv(config: dict[str, Any]) -> list[NewsItem]:
    """Consulta a API pública do arXiv ordenada por data de submissão."""
    cfg = config.get("arxiv", {})
    if not cfg.get("enabled", True):
        return []

    params = urllib.parse.urlencode(
        {
            "search_query": cfg.get("query", "all:wildfire"),
            "sortBy": "submittedDate",
            "sortOrder": "descending",
            "max_results": str(cfg.get("max_results", 20)),
        }
    )
    url = f"https://export.arxiv.org/api/query?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return parse_arxiv_xml(resp.read())
    except Exception:
        return []
