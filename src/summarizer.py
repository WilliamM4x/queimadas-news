"""Sumarização técnica em português (LLM opcional via Gemini/OpenAI API + fallback determinístico)."""

from __future__ import annotations

import json
import os
import re
import urllib.request

from src.models import NewsItem


def _summarize_with_gemini(item: NewsItem, api_key: str) -> str:
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    prompt = (
        "Você é editor técnico de uma newsletter pessoal sobre queimadas, modelagem do fogo e geotecnologias. "
        "Resuma o item abaixo em português do Brasil em 2 frases objetivas (máximo 55 palavras), destacando método, "
        "dados/sensores ou impacto operacional/político. Sem floreios, sem repetir o título.\n\n"
        f"Título: {item.title}\n"
        f"Fonte: {item.source} ({item.publisher})\n"
        f"Categoria: {item.category}\n"
        f"Trecho: {item.raw_snippet}\n"
    )
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    parts = data["candidates"][0]["content"]["parts"]
    return re.sub(r"\s+", " ", parts[0]["text"]).strip()


def _summarize_with_openai(item: NewsItem, api_key: str) -> str:
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    url = "https://api.openai.com/v1/chat/completions"
    body = json.dumps(
        {
            "model": model,
            "temperature": 0.2,
            "max_tokens": 120,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Você é editor técnico de uma newsletter pessoal sobre queimadas, modelagem do fogo e geotecnologias. "
                        "Resuma em português (2 frases, máx. 55 palavras), destacando método, sensores, código ou impacto."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Título: {item.title}\nFonte: {item.source}\nTrecho: {item.raw_snippet}",
                },
            ],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return re.sub(r"\s+", " ", data["choices"][0]["message"]["content"]).strip()


def _fallback_summary(item: NewsItem) -> str:
    snippet = re.sub(r"\s+", " ", item.raw_snippet or "").strip()
    if snippet:
        if len(snippet) > 260:
            cut = snippet[:257].rsplit(" ", 1)[0]
            return f"{cut}..."
        return snippet
    return f"Publicação registrada em {item.source} ({item.publisher or item.category}) em {item.published_at}."


def enrich_summaries(items: list[NewsItem]) -> list[NewsItem]:
    """Preenche resumos técnicos nos itens que ainda não possuem `summary`."""
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()

    for item in items:
        if item.summary.strip():
            continue
        if gemini_key:
            try:
                item.summary = _summarize_with_gemini(item, gemini_key)
                continue
            except Exception:
                pass
        if openai_key:
            try:
                item.summary = _summarize_with_openai(item, openai_key)
                continue
            except Exception:
                pass
        item.summary = _fallback_summary(item)
    return items
