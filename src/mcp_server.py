"""JSON-RPC 2.0 stdio Model Context Protocol (MCP) Server for Global Tender Radar."""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, IO, List, Mapping, Optional

from src import __version__
from src.engine import RadarEngine
from src.models import RadarConfig
from src.sources import get_supported_sources_catalog

MCP_PROTOCOL_VERSION: str = "2024-11-05"
PACKAGE_ROOT: Path = Path(__file__).resolve().parent.parent


def _load_pricing_plan() -> Dict[str, Any]:
    plan_path = PACKAGE_ROOT / ".actor" / "pay_per_event_plan.json"
    if plan_path.is_file():
        return json.loads(plan_path.read_text(encoding="utf-8"))
    return {"pricingModel": "PAY_PER_EVENT", "events": []}


TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "search_global_tenders",
        "description": (
            "Search live public procurement tenders from UK Find a Tender Service (OCDS) "
            "and World Bank Procurement Notices with deadline urgency scoring, value/country "
            "filtering, deduplication, and PII scrubbing."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Primary search query (for example: software, cloud, cybersecurity).",
                    "default": "software",
                },
                "keywords": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional additional OR-matched keywords.",
                },
                "sources": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Subset of ['uk_fts', 'world_bank'].",
                },
                "stages": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Subset of ['tender', 'planning', 'award'].",
                },
                "countries": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional country filters.",
                },
                "min_value_amount": {
                    "type": "number",
                    "description": "Minimum disclosed contract value in native currency.",
                    "default": 0,
                },
                "lookback_days": {
                    "type": "integer",
                    "description": "Lookback window in days (1-365).",
                    "default": 30,
                },
                "only_open": {
                    "type": "boolean",
                    "description": "Exclude awards and expired deadlines.",
                    "default": True,
                },
                "max_pages_per_source": {
                    "type": "integer",
                    "description": "Maximum API pages per source (1-10).",
                    "default": 2,
                },
                "max_output_items": {
                    "type": "integer",
                    "description": "Maximum ranked tenders to return (1-200).",
                    "default": 15,
                },
                "max_budget_usd": {
                    "type": "number",
                    "description": "Optional finite PPE budget cap in USD.",
                },
            },
        },
    },
    {
        "name": "get_tender_brief",
        "description": (
            "Generate an executive Markdown tender intelligence brief summarizing "
            "the highest-priority UK FTS and World Bank public procurement opportunities."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "default": "software"},
                "keywords": {"type": "array", "items": {"type": "string"}},
                "sources": {"type": "array", "items": {"type": "string"}},
                "countries": {"type": "array", "items": {"type": "string"}},
                "lookback_days": {"type": "integer", "default": 30},
                "only_open": {"type": "boolean", "default": True},
                "max_output_items": {"type": "integer", "default": 10},
            },
        },
    },
    {
        "name": "list_supported_sources",
        "description": (
            "List official public procurement APIs supported by Global Tender Radar, "
            "including standards, coverage, licensing, and zero-PII compliance policy."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]


RESOURCE_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "uri": "tender-radar://sources",
        "name": "Supported Public Procurement Sources",
        "description": "Official API catalog and zero-PII compliance policy.",
        "mimeType": "application/json",
    },
    {
        "uri": "tender-radar://pricing",
        "name": "Pay-Per-Event Pricing Plan",
        "description": "Apify Pay-Per-Event (PPE) event definitions and USD rates.",
        "mimeType": "application/json",
    },
]


class TenderRadarMcpServer:
    """Stateless JSON-RPC 2.0 MCP server wrapping RadarEngine."""

    def __init__(self, engine: Optional[RadarEngine] = None) -> None:
        self._engine = engine or RadarEngine()

    def handle_request(self, request: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
        """Process a single JSON-RPC 2.0 request object and return a response dict (or None for notifications)."""
        if not isinstance(request, Mapping):
            return self._error(None, -32600, "Invalid Request: expected JSON object.")

        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params") if isinstance(request.get("params"), Mapping) else {}

        if not isinstance(method, str) or not method:
            return self._error(req_id, -32600, "Invalid Request: missing method.")

        # Notifications carry no id and expect no reply.
        if method.startswith("notifications/"):
            return None

        if method == "initialize":
            return self._result(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                    },
                    "serverInfo": {
                        "name": "global-tender-radar-mcp",
                        "version": __version__,
                    },
                },
            )

        if method == "ping":
            return self._result(req_id, {})

        if method == "tools/list":
            return self._result(req_id, {"tools": TOOL_DEFINITIONS})

        if method == "tools/call":
            return self._handle_tool_call(req_id, params)

        if method == "resources/list":
            return self._result(req_id, {"resources": RESOURCE_DEFINITIONS})

        if method == "resources/read":
            return self._handle_resource_read(req_id, params)

        return self._error(req_id, -32601, f"Method not found: {method}")

    def _handle_tool_call(
        self, req_id: Any, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        tool_name = str(params.get("name") or "").strip()
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, Mapping):
            return self._error(req_id, -32602, "Tool arguments must be a JSON object.")

        if tool_name == "list_supported_sources":
            payload = {"sources": get_supported_sources_catalog()}
            return self._result(
                req_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(payload, indent=2, ensure_ascii=True),
                        }
                    ],
                    "structuredContent": payload,
                    "isError": False,
                },
            )

        if tool_name == "search_global_tenders":
            config = RadarConfig.from_input(arguments)
            result = self._engine.run(config)
            summary = result.to_summary_dict()
            return self._result(
                req_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(summary, indent=2, ensure_ascii=True),
                        }
                    ],
                    "structuredContent": summary,
                    "isError": False,
                },
            )

        if tool_name == "get_tender_brief":
            config = RadarConfig.from_input(arguments)
            result = self._engine.run(config)
            return self._result(
                req_id,
                {
                    "content": [{"type": "text", "text": result.markdown_brief}],
                    "structuredContent": {
                        "run_timestamp": result.run_timestamp,
                        "total_returned": result.total_returned,
                        "billing": result.billing,
                        "markdown_brief": result.markdown_brief,
                    },
                    "isError": False,
                },
            )

        return self._error(req_id, -32602, f"Unknown tool: {tool_name}")

    def _handle_resource_read(
        self, req_id: Any, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        uri = str(params.get("uri") or "").strip()
        if uri == "tender-radar://sources":
            text = json.dumps(get_supported_sources_catalog(), indent=2, ensure_ascii=True)
            return self._result(
                req_id,
                {
                    "contents": [
                        {"uri": uri, "mimeType": "application/json", "text": text}
                    ]
                },
            )
        if uri == "tender-radar://pricing":
            text = json.dumps(_load_pricing_plan(), indent=2, ensure_ascii=True)
            return self._result(
                req_id,
                {
                    "contents": [
                        {"uri": uri, "mimeType": "application/json", "text": text}
                    ]
                },
            )
        return self._error(req_id, -32602, f"Unknown resource URI: {uri}")

    def serve_stdio(
        self,
        stdin: Optional[IO[str]] = None,
        stdout: Optional[IO[str]] = None,
    ) -> None:
        """Serve newline-delimited JSON-RPC 2.0 MCP traffic over stdio."""
        in_stream = stdin or sys.stdin
        out_stream = stdout or sys.stdout

        for raw_line in in_stream:
            line = raw_line.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
            except json.JSONDecodeError as exc:
                resp = self._error(None, -32700, f"Parse error: {exc}")
                out_stream.write(json.dumps(resp, ensure_ascii=True) + "\n")
                out_stream.flush()
                continue

            response = self.handle_request(request)
            if response is not None:
                out_stream.write(json.dumps(response, ensure_ascii=True) + "\n")
                out_stream.flush()

    @staticmethod
    def _result(req_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _error(req_id: Any, code: int, message: str) -> Dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        }


def make_mcp_http_server(
    host: str = "127.0.0.1",
    port: int = 8080,
    engine: Optional[RadarEngine] = None,
) -> ThreadingHTTPServer:
    """Create a Hosted/Streamable JSON-RPC 2.0 HTTP server wrapping TenderRadarMcpServer."""
    mcp = TenderRadarMcpServer(engine=engine)

    class _McpHttpHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            if self.path in ("/", "/health", "/healthz"):
                self._send_json(
                    200,
                    {
                        "status": "ok",
                        "server": "global-tender-radar-mcp",
                        "version": __version__,
                        "mcp_endpoint": "/mcp",
                    },
                )
                return
            self._send_json(404, {"error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path not in ("/mcp", "/"):
                self._send_json(404, {"error": "Not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(400, {"error": "Invalid Content-Length"})
                return
            if length <= 0 or length > 1_048_576:
                self._send_json(400, {"error": "Invalid request body size"})
                return
            raw = self.rfile.read(length)
            try:
                req_obj = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._send_json(
                    400,
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32700, "message": f"Parse error: {exc}"},
                    },
                )
                return
            resp = mcp.handle_request(req_obj)
            if resp is None:
                self.send_response(204)
                self.end_headers()
                return
            self._send_json(200, resp)

    return ThreadingHTTPServer((host, port), _McpHttpHandler)


def run_mcp_stdio(engine: Optional[RadarEngine] = None) -> int:
    server = TenderRadarMcpServer(engine=engine)
    server.serve_stdio()
    return 0


def run_mcp_http(
    host: str = "127.0.0.1",
    port: int = 8080,
    engine: Optional[RadarEngine] = None,
) -> int:
    httpd = make_mcp_http_server(host=host, port=port, engine=engine)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0
