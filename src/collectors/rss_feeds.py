"""Coletor de feeds RSS/Atom (MDPI, Nature, Elsevier, SciELO, IJWF, GMD, LASA, NASA, Mídia Brasil & MIF)."""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import html
import re
from typing import Any
import urllib.request
import xml.etree.ElementTree as ET

from src.models import NewsItem


USER_AGENT = "QueimadasFogoNews/1.0 (+https://github.com/queimadas-news)"
TAG_RE = re.compile(r"<[^>]+>")


def _clean_html(text: str) -> str:
    if not text:
        return ""
    unescaped = html.unescape(text)
    cleaned = TAG_RE.sub(" ", unescaped)
    return re.sub(r"\s+", " ", cleaned).strip()


def _parse_date(raw: str) -> str:
    if not raw:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")
    raw = raw.strip()
    try:
        dt = parsedate_to_datetime(raw)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        pass
    m = re.search(r"(\d{4}-\d{2}-\d{2})", raw)
    if m:
        return m.group(1)
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _matches_fire_keywords(text: str, config: dict[str, Any]) -> bool:
    low = text.lower()
    kw = config.get("keywords", {})
    terms = kw.get("core_en", []) + kw.get("core_pt", []) + [
        "wildfire",
        "bushfire",
        "forest fire",
        "wildland fire",
        "biomass burning",
        "burned area",
        "active fire",
        "fire spread",
        "fire danger",
        "fuel moisture",
        "queimada",
        "incêndio florestal",
        "incendio florestal",
        "foco de calor",
        "manejo do fogo",
        "prevfogo",
        "fogo na vegetação",
        "cicatriz de fogo",
    ]
    return any(term.lower() in low for term in terms)


def parse_rss_xml(
    xml_bytes: bytes,
    feed_meta: dict[str, Any],
    config: dict[str, Any],
) -> list[NewsItem]:
    """Faz parse de RSS 2.0, RDF ou Atom em lista de NewsItem."""
    items: list[NewsItem] = []
    root = ET.fromstring(xml_bytes)

    def _find_text(elem: ET.Element, names: list[str]) -> str:
        for child in elem:
            local = child.tag.split("}")[-1].lower()
            if local in names and child.text:
                return child.text.strip()
        return ""

    def _find_link(elem: ET.Element) -> str:
        for child in elem:
            local = child.tag.split("}")[-1].lower()
            if local == "link":
                href = child.attrib.get("href")
                if href:
                    return href.strip()
                if child.text:
                    return child.text.strip()
        return ""

    nodes = [
        elem
        for elem in root.iter()
        if elem.tag.split("}")[-1].lower() in ("item", "entry")
    ]

    filter_kw = bool(feed_meta.get("filter_keywords", True))
    for node in nodes[:25]:
        title = _clean_html(_find_text(node, ["title"]))
        link = _find_link(node)
        snippet = _clean_html(_find_text(node, ["description", "summary", "content"]))
        pub_raw = _find_text(node, ["pubdate", "published", "updated", "date"])
        author = _clean_html(_find_text(node, ["author", "creator"]))

        if not title or not link:
            continue
        if filter_kw and not _matches_fire_keywords(f"{title} {snippet}", config):
            continue

        doi = ""
        m_doi = re.search(r"(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", f"{link} {snippet}")
        if m_doi:
            doi = m_doi.group(1).rstrip(".")

        items.append(
            NewsItem(
                title=title,
                url=link,
                category=feed_meta.get("category", "science"),
                source=feed_meta.get("name", "RSS"),
                publisher=feed_meta.get("publisher", ""),
                published_at=_parse_date(pub_raw),
                authors=author,
                raw_snippet=snippet[:550],
                doi=doi,
                tags=[feed_meta.get("publisher", "RSS")],
            )
        )
    return items


def collect_rss_feeds(config: dict[str, Any]) -> list[NewsItem]:
    """Percorre todos os feeds RSS configurados em config/sources.json."""
    collected: list[NewsItem] = []
    for feed_meta in config.get("rss_feeds", []):
        url = feed_meta.get("url", "").strip()
        if not url:
            continue
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=18) as resp:
                raw = resp.read()
            collected.extend(parse_rss_xml(raw, feed_meta, config))
        except Exception:
            continue
    return collected
