"""金叉死叉 + ADX 趋势过滤策略。

解决纯 MA 交叉在盘整期反复打脸的问题。

规则：
    买入条件 = 金叉 AND ADX > 阈值（趋势明确才买）
    卖出条件 = 死叉（卖出不加过滤，防止趋势反转时跑不掉）

参数：
    ma_short:    短期均线周期（默认 5）
    ma_long:     长期均线周期（默认 20）
    adx_period:  ADX 计算周期（默认 14）
    adx_thresh:  ADX 阈值，高于此值才认为有趋势（默认 25）

对比 ma_cross 策略：
    - 趋势市：两者都能抓住行情
    - 盘整市：ma_cross 反复买卖亏手续费，ma_cross_adx 不交易
    - 代价：ADX 有滞后，可能错过趋势初期的一小段
"""
from __future__ import annotations

import backtrader as bt


class MACrossAdxStrategy(bt.Strategy):

    params = (
        ("ma_short", 5),
        ("ma_long", 20),
        ("adx_period", 14),
        ("adx_thresh", 22),
        ("printlog", True),
    )

    def __init__(self):
        # 均线指标
        self.ma_short = bt.indicators.SMA(self.data.close, period=self.p.ma_short)
        self.ma_long = bt.indicators.SMA(self.data.close, period=self.p.ma_long)
        self.crossover = bt.indicators.CrossOver(self.ma_short, self.ma_long)

        # ADX 指标 — 衡量趋势强度，不管方向
        self.adx = bt.indicators.AverageDirectionalMovementIndex(
            self.data, period=self.p.adx_period
        )

    def next(self):
        adx_val = self.adx[0]
        has_trend = adx_val > self.p.adx_thresh

        if not self.position:
            # 买入：金叉 + 趋势确认
            if self.crossover > 0:
                if has_trend:
                    self.buy()
                    if self.p.printlog:
                        self._log(
                            f"🔵 买入 close={self.data.close[0]:.2f} "
                            f"ADX={adx_val:.1f} ✓趋势确认"
                        )
                else:
                    if self.p.printlog:
                        self._log(
                            f"⏸️  金叉但放弃 close={self.data.close[0]:.2f} "
                            f"ADX={adx_val:.1f} ✗盘整中"
                        )
        else:
            # 卖出：死叉（不过滤，跑路要紧）
            if self.crossover < 0:
                self.sell()
                if self.p.printlog:
                    self._log(
                        f"🔴 卖出 close={self.data.close[0]:.2f} ADX={adx_val:.1f}"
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
