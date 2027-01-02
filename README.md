# Global Public Procurement & Tender Radar (UK FTS + World Bank) MCP

[![MCP Registry](https://img.shields.io/badge/MCP_Registry-io.github.allengoldon%2Fglobal--tender--radar--mcp-0ea5e9)](https://github.com/allengoldon/global-tender-radar-mcp) [![Glama MCP](https://img.shields.io/badge/Glama-MCP_Ready-10b981)](https://glama.ai/mcp/servers) [![Cline Install](https://img.shields.io/badge/Cline-llms--install.md-6366f1)](./llms-install.md) [![Hosted HTTP MCP](https://img.shields.io/badge/Apify_Standby-%2Fmcp_Streamable_HTTP-f59e0b)](https://mcp.apify.com/?actors=devpulse_labs/global-tender-radar-mcp) [![License: MIT](https://img.shields.io/badge/License-MIT-slate)](./LICENSE)

**Monitor live government and multilateral procurement tenders across the official UK Find a Tender Service (OCDS 1.1 API) and World Bank Procurement Notices API v2 with deadline urgency scoring, value filtering, and cross-source deduplication — zero scraping, zero API keys.**

| ☁️ Try Hosted Cloud MCP (24×7) | ⚡ Run Zero-Install via `uvx` | 📄 White-Label Preview & Starter Kit |
| --- | --- | --- |
| [**Launch on Apify Cloud MCP →**](https://mcp.apify.com/?actors=devpulse_labs/global-tender-radar-mcp)<br>[Apify Store (`devpulse_labs`)](https://apify.com/devpulse_labs/global-tender-radar-mcp) | [**Copy `.vscode/mcp.json` & `uvx` →**](#quick-start-zero-install-uvx--ide-mcp-setup)<br>[GitHub Source](https://github.com/allengoldon/global-tender-radar-mcp) | [**Preview White-Label RegTech PDF (`Cmd/Ctrl+P`) →**](https://allengoldon.github.io/previews/us-regulatory-sec-federal-register-dossier.html)<br>[**Buy MCP Starter Kit ($29/$49)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit) · [**All-Access ($99/$149)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle) |

> **Free Browser Sandboxes, Playbook & CI Gate:** [**Free MCP Client Sandbox Tester**](https://allengoldon.github.io/mcp-client-sandbox-tester/) · [**Free n8n Workflow JSON Auditor Studio**](https://allengoldon.github.io/n8n-workflow-json-auditor-studio/) · [**MCP Server SSRF & DNS-Pinning Production Guide**](https://allengoldon.github.io/guides/mcp-server-ssrf-dns-pinning-production-guide.html) · [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate)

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
  "deadline_date": "2027-01-22T17:00:00Z",
  "days_until_deadline": 20,
  "urgency_tier": "high",
  "matched_keywords": ["cloud", "software"],
  "priority_score": 88.5,
  "notice_url": "https://www.find-tender.service.gov.uk/Notice/004192-2027"
}
```

Sample `TENDER_BRIEF.md` Top Ranked Opportunities:

| # | Score | Urgency | Source | Country | Est. Value | Deadline (UTC) | Title |
| ---: | ---: | --- | --- | --- | --- | --- | --- |
| 1 | 88.5 | high | `uk_fts` | United Kingdom | GBP 2,400,000 | 2027-01-22 (20d) | [Cloud Security Telemetry & Zero-Trust SOC Modernization](https://www.find-tender.service.gov.uk/Notice/004192-2027) |

---

## Quick Start: Zero-Install `uvx` & IDE MCP Setup

No third-party dependencies required for local CLI or MCP mode (Python 3.9+ standard library only).

### 1. Run Immediately via `uvx` (Zero Clone)

```bash
# Search live UK FTS + World Bank software & cloud tenders via uvx
uvx --from git+https://github.com/allengoldon/global-tender-radar-mcp \
  global-tender-radar-mcp \
  --query "cloud" \
  --keywords "cloud,cybersecurity,software" \
  --format markdown

# Local CLI run exporting JSON + TENDER_BRIEF.md
python3 -B -m src.main \
  --query "cloud" \
  --keywords "cloud,cybersecurity,data" \
  --lookback-days 30 \
  --max-output-items 15 \
  --format markdown \
  --output-json ./out/tenders.json \
  --output-md ./out/TENDER_BRIEF.md
```

### 2. Claude Code CLI (One-Command Setup — Local `uvx` or Hosted HTTP)

```bash
# Option A: Zero-clone local stdio via uvx (no API key required)
claude mcp add global-tender-radar -- uvx --from git+https://github.com/allengoldon/global-tender-radar-mcp global-tender-radar-mcp --mcp

# Option B: Direct Apify Hosted Streamable HTTP MCP (24x7 Standby)
claude mcp add --transport http global-tender-radar "https://mcp.apify.com/?actors=devpulse_labs/global-tender-radar-mcp"
```

### 3. VS Code (`.vscode/mcp.json`)

```json
{
  "servers": {
    "global-tender-radar": {
      "type": "stdio",
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/allengoldon/global-tender-radar-mcp",
        "global-tender-radar-mcp",
        "--mcp"
      ]
    }
  }
}
```

### 4. Claude Desktop, Cursor, Windsurf & Cline (`mcpServers`)

Paste into **`claude_desktop_config.json`** (Claude Desktop), **`.cursor/mcp.json`** (Cursor), **`~/.codeium/windsurf/mcp_config.json`** (Windsurf), or **`cline_mcp_settings.json`** (Cline — see also AI auto-install guide [`llms-install.md`](./llms-install.md)):

```json
{
  "mcpServers": {
    "global-tender-radar": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/allengoldon/global-tender-radar-mcp",
        "global-tender-radar-mcp",
        "--mcp"
      ]
    }
  }
}
```

### 5. Hosted Streamable JSON-RPC 2.0 HTTP Mode (`/mcp` & `/healthz`)

- **One-Click Cloud MCP (Apify Standby / Smithery Direct-Connect):** [`https://mcp.apify.com/?actors=devpulse_labs/global-tender-radar-mcp`](https://mcp.apify.com/?actors=devpulse_labs/global-tender-radar-mcp)
- **Apify Store Actor:** [`https://apify.com/devpulse_labs/global-tender-radar-mcp`](https://apify.com/devpulse_labs/global-tender-radar-mcp)
- **Local Self-Hosted HTTP MCP:** `python3 -B -m src.main --mcp-http --http-host 127.0.0.1 --http-port 8080`
- **Cline AI Agent Auto-Install Spec & 400×400 Marketplace Icon:** [`llms-install.md`](./llms-install.md) · [`assets/icon-400.png`](./assets/icon-400.png)
---

## Free CLI/MCP vs. Commercial Production Kits ($29–$49 / $99–$149 Bundle)

| Capability | Free Open-Source CLI & MCP (MIT) | [MCP Production Starter Kit ($29 Starter / $49 Pro)](https://havsoul.gumroad.com/l/mcp-production-starter-kit) | [DevPulse All-Access Bundle ($99 Solo / $149 Team)](https://havsoul.gumroad.com/l/devpulse-all-access-bundle) |
| --- | :---: | :---: | :---: |
| Live UK FTS (OCDS) + World Bank Procurement JSON + `TENDER_BRIEF.md` | ✅ | ✅ | ✅ |
| `uvx` Stdio MCP Server + Apify Cloud MCP integration | ✅ | ✅ | ✅ |
| **5 Hardened Python & TypeScript MCP Server Templates (DNS-Pinned SSRF + PPE Guards)** | — | ✅ | ✅ |
| **White-label Print/PDF Compliance Dossiers & n8n B2B Automation Packs** ([Live Preview](https://allengoldon.github.io/previews/us-regulatory-sec-federal-register-dossier.html)) | — | — | ✅ |
| **All 10+ GovTech, RegTech, DevSecOps, AI FinOps & MCP Starter Kits (Save 60%+)** | — | — | ✅ |
| **Pricing Model** | Free (MIT) / Pay-Per-Event on Apify | **One-time purchase (Commercial source license)** | **One-time purchase (All future v1.x updates)** |

---

## Key Capabilities

- **100% Official Public APIs (Zero API Keys, Zero Scraping):**
  - **UK Find a Tender Service (OCDS):** `https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages` (UK Open Government Licence v3.0).
  - **World Bank Procurement Notices:** `https://search.worldbank.org/api/v2/procnotices` (World Bank Open Data).
- **Unified Schema, Deduplication & Urgency Scoring (0–100):** Normalizes OCDS releases and World Bank notices (REOI, IFB, RFP, GPN, Awards), collapses duplicates, and scores deadlines (`critical`, `high`, `medium`, `low`, `rolling`).
- **Zero-PII & SSRF Hardening:** Excludes personal buyer contact fields (`contactPoint`, `contact_email`, `contact_phone_no`), enforces HTTPS allowlist strictly to official procurement hosts, validates redirects, and supports exact micro-USD PPE budget soft-stops.

---

## Pay-Per-Event (PPE) Pricing & Input Configuration

| Event Name | Description | Unit Price (USD) |
| --- | --- | ---: |
| `apify-actor-start` | Charged once per Actor run initialization | `$0.005` |
| `tender-source-query` | Charged per paginated official procurement API request | `$0.010` |
| `tender-notice-enriched` | Charged per deduplicated, scored tender notice emitted | `$0.003` |

Example run (4 API queries + 20 enriched tenders): `$0.005 + 4 × $0.010 + 20 × $0.003 = $0.105`.

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `query` / `keywords` | string / stringList | `"software"` / `["software","cloud","data"]` | Primary query and OR-matched keywords across titles/CPV codes. |
| `sources` / `stages` | stringList | `["uk_fts","world_bank"]` / `["tender","planning"]` | Procurement feeds and lifecycle stages. |
| `countries` / `minValueAmount` | stringList / integer | `[]` / `0` | Country filter and minimum disclosed contract value. |
| `lookbackDays` / `onlyOpen` | integer / boolean | `30` / `true` | Lookback window (`1`–`365`d) and open-deadline filter. |
| `maxOutputItems` / `maxBudgetCents` | integer | `20` / `0` | Max ranked notices (`1`–`200`) and optional soft budget cap. |

### Exposed MCP Tools & Resources

- **Tools:** `search_global_tenders`, `get_tender_brief`, `list_supported_sources`
- **Resources:** `tender-radar://sources`, `tender-radar://pricing`
- **Output Artifacts:** Apify Dataset (`items`), Key-Value Store `OUTPUT`, Key-Value Store `TENDER_BRIEF.md`.

---

## Testing

```bash
python3 -B -m unittest discover -s tests -v
```

---

## Upgrade to Production Automation, White-Label Packs & 24×7 Hosted MCP

- **Vertical Toolkit:** [**MCP Production Starter Kit ($29 Starter / $49 Pro)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit) — 5 Python stdlib & TypeScript MCP server templates (`stdio` + Streamable HTTP) with SSRF DNS-pinning, Zero-PII scrubbing, and PPE budget circuit breakers ([**White-Label PDF Preview**](https://allengoldon.github.io/previews/us-regulatory-sec-federal-register-dossier.html) — `Cmd/Ctrl+P`).
- **Full 10-in-1 Engineering, FinOps, GEO & DevSecOps Suite (Save 60%+):** Unlock [**DevPulse All-Access Bundle ($99 Solo / $149 Team)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle).
- **Automated GitHub CI/CD PR Blocking Gate:** Install [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate) ([Source](https://github.com/allengoldon/devpulse-ai-ready-pr-gate)).
- **24×7 Hosted Cloud MCP & Apify Store:** Run zero-config scheduled jobs on [Apify Store (`devpulse_labs/global-tender-radar-mcp`)](https://apify.com/devpulse_labs/global-tender-radar-mcp) or wire Claude Desktop, Cursor, and Windsurf directly to [`https://mcp.apify.com/?actors=devpulse_labs/global-tender-radar-mcp`](https://mcp.apify.com/?actors=devpulse_labs/global-tender-radar-mcp) · [GitHub Source](https://github.com/allengoldon/global-tender-radar-mcp).
