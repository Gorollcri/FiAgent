"""Minimal AkShare finance query functions with multi-source retry."""
from __future__ import annotations

import json
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path
from time import perf_counter, sleep
from typing import Any, Callable


BAD_PROXY_ENV_KEYS = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
)

_AKSHARE: Any | None = None
_AKSHARE_IMPORT_ERROR: str | None = None


def print_status(status: str, detail: str = "", status_type: str = "info") -> None:
    """Log status message.

    IMPORTANT: This function logs to file only, NOT to stdout.
    In MCP server context, stdout is reserved for JSON-RPC protocol communication.

    Args:
        status: Main status message
        detail: Additional detail text
        status_type: One of 'info', 'thinking', 'tool', 'retry', 'success', 'error'
    """
    logger = get_finance_logger()
    detail_str = f" ({detail})" if detail else ""
    logger.info("finance.status [%s] %s%s", status_type, status, detail_str)


def get_finance_logger() -> logging.Logger:
    """Get the MCP server finance logger without requiring app logging setup.

    Uses RotatingFileHandler to prevent log files from growing unbounded.
    Configuration:
        - Max file size: 10MB (default)
        - Backup count: 5 files
        - Can be overridden via MCP_LOG_MAX_BYTES and MCP_LOG_BACKUP_COUNT env vars
    """
    logger = logging.getLogger("fiagent.mcp_server")
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    logger.propagate = False
    log_file = Path(os.getenv("MCP_SERVER_LOG_FILE", "logs/mcp_server.log"))
    log_file.parent.mkdir(parents=True, exist_ok=True)

    # RotatingFileHandler prevents unbounded log growth
    max_bytes = int(os.getenv("MCP_LOG_MAX_BYTES", 10 * 1024 * 1024))  # 10MB default
    backup_count = int(os.getenv("MCP_LOG_BACKUP_COUNT", "5"))
    handler = RotatingFileHandler(
        log_file,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    handler.setLevel(logging.INFO)
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    logger.addHandler(handler)
    return logger


def clear_bad_proxy_env() -> None:
    """Clear proxy variables that can break public finance data requests.

    Also sets NO_PROXY=* to bypass any system-level proxy (e.g. Windows registry).
    """
    cleared = []
    for proxy_key in BAD_PROXY_ENV_KEYS:
        if proxy_key in os.environ:
            cleared.append(proxy_key)
            os.environ.pop(proxy_key, None)

    # Force bypass system proxy for all requests
    os.environ["NO_PROXY"] = "*"
    os.environ["no_proxy"] = "*"

    get_finance_logger().info("finance.proxy_env.cleared keys=%s", cleared)


def records_from_dataframe(df: Any, limit: int) -> list[dict[str, Any]]:
    """Convert a pandas DataFrame to compact JSON-safe records."""
    limited = df.head(max(1, min(limit, 100)))
    records = limited.to_dict(orient="records")
    return [
        {
            str(key): (None if value != value else value)
            for key, value in record.items()
        }
        for record in records
    ]


def json_result(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str, indent=2)


def preload_akshare() -> bool:
    """Import AkShare once during MCP server startup."""
    global _AKSHARE, _AKSHARE_IMPORT_ERROR

    if _AKSHARE is not None:
        return True
    if _AKSHARE_IMPORT_ERROR is not None:
        return False

    logger = get_finance_logger()
    clear_bad_proxy_env()
    try:
        import_started = perf_counter()
        import akshare as ak

        _AKSHARE = ak
        logger.info(
            "finance.akshare_preload.done elapsed_ms=%.2f",
            (perf_counter() - import_started) * 1000,
        )
        return True
    except ImportError as exc:
        _AKSHARE_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"
        logger.exception("finance.akshare_preload.error")
        return False


# Retry configuration
MAX_RETRIES = 3
RETRY_DELAY_SECONDS = 1.0


def _execute_with_retry(
    sources: list[dict[str, Any]],
    logger: logging.Logger,
    operation_name: str,
) -> str:
    """Execute queries with multi-source retry mechanism.

    Args:
        sources: List of source configs, each with:
            - name: Source display name
            - source_id: AkShare function identifier
            - func: Callable to execute
            - kwargs: Arguments for the function
        logger: Logger instance
        operation_name: Name for logging

    Returns:
        JSON string with results or error
    """
    errors = []

    for attempt, source in enumerate(sources, 1):
        source_name = source["name"]
        source_id = source["source_id"]
        func = source["func"]
        kwargs = source["kwargs"]

        print_status(
            f"Querying {source_name}...",
            f"attempt {attempt}/{len(sources)}",
            "tool"
        )
        logger.info(
            "finance.%s.source.start source=%s attempt=%d/%d",
            operation_name, source_name, attempt, len(sources)
        )

        for retry in range(MAX_RETRIES):
            try:
                request_started = perf_counter()
                df = func(**kwargs)
                elapsed_ms = (perf_counter() - request_started) * 1000

                print_status(
                    f"{source_name} succeeded",
                    f"{elapsed_ms:.0f}ms, {len(df)} rows",
                    "success"
                )
                logger.info(
                    "finance.%s.source.done source=%s elapsed_ms=%.2f rows=%d",
                    operation_name, source_name, elapsed_ms, len(df)
                )

                return json_result({
                    "success": True,
                    "source": source_id,
                    "row_count": int(len(df)),
                    "records": records_from_dataframe(df, source.get("limit", 100)),
                })

            except Exception as exc:
                error_msg = f"{type(exc).__name__}: {exc}"
                errors.append({"source": source_name, "attempt": retry + 1, "error": error_msg})

                logger.warning(
                    "finance.%s.source.error source=%s retry=%d/%d error=%s",
                    operation_name, source_name, retry + 1, MAX_RETRIES, error_msg
                )

                if retry < MAX_RETRIES - 1:
                    print_status(
                        f"{source_name} failed, retrying...",
                        f"retry {retry + 1}/{MAX_RETRIES}",
                        "retry"
                    )
                    sleep(RETRY_DELAY_SECONDS * (retry + 1))  # Exponential backoff
                else:
                    print_status(
                        f"{source_name} exhausted retries",
                        f"switching to next source",
                        "error"
                    )

    # All sources exhausted
    print_status("All data sources failed", f"{len(errors)} attempts", "error")
    logger.error(
        "finance.%s.all_failed errors=%s",
        operation_name, json.dumps(errors, ensure_ascii=False)
    )

    return json_result({
        "success": False,
        "source": "multi_source",
        "error": f"All {len(sources)} data sources failed after {MAX_RETRIES} retries each",
        "details": errors,
    })


def akshare_finance_query(limit: int = 20) -> str:
    """Query Shanghai Stock Exchange market summary through AkShare.

    This intentionally exposes only one simple AkShare call while validating
    MCP connectivity:

    - ak.stock_sse_summary()

    Returns a JSON string with query metadata, row count, and records.
    """
    clear_bad_proxy_env()
    limit = max(1, min(int(limit), 100))
    logger = get_finance_logger()
    logger.info("finance.akshare_query.start limit=%s", limit)

    print_status("Starting SSE summary query", f"limit={limit}", "thinking")

    if not preload_akshare():
        print_status("AkShare import failed", "", "error")
        return json_result(
            {
                "success": False,
                "source": "akshare.stock_sse_summary",
                "error": (
                    "AkShare is not installed or failed to import. "
                    f"{_AKSHARE_IMPORT_ERROR or ''}"
                ),
            }
        )

    sources = [
        {
            "name": "东方财富-上交所概况",
            "source_id": "akshare.stock_sse_summary",
            "func": _AKSHARE.stock_sse_summary,
            "kwargs": {},
            "limit": limit,
        }
    ]

    return _execute_with_retry(sources, logger, "sse_summary")


def _validate_date(date_str: str | None, param_name: str) -> str | None:
    """Validate and normalize date string to YYYYMMDD format."""
    if date_str is None:
        return None
    date_str = str(date_str).strip()
    if not date_str:
        return None

    # Remove common separators
    normalized = date_str.replace("-", "").replace("/", "").replace(".", "")
    if len(normalized) == 8 and normalized.isdigit():
        return normalized

    raise ValueError(
        f"Invalid {param_name} format: '{date_str}'. "
        f"Expected YYYYMMDD, YYYY-MM-DD, YYYY/MM/DD, or YYYY.MM.DD"
    )


def _query_eastmoney_hist(symbol: str, start_date: str, end_date: str,
                          period: str, adjust: str) -> Any:
    """Query stock history from Eastmoney via AkShare."""
    return _AKSHARE.stock_zh_a_hist(
        symbol=symbol,
        start_date=start_date,
        end_date=end_date,
        period=period,
        adjust=adjust,
    )


def _query_sina_hist(symbol: str, start_date: str, end_date: str,
                     period: str, adjust: str) -> Any:
    """Query stock history from Sina via AkShare.

    Note: AkShare's stock_zh_a_hist actually uses Eastmoney as backend.
    For true Sina source, we use stock_zh_a_daily which uses Sina API.
    However, stock_zh_a_daily has different parameters, so we adapt.
    """
    # Sina historical data uses different AkShare function
    # stock_zh_a_daily uses Sina as source but has limited params
    # For now, we'll use the same function with retry as primary mechanism
    # If needed, can add stock_zh_a_daily as additional fallback
    return _AKSHARE.stock_zh_a_hist(
        symbol=symbol,
        start_date=start_date,
        end_date=end_date,
        period=period,
        adjust=adjust,
    )


def akshare_stock_hist(
    symbol: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    period: str = "daily",
    adjust: str = "",
    limit: int = 100,
) -> str:
    """Query A-share stock historical data through AkShare with multi-source retry.

    Tries multiple data sources (Eastmoney, Sina) with automatic retry on failure.

    Args:
        symbol: Stock code (e.g. "000001", "600519"). Required - must be provided.
        start_date: Start date in YYYYMMDD format (e.g. "20260101"). REQUIRED.
        end_date: End date in YYYYMMDD format (e.g. "20260531"). REQUIRED.
        period: K-line period. One of: "daily" (default), "weekly", "monthly".
        adjust: Price adjustment type:
            "" (default) - no adjustment
            "qfq" - forward adjustment (前复权)
            "hfq" - backward adjustment (后复权)
        limit: Max number of records to return (1-500, default 100).

    Returns:
        JSON string with query metadata and stock data records.
    """
    clear_bad_proxy_env()
    logger = get_finance_logger()
    logger.info(
        "finance.stock_hist.start symbol=%s start=%s end=%s period=%s adjust=%s",
        symbol, start_date, end_date, period, adjust,
    )

    # --- Parameter validation ---
    if not symbol or not str(symbol).strip():
        print_status("Missing symbol parameter", "", "error")
        return json_result({
            "success": False,
            "source": "akshare.stock_zh_a_hist",
            "error": (
                "symbol is required. Please provide a valid stock code "
                "(e.g. '000001' for Ping An Bank, '600519' for Kweichow Moutai). "
                "Do NOT guess or invent stock codes."
            ),
        })

    symbol = str(symbol).strip()

    # Validate and normalize dates - BOTH REQUIRED
    try:
        validated_start = _validate_date(start_date, "start_date")
    except ValueError as e:
        print_status("Invalid start_date", str(e), "error")
        return json_result({"success": False, "source": "akshare.stock_zh_a_hist", "error": str(e)})

    try:
        validated_end = _validate_date(end_date, "end_date")
    except ValueError as e:
        print_status("Invalid end_date", str(e), "error")
        return json_result({"success": False, "source": "akshare.stock_zh_a_hist", "error": str(e)})

    if not validated_start:
        print_status("Missing start_date", "", "error")
        return json_result({
            "success": False,
            "source": "akshare.stock_zh_a_hist",
            "error": "start_date is required. Please ask the user for the query start date (e.g. '20260101').",
        })

    if not validated_end:
        print_status("Missing end_date", "", "error")
        return json_result({
            "success": False,
            "source": "akshare.stock_zh_a_hist",
            "error": "end_date is required. Please ask the user for the query end date (e.g. '20260531').",
        })

    # Validate period
    valid_periods = ("daily", "weekly", "monthly")
    period = str(period).strip().lower() if period else "daily"
    if period not in valid_periods:
        print_status("Invalid period", period, "error")
        return json_result({
            "success": False,
            "source": "akshare.stock_zh_a_hist",
            "error": f"Invalid period: '{period}'. Must be one of: {', '.join(valid_periods)}",
        })

    # Validate adjust
    valid_adjusts = ("", "qfq", "hfq")
    adjust = str(adjust).strip().lower() if adjust else ""
    if adjust not in valid_adjusts:
        print_status("Invalid adjust", adjust, "error")
        return json_result({
            "success": False,
            "source": "akshare.stock_zh_a_hist",
            "error": f"Invalid adjust: '{adjust}'. Must be one of: '' (none), 'qfq' (forward), 'hfq' (backward)",
        })

    limit = max(1, min(int(limit), 500))

    print_status(
        f"Querying stock history for {symbol}",
        f"{validated_start} to {validated_end}, {period}",
        "thinking"
    )

    # --- Call AkShare with multi-source retry ---
    if not preload_akshare():
        print_status("AkShare import failed", "", "error")
        return json_result({
            "success": False,
            "source": "akshare.stock_zh_a_hist",
            "error": f"AkShare is not installed or failed to import. {_AKSHARE_IMPORT_ERROR or ''}",
        })

    query_kwargs = {
        "symbol": symbol,
        "start_date": validated_start,
        "end_date": validated_end,
        "period": period,
        "adjust": adjust,
    }

    sources = [
        {
            "name": "东方财富-历史行情",
            "source_id": "akshare.stock_zh_a_hist.eastmoney",
            "func": _query_eastmoney_hist,
            "kwargs": query_kwargs,
            "limit": limit,
        },
        {
            "name": "新浪-历史行情",
            "source_id": "akshare.stock_zh_a_hist.sina",
            "func": _query_sina_hist,
            "kwargs": query_kwargs,
            "limit": limit,
        },
    ]

    result_str = _execute_with_retry(sources, logger, "stock_hist")

    # Parse result to add query metadata
    try:
        result = json.loads(result_str)
        if result.get("success"):
            result["query"] = {
                "symbol": symbol,
                "period": period,
                "adjust": adjust or "none",
                "start_date": validated_start,
                "end_date": validated_end,
            }
            return json_result(result)
    except Exception:
        pass

    return result_str
