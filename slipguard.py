"""SlipGuard core: exit-cost / position-size math + risk flags.

Model (stated in the UI and README, never hidden):
Solana DEXes are AMMs, not order books. We approximate a pool as
constant-product (x*y=k) with reserves split 50/50 by value, so the
quote side is Y = reserve_usd / 2. Selling tokens worth S USD at the
pre-trade spot price then yields, exactly under that model:

    proceeds  P = S * Y / (Y + S)
    slippage    = 1 - P/S = S / (Y + S)          (vs spot value)
    post-trade spot-price impact = 1 - 1/(1 + S/Y)^2

Inverting slippage for a budget b gives the max safe size:

    S_max = b * Y / (1 - b)

Two scenarios are always shown side by side:
- "deepest pool only"  : conservative, one route, no splitting.
- "all pools combined" : optimistic bound, assumes the exit is split
  across every pool in proportion to its reserve (same formula with
  Y = total_reserve/2). Real router results land between the two.

Concentrated-liquidity pools (Orca Whirlpools, Raydium CLMM, Meteora
DLMM) can be deeper or thinner near the current price than this
approximation; fees, MEV and price movement during the exit are not
modelled. Every output is labelled an estimate with these assumptions.
"""

from datetime import datetime, timezone

import coingecko

EXIT_SIZES = [1_000, 10_000, 100_000]
BUDGETS_PCT = [1, 2, 5]

ASSUMPTIONS = [
    "Constant-product AMM approximation (x*y=k), reserves assumed split 50/50 by value.",
    "Deepest-pool scenario = whole exit through the single largest pool (conservative).",
    "All-pools scenario = exit split across all fetched pools in proportion to reserve (optimistic bound). Real router execution lands between the two.",
    "Concentrated-liquidity pools (Orca Whirlpools / Raydium CLMM / Meteora DLMM) may be deeper or thinner near spot than this model.",
    "Pool fees, MEV/sandwich risk, and price movement while exiting are NOT included.",
    "Proceeds are valued in USD; the actual quote asset received depends on the pool (e.g. selling into a TOKEN/SOL pool pays SOL, and a further swap to stables costs extra).",
    "Reserve = reserve_in_usd from CoinGecko onchain data (via GeckoTerminal public API without a key).",
]


# ---------------------------------------------------------------- pure math

def exit_quote(size_usd, reserve_usd, spot_price_usd=None):
    """Estimated exit of `size_usd` (spot value) against `reserve_usd`.

    Returns dict or None when there is no usable reserve.
    """
    if size_usd is None or size_usd <= 0 or not reserve_usd or reserve_usd <= 0:
        return None
    y = reserve_usd / 2.0
    proceeds = size_usd * y / (y + size_usd)
    slippage = size_usd / (y + size_usd)
    price_impact = 1.0 - 1.0 / (1.0 + size_usd / y) ** 2
    out = {
        "size_usd": size_usd,
        "proceeds_usd": proceeds,
        "cost_usd": size_usd - proceeds,
        "slippage_pct": slippage * 100,
        "price_impact_pct": price_impact * 100,
        "pct_of_reserve": size_usd / reserve_usd * 100,
    }
    if spot_price_usd:
        out["tokens"] = size_usd / spot_price_usd
        out["effective_price_usd"] = spot_price_usd * (1 - slippage)
    return out


def max_size_for_slippage(budget_pct, reserve_usd, spot_price_usd=None):
    """Largest spot-value exit whose modelled slippage stays <= budget."""
    if budget_pct is None or budget_pct <= 0 or budget_pct >= 100:
        return None
    if not reserve_usd or reserve_usd <= 0:
        return None
    b = budget_pct / 100.0
    y = reserve_usd / 2.0
    size = b * y / (1 - b)
    out = {"budget_pct": budget_pct, "max_size_usd": size,
           "proceeds_at_max_usd": size * (1 - b)}
    if spot_price_usd:
        out["max_tokens"] = size / spot_price_usd
    return out


# ------------------------------------------------------------------- flags

def _flag(sev, title, evidence):
    return {"severity": sev, "title": title, "evidence": evidence}


def risk_flags(token, pools_list, total_reserve, mcap, user_quote_deep,
               budget_pct, pool_price, market_price):
    flags = []
    top = pools_list[0] if pools_list else None

    if total_reserve < 50_000:
        flags.append(_flag("high", "Thin total liquidity",
                           f"All fetched pools hold ${total_reserve:,.0f} reserve combined (< $50k). Even a small exit moves price hard."))
    elif total_reserve < 500_000:
        flags.append(_flag("medium", "Modest total liquidity",
                           f"All fetched pools hold ${total_reserve:,.0f} reserve combined (< $500k). Size exits against the table, not the chart."))
    elif total_reserve >= 5_000_000:
        flags.append(_flag("info", "Deep aggregate liquidity",
                           f"All fetched pools hold ${total_reserve:,.0f} reserve combined."))

    if top and total_reserve > 0:
        share = top["reserve_usd"] / total_reserve * 100
        if share >= 70:
            flags.append(_flag("high", "Single-pool concentration",
                               f"{share:.1f}% of reserve sits in one pool ({top['name']} on {top['dex']}). If that pool is drained or migrated, your exit route disappears."))
        elif share >= 40:
            flags.append(_flag("medium", "Liquidity concentrated in the top pool",
                               f"{share:.1f}% of reserve is in {top['name']} ({top['dex']}); splitting an exit helps only a little."))

    if mcap and total_reserve:
        ratio = total_reserve / mcap * 100
        if ratio < 1:
            flags.append(_flag("high", "Reserve is tiny vs market cap",
                               f"Pool reserve is {ratio:.2f}% of market cap. The quoted market cap is mostly not exitable."))
        elif ratio < 5:
            flags.append(_flag("medium", "Low reserve vs market cap",
                               f"Pool reserve is {ratio:.2f}% of market cap — exits are far more constrained than the headline valuation suggests."))

    if user_quote_deep:
        s = user_quote_deep["slippage_pct"]
        if s > budget_pct:
            flags.append(_flag("high", "Your size exceeds your slippage budget",
                               f"Exiting ${user_quote_deep['size_usd']:,.0f} through the deepest pool costs an estimated {s:.2f}% slippage vs your {budget_pct:g}% budget."))
        elif s > budget_pct * 0.7:
            flags.append(_flag("medium", "Your size is close to your slippage budget",
                               f"Estimated deepest-pool slippage {s:.2f}% vs {budget_pct:g}% budget — little headroom if liquidity thins."))
        if user_quote_deep["pct_of_reserve"] >= 10:
            flags.append(_flag("high", "Your position is a large share of the deepest pool",
                               f"${user_quote_deep['size_usd']:,.0f} is {user_quote_deep['pct_of_reserve']:.1f}% of the deepest pool's entire reserve."))

    if top and top.get("created_at"):
        try:
            created = datetime.fromisoformat(top["created_at"].replace("Z", "+00:00"))
            age_days = (datetime.now(timezone.utc) - created).days
            if age_days < 7:
                flags.append(_flag("medium", "Deepest pool is very young",
                                   f"{top['name']} was created {age_days} day(s) ago ({top['created_at'][:10]}). Young pools can be pulled or migrated."))
        except ValueError:
            pass

    if pool_price and market_price:
        div = abs(pool_price - market_price) / market_price * 100
        if div >= 3:
            flags.append(_flag("medium", "Pool price diverges from CoinGecko market price",
                               f"Deepest-pool price ${pool_price:g} vs CoinGecko ${market_price:g} ({div:.1f}% apart). One of them is stale or the pool is being moved."))

    if top and top["reserve_usd"] >= 10_000_000:
        turnover = top["volume_24h_usd"] / top["reserve_usd"] * 100
        traders = (top.get("txns_24h") or {}).get("unique_traders")
        if turnover < 0.5:
            flags.append(_flag("medium", "Deepest pool reserve looks inactive — treat with suspicion",
                               f"{top['name']} reports ${top['reserve_usd']:,.0f} reserve but only "
                               f"${top['volume_24h_usd']:,.0f} 24h volume ({turnover:.2f}% of reserve"
                               + (f", {traders} unique traders" if traders is not None else "")
                               + "). Concentrated-liquidity reserve can be virtual/spoofable; "
                               "verify depth in a router before relying on this exit."))

    vol24 = sum(p["volume_24h_usd"] for p in pools_list)
    if total_reserve and vol24 > 3 * total_reserve:
        flags.append(_flag("medium", "24h pool volume dwarfs reserve",
                           f"Pool volume ${vol24:,.0f} is {vol24/total_reserve:.1f}x total reserve — churn, not depth. Do not mistake activity for exit liquidity."))

    order = {"high": 0, "medium": 1, "info": 2}
    return sorted(flags, key=lambda f: order[f["severity"]])


# -------------------------------------------------------------------- plan

def plan(query, size_usd, budget_pct):
    """Full exit plan for a ticker/mint. Raises ValueError on bad input."""
    if size_usd is None or size_usd <= 0:
        raise ValueError("Position size must be a positive USD amount.")
    if budget_pct is None or not (0 < budget_pct < 100):
        raise ValueError("Slippage budget must be between 0 and 100 (%).")

    tok = coingecko.resolve(query)
    sources = [tok["source"]]
    # Market data and pool reserve are independent: fetch concurrently.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as ex:
        f_mkt = ex.submit(coingecko.market, tok["coin_id"]) if tok["coin_id"] else None
        f_pools = ex.submit(coingecko.pools, tok["mint"])
        mkt = f_mkt.result() if f_mkt else None
        pools_list, pool_source = f_pools.result()
    if mkt:
        sources.append("CoinGecko /coins/markets")
    sources.append(pool_source)
    if not pools_list:
        raise ValueError(
            f"No Solana DEX pools found for {tok['symbol']} ({tok['mint']}). "
            "Without pool reserve there is no exit to model — that itself is the risk signal.")

    onchain = tok.get("onchain") or {}
    price = None
    price_source = None
    if mkt and mkt.get("current_price"):
        price, price_source = float(mkt["current_price"]), "CoinGecko /coins/markets"
    if price is None:
        tp = coingecko.token_price_solana(tok["mint"])
        if tp and tp.get("usd"):
            price, price_source = float(tp["usd"]), "CoinGecko /simple/token_price/solana"
            sources.append(price_source)
    pool_price = pools_list[0]["price_usd"] or None
    if price is None and pool_price:
        price, price_source = pool_price, "deepest pool base_token_price_usd"

    mcap = None
    if mkt and mkt.get("market_cap"):
        mcap = float(mkt["market_cap"])
    elif any(p["mcap_usd"] for p in pools_list):
        mcap = next(p["mcap_usd"] for p in pools_list if p["mcap_usd"])
    elif onchain.get("market_cap_usd"):
        mcap = float(onchain["market_cap_usd"])

    total_reserve = sum(p["reserve_usd"] for p in pools_list)
    deep_reserve = pools_list[0]["reserve_usd"]

    def both(size):
        return {
            "size_usd": size,
            "deepest_pool": exit_quote(size, deep_reserve, price),
            "all_pools": exit_quote(size, total_reserve, price),
        }

    exit_table = [both(s) for s in EXIT_SIZES]
    user = both(size_usd)
    budgets = sorted(set(BUDGETS_PCT + [budget_pct]))
    max_safe = [{
        "budget_pct": b,
        "deepest_pool": max_size_for_slippage(b, deep_reserve, price),
        "all_pools": max_size_for_slippage(b, total_reserve, price),
    } for b in budgets]

    deep_slip = user["deepest_pool"]["slippage_pct"]
    all_slip = user["all_pools"]["slippage_pct"]
    if deep_slip <= budget_pct:
        verdict = (f"Within budget: exiting ${size_usd:,.0f} of {tok['symbol']} through the deepest "
                   f"pool alone costs an estimated {deep_slip:.2f}% slippage (budget {budget_pct:g}%).")
        verdict_level = "ok"
    elif all_slip <= budget_pct:
        verdict = (f"Only if split: ${size_usd:,.0f} costs an estimated {deep_slip:.2f}% through the "
                   f"deepest pool alone but {all_slip:.2f}% if split across all pools "
                   f"(budget {budget_pct:g}%). Use a router/aggregator or split the exit yourself.")
        verdict_level = "warn"
    else:
        cap = max_size_for_slippage(budget_pct, total_reserve, price)["max_size_usd"]
        verdict = (f"Exceeds budget: ${size_usd:,.0f} costs an estimated {deep_slip:.2f}% (deepest pool) / "
                   f"{all_slip:.2f}% (all pools) vs your {budget_pct:g}% budget. "
                   f"Max size for {budget_pct:g}% is about ${cap:,.0f} even split across every pool.")
        verdict_level = "bad"

    flags = risk_flags(tok, pools_list, total_reserve, mcap,
                       user["deepest_pool"], budget_pct, pool_price,
                       float(mkt["current_price"]) if mkt and mkt.get("current_price") else None)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "inputs": {"query": query, "size_usd": size_usd, "budget_pct": budget_pct},
        "token": {
            "symbol": tok["symbol"], "name": tok["name"], "mint": tok["mint"],
            "coin_id": tok["coin_id"], "price_usd": price, "price_source": price_source,
            "market_cap_usd": mcap,
            "fdv_usd": float(mkt["fully_diluted_valuation"]) if mkt and mkt.get("fully_diluted_valuation") else (next((p["fdv_usd"] for p in pools_list if p["fdv_usd"]), None)),
            "volume_24h_usd": float(mkt["total_volume"]) if mkt and mkt.get("total_volume") else None,
            "change_24h_pct": mkt.get("price_change_percentage_24h_in_currency") if mkt else None,
            "change_7d_pct": mkt.get("price_change_percentage_7d_in_currency") if mkt else None,
        },
        "liquidity": {
            "pool_count": len(pools_list),
            "total_reserve_usd": total_reserve,
            "deepest_pool_reserve_usd": deep_reserve,
            "top_pool_share_pct": deep_reserve / total_reserve * 100 if total_reserve else None,
            "reserve_pct_of_mcap": total_reserve / mcap * 100 if mcap else None,
            "pool_volume_24h_usd": sum(p["volume_24h_usd"] for p in pools_list),
            "top_pools": pools_list[:5],
        },
        "exit_table": exit_table,
        "your_position": user,
        "max_safe": max_safe,
        "verdict": verdict,
        "verdict_level": verdict_level,
        "flags": flags,
        "assumptions": ASSUMPTIONS,
        "sources": sources,
        "disclaimer": "Estimates from live pool reserve under the stated AMM assumptions. Not financial advice; not a quote. Verify in your router before trading.",
    }
