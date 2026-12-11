"""SlipGuard — Solana DEX Exit & Position Planner (web server).

Stdlib only (Python 3.10+). No pip installs needed:
    python3 app.py            # or ./run.sh
then open http://localhost:8001

Optional .env (copy .env.example -> .env): COINGECKO_API_KEY=...
The app works without a key (CoinGecko Demo API + GeckoTerminal public API).

Every plan check is appended to decision_log.jsonl (local only, gitignored)
so a trader can audit what they checked, with which inputs, from which
data sources, and what the verdict was. Exportable as JSON or CSV.
"""

import csv
import io
import json
import os
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import slipguard

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
LOG_PATH = os.path.join(BASE_DIR, "decision_log.jsonl")

_env_path = os.path.join(BASE_DIR, ".env")
if os.path.exists(_env_path):
    for line in open(_env_path):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))

_PLAN_CACHE = {}
_PLAN_TTL = 120
_LOCK = threading.Lock()


def _log_entry(result):
    """Append one auditable decision-log row; return its id (timestamp)."""
    u = result["your_position"]
    entry = {
        "id": result["generated_at"],
        "timestamp_utc": result["generated_at"],
        "query": result["inputs"]["query"],
        "symbol": result["token"]["symbol"],
        "mint": result["token"]["mint"],
        "size_usd": result["inputs"]["size_usd"],
        "budget_pct": result["inputs"]["budget_pct"],
        "price_usd": result["token"]["price_usd"],
        "total_reserve_usd": result["liquidity"]["total_reserve_usd"],
        "deepest_pool_reserve_usd": result["liquidity"]["deepest_pool_reserve_usd"],
        "pool_count": result["liquidity"]["pool_count"],
        "est_proceeds_deepest_usd": u["deepest_pool"]["proceeds_usd"],
        "est_slippage_deepest_pct": u["deepest_pool"]["slippage_pct"],
        "est_proceeds_all_pools_usd": u["all_pools"]["proceeds_usd"],
        "est_slippage_all_pools_pct": u["all_pools"]["slippage_pct"],
        "verdict_level": result["verdict_level"],
        "verdict": result["verdict"],
        "flags": [f"{f['severity']}: {f['title']}" for f in result["flags"]],
        "sources": result["sources"],
    }
    with _LOCK:
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
    return entry


def _read_log():
    if not os.path.exists(LOG_PATH):
        return []
    rows = []
    with open(LOG_PATH, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return rows


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=STATIC_DIR, **kw)

    def log_message(self, *a):
        pass

    def _send(self, body, content_type, status=200, filename=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, status=200):
        self._send(json.dumps(obj), "application/json", status)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)

        if parsed.path == "/api/health":
            return self._json({"ok": True, "app": "SlipGuard",
                               "key_configured": bool(os.environ.get("COINGECKO_API_KEY"))})

        if parsed.path == "/api/plan":
            q = qs.get("q", [""])[0].strip()
            try:
                size = float(qs.get("size", ["10000"])[0])
                budget = float(qs.get("budget", ["2"])[0])
            except ValueError:
                return self._json({"error": "size and budget must be numbers."}, 400)
            if not q:
                return self._json({"error": "Missing ?q= — enter a ticker or Solana mint."}, 400)
            key = (q.lower(), size, budget)
            with _LOCK:
                hit = _PLAN_CACHE.get(key)
            if hit and time.time() - hit[0] < _PLAN_TTL:
                result = hit[1]
            else:
                try:
                    result = slipguard.plan(q, size, budget)
                except ValueError as e:
                    return self._json({"error": str(e)}, 404)
                except Exception as e:  # noqa: BLE001 - surface, never crash
                    return self._json({"error": f"Plan failed: {e}"}, 500)
                with _LOCK:
                    _PLAN_CACHE[key] = (time.time(), result)
            entry = _log_entry(result)
            return self._json({**result, "log_id": entry["id"]})

        if parsed.path == "/api/log":
            return self._json({"entries": list(reversed(_read_log()))})

        if parsed.path == "/api/log/export":
            fmt = qs.get("format", ["json"])[0].lower()
            rows = _read_log()
            if fmt == "csv":
                buf = io.StringIO()
                fields = ["timestamp_utc", "query", "symbol", "mint", "size_usd",
                          "budget_pct", "price_usd", "total_reserve_usd",
                          "deepest_pool_reserve_usd", "pool_count",
                          "est_proceeds_deepest_usd", "est_slippage_deepest_pct",
                          "est_proceeds_all_pools_usd", "est_slippage_all_pools_pct",
                          "verdict_level", "verdict"]
                w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
                w.writeheader()
                w.writerows(rows)
                return self._send(buf.getvalue(), "text/csv", filename="slipguard-decision-log.csv")
            return self._send(json.dumps(rows, indent=2), "application/json",
                              filename="slipguard-decision-log.json")

        if parsed.path in ("/", "/index.html"):
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/log/clear":
            with _LOCK:
                if os.path.exists(LOG_PATH):
                    os.remove(LOG_PATH)
            return self._json({"ok": True, "cleared_at": datetime.now(timezone.utc).isoformat()})
        return self._json({"error": "Not found"}, 404)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8001"))
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"SlipGuard running at http://localhost:{port}")
    print("CoinGecko API key:", "configured" if os.environ.get("COINGECKO_API_KEY")
          else "none (public Demo API + GeckoTerminal mode)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
