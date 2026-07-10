"""
数据获取模块 — 通过 ccxt 下载历史 OHLCV 数据

支持：
- 从 OKX / Binance 下载任意交易对和周期
- 自动保存到 data/ 目录
- 增量更新（只下载缺失部分）
- 本地缓存优先（已有数据不上网）
"""

import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple, Callable

import pandas as pd
import ccxt

from config.settings import SYMBOL, HIGHER_TF, ENTRY_TF, EXCHANGE_ID, MONITORED_SYMBOLS
from config.credentials import get_exchange_credentials

# 项目数据目录
DATA_DIR = Path(__file__).parent.parent / "data"


# ============================================================
# 交易所连接
# ============================================================

def _create_exchange(
    exchange_id: str = None,
    with_credentials: bool = False,
) -> ccxt.Exchange:
    """
    创建 ccxt 交易所实例。

    默认不携带 API 凭据，因为下载 OHLCV 是公开接口，
    携带凭据反而会触发 OKX 50101 环境不匹配错误。

    OKX (推荐): ccxt.okx()
    Binance:     ccxt.binance()

    Args:
        exchange_id: "okx" 或 "binance"，默认使用 settings.EXCHANGE_ID
        with_credentials: 是否携带 API 凭据（仅交易接口需要）
    """
    if exchange_id is None:
        exchange_id = EXCHANGE_ID

    common_config = {
        "enableRateLimit": True,
        "options": {"defaultType": "spot"},
    }

    if exchange_id == "okx":
        if with_credentials:
            creds = get_exchange_credentials(exchange_id)
            ex = ccxt.okx({**common_config, **creds})
        else:
            ex = ccxt.okx(common_config)
    else:
        if with_credentials:
            creds = get_exchange_credentials(exchange_id)
            ex = ccxt.binance({
                **common_config,
                "apiKey": creds.get("apiKey", ""),
                "secret": creds.get("secret", ""),
            })
        else:
            ex = ccxt.binance(common_config)

    return ex


def _get_exchange(sandbox: bool = False) -> ccxt.Exchange:
    """
    获取 ccxt 交易所实例（公开接口，无凭据）。

    注意：数据下载使用公开接口，不携带 API 凭据，
    避免 OKX 50101（环境不匹配）错误。
    """
    ex = _create_exchange(with_credentials=False)
    if sandbox:
        ex.set_sandbox_mode(True)
    return ex


# ============================================================
# 数据下载
# ============================================================

def download_ohlcv(
    symbol: str = SYMBOL,
    timeframe: str = ENTRY_TF,
    since: Optional[datetime] = None,
    limit: int = 1000,
    exchange: Optional[ccxt.Exchange] = None,
    verbose: bool = True,
) -> pd.DataFrame:
    """
    下载 OHLCV 历史数据。

    Args:
        symbol: 交易对，如 "BTC/USDT"
        timeframe: K线周期，如 "5m", "1h"
        since: 起始时间（UTC datetime），None = 1年前
        limit: 每次请求最大数量（Binance 上限 1000）
        exchange: 已有的 ccxt 交易所实例
        verbose: 是否打印进度

    Returns:
        DataFrame: [open, high, low, close, volume]，索引为 DatetimeIndex (UTC)
    """
    if exchange is None:
        exchange = _get_exchange()

    if since is None:
        since = datetime.now(timezone.utc).replace(
            year=datetime.now(timezone.utc).year - 1,
            month=1, day=1, hour=0, minute=0, second=0, microsecond=0,
        )

    since_ms = int(since.timestamp() * 1000)
    all_candles = []
    retries = 0
    max_retries = 6

    if verbose:
        print(f"下载 {symbol} {timeframe} | 起始: {since.strftime('%Y-%m-%d')} ",
              end="", flush=True)

    while True:
        try:
            candles = exchange.fetch_ohlcv(
                symbol, timeframe, since=since_ms, limit=limit
            )
            retries = 0  # 成功后重置
        except Exception as e:
            retries += 1
            if retries > max_retries:
                print(f"\n  ❌ 已达最大重试次数({max_retries})，放弃")
                break
            wait = min(5 * (2 ** (retries - 1)), 60)  # 指数退避: 5,10,20,40,60,60
            print(f"\n  ⚠️ 请求失败: {e}，{wait}秒后重试({retries}/{max_retries})...")
            time.sleep(wait)
            continue

        if not candles:
            break

        all_candles.extend(candles)

        if verbose:
            print(".", end="", flush=True)

        # 更新 since 为最后一条 + 1ms
        last_ts = candles[-1][0]
        if last_ts == since_ms:
            break
        since_ms = last_ts + 1

        # OKX 公开接口仍需适度延迟
        time.sleep(0.2)

    if verbose:
        print(f" done ({len(all_candles)} 条)")

    if not all_candles:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

    df = pd.DataFrame(
        all_candles,
        columns=["timestamp", "open", "high", "low", "close", "volume"],
    )
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    df.set_index("timestamp", inplace=True)
    df.sort_index(inplace=True)
    df.drop_duplicates(inplace=True)

    return df


def download_and_save(
    symbol: str = SYMBOL,
    timeframe: str = ENTRY_TF,
    since: Optional[datetime] = None,
    data_dir: str = None,
    force_redownload: bool = False,
    verbose: bool = True,
) -> pd.DataFrame:
    """
    下载数据并保存到 CSV，支持增量更新。

    - 如果本地已有数据且非强制重下，只下载缺失部分并拼接
    - 自动去重和排序

    Args:
        symbol: 交易对
        timeframe: K线周期
        since: 数据起始时间
        data_dir: 保存目录，默认 data/
        force_redownload: 是否强制重新下载全部
        verbose: 是否打印进度

    Returns:
        完整 OHLCV DataFrame
    """
    if data_dir is None:
        data_dir = DATA_DIR
    else:
        data_dir = Path(data_dir)

    data_dir.mkdir(parents=True, exist_ok=True)

    # 文件名：BTCUSDT_5m.csv
    symbol_clean = symbol.replace("/", "")
    filepath = data_dir / f"{symbol_clean}_{timeframe}.csv"

    existing_df = None
    if not force_redownload and filepath.exists():
        existing_df = pd.read_csv(filepath, parse_dates=["timestamp"])
        existing_df.set_index("timestamp", inplace=True)
        if verbose:
            print(f"本地已有 {len(existing_df)} 条 {symbol} {timeframe} 数据")

    # 确定下载起始时间
    if existing_df is not None and not existing_df.empty and not force_redownload:
        # 从最后一条数据之后开始
        last_date = existing_df.index.max()
        download_since = last_date.to_pydatetime()
        if verbose:
            print(f"增量更新：从 {download_since.strftime('%Y-%m-%d %H:%M')} 开始")
    else:
        download_since = since
        if verbose:
            print(f"全量下载：从 {download_since.strftime('%Y-%m-%d') if download_since else '1年前'} 开始")

    # 下载新数据
    exchange = _get_exchange()
    new_df = download_ohlcv(
        symbol=symbol,
        timeframe=timeframe,
        since=download_since,
        exchange=exchange,
        verbose=verbose,
    )

    # 合并
    if existing_df is not None and not existing_df.empty:
        df = pd.concat([existing_df, new_df])
        df = df[~df.index.duplicated(keep="last")]
        df.sort_index(inplace=True)
        if verbose:
            print(f"合并后总计: {len(df)} 条")
    else:
        df = new_df

    # 保存
    df.to_csv(filepath)
    if verbose:
        print(f"已保存: {filepath} ({len(df)} 条, {filepath.stat().st_size/1024:.0f} KB)")

    return df


def load_data(
    symbol: str = SYMBOL,
    timeframe: str = ENTRY_TF,
    data_dir: str = None,
) -> Optional[pd.DataFrame]:
    """
    从本地 CSV 加载已有数据。

    Returns:
        DataFrame 或 None（无本地数据）
    """
    if data_dir is None:
        data_dir = DATA_DIR
    else:
        data_dir = Path(data_dir)

    symbol_clean = symbol.replace("/", "")
    filepath = data_dir / f"{symbol_clean}_{timeframe}.csv"

    if not filepath.exists():
        return None

    df = pd.read_csv(filepath, parse_dates=["timestamp"])
    df.set_index("timestamp", inplace=True)
    df.sort_index(inplace=True)
    return df


def load_or_download(
    symbol: str = SYMBOL,
    timeframe: str = ENTRY_TF,
    since: Optional[datetime] = None,
    data_dir: str = None,
    verbose: bool = True,
) -> pd.DataFrame:
    """
    智能获取数据：本地有则加载并增量更新，没有则全量下载。

    Returns:
        完整 DataFrame
    """
    df = load_data(symbol, timeframe, data_dir)

    if df is not None and len(df) > 0:
        # 检查是否需要增量更新（数据是否过时）
        last_date = df.index.max()
        now = datetime.now(timezone.utc)
        if timeframe.endswith("m"):
            max_gap_minutes = int(timeframe[:-1]) * 100  # 5m -> 500分钟
        else:
            max_gap_minutes = {
                "1h": 24 * 60, "4h": 7 * 24 * 60, "1d": 14 * 24 * 60,
            }.get(timeframe, 7 * 24 * 60)

        if (now - last_date).total_seconds() / 60 > max_gap_minutes:
            if verbose:
                print(f"{symbol} {timeframe} 数据较旧（{last_date}），尝试增量更新...")
            return download_and_save(
                symbol=symbol, timeframe=timeframe, since=since,
                data_dir=data_dir, verbose=verbose,
            )
        else:
            if verbose:
                print(f"加载本地数据: {symbol} {timeframe} ({len(df)} 条, "
                      f"{df.index[0].strftime('%Y-%m-%d')} ~ {df.index[-1].strftime('%Y-%m-%d')})")
            return df

    return download_and_save(
        symbol=symbol, timeframe=timeframe, since=since,
        data_dir=data_dir, verbose=verbose,
    )


def download_pair(
    symbol: str = SYMBOL,
    since: Optional[datetime] = None,
    data_dir: str = None,
    force_redownload: bool = False,
    verbose: bool = True,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    下载交易对的双时间框架数据（1H + 5M）。

    Returns:
        (df_1h, df_5m)
    """
    if verbose:
        print("=" * 60)
        print(f"数据获取: {symbol}")
        print("=" * 60)

    if force_redownload:
        df_1h = download_and_save(
            symbol, HIGHER_TF, since=since, data_dir=data_dir,
            force_redownload=True, verbose=verbose,
        )
        df_5m = download_and_save(
            symbol, ENTRY_TF, since=since, data_dir=data_dir,
            force_redownload=True, verbose=verbose,
        )
    else:
        df_1h = load_or_download(
            symbol, HIGHER_TF, since=since, data_dir=data_dir, verbose=verbose,
        )
        df_5m = load_or_download(
            symbol, ENTRY_TF, since=since, data_dir=data_dir, verbose=verbose,
        )

    if verbose:
        print(f"\n  1H: {len(df_1h)} 条 | {df_1h.index[0]} ~ {df_1h.index[-1]}")
        print(f"  5M: {len(df_5m)} 条 | {df_5m.index[0]} ~ {df_5m.index[-1]}")
        print("=" * 60)

    return df_1h, df_5m


# ============================================================
# 数据验证
# ============================================================

def validate_ohlcv(df: pd.DataFrame) -> Tuple[bool, str]:
    """
    验证数据完整性。

    Returns:
        (is_valid, message)
    """
    required_cols = {"open", "high", "low", "close", "volume"}
    missing = required_cols - set(df.columns)
    if missing:
        return False, f"缺少列: {missing}"

    if len(df) < 100:
        return False, f"数据量太少: {len(df)}"

    # 检查数值有效性
    if (df["high"] < df["low"]).any():
        return False, "存在 high < low 的数据"

    if (df["open"] <= 0).any() or (df["close"] <= 0).any():
        return False, "存在价格为 0 或负值"

    if df.index.duplicated().any():
        return False, "存在重复索引"

    if not df.index.is_monotonic_increasing:
        return False, "索引未按时间排序"

    return True, f"OK ({len(df)} 条, "
    f"{df.index[0].strftime('%Y-%m-%d')} ~ {df.index[-1].strftime('%Y-%m-%d')})"


def download_all_pairs(
    symbols: list = None,
    since: Optional[datetime] = None,
    data_dir: str = None,
    force_redownload: bool = False,
    verbose: bool = True,
) -> dict:
    """
    下载所有配置的交易对数据（1H + 5M 双时间框架）。

    Args:
        symbols: 交易对列表，默认 MONITORED_SYMBOLS
        since: 数据起始时间
        data_dir: 保存目录
        force_redownload: 是否强制全量重下
        verbose: 是否打印进度

    Returns:
        {symbol: (df_1h, df_5m), ...}
    """
    if symbols is None:
        symbols = MONITORED_SYMBOLS

    results = {}
    failed = []

    if verbose:
        print(f"\n{'=' * 60}")
        print(f"📥 批量下载数据 — {len(symbols)} 个交易对")
        print(f"{'=' * 60}")

    for i, sym in enumerate(symbols, 1):
        if verbose:
            print(f"\n[{i}/{len(symbols)}] {sym}")

        try:
            df_1h, df_5m = download_pair(
                sym, since=since, data_dir=data_dir,
                force_redownload=force_redownload, verbose=verbose,
            )
            results[sym] = (df_1h, df_5m)
        except Exception as e:
            if verbose:
                print(f"  ❌ {sym} 下载失败: {e}")
            failed.append(sym)

    if verbose:
        print(f"\n{'=' * 60}")
        print(f"✅ {len(results)}/{len(symbols)} 个交易对下载成功")
        if failed:
            print(f"❌ 失败: {', '.join(failed)}")
        print(f"{'=' * 60}")

    return results


def describe_data(df: pd.DataFrame, name: str = "") -> str:
    """返回数据集的描述信息。"""
    if df.empty:
        return f"{name}: 无数据"

    lines = [
        f"{name}: {len(df)} 条 | "
        f"{df.index[0].strftime('%Y-%m-%d %H:%M')} ~ {df.index[-1].strftime('%Y-%m-%d %H:%M')}",
        f"  价格范围: {df['low'].min():.2f} ~ {df['high'].max():.2f}",
        f"  日均波动: {df['close'].pct_change().std() * 100:.2f}%",
        f"  缺失值: {df.isnull().sum().sum()}",
    ]
    return "\n".join(lines)
