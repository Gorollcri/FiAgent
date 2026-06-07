"""MCP server exposing finance data tools for fiAgent."""
from __future__ import annotations

import logging
import os
from pathlib import Path
from time import perf_counter

from mcp.server.fastmcp import FastMCP

from tools.finance import akshare_finance_query as run_akshare_finance_query
from tools.finance.akshare_finance import preload_akshare
from tools.finance.akshare_finance import akshare_stock_hist as run_akshare_stock_hist
from tools.finance.akshare_finance import get_finance_logger


# Use the shared logger — get_finance_logger() is idempotent and will
# only add a handler once, avoiding duplicate-handler issues when both
# mcp_server.py and akshare_finance.py configure the same logger.
logger = get_finance_logger()
mcp = FastMCP("fiagent-finance-tools")
logger.info("mcp_server.initialized name=fiagent-finance-tools pid=%s", os.getpid())
logger.info("mcp_server.akshare_preload.start")
preload_akshare()
logger.info("mcp_server.akshare_preload.done")


@mcp.tool()
def akshare_finance_query(limit: int = 20) -> str:
    """Query Shanghai Stock Exchange market summary through AkShare.

    Calls `ak.stock_sse_summary()` and returns a JSON string with source,
    row_count, and compact records. This simple interface is intended to
    validate MCP-to-AkShare connectivity before adding richer finance tools.
    """
    started_at = perf_counter()
    logger.info("tool.akshare_finance_query.start limit=%s", limit)
    try:
        result = run_akshare_finance_query(limit=limit)
        elapsed_ms = (perf_counter() - started_at) * 1000
        logger.info(
            "tool.akshare_finance_query.done elapsed_ms=%.2f result_chars=%s",
            elapsed_ms,
            len(result),
        )
        return result
    except Exception as exc:
        elapsed_ms = (perf_counter() - started_at) * 1000
        logger.exception(
            "tool.akshare_finance_query.error elapsed_ms=%.2f error=%s: %s",
            elapsed_ms,
            type(exc).__name__,
            exc,
        )
        raise


@mcp.tool()
def akshare_stock_hist(
    symbol: str,
    start_date: str,
    end_date: str,
    period: str = "daily",
    adjust: str = "",
    limit: int = 100,
) -> str:
    """Query A-share stock historical K-line data through AkShare.

    **CRITICAL: You MUST ask the user for ALL required parameters before calling this tool. DO NOT guess or assume values.**

    Required parameters (MUST be provided by user):
    1. `symbol` - A valid A-share stock code (e.g. "000001", "600519"). NEVER invent codes.
    2. `start_date` - Query start date. Ask user explicitly.
    3. `end_date` - Query end date. Ask user explicitly.

    Optional parameters (use defaults if user doesn't specify):
    4. `period` - "daily" (default), "weekly", "monthly"
    5. `adjust` - "" (none, default), "qfq" (forward), "hfq" (backward)

    **Example interaction:**
    User: "查一下茅台最近的行情"
    You: "请问您想查询哪个时间段的数据？例如 2026-01-01 到 2026-05-31"

    Args:
        symbol: Stock code (e.g. "000001", "600519"). REQUIRED.
        start_date: Start date YYYYMMDD (e.g. "20260101"). REQUIRED - must ask user.
        end_date: End date YYYYMMDD (e.g. "20260531"). REQUIRED - must ask user.
        period: "daily" (default), "weekly", "monthly".
        adjust: "" (none), "qfq" (forward), "hfq" (backward).
        limit: Max records (1-500, default 100).

    Returns:
        JSON string with stock data or error.
    """
    started_at = perf_counter()
    logger.info(
        "tool.akshare_stock_hist.start symbol=%s start=%s end=%s period=%s adjust=%s",
        symbol, start_date, end_date, period, adjust,
    )
    try:
        result = run_akshare_stock_hist(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            period=period,
            adjust=adjust,
            limit=limit,
        )
        elapsed_ms = (perf_counter() - started_at) * 1000
        logger.info(
            "tool.akshare_stock_hist.done elapsed_ms=%.2f result_chars=%s",
            elapsed_ms,
            len(result),
        )
        return result
    except Exception as exc:
        elapsed_ms = (perf_counter() - started_at) * 1000
        logger.exception(
            "tool.akshare_stock_hist.error elapsed_ms=%.2f error=%s: %s",
            elapsed_ms,
            type(exc).__name__,
            exc,
        )
        raise


if __name__ == "__main__":
    logger.info("mcp_server.run.start pid=%s", os.getpid())
    mcp.run()
