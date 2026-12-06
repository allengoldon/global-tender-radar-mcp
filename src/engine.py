"""Core orchestration, deduplication, urgency/relevance scoring, and Markdown brief generator."""

from __future__ import annotations

import math
import re
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from src.billing import (
    BillingLedger,
    EVENT_ACTOR_START,
    EVENT_NOTICE_ENRICHED,
    EVENT_SOURCE_QUERY,
)
from src.fetcher import FetchError, SafeHttpFetcher
from src.models import (
    RadarConfig,
    RadarRunResult,
    SOURCE_LABELS,
    SourceExecutionStat,
    TenderNotice,
)
from src.sources import (
    fetch_uk_fts_pages,
    fetch_world_bank_pages,
    format_utc_iso,
    match_and_filter_notice,
    parse_date_utc,
)

_NORM_RE = re.compile(r"[^a-z0-9]+")


def _normalize_fingerprint(text: str) -> str:
    return _NORM_RE.sub(" ", text.lower()).strip()


def compute_dedup_key(notice: TenderNotice) -> str:
    """Compute a deterministic fingerprint to collapse duplicate re-publications."""
    deadline_day = notice.deadline_date[:10] if notice.deadline_date else ""
    buyer_norm = _normalize_fingerprint(notice.buyer_name)[:80]
    title_norm = _normalize_fingerprint(notice.title)[:120]
    return f"{notice.source}|{buyer_norm}|{title_norm}|{deadline_day}"


def score_and_classify_notice(
    notice: TenderNotice,
    search_terms: Sequence[str],
    now: datetime,
) -> TenderNotice:
    """Compute days until deadline, urgency tier, and 0-100 priority score."""
    days_left: Optional[int] = None
    if notice.deadline_date:
        deadline_dt = parse_date_utc(notice.deadline_date)
        if deadline_dt is not None:
            delta_seconds = (deadline_dt - now).total_seconds()
            if delta_seconds < 0:
                days_left = -int(math.ceil(abs(delta_seconds) / 86400.0))
            else:
                days_left = int(delta_seconds // 86400)

    notice.days_until_deadline = days_left

    if notice.stage == "award" or (days_left is not None and days_left < 0):
        urgency_tier = "closed"
        urgency_pts = 0.0
    elif days_left is None:
        urgency_tier = "rolling"
        urgency_pts = 10.0
    elif days_left <= 7:
        urgency_tier = "critical"
        urgency_pts = 22.0
    elif days_left <= 21:
        urgency_tier = "high"
        urgency_pts = 25.0
    elif days_left <= 45:
        urgency_tier = "medium"
        urgency_pts = 18.0
    else:
        urgency_tier = "low"
        urgency_pts = 12.0

    notice.urgency_tier = urgency_tier

    # Keyword relevance (up to 40 pts)
    title_lower = notice.title.lower()
    if search_terms:
        matched_count = len(notice.matched_keywords)
        coverage = min(1.0, matched_count / max(1, min(len(search_terms), 3)))
        title_hits = sum(1 for kw in notice.matched_keywords if kw.lower() in title_lower)
        keyword_pts = min(40.0, 22.0 * coverage + min(18.0, 12.0 * title_hits))
    else:
        keyword_pts = 20.0

    # Estimated value signal (up to 20 pts)
    val = notice.estimated_value
    if val is None:
        value_pts = 6.0
    elif val >= 10_000_000:
        value_pts = 20.0
    elif val >= 1_000_000:
        value_pts = 16.0
    elif val >= 250_000:
        value_pts = 12.0
    elif val >= 50_000:
        value_pts = 8.0
    else:
        value_pts = 5.0

    # Stage & metadata completeness (up to 15 pts)
    stage_pts = 8.0 if notice.stage == "tender" else (5.0 if notice.stage == "planning" else 1.0)
    completeness = 0.0
    if notice.buyer_name:
        completeness += 2.0
    if notice.deadline_date:
        completeness += 2.0
    if notice.notice_url:
        completeness += 1.5
    if notice.cpv_codes:
        completeness += 1.5

    total_score = min(100.0, round(keyword_pts + urgency_pts + value_pts + stage_pts + completeness, 1))
    notice.priority_score = total_score
    notice.dedup_key = compute_dedup_key(notice)
    return notice


def deduplicate_notices(notices: Sequence[TenderNotice]) -> Tuple[List[TenderNotice], int]:
    """Deduplicate exact source:notice_id and near-identical buyer+title+deadline duplicates.

    When a duplicate is encountered, keep the higher-scored or richer record.
    """
    by_exact: Dict[Tuple[str, str], TenderNotice] = {}
    removed = 0

    for notice in notices:
        exact_key = (notice.source, notice.notice_id)
        existing = by_exact.get(exact_key)
        if existing is None:
            by_exact[exact_key] = notice
        else:
            removed += 1
            if notice.priority_score > existing.priority_score:
                by_exact[exact_key] = notice

    by_fp: Dict[str, TenderNotice] = {}
    for notice in by_exact.values():
        fp = notice.dedup_key or compute_dedup_key(notice)
        existing = by_fp.get(fp)
        if existing is None:
            by_fp[fp] = notice
        else:
            removed += 1
            if (notice.priority_score, len(notice.summary)) > (
                existing.priority_score,
                len(existing.summary),
            ):
                by_fp[fp] = notice

    return list(by_fp.values()), removed


def _format_value(value: Optional[float], currency: Optional[str]) -> str:
    if value is None:
        return "Undisclosed"
    cur = currency or "CUR"
    if value >= 1_000_000:
        return f"{cur} {value / 1_000_000:.2f}M"
    if value >= 1_000:
        return f"{cur} {value / 1_000:.1f}K"
    return f"{cur} {value:.0f}"


def build_markdown_brief(
    run_timestamp: str,
    config: RadarConfig,
    source_stats: Sequence[SourceExecutionStat],
    tenders: Sequence[TenderNotice],
    billing: Dict[str, Any],
    duplicates_removed: int,
) -> str:
    """Render an executive Markdown procurement intelligence brief."""
    lines: List[str] = [
        "# Global Public Procurement & Tender Radar Brief",
        "",
        f"- **Generated (UTC):** `{run_timestamp}`",
        f"- **Search Terms:** `{', '.join(config.search_terms) or 'ALL'}`",
        f"- **Sources:** `{', '.join(config.sources)}`",
        f"- **Stages:** `{', '.join(config.stages)}` | **Only Open:** `{config.only_open}` | **Lookback:** `{config.lookback_days}d`",
        f"- **Opportunities Returned:** `{len(tenders)}` (duplicates removed: `{duplicates_removed}`)",
        f"- **PPE Billing Summary:** `${billing.get('total_usd', 0.0):.6f} USD` (budget stopped: `{billing.get('budget_stopped', False)}`)",
        "",
        "## Source Coverage",
        "",
        "| Source | Status | Pages | Raw Scanned | Matched | Duration (ms) |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]

    for stat in source_stats:
        err_suffix = f" ({stat.error[:60]})" if stat.error else ""
        lines.append(
            f"| {stat.source_name} | {stat.status}{err_suffix} | {stat.pages_fetched} | "
            f"{stat.raw_notices_scanned} | {stat.matched_notices} | {stat.duration_ms} |"
        )

    lines.extend(["", "## Top Ranked Opportunities", ""])
    if not tenders:
        lines.append(
            "_No matching public tender notices found for the selected filters. "
            "Try broadening keywords, increasing lookbackDays, or disabling minValueAmount._"
        )
        return "\n".join(lines) + "\n"

    lines.extend(
        [
            "| # | Score | Urgency | Source | Country | Est. Value | Deadline (UTC) | Title |",
            "| ---: | ---: | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for idx, t in enumerate(tenders, start=1):
        safe_title = t.title.replace("|", "/").strip()
        val_str = _format_value(t.estimated_value, t.currency)
        dl_str = t.deadline_date[:10] if t.deadline_date else "Rolling / TBD"
        if t.days_until_deadline is not None:
            dl_str = f"{dl_str} ({t.days_until_deadline}d)"
        lines.append(
            f"| {idx} | {t.priority_score:.1f} | {t.urgency_tier} | `{t.source}` | "
            f"{t.country} | {val_str} | {dl_str} | [{safe_title}]({t.notice_url}) |"
        )

    lines.extend(["", "## Action Cards (Top 10)", ""])
    for idx, t in enumerate(tenders[:10], start=1):
        val_str = _format_value(t.estimated_value, t.currency)
        kw_str = ", ".join(t.matched_keywords) if t.matched_keywords else "n/a"
        lines.extend(
            [
                f"### {idx}. {t.title}",
                f"- **Source / ID:** `{t.source}` / `{t.notice_id}` (`{t.external_id}`)",
                f"- **Buyer / Agency:** {t.buyer_name} ({t.country})",
                f"- **Stage / Type:** {t.stage} — {t.notice_type} ({t.procurement_category})",
                f"- **Estimated Value:** {val_str} | **Deadline:** {t.deadline_date or 'Not specified'} | **Urgency:** `{t.urgency_tier}` | **Score:** `{t.priority_score:.1f}/100`",
                f"- **Matched Keywords:** `{kw_str}`",
                f"- **Official Link:** {t.notice_url}",
                f"- **Summary:** {t.summary}",
                "",
            ]
        )

    return "\n".join(lines).rstrip() + "\n"


class RadarEngine:
    """Coordinates official procurement API polling, PPE budgeting, scoring, and reporting."""

    def __init__(
        self,
        fetcher: Optional[SafeHttpFetcher] = None,
        now_provider: Optional[Callable[[], datetime]] = None,
        charge_callback: Optional[Callable[[str, int], None]] = None,
    ) -> None:
        self._fetcher = fetcher
        self._now_provider = now_provider or (lambda: datetime.now(timezone.utc))
        self._charge_callback = charge_callback

    def run(self, config: RadarConfig) -> RadarRunResult:
        now = self._now_provider().astimezone(timezone.utc)
        run_timestamp = format_utc_iso(now) or ""
        fetcher = self._fetcher or SafeHttpFetcher(timeout_seconds=config.timeout_seconds)
        ledger = BillingLedger(
            max_budget_usd=config.max_budget_usd,
            charge_callback=self._charge_callback,
        )

        source_stats: List[SourceExecutionStat] = []
        matched_notices: List[TenderNotice] = []
        total_scanned = 0

        # Charge actor start event first.
        if not ledger.charge(EVENT_ACTOR_START, 1):
            for src in config.sources:
                source_stats.append(
                    SourceExecutionStat(
                        source=src,
                        source_name=SOURCE_LABELS.get(src, src),
                        status="budget_stopped",
                        error="Budget exhausted before actor start.",
                    )
                )
            billing_dict = ledger.to_dict()
            brief = build_markdown_brief(
                run_timestamp, config, source_stats, [], billing_dict, 0
            )
            return RadarRunResult(
                run_timestamp=run_timestamp,
                query_summary=self._query_summary(config),
                total_scanned=0,
                total_matched_before_dedup=0,
                duplicates_removed=0,
                total_returned=0,
                budget_stopped=True,
                source_stats=source_stats,
                billing=billing_dict,
                tenders=[],
                markdown_brief=brief,
            )

        for source_id in config.sources:
            t0 = time.monotonic()
            stat = SourceExecutionStat(
                source=source_id,
                source_name=SOURCE_LABELS.get(source_id, source_id),
                status="ok",
            )

            def _can_afford_page() -> bool:
                if ledger.can_afford(EVENT_SOURCE_QUERY, 1):
                    return True
                ledger.charge(EVENT_SOURCE_QUERY, 1)  # marks budget_stopped=True cleanly
                return False

            def _record_page_charge() -> None:
                ledger.charge(EVENT_SOURCE_QUERY, 1)

            try:
                if source_id == "uk_fts":
                    raw_notices, pages, scanned, b_stopped = fetch_uk_fts_pages(
                        config=config,
                        now=now,
                        fetch_json=fetcher.get_json,
                        can_afford_page=_can_afford_page,
                        on_page_fetched=_record_page_charge,
                    )
                elif source_id == "world_bank":
                    raw_notices, pages, scanned, b_stopped = fetch_world_bank_pages(
                        config=config,
                        now=now,
                        fetch_json=fetcher.get_json,
                        can_afford_page=_can_afford_page,
                        on_page_fetched=_record_page_charge,
                    )
                else:
                    stat.status = "error"
                    stat.error = f"Unsupported source: {source_id}"
                    source_stats.append(stat)
                    continue

                stat.pages_fetched = pages
                stat.raw_notices_scanned = scanned
                total_scanned += scanned

                for notice in raw_notices:
                    ok, kws = match_and_filter_notice(notice, config, now)
                    if ok:
                        notice.matched_keywords = kws
                        score_and_classify_notice(notice, config.search_terms, now)
                        matched_notices.append(notice)
                        stat.matched_notices += 1

                if b_stopped:
                    stat.status = "budget_stopped"
            except FetchError as exc:
                stat.status = "error"
                stat.error = str(exc)
            except Exception as exc:  # pragma: no cover - defensive degradation
                stat.status = "error"
                stat.error = f"Unexpected parser error: {exc}"

            stat.duration_ms = int((time.monotonic() - t0) * 1000)
            source_stats.append(stat)

        total_matched_before_dedup = len(matched_notices)
        deduped, duplicates_removed = deduplicate_notices(matched_notices)

        # Rank by descending priority score, then sooner upcoming deadline, then notice_id.
        deduped.sort(
            key=lambda n: (
                -n.priority_score,
                n.days_until_deadline if (n.days_until_deadline is not None and n.days_until_deadline >= 0) else 999999,
                n.notice_id,
            )
        )

        # Emit up to max_output_items while honoring finite PPE budget caps cleanly.
        emitted: List[TenderNotice] = []
        for notice in deduped[: config.max_output_items]:
            if not ledger.charge(EVENT_NOTICE_ENRICHED, 1):
                break
            emitted.append(notice)

        billing_dict = ledger.to_dict()
        brief = build_markdown_brief(
            run_timestamp=run_timestamp,
            config=config,
            source_stats=source_stats,
            tenders=emitted,
            billing=billing_dict,
            duplicates_removed=duplicates_removed,
        )

        return RadarRunResult(
            run_timestamp=run_timestamp,
            query_summary=self._query_summary(config),
            total_scanned=total_scanned,
            total_matched_before_dedup=total_matched_before_dedup,
            duplicates_removed=duplicates_removed,
            total_returned=len(emitted),
            budget_stopped=ledger.budget_stopped,
            source_stats=source_stats,
            billing=billing_dict,
            tenders=emitted,
            markdown_brief=brief,
        )

    @staticmethod
    def _query_summary(config: RadarConfig) -> Dict[str, Any]:
        return {
            "query": config.query,
            "keywords": list(config.keywords),
            "search_terms": list(config.search_terms),
            "sources": list(config.sources),
            "stages": list(config.stages),
            "countries": list(config.countries),
            "min_value_amount": config.min_value_amount,
            "lookback_days": config.lookback_days,
            "only_open": config.only_open,
            "max_pages_per_source": config.max_pages_per_source,
            "max_output_items": config.max_output_items,
            "max_budget_usd": config.max_budget_usd,
        }
