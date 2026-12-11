"""Live end-to-end smoke test against the running server (real API data).

Usage:  python3 app.py &  then  python3 tests/test_api.py [BASE_URL]
Checks SOL ($100K, 2%) and BONK ($10K, 2%): fields present, math sane
(proceeds < size, deepest-pool slippage >= all-pools slippage), decision
log recorded. Exits non-zero on any failure.
"""
import json
import sys
import urllib.parse
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8001"
CASES = [("SOL", 100_000, 2), ("BONK", 10_000, 2)]


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=90) as r:
        return json.loads(r.read().decode())


def main():
    print("health:", get("/api/health"))
    failed = 0
    for q, size, budget in CASES:
        print("=" * 70)
        print(f"CASE {q} size=${size:,} budget={budget}%")
        try:
            d = get("/api/plan?" + urllib.parse.urlencode(
                {"q": q, "size": size, "budget": budget}))
        except Exception as e:  # noqa: BLE001
            print("  REQUEST FAILED:", e)
            failed += 1
            continue
        if "error" in d:
            print("  API ERROR:", d["error"])
            failed += 1
            continue
        t, l, you = d["token"], d["liquidity"], d["your_position"]
        print(f"  {t['symbol']} {t['name']} price=${t['price_usd']} mcap=${t['market_cap_usd']:,.0f}")
        print(f"  pools={l['pool_count']} total_reserve=${l['total_reserve_usd']:,.0f} "
              f"deepest=${l['deepest_pool_reserve_usd']:,.0f} top_share={l['top_pool_share_pct']:.1f}%")
        for r in d["exit_table"] + [you]:
            dp, ap = r["deepest_pool"], r["all_pools"]
            print(f"  exit ${r['size_usd']:>9,.0f}: deepest proceeds ${dp['proceeds_usd']:,.0f} "
                  f"slip {dp['slippage_pct']:.3f}% | all-pools ${ap['proceeds_usd']:,.0f} "
                  f"slip {ap['slippage_pct']:.3f}%")
            assert dp["proceeds_usd"] < r["size_usd"]
            assert dp["slippage_pct"] >= ap["slippage_pct"] - 1e-9
        for m in d["max_safe"]:
            print(f"  max size @<={m['budget_pct']}%: deepest ${m['deepest_pool']['max_size_usd']:,.0f} "
                  f"| all-pools ${m['all_pools']['max_size_usd']:,.0f}")
        print("  verdict:", d["verdict"])
        for f in d["flags"]:
            print(f"  flag[{f['severity']}] {f['title']}")
        assert d["verdict"] and d["flags"] and d["sources"] and d["log_id"]
    log = get("/api/log")
    print("=" * 70)
    print(f"decision log entries: {len(log['entries'])}")
    assert len(log["entries"]) >= len(CASES)
    print("FAILED:", failed)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
