"""Data layer for SlipGuard: CoinGecko API (primary) + GeckoTerminal (fallback).

Read-only public data. No key is required to run:
- CoinGecko Demo API works without a key for /search, /coins/{id},
  /coins/markets, /simple/token_price/solana and (intermittently)
  /onchain/networks/solana/tokens/{address}.
- CoinGecko onchain *pools*/*search* endpoints require a key and return
  HTTP 401 without one, so pool data comes from the GeckoTerminal public
  API (api.geckoterminal.com) -- the same CoinGecko onchain dataset,
  exposed without a key.
- If COINGECKO_API_KEY is set in a local .env, it is sent as
  x-cg-demo-api-key and the CoinGecko onchain pools endpoint is tried first.

Never invents data: functions return None / [] on failure and callers must
surface the gap explicitly.
"""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

CG_BASE = "https://api.coingecko.com/api/v3"
GT_BASE = "https://api.geckoterminal.com/api/v2"
UA = "slipguard/1.0 (Long Tail hackathon; read-only)"

_CACHE = {}
_CACHE_TTL = 120  # seconds


def _get_json(url, headers=None, timeout=20):
    """GET + parse JSON. Returns None on any failure (never raises)."""
    req = urllib.request.Request(url, headers=headers or {"User-Agent": UA})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            return None
        except Exception:
            return None
    return None


def _cached(key, fn):
    now = time.time()
    if key in _CACHE and now - _CACHE[key][0] < _CACHE_TTL:
        return _CACHE[key][1]
    val = fn()
    # Never cache a failure (None / empty / (None, ...) tuples): a transient
    # CoinGecko 429 must not poison lookups for the whole TTL.
    failed = val is None or val == [] or (isinstance(val, tuple) and not val[0])
    if not failed:
        _CACHE[key] = (now, val)
    return val


def _api_key():
    return os.environ.get("COINGECKO_API_KEY", "").strip()


def _cg_headers():
    h = {"User-Agent": UA}
    key = _api_key()
    if key:
        h["x-cg-demo-api-key"] = key
    return h


def cg(path, params=None):
    url = CG_BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    return _get_json(url, headers=_cg_headers())


def gt(path, params=None):
    url = GT_BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    return _get_json(url, headers={"User-Agent": UA})


def looks_like_mint(q):
    q = (q or "").strip()
    return 32 <= len(q) <= 44 and all(c.isalnum() for c in q)


def onchain_token(mint):
    """CoinGecko onchain token info; falls back to GeckoTerminal (same
    CoinGecko onchain dataset) when the CoinGecko endpoint 401s."""
    def fetch():
        res = cg(f"/onchain/networks/solana/tokens/{mint}")
        if res and isinstance(res.get("data"), dict):
            return res, "CoinGecko /onchain/networks/solana/tokens"
        res = gt(f"/networks/solana/tokens/{mint}")
        if res and isinstance(res.get("data"), dict):
            return res, "GeckoTerminal /networks/solana/tokens (CoinGecko onchain dataset)"
        return None, None
    return _cached(f"onchain_token:{mint}", fetch)


def resolve(q):
    """Ticker or Solana mint -> {mint, symbol, name, coin_id, source}.

    Raises ValueError with a human message when it cannot be resolved.
    """
    q = (q or "").strip()
    if not q:
        raise ValueError("Enter a ticker (e.g. SOL, BONK, JUP) or a Solana mint address.")

    if looks_like_mint(q):
        info, src = onchain_token(q)
        if not info:
            raise ValueError(f"Mint {q} was not found in CoinGecko onchain data.")
        attr = info["data"]["attributes"]
        return {
            "mint": q,
            "symbol": (attr.get("symbol") or "?").upper(),
            "name": attr.get("name") or "?",
            "coin_id": attr.get("coingecko_coin_id"),
            "source": src,
            "onchain": attr,
        }

    res = _cached(f"search:{q.lower()}", lambda: cg("/search", {"query": q}))
    if res is None:
        raise ValueError(
            "CoinGecko search is unavailable right now (likely the free-tier "
            "rate limit). Wait a minute and retry, or paste the Solana mint address.")
    coins = res.get("coins") or []
    if not coins:
        raise ValueError(f"Ticker '{q}' was not found on CoinGecko.")
    pick = next((c for c in coins if c.get("symbol", "").lower() == q.lower()), coins[0])
    coin_id = pick["id"]

    detail = _cached(f"coin:{coin_id}", lambda: cg(f"/coins/{coin_id}", {
        "localization": "false", "tickers": "false", "market_data": "false",
        "community_data": "false", "developer_data": "false",
    }))
    mint = (detail or {}).get("platforms", {}).get("solana")
    if not mint and coin_id in ("solana", "wrapped-solana"):
        # SOL is the native asset; wrapped SOL is the mint pools actually use.
        mint = "So11111111111111111111111111111111111111112"
    if not mint:
        raise ValueError(
            f"'{pick.get('symbol', q)}' ({pick.get('name', coin_id)}) has no "
            "Solana mint address on CoinGecko, so there are no Solana pools to plan an exit from."
        )
    return {
        "mint": mint,
        "symbol": (pick.get("symbol") or "?").upper(),
        "name": pick.get("name") or coin_id,
        "coin_id": coin_id,
        "source": "CoinGecko /search + /coins/{id} platforms",
        "onchain": None,
    }


def market(coin_id):
    """CoinGecko /coins/markets: price, mcap, FDV, 24h volume, changes."""
    if not coin_id:
        return None
    res = _cached(f"market:{coin_id}", lambda: cg("/coins/markets", {
        "vs_currency": "usd", "ids": coin_id,
        "price_change_percentage": "24h,7d",
    }))
    return res[0] if isinstance(res, list) and res else None


def token_price_solana(mint):
    """Fallback price/mcap/vol for tokens without a CoinGecko coin id."""
    res = _cached(f"tp:{mint}", lambda: cg("/simple/token_price/solana", {
        "contract_addresses": mint, "vs_currencies": "usd",
        "include_24hr_change": "true", "include_24hr_vol": "true",
        "include_market_cap": "true",
    }))
    return (res or {}).get(mint)


def pools(mint, max_pages=3):
    """Top Solana DEX pools for a mint, sorted by reserve desc.

    Paginates GeckoTerminal (20/page, up to 60 pools) so fragmented
    liquidity is not understated. Tries CoinGecko onchain pools first
    when an API key is configured. Returns (pool_list, source_label).
    """
    def fetch():
        if _api_key():
            res = cg(f"/onchain/networks/solana/tokens/{mint}/pools")
            if res and isinstance(res.get("data"), list) and res["data"]:
                return res["data"], "CoinGecko /onchain/networks/solana/tokens/{mint}/pools"
        # Fetch pages concurrently: free-tier latency is high, and pool
        # pages are independent. Stop at the first short/empty page.
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=max_pages) as ex:
            pages = list(ex.map(
                lambda page: (gt(f"/networks/solana/tokens/{mint}/pools",
                                 {"page": page}) or {}).get("data") or [],
                range(1, max_pages + 1)))
        all_pools = []
        for data in pages:
            all_pools.extend(data)
            if len(data) < 20:
                break
        return all_pools, "GeckoTerminal /networks/solana/tokens/{mint}/pools (CoinGecko onchain dataset)"

    raw, source = _cached(f"pools:{mint}", fetch)
    out = []
    for p in raw or []:
        a = p.get("attributes", {})
        rel = p.get("relationships", {})
        # Is our token the pool's base or quote side? token_price_usd is
        # always OUR token's price; base_token_price_usd is the OTHER
        # token's when we are the quote side (e.g. MONERO/SOL pools).
        # fdv/mcap fields describe the base token, so only trust them
        # when our token is the base.
        base_id = (rel.get("base_token", {}).get("data", {}) or {}).get("id", "")
        is_base = base_id.endswith(mint)
        try:
            out.append({
                "address": a.get("address", ""),
                "name": a.get("name", "?"),
                "dex": (rel.get("dex", {}).get("data", {}) or {}).get("id", "?"),
                "is_base": is_base,
                "reserve_usd": float(a.get("reserve_in_usd") or 0),
                "fdv_usd": float(a.get("fdv_usd") or 0) if is_base else 0,
                "mcap_usd": float(a.get("market_cap_usd") or 0) if is_base else 0,
                "price_usd": float(a.get("token_price_usd") or 0),
                "price_change_24h": (a.get("price_change_percentage") or {}).get("h24"),
                "volume_24h_usd": float((a.get("volume_usd") or {}).get("h24") or 0),
                "txns_24h": (a.get("transactions") or {}).get("h24") or {},
                "created_at": a.get("pool_created_at", ""),
            })
        except (TypeError, ValueError):
            continue
    out.sort(key=lambda x: x["reserve_usd"], reverse=True)
    return out, source
