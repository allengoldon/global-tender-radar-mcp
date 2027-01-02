# AI Agent Installation Guide (`llms-install.md`) — `global-tender-radar-mcp`

> **Machine-readable setup specification for Cline, Claude Code, Cursor, Windsurf, VS Code, and autonomous MCP clients.**

## Server Identity
- **Name:** `Global Public Procurement & Tender Radar (UK FTS + World Bank) MCP`
- **Official MCP Registry ID:** `io.github.allengoldon/global-tender-radar-mcp`
- **Repository:** `https://github.com/allengoldon/global-tender-radar-mcp`
- **Hosted Streamable HTTP MCP Endpoint (Apify Standby):** `https://mcp.apify.com/?actors=devpulse_labs/global-tender-radar-mcp`
- **Icon (400x400 PNG):** `./assets/icon-400.png`
- **License:** MIT
- **Runtime Requirements:** Python `>=3.9` (zero third-party runtime dependencies for local CLI / stdio / HTTP MCP)
- **Required API Keys / Secrets:** **None** for local `uvx` mode. For Hosted Apify Cloud MCP mode, pass `Authorization: Bearer <APIFY_TOKEN>`.
- **Exposed MCP Tools:** `search_public_tenders, get_tender_brief, list_procurement_sources`

---

## Option A — Recommended Zero-Clone Local Stdio (`uvx`, No API Key Required)

### 1. Cline (`cline_mcp_settings.json`) / Claude Desktop (`claude_desktop_config.json`) / Cursor (`.cursor/mcp.json`) / Windsurf (`~/.codeium/windsurf/mcp_config.json`)
Add the following entry under `"mcpServers"`:

```json
{
  "mcpServers": {
    "global-tender-radar": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/allengoldon/global-tender-radar-mcp", "global-tender-radar-mcp", "--mcp"],
      "disabled": false,
      "autoApprove": []
    }
  }
}
```

### 2. Claude Code CLI (One-Line Install)
```bash
claude mcp add global-tender-radar -- uvx --from git+https://github.com/allengoldon/global-tender-radar-mcp global-tender-radar-mcp --mcp
```

### 3. VS Code (`.vscode/mcp.json`)
```json
{
  "servers": {
    "global-tender-radar": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--from", "git+https://github.com/allengoldon/global-tender-radar-mcp", "global-tender-radar-mcp", "--mcp"]
    }
  }
}
```

---

## Option B — Hosted Streamable HTTP MCP (Apify Cloud Standby, Zero Local Python)

- **Endpoint:** `https://mcp.apify.com/?actors=devpulse_labs/global-tender-radar-mcp`
- **Transport:** `streamable-http`
- **Header:** `Authorization: Bearer <APIFY_TOKEN>` (obtain a free Apify token at `https://console.apify.com/settings/integrations`)

```bash
claude mcp add --transport http global-tender-radar "https://mcp.apify.com/?actors=devpulse_labs/global-tender-radar-mcp"
```

### Local Self-Hosted Streamable HTTP Server (`/mcp` & `/healthz`)
```bash
uvx --from git+https://github.com/allengoldon/global-tender-radar-mcp global-tender-radar-mcp --mcp-http --http-host 127.0.0.1 --http-port 8080
```

---

## Verification Command (Read-Only Smoke Check)
```bash
uvx --from git+https://github.com/allengoldon/global-tender-radar-mcp global-tender-radar-mcp --query software --lookback-days 30 --max-pages-per-source 1 --max-output-items 3 --format json
```

## Commercial White-Label Reports & Production Kits
- **Vertical Kit:** [MCP Production Starter Kit ($29/$49)](https://havsoul.gumroad.com/l/mcp-production-starter-kit)
- **All-Access Bundle ($99 Solo / $149 Team):** https://havsoul.gumroad.com/l/devpulse-all-access-bundle
