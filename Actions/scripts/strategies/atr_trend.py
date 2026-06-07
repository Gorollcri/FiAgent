"""ATR趋势跟踪策略。

解决均线交叉策略的两个痛点：
    1. 止损固定，不适应波动率变化
    2. 盘整期频繁假信号

核心逻辑：
    - EMA(20) 判断趋势方向
    - ATR(14) 动态止损（2倍ATR）
    - 趋势确认后入场，跌破止损线出场

适用场景：
    - 趋势明显的个股
    - 日线级别长线持仓

参数：
    ema_period:  趋势判断均线周期（默认 20）
    atr_period:  ATR计算周期（默认 14）
    atr_mult:    止损倍数（默认 2.0）
"""
from __future__ import annotations

import backtrader as bt


class AtrTrendStrategy(bt.Strategy):

    params = (
        ("ema_period", 20),
        ("atr_period", 14),
        ("atr_mult", 2.0),
        ("printlog", True),
    )

    def __init__(self):
        # 趋势判断：EMA
        self.ema = bt.indicators.EMA(self.data.close, period=self.p.ema_period)

        # 波动率：ATR
        self.atr = bt.indicators.ATR(self.data, period=self.p.atr_period)

        # 趋势方向：价格在EMA上方为多头
        self.trend_up = self.data.close > self.ema

        # 止损线：入场后动态计算
        self.stop_line = None
        self.entry_price = None

    def next(self):
        # 没有持仓时
        if not self.position:
            # 入场条件：价格在EMA上方，且ATR有效
            if self.trend_up[0] and self.atr[0] > 0:
                self.buy()
                self.entry_price = self.data.close[0]
                self.stop_line = self.data.close[0] - self.atr[0] * self.p.atr_mult
                if self.p.printlog:
                    self._log(
                        f"🔵 买入 close={self.data.close[0]:.2f} "
                        f"止损={self.stop_line:.2f} ATR={self.atr[0]:.2f}"
                    )
        else:
            # 更新止损线（只上移，不下移）
            new_stop = self.data.close[0] - self.atr[0] * self.p.atr_mult
            if new_stop > self.stop_line:
                self.stop_line = new_stop

            # 出场条件：价格跌破止损线 或 跌破EMA
            if self.data.close[0] < self.stop_line:
                self.sell()
                if self.p.printlog:
                    self._log(
                        f"🔴 止损 close={self.data.close[0]:.2f} "
                        f"止损线={self.stop_line:.2f}"
                    )
            elif self.data.close[0] < self.ema[0]:
                self.sell()
                if self.p.printlog:
                    self._log(
                        f"🔴 趋势反转 close={self.data.close[0]:.2f} "
                        f"EMA={self.ema[0]:.2f}"
                    )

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
