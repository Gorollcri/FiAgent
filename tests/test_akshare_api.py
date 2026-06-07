"""Test akshare API connectivity - Eastmoney and Sina sources."""
import os
os.environ["NO_PROXY"] = "*"

import akshare as ak

print("=" * 50)
print("Testing Eastmoney (东方财富) API")
print("=" * 50)

try:
    stock_zh_a_hist_df = ak.stock_zh_a_hist(
        symbol="000001", period="daily",
        start_date="20260301", end_date="20260528", adjust=""
    )
    print(f"✓ Eastmoney OK - {len(stock_zh_a_hist_df)} rows")
    print(stock_zh_a_hist_df.head())
except Exception as e:
    print(f"✗ Eastmoney FAILED: {type(e).__name__}: {e}")

print()
print("=" * 50)
print("Testing Sina (新浪) API")
print("=" * 50)

try:
    # 新浪历史行情接口
    stock_zh_a_hist_sina_df = ak.stock_zh_a_hist(
        symbol="000001", period="daily",
        start_date="20260301", end_date="20260528", adjust=""
    )
    print(f"✓ Sina OK - {len(stock_zh_a_hist_sina_df)} rows")
    print(stock_zh_a_hist_sina_df.head())
except Exception as e:
    print(f"✗ Sina FAILED: {type(e).__name__}: {e}")

print()
print("=" * 50)
print("Testing Sina realtime quote (新浪实时行情)")
print("=" * 50)

try:
    # 新浪实时行情
    realtime_df = ak.stock_zh_a_spot_em()
    print(f"✓ Sina realtime OK - {len(realtime_df)} rows")
    # 只显示平安银行
    pingan = realtime_df[realtime_df['代码'] == '000001']
    if not pingan.empty:
        print(pingan[['代码', '名称', '最新价', '涨跌幅']].to_string())
except Exception as e:
    print(f"✗ Sina realtime FAILED: {type(e).__name__}: {e}")
