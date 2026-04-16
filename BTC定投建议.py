# btc_dca_bot.py
# BTC 智能定投决策系统（只判断，不下单）

import requests
import math
from datetime import date, datetime

# ── 配置区 ──────────────────────────────────────────────
FRED_API_KEY    = "需要注册"   # 免费注册 https://fred.stlouisfed.org/
BASE_INVESTMENT = 100                   # 基础定投金额（美元/周）
BITCOIN_GENESIS = date(2009, 1, 3)      # 比特币创世块日期
# ────────────────────────────────────────────────────────


# ═══════════════════════════════════════════
#  模块一：AHR999 囤币指数
# ═══════════════════════════════════════════

def get_btc_price_history(days: int = 200) -> list[float]:
    """从 CoinGecko 免费 API 拉取每日收盘价（最近 N 天）"""
    url = "https://api.coingecko.com/api/v3/coins/bitcoin/market_chart"
    params = {"vs_currency": "usd", "days": days, "interval": "daily"}
    resp = requests.get(url, params=params, timeout=15)
    resp.raise_for_status()
    prices = [p[1] for p in resp.json()["prices"]]
    return prices

def calculate_ahr999(prices: list[float]) -> tuple[float, dict]:
    """
    AHR999 = P² / (C200 × V)
    C200 = 过去200天收盘价几何均值
    V    = 10^(5.84 × log10(币龄天数) - 17.01)
    """
    current_price = prices[-1]

    # 几何均值（取对数均值再还原）
    log_sum = sum(math.log(p) for p in prices[-200:])
    c200 = math.exp(log_sum / min(len(prices), 200))

    # 币龄（天）
    coin_age = (date.today() - BITCOIN_GENESIS).days
    v = 10 ** (5.84 * math.log10(coin_age) - 17.01)

    ahr999 = (current_price ** 2) / (c200 * v)

    details = {
        "current_price": current_price,
        "c200_geometric_mean": round(c200, 2),
        "coin_age_days": coin_age,
        "growth_valuation_v": round(v, 2),
        "ahr999": round(ahr999, 4),
    }
    return ahr999, details

def ahr999_to_signal(ahr999: float) -> float:
    """
    < 0.45        → 极佳抄底区  → 1.0
    0.45 ~ 1.2    → 正常定投区  → 线性映射 0.8 → 0.3
    > 1.2         → 偏高        → 0.0
    """
    if ahr999 < 0.45:
        return 1.0
    elif ahr999 <= 1.2:
        ratio = (ahr999 - 0.45) / (1.2 - 0.45)
        return round(0.8 - ratio * (0.8 - 0.3), 4)
    else:
        return 0.0


# ═══════════════════════════════════════════
#  模块二：恐惧贪婪指数（Fear & Greed Index）
# ═══════════════════════════════════════════

def get_fear_greed_index() -> tuple[int, str]:
    """
    主源：alternative.me（最常用，免费，无需 API key）
    备源：CoinStats API（如主源挂了自动切换）
    """
    # 主源
    try:
        url = "https://api.alternative.me/fng/?limit=1"
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()["data"][0]
        return int(data["value"]), data["value_classification"]
    except Exception as e:
        print(f"  [警告] alternative.me 主源失败: {e}，尝试备用源…")

    # 备源：CoinStats
    try:
        url = "https://openapiv1.coinstats.app/coins/fear-greed"
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        value = int(resp.json()["now"]["value"])
        label = resp.json()["now"]["valueText"]
        return value, label
    except Exception as e:
        print(f"  [警告] CoinStats 备用源也失败: {e}，使用默认值 50")
        return 50, "Neutral（默认）"

def fgi_to_signal(fgi: int) -> float:
    """
    < 20   → 极度恐惧 → 1.0
    20~40  → 恐惧     → 0.8
    40~60  → 中性     → 0.5
    60~80  → 贪婪     → 0.2
    > 80   → 极度贪婪 → 0.0
    """
    if fgi < 20:   return 1.0
    elif fgi < 40: return 0.8
    elif fgi < 60: return 0.5
    elif fgi < 80: return 0.2
    else:          return 0.0


# ═══════════════════════════════════════════
#  模块三：宏观经济信号（FRED API）
# ═══════════════════════════════════════════

def _get_fred_series(series_id: str, limit: int = 6) -> list[float]:
    """从 FRED 拉取最新 N 条数据（倒序，index 0 = 最新）"""
    url = "https://api.stlouisfed.org/fred/series/observations"
    params = {
        "series_id": series_id,
        "api_key": FRED_API_KEY,
        "file_type": "json",
        "limit": limit,
        "sort_order": "desc",
    }
    resp = requests.get(url, params=params, timeout=15)
    resp.raise_for_status()
    obs = resp.json().get("observations", [])
    # 过滤掉缺失值 "."
    values = [float(o["value"]) for o in obs if o["value"] != "."]
    return values

def get_macro_signal() -> tuple[float, dict]:
    """
    三个指标各贡献 0.33：
    - FEDFUNDS（联邦基金利率）：最新值 < 3个月前 → 降息趋势 → +0.33
    - DTWEXBGS（美元广义指数，FRED 内 DXY 最佳替代）：趋势下降 → +0.33
    - M2SL（M2 货币供应量）：趋势上升 → +0.33
    若 FRED_API_KEY 未设置，宏观信号默认 0.5（中性）
    """
    details = {}
    score = 0.0

    if FRED_API_KEY == "YOUR_FRED_API_KEY":
        return 0.5, {"说明": "未配置 FRED_API_KEY，宏观信号默认 0.5（中性）"}

    indicators = [
        ("FEDFUNDS", "联邦基金利率",   "down"),  # 下降 = 鸽派 = 利好
        ("DTWEXBGS", "美元广义指数",   "down"),  # 下降 = 美元走弱 = 利好 BTC
        ("M2SL",     "M2 货币供应量", "up"),    # 上升 = 流动性扩张 = 利好
    ]

    for series_id, name, direction in indicators:
        try:
            vals = _get_fred_series(series_id, limit=6)
            if len(vals) < 2:
                details[name] = "数据不足，跳过"
                continue
            newest, oldest = vals[0], vals[-1]
            is_favorable = (newest < oldest) if direction == "down" else (newest > oldest)
            if is_favorable:
                score += 0.33
                arrow = "↓" if direction == "down" else "↑"
                details[name] = f"{arrow} 有利趋势 ({oldest:.2f} → {newest:.2f}) +0.33"
            else:
                arrow = "↑" if direction == "down" else "↓"
                details[name] = f"{arrow} 不利/中性 ({oldest:.2f} → {newest:.2f}) +0"
        except Exception as e:
            details[name] = f"获取失败: {e}"

    return round(min(score, 1.0), 4), details


# ═══════════════════════════════════════════
#  合成信号 & 决策输出
# ═══════════════════════════════════════════

def composite_signal(ahr_s: float, fgi_s: float, macro_s: float) -> float:
    """加权合成：AHR999 40% + FGI 35% + 宏观 25%"""
    return round(ahr_s * 0.4 + fgi_s * 0.35 + macro_s * 0.25, 4)

def signal_to_multiplier(signal: float) -> float:
    """信号 0~1 线性映射到投资倍数 0.5x ~ 3.0x"""
    return round(0.5 + signal * (3.0 - 0.5), 2)

def should_skip(ahr999: float, fgi: int) -> bool:
    """跳过条件：AHR999 > 1.2 且 FGI > 75（双重过热信号）"""
    return ahr999 > 1.2 and fgi > 75

def print_report(
    ahr999: float, ahr_details: dict,
    fgi: int, fgi_label: str,
    macro_score: float, macro_details: dict,
    ahr_s: float, fgi_s: float, macro_s: float,
    comp: float, multiplier: float, skip: bool
):
    sep = "=" * 55
    print(f"\n{sep}")
    print(f"  📊 BTC 智能定投决策报告  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(sep)

    # AHR999
    print("\n【1】AHR999 囤币指数")
    print(f"  当前 BTC 价格        : ${ahr_details['current_price']:,.2f}")
    print(f"  200日几何均值 C200   : ${ahr_details['c200_geometric_mean']:,.2f}")
    print(f"  币龄天数             : {ahr_details['coin_age_days']} 天")
    print(f"  指数增长估值 V       : ${ahr_details['growth_valuation_v']:,.2f}")
    print(f"  AHR999 值            : {ahr999:.4f}", end="  ")
    if ahr999 < 0.45:   print("🟢 极佳抄底区")
    elif ahr999 <= 1.2: print("🟡 正常定投区")
    else:               print("🔴 偏高，需谨慎")
    print(f"  AHR999 信号值        : {ahr_s}")

    # FGI
    print("\n【2】恐惧贪婪指数 (FGI)")
    fgi_bar = "█" * (fgi // 5) + "░" * (20 - fgi // 5)
    print(f"  FGI 值 : {fgi:3d}/100  [{fgi_bar}]  {fgi_label}")
    print(f"  FGI 信号值 : {fgi_s}")

    # Macro
    print("\n【3】宏观经济信号")
    for k, v in macro_details.items():
        print(f"  {k:<18}: {v}")
    print(f"  宏观综合信号值 : {macro_score}")

    # 合成
    print(f"\n{'-'*55}")
    print(f"  加权合成信号  =  {ahr_s}×0.40 + {fgi_s}×0.35 + {macro_score}×0.25")
    print(f"               =  {comp}")
    print(f"  投资倍数      =  {multiplier}x")
    invest = round(BASE_INVESTMENT * multiplier, 2)
    print(f"  本周建议投入  =  ${invest:,.2f}（基础 ${BASE_INVESTMENT} × {multiplier}x）")

    # 最终建议
    print(f"\n{'─'*55}")
    if skip:
        print("  🚫 【跳过】AHR999 > 1.2 且 FGI > 75，双重过热，本周不买")
    elif comp >= 0.5:
        print(f"  ✅ 【推荐买入】综合信号 {comp} ≥ 0.5，建议定投 ${invest:,.2f}")
    else:
        print(f"  ⏸  【暂缓观望】综合信号 {comp} < 0.5，本周不建议加仓")
    print(sep + "\n")


# ═══════════════════════════════════════════
#  主程序
# ═══════════════════════════════════════════

def main():
    print("正在获取数据，请稍候…")

    # ── AHR999
    print("  [1/3] 拉取 BTC 200日价格历史（CoinGecko）…")
    prices = get_btc_price_history(200)
    ahr999, ahr_details = calculate_ahr999(prices)
    ahr_s = ahr999_to_signal(ahr999)

    # ── FGI
    print("  [2/3] 获取恐惧贪婪指数（alternative.me）…")
    fgi, fgi_label = get_fear_greed_index()
    fgi_s = fgi_to_signal(fgi)

    # ── Macro
    print("  [3/3] 拉取宏观数据（FRED）…")
    macro_s, macro_details = get_macro_signal()

    # ── 合成
    comp = composite_signal(ahr_s, fgi_s, macro_s)
    multiplier = signal_to_multiplier(comp)
    skip = should_skip(ahr999, fgi)

    # ── 输出报告
    print_report(
        ahr999, ahr_details,
        fgi, fgi_label,
        macro_s, macro_details,
        ahr_s, fgi_s, macro_s,
        comp, multiplier, skip
    )

if __name__ == "__main__":
    main()