# Global Public Procurement & Tender Radar (UK FTS + World Bank) MCP

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-allengoldon-global-tender-radar-mcp-62b31795/badge.svg)](https://www.tensorblock.co/mcp/servers/github-allengoldon-global-tender-radar-mcp-62b31795)

Monitor live government and multilateral public procurement opportunities across the **UK Find a Tender Service (OCDS 1.1 API)** and **World Bank Procurement Notices API v2** from a single Apify Actor, standalone CLI, or **Model Context Protocol (MCP)** stdio server.

> **Run 24×7 Hosted or Upgrade Your Workflow:**
> - **Run Hosted on Apify Store / Cloud MCP:** [Apify Store (`devpulse_labs/global-tender-radar-mcp`)](https://apify.com/devpulse_labs/global-tender-radar-mcp) · [One-Click Hosted MCP (`mcp.apify.com`)](https://mcp.apify.com/?actors=devpulse_labs/global-tender-radar-mcp) · [GitHub Source](https://github.com/allengoldon/global-tender-radar-mcp)
> - **Ship Production GovTech & Procurement MCP Servers Faster?** → [**MCP Production Starter Kit ($29 Solo / $49 Team)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit)
> - **Get All 10+ Engineering, GEO, DevSecOps & MCP Kits (Save 60%+):** → [**DevPulse All-Access Bundle ($99 Solo / $149 Team)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle)
> - **Enforce Automated GitHub CI/CD PR Blocking Gates:** → [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate)

Built for B2B sales intelligence, govtech/capture teams, consulting firms, and AI agents that need structured, deduplicated, urgency-scored public tenders without brittle scraping, API keys, or personal data risk.

---

## Live Sample Output (Real Engine JSON + `TENDER_BRIEF.md`)

Running `global-tender-radar-mcp` normalizes UK Find a Tender OCDS releases and World Bank procurement notices into urgency-ranked B2B capture targets:

```json
{
  "source": "uk_fts",
  "notice_id": "ocds-h6vhtk-048219",
  "title": "Cloud Security Telemetry & Zero-Trust SOC Modernization",
  "buyer_name": "Cabinet Office Digital Commercial Directorate",
  "country": "United Kingdom",
  "stage": "tender",
  "estimated_value": 2400000.0,
  "currency": "GBP",
  "deadline_date": "2027-01-12T17:00:00Z",
  "days_until_deadline": 14,
  "urgency_tier": "high",
  "matched_keywords": ["cloud", "software"],
  "priority_score": 88.5,
  "notice_url": "https://www.find-tender.service.gov.uk/Notice/048219-2026"
}
```

Sample `TENDER_BRIEF.md` Top Ranked Opportunities:

| # | Score | Urgency | Source | Country | Est. Value | Deadline (UTC) | Title |
| ---: | ---: | --- | --- | --- | --- | --- | --- |
| 1 | 88.5 | high | `uk_fts` | United Kingdom | GBP 2,400,000 | 2027-01-12 (14d) | [Cloud Security Telemetry & Zero-Trust SOC Modernization](https://www.find-tender.service.gov.uk/Notice/048219-2026) |

---

## Key Capabilities

- **100% Official Public APIs (Zero API Keys, Zero Scraping):**
  - **UK Find a Tender Service (OCDS):** `https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages` (UK Open Government Licence v3.0).
  - **World Bank Procurement Notices:** `https://search.worldbank.org/api/v2/procnotices` (World Bank Open Data).
- **Unified Schema & Cross-Notice Deduplication:** Normalizes OCDS releases and World Bank procurement notices (REOI, IFB, RFP, GPN, Awards) into a consistent schema and collapses duplicate re-publications.
- **Urgency & Priority Scoring (0–100):** Automatically classifies deadlines (`critical`, `high`, `medium`, `low`, `rolling`, `closed`) and ranks opportunities by keyword relevance, proposal window, disclosed contract value, and metadata completeness.
- **Executive Markdown Brief (`TENDER_BRIEF.md`):** Generates a ready-to-share procurement intelligence report alongside the structured Apify Dataset and `OUTPUT` JSON summary.
- **Zero-PII Compliance by Design:** Extracts organization-level buyer/agency names only. Personal contact fields (`contactPoint`, `contact_name`, `contact_email`, `contact_phone_no`) are excluded, and HTML/free-text excerpts are stripped and redacted for embedded emails and phone numbers.
- **SSRF-Hardened Networking:** Enforces HTTPS-only connections to the official allowlisted procurement hosts, blocks private/loopback/link-local/metadata IP resolutions, validates redirects, and caps response sizes.
- **Exact Micro-USD PPE Ledger:** Supports Apify Pay-Per-Event (PPE) billing with `math.isfinite()` protection for Unlimited platform runs and graceful soft-stopping under finite budget caps.

---

## Pay-Per-Event (PPE) Pricing

| Event Name | Description | Unit Price (USD) |
| --- | --- | ---: |
| `apify-actor-start` | Charged once per Actor run initialization | `$0.005` |
| `tender-source-query` | Charged per paginated official procurement API request | `$0.010` |
| `tender-notice-enriched` | Charged per deduplicated, scored tender notice emitted | `$0.003` |

Example run (2 sources x 2 pages = 4 API queries, 20 enriched tenders): `$0.005 + 4 × $0.010 + 20 × $0.003 = $0.105`.

---

## Input Configuration

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `query` | string | `"software"` | Primary search query sent to supported APIs and relevance matcher. |
| `keywords` | stringList | `["software", "cloud", "data"]` | Additional OR-matched keywords across titles, descriptions, categories, and CPV codes. |
| `sources` | stringList | `["uk_fts", "world_bank"]` | Official procurement feeds to poll (`uk_fts`, `world_bank`). |
| `stages` | stringList | `["tender", "planning"]` | Procurement lifecycle stages (`tender`, `planning`, `award`). |
| `countries` | stringList | `[]` | Optional country filter (e.g., `United Kingdom`, `UK`, `Kenya`, `Uzbekistan`). |
| `minValueAmount` | integer | `0` | Minimum disclosed estimated value in native currency (`0` keeps undisclosed notices). |
| `lookbackDays` | integer | `30` | Lookback window in days (`1`–`365`). |
| `onlyOpen` | boolean | `true` | Excludes contract awards and notices whose submission deadline has passed. |
| `maxPagesPerSource` | integer | `2` | Maximum paginated API requests per source (`1`–`10`). |
| `maxOutputItems` | integer | `20` | Maximum ranked tenders emitted (`1`–`200`). |
| `maxBudgetCents` | integer | `0` | Optional soft budget cap in USD cents (`0` inherits Apify spending limit). |

---

## Output Artifacts

1. **Dataset (`items`):** Ranked, deduplicated tender notice objects containing `priority_score`, `urgency_tier`, `source`, `notice_id`, `external_id`, `title`, `summary`, `buyer_name`, `country`, `stage`, `estimated_value`, `currency`, `published_date`, `deadline_date`, `days_until_deadline`, `matched_keywords`, `cpv_codes`, and `notice_url`.
2. **Key-Value Store `OUTPUT`:** Full JSON execution report with per-source telemetry, deduplication counts, PPE billing breakdown, and returned tenders.
3. **Key-Value Store `TENDER_BRIEF.md`:** Executive Markdown brief with source coverage table, ranked opportunity table, and top-10 action cards.

---

## Local CLI Usage

No third-party dependencies are required for local CLI or MCP mode (Python 3.9+ standard library only).

```bash
# Search live UK FTS + World Bank software tenders (JSON output)
python3 -B -m src.main --query "software" --max-output-items 10

# Emit an executive Markdown brief to stdout and save both artifacts
python3 -B -m src.main \
  --query "cloud" \
  --keywords "cloud,cybersecurity,data" \
  --lookback-days 30 \
  --max-output-items 15 \
  --format markdown \
  --output-json ./out/tenders.json \
  --output-md ./out/TENDER_BRIEF.md
```

---

## MCP Server Integration (JSON-RPC 2.0 over stdio)

Start the MCP server directly:

```bash
python3 -B -m src.main --mcp
```

Example MCP client configuration (Claude Desktop / Cursor / Windsurf):

```json
{
  "mcpServers": {
    "global-tender-radar": {
      "command": "python3",
      "args": ["-B", "-m", "src.main", "--mcp"],
      "cwd": "/path/to/global-tender-radar-mcp"
    }
  }
}
```

### Exposed MCP Tools

- `search_global_tenders`: Queries UK FTS + World Bank APIs and returns ranked, deduplicated tender JSON plus PPE ledger telemetry.
- `get_tender_brief`: Returns an executive Markdown procurement brief ready for Slack, email, or capture review.
- `list_supported_sources`: Returns static catalog metadata, official API endpoints, licensing, and zero-PII policy.

### Exposed MCP Resources

- `tender-radar://sources`: JSON catalog of supported official public procurement APIs.
- `tender-radar://pricing`: JSON Pay-Per-Event pricing schedule.

---

## Testing

```bash
python3 -B -m unittest discover -s tests -v
```

---

## Upgrade to Production Automation, White-Label Packs & 24×7 Hosted MCP

- **Vertical Toolkit:** [**MCP Production Starter Kit ($29 Solo / $49 Team)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit) — 5 Python stdlib & TypeScript MCP server templates (`stdio` + Streamable HTTP) with SSRF DNS-pinning, Zero-PII scrubbing, and PPE budget circuit breakers.
- **Full 10-in-1 Engineering, FinOps, GEO & DevSecOps Suite (Save 60%+):** Unlock the [**DevPulse All-Access Bundle ($99 Solo / $149 Team)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle).
- **Automated GitHub CI/CD PR Blocking Gate:** Enforce OpenAPI diffs, security headers, `llms.txt`, and SSRF checks on every PR with [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate).
- **24×7 Hosted Cloud MCP & Apify Store:** Run zero-config scheduled jobs on [Apify Store (`devpulse_labs/global-tender-radar-mcp`)](https://apify.com/devpulse_labs/global-tender-radar-mcp) or wire Claude Desktop, Cursor, and Windsurf directly to [`https://mcp.apify.com/?actors=devpulse_labs/global-tender-radar-mcp`](https://mcp.apify.com/?actors=devpulse_labs/global-tender-radar-mcp) · [GitHub Source](https://github.com/allengoldon/global-tender-radar-mcp).
