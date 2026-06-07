"""策略包 — 每个文件是一个独立策略。

使用方式：
    from strategies.ma_cross import MACrossStrategy
    from strategies import load_strategy

    # 按名称加载
    cls = load_strategy("ma_cross")
    cerebro.addstrategy(cls, ma_short=5, ma_long=20)
"""
from __future__ import annotations

import importlib
from typing import Type

import backtrader as bt


def load_strategy(name: str) -> Type[bt.Strategy]:
    """按名称加载策略类。

    Args:
        name: 策略模块名（不含 .py），如 "ma_cross"

    Returns:
        策略类（bt.Strategy 的子类）

    示例：
        cls = load_strategy("ma_cross")
        cerebro.addstrategy(cls, ma_short=5, ma_long=20)
    """
    module = importlib.import_module(f"strategies.{name}")
    # 约定：每个策略模块导出一个与模块同名（驼峰）的类
    # ma_cross → MACrossStrategy, rsi_reversal → RSIReversalStrategy
    class_name = _to_class_name(name)
    cls = getattr(module, class_name, None)
    if cls is None:
        # fallback：找模块里第一个 bt.Strategy 子类
        for attr_name in dir(module):
            attr = getattr(module, attr_name)
            if isinstance(attr, type) and issubclass(attr, bt.Strategy) and attr is not bt.Strategy:
                return attr
        raise AttributeError(f"策略模块 '{name}' 中未找到 Strategy 子类")
    return cls


def list_strategies() -> list[str]:
    """列出所有可用策略。"""
    from pathlib import Path
    strategy_dir = Path(__file__).parent
    return [
        f.stem for f in strategy_dir.glob("*.py")
        if f.stem != "__init__" and not f.stem.startswith("_")
    ]


def _to_class_name(module_name: str) -> str:
    """ma_cross → MACrossStrategy, rsi_reversal → RSIReversalStrategy"""
    parts = module_name.split("_")
    return "".join(p.capitalize() for p in parts) + "Strategy"
