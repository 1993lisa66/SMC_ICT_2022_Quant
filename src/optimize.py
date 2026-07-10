"""
参数优化模块 — 网格搜索 + Walk-Forward 验证

支持：
- 网格搜索：Swing Length / FVG Gap / Confluence 阈值 / R:R
- Walk-Forward 测试：前 70% 训练，后 30% 验证
- 按 Profit Factor 排序输出最优参数组合
"""

import itertools
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from src.backtest import run_backtest
from config.settings import INITIAL_CAPITAL, COMMISSION_PCT


# ============================================================
# 网格搜索
# ============================================================

def grid_search(
    df_1h: pd.DataFrame,
    df_5m: pd.DataFrame,
    param_grid: Dict[str, List] = None,
    metric: str = "profit_factor",
    max_combinations: int = 50,
    verbose: bool = True,
) -> pd.DataFrame:
    """
    网格搜索最优参数。

    Args:
        df_1h: 1H 数据
        df_5m: 5M 数据
        param_grid: 参数网格字典，如:
            {
                "swing_length": [5, 10, 15],
                "fvg_min_gap_pct": [0.03, 0.05, 0.1],
                "min_confluence": [2, 3, 4],
                "min_rr": [1.5, 2.0, 2.5],
            }
        metric: 排序指标 ("profit_factor", "total_return_pct", "sharpe_ratio")
        max_combinations: 最多测试参数组合数（防止组合爆炸）
        verbose: 是否打印进度

    Returns:
        按 metric 排序的参数组合 DataFrame
    """
    if param_grid is None:
        param_grid = {
            "swing_length": [5, 10, 15],
            "fvg_min_gap_pct": [0.03, 0.05, 0.1],
            "min_confluence": [2, 3],
            "min_rr": [1.5, 2.0],
        }

    # 生成所有参数组合
    keys = list(param_grid.keys())
    values = list(param_grid.values())
    all_combinations = list(itertools.product(*values))

    total = len(all_combinations)
    if verbose:
        print("=" * 60)
        print(f"参数网格搜索: {total} 种组合")
        print("=" * 60)
        print(f"参数维度: {', '.join(param_grid.keys())}")
        print(f"评价指标: {metric}")

    if total > max_combinations:
        # 随机采样
        rng = np.random.RandomState(42)
        indices = rng.choice(total, max_combinations, replace=False)
        all_combinations = [all_combinations[i] for i in sorted(indices)]
        if verbose:
            print(f"组合数过多，随机采样 {max_combinations} 组")

    results = []
    start_time = time.time()

    for idx, combo in enumerate(all_combinations):
        params = dict(zip(keys, combo))

        if verbose:
            print(f"\n[{idx+1}/{len(all_combinations)}] "
                  f"swing={params.get('swing_length')}, "
                  f"fvg={params.get('fvg_min_gap_pct')}, "
                  f"confluence={params.get('min_confluence')}, "
                  f"rr={params.get('min_rr')} ... ",
                  end="", flush=True)

        try:
            # 临时覆盖配置
            import config.settings as settings
            old_values = {}
            for k, v in params.items():
                old_values[k] = getattr(settings, k.upper(), None)
                setattr(settings, k.upper(), v)

            # 强制重新导入受影响的模块
            _reload_strategy_modules(params)

            result = run_backtest(
                df_1h, df_5m,
                capital=INITIAL_CAPITAL,
                commission=COMMISSION_PCT,
                min_confluence=params.get("min_confluence", 3),
                min_rr=params.get("min_rr", 2.0),
                verbose=False,
            )

            # 恢复配置
            for k, v in old_values.items():
                if v is not None:
                    setattr(settings, k.upper(), v)

            metrics = result["metrics"]
            score = metrics.get(metric, 0)

            results.append({
                **params,
                "total_trades": metrics["total_trades"],
                "win_rate": metrics["win_rate"],
                "profit_factor": metrics["profit_factor"],
                "total_pnl": metrics["total_pnl"],
                "total_return_pct": metrics["total_return_pct"],
                "max_drawdown_pct": metrics["max_drawdown_pct"],
                "sharpe_ratio": metrics["sharpe_ratio"],
                "avg_pnl": metrics["avg_pnl"],
            })

            if verbose:
                print(f"✓ {metric}={score:.2f} | trades={metrics['total_trades']}")

        except Exception as e:
            if verbose:
                print(f"✗ Error: {e}")

    elapsed = time.time() - start_time
    results_df = pd.DataFrame(results)
    if not results_df.empty:
        results_df.sort_values(metric, ascending=False, inplace=True)

    if verbose:
        print(f"\n{'=' * 60}")
        print(f"网格搜索完成 ({elapsed:.0f}s)")
        print(f"最优 {metric}: {results_df.iloc[0][metric]:.2f}" if not results_df.empty else "无结果")
        print(f"\nTop 5 参数组合:")
        top_cols = ["swing_length", "fvg_min_gap_pct", "min_confluence", "min_rr",
                     metric, "total_trades", "win_rate", "max_drawdown_pct"]
        available = [c for c in top_cols if c in results_df.columns]
        print(results_df[available].head(5).to_string(index=False))
        print("=" * 60)

    return results_df


# ============================================================
# Walk-Forward 测试
# ============================================================

def walk_forward_test(
    df_1h: pd.DataFrame,
    df_5m: pd.DataFrame,
    train_ratio: float = 0.7,
    params: Dict = None,
    verbose: bool = True,
) -> Dict:
    """
    Walk-Forward 验证：前 train_ratio 数据训练，剩余验证。

    Args:
        df_1h: 1H 数据
        df_5m: 5M 数据
        train_ratio: 训练集比例
        params: 固定参数（None = 使用默认设置）
        verbose: 是否打印进度

    Returns:
        {
            "train": {metrics}, "test": {metrics},
            "train_period": "...", "test_period": "...",
            "robustness_score": float (0-1)
        }
    """
    # 按时间切分
    split_idx_1h = int(len(df_1h) * train_ratio)
    split_idx_5m = int(len(df_5m) * train_ratio)

    df_1h_train = df_1h.iloc[:split_idx_1h]
    df_1h_test = df_1h.iloc[split_idx_1h:]
    df_5m_train = df_5m.iloc[:split_idx_5m]
    df_5m_test = df_5m.iloc[split_idx_5m:]

    train_period = f"{df_1h_train.index[0].strftime('%Y-%m-%d')} ~ {df_1h_train.index[-1].strftime('%Y-%m-%d')}"
    test_period = f"{df_1h_test.index[0].strftime('%Y-%m-%d')} ~ {df_1h_test.index[-1].strftime('%Y-%m-%d')}"

    if verbose:
        print("=" * 60)
        print(f"Walk-Forward 测试 (训练比例={train_ratio:.0%})")
        print("=" * 60)
        print(f"  训练集: {train_period} "
              f"(1H={len(df_1h_train)}, 5M={len(df_5m_train)})")
        print(f"  测试集: {test_period} "
              f"(1H={len(df_1h_test)}, 5M={len(df_5m_test)})")

    kwargs = {"verbose": False}
    if params:
        kwargs.update(params)

    # 训练集回测
    if verbose:
        print("\n[训练集]")
    train_result = run_backtest(df_1h_train, df_5m_train, **kwargs)
    train_metrics = train_result["metrics"]

    # 测试集回测
    if verbose:
        print("\n[测试集]")
    test_result = run_backtest(df_1h_test, df_5m_test, **kwargs)
    test_metrics = test_result["metrics"]

    # 鲁棒性评分
    robustness = _calc_robustness(train_metrics, test_metrics)

    if verbose:
        print("\n" + "=" * 60)
        print("  训练集 vs 测试集 对比")
        print("=" * 60)
        print(f"  {'指标':<20} {'训练集':>10} {'测试集':>10}")
        print(f"  {'─'*40}")
        for key, label in [("total_trades", "交易数"), ("win_rate", "胜率(%)"),
                            ("profit_factor", "Profit Factor"),
                            ("total_return_pct", "收益率(%)"),
                            ("max_drawdown_pct", "最大回撤(%)")]:
            tv = train_metrics.get(key, 0)
            sv = test_metrics.get(key, 0)
            print(f"  {label:<20} {tv:>10} {sv:>10}")
        print(f"\n  鲁棒性评分: {robustness:.2f}/1.00")
        print("=" * 60)

    return {
        "train": train_metrics,
        "test": test_metrics,
        "train_result": train_result,
        "test_result": test_result,
        "train_period": train_period,
        "test_period": test_period,
        "robustness_score": round(robustness, 2),
    }


def _calc_robustness(train_m: Dict, test_m: Dict) -> float:
    """
    计算鲁棒性评分 (0-1)：
    - 测试集 Profit Factor 大于阈值
    - 测试集回撤未显著恶化
    - 测试集仍产生交易
    """
    score = 0.0

    # 测试集有交易
    if test_m.get("total_trades", 0) >= 10:
        score += 0.3
    elif test_m.get("total_trades", 0) >= 5:
        score += 0.15

    # Profit Factor
    pf_test = test_m.get("profit_factor", 0)
    if pf_test > 1.5:
        score += 0.3
    elif pf_test > 1.0:
        score += 0.15

    # 回撤控制
    dd_test = test_m.get("max_drawdown_pct", 100)
    if dd_test < 20:
        score += 0.2
    elif dd_test < 35:
        score += 0.1

    # 训练/测试一致性
    pf_train = train_m.get("profit_factor", 0)
    if pf_train > 0 and pf_test > 0:
        pf_ratio = min(pf_test / pf_train, pf_train / pf_test)
        if pf_ratio > 0.5:
            score += 0.2
        elif pf_ratio > 0.3:
            score += 0.1

    return score


# ============================================================
# 辅助
# ============================================================

def _reload_strategy_modules(params: Dict):
    """重新加载受参数影响的核心模块（用于网格搜索中参数切换）。"""
    # 简化版：直接修改 settings 中的值并重新导入受影响模块
    import importlib

    modules_to_reload = [
        "src.strategy.bias",
        "src.strategy.confluence",
        "src.strategy.risk",
        "src.strategy.signal",
    ]

    for mod_name in modules_to_reload:
        try:
            importlib.reload(importlib.import_module(mod_name))
        except Exception:
            pass
