"""Testes unitários e de integração do pipeline Queimadas & Fogo News."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from src.collectors.arxiv import parse_arxiv_xml
from src.collectors.rss_feeds import parse_rss_xml
from src.collectors.scholar_alerts import parse_scholar_alert_html
from src.curator import curate_items, load_seen_state, mark_items_as_seen, score_item
from src.models import NewsItem
from src.pipeline import (
    build_edition_subtitle,
    collect_active_events_from_latest_edition,
    load_config,
    run_pipeline,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = PROJECT_ROOT / "config" / "sources.json"
SEED_PATH = PROJECT_ROOT / "data" / "seed_edition_00.json"


class TestNewsletterPipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_config(CONFIG_PATH)

    def test_parse_rss_xml_filters_keywords(self) -> None:
        sample_rss = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>MDPI Fire</title>
          <item>
            <title>Deep learning wildfire spread modeling with VIIRS data</title>
            <link>https://www.mdpi.com/2571-6255/9/12/571</link>
            <description>DOI: 10.3390/fire9120571 Active fire spread and fuel moisture evaluation.</description>
            <pubDate>Tue, 15 Dec 2026 08:00:00 +0000</pubDate>
          </item>
          <item>
            <title>Unrelated article about astronomy</title>
            <link>https://example.org/astro</link>
            <description>Exoplanet spectroscopy.</description>
          </item>
        </channel></rss>"""
        items = parse_rss_xml(
            sample_rss,
            {"name": "MDPI Fire", "publisher": "MDPI", "category": "science", "filter_keywords": True},
            self.config,
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].doi, "10.3390/fire9120571")
        self.assertEqual(items[0].published_at, "2026-12-15")

    def test_parse_arxiv_xml_extracts_pdf_and_github(self) -> None:
        sample_atom = b"""<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <id>https://arxiv.org/abs/2612.00001</id>
            <published>2026-12-16T10:00:00Z</published>
            <title>Neural Data Assimilation for Wildfire Spread</title>
            <summary>We fuse GOES-19 active fires with WRF-SFIRE. Code at https://github.com/example/fire-da.</summary>
            <author><name>Ana Silva</name></author>
          </entry>
        </feed>"""
        items = parse_arxiv_xml(sample_atom)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].pdf_url, "https://arxiv.org/pdf/2612.00001")
        self.assertEqual(items[0].code_url, "https://github.com/example/fire-da")

    def test_parse_scholar_alert_html(self) -> None:
        sample_html = (
            '<a href="https://scholar.google.com/scholar_url?url=https%3A%2F%2Fdoi.org%2F10.1016%2Fj.rse.2026.115999&amp;hl=pt">'
            "<b>Active fire tracking with GOES-19 and VIIRS over Cerrado</b></a>"
        )
        items = parse_scholar_alert_html(sample_html, published_at="2026-12-17")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].url, "https://doi.org/10.1016/j.rse.2026.115999")
        self.assertIn("GOES-19", items[0].title)

    def test_strict_freshness_rejects_stale_items_without_update_reason(self) -> None:
        state = {"seen_uids": [], "seen_urls": [], "seen_dois": [], "seen_titles": [], "last_edition_number": 0}
        fresh = NewsItem(
            title="WRF-FIRE sensitivity Dec 2026",
            url="https://www.mdpi.com/2571-6255/9/12/571",
            category="science",
            source="MDPI Fire",
            publisher="MDPI",
            published_at="2026-12-15",
        )
        stale_no_reason = NewsItem(
            title="Old paper from May 2026",
            url="https://example.org/old-paper",
            category="science",
            source="Old Journal",
            publisher="Elsevier",
            published_at="2026-05-10",
        )
        older_with_weekly_update = NewsItem(
            title="Nature wildfire risk study with new Dec 15 policy release",
            url="https://doi.org/10.1038/s41467-026-78904-z",
            category="science",
            source="Nature Communications",
            publisher="Nature Portfolio",
            published_at="2026-11-03",
            update_reason="Nova nota técnica e dados de custo de mitigação divulgados em 15/12/2026.",
        )
        selected = curate_items(
            [fresh, stale_no_reason, older_with_weekly_update],
            self.config,
            state,
            reference_date="2026-12-17",
        )
        titles = {i.title for i in selected}
        self.assertIn(fresh.title, titles)
        self.assertNotIn(stale_no_reason.title, titles)
        self.assertIn(older_with_weekly_update.title, titles)

    def test_past_events_are_automatically_filtered_out(self) -> None:
        state = {"seen_uids": [], "seen_urls": [], "seen_dois": [], "seen_titles": [], "last_edition_number": 0}
        past_event = NewsItem(
            title="GEOINFO 2026 (já encerrado)",
            url="https://geoinfobr.github.io/",
            category="events",
            source="GEOINFO",
            published_at="2026-12-15",
            event_date="2026-11-20",
        )
        future_event = NewsItem(
            title="XXII SBSR 2027 — Fortaleza (CE)",
            url="https://www.sbsr.com.br/sbsr-2027/page/8162-inicio",
            category="events",
            source="INPE / SBSR",
            published_at="2026-12-10",
            event_date="2027-04-25",
        )
        selected = curate_items([past_event, future_event], self.config, state, reference_date="2026-12-17")
        self.assertEqual([i.title for i in selected], [future_event.title])

    def test_deduplication_across_editions(self) -> None:
        state = {"seen_uids": [], "seen_urls": [], "seen_dois": [], "seen_titles": [], "last_edition_number": 0}
        a = NewsItem(
            title="WRF-SFIRE assimilation",
            url="https://doi.org/10.1016/j.rse.2026.001",
            category="science",
            source="RSE",
            publisher="Elsevier",
            published_at="2026-12-16",
            doi="10.1016/j.rse.2026.001",
        )
        b = NewsItem(
            title="WRF-SFIRE assimilation duplicate",
            url="https://sciencedirect.com/other",
            category="science",
            source="RSE",
            publisher="Elsevier",
            published_at="2026-12-16",
            doi="10.1016/j.rse.2026.001",
        )
        first = curate_items([a, b], self.config, state, reference_date="2026-12-17")
        self.assertEqual(len(first), 1)
        mark_items_as_seen(first, state, 1)

        second = curate_items([a], self.config, state, reference_date="2026-12-17")
        self.assertEqual(len(second), 0)

    def test_topical_precision_and_near_duplicate_collapsing(self) -> None:
        state = {"seen_uids": [], "seen_urls": [], "seen_dois": [], "seen_titles": [], "last_edition_number": 0}
        offtopic = NewsItem(
            title="Assessing Technical Efficiency of Public Hospitals in Cameroon",
            url="https://example.org/hospitals",
            category="science",
            source="Journal of Humanities",
            published_at="2026-12-17",
        )
        industrial_noise = NewsItem(
            title="Lithium-ion battery module thermal runaway and flame retardancy",
            url="https://example.org/battery",
            category="science",
            source="Materials",
            published_at="2026-12-17",
        )
        valid_1 = NewsItem(
            title="Câmara aprova projeto que regulamenta profissão de brigadista florestal - Portal da Câmara",
            url="https://camara.leg.br/noticias/brigadista",
            category="policy_mif",
            source="Portal da Câmara",
            published_at="2026-12-17",
        )
        valid_dup = NewsItem(
            title="Câmara aprova projeto que regulamenta profissão de brigadista florestal - Jornal Local",
            url="https://jornallocal.example/brigadista",
            category="policy_mif",
            source="Jornal Local",
            published_at="2026-12-17",
        )
        selected = curate_items(
            [offtopic, industrial_noise, valid_1, valid_dup],
            self.config,
            state,
            reference_date="2026-12-17",
        )
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0].url, valid_1.url)

    def test_event_format_keywords_matching(self) -> None:
        state = {"seen_uids": [], "seen_urls": [], "seen_dois": [], "seen_titles": [], "last_edition_number": 0}
        geo_poster = NewsItem(
            title="Simpósio de Geotecnologias abre chamada para Apresentação Oral e Pôster",
            url="https://example.org/simposio-geo",
            category="events",
            source="Agenda Geo",
            published_at="2026-12-16",
            event_date="2027-05-10",
        )
        fire_meeting = NewsItem(
            title="Videoconferência e Reunião técnica sobre Manejo Integrado do Fogo",
            url="https://example.org/videoconf-mif",
            category="events",
            source="Agenda Fogo",
            published_at="2026-12-16",
            event_date="2027-01-20",
        )
        ai_summer_school = NewsItem(
            title="Escola de Verão em Inteligência Artificial e Ciência de Dados abre inscrições",
            url="https://example.org/escola-verao-ia",
            category="events",
            source="Agenda IA",
            published_at="2026-12-16",
            event_date="2027-02-01",
        )
        dev_workshop = NewsItem(
            title="Workshop e Curso prático de Desenvolvimento de Software e Engenharia de Dados",
            url="https://example.org/workshop-dev",
            category="events",
            source="Agenda Dev",
            published_at="2026-12-16",
            event_date="2027-03-10",
        )
        ia_course = NewsItem(
            title="Curso intensivo de IA aplicada a mapas de risco",
            url="https://example.org/curso-ia",
            category="events",
            source="Agenda IA",
            published_at="2026-12-16",
            event_date="2027-02-15",
        )
        unrelated_meeting = NewsItem(
            title="Curso de economia doméstica e finanças pessoais",
            url="https://example.org/curso-economia",
            category="events",
            source="Agenda Geral",
            published_at="2026-12-16",
            event_date="2027-01-20",
        )
        selected = curate_items(
            [geo_poster, fire_meeting, ai_summer_school, dev_workshop, ia_course, unrelated_meeting],
            self.config,
            state,
            reference_date="2026-12-17",
        )
        titles = {i.title for i in selected}
        self.assertIn(geo_poster.title, titles)
        self.assertIn(fire_meeting.title, titles)
        self.assertIn(ai_summer_school.title, titles)
        self.assertIn(dev_workshop.title, titles)
        self.assertIn(ia_course.title, titles)
        self.assertNotIn(unrelated_meeting.title, titles)

    def test_ieee_priority_publisher_scoring(self) -> None:
        ieee_paper = NewsItem(
            title="Active wildfire detection with VIIRS and deep learning",
            url="https://ieeexplore.ieee.org/document/9999999",
            category="science",
            source="IEEE Transactions on Geoscience and Remote Sensing",
            publisher="IEEE",
            published_at="2026-12-16",
        )
        generic_paper = NewsItem(
            title="Active wildfire detection with VIIRS and deep learning",
            url="https://example.org/paper",
            category="science",
            source="Journal of Example Studies",
            publisher="Generic Press",
            published_at="2026-12-16",
        )
        self.assertGreater(
            score_item(ieee_paper, self.config),
            score_item(generic_paper, self.config),
        )
        self.assertIn("IEEE", self.config["openalex"]["priority_publishers"])
        self.assertIn("0196-2892", self.config["crossref"]["priority_issns"])

    def test_adherent_keywords_boost_and_domain_matching(self) -> None:
        state = load_seen_state(Path("/nonexistent/seen.json"))
        items = [
            NewsItem(
                title="Novo modelo de fogo baseado em física para vegetação tropical",
                url="https://example.org/modelo-fogo",
                category="science",
                source="Journal X",
                published_at="2026-12-16",
            ),
            NewsItem(
                title="Mapeamento de cicatrizes de fogo com satélites e sensoriamento remoto",
                url="https://example.org/cicatrizes-satelite",
                category="remote_sensing",
                source="Portal Geo",
                published_at="2026-12-16",
            ),
            NewsItem(
                title="Análise de eventos de fogo extremos no Cerrado em 2026",
                url="https://example.org/eventos-fogo",
                category="science",
                source="Journal Y",
                published_at="2026-12-16",
            ),
        ]
        selected = curate_items(items, self.config, state, reference_date="2026-12-17")
        self.assertEqual(len(selected), 3)
        by_url = {i.url: i for i in selected}
        self.assertGreater(by_url["https://example.org/cicatrizes-satelite"].score, 10.0)

    def test_end_to_end_seed_generation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            state_path = tmp_path / "seen.json"
            out_dir = tmp_path / "docs"
            res = run_pipeline(
                config_path=CONFIG_PATH,
                state_path=state_path,
                output_dir=out_dir,
                mode="seed",
                seed_file=SEED_PATH,
                send_email=False,
                dry_run=False,
            )
            self.assertEqual(res["edition_number"], 0)
            self.assertGreaterEqual(res["item_count"], 15)
            self.assertTrue((out_dir / "index.html").exists())
            self.assertTrue((out_dir / "feed.xml").exists())
            self.assertTrue((out_dir / "editions" / "edicao-00-email.html").exists())
            self.assertTrue(state_path.exists())
            saved_state = load_seen_state(state_path)
            self.assertEqual(len(saved_state["seen_uids"]), res["item_count"])
            html_content = (out_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn("renderPaginationControls", html_content)
            self.assertIn("pageSizeSelect", html_content)
            self.assertIn("DEFAULT_PAGE_SIZE = 6", html_content)
            self.assertIn("rank-pill", html_content)
            self.assertIn(
                "Somente novidades da semana (10 a 17/12/2026), atualizações com justificativa explícita e próximos eventos/chamadas com datas futuras",
                html_content,
            )

    def test_standardized_weekly_subtitle_format(self) -> None:
        self.assertEqual(
            build_edition_subtitle("2026-12-17", window_days=7),
            "Somente novidades da semana (10 a 17/12/2026), atualizações com justificativa explícita e próximos eventos/chamadas com datas futuras",
        )
        self.assertEqual(
            build_edition_subtitle("2026-12-03", window_days=7),
            "Somente novidades da semana (26/11 a 03/12/2026), atualizações com justificativa explícita e próximos eventos/chamadas com datas futuras",
        )
        self.assertEqual(
            build_edition_subtitle("2027-01-04", window_days=7),
            "Somente novidades da semana (28/12/2026 a 04/01/2027), atualizações com justificativa explícita e próximos eventos/chamadas com datas futuras",
        )

    def test_active_future_events_persist_until_event_date_passes(self) -> None:
        state = {"seen_uids": [], "seen_urls": [], "seen_dois": [], "seen_titles": [], "last_edition_number": 0}
        ev = NewsItem(
            title="XXII SBSR 2027 (INPE) — Simpósio Brasileiro de Sensoriamento Remoto",
            url="https://www.sbsr.com.br/sbsr-2027/page/8162-inicio",
            category="events",
            source="INPE / SBSR 2027",
            published_at="2026-12-15",
            event_date="2027-04-25",
        )
        first_run = curate_items([ev], self.config, state, reference_date="2026-12-17")
        self.assertEqual(len(first_run), 1)
        mark_items_as_seen(first_run, state, edition_number=1)

        # Na edição seguinte antes do evento, o lembrete futuro continua aparecendo
        next_run_before = curate_items([ev], self.config, state, reference_date="2026-12-22")
        self.assertEqual(len(next_run_before), 1)

        # Após a data do evento, desaparece automaticamente
        after_event = curate_items([ev], self.config, state, reference_date="2027-05-01")
        self.assertEqual(len(after_event), 0)

    def test_carry_forward_future_events_from_previous_edition(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            state_path = tmp_path / "seen.json"
            out_dir = tmp_path / "docs"
            run_pipeline(
                config_path=CONFIG_PATH,
                state_path=state_path,
                output_dir=out_dir,
                mode="seed",
                seed_file=SEED_PATH,
                send_email=False,
                dry_run=False,
            )
            # Em 20/12/2026, todos os 4 eventos futuros continuam ativos na agenda
            carried_dec = collect_active_events_from_latest_edition(out_dir, "2026-12-20")
            self.assertEqual(len(carried_dec), 4)
            # Em 02/01/2027, a chamada MDPI (prazo 31/12/2026) expirou e restam os 3 eventos de 2027
            carried_jan = collect_active_events_from_latest_edition(out_dir, "2027-01-02")
            self.assertEqual(len(carried_jan), 3)


if __name__ == "__main__":
    unittest.main()
