"""Data models and input normalization for Global Public Procurement & Tender Radar."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

SUPPORTED_SOURCES: Tuple[str, ...] = ("uk_fts", "world_bank")
SUPPORTED_STAGES: Tuple[str, ...] = ("tender", "planning", "award")

SOURCE_LABELS: Dict[str, str] = {
    "uk_fts": "UK Find a Tender Service (OCDS)",
    "world_bank": "World Bank Procurement Notices",
}


def _clean_string_list(value: Any) -> Tuple[str, ...]:
    """Normalize a list or comma-separated string into unique stripped strings."""
    if value is None:
        return ()
    items: Iterable[Any]
    if isinstance(value, str):
        items = value.split(",")
    elif isinstance(value, (list, tuple, set)):
        items = value
    else:
        return ()
    seen = set()
    cleaned: List[str] = []
    for raw in items:
        text = str(raw).strip()
        if not text:
            continue
        key = text.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(text)
    return tuple(cleaned)


def _clamp_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _parse_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "y", "on"):
        return True
    if text in ("0", "false", "no", "n", "off"):
        return False
    return default


def parse_optional_budget_usd(value: Any) -> Optional[float]:
    """Parse an optional budget limit in USD safely.

    Returns ``None`` when unlimited, empty, non-finite (e.g., ``float('inf')``
    from Apify Unlimited budget runs), or non-positive.
    """
    if value is None or value == "":
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed) or parsed <= 0.0:
        return None
    return parsed


@dataclass(frozen=True)
class RadarConfig:
    """Normalized execution configuration for a tender radar scan."""

    query: str = "software"
    keywords: Tuple[str, ...] = ("software", "cloud", "data")
    sources: Tuple[str, ...] = SUPPORTED_SOURCES
    stages: Tuple[str, ...] = ("tender", "planning")
    countries: Tuple[str, ...] = ()
    min_value_amount: float = 0.0
    lookback_days: int = 30
    only_open: bool = True
    max_pages_per_source: int = 2
    max_output_items: int = 20
    max_budget_usd: Optional[float] = None
    timeout_seconds: float = 20.0

    @property
    def search_terms(self) -> Tuple[str, ...]:
        """Deduplicated search terms combining query and keywords."""
        terms: List[str] = []
        seen = set()
        if self.query.strip():
            q = self.query.strip()
            seen.add(q.lower())
            terms.append(q)
        for kw in self.keywords:
            k = kw.strip()
            if k and k.lower() not in seen:
                seen.add(k.lower())
                terms.append(k)
        return tuple(terms)

    @classmethod
    def from_input(
        cls,
        raw: Optional[Mapping[str, Any]] = None,
        env_max_charge_usd: Optional[str] = None,
    ) -> "RadarConfig":
        """Build a validated RadarConfig from Apify camelCase or CLI snake_case dict."""
        data: Mapping[str, Any] = raw or {}

        has_query = "query" in data and data.get("query") is not None
        raw_query = str(data.get("query", "")).strip() if has_query else ""

        has_keywords = "keywords" in data and data.get("keywords") is not None
        raw_keywords = _clean_string_list(data.get("keywords")) if has_keywords else ()

        if not has_query and not has_keywords:
            query = "software"
            keywords: Tuple[str, ...] = ("software", "cloud", "data")
        elif has_query and not has_keywords:
            query = raw_query
            keywords = ()
        elif not has_query and has_keywords:
            query = raw_keywords[0] if raw_keywords else ""
            keywords = raw_keywords
        else:
            query = raw_query
            keywords = raw_keywords

        raw_sources = _clean_string_list(data.get("sources"))
        if raw_sources:
            sources = tuple(
                s.lower() for s in raw_sources if s.lower() in SUPPORTED_SOURCES
            )
            if not sources:
                sources = SUPPORTED_SOURCES
        else:
            sources = SUPPORTED_SOURCES

        raw_stages = _clean_string_list(data.get("stages"))
        if raw_stages:
            stages_list = [
                s.lower() for s in raw_stages if s.lower() in SUPPORTED_STAGES
            ]
            if not stages_list:
                stages_list = ["tender", "planning"]
        else:
            stages_list = ["tender", "planning"]

        include_awards = _parse_bool(
            data.get("includeAwards", data.get("include_awards")), False
        )
        if include_awards and "award" not in stages_list:
            stages_list.append("award")
        stages = tuple(stages_list)

        countries = _clean_string_list(data.get("countries"))

        raw_min_val = data.get(
            "minValueAmount",
            data.get("min_value_amount", data.get("minValueUsd", 0)),
        )
        try:
            min_value_amount = float(raw_min_val)
            if not math.isfinite(min_value_amount) or min_value_amount < 0.0:
                min_value_amount = 0.0
        except (TypeError, ValueError):
            min_value_amount = 0.0

        lookback_days = _clamp_int(
            data.get("lookbackDays", data.get("lookback_days", 30)),
            default=30,
            minimum=1,
            maximum=365,
        )
        only_open = _parse_bool(
            data.get("onlyOpen", data.get("only_open")),
            default=True,
        )
        max_pages_per_source = _clamp_int(
            data.get("maxPagesPerSource", data.get("max_pages_per_source", 2)),
            default=2,
            minimum=1,
            maximum=10,
        )
        max_output_items = _clamp_int(
            data.get("maxOutputItems", data.get("max_output_items", 20)),
            default=20,
            minimum=1,
            maximum=200,
        )

        # Budget priority: explicit finite USD or cents input, bounded by platform cap if both finite.
        explicit_usd = parse_optional_budget_usd(
            data.get("maxBudgetUsd", data.get("max_budget_usd"))
        )
        if explicit_usd is None:
            raw_cents = data.get("maxBudgetCents", data.get("max_budget_cents"))
            try:
                cents_val = int(raw_cents) if raw_cents is not None else 0
            except (TypeError, ValueError):
                cents_val = 0
            if cents_val > 0:
                explicit_usd = cents_val / 100.0

        env_usd = parse_optional_budget_usd(env_max_charge_usd)
        if explicit_usd is not None and env_usd is not None:
            max_budget_usd: Optional[float] = min(explicit_usd, env_usd)
        elif explicit_usd is not None:
            max_budget_usd = explicit_usd
        else:
            max_budget_usd = env_usd

        raw_timeout = data.get("timeoutSeconds", data.get("timeout_seconds", 20.0))
        try:
            timeout_seconds = float(raw_timeout)
            if not math.isfinite(timeout_seconds):
                timeout_seconds = 20.0
        except (TypeError, ValueError):
            timeout_seconds = 20.0
        timeout_seconds = max(3.0, min(60.0, timeout_seconds))

        return cls(
            query=query,
            keywords=keywords,
            sources=sources,
            stages=stages,
            countries=countries,
            min_value_amount=min_value_amount,
            lookback_days=lookback_days,
            only_open=only_open,
            max_pages_per_source=max_pages_per_source,
            max_output_items=max_output_items,
            max_budget_usd=max_budget_usd,
            timeout_seconds=timeout_seconds,
        )


@dataclass
class TenderNotice:
    """Normalized, PII-scrubbed public procurement opportunity."""

    source: str
    source_name: str
    notice_id: str
    external_id: str
    title: str
    summary: str
    buyer_name: str
    country: str
    region: str
    stage: str
    status: str
    notice_type: str
    procurement_category: str
    procurement_method: str
    cpv_codes: List[str] = field(default_factory=list)
    estimated_value: Optional[float] = None
    currency: Optional[str] = None
    published_date: Optional[str] = None
    deadline_date: Optional[str] = None
    days_until_deadline: Optional[int] = None
    urgency_tier: str = "rolling"
    matched_keywords: List[str] = field(default_factory=list)
    priority_score: float = 0.0
    notice_url: str = ""
    language: str = "English"
    dedup_key: str = ""
    _search_corpus: str = field(default="", repr=False, compare=False)

    def to_dict(self) -> Dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if not k.startswith("_")}


@dataclass
class SourceExecutionStat:
    """Per-source execution telemetry."""

    source: str
    source_name: str
    status: str
    pages_fetched: int = 0
    raw_notices_scanned: int = 0
    matched_notices: int = 0
    error: Optional[str] = None
    duration_ms: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RadarRunResult:
    """Complete output of a Global Tender Radar execution."""

    run_timestamp: str
    query_summary: Dict[str, Any]
    total_scanned: int
    total_matched_before_dedup: int
    duplicates_removed: int
    total_returned: int
    budget_stopped: bool
    source_stats: List[SourceExecutionStat]
    billing: Dict[str, Any]
    tenders: List[TenderNotice]
    markdown_brief: str

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "run_timestamp": self.run_timestamp,
            "query_summary": self.query_summary,
            "total_scanned": self.total_scanned,
            "total_matched_before_dedup": self.total_matched_before_dedup,
            "duplicates_removed": self.duplicates_removed,
            "total_returned": self.total_returned,
            "budget_stopped": self.budget_stopped,
            "source_stats": [s.to_dict() for s in self.source_stats],
            "billing": self.billing,
            "tenders": [t.to_dict() for t in self.tenders],
        }
