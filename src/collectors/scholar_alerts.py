"""Integração ampla com o Google Scholar (sem restrição de revistas, sem scraping/CAPTCHA).

Suporta duas modalidades complementares:
1. Google Scholar Alerts via IMAP (100% gratuito e oficial):
   - Crie alertas no Google Scholar para termos amplos (ex.: "wildfire spread", "queimadas",
     "manejo integrado do fogo", "fuel moisture") e direcione para a pasta/label GoogleScholarAlerts.
   - Configure SCHOLAR_IMAP_HOST, SCHOLAR_IMAP_USER e SCHOLAR_IMAP_PASS.
2. SerpAPI Google Scholar (opcional, se SERPAPI_API_KEY estiver definida):
   - Consulta ampla direta no índice do Google Scholar ordenada por data (scisbd=1),
     trazendo artigos de qualquer periódico, congresso, tese ou repositório.
"""

from __future__ import annotations

from datetime import datetime, timezone
import email
import html
import imaplib
import json
import os
import re
from typing import Any
import urllib.parse
import urllib.request

from src.models import NewsItem


LINK_RE = re.compile(
    r'<a[^>]+href="(https://scholar\.google\.[^"]*scholar_url\?url=([^"&]+)[^"]*)"[^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
TAG_RE = re.compile(r"<[^>]+>")


def parse_scholar_alert_html(raw_html: str, published_at: str = "") -> list[NewsItem]:
    """Extrai artigos de um e-mail HTML oficial do Google Scholar Alerts."""
    items: list[NewsItem] = []
    pub_date = published_at or datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for match in LINK_RE.finditer(raw_html):
        encoded_target = match.group(2)
        raw_title = match.group(3)
        target_url = urllib.parse.unquote(encoded_target).strip()
        title = re.sub(r"\s+", " ", TAG_RE.sub(" ", html.unescape(raw_title))).strip()
        if not title or len(title) < 10 or not target_url.startswith("http"):
            continue
        items.append(
            NewsItem(
                title=title,
                url=target_url,
                category="science",
                source="Google Scholar Alerts",
                publisher="Google Scholar",
                published_at=pub_date,
                raw_snippet="Detectado em busca ampla via alerta oficial do Google Scholar.",
                tags=["Google Scholar"],
            )
        )
    return items


def collect_scholar_serpapi(config: dict[str, Any]) -> list[NewsItem]:
    """Consulta opcional no Google Scholar via SerpAPI (ativada apenas com SERPAPI_API_KEY)."""
    api_key = os.environ.get("SERPAPI_API_KEY", "").strip()
    if not api_key:
        return []

    cfg = config.get("scholar_alerts", {})
    queries = cfg.get("serpapi_queries", [])
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    items: list[NewsItem] = []

    for q in queries:
        params = urllib.parse.urlencode(
            {
                "engine": "google_scholar",
                "q": q,
                "scisbd": "1",  # Ordena pelos mais recentes (último ano / recentes)
                "num": "8",
                "api_key": api_key,
            }
        )
        url = f"https://serpapi.com/search.json?{params}"
        req = urllib.request.Request(url, headers={"User-Agent": "QueimadasFogoNews/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception:
            continue

        for res in payload.get("organic_results", []):
            title = (res.get("title") or "").strip()
            link = (res.get("link") or "").strip()
            if not title or not link:
                continue
            pub_info = (res.get("publication_info") or {}).get("summary", "")
            pdf_url = ""
            for rsrc in res.get("resources") or []:
                if (rsrc.get("file_format") or "").upper() == "PDF" and rsrc.get("link"):
                    pdf_url = rsrc["link"]
                    break
            items.append(
                NewsItem(
                    title=title,
                    url=link,
                    category="science",
                    source="Google Scholar (Busca Ampla)",
                    publisher="Google Scholar",
                    published_at=today,
                    authors=pub_info[:140],
                    raw_snippet=(res.get("snippet") or "")[:500],
                    pdf_url=pdf_url,
                    tags=["Google Scholar", "Busca Ampla"],
                )
            )
    return items


def collect_scholar_alerts(config: dict[str, Any]) -> list[NewsItem]:
    """Coleta Google Scholar via IMAP (Alerts oficiais) e/ou SerpAPI se configurados."""
    items: list[NewsItem] = []
    items.extend(collect_scholar_serpapi(config))

    cfg = config.get("scholar_alerts", {})
    host = os.environ.get("SCHOLAR_IMAP_HOST", "").strip()
    user = os.environ.get("SCHOLAR_IMAP_USER", "").strip()
    password = os.environ.get("SCHOLAR_IMAP_PASS", "").strip()

    if not (host and user and password):
        return items

    folder = os.environ.get("SCHOLAR_IMAP_FOLDER", cfg.get("imap_folder", "INBOX"))
    sender = cfg.get("sender_filter", "scholaralerts-noreply@google.com")

    try:
        conn = imaplib.IMAP4_SSL(host)
        conn.login(user, password)
        conn.select(folder, readonly=True)
        _, data = conn.search(None, f'(FROM "{sender}")')
        msg_ids = (data[0].split() if data and data[0] else [])[-15:]
        for msg_id in msg_ids:
            _, msg_data = conn.fetch(msg_id, "(RFC822)")
            if not msg_data or not isinstance(msg_data[0], tuple):
                continue
            msg = email.message_from_bytes(msg_data[0][1])
            html_body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/html":
                        payload = part.get_payload(decode=True)
                        if payload:
                            html_body = payload.decode("utf-8", errors="replace")
                            break
            else:
                payload = msg.get_payload(decode=True)
                if payload:
                    html_body = payload.decode("utf-8", errors="replace")
            if html_body:
                items.extend(parse_scholar_alert_html(html_body))
        conn.logout()
    except Exception:
        return items

    return items
