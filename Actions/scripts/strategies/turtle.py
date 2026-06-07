"""海龟交易法则。

经典趋势跟踪系统，由Richard Dennis在1980年代传授。

核心逻辑：
    - 20日高点突破入场
    - 10日低点突破出场
    - ATR动态止损
    - 金字塔加仓（最多4次）

适用场景：
    - 强趋势行情
    - 日线级别长线持仓

参数：
    entry_period:  入场通道周期（默认 20）
    exit_period:   出场通道周期（默认 10）
    atr_period:    ATR周期（默认 20）
    max_units:     最大加仓次数（默认 4）
"""
from __future__ import annotations

import backtrader as bt


class TurtleStrategy(bt.Strategy):

    params = (
        ("entry_period", 20),
        ("exit_period", 10),
        ("atr_period", 20),
        ("max_units", 4),
        ("printlog", True),
    )

    def __init__(self):
        # 入场通道：20日最高价
        self.entry_high = bt.indicators.Highest(self.data.high, period=self.p.entry_period)

        # 出场通道：10日最低价
        self.exit_low = bt.indicators.Lowest(self.data.low, period=self.p.exit_period)

        # ATR：用于止损和加仓
        self.atr = bt.indicators.ATR(self.data, period=self.p.atr_period)

        # 仓位管理
        self.units = 0  # 当前加仓次数
        self.last_entry_price = 0  # 上次入场价格
        self.stop_price = 0  # 止损价格

    def next(self):
        # 没有持仓时
        if not self.position:
            # 入场条件：价格突破20日高点
            if self.data.close[0] > self.entry_high[-1]:
                self.buy()
                self.units = 1
                self.last_entry_price = self.data.close[0]
                self.stop_price = self.data.close[0] - 2 * self.atr[0]
                if self.p.printlog:
                    self._log(
                        f"🔵 突破买入 close={self.data.close[0]:.2f} "
                        f"止损={self.stop_price:.2f} 单位={self.units}"
                    )
        else:
            # 检查是否需要加仓
            if self.units < self.p.max_units:
                # 加仓条件：价格上涨0.5个ATR
                if self.data.close[0] >= self.last_entry_price + 0.5 * self.atr[0]:
                    self.buy()
                    self.units += 1
                    self.last_entry_price = self.data.close[0]
                    # 止损上移
                    self.stop_price = self.data.close[0] - 2 * self.atr[0]
                    if self.p.printlog:
                        self._log(
                            f"🔵 加仓买入 close={self.data.close[0]:.2f} "
                            f"止损={self.stop_price:.2f} 单位={self.units}"
                        )

            # 出场条件：
            # 1. 价格跌破10日低点
            # 2. 价格跌破止损线
            if self.data.close[0] < self.exit_low[-1]:
                self.sell()
                if self.p.printlog:
                    self._log(
                        f"🔴 通道出场 close={self.data.close[0]:.2f} "
                        f"10日低点={self.exit_low[-1]:.2f}"
                    )
                self.units = 0
            elif self.data.close[0] < self.stop_price:
                self.sell()
                if self.p.printlog:
                    self._log(
                        f"🔴 止损出场 close={self.data.close[0]:.2f} "
                        f"止损={self.stop_price:.2f}"
                    )
                self.units = 0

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
            self._log(f"💰 毛利={trade.pnl:.2f} 净利={trade.pnlcomm:.2f}")

    def _log(self, txt):
        dt = self.datas[0].datetime.date(0)
        print(f"  [{dt}] {txt}")
