"""布林带突破策略。

解决均线交叉策略在盘整期反复打脸的问题。

核心逻辑：
    - 布林带(20,2)识别波动率收缩
    - 价格突破上轨 + 成交量放大 → 买入
    - 价格跌破中轨 → 卖出

适用场景：
    - 盘整后启动的行情
    - 波动率收缩后的爆发

参数：
    bb_period:   布林带周期（默认 20）
    bb_dev:      标准差倍数（默认 2.0）
    vol_mult:    成交量放大倍数（默认 1.5）
"""
from __future__ import annotations

import backtrader as bt


class BollingerBreakoutStrategy(bt.Strategy):

    params = (
        ("bb_period", 20),
        ("bb_dev", 2.0),
        ("vol_mult", 1.5),
        ("printlog", True),
    )

    def __init__(self):
        # 布林带指标
        self.boll = bt.indicators.BollingerBands(
            self.data.close,
            period=self.p.bb_period,
            devfactor=self.p.bb_dev,
        )

        # 成交量均线
        self.vol_ma = bt.indicators.SMA(self.data.volume, period=self.p.bb_period)

        # 带宽：衡量波动率收缩
        self.bandwidth = (self.boll.top - self.boll.bot) / self.boll.mid

    def next(self):
        # 没有持仓时
        if not self.position:
            # 入场条件：
            # 1. 价格突破上轨
            # 2. 成交量放大（大于均量的vol_mult倍）
            # 3. 带宽有效（避免极端值）
            breakout = self.data.close[0] > self.boll.top[0]
            vol_confirm = self.data.volume[0] > self.vol_ma[0] * self.p.vol_mult
            valid_bandwidth = self.bandwidth[0] > 0

            if breakout and vol_confirm and valid_bandwidth:
                self.buy()
                if self.p.printlog:
                    self._log(
                        f"🔵 突破买入 close={self.data.close[0]:.2f} "
                        f"上轨={self.boll.top[0]:.2f} "
                        f"量比={self.data.volume[0]/self.vol_ma[0]:.1f}x"
                    )
        else:
            # 出场条件：价格跌破中轨
            if self.data.close[0] < self.boll.mid[0]:
                self.sell()
                if self.p.printlog:
                    self._log(
                        f"🔴 跌破中轨 close={self.data.close[0]:.2f} "
                        f"中轨={self.boll.mid[0]:.2f}"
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
