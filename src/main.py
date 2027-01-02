"""Apify Actor and local CLI entrypoint for Global Public Procurement & Tender Radar."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from src.engine import RadarEngine
from src.mcp_server import run_mcp_http, run_mcp_stdio
from src.models import RadarConfig, SUPPORTED_SOURCES, SUPPORTED_STAGES


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="global-tender-radar-mcp",
        description=(
            "Query live public procurement tenders from UK Find a Tender Service (OCDS) "
            "and World Bank Procurement Notices."
        ),
    )
    parser.add_argument("--query", type=str, default=None, help="Primary search query.")
    parser.add_argument(
        "--keywords",
        type=str,
        default=None,
        help="Comma-separated keywords (OR-matched alongside --query).",
    )
    parser.add_argument(
        "--sources",
        type=str,
        default=",".join(SUPPORTED_SOURCES),
        help="Comma-separated sources: uk_fts,world_bank.",
    )
    parser.add_argument(
        "--stages",
        type=str,
        default="tender,planning",
        help=f"Comma-separated stages: {','.join(SUPPORTED_STAGES)}.",
    )
    parser.add_argument(
        "--countries",
        type=str,
        default="",
        help="Optional comma-separated country names or ISO shortcuts.",
    )
    parser.add_argument(
        "--min-value",
        type=float,
        default=0.0,
        help="Minimum disclosed contract value in notice native currency.",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=30,
        help="Lookback window in days (1-365).",
    )
    parser.add_argument(
        "--include-closed",
        action="store_true",
        help="Include expired deadlines and closed notices.",
    )
    parser.add_argument(
        "--include-awards",
        action="store_true",
        help="Also include contract award notices.",
    )
    parser.add_argument(
        "--max-pages-per-source",
        type=int,
        default=2,
        help="Max paginated API calls per procurement source (1-10).",
    )
    parser.add_argument(
        "--max-output-items",
        type=int,
        default=20,
        help="Max ranked tenders to return (1-200).",
    )
    parser.add_argument(
        "--max-budget-usd",
        type=float,
        default=None,
        help="Optional finite PPE budget cap in USD.",
    )
    parser.add_argument(
        "--format",
        choices=("json", "markdown"),
        default="json",
        help="Stdout format for local CLI execution.",
    )
    parser.add_argument(
        "--output-json",
        type=str,
        default=None,
        help="Optional file path to write the full JSON report.",
    )
    parser.add_argument(
        "--output-md",
        type=str,
        default=None,
        help="Optional file path to write the Markdown tender brief.",
    )
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Run as a JSON-RPC 2.0 stdio Model Context Protocol (MCP) server.",
    )
    parser.add_argument(
        "--mcp-http",
        action="store_true",
        help="Run as a Hosted JSON-RPC 2.0 HTTP MCP server (default 127.0.0.1:8080).",
    )
    parser.add_argument(
        "--http-host",
        type=str,
        default="127.0.0.1",
        help="Bind host for --mcp-http mode.",
    )
    parser.add_argument(
        "--http-port",
        type=int,
        default=8080,
        help="Bind port for --mcp-http mode.",
    )
    return parser


def _config_from_cli_args(args: argparse.Namespace) -> RadarConfig:
    raw: Dict[str, Any] = {
        "sources": args.sources,
        "stages": args.stages,
        "countries": args.countries,
        "min_value_amount": args.min_value,
        "lookback_days": args.lookback_days,
        "only_open": not args.include_closed,
        "include_awards": args.include_awards,
        "max_pages_per_source": args.max_pages_per_source,
        "max_output_items": args.max_output_items,
    }
    if args.query is not None:
        raw["query"] = args.query
    if args.keywords is not None:
        raw["keywords"] = args.keywords
    if args.max_budget_usd is not None:
        raw["max_budget_usd"] = args.max_budget_usd

    return RadarConfig.from_input(
        raw,
        env_max_charge_usd=os.environ.get("ACTOR_MAX_TOTAL_CHARGE_USD"),
    )


def run_cli(
    argv: Optional[Sequence[str]] = None,
    engine: Optional[RadarEngine] = None,
) -> int:
    """Execute the standalone CLI or MCP stdio server."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.mcp:
        return run_mcp_stdio(engine=engine)
    if args.mcp_http:
        return run_mcp_http(host=args.http_host, port=args.http_port, engine=engine)

    config = _config_from_cli_args(args)
    active_engine = engine or RadarEngine()
    result = active_engine.run(config)
    summary = result.to_summary_dict()

    if args.output_json:
        out_json = Path(args.output_json)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(
            json.dumps(summary, indent=2, ensure_ascii=True) + "\n",
            encoding="utf-8",
        )

    if args.output_md:
        out_md = Path(args.output_md)
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(result.markdown_brief, encoding="utf-8")

    if args.format == "markdown":
        sys.stdout.write(result.markdown_brief)
    else:
        sys.stdout.write(json.dumps(summary, indent=2, ensure_ascii=True) + "\n")
    sys.stdout.flush()
    return 0


async def run_apify_actor() -> None:
    """Run inside the Apify platform runtime with PPE charging and Dataset/KV outputs."""
    from apify import Actor  # type: ignore[import-not-found]

    async with Actor:
        if os.environ.get("APIFY_META_ORIGIN", "").strip().upper() == "STANDBY":
            standby_port = int(os.environ.get("ACTOR_STANDBY_PORT", "8080"))
            Actor.log.info(
                f"Starting Global Tender Radar Hosted MCP HTTP server on 0.0.0.0:{standby_port}"
            )
            await asyncio.to_thread(run_mcp_http, "0.0.0.0", standby_port, RadarEngine())
            return

        raw_input = await Actor.get_input() or {}
        config = RadarConfig.from_input(
            raw_input,
            env_max_charge_usd=os.environ.get("ACTOR_MAX_TOTAL_CHARGE_USD"),
        )
        engine = RadarEngine()
        result = await asyncio.to_thread(engine.run, config)

        # Charge recorded PPE events via Apify SDK when supported by runtime.
        charge_fn = getattr(Actor, "charge", None)
        if callable(charge_fn):
            for event_name, count in result.billing.get("events", {}).items():
                if count > 0:
                    try:
                        await charge_fn(event_name=event_name, count=int(count))
                    except Exception as exc:  # pragma: no cover - platform SDK fallback
                        Actor.log.warning(
                            f"PPE charge warning for {event_name} x{count}: {exc}"
                        )

        if result.tenders:
            await Actor.push_data([t.to_dict() for t in result.tenders])

        await Actor.set_value("OUTPUT", result.to_summary_dict())
        await Actor.set_value(
            "TENDER_BRIEF.md",
            result.markdown_brief,
            content_type="text/markdown",
        )
        Actor.log.info(
            f"Completed Global Tender Radar run: scanned={result.total_scanned}, "
            f"returned={result.total_returned}, total_usd={result.billing.get('total_usd')}"
        )


def _should_use_apify_runtime(argv: Sequence[str]) -> bool:
    if argv:
        return False
    if os.environ.get("APIFY_IS_AT_HOME", "").strip().lower() in ("1", "true", "yes"):
        return True
    try:
        import apify  # noqa: F401  # type: ignore[import-not-found]
    except ImportError:
        return False
    return bool(os.environ.get("APIFY_DEFAULT_KEY_VALUE_STORE_ID"))


def main(argv: Optional[Sequence[str]] = None) -> int:
    effective_argv = list(sys.argv[1:] if argv is None else argv)
    if _should_use_apify_runtime(effective_argv):
        asyncio.run(run_apify_actor())
        return 0
    return run_cli(effective_argv)


if __name__ == "__main__":
    raise SystemExit(main())
