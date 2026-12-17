"""Monitor de repositórios, releases e ferramentas open-source de modelagem do fogo no GitHub."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from typing import Any
import urllib.parse
import urllib.request

from src.models import NewsItem


def _gh_get_json(url: str, timeout: int = 18) -> Any:
    headers = {
        "User-Agent": "QueimadasFogoNews/1.0",
        "Accept": "application/vnd.github+json",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def collect_github(config: dict[str, Any], lookback_days: int = 14) -> list[NewsItem]:
    """Monitora releases recentes em modelos de fogo, orgs (ex.: TerraBrasilis) e novos repositórios."""
    cfg = config.get("github", {})
    if not cfg.get("enabled", True):
        return []

    cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    cutoff_iso = cutoff.strftime("%Y-%m-%d")
    items: list[NewsItem] = []

    # 1) Releases recentes nos repositórios monitorados (WRF-SFIRE, ELMFIRE, Cell2Fire, ForeFire, etc.)
    for repo in cfg.get("watched_repos", []):
        try:
            releases = _gh_get_json(f"https://api.github.com/repos/{repo}/releases?per_page=3")
        except Exception:
            releases = []

        if isinstance(releases, list):
            for rel in releases:
                pub = (rel.get("published_at") or "")[:10]
                if pub and pub >= cutoff_iso:
                    tag = rel.get("tag_name") or "release"
                    name = rel.get("name") or f"{repo} {tag}"
                    body = (rel.get("body") or "").strip().replace("\n", " ")[:450]
                    items.append(
                        NewsItem(
                            title=f"[Release] {repo} — {name}",
                            url=rel.get("html_url") or f"https://github.com/{repo}",
                            category="software",
                            source="GitHub Releases",
                            publisher=repo.split("/")[0],
                            published_at=pub,
                            raw_snippet=body or f"Nova release {tag} publicada no repositório {repo}.",
                            code_url=f"https://github.com/{repo}",
                            tags=["GitHub", "Release", repo.split("/")[-1]],
                        )
                    )

    # 2) Organizações monitoradas (TerraBrasilis, OpenWFM, Fire2A)
    for org in cfg.get("watched_orgs", []):
        try:
            repos = _gh_get_json(f"https://api.github.com/orgs/{org}/repos?sort=pushed&per_page=5")
        except Exception:
            continue
        if not isinstance(repos, list):
            continue
        for r in repos:
            pushed = (r.get("pushed_at") or "")[:10]
            if pushed and pushed >= cutoff_iso:
                full = r.get("full_name", "")
                desc = (r.get("description") or "Atualização recente de código.").strip()
                items.append(
                    NewsItem(
                        title=f"[Org {org}] {full}",
                        url=r.get("html_url", ""),
                        category="software",
                        source="GitHub Orgs",
                        publisher=org,
                        published_at=pushed,
                        raw_snippet=f"{desc} (Linguagem: {r.get('language') or 'N/A'}, ⭐ {r.get('stargazers_count', 0)})",
                        code_url=r.get("html_url", ""),
                        tags=["GitHub", org],
                    )
                )

    # 3) Descoberta de repositórios recentes sobre modelagem de fogo / detecção / datasets
    for q in cfg.get("search_queries", []):
        params = urllib.parse.urlencode(
            {
                "q": f"{q} pushed:>={cutoff_iso}",
                "sort": "stars",
                "order": "desc",
                "per_page": "5",
            }
        )
        try:
            res = _gh_get_json(f"https://api.github.com/search/repositories?{params}")
        except Exception:
            continue
        for r in res.get("items", []):
            full = r.get("full_name", "")
            html_url = r.get("html_url", "")
            if not full or not html_url:
                continue
            desc = (r.get("description") or "").strip()
            pushed = (r.get("pushed_at") or "")[:10]
            items.append(
                NewsItem(
                    title=f"{full}: {desc[:90]}" if desc else full,
                    url=html_url,
                    category="software",
                    source="GitHub Search",
                    publisher=full.split("/")[0],
                    published_at=pushed,
                    raw_snippet=f"{desc} (Linguagem: {r.get('language') or 'N/A'} | ⭐ {r.get('stargazers_count', 0)})",
                    code_url=html_url,
                    tags=["GitHub", "Open-Source"],
                )
            )
    return items
