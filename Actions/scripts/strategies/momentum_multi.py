"""多因子动量策略。

解决单一均线交叉策略信号质量低的问题。

核心逻辑：
    - 价格动量：N日涨幅
    - 相对强度：价格相对于均线的位置
    - 成交量确认：量价配合
    - 三因子综合评分，阈值触发

适用场景：
    - 趋势启动初期
    - 需要多重确认的稳健策略

参数：
    momentum_period: 动量周期（默认 20）
    vol_confirm:     是否确认成交量（默认 True）
    score_thresh:    综合评分阈值（默认 0.6）
"""
from __future__ import annotations

import backtrader as bt


class MomentumMultiStrategy(bt.Strategy):

    params = (
        ("momentum_period", 20),
        ("vol_confirm", True),
        ("score_thresh", 0.6),
        ("printlog", True),
    )

    def __init__(self):
        # 动量指标：N日ROC
        self.roc = bt.indicators.ROC(self.data.close, period=self.p.momentum_period)

        # 均线：判断相对强度
        self.sma = bt.indicators.SMA(self.data.close, period=self.p.momentum_period)

        # 成交量均线
        self.vol_ma = bt.indicators.SMA(self.data.volume, period=self.p.momentum_period)

        # RSI：辅助判断超买超卖
        self.rsi = bt.indicators.RSI(self.data.close, period=14)

    def next(self):
        # 计算综合评分
        score = self._calc_score()

        # 没有持仓时
        if not self.position:
            # 入场条件：综合评分超过阈值
            if score >= self.p.score_thresh:
                self.buy()
                if self.p.printlog:
                    self._log(
                        f"🔵 动量买入 close={self.data.close[0]:.2f} "
                        f"评分={score:.2f} ROC={self.roc[0]:.1f}%"
                    )
        else:
            # 出场条件：
            # 1. 动量转负（ROC < 0）
            # 2. 价格跌破均线
            # 3. RSI超买后回落
            if self.roc[0] < 0 and self.data.close[0] < self.sma[0]:
                self.sell()
                if self.p.printlog:
                    self._log(
                        f"🔴 动量衰竭 close={self.data.close[0]:.2f} "
                        f"ROC={self.roc[0]:.1f}%"
                    )

    def _calc_score(self) -> float:
        """计算多因子综合评分（0~1）。"""
        score = 0.0
        count = 0

        # 因子1：价格动量（ROC > 0）
        if self.roc[0] > 0:
            score += 1.0
        count += 1

        # 因子2：相对强度（价格在均线上方）
        if self.data.close[0] > self.sma[0]:
            score += 1.0
        count += 1

        # 因子3：成交量确认
        if self.p.vol_confirm:
            if self.data.volume[0] > self.vol_ma[0]:
                score += 1.0
            count += 1

        # 因子4：RSI不在超买区（< 70）
        if self.rsi[0] < 70:
            score += 1.0
        count += 1

        return score / count if count > 0 else 0.0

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
