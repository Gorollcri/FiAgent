"""双均线金叉死叉策略。

参数：
    ma_short: 短期均线周期（默认 5）
    ma_long:  长期均线周期（默认 20）

规则：
    MA(短) 上穿 MA(长) → 全仓买入（金叉）
    MA(短) 下穿 MA(长) → 全仓卖出（死叉）
"""
from __future__ import annotations

import backtrader as bt


class MACrossStrategy(bt.Strategy):

    params = (
        ("ma_short", 5),
        ("ma_long", 20),
        ("printlog", True),
    )

    def __init__(self):
        self.ma_short = bt.indicators.SMA(self.data.close, period=self.p.ma_short)
        self.ma_long = bt.indicators.SMA(self.data.close, period=self.p.ma_long)
        self.crossover = bt.indicators.CrossOver(self.ma_short, self.ma_long)

    def next(self):
        if not self.position:
            if self.crossover > 0:
                self.buy()
                if self.p.printlog:
                    self._log(f"🔵 买入 close={self.data.close[0]:.2f}")
        else:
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
            self._log(f"💰 毛利={trade.pnl:.2f} 净利={trade.pnlcomm:.2f}")

    def _log(self, txt):
        dt = self.datas[0].datetime.date(0)
        print(f"  [{dt}] {txt}")
