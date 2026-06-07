"""数据获取模块 — 从 AkShare 拉取 A 股日线数据并缓存。

用法：
    from data_fetcher import fetch_data
    df = fetch_data("600519", "20250101", "20250606")
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = PROJECT_ROOT / "actions" / "data"


def _symbol_with_market(symbol: str) -> str:
    """给股票代码加 sh/sz 前缀（新浪接口需要）。"""
    s = symbol.strip()
    return f"sh{s}" if s.startswith("6") else f"sz{s}"


def fetch_data(
    symbol: str,
    start: str,
    end: str,
    source: str = "sina",
    cache: bool = True,
) -> pd.DataFrame:
    """拉取 A 股日线数据（前复权）。

    Args:
        symbol: 股票代码，如 "600519"
        start: 开始日期 YYYYMMDD
        end: 结束日期 YYYYMMDD
        source: 数据源 "sina"(新浪) 或 "eastmoney"(东方财富)
        cache: 是否使用本地 CSV 缓存

    Returns:
        DataFrame，列名 open/high/low/close/volume，索引 DatetimeIndex
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = DATA_DIR / f"{symbol}_{start}_{end}_{source}.csv"

    if cache and cache_file.exists():
        print(f"📂 读取缓存 {cache_file.name}")
        df = pd.read_csv(cache_file, index_col="date", parse_dates=True)
    else:
        print(f"🌐 [{source}] 拉取 {symbol} 数据...")
        if source == "sina":
            df = _fetch_sina(symbol, start, end)
        elif source == "eastmoney":
            df = _fetch_eastmoney(symbol, start, end)
        else:
            raise ValueError(f"不支持的数据源: {source}，可选 sina / eastmoney")

        df = df.sort_index()
        df.to_csv(cache_file)
        print(f"💾 已缓存到 {cache_file.name}")

    # 按日期范围裁剪
    df = df.loc[start:end]
    print(f"✅ {len(df)} 条 | {df.index[0].date()} ~ {df.index[-1].date()}")
    return df


# ============================================================
# 新浪数据源
# ============================================================
def _fetch_sina(symbol: str, start: str, end: str) -> pd.DataFrame:
    import akshare as ak

    full_symbol = _symbol_with_market(symbol)
    last_err = None

    for attempt in range(1, 4):
        try:
            df = ak.stock_zh_a_daily(
                symbol=full_symbol,
                start_date=start,
                end_date=end,
                adjust="qfq",
            )
            if "date" not in df.columns:
                df = df.reset_index()
            df["date"] = pd.to_datetime(df["date"])
            df = df.set_index("date")
            return df[["open", "high", "low", "close", "volume"]].astype(float)
        except Exception as e:
            last_err = e
            print(f"  ⚠️  第 {attempt} 次失败: {e}")
            if attempt < 3:
                time.sleep(attempt * 2)

    print(f"\n❌ 新浪数据源 3 次重试全部失败: {last_err}")
    sys.exit(1)


# ============================================================
# 东方财富数据源
# ============================================================
def _fetch_eastmoney(symbol: str, start: str, end: str) -> pd.DataFrame:
    import akshare as ak

    last_err = None

    for attempt in range(1, 4):
        try:
            df = ak.stock_zh_a_hist(
                symbol=symbol,
                start_date=start,
                end_date=end,
                period="daily",
                adjust="qfq",
            )
            df = df.rename(columns={
                "日期": "date", "开盘": "open", "最高": "high",
                "最低": "low", "收盘": "close", "成交量": "volume",
            })
            df["date"] = pd.to_datetime(df["date"])
            df = df.set_index("date")
            return df[["open", "high", "low", "close", "volume"]].astype(float)
        except Exception as e:
            last_err = e
            print(f"  ⚠️  第 {attempt} 次失败: {e}")
            if attempt < 3:
                time.sleep(attempt * 2)

    print(f"\n❌ 东方财富数据源 3 次重试全部失败: {last_err}")
    sys.exit(1)
