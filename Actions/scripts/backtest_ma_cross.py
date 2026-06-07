"""金叉死叉策略回测 — Backtrader 入门示例。

用法：
    python actions/scripts/backtest_ma_cross.py
    python actions/scripts/backtest_ma_cross.py --symbol 000001 --short 5 --long 20
    python actions/scripts/backtest_ma_cross.py --symbol 600519 --start 20250101 --end 20250606

数据源：新浪财经（stock_zh_a_daily），比东方财富稳定。
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import backtrader as bt
import pandas as pd

# 项目根目录
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = PROJECT_ROOT / "actions" / "data"


# ============================================================
# 数据获取（新浪财经源，带重试）
# ============================================================
def _symbol_with_market(symbol: str) -> str:
    """给股票代码加市场前缀。新浪接口需要 sh/sz 前缀。

    规则：
    - 6 开头 → sh（上海）
    - 0/3 开头 → sz（深圳）
    """
    s = symbol.strip()
    if s.startswith("6"):
        return f"sh{s}"
    return f"sz{s}"


def fetch_data(symbol: str, start: str, end: str, cache: bool = True) -> pd.DataFrame:
    """从 AkShare 拉取 A 股日线数据（新浪财经源）。

    使用 stock_zh_a_daily（新浪）而非 stock_zh_a_hist（东方财富），
    避免东方财富反爬/代理卡死问题。

    Args:
        symbol: 股票代码，如 "600519"
        start: 开始日期 YYYYMMDD
        end: 结束日期 YYYYMMDD
        cache: 是否使用本地缓存

    Returns:
        格式化后的 DataFrame，列名小写，索引为 DatetimeIndex
    """
    import akshare as ak

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = DATA_DIR / f"{symbol}_{start}_{end}_daily_sina.csv"

    if cache and cache_file.exists():
        print(f"📂 读取缓存 {cache_file.name}")
        df = pd.read_csv(cache_file, index_col="date", parse_dates=True)
    else:
        full_symbol = _symbol_with_market(symbol)
        print(f"🌐 从新浪拉取 {full_symbol} 数据...")

        df = None
        last_error = None

        for attempt in range(1, 4):
            try:
                # stock_zh_a_daily: 新浪源，参数和返回格式不同于东方财富
                df = ak.stock_zh_a_daily(
                    symbol=full_symbol,
                    start_date=start,
                    end_date=end,
                    adjust="qfq",
                )
                break
            except Exception as e:
                last_error = e
                delay = attempt * 2
                print(f"  ⚠️  第 {attempt} 次失败: {type(e).__name__}: {e}")
                if attempt < 3:
                    print(f"  ⏳ {delay} 秒后重试...")
                    time.sleep(delay)

        if df is None:
            print(f"\n❌ 3 次重试全部失败: {last_error}")
            sys.exit(1)

        # stock_zh_a_daily 返回的列名本身就是英文小写
        # date, open, high, low, close, volume
        if "date" not in df.columns:
            # 有些版本返回的是 DatetimeIndex，重置一下
            df = df.reset_index()

        df["date"] = pd.to_datetime(df["date"])
        df = df.set_index("date")
        df = df[["open", "high", "low", "close", "volume"]].astype(float)
        df = df.sort_index()

        # 保存缓存
        df.to_csv(cache_file)
        print(f"💾 已缓存到 {cache_file.name}")

    # 过滤日期范围
    df = df.loc[start:end]
    print(f"✅ 数据 {len(df)} 条 | {df.index[0].date()} ~ {df.index[-1].date()}")
    return df


# ============================================================
# 策略定义
# ============================================================
class MACrossStrategy(bt.Strategy):
    """双均线金叉死叉策略。

    规则：
    - MA(短) 上穿 MA(长) → 全仓买入（金叉）
    - MA(短) 下穿 MA(长) → 全仓卖出（死叉）

    生命周期：
    - __init__(): 初始化指标（只调一次）
    - next():     每根 K 线调一次（策略主逻辑）
    - notify_order(): 订单状态变化回调
    - notify_trade(): 一笔完整交易完成回调
    """

    params = (
        ("ma_short", 5),
        ("ma_long", 20),
        ("printlog", True),
    )

    def __init__(self):
        # 指标 — Backtrader 自动计算，next() 里直接用
        self.ma_short = bt.indicators.SMA(self.data.close, period=self.p.ma_short)
        self.ma_long = bt.indicators.SMA(self.data.close, period=self.p.ma_long)
        self.crossover = bt.indicators.CrossOver(self.ma_short, self.ma_long)

    def next(self):
        if not self.position:
            # 没持仓 + 金叉 → 买入
            if self.crossover > 0:
                self.buy()
                if self.p.printlog:
                    self._log(f"🔵 买入 close={self.data.close[0]:.2f}")
        else:
            # 有持仓 + 死叉 → 卖出
            if self.crossover < 0:
                self.sell()
                if self.p.printlog:
                    self._log(f"🔴 卖出 close={self.data.close[0]:.2f}")

    def notify_order(self, order):
        if order.status not in [order.Completed]:
            if order.status in [order.Canceled, order.Margin, order.Rejected]:
                self._log(f"❌ 订单失败 {order.getstatusname()}")
            return

        action = "买入" if order.isbuy() else "卖出"
        self._log(
            f"✅ {action}成交 价格={order.executed.price:.2f} "
            f"数量={order.executed.size:.0f} 佣金={order.executed.comm:.2f}"
        )

    def notify_trade(self, trade):
        if trade.isclosed:
            self._log(f"💰 交易利润 毛利={trade.pnl:.2f} 净利={trade.pnlcomm:.2f}")

    def _log(self, txt):
        dt = self.datas[0].datetime.date(0)
        print(f"  [{dt}] {txt}")


# ============================================================
# 回测运行
# ============================================================
def run(
    symbol: str = "600519",
    start: str = "20250101",
    end: str = "20250606",
    ma_short: int = 5,
    ma_long: int = 20,
    cash: float = 100_000,
    commission: float = 0.0003,
    plot: bool = True,
):
    """运行金叉死叉回测。

    Args:
        symbol: 股票代码
        start: 开始日期
        end: 结束日期
        ma_short: 短期均线周期
        ma_long: 长期均线周期
        cash: 初始资金
        commission: 手续费率（万三 = 0.0003）
        plot: 是否画图
    """
    # 1. 创建引擎
    cerebro = bt.Cerebro()

    # 2. 加载数据
    df = fetch_data(symbol, start, end)
    data_feed = bt.feeds.PandasData(dataname=df)
    cerebro.adddata(data_feed)

    # 3. 添加策略
    cerebro.addstrategy(MACrossStrategy, ma_short=ma_short, ma_long=ma_long)

    # 4. 配置 Broker
    cerebro.broker.setcash(cash)
    cerebro.broker.setcommission(commission=commission)
    # 用可用资金的 95% 下单（自动计算股数，避免 Margin 问题）
    cerebro.addsizer(bt.sizers.PercentSizer, percents=95)

    # 5. 添加分析器
    cerebro.addanalyzer(bt.analyzers.SharpeRatio, _name="sharpe",
                        riskfreerate=0.02, annualize=True)
    cerebro.addanalyzer(bt.analyzers.DrawDown, _name="drawdown")
    cerebro.addanalyzer(bt.analyzers.TradeAnalyzer, _name="trades")
    cerebro.addanalyzer(bt.analyzers.Returns, _name="returns")

    # 6. 运行
    header = f"""
{'=' * 55}
  金叉死叉策略回测
  标的: {symbol}  |  均线: MA({ma_short}) / MA({ma_long})
  区间: {start} ~ {end}
  资金: ¥{cash:,.0f}  |  手续费: {commission * 10000:.0f}/万
{'=' * 55}"""
    print(header)

    initial_value = cerebro.broker.getvalue()
    results = cerebro.run()
    final_value = cerebro.broker.getvalue()
    strat = results[0]

    # 7. 输出结果
    sharpe = strat.analyzers.sharpe.get_analysis()
    dd = strat.analyzers.drawdown.get_analysis()
    trades = strat.analyzers.trades.get_analysis()
    returns = strat.analyzers.returns.get_analysis()

    # TradeAnalyzer 的结构在没有成交时会缺 key，需要容错
    total_trades = trades.get("total", {}).get("total", 0)
    won = trades.get("won", {}).get("total", 0)
    lost = trades.get("lost", {}).get("total", 0)
    win_rate = (won / total_trades * 100) if total_trades > 0 else 0

    print(f"""
{'=' * 55}
  回测结果
{'=' * 55}
  初始资金:     ¥{initial_value:>12,.2f}
  最终资金:     ¥{final_value:>12,.2f}
  总收益率:     {(final_value / initial_value - 1) * 100:>11.2f}%
  年化收益率:   {returns.get('rnorm100', 0):>11.2f}%
  夏普比率:     {sharpe.get('sharperatio', 'N/A')!s:>11}
  最大回撤:     {dd.max.drawdown:>11.2f}%
{'─' * 55}
  总交易次数:   {total_trades:>11}
  盈利次数:     {won:>11}
  亏损次数:     {lost:>11}
  胜率:         {win_rate:>11.1f}%
{'=' * 55}""")

    # 8. 画图
    if plot:
        cerebro.plot(
            style="candle",
            volume=True,
            barup="red",      # A 股红涨
            bardown="green",   # A 股绿跌
        )

    return results


# ============================================================
# 命令行入口
# ============================================================
def main():
    parser = argparse.ArgumentParser(description="金叉死叉策略回测")
    parser.add_argument("--symbol", default="600519", help="股票代码 (默认: 600519)")
    parser.add_argument("--start", default="20250101", help="开始日期 (默认: 20250101)")
    parser.add_argument("--end", default="20250606", help="结束日期 (默认: 20250606)")
    parser.add_argument("--short", type=int, default=5, help="短期均线 (默认: 5)")
    parser.add_argument("--long", type=int, default=20, help="长期均线 (默认: 20)")
    parser.add_argument("--cash", type=float, default=100_000, help="初始资金 (默认: 100000)")
    parser.add_argument("--commission", type=float, default=0.0003, help="手续费率 (默认: 0.0003)")
    parser.add_argument("--no-plot", action="store_true", help="不画图")
    args = parser.parse_args()

    run(
        symbol=args.symbol,
        start=args.start,
        end=args.end,
        ma_short=args.short,
        ma_long=args.long,
        cash=args.cash,
        commission=args.commission,
        plot=not args.no_plot,
    )


if __name__ == "__main__":
    main()
