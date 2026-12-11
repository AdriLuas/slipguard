# SlipGuard — Solana DEX Exit & Position Planner

**Long Tail Hackathon (CoinGecko API × Superteam Solana) — Trading & Financial Markets track**

Before you enter, know what it costs to leave.

Most traders size a position by conviction and discover the exit cost later — on Solana
DEXes there is no order book, only AMM pool reserve, so a position that looks small against
market cap can be huge against the liquidity that actually has to absorb your sell.
SlipGuard answers the exit question *before* entry, from live data:

1. **Exit cost at size** — estimated proceeds, slippage, price impact and dollar cost of
   exiting **$1K / $10K / $100K** (plus your own position size), shown two ways:
   through the **deepest single pool** (conservative) and **split across all pools**
   (optimistic bound). A real router lands between the two.
2. **Maximum safe position size** — the largest position whose modelled exit slippage
   stays inside a **1% / 2% / 5%** budget (or your own), in USD and in tokens.
3. **Risk flags with evidence** — thin liquidity, single-pool concentration, reserve as a
   share of market cap, budget breaches, young pools, pool-vs-market price divergence,
   volume that dwarfs reserve. Every flag shows the number behind it.
4. **Decision log** — every check is saved locally with timestamp, inputs, data sources
   and verdict, viewable in the UI and exportable as JSON/CSV, so a sizing decision can
   be audited later against the liquidity that existed at the time.

> **Numbers right, risk visible.** Every figure is live data or a clearly labelled
> estimate with its assumptions printed next to it. Nothing is fabricated.
> Not financial advice, not a quote.

## Run it (judges: start here)

Stdlib Python only (Python 3.10+) — **no `pip install`, no build step, no API key needed**.

```bash
cp .env.example .env   # optional; add COINGECKO_API_KEY if you have one
./run.sh               # or: python3 app.py
# open http://localhost:8001
```

Try `BONK` with a $10,000 position and a 2% budget (a thin exit), then `SOL` with
$100,000 (a deep one). Or paste any Solana mint address.

Tests:

```bash
python3 tests/test_math.py   # offline unit tests of the slippage/size math
python3 tests/test_api.py    # live smoke test (server must be running)
```

## How CoinGecko API is used

CoinGecko data is the core of the product — resolution, price, valuation and pool reserve:

| Endpoint | Used for |
|---|---|
| `GET /search?query=` | Ticker → CoinGecko coin id |
| `GET /coins/{id}` (platforms) | Ticker → Solana mint address |
| `GET /coins/markets` | Live price, market cap, FDV, 24h volume, 24h/7d change |
| `GET /simple/token_price/solana` | Price/mcap/volume for mint-only tokens with no coin id |
| `GET /onchain/networks/solana/tokens/{address}` | Onchain token identity, FDV/mcap for mint lookups |
| `GET /onchain/networks/solana/tokens/{address}/pools` | Pool reserve (used first when `COINGECKO_API_KEY` is set) |

**Honest note:** CoinGecko's onchain *pools* endpoint requires an API key and returns
HTTP 401 without one. So without a key, pool data comes from the **GeckoTerminal public
API** (`api.geckoterminal.com/api/v2/networks/solana/tokens/{address}/pools`, paginated
up to 60 pools) — CoinGecko's own onchain dataset, exposed key-free. The UI and the
decision log name the exact source used for every check. With a key in `.env`
(`x-cg-demo-api-key` header), the CoinGecko onchain pools endpoint is tried first.
The key is read from a local `.env` only and is never printed, logged or committed
(`.env` is gitignored; `.env.example` holds a placeholder).

## How Solana is used

- Tokens are identified by **Solana mint address** (entered directly, or resolved from a
  ticker via CoinGecko platforms; SOL maps to wrapped SOL, the mint pools actually use).
- Liquidity is measured where Solana trading really happens: **DEX pools** (Raydium, Orca,
  Meteora, PumpSwap, …) — reserve in USD, 24h volume, pool age, and each pool's share of
  total reserve. Fragmented liquidity across many small pools is exactly the risk this
  tool surfaces, so it fetches up to 60 pools rather than trusting the top one.
- **Solana DEXes are AMMs, not order books**, so exit cost is modelled with AMM reserve
  math (below) instead of order-book depth.
- Read-only public data only: **no wallet connection, no private keys, no signing, no
  trades**. SlipGuard plans the exit; execution stays in the trader's own router.

## Estimate model & assumptions (also printed in the UI)

Constant-product AMM approximation (`x·y=k`), reserves assumed split 50/50 by value, so
the quote side is `Y = reserve_usd / 2`. Selling tokens worth `S` USD at spot yields
exactly, under that model:

```
proceeds  P = S · Y / (Y + S)
slippage    = S / (Y + S)                      (vs spot value)
price impact (post-trade spot) = 1 − 1/(1 + S/Y)²
max size for slippage budget b:  S_max = b · Y / (1 − b)
```

- *Deepest-pool* scenario: whole exit through the largest pool (conservative).
- *All-pools* scenario: exit split across all fetched pools in proportion to reserve
  (optimistic bound). Real router execution lands between the two.
- Concentrated-liquidity pools (Orca Whirlpools, Raydium CLMM, Meteora DLMM) can be
  deeper or thinner near spot than this approximation.
- Pool fees, MEV/sandwich risk and price movement during the exit are **not** included.

## Live test results

Real output from `python3 tests/test_api.py` on 11 Dec 2026 (~18:00 WITA), no API key.
Numbers move with the market — re-run to see current values.

| Check | Live inputs | Estimated exit | Max safe size (≤2%) | Verdict |
|---|---|---|---|---|
| **BONK, $10K, 2% budget** | Price $0.000001840, mcap $162,205,006; 60 pools, total reserve $789,844 (0.49% of mcap), deepest pool $188,393 (Bonk/USDC, Meteora) | $10K → **$9,040** proceeds, **9.60%** slippage (deepest) / $9,753, 2.47% (split). $100K → $48,506, 51.49% / $79,795, 20.21% | $1,922 deepest / $8,060 split | **Exceeds budget** — high flags: reserve tiny vs mcap; size exceeds budget |
| **SOL, $100K, 2% budget** | Price $57.28, mcap $34,030,166,640; 60 pools, total reserve $5,888,454,451, deepest pool $1,822,540,427 (31.0% share) | $100K → **$99,989** proceeds, **0.011%** slippage (deepest) / $99,997, 0.003% (split) | $18,597,351 deepest / $60,086,270 split | **Within budget** — but flagged: deepest pool (MONERO/SOL, Raydium CLMM) is 5 days old and its reserve looks inactive (24h volume ≈0.14% of reserve, 7 unique traders), so verify depth in a router |

That contrast is the product: BONK's $162M market cap hides under $0.8M of exit
liquidity, while SOL exits are nearly free at $100K — and even there, the deepest
"reserve" deserves suspicion.

## Screenshots

![Landing](demo/01-landing.png)
![BONK exit plan — thin liquidity](demo/02-bonk-exit-plan.png)
![SOL exit plan — deep liquidity](demo/03-sol-exit-plan.png)

Demo video (≤3 min, silent with captions): `demo/demo-video.mp4`
(regenerate with `python3 demo/screenshot.py` then `python3 demo/make_video.py`;
those two scripts need Playwright/Pillow/ffmpeg — the app itself needs none of them).

## Project structure

```
.
├── app.py               # web server + decision log (stdlib only, port 8001)
├── slipguard.py          # exit-cost / max-size math, risk flags, plan assembly
├── coingecko.py         # data layer: CoinGecko API + GeckoTerminal fallback
├── static/              # UI: index.html, app.js, style.css (no build step)
├── tests/test_math.py   # offline unit tests (hand-computed cases)
├── tests/test_api.py    # live smoke test against the running server
├── demo/                # screenshots, demo-video.mp4, screenshot/video scripts
├── .env.example         # placeholder only — never commit a real .env
├── .gitignore           # ignores .env and decision_log.jsonl
└── run.sh
```

## Submission notes

- Track: **Trading & Financial Markets** — https://superteam.fun/earn/listing/long-tail-trading-and-financial-markets-with-coingecko-data/
- Runs locally from this README; there is no public deployment (by design — the decision
  log is a local audit file).
- Deadline: **16 Dec 2026, 07:59 WITA**.
