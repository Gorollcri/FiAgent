"""通用回测运行器 — 任意数据源 × 任意策略的组合回测。

用法：
    # 默认：茅台 + 金叉死叉 MA(5)/MA(20)
    python actions/scripts/run_backtest.py

    # 换股票
    python actions/scripts/run_backtest.py --symbol 000001

    # 换策略参数
    python actions/scripts/run_backtest.py --symbol 000001 --short 10 --long 30

    # 换数据源
    python actions/scripts/run_backtest.py --source eastmoney

    # 查看可用策略
    python actions/scripts/run_backtest.py --list

    # 换策略（需要先写好策略文件）
    python actions/scripts/run_backtest.py --strategy rsi_reversal

    # 多股票对比回测
    python actions/scripts/run_backtest.py --symbol 600519,000001,000858
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# 把 scripts 目录加到 path，让 strategies 包能被找到
SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

import backtrader as bt
import pandas as pd

from data_fetcher import fetch_data
from strategies import load_strategy, list_strategies


def run_single(
    symbol: str,
    strategy_name: str,
    start: str,
    end: str,
    source: str,
    cash: float,
    commission: float,
    strategy_params: dict,
    plot: bool = True,
) -> dict:
    """对单只股票运行回测，返回绩效摘要。"""
    cerebro = bt.Cerebro()

    # 数据
    df = fetch_data(symbol, start, end, source=source)
    cerebro.adddata(bt.feeds.PandasData(dataname=df))

    # 策略
    strategy_cls = load_strategy(strategy_name)
    cerebro.addstrategy(strategy_cls, **strategy_params)

    # Broker
    cerebro.broker.setcash(cash)
    cerebro.broker.setcommission(commission=commission)
    cerebro.addsizer(bt.sizers.PercentSizer, percents=95)

    # 分析器
    cerebro.addanalyzer(bt.analyzers.SharpeRatio, _name="sharpe",
                        riskfreerate=0.02, annualize=True)
    cerebro.addanalyzer(bt.analyzers.DrawDown, _name="drawdown")
    cerebro.addanalyzer(bt.analyzers.TradeAnalyzer, _name="trades")
    cerebro.addanalyzer(bt.analyzers.Returns, _name="returns")

    # 运行
    params_str = " / ".join(f"{k}={v}" for k, v in strategy_params.items())
    print(f"\n{'─' * 55}")
    print(f"  标的: {symbol}  |  策略: {strategy_name}({params_str})")
    print(f"  区间: {start} ~ {end}  |  数据源: {source}")
    print(f"{'─' * 55}")

    initial = cerebro.broker.getvalue()
    results = cerebro.run()
    final = cerebro.broker.getvalue()
    strat = results[0]

    # 提取指标
    sharpe = strat.analyzers.sharpe.get_analysis()
    dd = strat.analyzers.drawdown.get_analysis()
    trades = strat.analyzers.trades.get_analysis()
    returns = strat.analyzers.returns.get_analysis()

    total = trades.get("total", {}).get("total", 0)
    won = trades.get("won", {}).get("total", 0)
    lost = trades.get("lost", {}).get("total", 0)

    summary = {
        "symbol": symbol,
        "strategy": strategy_name,
        "initial": initial,
        "final": final,
        "return_pct": (final / initial - 1) * 100,
        "annual_return": returns.get("rnorm100", 0),
        "sharpe": sharpe.get("sharperatio"),
        "max_drawdown": dd.max.drawdown,
        "total_trades": total,
        "won": won,
        "lost": lost,
        "win_rate": (won / total * 100) if total > 0 else 0,
    }

    print(f"""
  初始资金:     ¥{initial:>12,.2f}
  最终资金:     ¥{final:>12,.2f}
  总收益率:     {summary['return_pct']:>11.2f}%
  年化收益率:   {summary['annual_return']:>11.2f}%
  夏普比率:     {summary['sharpe']!s:>11}
  最大回撤:     {summary['max_drawdown']:>11.2f}%
  ───────────────────────────────────────────────
  交易次数:     {total:>11}
  盈 / 亏:      {won:>5} / {lost}
  胜率:         {summary['win_rate']:>11.1f}%""")

    if plot:
        cerebro.plot(
            style="candle", volume=True,
            barup="red", bardown="green",
        )

    return summary


def run_compare(
    symbols: list[str],
    strategy_name: str,
    start: str,
    end: str,
    source: str,
    cash: float,
    commission: float,
    strategy_params: dict,
):
    """多股票对比回测，输出汇总表格。"""
    results = []
    for symbol in symbols:
        summary = run_single(
            symbol=symbol,
            strategy_name=strategy_name,
            start=start, end=end, source=source,
            cash=cash, commission=commission,
            strategy_params=strategy_params,
            plot=False,
        )
        results.append(summary)

    # 汇总表
    print(f"\n{'=' * 75}")
    print(f"  对比回测汇总")
    print(f"{'=' * 75}")
    print(f"  {'标的':<10} {'收益率':>8} {'年化':>8} {'夏普':>8} {'回撤':>8} {'交易':>6} {'胜率':>8}")
    print(f"  {'─' * 65}")
    for r in results:
        sharpe_str = f"{r['sharpe']:.2f}" if r['sharpe'] else "N/A"
        print(
            f"  {r['symbol']:<10} "
            f"{r['return_pct']:>7.2f}% "
            f"{r['annual_return']:>7.2f}% "
            f"{sharpe_str:>8} "
            f"{r['max_drawdown']:>7.2f}% "
            f"{r['total_trades']:>6} "
            f"{r['win_rate']:>7.1f}%"
        )
    print(f"{'=' * 75}")


def main():
    available = list_strategies()

    parser = argparse.ArgumentParser(description="通用回测运行器")
    parser.add_argument("--symbol", default="600519",
                        help="股票代码，逗号分隔支持多股 (默认: 600519)")
    parser.add_argument("--strategy", default="ma_cross",
                        help=f"策略名称 (可选: {', '.join(available)})")
    parser.add_argument("--source", default="sina", choices=["sina", "eastmoney"],
                        help="数据源 (默认: sina)")
    parser.add_argument("--start", default="20250101", help="开始日期")
    parser.add_argument("--end", default="20250606", help="结束日期")
    parser.add_argument("--short", type=int, default=5, help="短期均线 (默认: 5)")
    parser.add_argument("--long", type=int, default=20, help="长期均线 (默认: 20)")
    parser.add_argument("--atr-period", type=int, default=14, help="ATR周期 (默认: 14)")
    parser.add_argument("--atr-mult", type=float, default=2.0, help="ATR止损倍数 (默认: 2.0)")
    parser.add_argument("--bb-period", type=int, default=20, help="布林带周期 (默认: 20)")
    parser.add_argument("--bb-dev", type=float, default=2.0, help="布林带标准差 (默认: 2.0)")
    parser.add_argument("--momentum-period", type=int, default=20, help="动量周期 (默认: 20)")
    parser.add_argument("--score-thresh", type=float, default=0.6, help="动量评分阈值 (默认: 0.6)")
    parser.add_argument("--entry-period", type=int, default=20, help="海龟入场周期 (默认: 20)")
    parser.add_argument("--exit-period", type=int, default=10, help="海龟出场周期 (默认: 10)")
    parser.add_argument("--cash", type=float, default=100_000, help="初始资金")
    parser.add_argument("--commission", type=float, default=0.0003, help="手续费率")
    parser.add_argument("--no-plot", action="store_true", help="不画图")
    parser.add_argument("--list", action="store_true", help="列出所有可用策略")
    args = parser.parse_args()

    if args.list:
        print("可用策略:")
        for name in available:
            cls = load_strategy(name)
            params = {p[0]: p[1] for p in cls.params._getpairs()}
            print(f"  {name:<20} 默认参数: {params}")
        return

    symbols = [s.strip() for s in args.symbol.split(",")]

    # 根据策略自动选择参数
    strategy_cls = load_strategy(args.strategy)
    valid_params = {p[0] for p in strategy_cls.params._getpairs()}
    strategy_params = {}

    # 均线策略参数
    if "ma_short" in valid_params:
        strategy_params["ma_short"] = args.short
    if "ma_long" in valid_params:
        strategy_params["ma_long"] = args.long

    # ATR策略参数
    if "atr_period" in valid_params:
        strategy_params["atr_period"] = args.atr_period
    if "atr_mult" in valid_params:
        strategy_params["atr_mult"] = args.atr_mult

    # 布林带策略参数
    if "bb_period" in valid_params:
        strategy_params["bb_period"] = args.bb_period
    if "bb_dev" in valid_params:
        strategy_params["bb_dev"] = args.bb_dev

    # 动量策略参数
    if "momentum_period" in valid_params:
        strategy_params["momentum_period"] = args.momentum_period
    if "score_thresh" in valid_params:
        strategy_params["score_thresh"] = args.score_thresh

    # 海龟策略参数
    if "entry_period" in valid_params:
        strategy_params["entry_period"] = args.entry_period
    if "exit_period" in valid_params:
        strategy_params["exit_period"] = args.exit_period

    print(f"{'=' * 55}")
    print(f"  回测引擎")
    print(f"  策略: {args.strategy}  |  数据源: {args.source}")
    print(f"  资金: ¥{args.cash:,.0f}  |  手续费: {args.commission * 10000:.0f}/万")
    print(f"{'=' * 55}")

    if len(symbols) == 1:
        run_single(
            symbol=symbols[0],
            strategy_name=args.strategy,
            start=args.start, end=args.end,
            source=args.source,
            cash=args.cash, commission=args.commission,
            strategy_params=strategy_params,
            plot=not args.no_plot,
        )
    else:
        run_compare(
            symbols=symbols,
            strategy_name=args.strategy,
            start=args.start, end=args.end,
            source=args.source,
            cash=args.cash, commission=args.commission,
            strategy_params=strategy_params,
        )


if __name__ == "__main__":
    main()
