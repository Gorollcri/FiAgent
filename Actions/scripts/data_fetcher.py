"""数据获取模块 — 从 AkShare 拉取 A 股日线数据并缓存。

用法：
    from data_fetcher import fetch_data
    df = fetch_data("600519", "20250101", "20250606")
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = PROJECT_ROOT / "actions" / "data"

# 缓存文件名格式: {symbol}_{start}_{end}_{source}.csv
_CACHE_PATTERN = re.compile(r"^(\d+)_(\d{8})_(\d{8})_(\w+)\.csv$")


def _symbol_with_market(symbol: str) -> str:
    """给股票代码加 sh/sz 前缀（新浪接口需要）。"""
    s = symbol.strip()
    return f"sh{s}" if s.startswith("6") else f"sz{s}"


def _find_covering_caches(
    symbol: str, start: str, end: str, source: str
) -> list[tuple[str, str, Path]]:
    """在缓存目录中查找能覆盖 [start, end] 区间的缓存文件。

    Returns:
        按区间大小升序排列的列表，每项 (cache_start, cache_end, path)
    """
    if not DATA_DIR.exists():
        return []

    matches: list[tuple[str, str, Path]] = []
    for f in DATA_DIR.iterdir():
        m = _CACHE_PATTERN.match(f.name)
        if not m:
            continue
        f_sym, f_start, f_end, f_src = m.groups()
        if f_sym != symbol or f_src != source:
            continue
        # 缓存区间完全覆盖需求区间
        if f_start <= start and f_end >= end:
            matches.append((f_start, f_end, f))

    # 区间从小到大排序，优先用最小的够用缓存
    matches.sort(key=lambda x: int(x[1]) - int(x[0]))
    return matches


def _find_overlapping_cache(
    symbol: str, start: str, end: str, source: str
) -> tuple[str, str, Path] | None:
    """查找与 [start, end] 有重叠的缓存文件（不要求完全覆盖）。

    Returns:
        重叠最大的那个缓存 (cache_start, cache_end, path)，无重叠返回 None
    """
    if not DATA_DIR.exists():
        return None

    best: tuple[str, str, Path] | None = None
    best_overlap = 0

    for f in DATA_DIR.iterdir():
        m = _CACHE_PATTERN.match(f.name)
        if not m:
            continue
        f_sym, f_start, f_end, f_src = m.groups()
        if f_sym != symbol or f_src != source:
            continue
        # 计算重叠天数
        overlap_start = max(f_start, start)
        overlap_end = min(f_end, end)
        if overlap_start <= overlap_end:
            overlap_days = (
                pd.Timestamp(overlap_end) - pd.Timestamp(overlap_start)
            ).days
            if overlap_days > best_overlap:
                best_overlap = overlap_days
                best = (f_start, f_end, f)

    return best


def _load_csv(path: Path) -> pd.DataFrame:
    """读取缓存 CSV。"""
    return pd.read_csv(path, index_col="date", parse_dates=True)


def _fetch_and_cache(
    symbol: str, start: str, end: str, source: str
) -> pd.DataFrame:
    """从接口拉取数据并缓存。"""
    print(f"🌐 [{source}] 拉取 {symbol} {start}~{end} ...")
    if source == "sina":
        df = _fetch_sina(symbol, start, end)
    elif source == "eastmoney":
        df = _fetch_eastmoney(symbol, start, end)
    else:
        raise ValueError(f"不支持的数据源: {source}，可选 sina / eastmoney")

    df = df.sort_index()
    cache_file = DATA_DIR / f"{symbol}_{start}_{end}_{source}.csv"
    df.to_csv(cache_file)
    print(f"💾 已缓存到 {cache_file.name}")
    return df


def fetch_data(
    symbol: str,
    start: str,
    end: str,
    source: str = "sina",
    cache: bool = True,
) -> pd.DataFrame:
    """拉取 A 股日线数据（前复权），带区间智能缓存。

    策略：
        1. 缓存完全覆盖需求区间 → 直接从缓存截取
        2. 缓存部分重叠 → 拉取缺失部分，合并后更新缓存
        3. 无缓存 → 全量拉取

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

    if cache:
        # 策略 1: 查找完全覆盖的缓存
        covers = _find_covering_caches(symbol, start, end, source)
        if covers:
            c_start, c_end, c_path = covers[0]
            print(f"📂 缓存命中 [{c_start}~{c_end}]，截取 {start}~{end}")
            df = _load_csv(c_path)
            df = df.loc[start:end]
            print(f"✅ {len(df)} 条 | {df.index[0].date()} ~ {df.index[-1].date()}")
            return df

        # 策略 2: 查找部分重叠的缓存，只拉缺失部分
        overlap = _find_overlapping_cache(symbol, start, end, source)
        if overlap:
            c_start, c_end, c_path = overlap
            print(f"📂 缓存部分命中 [{c_start}~{c_end}]，补拉缺失区间")
            cached_df = _load_csv(c_path)

            # 确定需要拉取的缺失区间
            fetch_ranges: list[tuple[str, str]] = []
            if start < c_start:
                fetch_ranges.append((start, c_start))
            if end > c_end:
                fetch_ranges.append((c_end, end))

            # 拉取所有缺失区间
            new_parts = [cached_df]
            for r_start, r_end in fetch_ranges:
                part = _fetch_and_cache(symbol, r_start, r_end, source)
                new_parts.append(part)

            # 合并去重，用新数据覆盖旧数据
            df = pd.concat(new_parts)
            df = df[~df.index.duplicated(keep="last")]
            df = df.sort_index()

            # 更新缓存为合并后的完整区间
            merged_start = min(c_start, start)
            merged_end = max(c_end, end)
            merged_file = DATA_DIR / f"{symbol}_{merged_start}_{merged_end}_{source}.csv"
            df.to_csv(merged_file)
            # 删除旧缓存
            if c_path != merged_file and c_path.exists():
                c_path.unlink()
                print(f"🗑️  删除旧缓存 {c_path.name}")
            print(f"💾 合并缓存 → {merged_file.name}")

            df = df.loc[start:end]
            print(f"✅ {len(df)} 条 | {df.index[0].date()} ~ {df.index[-1].date()}")
            return df

    # 策略 3: 无缓存或禁用缓存，全量拉取
    df = _fetch_and_cache(symbol, start, end, source)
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
