# SlipGuard — Superteam Earn submission values (ready to paste)

Track: **Trading & Financial Markets**
Listing: https://superteam.fun/earn/listing/long-tail-trading-and-financial-markets-with-coingecko-data/
Deadline: **16 Dec 2026, 07:59 WITA**

> Before submitting: create the **public GitHub repo** from this folder and paste its URL
> in the form; upload `demo/demo-video.mp4` (≤3 min) wherever the form asks for a demo
> video (or upload to YouTube unlisted and paste the link). Do not commit `.env`
> (it is gitignored) or `decision_log.jsonl`.

## Project name

SlipGuard — Solana DEX Exit & Position Planner

## One-line pitch

Before you enter, know what it costs to leave: SlipGuard uses live CoinGecko market data
and Solana DEX pool reserve to estimate exit proceeds and slippage at $1K/$10K/$100K,
compute the maximum safe position size for your slippage budget, and flag the liquidity
risks behind the numbers.

## Longer description

Most traders size a position by conviction and discover the exit cost later. On Solana
DEXes there is no order book — only AMM pool reserve — so a position that looks small
against market cap can be huge against the liquidity that has to absorb the sell.

SlipGuard answers the exit question before entry. Enter a ticker or Solana mint, a
position size in USD, and a slippage budget. It fetches live price/market-cap/volume from
the CoinGecko API and reserve from up to 60 Solana DEX pools (CoinGecko onchain data),
then shows:

- Estimated exit proceeds, slippage, price impact and dollar cost at $1K / $10K / $100K
  and at your own size — two ways: through the deepest single pool (conservative) and
  split across all pools (optimistic bound), so the real router result is bracketed.
- Maximum safe position size for 1% / 2% / 5% slippage budgets (and your own), in USD
  and tokens — size the entry by the exit you can afford.
- Risk flags with the evidence number attached: thin liquidity, single-pool
  concentration, reserve as a share of market cap, budget breaches, young pools,
  pool-vs-market price divergence, volume dwarfing reserve.
- A decision log: every check saved locally with timestamp, inputs, data sources and
  verdict, exportable as JSON/CSV for later audit.

Every number is live data or a clearly labelled estimate: the constant-product AMM model
(x·y=k, 50/50 reserves), its formulas, and its limits (concentrated liquidity, fees, MEV
not modelled) are printed in the UI and README. Nothing is fabricated. Read-only — no
wallet, no signing, no trades.

Runs locally with zero setup: stdlib Python only, `./run.sh`, open
http://localhost:8001. Works without an API key; an optional CoinGecko key in a local
`.env` switches pool fetching to the CoinGecko onchain pools endpoint.

## How CoinGecko API is used (paste)

CoinGecko data is the core of SlipGuard. /search resolves a ticker to a coin id;
/coins/{id} platforms maps it to its Solana mint; /coins/markets provides live price,
market cap, FDV, 24h volume and 24h/7d change; /simple/token_price/solana covers
mint-only tokens; /onchain/networks/solana/tokens/{address} identifies tokens by mint.
Pool reserve — the input to every exit calculation — comes from CoinGecko onchain data:
the /onchain/.../pools endpoint when an API key is configured, otherwise the
GeckoTerminal public API (CoinGecko's onchain dataset, key-free; the CoinGecko pools
endpoint returns 401 without a key). The UI and decision log name the exact source used
for each check. Keys are read from a local .env only, never printed or committed.

## How Solana is used (paste)

Tokens are identified by Solana mint address, and liquidity is measured where Solana
trading actually happens: DEX pools (Raydium, Orca, Meteora, PumpSwap, …). SlipGuard
fetches up to 60 pools per token — reserve, 24h volume, pool age, share of total
reserve — because fragmented liquidity is exactly the risk being measured. Since Solana
DEXes are AMMs rather than order books, exit cost is modelled with constant-product
reserve math, bracketed between a deepest-pool-only route and a split-across-all-pools
route. Read-only public data: no wallet connection, no private keys, no signing, no
trades.

## X handle

@jeonjoeeeee

## Anything else / notes for judges (paste)

Runs locally from the README in under a minute: ./run.sh (stdlib Python 3.10+, no pip
install, no build step, no API key required), then http://localhost:8001. There is no
public deployment by design — the decision log is a local audit file
(decision_log.jsonl, gitignored). Try BONK at $10K/2% for a thin exit and SOL at
$100K/2% for a deep one. Offline math tests: python3 tests/test_math.py. Live smoke
test: python3 tests/test_api.py. Estimates use a stated constant-product model;
assumptions and limits are printed in the UI. Not financial advice.
