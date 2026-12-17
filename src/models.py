"""Estruturas de dados da newsletter Queimadas & Fogo News."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
from typing import Any


CATEGORY_LABELS: dict[str, dict[str, str]] = {
    "science": {
        "title": "Artigos Científicos & Preprints",
        "subtitle": "Google Scholar, OpenAlex, Crossref, Semantic Scholar, arXiv — IEEE, Elsevier, Nature, MDPI, SciELO, IJWF e GMD",
        "badge": "Ciência & Modelagem",
    },
    "software": {
        "title": "Modelos, Softwares & Código Aberto",
        "subtitle": "WRF-SFIRE, ELMFIRE, FARSITE/FlamMap, Cell2Fire, Spark, ForeFire, TerraBrasilis e datasets",
        "badge": "Software & Código",
    },
    "remote_sensing": {
        "title": "Sensoriamento Remoto, Satélites & Grupos BR",
        "subtitle": "NASA FIRMS, GWIS/EFFIS, NOAA, USFS, VIIRS/GOES-19/MTG/FireSat + TerraBrasilis, TREES/INPE, LASA/UFRJ, CENSIPAM, IPAM, CSR/UFMG (FISC), ICMBio (CEMIF) e Fire Hub",
        "badge": "Satélites & Grupos BR",
    },
    "brazil_news": {
        "title": "Ocorrências de Fogo & Mídia no Brasil",
        "subtitle": "Cobertura da imprensa e balanços na Amazônia, Cerrado, Pantanal e demais biomas",
        "badge": "Brasil & Mídia",
    },
    "policy_mif": {
        "title": "Política Pública & Manejo Integrado do Fogo (MIF)",
        "subtitle": "PNMIF (Lei 14.944/2024), IBAMA/Prevfogo, ICMBio/CEMIF (PMIFs em UCs), Sisfogo, brigadas florestais e governança",
        "badge": "Política & MIF",
    },
    "events": {
        "title": "Eventos, Cursos, Workshops & Agenda Geo/IA/Dev",
        "subtitle": "Conferências, simpósios, encontros, escolas de verão, cursos, workshops, videoconferências e pôsteres em Fogo, Geotecnologias, Software, IA e Ciência de Dados",
        "badge": "Eventos & Cursos",
    },
}


@dataclass
class NewsItem:
    """Representa um artigo, release de software, produto orbital ou notícia curada."""

    title: str
    url: str
    category: str  # science | software | remote_sensing | brazil_news | policy_mif
    source: str
    publisher: str = ""
    published_at: str = ""  # YYYY-MM-DD
    authors: str = ""
    summary: str = ""
    raw_snippet: str = ""
    tags: list[str] = field(default_factory=list)
    doi: str = ""
    pdf_url: str = ""
    code_url: str = ""
    event_date: str = ""  # YYYY-MM-DD (obrigatório futuro para eventos/chamadas)
    update_reason: str = ""  # Preenchido apenas se item antigo teve novidade real na semana
    score: float = 0.0
    uid: str = ""

    def __post_init__(self) -> None:
        if not self.uid:
            norm = f"{self.url.strip().lower()}|{self.title.strip().lower()}"
            self.uid = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]
        if not self.published_at:
            self.published_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if self.category == "monitoring":
            self.category = "remote_sensing"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "NewsItem":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class Edition:
    """Representa uma edição completa da newsletter."""

    number: int
    date: str  # YYYY-MM-DD
    title: str
    subtitle: str
    editorial_note: str
    highlights: list[dict[str, str]]
    items: list[NewsItem]
    sources_checked: list[str] = field(default_factory=list)
    generated_at: str = ""

    def __post_init__(self) -> None:
        if not self.generated_at:
            self.generated_at = datetime.now(timezone.utc).isoformat()

    @property
    def slug(self) -> str:
        return f"edicao-{self.number:02d}"

    def items_by_category(self) -> dict[str, list[NewsItem]]:
        grouped: dict[str, list[NewsItem]] = {cat: [] for cat in CATEGORY_LABELS}
        for item in self.items:
            cat = item.category if item.category in grouped else "science"
            grouped[cat].append(item)
        return grouped

    def to_dict(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "date": self.date,
            "slug": self.slug,
            "title": self.title,
            "subtitle": self.subtitle,
            "editorial_note": self.editorial_note,
            "highlights": self.highlights,
            "sources_checked": self.sources_checked,
            "generated_at": self.generated_at,
            "items": [item.to_dict() for item in self.items],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Edition":
        items = [NewsItem.from_dict(x) for x in data.get("items", [])]
        return cls(
            number=int(data["number"]),
            date=str(data["date"]),
            title=str(data["title"]),
            subtitle=str(data.get("subtitle", "")),
            editorial_note=str(data.get("editorial_note", "")),
            highlights=list(data.get("highlights", [])),
            items=items,
            sources_checked=list(data.get("sources_checked", [])),
            generated_at=str(data.get("generated_at", "")),
        )
