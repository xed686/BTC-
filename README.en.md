# BTC DCA Strategy (btc-dca-strategy)

A BTC decision tool that **dynamically adjusts your weekly investment amount** based on market temperature: it blends
three signals — the AHR999 hoarding index, the Fear & Greed Index, and macro liquidity — into a single 0–1 score, then
maps that score to a **0.5x – 3.0x** investment multiplier.

**It only outputs a judgment and a suggested amount. It places no orders and never touches your funds.**

Strategy originally by [@ohxiyu](https://x.com/ohxiyu/status/2031622476187550076?s=20); this repository is a structured
write-up plus implementation.
Full strategy rationale: [`docs/策略说明.md`](./docs/策略说明.md) (Chinese) ｜ [中文 README](./README.md)

---

## What problem it solves

The hard part of dollar-cost averaging is not *what* to buy, but *how much to buy this week*.

With a fixed amount, you invest the same money when the market is cheapest and when it is most expensive. This tool does
one simple thing: **buy more when it is cheap, less when it is expensive, and nothing when it is double-overheated.**

```
Composite signal -> multiplier -> this week's amount
        1.0       ->    3.0x    ->  $300 (base $100/week)
        0.5       ->    1.75x   ->  $175
        0.0       ->    0.5x    ->   $50
```

The multiplier never drops below 0.5x: **never fully out of the market**.

---

## The three signals

| Signal | Weight | Data source | Needs a key |
| --- | --- | --- | --- |
| **AHR999 hoarding index** | 40% | CoinGecko | No |
| **Fear & Greed Index (FGI)** | 35% | alternative.me (auto-falls back to CoinStats) | No |
| **Macro liquidity** | 25% | FRED (Federal Reserve Economic Data) | Yes (free signup) |

```
composite = AHR999*0.40 + FGI*0.35 + macro*0.25
```

Safety valve: when `AHR999 > 1.2` **and** `FGI > 75`, skip the week entirely.

---

## Quick start

### 1. Install dependencies

```bash
pip install requests
```

Python 3.9+ (the code uses `list[float]` annotations).

### 2. Configure your FRED API key (optional)

The macro signal needs a FRED key — free from https://fred.stlouisfed.org/docs/api/api_key.html

Put it in the config block at the top of `BTC定投建议.py`:

```python
FRED_API_KEY = "your-key-here"
```

Everything still runs without it; AHR999 and FGI keep working (75% of the total weight).

### 3. Run

```bash
python BTC定投建议.py
```

### 4. Change the base amount

Edit this line in the config block:

```python
BASE_INVESTMENT = 100    # base amount in USD per week
```

---

## Sample output

```
=======================================================
  📊 BTC Smart DCA Decision Report  2026-10-28 19:20
=======================================================

[1] AHR999 Hoarding Index
  Current BTC price     : $68,420.00
  200d geo mean (C200)  : $61,180.55
  Coin age              : 6490 days
  Growth valuation (V)  : $42,913.77
  AHR999 value          : 1.7842  🔴 High, be cautious
  AHR999 signal         : 0.0

[2] Fear & Greed Index (FGI)
  FGI     :  72/100  [██████████████░░░░░░]  Greed
  FGI signal : 0.2

[3] Macro signal
  Fed funds rate        : ↓ favorable (4.33 -> 3.87) +0.33
  Broad dollar index    : ↑ unfavorable (118.2 -> 121.4) +0
  M2 money supply       : ↑ favorable (21400 -> 21850) +0.33
  Macro composite : 0.66
-------------------------------------------------------
  Composite signal = 0.0*0.40 + 0.2*0.35 + 0.66*0.25
                   = 0.235
  Multiplier       = 1.09x
  Suggested amount = $108.75 (base $100 x 1.09x)
-------------------------------------------------------
  ⏸  [Hold] Composite 0.235 < 0.5, do not add this week
=======================================================
```

> Format illustration only — all numbers above are fictional.

---

## Project structure

```
btc-dca-strategy/
├── BTC定投建议.py          # Main script: fetch -> compute signals -> print report
├── docs/
│   └── 策略说明.md         # Strategy rationale (formulas, thresholds, weights) — Chinese
├── README.md               # Chinese README
└── README.en.md            # This file
```

---

## Notes

- **Network access required**: the script calls three external APIs (CoinGecko, alternative.me, FRED).
- **A quirk with the FRED key**: the default placeholder value of `FRED_API_KEY` does not match the string the code
  checks for "not configured", so leaving it empty triggers a real request that errors out instead of gracefully falling
  back to the neutral 0.5. If you skip the macro leg, just make `get_macro_signal()` return `(0.5, {...})`.
- **Different update cadences**: prices refresh daily while macro indicators are mostly monthly. Weekly runs are plenty.

---

## Disclaimer

⚠️ This repository is for learning and reproducing a strategy idea. It is **not investment advice**. Crypto markets are
extremely volatile, and these thresholds are empirical fits to historical ranges — past usefulness does not guarantee
future results. Use at your own risk.

---

## Credits

Strategy idea from [@ohxiyu](https://x.com/ohxiyu/status/2031622476187550076?s=20) on X. This repository restructures it
and documents the implementation details.

## License

MIT
