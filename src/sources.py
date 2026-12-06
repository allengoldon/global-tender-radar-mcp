"""Official public procurement source adapters (UK FTS OCDS + World Bank) and PII-safe filtering."""

from __future__ import annotations

import html
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from src.models import RadarConfig, SOURCE_LABELS, TenderNotice

UK_FTS_API_BASE: str = "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages"
UK_FTS_NOTICE_URL_PREFIX: str = "https://www.find-tender.service.gov.uk/Notice/"
WORLD_BANK_API_BASE: str = "https://search.worldbank.org/api/v2/procnotices"
WORLD_BANK_NOTICE_URL_PREFIX: str = (
    "https://projects.worldbank.org/en/projects-operations/procurement-detail/"
)

_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)\d{3,4}[\s.-]?\d{3,5}(?!\w)"
)

_COUNTRY_ALIASES: Dict[str, Tuple[str, ...]] = {
    "uk": ("united kingdom", "uk", "gb", "great britain"),
    "gb": ("united kingdom", "uk", "gb", "great britain"),
    "united kingdom": ("united kingdom", "uk", "gb", "great britain"),
    "us": ("united states", "usa", "us"),
    "usa": ("united states", "usa", "us"),
    "united states": ("united states", "usa", "us"),
    "uae": ("united arab emirates", "uae"),
}

_WB_GROUP_MAP: Dict[str, str] = {
    "CS": "consulting",
    "GO": "goods",
    "CW": "works",
    "NC": "services",
}

_CLOSED_STATUSES = frozenset(
    {"complete", "completed", "cancelled", "canceled", "unsuccessful", "closed", "withdrawn"}
)


def strip_html(raw: Optional[str]) -> str:
    """Convert raw HTML text into clean normalized plain text."""
    if not raw:
        return ""
    text = _SCRIPT_STYLE_RE.sub(" ", str(raw))
    text = _HTML_TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def scrub_pii(text: str) -> str:
    """Redact personal email addresses and telephone numbers from free text."""
    if not text:
        return ""
    cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    cleaned = _PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def truncate_text(text: str, max_len: int = 480) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 3].rstrip() + "..."


def parse_date_utc(
    raw: Optional[str],
    time_str: Optional[str] = None,
    end_of_day_if_date_only: bool = False,
) -> Optional[datetime]:
    """Parse ISO-8601 timestamps, YYYY-MM-DD dates, or World Bank DD-Mon-YYYY strings into UTC datetime."""
    if not raw:
        return None
    text = str(raw).strip()
    if not text:
        return None

    # ISO-8601 date-only: YYYY-MM-DD
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            base = datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            return None
        return _apply_optional_time(base, time_str, end_of_day_if_date_only)

    # ISO-8601 full timestamp (compatible with Python 3.9: replace trailing Z with +00:00)
    iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        if time_str and dt.hour == 0 and dt.minute == 0 and dt.second == 0:
            dt = _apply_optional_time(dt, time_str, False)
        return dt
    except ValueError:
        pass

    # World Bank format: 03-Dec-2026 or 03-December-2026
    for fmt in ("%d-%b-%Y", "%d-%B-%Y", "%Y/%m/%d"):
        try:
            base = datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
            return _apply_optional_time(base, time_str, end_of_day_if_date_only)
        except ValueError:
            continue

    return None


def _apply_optional_time(
    base: datetime,
    time_str: Optional[str],
    end_of_day_if_date_only: bool,
) -> datetime:
    if time_str:
        match = re.match(r"^\s*(\d{1,2}):(\d{2})(?::(\d{2}))?", str(time_str))
        if match:
            hour = min(23, int(match.group(1)))
            minute = min(59, int(match.group(2)))
            second = min(59, int(match.group(3))) if match.group(3) else 0
            return base.replace(hour=hour, minute=minute, second=second)
    if end_of_day_if_date_only:
        return base.replace(hour=23, minute=59, second=59)
    return base


def format_utc_iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num < 0:
        return None
    return num


def _extract_uk_value(tender: Mapping[str, Any]) -> Tuple[Optional[float], Optional[str]]:
    for key in ("value", "minValue"):
        val_obj = tender.get(key)
        if isinstance(val_obj, Mapping):
            amt = _safe_float(val_obj.get("amount"))
            cur = str(val_obj.get("currency") or "").strip().upper() or None
            if amt is not None:
                return amt, cur

    lots = tender.get("lots")
    if isinstance(lots, list) and lots:
        total = 0.0
        currencies = set()
        found = False
        for lot in lots:
            if not isinstance(lot, Mapping):
                continue
            val_obj = lot.get("value")
            if isinstance(val_obj, Mapping):
                amt = _safe_float(val_obj.get("amount"))
                cur = str(val_obj.get("currency") or "").strip().upper()
                if amt is not None:
                    total += amt
                    found = True
                    if cur:
                        currencies.add(cur)
        if found and len(currencies) <= 1:
            return round(total, 2), (next(iter(currencies)) if currencies else None)

    return None, None


def _extract_uk_cpv_codes(tender: Mapping[str, Any]) -> List[str]:
    codes: List[str] = []
    seen = set()

    def _add(cls_obj: Any) -> None:
        if not isinstance(cls_obj, Mapping):
            return
        cid = str(cls_obj.get("id") or "").strip()
        desc = str(cls_obj.get("description") or "").strip()
        if not cid and not desc:
            return
        label = f"{cid} ({desc})" if cid and desc else (cid or desc)
        key = label.lower()
        if key not in seen:
            seen.add(key)
            codes.append(label)

    _add(tender.get("classification"))
    items = tender.get("items")
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, Mapping):
                continue
            _add(item.get("classification"))
            add_cls = item.get("additionalClassifications")
            if isinstance(add_cls, list):
                for entry in add_cls:
                    _add(entry)
    return codes[:8]


def _extract_uk_buyer_location(release: Mapping[str, Any]) -> Tuple[str, str, str]:
    buyer_obj = release.get("buyer")
    buyer_name = ""
    if isinstance(buyer_obj, Mapping):
        buyer_name = str(buyer_obj.get("name") or "").strip()

    country = "United Kingdom"
    region = ""

    parties = release.get("parties")
    if isinstance(parties, list):
        for party in parties:
            if not isinstance(party, Mapping):
                continue
            roles = party.get("roles") or []
            if isinstance(roles, list) and "buyer" in roles:
                if not buyer_name:
                    buyer_name = str(party.get("name") or "").strip()
                addr = party.get("address")
                if isinstance(addr, Mapping):
                    c = str(addr.get("countryName") or "").strip()
                    if c:
                        country = c
                    locality = str(addr.get("locality") or "").strip()
                    reg = str(addr.get("region") or "").strip()
                    region = ", ".join(p for p in (locality, reg) if p)
                break

    if not region:
        tender = release.get("tender")
        if isinstance(tender, Mapping):
            items = tender.get("items")
            if isinstance(items, list):
                for item in items:
                    if not isinstance(item, Mapping):
                        continue
                    addrs = item.get("deliveryAddresses")
                    if isinstance(addrs, list) and addrs:
                        first_addr = addrs[0]
                        if isinstance(first_addr, Mapping):
                            reg = str(first_addr.get("region") or "").strip()
                            if reg:
                                region = reg
                                break

    return buyer_name or "UK Contracting Authority", country, region


def _map_uk_stage(release: Mapping[str, Any], tender: Mapping[str, Any]) -> str:
    tags = release.get("tag")
    tag_set = {str(t).strip().lower() for t in tags} if isinstance(tags, list) else set()
    if "tender" in tag_set:
        return "tender"
    if "planning" in tag_set:
        return "planning"
    if "award" in tag_set or "contract" in tag_set:
        return "award"
    status = str(tender.get("status") or "").strip().lower()
    if status == "planned":
        return "planning"
    if status in ("complete", "completed"):
        return "award"
    return "tender"


def parse_uk_fts_release(release: Mapping[str, Any]) -> Optional[TenderNotice]:
    """Parse a single UK Find a Tender Service OCDS release into a PII-free TenderNotice."""
    if not isinstance(release, Mapping):
        return None
    tender = release.get("tender")
    if not isinstance(tender, Mapping):
        tender = {}

    raw_id = str(release.get("id") or "").strip()
    ocid = str(release.get("ocid") or "").strip()
    notice_id = raw_id or ocid or str(tender.get("id") or "").strip()
    if not notice_id:
        return None

    title = scrub_pii(strip_html(str(tender.get("title") or "")))
    if not title:
        title = f"UK Public Tender {notice_id}"
    description = scrub_pii(strip_html(str(tender.get("description") or "")))
    summary = truncate_text(description or title, max_len=480)

    buyer_name, country, region = _extract_uk_buyer_location(release)
    stage = _map_uk_stage(release, tender)
    status = str(tender.get("status") or ("active" if stage == "tender" else stage)).strip().lower()
    category = str(tender.get("mainProcurementCategory") or "general").strip().lower()
    method = str(
        tender.get("procurementMethodDetails") or tender.get("procurementMethod") or "unspecified"
    ).strip()

    est_value, currency = _extract_uk_value(tender)
    cpv_codes = _extract_uk_cpv_codes(tender)

    published_dt = parse_date_utc(release.get("date"))
    tender_period = tender.get("tenderPeriod")
    raw_deadline = tender_period.get("endDate") if isinstance(tender_period, Mapping) else None
    deadline_dt = parse_date_utc(raw_deadline, end_of_day_if_date_only=True)

    notice_url = (
        f"{UK_FTS_NOTICE_URL_PREFIX}{urllib.parse.quote(raw_id, safe='')}"
        if raw_id
        else "https://www.find-tender.service.gov.uk/Search/Results"
    )

    tags = release.get("tag")
    notice_type = (
        f"OCDS {', '.join(str(t) for t in tags)}"
        if isinstance(tags, list) and tags
        else f"OCDS {stage}"
    )

    search_corpus = " ".join(
        part
        for part in (
            title,
            description,
            buyer_name,
            category,
            method,
            notice_type,
            " ".join(cpv_codes),
        )
        if part
    )

    return TenderNotice(
        source="uk_fts",
        source_name=SOURCE_LABELS["uk_fts"],
        notice_id=notice_id,
        external_id=ocid or str(tender.get("id") or notice_id),
        title=truncate_text(title, max_len=240),
        summary=summary,
        buyer_name=scrub_pii(buyer_name),
        country=country,
        region=region,
        stage=stage,
        status=status,
        notice_type=notice_type,
        procurement_category=category,
        procurement_method=method,
        cpv_codes=cpv_codes,
        estimated_value=est_value,
        currency=currency,
        published_date=format_utc_iso(published_dt),
        deadline_date=format_utc_iso(deadline_dt),
        notice_url=notice_url,
        language=str(release.get("language") or "en").strip() or "en",
        _search_corpus=search_corpus,
    )


def _map_wb_stage(notice_type: str) -> str:
    lower = notice_type.lower()
    if "award" in lower:
        return "award"
    if "general procurement" in lower or "procurement plan" in lower or "prior" in lower:
        return "planning"
    return "tender"


def parse_world_bank_notice(item: Mapping[str, Any]) -> Optional[TenderNotice]:
    """Parse a single World Bank Procurement Notice into a PII-free TenderNotice."""
    if not isinstance(item, Mapping):
        return None
    notice_id = str(item.get("id") or "").strip()
    if not notice_id:
        return None

    notice_type = str(item.get("notice_type") or "Procurement Notice").strip()
    stage = _map_wb_stage(notice_type)

    bid_desc = scrub_pii(strip_html(str(item.get("bid_description") or "")))
    project_name = scrub_pii(strip_html(str(item.get("project_name") or "")))
    notice_text_clean = scrub_pii(strip_html(str(item.get("notice_text") or "")))

    title = bid_desc or project_name or f"World Bank Procurement Notice {notice_id}"
    summary_parts: List[str] = []
    if project_name and project_name.lower() not in title.lower():
        summary_parts.append(f"Project: {project_name}.")
    if bid_desc and bid_desc != title:
        summary_parts.append(bid_desc)
    if notice_text_clean:
        summary_parts.append(notice_text_clean)
    summary = truncate_text(" ".join(summary_parts) if summary_parts else title, max_len=480)

    # Organization name only; never extract contact_name, contact_email, contact_phone_no, or street address.
    org = scrub_pii(str(item.get("contact_organization") or "").strip())
    country = str(item.get("project_ctry_name") or "").strip() or "Global"
    project_id = str(item.get("project_id") or "").strip()
    buyer_name = org or (
        f"{country} Implementing Agency ({project_id})"
        if project_id
        else f"{country} Implementing Agency"
    )

    group_code = str(item.get("procurement_group") or "").strip().upper()
    category = _WB_GROUP_MAP.get(group_code, group_code.lower() or "general")
    method = str(
        item.get("procurement_method_name") or item.get("procurement_method_code") or "unspecified"
    ).strip()

    published_dt = parse_date_utc(item.get("submission_date")) or parse_date_utc(
        item.get("noticedate")
    )
    deadline_dt = parse_date_utc(
        item.get("submission_deadline_date"),
        time_str=item.get("submission_deadline_time"),
        end_of_day_if_date_only=True,
    )

    status_raw = str(item.get("notice_status") or "published").strip().lower()
    if stage == "award":
        status = "complete"
    elif status_raw == "published":
        status = "active"
    else:
        status = status_raw

    external_id = str(item.get("bid_reference_no") or project_id or notice_id).strip()
    notice_url = f"{WORLD_BANK_NOTICE_URL_PREFIX}{urllib.parse.quote(notice_id, safe='')}"

    search_corpus = " ".join(
        part
        for part in (
            title,
            project_name,
            bid_desc,
            notice_text_clean,
            buyer_name,
            category,
            method,
            notice_type,
        )
        if part
    )

    return TenderNotice(
        source="world_bank",
        source_name=SOURCE_LABELS["world_bank"],
        notice_id=notice_id,
        external_id=external_id,
        title=truncate_text(title, max_len=240),
        summary=summary,
        buyer_name=buyer_name,
        country=country,
        region=str(item.get("contact_ctry_name") or "").strip(),
        stage=stage,
        status=status,
        notice_type=notice_type,
        procurement_category=category,
        procurement_method=method,
        cpv_codes=[f"WB-GROUP:{group_code}"] if group_code else [],
        estimated_value=None,
        currency=None,
        published_date=format_utc_iso(published_dt),
        deadline_date=format_utc_iso(deadline_dt),
        notice_url=notice_url,
        language=str(item.get("notice_lang_name") or "English").strip() or "English",
        _search_corpus=search_corpus,
    )


def build_uk_fts_initial_url(
    config: RadarConfig,
    now: datetime,
    limit: int = 100,
) -> str:
    """Build the initial UK Find a Tender Service OCDS query URL.

    UK FTS interprets comma-separated ``stages`` as an AND intersection (returning
    zero results for ``tender,planning``), so we pass a single primary stage when
    filtering server-side (preferring ``tender`` when requested).
    """
    updated_from = (now - timedelta(days=config.lookback_days)).astimezone(
        timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    valid_stages = [s for s in config.stages if s in ("planning", "tender", "award")]
    if "tender" in valid_stages:
        selected_stage = "tender"
    elif "planning" in valid_stages:
        selected_stage = "planning"
    elif "award" in valid_stages:
        selected_stage = "award"
    else:
        selected_stage = "tender"

    params = {
        "limit": str(max(1, min(100, limit))),
        "stages": selected_stage,
        "updatedFrom": updated_from,
    }
    return f"{UK_FTS_API_BASE}?{urllib.parse.urlencode(params)}"


def build_world_bank_page_url(
    config: RadarConfig,
    now: datetime,
    page_index: int = 0,
    rows: int = 60,
) -> str:
    """Build a paginated World Bank Procurement Notices v2 JSON URL."""
    start_date = (now - timedelta(days=config.lookback_days)).astimezone(
        timezone.utc
    ).strftime("%Y-%m-%d")
    primary_q = config.query.strip() or (config.keywords[0] if config.keywords else "")
    params: Dict[str, str] = {
        "format": "json",
        "rows": str(max(1, min(100, rows))),
        "os": str(max(0, page_index * rows)),
        "srt": "noticedate",
        "order": "desc",
        "strdate": start_date,
    }
    if primary_q:
        params["qterm"] = primary_q
    return f"{WORLD_BANK_API_BASE}?{urllib.parse.urlencode(params)}"


def extract_world_bank_items(payload: Any) -> List[Mapping[str, Any]]:
    """Safely extract procurement notice dicts from World Bank JSON (list or dict shape)."""
    if not isinstance(payload, Mapping):
        return []
    raw = payload.get("procnotices")
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, Mapping)]
    if isinstance(raw, Mapping):
        return [val for val in raw.values() if isinstance(val, Mapping)]
    return []


def _matches_country_filter(notice: TenderNotice, countries: Sequence[str]) -> bool:
    if not countries:
        return True
    haystack = f"{notice.country} {notice.region}".lower()
    for raw_filter in countries:
        token = raw_filter.strip().lower()
        if not token:
            continue
        aliases = _COUNTRY_ALIASES.get(token, (token,))
        if any(alias in haystack for alias in aliases):
            return True
    return False


def match_and_filter_notice(
    notice: TenderNotice,
    config: RadarConfig,
    now: datetime,
) -> Tuple[bool, List[str]]:
    """Evaluate stage, open-status, country, minimum value, and keyword filters."""
    if notice.stage not in config.stages:
        return False, []

    if config.only_open:
        if notice.stage == "award":
            return False, []
        if notice.status.lower() in _CLOSED_STATUSES:
            return False, []
        if notice.deadline_date:
            deadline_dt = parse_date_utc(notice.deadline_date)
            if deadline_dt is not None and deadline_dt < now:
                return False, []

    if not _matches_country_filter(notice, config.countries):
        return False, []

    if config.min_value_amount > 0.0:
        if (
            notice.estimated_value is None
            or notice.estimated_value < config.min_value_amount
        ):
            return False, []

    terms = config.search_terms
    if not terms:
        return True, []

    searchable = " ".join(
        [
            notice._search_corpus,
            notice.title,
            notice.summary,
            notice.buyer_name,
            notice.procurement_category,
            notice.procurement_method,
            notice.notice_type,
            " ".join(notice.cpv_codes),
        ]
    ).lower()

    matched = [term for term in terms if term.lower() in searchable]
    if not matched:
        return False, []
    return True, matched


def fetch_uk_fts_pages(
    config: RadarConfig,
    now: datetime,
    fetch_json: Callable[[str], Any],
    can_afford_page: Optional[Callable[[], bool]] = None,
    on_page_fetched: Optional[Callable[[], None]] = None,
) -> Tuple[List[TenderNotice], int, int, bool]:
    """Fetch and parse up to max_pages_per_source from UK Find a Tender Service OCDS API."""
    notices: List[TenderNotice] = []
    pages_fetched = 0
    raw_scanned = 0
    budget_stopped = False

    next_url: Optional[str] = build_uk_fts_initial_url(config, now)
    while next_url and pages_fetched < config.max_pages_per_source:
        if can_afford_page is not None and not can_afford_page():
            budget_stopped = True
            break
        payload = fetch_json(next_url)
        pages_fetched += 1
        if on_page_fetched is not None:
            on_page_fetched()
        if not isinstance(payload, Mapping):
            break
        releases = payload.get("releases")
        if not isinstance(releases, list) or not releases:
            break
        raw_scanned += len(releases)
        for rel in releases:
            parsed = parse_uk_fts_release(rel)
            if parsed is not None:
                notices.append(parsed)
        links = payload.get("links")
        if isinstance(links, Mapping) and isinstance(links.get("next"), str):
            candidate = links["next"].strip()
            next_url = candidate if candidate and candidate != next_url else None
        else:
            next_url = None

    return notices, pages_fetched, raw_scanned, budget_stopped


def fetch_world_bank_pages(
    config: RadarConfig,
    now: datetime,
    fetch_json: Callable[[str], Any],
    can_afford_page: Optional[Callable[[], bool]] = None,
    on_page_fetched: Optional[Callable[[], None]] = None,
    rows_per_page: int = 60,
) -> Tuple[List[TenderNotice], int, int, bool]:
    """Fetch and parse up to max_pages_per_source from World Bank Procurement Notices API."""
    notices: List[TenderNotice] = []
    pages_fetched = 0
    raw_scanned = 0
    budget_stopped = False

    for page_idx in range(config.max_pages_per_source):
        if can_afford_page is not None and not can_afford_page():
            budget_stopped = True
            break
        url = build_world_bank_page_url(config, now, page_index=page_idx, rows=rows_per_page)
        payload = fetch_json(url)
        pages_fetched += 1
        if on_page_fetched is not None:
            on_page_fetched()
        items = extract_world_bank_items(payload)
        if not items:
            break
        raw_scanned += len(items)
        for item in items:
            parsed = parse_world_bank_notice(item)
            if parsed is not None:
                notices.append(parsed)
        if len(items) < rows_per_page:
            break

    return notices, pages_fetched, raw_scanned, budget_stopped


def get_supported_sources_catalog() -> List[Dict[str, Any]]:
    """Return static metadata about all supported official public procurement APIs."""
    return [
        {
            "source_id": "uk_fts",
            "name": SOURCE_LABELS["uk_fts"],
            "endpoint": UK_FTS_API_BASE,
            "standard": "Open Contracting Data Standard (OCDS 1.1)",
            "auth_required": False,
            "coverage": "United Kingdom central government, local councils, NHS, utilities, and public authorities",
            "license": "UK Open Government Licence v3.0",
            "pii_policy": "Organization-level buyer names only; personal contactPoint fields excluded and free text redacted.",
        },
        {
            "source_id": "world_bank",
            "name": SOURCE_LABELS["world_bank"],
            "endpoint": WORLD_BANK_API_BASE,
            "standard": "World Bank Operational Procurement Notices API v2",
            "auth_required": False,
            "coverage": "Global multilateral development tenders across 170+ borrowing countries",
            "license": "World Bank Open Data Terms of Use",
            "pii_policy": "Implementing agency names only; personal contact_name, contact_email, and contact_phone_no excluded and free text redacted.",
        },
    ]
