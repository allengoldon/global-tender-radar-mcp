"""Unit tests for UK FTS / World Bank parsing, PII scrubbing, scoring, dedup, and RadarEngine."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from src.engine import (
    RadarEngine,
    deduplicate_notices,
    score_and_classify_notice,
)
from src.fetcher import FetchError
from src.models import RadarConfig
from src.sources import (
    build_uk_fts_initial_url,
    extract_world_bank_items,
    match_and_filter_notice,
    parse_uk_fts_release,
    parse_world_bank_notice,
)

FIXED_NOW = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc)


def _sample_uk_release(
    release_id: str = "114851-2026",
    ocid: str = "ocds-h6vhtk-07c901",
    title: str = "Cloud Data & Software Platform",
    amount: float = 2_500_000.0,
    end_date: str = "2026-12-20T17:00:00Z",
    tag: List[str] = None,
) -> Dict[str, Any]:
    return {
        "ocid": ocid,
        "id": release_id,
        "date": "2026-12-04T14:30:52Z",
        "tag": tag or ["tender"],
        "language": "en",
        "buyer": {"id": "GB-FTS-1001", "name": "NHS Digital Transformation Directorate"},
        "parties": [
            {
                "id": "GB-FTS-1001",
                "name": "NHS Digital Transformation Directorate",
                "roles": ["buyer"],
                "address": {
                    "locality": "Leeds",
                    "region": "UKE",
                    "countryName": "United Kingdom",
                },
                "contactPoint": {
                    "name": "Jane Doe",
                    "email": "jane.doe@example.gov.uk",
                    "telephone": "+44 20 7946 0999",
                },
            }
        ],
        "tender": {
            "id": "NHS-CLOUD-2026",
            "title": title,
            "status": "active",
            "description": (
                "Enterprise cloud software modernization and analytics platform. "
                "Send queries to procurement.lead@example.gov.uk or +44 20 7946 0111."
            ),
            "value": {"amount": amount, "currency": "GBP"},
            "mainProcurementCategory": "services",
            "procurementMethod": "open",
            "procurementMethodDetails": "Open procedure",
            "classification": {
                "scheme": "CPV",
                "id": "72200000",
                "description": "Software programming and consultancy services",
            },
            "tenderPeriod": {"endDate": end_date},
        },
    }


def _sample_wb_notice(
    notice_id: str = "OP00484216",
    notice_type: str = "Request for Expression of Interest",
    description: str = "Cloud-native SOE digital software platform implementation",
    deadline: str = "2026-12-18T00:00:00Z",
    country: str = "Uzbekistan",
) -> Dict[str, Any]:
    return {
        "id": notice_id,
        "notice_type": notice_type,
        "noticedate": "01-Dec-2026",
        "submission_date": "2026-12-01T00:00:00Z",
        "submission_deadline_date": deadline,
        "submission_deadline_time": "18:00",
        "notice_lang_name": "English",
        "notice_status": "Published",
        "project_ctry_name": country,
        "project_id": "P516122",
        "project_name": "Digital Public Finance Modernization Project",
        "bid_reference_no": "MEF-SOE-SW-4",
        "bid_description": description,
        "procurement_group": "CS",
        "procurement_method_code": "QCBS",
        "procurement_method_name": "Quality And Cost-Based Selection",
        "contact_organization": "Ministry of Economy and Finance PIU",
        "contact_name": "Alexey PersonalName",
        "contact_email": "private.person@example.org",
        "contact_phone_no": "+998 71 202 3113",
        "contact_ctry_name": country,
        "notice_text": (
            "<p>Consulting firm to design cloud software architecture. "
            "Contact: private.person@example.org or +998-71-202-3113.</p>"
        ),
    }


class _StubFetcher:
    def __init__(self, responses: Dict[str, Any]) -> None:
        self._responses = responses
        self.urls: List[str] = []

    def get_json(self, url: str) -> Any:
        self.urls.append(url)
        for prefix, outcome in self._responses.items():
            if prefix in url:
                if isinstance(outcome, Exception):
                    raise outcome
                if isinstance(outcome, list):
                    return outcome.pop(0)
                return outcome
        return {}


class TestSourcesAndEngine(unittest.TestCase):
    def test_uk_fts_parser_and_zero_pii(self) -> None:
        notice = parse_uk_fts_release(_sample_uk_release())
        self.assertIsNotNone(notice)
        assert notice is not None
        self.assertEqual(notice.source, "uk_fts")
        self.assertEqual(notice.notice_id, "114851-2026")
        self.assertEqual(notice.estimated_value, 2_500_000.0)
        self.assertEqual(notice.currency, "GBP")
        self.assertEqual(notice.country, "United Kingdom")
        self.assertEqual(notice.deadline_date, "2026-12-20T17:00:00Z")
        self.assertIn("72200000", notice.cpv_codes[0])
        self.assertEqual(
            notice.notice_url,
            "https://www.find-tender.service.gov.uk/Notice/114851-2026",
        )
        # Zero PII leaked from contactPoint or description
        serialized = str(notice.to_dict())
        self.assertNotIn("jane.doe@example.gov.uk", serialized)
        self.assertNotIn("Jane Doe", serialized)
        self.assertNotIn("procurement.lead@example.gov.uk", serialized)
        self.assertIn("[REDACTED_EMAIL]", notice.summary)

    def test_world_bank_parser_and_zero_pii(self) -> None:
        notice = parse_world_bank_notice(_sample_wb_notice())
        self.assertIsNotNone(notice)
        assert notice is not None
        self.assertEqual(notice.source, "world_bank")
        self.assertEqual(notice.stage, "tender")
        self.assertEqual(notice.procurement_category, "consulting")
        self.assertEqual(notice.buyer_name, "Ministry of Economy and Finance PIU")
        self.assertEqual(notice.deadline_date, "2026-12-18T18:00:00Z")
        self.assertEqual(
            notice.notice_url,
            "https://projects.worldbank.org/en/projects-operations/procurement-detail/OP00484216",
        )
        # Zero PII leaked from personal contact fields or HTML notice_text
        serialized = str(notice.to_dict())
        self.assertNotIn("Alexey PersonalName", serialized)
        self.assertNotIn("private.person@example.org", serialized)
        self.assertNotIn("<p>", notice.summary)
        self.assertIn("[REDACTED_EMAIL]", notice.summary)

        # Contract Award maps to stage="award"
        award = parse_world_bank_notice(
            _sample_wb_notice(notice_id="OP999", notice_type="Contract Award", deadline="")
        )
        assert award is not None
        self.assertEqual(award.stage, "award")

    def test_filters_scoring_and_deduplication(self) -> None:
        cfg = RadarConfig.from_input(
            {
                "query": "software",
                "keywords": ["software", "cloud"],
                "countries": ["UK"],
                "minValueAmount": 1_000_000,
                "onlyOpen": True,
            }
        )
        uk_ok = parse_uk_fts_release(_sample_uk_release())
        uk_expired = parse_uk_fts_release(
            _sample_uk_release(release_id="111-2026", end_date="2026-12-01")
        )
        wb_uz = parse_world_bank_notice(_sample_wb_notice())
        assert uk_ok and uk_expired and wb_uz

        ok1, kws1 = match_and_filter_notice(uk_ok, cfg, FIXED_NOW)
        self.assertTrue(ok1)
        self.assertIn("software", kws1)
        self.assertIn("cloud", kws1)

        # Expired notice filtered out by onlyOpen
        ok2, _ = match_and_filter_notice(uk_expired, cfg, FIXED_NOW)
        self.assertFalse(ok2)

        # Uzbekistan filtered out by countries=["UK"]
        ok3, _ = match_and_filter_notice(wb_uz, cfg, FIXED_NOW)
        self.assertFalse(ok3)

        # Scoring & near-duplicate collapse (same buyer + title + deadline day, different OCID)
        uk_ok.matched_keywords = kws1
        score_and_classify_notice(uk_ok, cfg.search_terms, FIXED_NOW)
        self.assertEqual(uk_ok.urgency_tier, "high")  # 14 days left -> high (8-21d)
        self.assertGreater(uk_ok.priority_score, 75.0)

        dup = parse_uk_fts_release(
            _sample_uk_release(release_id="114852-2026", ocid="ocds-h6vhtk-07c902")
        )
        assert dup is not None
        dup.matched_keywords = kws1
        score_and_classify_notice(dup, cfg.search_terms, FIXED_NOW)
        deduped, removed = deduplicate_notices([uk_ok, dup])
        self.assertEqual(len(deduped), 1)
        self.assertEqual(removed, 1)

    def test_engine_end_to_end_and_partial_degradation(self) -> None:
        uk_payload = {
            "releases": [
                _sample_uk_release(release_id="114851-2026"),
                _sample_uk_release(
                    release_id="114852-2026", ocid="ocds-h6vhtk-dup"
                ),  # near-duplicate
            ],
            "links": {},
        }
        wb_payload = {
            "procnotices": [
                _sample_wb_notice(notice_id="OP00484216"),
                _sample_wb_notice(
                    notice_id="OP00484999",
                    notice_type="Contract Award",
                    deadline="",
                ),
            ]
        }
        fetcher = _StubFetcher(
            {
                "find-tender.service.gov.uk": [uk_payload],
                "search.worldbank.org": [wb_payload],
            }
        )
        engine = RadarEngine(fetcher=fetcher, now_provider=lambda: FIXED_NOW)
        cfg = RadarConfig.from_input(
            {
                "query": "software",
                "keywords": ["software", "cloud"],
                "maxPagesPerSource": 2,
                "maxOutputItems": 10,
            }
        )
        res = engine.run(cfg)
        self.assertEqual(res.total_scanned, 4)
        self.assertEqual(res.duplicates_removed, 1)
        self.assertEqual(res.total_returned, 2)  # 1 UK + 1 WB (award filtered out)
        self.assertFalse(res.budget_stopped)
        # UK notice with GBP 2.5M value should outrank undisclosed WB notice
        self.assertEqual(res.tenders[0].source, "uk_fts")
        self.assertEqual(res.tenders[1].source, "world_bank")
        self.assertIn("# Global Public Procurement & Tender Radar Brief", res.markdown_brief)
        self.assertIn("NHS Digital Transformation Directorate", res.markdown_brief)
        # Billing: start ($0.005) + 2 API pages ($0.020) + 2 notices ($0.006) = $0.031
        self.assertEqual(res.billing["total_micro_usd"], 31_000)

        # Partial degradation: UK fails with FetchError, World Bank still succeeds
        degraded_fetcher = _StubFetcher(
            {
                "find-tender.service.gov.uk": FetchError("HTTP 503 upstream"),
                "search.worldbank.org": [wb_payload],
            }
        )
        degraded_engine = RadarEngine(
            fetcher=degraded_fetcher, now_provider=lambda: FIXED_NOW
        )
        degraded_res = degraded_engine.run(cfg)
        self.assertEqual(degraded_res.total_returned, 1)
        self.assertEqual(degraded_res.source_stats[0].status, "error")
        self.assertEqual(degraded_res.source_stats[1].status, "ok")
        # Failed UK FTS fetch must not be charged as tender-source-query
        self.assertEqual(degraded_res.billing["events"]["tender-source-query"], 1)

    def test_uk_single_stage_url_deep_text_match_and_budget_stop(self) -> None:
        cfg = RadarConfig.from_input({"query": "software", "stages": ["tender", "planning"]})
        uk_url = build_uk_fts_initial_url(cfg, FIXED_NOW)
        self.assertIn("stages=tender", uk_url)
        self.assertNotIn("tender%2Cplanning", uk_url)

        # Keyword appearing beyond 480-char summary truncation still matches full text
        long_wb = _sample_wb_notice(
            notice_id="OP00998877",
            description="National Digital Infrastructure Upgrade",
        )
        long_wb["notice_text"] = "<p>" + ("infrastructure scope " * 50) + " enterprise software licenses.</p>"
        parsed = parse_world_bank_notice(long_wb)
        assert parsed is not None
        self.assertNotIn("_search_corpus", parsed.to_dict())
        ok, matched = match_and_filter_notice(parsed, cfg, FIXED_NOW)
        self.assertTrue(ok)
        self.assertEqual(matched, ["software"])

        # Dict-shaped procnotices payload extraction
        extracted = extract_world_bank_items({"procnotices": {"OP1": long_wb}})
        self.assertEqual(len(extracted), 1)

        # UK FTS lot value fallback when top-level tender.value is absent
        rel = _sample_uk_release()
        del rel["tender"]["value"]
        rel["tender"]["lots"] = [
            {"id": "1", "value": {"amount": 250000, "currency": "GBP"}},
            {"id": "2", "value": {"amount": 350000, "currency": "GBP"}},
        ]
        lot_notice = parse_uk_fts_release(rel)
        assert lot_notice is not None
        self.assertEqual(lot_notice.estimated_value, 600000.0)
        self.assertEqual(lot_notice.currency, "GBP")

        # Finite budget cap stops emission cleanly after 1 notice:
        # start ($0.005) + 1 query ($0.010) + 1 notice ($0.003) = $0.018 <= $0.019
        fetcher = _StubFetcher(
            {
                "find-tender.service.gov.uk": [
                    {
                        "releases": [
                            _sample_uk_release(release_id="101-2026", title="Cloud Software A"),
                            _sample_uk_release(release_id="102-2026", title="Cloud Software B"),
                        ],
                        "links": {},
                    }
                ]
            }
        )
        engine = RadarEngine(fetcher=fetcher, now_provider=lambda: FIXED_NOW)
        budget_cfg = RadarConfig.from_input(
            {
                "query": "software",
                "sources": ["uk_fts"],
                "maxPagesPerSource": 1,
                "maxOutputItems": 5,
                "maxBudgetUsd": 0.019,
            }
        )
        res = engine.run(budget_cfg)
        self.assertTrue(res.budget_stopped)
        self.assertEqual(res.total_returned, 1)
        self.assertEqual(res.billing["total_micro_usd"], 18_000)


if __name__ == "__main__":
    unittest.main()
