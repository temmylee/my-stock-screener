"""
MASTERSCREEN v11 - app.py 한 파일 실행판 (파이썬 표준 라이브러리만 사용, 설치할 것 없음)

실행:  python3 app.py      →  브라우저에서 http://localhost:8000

- 화면: 아래 PAGE (기존 MASTERSCREEN UI + 켄 피셔 · 종합 판단 · 가상매매일지)
- 종목 데이터(/api/all-stocks, /api/stock, /api/backtest-candles 등): 기존 사이트(UPSTREAM)에서 그대로 가져옴
- 켄 피셔 재무(/api/fisher)와 시장 지수(/api/index): Yahoo Finance에서 직접 조회
"""
import json
import os
import re
import ssl
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlparse
from urllib.request import Request, urlopen

UPSTREAM = os.environ.get("UPSTREAM", "https://solitary-pine-83fcstock-master.rysungsu.workers.dev")
YAHOO = os.environ.get("YAHOO", "https://query1.finance.yahoo.com")
PORT = int(os.environ.get("PORT", "8000"))
HOST = os.environ.get("HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126 Safari/537.36"

try:
    import certifi
    SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CTX = ssl.create_default_context()

_cache = {}
_lock = threading.Lock()


def http(url, data=None, ctype=None, timeout=90):
    headers = {"User-Agent": UA, "Accept": "application/json,text/plain,*/*"}
    if ctype:
        headers["Content-Type"] = ctype
    with urlopen(Request(url, data=data, headers=headers), timeout=timeout, context=SSL_CTX) as r:
        return r.status, r.headers.get("Content-Type", "application/json"), r.read()


def cached(key, seconds, fn):
    with _lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < seconds:
        return hit[1]
    value = fn()
    with _lock:
        _cache[key] = (time.time(), value)
    return value


# ── 켄 피셔용 재무 데이터 ──
FIELDS = ["TotalRevenue", "NetIncome", "DilutedEPS", "ResearchAndDevelopment",
          "TotalDebt", "StockholdersEquity", "FreeCashFlow"]


def timeseries(symbol):
    types = ",".join(p + f for p in ("annual", "trailing", "quarterly") for f in FIELDS)
    url = (f"{YAHOO}/ws/fundamentals-timeseries/v1/finance/timeseries/{quote(symbol)}"
           f"?symbol={quote(symbol)}&type={types}&period1=1420070400&period2={int(time.time())}")
    data = json.loads(http(url, timeout=20)[2])
    out, currency = {}, None
    for item in (data.get("timeseries") or {}).get("result") or []:
        name = item["meta"]["type"][0]
        rows = []
        for x in item.get(name) or []:
            if x and x.get("reportedValue", {}).get("raw") is not None:
                rows.append((x["asOfDate"], float(x["reportedValue"]["raw"])))
                if name.endswith("TotalRevenue"):
                    currency = x.get("currencyCode") or currency
        out[name] = sorted(rows)
    return out, currency


def fisher_metrics(out):
    def series(name):
        return out.get(name) or []

    def latest(field, kinds):
        rows = [series(k + field)[-1] for k in kinds if series(k + field)]
        return max(rows)[1] if rows else None

    rev = dict(series("annualTotalRevenue"))
    ni = dict(series("annualNetIncome"))
    years = sorted(set(rev) & set(ni))[-3:]
    margin = None
    if len(years) == 3 and sum(rev[y] for y in years) > 0:
        margin = sum(ni[y] for y in years) / sum(rev[y] for y in years) * 100

    eps = series("annualDilutedEPS")
    if len(eps) < 3:
        eps = series("annualNetIncome")
    eps = eps[-4:]
    cagr = None
    if len(eps) >= 3:
        (d0, old), (d1, new) = eps[0], eps[-1]
        span = int(d1[:4]) - int(d0[:4])
        if new <= 0:
            cagr = -100.0
        elif old > 0 and span > 0:
            cagr = ((new / old) ** (1 / span) - 1) * 100

    debt = latest("TotalDebt", ("annual", "quarterly"))
    equity = latest("StockholdersEquity", ("annual", "quarterly"))
    debt_eq = None
    if debt is not None and equity is not None:
        debt_eq = debt / equity * 100 if equity > 0 else 999.0
    return {
        "revenueTtm": latest("TotalRevenue", ("annual", "trailing")),
        "netMargin3y": margin,
        "epsCagr": cagr,
        "debtEq": debt_eq,
        "fcf": latest("FreeCashFlow", ("annual", "trailing")),
        "rnd": latest("ResearchAndDevelopment", ("annual", "trailing")),
    }


def fisher(market, ticker, board):
    if not re.fullmatch(r"[A-Za-z0-9.\-]{1,12}", ticker):
        raise ValueError("잘못된 티커")
    if market == "KR":
        symbols = [ticker + ".KS", ticker + ".KQ"]
        if "KOSDAQ" in board:
            symbols.reverse()
    else:
        symbols = [ticker.replace(".", "-")]
    expect = "KRW" if market == "KR" else "USD"
    for symbol in symbols:
        out, currency = timeseries(symbol)
        if out.get("annualTotalRevenue"):
            if currency and currency != expect:
                raise ValueError(f"재무 통화 {currency} (PSR 계산 불가)")
            return dict(fisher_metrics(out), ok=True)
    raise ValueError("재무 데이터 없음")


def index_data(symbol):
    if symbol not in ("^KS11", "^KQ11", "^GSPC"):
        raise ValueError("지원하지 않는 지수")
    url = f"{YAHOO}/v8/finance/chart/{quote(symbol)}?range=2y&interval=1d"
    r = json.loads(http(url, timeout=20)[2])["chart"]["result"][0]
    offset = r["meta"].get("gmtoffset", 0)
    bars = [{"date": time.strftime("%Y-%m-%d", time.gmtime(t + offset)), "close": c}
            for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c]
    up = None
    if len(bars) >= 200:
        up = bars[-1]["close"] > sum(b["close"] for b in bars[-200:]) / 200
    if up is None:
        raise ValueError("지수 데이터 부족")
    return {"ok": True, "up": up, "bars": bars}


class Handler(BaseHTTPRequestHandler):
    def send(self, status, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def proxy(self, data=None):
        try:
            status, ctype, body = http(UPSTREAM + self.path, data, self.headers.get("Content-Type"))
            self.send(status, body, ctype)
        except HTTPError as e:
            msg = f"기존 서버 응답 {e.code}"
            self.send(502, {"ok": False, "error": msg, "dbError": msg})
        except Exception as e:
            msg = f"기존 서버 연결 실패: {e}"
            self.send(502, {"ok": False, "error": msg, "dbError": msg})

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path in ("/", "/index.html"):
            return self.send(200, PAGE.encode(), "text/html; charset=utf-8")
        try:
            if u.path == "/api/fisher":
                key = ("f", q.get("market"), q.get("ticker"))
                return self.send(200, cached(key, 43200, lambda: fisher(q.get("market", "KR"), q.get("ticker", ""), q.get("board", ""))))
            if u.path == "/api/index":
                sym = q.get("symbol", "")
                return self.send(200, cached(("i", sym), 900, lambda: index_data(sym)))
        except Exception as e:
            return self.send(200, {"ok": False, "error": str(e)})
        if u.path.startswith("/api/"):
            return self.proxy()
        self.send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if not self.path.startswith("/api/"):
            return self.send(404, {"ok": False})
        length = int(self.headers.get("Content-Length") or 0)
        if length > 100000:
            return self.send(413, {"ok": False})
        self.proxy(self.rfile.read(length))

    def log_message(self, *args):
        pass


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://localhost:{PORT}"
    print(f"MASTERSCREEN 실행 중 → {url}  (종료: control + C)")
    if HOST == "127.0.0.1" and not os.environ.get("NO_BROWSER"):
        threading.Timer(1.0, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


# ═════════════ 화면 (HTML) ═════════════
PAGE = r'''<!DOCTYPE html>
<html lang="ko" class="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>MASTERSCREEN — 5대 투자 대가 보통주 AI 검증 (v11)</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <style>
    body { background-color: #0B0F19; color: #F1F5F9; font-family: Inter, -apple-system, BlinkMacSystemFont, "Noto Sans KR", sans-serif; }
    .tabular-nums { font-variant-numeric: tabular-nums; }
    ::-webkit-scrollbar { width: 8px; height: 8px; }
    ::-webkit-scrollbar-track { background: #0B0F19; }
    ::-webkit-scrollbar-thumb { background: #1E293B; border-radius: 9999px; }
  </style>
</head>
<body class="min-h-screen bg-[#0B0F19] text-slate-100 antialiased">
  <header class="sticky top-0 z-40 bg-[#0B0F19]/95 backdrop-blur-md border-b border-[#1E293B]">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 py-3 space-y-3">
      <div class="flex items-center justify-between gap-3">
        <button id="brand-home-btn" type="button" class="flex items-center gap-3 text-left group">
          <div class="w-10 h-10 rounded-xl bg-emerald-500/15 border border-emerald-500/40 flex items-center justify-center font-extrabold text-emerald-400">MS</div>
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <span class="text-base sm:text-lg font-extrabold tracking-tight text-white">MASTER<span class="text-emerald-400">SCREEN</span></span>
              <span class="px-2 py-0.5 text-[10px] font-bold rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/35">● KIS 한투 LIVE · v11</span>
            </div>
            <p class="text-[11px] text-slate-400">윌리엄 오닐 · 피터 린치 · 마크 미너비니 · 제시 리버모어 · 켄 피셔 전종목 보통주 AI 검증</p>
          </div>
        </button>
        <div class="flex items-center gap-2 shrink-0">
          <button id="open-backtest-btn" type="button" data-action="open-portfolio-backtest" class="px-3 py-2 rounded-xl text-xs font-bold bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-300 transition-colors">📊 백테스트</button>
          <button id="open-journal-btn" type="button" class="px-3 py-2 rounded-xl text-xs font-bold bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-300 transition-colors">📒 가상매매</button>
          <button id="toggle-guide-btn" type="button" class="hidden sm:inline-flex px-3 py-2 rounded-xl text-xs font-semibold bg-[#131A2A] hover:bg-slate-800 border border-[#1E293B] text-slate-300 transition-colors">⚙ 5대 기준</button>
          <button id="reload-btn" type="button" class="p-2 rounded-xl bg-[#131A2A] hover:bg-slate-800 border border-[#1E293B] text-slate-300 hover:text-emerald-300 transition-colors" title="데이터 새로고침">↻</button>
        </div>
      </div>
      <div id="search-wrapper" class="relative">
        <div class="flex items-center gap-2">
          <div class="relative flex-1">
            <input id="global-search-input" type="text" autocomplete="off" placeholder="전종목 검색 (삼성전자, 한미반도체, 엔비디아, NVDA, 팔란티어)" class="w-full px-4 py-2.5 text-sm rounded-xl bg-[#131A2A] border border-[#1E293B] focus:border-emerald-500 outline-none text-slate-100 placeholder:text-slate-500" />
          </div>
          <button id="search-submit-btn" type="button" class="px-4 py-2.5 rounded-xl text-xs sm:text-sm font-bold bg-emerald-500 hover:bg-emerald-400 text-[#0B0F19] transition-colors shrink-0">정밀진단</button>
        </div>
        <div id="search-dropdown" class="hidden absolute left-0 right-0 mt-1.5 bg-[#131A2A] border border-[#1E293B] rounded-xl shadow-2xl overflow-hidden z-50"></div>
      </div>
    </div>
  </header>
  <main id="main-root" class="max-w-7xl mx-auto px-4 sm:px-6 py-5 space-y-5"></main>
  <div id="backtest-modal-root" style="display:none;" class="hidden fixed inset-0 z-[100] bg-black/75 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5 overflow-y-auto"></div>
  <div id="journal-modal-root" style="display:none;" class="fixed inset-0 z-[90] bg-black/75 backdrop-blur-sm items-start justify-center p-3 sm:p-5 overflow-y-auto"></div>
  <footer class="max-w-7xl mx-auto px-4 sm:px-6 py-6 mt-4 border-t border-[#1E293B]/70 text-[11px] text-slate-500 flex flex-col sm:flex-row justify-between gap-2">
    <span>MASTERSCREEN v11 · GitHub 검증 DB 최우선 병합 + 실시간 보통주 스캐너</span>
    <span>ETF·ETN·채권·우선주·리츠·스팩은 자동 제외되며, 누락 지표는 가짜 기본값 없이 N/A로 표기됩니다.</span>
  </footer>
  <script>
    (function () {
      var SNAPSHOT_STORAGE_KEY = "masterscreen_crown_snapshots_v10";
      var US_KO_CACHE_KEY = "masterscreen_us_ko_names_v1";
      var usKoCache = {};
      var usKoPending = {};
      try {
        var rawKoCache = localStorage.getItem(US_KO_CACHE_KEY);
        if (rawKoCache) usKoCache = JSON.parse(rawKoCache) || {};
      } catch (e) { usKoCache = {}; }
      var state = {
        market: "KR",
        selectedIndex: "ALL",
        filterMode: "COMBO",
        comboLogic: "AND",
        stageFilter: "ALL",
        comboSelected: { oneil: false, lynch: false, minervini: false, livermore: false, fisher: false },
        usChart: "tv",
        minCrowns: 0,
        includeWarn: false,
        onlyCompleteData: false,
        signalTab: "UP",
        sortKey: "passCount",
        sortDir: "desc",
        visibleLimit: 80,
        selectedStock: null,
        showGuide: false,
        loading: false,
        errorBanner: "",
        stocksByMarket: { KR: [], US: [] },
        metaByMarket: { KR: null, US: null },
        backtest: {
          open: false,
          mode: "PORTFOLIO",
          market: "KR",
          strategyKey: "PIPE3",
          sampleLimit: 20,
          ticker: "",
          name: "",
          selectedMaster: "oneil",
          loading: false,
          progressText: "",
          error: "",
          result: null
        }
      };

      function isNum(v) { return typeof v === "number" && isFinite(v); }
      function esc(v) {
        return String(v == null ? "" : v)
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;");
      }
      function fmtPrice(v, market) {
        if (!isNum(v)) return "N/A";
        if (market === "KR") return Math.round(v).toLocaleString() + "원";
        return "$" + v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      }
      function fmtPct(v, showPlus) {
        if (!isNum(v)) return "N/A";
        return (showPlus && v > 0 ? "+" : "") + v.toFixed(1) + "%";
      }
      function fmtCap(v, market) {
        if (!isNum(v) || v <= 0) return "N/A";
        if (market === "KR") {
          if (v >= 1e12) return (v / 1e12).toFixed(1) + "조";
          return Math.round(v / 1e8).toLocaleString() + "억";
        }
        if (v >= 1e12) return "$" + (v / 1e12).toFixed(2) + "T";
        if (v >= 1e9) return "$" + (v / 1e9).toFixed(1) + "B";
        return "$" + Math.round(v / 1e6).toLocaleString() + "M";
      }

      function applyCachedUsKoNames(stocks) {
        if (!Array.isArray(stocks)) return;
        for (var i = 0; i < stocks.length; i++) {
          var s = stocks[i];
          if (s && s.market === "US" && usKoCache[s.ticker] && !/[가-힣]/.test(s.name || "")) {
            s.name = usKoCache[s.ticker];
          }
        }
      }

      async function resolveVisibleUsKoNames(list) {
        if (!Array.isArray(list) || list.length === 0) return;
        var need = [];
        for (var i = 0; i < list.length; i++) {
          var s = list[i];
          if (!s || s.market !== "US") continue;
          if (/[가-힣]/.test(s.name || "")) continue;
          if (usKoPending[s.ticker]) continue;
          usKoPending[s.ticker] = true;
          need.push({ ticker: s.ticker, engName: s.engName || s.name || s.ticker });
        }
        if (need.length === 0) return;

        var changed = false;
        var batchSize = 15;
        for (var b = 0; b < need.length; b += batchSize) {
          var chunk = need.slice(b, b + batchSize);
          try {
            var res = await fetch("/api/us-ko-names", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ items: chunk })
            });
            if (!res.ok) continue;
            var json = await res.json();
            var map = json && json.names ? json.names : null;
            if (!map) continue;
            var usAll = state.stocksByMarket.US || [];
            for (var k in map) {
              if (map[k]) {
                if (/[가-힣]/.test(map[k])) usKoCache[k] = map[k];
                changed = true;
              }
            }
            for (var u = 0; u < usAll.length; u++) {
              if (map[usAll[u].ticker]) usAll[u].name = map[usAll[u].ticker];
            }
            if (state.selectedStock && state.selectedStock.market === "US" && map[state.selectedStock.ticker]) {
              state.selectedStock.name = map[state.selectedStock.ticker];
            }
          } catch (e) {}
        }
        if (changed) {
          try { localStorage.setItem(US_KO_CACHE_KEY, JSON.stringify(usKoCache)); } catch (e) {}
          renderMain();
        }
      }

      function getMasterAvatarSvg(id, sizeCls) {
        var cls = sizeCls || "w-11 h-11";
        if (id === "oneil") {
          return "<svg viewBox=\"0 0 64 64\" class=\"" + cls + " rounded-full shrink-0 border-2 border-emerald-500/60 bg-emerald-950/60\"><circle cx=\"32\" cy=\"32\" r=\"31\" fill=\"#064E3B\"/><path d=\"M14 58c2-11 10-16 18-16s16 5 18 16\" fill=\"#1E293B\"/><path d=\"M26 42l6 8 6-8\" fill=\"#F8FAFC\"/><path d=\"M31 44h2l1 12h-4z\" fill=\"#10B981\"/><circle cx=\"32\" cy=\"26\" r=\"12\" fill=\"#F1C27D\"/><path d=\"M20 24c1-9 7-13 12-13 7 0 11 5 12 12-4-3-8-4-12-4s-8 1-12 5z\" fill=\"#CBD5E1\"/><rect x=\"23\" y=\"24\" width=\"7\" height=\"5\" rx=\"2\" fill=\"none\" stroke=\"#334155\" stroke-width=\"1.6\"/><rect x=\"34\" y=\"24\" width=\"7\" height=\"5\" rx=\"2\" fill=\"none\" stroke=\"#334155\" stroke-width=\"1.6\"/><line x1=\"30\" y1=\"26\" x2=\"34\" y2=\"26\" stroke=\"#334155\" stroke-width=\"1.6\"/><path d=\"M28 33c2 2 6 2 8 0\" fill=\"none\" stroke=\"#92400E\" stroke-width=\"1.5\" stroke-linecap=\"round\"/></svg>";
        }
        if (id === "lynch") {
          return "<svg viewBox=\"0 0 64 64\" class=\"" + cls + " rounded-full shrink-0 border-2 border-amber-500/60 bg-amber-950/60\"><circle cx=\"32\" cy=\"32\" r=\"31\" fill=\"#451A03\"/><path d=\"M14 58c2-11 10-16 18-16s16 5 18 16\" fill=\"#334155\"/><path d=\"M26 42l6 7 6-7\" fill=\"#FEF3C7\"/><path d=\"M31 44h2l1 12h-4z\" fill=\"#F59E0B\"/><circle cx=\"32\" cy=\"27\" r=\"12\" fill=\"#F5CBA7\"/><path d=\"M19 25c0-10 6-14 13-14s13 4 13 14c-3-5-8-6-13-6s-10 1-13 6z\" fill=\"#F8FAFC\"/><circle cx=\"27\" cy=\"26\" r=\"1.6\" fill=\"#1E293B\"/><circle cx=\"37\" cy=\"26\" r=\"1.6\" fill=\"#1E293B\"/><path d=\"M27 33c3 2.5 7 2.5 10 0\" fill=\"none\" stroke=\"#78350F\" stroke-width=\"1.6\" stroke-linecap=\"round\"/></svg>";
        }
        if (id === "minervini") {
          return "<svg viewBox=\"0 0 64 64\" class=\"" + cls + " rounded-full shrink-0 border-2 border-blue-500/60 bg-blue-950/60\"><circle cx=\"32\" cy=\"32\" r=\"31\" fill=\"#172554\"/><path d=\"M14 58c2-11 10-16 18-16s16 5 18 16\" fill=\"#0F172A\"/><path d=\"M27 42l5 8 5-8\" fill=\"#E2E8F0\"/><path d=\"M31 45h2l1 11h-4z\" fill=\"#3B82F6\"/><circle cx=\"32\" cy=\"26\" r=\"12\" fill=\"#E0AC69\"/><path d=\"M20 24c1-8 6-12 12-12 7 0 11 4 12 12-4-4-8-5-12-5s-8 1-12 5z\" fill=\"#1E293B\"/><circle cx=\"27\" cy=\"26\" r=\"1.6\" fill=\"#0F172A\"/><circle cx=\"37\" cy=\"26\" r=\"1.6\" fill=\"#0F172A\"/><path d=\"M28 33h8\" stroke=\"#7C2D12\" stroke-width=\"1.6\" stroke-linecap=\"round\"/></svg>";
        }
        if (id === "fisher") {
          return "<svg viewBox=\"0 0 64 64\" class=\"" + cls + " rounded-full shrink-0 border-2 border-cyan-500/60\"><circle cx=\"32\" cy=\"32\" r=\"31\" fill=\"#083344\"/><path d=\"M14 58c2-11 10-16 18-16s16 5 18 16\" fill=\"#1E293B\"/><path d=\"M26 42l6 8 6-8\" fill=\"#F8FAFC\"/><circle cx=\"32\" cy=\"26\" r=\"12\" fill=\"#F1C9A5\"/><path d=\"M20 24c0-9 6-13 12-13s12 4 12 13c-4-4-8-4-12-4s-8 0-12 4z\" fill=\"#A8A29E\"/><path d=\"M24 32c2 8 14 8 16 0-4 3-12 3-16 0z\" fill=\"#D6D3D1\"/><circle cx=\"27\" cy=\"26\" r=\"1.6\" fill=\"#0F172A\"/><circle cx=\"37\" cy=\"26\" r=\"1.6\" fill=\"#0F172A\"/></svg>";
        }
        return "<svg viewBox=\"0 0 64 64\" class=\"" + cls + " rounded-full shrink-0 border-2 border-rose-500/60 bg-rose-950/60\"><circle cx=\"32\" cy=\"32\" r=\"31\" fill=\"#4C0519\"/><path d=\"M14 58c2-11 10-16 18-16s16 5 18 16\" fill=\"#1E293B\"/><path d=\"M26 42l6 8 6-8\" fill=\"#F8FAFC\"/><path d=\"M29 44l3 3 3-3v5l-3-2-3 2z\" fill=\"#F43F5E\"/><circle cx=\"32\" cy=\"26\" r=\"12\" fill=\"#F3D2B3\"/><path d=\"M20 23c1-8 6-12 12-12 6 0 11 4 12 12-3-4-7-6-12-6s-9 2-12 6z\" fill=\"#94A3B8\"/><circle cx=\"27\" cy=\"26\" r=\"1.6\" fill=\"#0F172A\"/><circle cx=\"37\" cy=\"26\" r=\"1.6\" fill=\"#0F172A\"/><path d=\"M28 33c2 1 6 1 8 0\" fill=\"none\" stroke=\"#7C2D12\" stroke-width=\"1.5\" stroke-linecap=\"round\"/></svg>";
      }

      function buildEvaluations(s) {
        var st = s.statuses || { oneil: "NO_DATA", lynch: "NO_DATA", minervini: "NO_DATA", livermore: "NO_DATA" };
        var fisher = evalFisher(s);
        return [
          {
            id: "oneil", step: 1, master: "윌리엄 오닐", role: "CAN SLIM · 실적 주도주", status: st.oneil,
            checks: [
              { label: "분기 EPS 성장률 (≥25%, 없으면 연간)", val: isNum(s.epsGrowthQ) ? fmtPct(s.epsGrowthQ, true) : (isNum(s.epsGrowthY) ? ("연간 " + fmtPct(s.epsGrowthY, true)) : "N/A"), ok: isNum(s.epsGrowthQ) ? s.epsGrowthQ >= 25 : (isNum(s.epsGrowthY) ? s.epsGrowthY >= 25 : null) },
              { label: "매출 ≥15% 또는 연간 EPS ≥20%", val: fmtPct(s.revGrowth, true) + (isNum(s.epsGrowthY) ? (" / 연간EPS " + fmtPct(s.epsGrowthY, true)) : ""), ok: ((isNum(s.revGrowth) && s.revGrowth >= 15) || (isNum(s.epsGrowthY) && s.epsGrowthY >= 20)) ? true : ((isNum(s.revGrowth) || isNum(s.epsGrowthY)) ? false : null) },
              { label: "자기자본이익률 ROE (≥17%)", val: fmtPct(s.roe, false), ok: isNum(s.roe) ? s.roe >= 17 : null },
              { label: "상대강도 RS (≥80)", val: isNum(s.rsRating) ? String(Math.round(s.rsRating)) : "N/A", ok: isNum(s.rsRating) ? s.rsRating >= 80 : null },
              { label: "영업현금흐름 OCF (>0)", val: isNum(s.ocfTtm) ? (s.ocfTtm > 0 ? "흑자" : "적자") : "미제공", ok: isNum(s.ocfTtm) ? s.ocfTtm > 0 : null }
            ]
          },
          {
            id: "lynch", step: 2, master: "피터 린치", role: "GARP · 저평가 재무건전", status: st.lynch,
            checks: [
              { label: "배당포함 PEGY (≤1.0)", val: isNum(s.pegy) ? s.pegy.toFixed(2) : "N/A", ok: isNum(s.pegy) ? (s.pegy > 0 && s.pegy <= 1.0) : null },
              { label: "부채비율 (≤80%)", val: fmtPct(s.debtRatio, false), ok: isNum(s.debtRatio) ? s.debtRatio <= 80 : null },
              { label: "PER (>0)", val: isNum(s.per) ? s.per.toFixed(1) + "배" : "N/A", ok: isNum(s.per) ? s.per > 0 : null },
              { label: "영업현금흐름 OCF (>0)", val: isNum(s.ocfTtm) ? (s.ocfTtm > 0 ? "흑자" : "적자") : "미제공", ok: isNum(s.ocfTtm) ? s.ocfTtm > 0 : null }
            ]
          },
          {
            id: "minervini", step: 3, master: "마크 미너비니", role: "SEPA · 정배열 & VCP", status: st.minervini,
            checks: [
              { label: "트렌드 템플릿 8원칙", val: isNum(s.trendScore) ? (s.trendScore + " / 8") : "N/A", ok: isNum(s.trendScore) ? s.trendScore === 8 : null },
              { label: "이평선 정배열 (50>150>200)", val: (isNum(s.ma50) && isNum(s.ma150) && isNum(s.ma200)) ? (s.ma50 > s.ma150 && s.ma150 > s.ma200 ? "정배열" : "미충족") : "N/A", ok: (isNum(s.ma50) && isNum(s.ma150) && isNum(s.ma200)) ? (s.ma50 > s.ma150 && s.ma150 > s.ma200) : null },
              { label: "200일선 우상향", val: isNum(s.ma200Slope) ? (s.ma200Slope > 0 ? "상승" : "하락") : "미제공 (150>200일선으로 판단)", ok: isNum(s.ma200Slope) ? s.ma200Slope > 0 : ((isNum(s.ma150) && isNum(s.ma200)) ? s.ma150 > s.ma200 : null) },
              { label: "주간 변동성 (≤6.5%)", val: fmtPct(s.volW, false), ok: isNum(s.volW) ? s.volW <= 6.5 : null },
              { label: "월간 변동성 (≤9.5%)", val: fmtPct(s.volM, false), ok: isNum(s.volM) ? s.volM <= 9.5 : null }
            ]
          },
          {
            id: "livermore", step: 4, master: "제시 리버모어", role: "PIVOT · 피벗 돌파 & 수급", status: st.livermore,
            checks: [
              { label: "피벗 저항선 가격", val: fmtPrice(s.pivotPrice, s.market), ok: "info" },
              { label: "피벗 대비 괴리 (0~+10%)", val: fmtPct(s.pivotGapPct, true), ok: isNum(s.pivotGapPct) ? (s.pivotGapPct >= 0 && s.pivotGapPct <= 10) : null },
              { label: "거래량 배수 (≥1.5x)", val: isNum(s.volRatio) ? s.volRatio.toFixed(2) + "x" : "N/A", ok: isNum(s.volRatio) ? s.volRatio >= 1.5 : null },
              { label: "자동 손절선 (-10%)", val: isNum(s.price) ? fmtPrice(s.price * 0.9, s.market) : "N/A", ok: "info" }
            ]
          },
          { id: "fisher", step: 5, master: "켄 피셔", role: "PSR · 슈퍼 스톡", status: fisher.status, checks: fisher.checks }
        ];
      }

      function renderStatusPill(status) {
        if (status === "PASS") return "<span class=\"px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-500/40\">● 통과</span>";
        if (status === "WARN") return "<span class=\"px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-amber-500/20 text-amber-300 border border-amber-500/40\">▲ 주의</span>";
        if (status === "NO_DATA") return "<span class=\"px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-slate-700/60 text-slate-300 border border-slate-600\">? 미확인</span>";
        return "<span class=\"px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-rose-500/15 text-rose-300 border border-rose-500/35\">✕ 탈락</span>";
      }

      function renderMiniDot(status, label) {
        var cls = status === "PASS" ? "bg-emerald-500/25 text-emerald-300 border-emerald-500/45" : status === "WARN" ? "bg-amber-500/20 text-amber-300 border-amber-500/40" : status === "NO_DATA" ? "bg-slate-800 text-slate-500 border-slate-700" : "bg-rose-500/10 text-rose-400/80 border-rose-500/25";
        return "<span class=\"inline-flex items-center justify-center w-6 h-6 rounded-md text-[10px] font-extrabold border " + cls + "\">" + label + "</span>";
      }

      function getTodayYYMMDD() {
        var d = new Date();
        return String(d.getFullYear()).slice(2) + "." + String(d.getMonth() + 1).padStart(2, "0") + "." + String(d.getDate()).padStart(2, "0");
      }

      // 관왕 스냅샷 구조: base = 직전 거래일 마지막 스냅샷(비교 기준), map = 오늘 최신 스냅샷
      // 데이터 로딩 전(빈 목록)에는 저장하지 않아, 빈 스냅샷이 기준이 되는 문제를 방지
      function computeCrownSignals(market, stocks) {
        var today = getTodayYYMMDD();
        var key = SNAPSHOT_STORAGE_KEY + "_" + market;
        var prev = null;
        try {
          var raw = localStorage.getItem(key);
          if (raw) prev = JSON.parse(raw);
        } catch (e) { prev = null; }

        var startDate = (prev && prev.startDate) ? prev.startDate : today;
        if (!Array.isArray(stocks) || stocks.length === 0 || state.loading) {
          return { startDate: startDate, baseDate: (prev && prev.baseDate) || "", today: today, up: [], down: [] };
        }

        var currMap = {};
        for (var i = 0; i < stocks.length; i++) {
          var s = stocks[i];
          if ((s._basePass || 0) >= 2) {
            currMap[s.ticker] = { c: s._basePass, p: s.price, n: s.name };
          }
        }

        var baseMap = null;
        var baseDate = "";
        if (prev && prev.map) {
          if (prev.lastDate && prev.lastDate !== today) {
            baseMap = prev.map;
            baseDate = prev.lastDate;
          } else if (prev.base) {
            baseMap = prev.base;
            baseDate = prev.baseDate || "";
          }
        }

        var upList = [];
        var downList = [];
        if (baseMap) {
          for (var j = 0; j < stocks.length; j++) {
            var st = stocks[j];
            var old = baseMap[st.ticker];
            var oldC = old ? (old.c || 0) : 0;
            var newC = st._basePass || 0;   // 관왕 변동 시그널은 기존 4대 기준 유지
            if (newC >= 2 && newC > oldC) {
              var retPct = (old && isNum(old.p) && old.p > 0 && isNum(st.price)) ? ((st.price - old.p) / old.p) * 100 : null;
              upList.push({ stock: st, fromC: oldC, toC: newC, date: today, retPct: retPct });
            } else if (oldC >= 2 && newC < oldC) {
              downList.push({ stock: st, fromC: oldC, toC: newC, date: today, retPct: null });
            }
          }
        }

        try {
          localStorage.setItem(key, JSON.stringify({ startDate: startDate, baseDate: baseDate, base: baseMap, lastDate: today, map: currMap }));
        } catch (e) {}
        return { startDate: startDate, baseDate: baseDate, today: today, up: upList, down: downList };
      }

      function getIndexScoped(stocks) {
        if (state.selectedIndex === "ALL") return stocks;
        return stocks.filter(function (s) {
          return Array.isArray(s.indices) && s.indices.indexOf(state.selectedIndex) !== -1;
        });
      }

      function countComboMatches(marketStocks, keys) {
        var scoped = getIndexScoped(marketStocks);
        return scoped.filter(function (s) {
          if (state.onlyCompleteData && !s.dataComplete) return false;
          for (var i = 0; i < keys.length; i++) {
            var st = s.statuses ? s.statuses[keys[i]] : "NO_DATA";
            var ok = st === "PASS" || (state.includeWarn && st === "WARN");
            if (!ok) return false;
          }
          return true;
        }).length;
      }

      function getFilteredStocks(marketStocks) {
        var list = getIndexScoped(marketStocks).filter(function (s) {
          if (state.onlyCompleteData && !s.dataComplete) return false;
          if (state.filterMode === "PIPELINE") {
            if (state.stageFilter === "4") return (s.pipelineStage || 0) === 4;
            if (state.stageFilter === "3") return (s.pipelineStage || 0) >= 3;
            if (state.stageFilter === "2") return (s.pipelineStage || 0) >= 2;
            if (state.stageFilter === "1") return (s.pipelineStage || 0) >= 1;
            return true;
          }
          if (state.minCrowns > 0) {
            if (state.includeWarn) {
              var stObj = s.statuses || {};
              var cntW = 0;
              ["oneil", "lynch", "minervini", "livermore", "fisher"].forEach(function (k) {
                if (stObj[k] === "PASS" || stObj[k] === "WARN") cntW++;
              });
              return cntW >= state.minCrowns;
            }
            return (s.passCount || 0) >= state.minCrowns;
          }
          var activeKeys = ["oneil", "lynch", "minervini", "livermore", "fisher"].filter(function (k) {
            return Boolean(state.comboSelected[k]);
          });
          if (activeKeys.length === 0) return true;
          if (state.comboLogic === "OR") {
            return activeKeys.some(function (k) {
              var st = s.statuses ? s.statuses[k] : "NO_DATA";
              return st === "PASS" || (state.includeWarn && st === "WARN");
            });
          }
          return activeKeys.every(function (k) {
            var st = s.statuses ? s.statuses[k] : "NO_DATA";
            return st === "PASS" || (state.includeWarn && st === "WARN");
          });
        });
        var dir = state.sortDir === "asc" ? 1 : -1;
        var key = state.sortKey || "passCount";
        list.sort(function (a, b) {
          if (key === "name") {
            return String(a.name || "").localeCompare(String(b.name || "")) * dir;
          }
          var va = isNum(a[key]) ? a[key] : (dir === 1 ? 1e15 : -1e15);
          var vb = isNum(b[key]) ? b[key] : (dir === 1 ? 1e15 : -1e15);
          if (va !== vb) return (va - vb) * dir;
          return ((b.passCount || 0) - (a.passCount || 0)) || ((b.rsRating || 0) - (a.rsRating || 0));
        });
        return list;
      }

      function renderGuidePanel() {
        var html = [];
        html.push("<section class=\"bg-[#131A2A] border border-emerald-500/35 rounded-2xl p-4 sm:p-5 space-y-3\">");
        html.push("  <div class=\"flex items-center justify-between gap-2\">");
        html.push("    <h2 class=\"text-sm sm:text-base font-extrabold text-white\">⚙ 5대 투자 대가 엄격 검증 기준 (Zero-Fallback)</h2>");
        html.push("    <button type=\"button\" data-action=\"close-guide\" class=\"px-2.5 py-1 rounded-lg text-xs font-bold bg-[#0B0F19] border border-[#1E293B] text-slate-300 hover:text-white\">✕ 닫기</button>");
        html.push("  </div>");
        html.push("  <div class=\"grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 text-xs\">");
        html.push("    <div class=\"bg-[#0B0F19] border border-[#1E293B] rounded-xl p-3 space-y-1\"><div class=\"font-extrabold text-emerald-300\">1. 윌리엄 오닐 (CAN SLIM)</div><div class=\"text-slate-300\">분기 EPS ≥ 25% · 매출 ≥ 15% · ROE ≥ 17% · RS ≥ 80 · OCF 흑자</div></div>");
        html.push("    <div class=\"bg-[#0B0F19] border border-[#1E293B] rounded-xl p-3 space-y-1\"><div class=\"font-extrabold text-amber-300\">2. 피터 린치 (GARP)</div><div class=\"text-slate-300\">PER &gt; 0 · 배당포함 PEGY ≤ 1.0 · 부채비율 ≤ 80% · OCF 흑자</div></div>");
        html.push("    <div class=\"bg-[#0B0F19] border border-[#1E293B] rounded-xl p-3 space-y-1\"><div class=\"font-extrabold text-blue-300\">3. 마크 미너비니 (SEPA)</div><div class=\"text-slate-300\">트렌드 템플릿 8원칙 8/8 정배열 · 주간변동성 ≤ 6.5% · 월간 ≤ 9.5%</div></div>");
        html.push("    <div class=\"bg-[#0B0F19] border border-[#1E293B] rounded-xl p-3 space-y-1\"><div class=\"font-extrabold text-rose-300\">4. 제시 리버모어 (PIVOT)</div><div class=\"text-slate-300\">피벗 저항선 0% ~ +10% 돌파 · 거래량 배수 ≥ 1.5x</div></div>");
        html.push("    <div class=\"bg-[#0B0F19] border border-[#1E293B] rounded-xl p-3 space-y-1\"><div class=\"font-extrabold text-cyan-300\">5. 켄 피셔 (PSR)</div><div class=\"text-slate-300\">PSR ≤ 1.5(경기민감 0.8) · 부채/자본 ≤ 40% · 3년 순이익률 ≥ 5% · 실질 EPS 성장 ≥ 15% · FCF 흑자 · PRR ≤ 10(기술·의료) · 80% 이상 충족</div></div>");
        html.push("  </div>");
        html.push("  <div class=\"text-[11px] text-slate-300 bg-[#0B0F19] border border-[#1E293B] rounded-xl p-3\"><b class=\"text-white\">종합 판단</b>: 매수검토 = 2명 이상 통과 + 지수·주가 200일선 위 + 피벗 +10% 이내 · 타이밍 대기 = 2명 이상이나 조건 미달 · 관망 = 1명 · 제외 = 0명 · 판정보류 = 3명 이상 데이터 없음</div>");
        html.push("</section>");
        return html.join("\n");
      }

      // 한국 종목 일봉 차트: TradingView 임베드 위젯은 한국거래소(KRX) 데이터를 외부 사이트에 제공하지 않아
      // 심볼 오류가 나므로, TradingView의 오픈소스 차트 엔진(Lightweight Charts)으로 Yahoo 일봉을 직접 그린다.
      var KR_CHART_LIB_URL = "https://unpkg.com/lightweight-charts@4.2.3/dist/lightweight-charts.standalone.production.js";
      var krChartLibPromise = null;
      var krChartBarsCache = {};
      var krChartInstance = null;

      function loadKrChartLib() {
        if (window.LightweightCharts) return Promise.resolve(window.LightweightCharts);
        if (krChartLibPromise) return krChartLibPromise;
        krChartLibPromise = new Promise(function (resolve, reject) {
          var sc = document.createElement("script");
          sc.src = KR_CHART_LIB_URL;
          sc.async = true;
          sc.onload = function () {
            if (window.LightweightCharts) resolve(window.LightweightCharts);
            else { krChartLibPromise = null; reject(new Error("차트 엔진 로드 실패")); }
          };
          sc.onerror = function () { krChartLibPromise = null; reject(new Error("차트 엔진 로드 실패")); };
          document.head.appendChild(sc);
        });
        return krChartLibPromise;
      }

      function normalizeKrChartBars(raw) {
        var byDate = {};
        for (var i = 0; i < raw.length; i++) {
          var b = raw[i];
          if (!b || !b.date || !isNum(b.close) || b.close <= 0) continue;
          byDate[b.date] = b;
        }
        return Object.keys(byDate).sort().map(function (d) {
          var b = byDate[d];
          var o = isNum(b.open) && b.open > 0 ? b.open : b.close;
          var h = isNum(b.high) && b.high > 0 ? b.high : Math.max(o, b.close);
          var l = isNum(b.low) && b.low > 0 ? b.low : Math.min(o, b.close);
          return { date: d, open: o, high: Math.max(h, o, b.close), low: Math.min(l, o, b.close), close: b.close, volume: isNum(b.volume) ? b.volume : 0 };
        });
      }

      function calcSmaLine(bars, period) {
        var out = [];
        var sum = 0;
        for (var i = 0; i < bars.length; i++) {
          sum += bars[i].close;
          if (i >= period) sum -= bars[i - period].close;
          if (i >= period - 1) out.push({ time: bars[i].date, value: sum / period });
        }
        return out;
      }

      function setKrChartMessage(box, msg) {
        box.className = "w-full h-full flex items-center justify-center text-xs text-slate-400 text-center px-4";
        box.textContent = msg;
      }

      async function mountKrChart(stock) {
        var box = document.getElementById("kr_chart_box");
        if (!box || !stock) return;
        var tk = String(stock.ticker || "");
        if (krChartInstance) {
          try { krChartInstance.remove(); } catch (e) {}
          krChartInstance = null;
        }
        try {
          var lib = await loadKrChartLib();
          var bars = krChartBarsCache[stock.market + tk];
          if (!bars) {
            var res = await fetch("/api/backtest-candles?market=" + stock.market + "&ticker=" + encodeURIComponent(tk));
            var json = res.ok ? await res.json() : null;
            bars = normalizeKrChartBars(json && Array.isArray(json.bars) ? json.bars : []);
            if (bars.length > 0) krChartBarsCache[stock.market + tk] = bars;
          }
          var cur = document.getElementById("kr_chart_box");
          if (!cur || cur !== box || cur.getAttribute("data-ticker") !== tk) return;
          if (bars.length === 0) {
            setKrChartMessage(box, "일봉 데이터를 불러오지 못했습니다. 위의 TradingView 크게 보기 또는 네이버 증권 링크를 이용해 주세요.");
            return;
          }
          box.className = "w-full h-full";
          box.textContent = "";
          var chart = lib.createChart(box, {
            autoSize: true,
            layout: { background: { type: "solid", color: "#0B0F19" }, textColor: "#94A3B8", fontSize: 11 },
            grid: { vertLines: { color: "rgba(30,41,59,0.6)" }, horzLines: { color: "rgba(30,41,59,0.6)" } },
            rightPriceScale: { borderColor: "#1E293B" },
            timeScale: { borderColor: "#1E293B" },
            crosshair: { mode: 0 },
            localization: { locale: "ko-KR", priceFormatter: function (p) { return stock.market === "KR" ? Math.round(p).toLocaleString("ko-KR") : p.toFixed(2); } }
          });
          krChartInstance = chart;
          var candle = chart.addCandlestickSeries({
            upColor: "#EF4444", downColor: "#3B82F6", borderUpColor: "#EF4444", borderDownColor: "#3B82F6",
            wickUpColor: "#EF4444", wickDownColor: "#3B82F6"
          });
          candle.priceScale().applyOptions({ scaleMargins: { top: 0.08, bottom: 0.22 } });
          candle.setData(bars.map(function (b) { return { time: b.date, open: b.open, high: b.high, low: b.low, close: b.close }; }));
          var vol = chart.addHistogramSeries({ priceFormat: { type: "volume" }, priceScaleId: "vol", lastValueVisible: false, priceLineVisible: false });
          chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
          vol.setData(bars.map(function (b) {
            return { time: b.date, value: b.volume, color: b.close >= b.open ? "rgba(239,68,68,0.35)" : "rgba(59,130,246,0.35)" };
          }));
          candle.setMarkers(tradeMarkers(stock, bars));
          var maDefs = [[50, "#FACC15"], [150, "#A855F7"], [200, "#22C55E"]];
          for (var m = 0; m < maDefs.length; m++) {
            var line = chart.addLineSeries({ color: maDefs[m][1], lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
            line.setData(calcSmaLine(bars, maDefs[m][0]));
          }
          chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, bars.length - 260), to: bars.length + 3 });
        } catch (e) {
          var still = document.getElementById("kr_chart_box");
          if (still && still === box) setKrChartMessage(box, "차트를 표시하지 못했습니다. 위의 TradingView 크게 보기 또는 네이버 증권 링크를 이용해 주세요.");
        }
      }
      function getTradingViewSymbol(stock) {
        var tk = String((stock && stock.ticker) || "").trim().toUpperCase();
        if (!tk) return "NASDAQ:NVDA";
        if (stock.market === "KR") return "KRX:" + tk;
        tk = tk.replace("-", ".");
        var ex = String((stock && stock.exchange) || "").trim().toUpperCase();
        if (!ex && (stock.indices || []).indexOf("NASDAQ") !== -1) ex = "NASDAQ";
        if (!ex && (stock.indices || []).indexOf("NYSE") !== -1) ex = "NYSE";
        if (ex === "NASDAQ" || ex === "NYSE" || ex === "AMEX") return ex + ":" + tk;
        return tk;
      }

      function renderDetailView(stock) {
        var evals = buildEvaluations(stock);
        var srcLabel = stock.dataSource === "HYBRID" ? "검증 DB + 실시간 보완" : stock.dataSource === "VERIFIED" ? "검증 DB" : "실시간 스캐너";
        var tvSym = getTradingViewSymbol(stock);
        var tvEmbedUrl = "https://s.tradingview.com/widgetembed/?frameElementId=tv_chart_iframe&symbol=" + encodeURIComponent(tvSym) + "&interval=D&hidesidetoolbar=0&symboledit=1&saveimage=0&toolbarbg=0B0F19&studies=MASimple%40tv-basicstudies&theme=dark&style=1&timezone=Asia%2FSeoul&locale=kr";
        var tvExtUrl = "https://kr.tradingview.com/chart/?symbol=" + encodeURIComponent(tvSym);
        var finExtUrl = stock.market === "KR" ? ("https://finance.naver.com/item/main.naver?code=" + encodeURIComponent(stock.ticker)) : ("https://finance.yahoo.com/quote/" + encodeURIComponent(String(stock.ticker).replace(/\./g, "-")));
        var finExtLabel = stock.market === "KR" ? "네이버 증권 ↗" : "Yahoo Finance ↗";
        var html = [];
        html.push("<div class=\"space-y-4\">");
        html.push("  <div class=\"flex flex-wrap items-center justify-between gap-3 bg-[#131A2A] border border-[#1E293B] rounded-2xl p-4 sm:p-5\">");
        html.push("    <div class=\"space-y-1\">");
        html.push("      <div class=\"flex flex-wrap items-center gap-2\">");
        html.push("        <button type=\"button\" data-action=\"back-to-list\" class=\"px-3 py-1 rounded-lg text-xs font-bold bg-[#0B0F19] border border-[#1E293B] text-slate-300 hover:text-white\">← 목록으로</button>");
        html.push("        <span class=\"px-2 py-0.5 rounded-md text-[11px] font-bold bg-blue-500/20 text-blue-300\">" + esc(stock.market) + " · " + esc(stock.ticker) + "</span>");
        html.push("        <span class=\"px-2 py-0.5 rounded-md text-[11px] font-bold bg-emerald-500/20 text-emerald-300\">" + (stock.passCount || 0) + "/5 관왕</span>");
        html.push("        <span class=\"px-2 py-0.5 rounded-md text-[10px] font-semibold bg-slate-800 text-slate-300\">" + srcLabel + "</span>");
        html.push("      </div>");
        html.push("      <h2 class=\"text-xl sm:text-2xl font-extrabold text-white\">" + esc(stock.name) + "</h2>");
        html.push("      <p class=\"text-xs text-slate-400\">" + esc(stock.sector || "보통주") + " · 시가총액 " + fmtCap(stock.marketCap, stock.market) + " · 기준 " + esc(stock.fetchedAt || "") + "</p>");
        html.push("    </div>");
        html.push("    <div class=\"flex items-center gap-4\">");
        html.push("      <div class=\"text-right tabular-nums\">");
        html.push("        <div class=\"text-2xl font-extrabold text-white\">" + fmtPrice(stock.price, stock.market) + "</div>");
        html.push("        <div class=\"text-xs font-bold " + (isNum(stock.changePct) && stock.changePct >= 0 ? "text-emerald-400" : "text-rose-400") + "\">" + fmtPct(stock.changePct, true) + "</div>");
        html.push("      </div>");
        html.push("      <button type=\"button\" data-action=\"open-stock-backtest\" data-ticker=\"" + esc(stock.ticker) + "\" data-name=\"" + esc(stock.name) + "\" data-market=\"" + esc(stock.market) + "\" class=\"px-3.5 py-2.5 rounded-xl text-xs font-bold bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-300\">📊 일봉 백테스트</button>");
        html.push("    </div>");
        html.push("  </div>");

        // 핵심 재무 · 이평선 요약 바
        html.push("  <div class=\"grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2 text-xs tabular-nums\">");
        html.push("    <div class=\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\"><div class=\"text-[10px] text-slate-400\">PER / PBR</div><div class=\"font-bold text-white mt-0.5\">" + (isNum(stock.per) ? stock.per.toFixed(1) : "N/A") + " / " + (isNum(stock.pbr) ? stock.pbr.toFixed(2) : "N/A") + "</div></div>");
        html.push("    <div class=\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\"><div class=\"text-[10px] text-slate-400\">PEGY / 배당</div><div class=\"font-bold text-white mt-0.5\">" + (isNum(stock.pegy) ? stock.pegy.toFixed(2) : "N/A") + " / " + fmtPct(stock.divYield, false) + "</div></div>");
        html.push("    <div class=\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\"><div class=\"text-[10px] text-slate-400\">ROE / 부채비율</div><div class=\"font-bold text-white mt-0.5\">" + fmtPct(stock.roe, false) + " / " + fmtPct(stock.debtRatio, false) + "</div></div>");
        html.push("    <div class=\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\"><div class=\"text-[10px] text-slate-400\">RS 상대강도</div><div class=\"font-bold text-emerald-300 mt-0.5\">" + (isNum(stock.rsRating) ? Math.round(stock.rsRating) + "점" : "N/A") + "</div></div>");
        html.push("    <div class=\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\"><div class=\"text-[10px] text-slate-400\">50일선</div><div class=\"font-bold text-white mt-0.5\">" + fmtPrice(stock.ma50, stock.market) + "</div></div>");
        html.push("    <div class=\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\"><div class=\"text-[10px] text-slate-400\">" + (stock.ma150Source === "TV_30W" ? "150일선 (30주선)" : "150일선") + "</div><div class=\"font-bold text-white mt-0.5\">" + fmtPrice(stock.ma150, stock.market) + "</div></div>");
        html.push("    <div class=\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\"><div class=\"text-[10px] text-slate-400\">200일선</div><div class=\"font-bold text-white mt-0.5\">" + fmtPrice(stock.ma200, stock.market) + "</div></div>");
        html.push("    <div class=\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\"><div class=\"text-[10px] text-slate-400\">52주 고 / 저</div><div class=\"font-bold text-white mt-0.5 truncate\">" + fmtPrice(stock.high52w, stock.market) + " / " + fmtPrice(stock.low52w, stock.market) + "</div></div>");
        html.push("  </div>");

        html.push(renderJudgePanel(stock));
        if (indexState[indexSymbol(stock)] === undefined) loadIndex(indexSymbol(stock));

        // TradingView 실시간 차트 섹션
        html.push("  <section class=\"bg-[#131A2A] border border-[#1E293B] rounded-2xl overflow-hidden\">");
        html.push("    <div class=\"px-4 py-3 border-b border-[#1E293B] flex flex-wrap items-center justify-between gap-2 text-xs\">");
        html.push("      <div class=\"flex items-center gap-2\"><span class=\"font-extrabold text-white\">" + (stock.market === "KR" ? "📈 일봉 차트 (TradingView 차트 엔진)" : "📈 TradingView 실시간 차트") + "</span><span class=\"px-2 py-0.5 rounded bg-[#0B0F19] border border-[#1E293B] text-[11px] text-slate-300\">" + esc(tvSym) + "</span></div>");
        html.push("      <div class=\"flex items-center gap-2\">");
        if (stock.market === "US") html.push("        <button type=\"button\" data-action=\"us-chart\" data-mode=\"" + (state.usChart === "tv" ? "mine" : "tv") + "\" class=\"px-2.5 py-1 rounded-lg bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 font-bold\">" + (state.usChart === "tv" ? "내 매매 표시 차트" : "TradingView 위젯") + "</button>");
        html.push("        <a href=\"" + tvExtUrl + "\" target=\"_blank\" rel=\"noopener noreferrer\" class=\"px-2.5 py-1 rounded-lg bg-blue-500/15 hover:bg-blue-500/25 border border-blue-500/35 text-blue-300 font-bold\">TradingView 크게 보기 ↗</a>");
        html.push("        <a href=\"" + finExtUrl + "\" target=\"_blank\" rel=\"noopener noreferrer\" class=\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-300 font-bold\">" + finExtLabel + "</a>");
        html.push("      </div>");
        html.push("    </div>");
        html.push("    <div class=\"w-full h-[460px] bg-[#0B0F19] relative\">");
        if (stock.market === "KR" || state.usChart === "mine") {
          html.push("      <div class=\"absolute top-2 left-3 z-10 flex gap-3 text-[11px] font-bold pointer-events-none\"><span class=\"text-yellow-400\">━ 50일선</span><span class=\"text-purple-400\">━ 150일선</span><span class=\"text-green-500\">━ 200일선</span></div>");
          html.push("      <div id=\"kr_chart_box\" data-ticker=\"" + esc(stock.ticker) + "\" class=\"w-full h-full flex items-center justify-center text-xs text-slate-400\">일봉 차트 불러오는 중…</div>");
        } else {
          html.push("      <iframe id=\"tv_chart_iframe\" src=\"" + tvEmbedUrl + "\" class=\"w-full h-full border-0\" allowtransparency=\"true\" scrolling=\"no\" allowfullscreen=\"true\"></iframe>");
        }
        html.push("    </div>");
        html.push("  </section>");

        html.push("  <div class=\"grid grid-cols-1 md:grid-cols-2 gap-4\">");
        for (var ei = 0; ei < evals.length; ei++) {
          var ev = evals[ei];
          var bdr = ev.status === "PASS" ? "border-l-emerald-500" : ev.status === "WARN" ? "border-l-amber-500" : ev.status === "NO_DATA" ? "border-l-slate-500" : "border-l-rose-500";
          html.push("    <article class=\"bg-[#131A2A] border border-[#1E293B] border-l-4 " + bdr + " rounded-2xl p-5 space-y-3\">");
          html.push("      <div class=\"flex items-start justify-between gap-2\"><div class=\"flex items-center gap-3\">" + getMasterAvatarSvg(ev.id, "w-11 h-11") + "<div><span class=\"text-[11px] font-bold text-blue-300\">" + ev.step + "단계 · " + esc(ev.role) + "</span><h3 class=\"text-base font-extrabold text-white mt-0.5\">" + esc(ev.master) + "</h3></div></div>" + renderStatusPill(ev.status) + "</div>");
          html.push("      <div class=\"space-y-2 pt-1\">");
          for (var ci = 0; ci < ev.checks.length; ci++) {
            var chk = ev.checks[ci];
            var badge = chk.ok === true ? "<span class=\"text-emerald-400 font-bold\">✓</span>" : chk.ok === "info" ? "<span class=\"text-slate-500 font-bold\">·</span>" : chk.ok === false ? "<span class=\"text-rose-400 font-bold\">✕</span>" : "<span class=\"text-slate-500 font-bold\">?</span>";
            html.push("        <div class=\"flex items-center justify-between text-xs bg-[#0B0F19]/80 px-3 py-2 rounded-lg border border-white/5\"><span class=\"text-slate-300\">" + esc(chk.label) + "</span><span class=\"tabular-nums font-bold text-white flex items-center gap-2\">" + esc(chk.val) + " " + badge + "</span></div>");
          }
          html.push("      </div>");
          if (ev.id === "fisher") html.push("      <button type=\"button\" data-action=\"fisher-one\" class=\"w-full py-2 rounded-lg text-xs font-bold bg-cyan-500/15 border border-cyan-500/40 text-cyan-300\">🧾 이 종목 재무 불러오기 / 갱신</button>");
          html.push("    </article>");
        }
        html.push("  </div>");
        html.push("</div>");
        return html.join("\n");
      }

      function renderMain() {
        var root = document.getElementById("main-root");
        if (!root) return;
        if (state.selectedStock) {
          root.innerHTML = (state.showGuide ? renderGuidePanel() : "") + renderDetailView(state.selectedStock);
          mountKrChart(state.selectedStock);
          if (state.selectedStock.market === "US" && !/[가-힣]/.test(state.selectedStock.name || "")) {
            resolveVisibleUsKoNames([state.selectedStock]);
          }
          return;
        }

        var krCount = state.stocksByMarket.KR.length;
        var usCount = state.stocksByMarket.US.length;
        var marketStocks = state.stocksByMarket[state.market] || [];
        var meta = state.metaByMarket[state.market];
        var indexScoped = getIndexScoped(marketStocks);
        var filtered = getFilteredStocks(marketStocks);
        var completeCnt = marketStocks.filter(function (s) { return s.dataComplete; }).length;
        var signals = computeCrownSignals(state.market, marketStocks);

        var html = [];
        if (state.showGuide) html.push(renderGuidePanel());

        // 1) 시장 탭 + 지수 필터
        html.push("<section class=\"flex flex-wrap items-center justify-between gap-3\">");
        html.push("  <div class=\"inline-flex p-1 rounded-2xl bg-[#131A2A] border border-[#1E293B]\">");
        html.push("    <button type=\"button\" data-action=\"set-market\" data-market=\"KR\" class=\"px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold transition-colors " + (state.market === "KR" ? "bg-blue-600 text-white shadow" : "text-slate-400 hover:text-slate-200") + "\">KR 국내 보통주 (" + krCount.toLocaleString() + ")</button>");
        html.push("    <button type=\"button\" data-action=\"set-market\" data-market=\"US\" class=\"px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold transition-colors " + (state.market === "US" ? "bg-emerald-500 text-[#0B0F19] shadow" : "text-slate-400 hover:text-slate-200") + "\">US 미국 보통주 (" + usCount.toLocaleString() + ")</button>");
        html.push("  </div>");
        var idxOpts = state.market === "KR" ? [{ k: "ALL", l: "전체" }, { k: "KOSPI", l: "코스피" }, { k: "KOSDAQ", l: "코스닥" }] : [{ k: "ALL", l: "전체" }, { k: "NASDAQ", l: "나스닥" }, { k: "SP500", l: "S&P 500" }, { k: "NYSE", l: "NYSE" }];
        html.push("  <div class=\"flex items-center gap-1.5\">");
        for (var ii = 0; ii < idxOpts.length; ii++) {
          var io = idxOpts[ii];
          html.push("    <button type=\"button\" data-action=\"set-index\" data-index=\"" + io.k + "\" class=\"px-3 py-1.5 rounded-xl text-xs font-bold border " + (state.selectedIndex === io.k ? "bg-white text-[#0B0F19] border-white" : "bg-[#131A2A] text-slate-300 border-[#1E293B] hover:border-slate-600") + "\">" + io.l + "</button>");
        }
        html.push("  </div>");
        html.push("</section>");

        if (state.errorBanner) {
          html.push("<div class=\"flex flex-wrap items-center justify-between gap-2 px-4 py-3 rounded-2xl bg-rose-950/50 border border-rose-500/40 text-rose-200 text-xs sm:text-sm\"><span>⚠ " + esc(state.errorBanner) + "</span><button type=\"button\" data-action=\"reload-market\" class=\"px-3 py-1 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 border border-rose-400/40 text-xs font-bold\">다시 시도</button></div>");
        }

        // 2) 신규 2·3·4관왕 포착 & 관왕 변동 시그널
        var sigList = state.signalTab === "UP" ? signals.up : state.signalTab === "DOWN" ? signals.down : signals.up.concat(signals.down);
        html.push("<section class=\"bg-[#131A2A] border border-[#1E293B] rounded-2xl p-4 sm:p-5 space-y-3\">");
        html.push("  <div class=\"flex flex-wrap items-center justify-between gap-2\">");
        html.push("    <div>");
        html.push("      <div class=\"flex flex-wrap items-center gap-2\"><h2 class=\"text-sm sm:text-base font-extrabold text-white\">🔔 신규 2·3·4관왕 포착 &amp; 관왕 변동 시그널</h2><span class=\"px-2 py-0.5 rounded-md text-[10px] font-bold bg-[#0B0F19] border border-[#1E293B] text-slate-300\">추적 시작: " + esc(signals.startDate) + "</span></div>");
        html.push("      <p class=\"text-[11px] text-slate-400 mt-0.5\">갱신: " + esc((meta && meta.updatedAt) || "-") + " · 완전검증 " + completeCnt.toLocaleString() + "/" + marketStocks.length.toLocaleString() + " 보통주" + (meta && meta.source ? (" · 소스: " + esc(meta.source)) : "") + "</p>");
        html.push("    </div>");
        html.push("    <div class=\"flex items-center gap-1.5 text-xs\">");
        html.push("      <button type=\"button\" data-action=\"set-signal-tab\" data-tab=\"UP\" class=\"px-3 py-1.5 rounded-xl font-bold " + (state.signalTab === "UP" ? "bg-emerald-500/25 text-emerald-300 border border-emerald-500/40" : "bg-[#0B0F19] text-slate-400 border border-[#1E293B]") + "\">상승 포착 (" + signals.up.length + ")</button>");
        html.push("      <button type=\"button\" data-action=\"set-signal-tab\" data-tab=\"DOWN\" class=\"px-3 py-1.5 rounded-xl font-bold " + (state.signalTab === "DOWN" ? "bg-rose-500/25 text-rose-300 border border-rose-500/40" : "bg-[#0B0F19] text-slate-400 border border-[#1E293B]") + "\">하락 변동 (" + signals.down.length + ")</button>");
        html.push("      <button type=\"button\" data-action=\"set-signal-tab\" data-tab=\"ALL\" class=\"px-3 py-1.5 rounded-xl font-bold " + (state.signalTab === "ALL" ? "bg-blue-500/25 text-blue-300 border border-blue-500/40" : "bg-[#0B0F19] text-slate-400 border border-[#1E293B]") + "\">전체 (" + (signals.up.length + signals.down.length) + ")</button>");
        html.push("    </div>");
        html.push("  </div>");
        if (sigList.length === 0) {
          var sigEmptyMsg = state.loading || marketStocks.length === 0
            ? "종목 데이터를 불러온 뒤 직전 스냅샷과 비교합니다."
            : signals.baseDate
            ? ("직전 스냅샷(" + esc(signals.baseDate) + ") 대비 새로 2·3·4관왕에 진입하거나 관왕이 줄어든 종목이 없습니다.")
            : ("오늘(" + esc(signals.today) + ") 첫 스냅샷이 저장되었습니다. 다음 날 접속부터 직전 스냅샷 대비 새롭게 2·3·4관왕에 진입하거나 변동된 종목이 이곳에 자동 표시됩니다.");
          html.push("  <div class=\"bg-[#0B0F19]/80 border border-[#1E293B] rounded-xl px-4 py-3 text-xs text-slate-400\">" + sigEmptyMsg + "</div>");
        } else {
          html.push("  <div class=\"flex flex-wrap gap-2\">");
          for (var si = 0; si < Math.min(sigList.length, 12); si++) {
            var sg = sigList[si];
            var isUp = sg.toC > sg.fromC;
            html.push("    <button type=\"button\" data-action=\"select-stock\" data-id=\"" + esc(sg.stock.id) + "\" class=\"px-3 py-1.5 rounded-xl text-xs font-bold border " + (isUp ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200" : "bg-rose-500/15 border-rose-500/40 text-rose-200") + "\">" + esc(sg.stock.name) + " (" + sg.fromC + "→" + sg.toC + "관왕)</button>");
          }
          html.push("  </div>");
        }
        html.push("</section>");

        // 3) 5대 대가 스크리닝 컨트롤 + 6열 대가 초상화 카드 + 원클릭 프리셋
        var cOneil = countComboMatches(marketStocks, ["oneil"]);
        var cLynch = countComboMatches(marketStocks, ["lynch"]);
        var cMin = countComboMatches(marketStocks, ["minervini"]);
        var cLiv = countComboMatches(marketStocks, ["livermore"]);
        var cCrown2 = indexScoped.filter(function (s) { return (s.passCount || 0) >= 2; }).length;
        var cCrown3 = indexScoped.filter(function (s) { return (s.passCount || 0) >= 3; }).length;
        var cCrown4 = indexScoped.filter(function (s) { return (s.passCount || 0) >= 4; }).length;
        var excludedCnt = (meta && isNum(meta.excludedNonCommon)) ? Number(meta.excludedNonCommon) : 0;

        html.push("<section class=\"bg-[#131A2A] border border-[#1E293B] rounded-2xl p-4 sm:p-5 space-y-4\">");
        html.push("  <div class=\"flex flex-wrap items-center justify-between gap-2\">");
        html.push("    <div class=\"flex flex-wrap items-center gap-2\">");
        html.push("      <div class=\"inline-flex p-1 rounded-xl bg-[#0B0F19] border border-[#1E293B]\">");
        html.push("        <button type=\"button\" data-action=\"set-filter-mode\" data-mode=\"COMBO\" class=\"px-3 py-1.5 rounded-lg text-xs font-bold " + (state.filterMode === "COMBO" ? "bg-emerald-500 text-[#0B0F19]" : "text-slate-400 hover:text-slate-200") + "\">자유 조합 (멀티 선택)</button>");
        html.push("        <button type=\"button\" data-action=\"set-filter-mode\" data-mode=\"PIPELINE\" class=\"px-3 py-1.5 rounded-lg text-xs font-bold " + (state.filterMode === "PIPELINE" ? "bg-blue-500 text-white" : "text-slate-400 hover:text-slate-200") + "\">순차 파이프라인 (1→4단계)</button>");
        html.push("      </div>");
        if (state.filterMode === "COMBO") {
          html.push("      <div class=\"inline-flex p-1 rounded-xl bg-[#0B0F19] border border-[#1E293B]\">");
          html.push("        <button type=\"button\" data-action=\"set-combo-logic\" data-logic=\"AND\" class=\"px-2.5 py-1 rounded-lg text-[11px] font-bold " + (state.comboLogic === "AND" ? "bg-blue-600 text-white" : "text-slate-400 hover:text-slate-200") + "\">AND 모두충족</button>");
          html.push("        <button type=\"button\" data-action=\"set-combo-logic\" data-logic=\"OR\" class=\"px-2.5 py-1 rounded-lg text-[11px] font-bold " + (state.comboLogic === "OR" ? "bg-amber-500 text-[#0B0F19]" : "text-slate-400 hover:text-slate-200") + "\">OR 하나이상</button>");
          html.push("      </div>");
        }
        html.push("      <button type=\"button\" data-action=\"toggle-warn-btn\" class=\"px-3 py-1.5 rounded-xl text-xs font-bold border " + (state.includeWarn ? "bg-amber-500/20 text-amber-300 border-amber-500/40" : "bg-[#0B0F19] text-slate-400 border-[#1E293B]") + "\">▲ 주의(임박) 포함</button>");
        html.push("      <button type=\"button\" data-action=\"reset-universe\" class=\"px-3 py-1.5 rounded-xl text-xs font-bold bg-[#0B0F19] hover:bg-slate-800 text-slate-200 border border-[#1E293B]\">전체 보기</button>");
        html.push("    </div>");
        html.push("    <div class=\"flex flex-wrap items-center gap-2.5 text-xs\">");
        html.push("      <span class=\"px-2.5 py-1 rounded-lg bg-emerald-500/10 text-emerald-300 border border-emerald-500/30 font-semibold text-[11px]\">보통주 전용" + (excludedCnt > 0 ? (" · 비보통주 " + excludedCnt.toLocaleString() + "개 제외") : " (ETF·채권·우선주·리츠 제외)") + "</span>");
        html.push("      <label class=\"inline-flex items-center gap-1.5 cursor-pointer text-slate-300\"><input type=\"checkbox\" data-action=\"toggle-complete\" " + (state.onlyCompleteData ? "checked" : "") + " class=\"rounded accent-emerald-400\" /><span>완전검증만</span></label>");
        html.push("    </div>");
        html.push("  </div>");

        var cards = [
          { k: "oneil", step: "1단계 · CAN SLIM", name: "윌리엄 오닐", sub: "실적이 폭발하는 시장 최강 주도주", rule: "EPS≥25% · 매출≥15% · ROE≥17% · RS≥80", cnt: cOneil, pipeStage: "1", ring: "ring-emerald-400 border-emerald-500/60 bg-emerald-950/35", badge: "text-emerald-300" },
          { k: "lynch", step: "2단계 · GARP", name: "피터 린치", sub: "망하지 않고 성장 대비 싼 알짜 기업", rule: "PEGY≤1.0 · 부채비율≤80%", cnt: cLynch, pipeStage: "2", ring: "ring-amber-400 border-amber-500/60 bg-amber-950/35", badge: "text-amber-300" },
          { k: "minervini", step: "3단계 · SEPA", name: "마크 미너비니", sub: "매집 완료 2단계 상승 초입주", rule: "50>150>200 정배열 · VCP 수렴", cnt: cMin, pipeStage: "3", ring: "ring-blue-400 border-blue-500/60 bg-blue-950/35", badge: "text-blue-300" },
          { k: "livermore", step: "4단계 · PIVOT", name: "제시 리버모어", sub: "피벗 저항선 거래량 돌파주", rule: "피벗 0~+10% · 거래량≥1.5x", cnt: cLiv, pipeStage: "4", ring: "ring-rose-400 border-rose-500/60 bg-rose-950/35", badge: "text-rose-300" },
          { k: "fisher", step: "가치 · PSR", name: "켄 피셔", sub: "매출 대비 싸게 팔리는 슈퍼 스톡", rule: "PSR≤1.5 · 부채≤40% · 순익률≥5%", cnt: countComboMatches(marketStocks, ["fisher"]), pipeStage: "F", ring: "ring-cyan-400 border-cyan-500/60 bg-cyan-950/35", badge: "text-cyan-300" }
        ];
        var isUniActive = state.filterMode === "COMBO"
          ? (!state.comboSelected.oneil && !state.comboSelected.lynch && !state.comboSelected.minervini && !state.comboSelected.livermore && !state.comboSelected.fisher && state.minCrowns === 0)
          : state.stageFilter === "ALL";

        html.push("  <div class=\"grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5\">");
        html.push("    <button type=\"button\" data-action=\"reset-universe\" class=\"text-left rounded-xl p-3.5 border transition-all flex flex-col justify-between " + (isUniActive ? "ring-2 ring-emerald-400 border-emerald-500/60 bg-emerald-950/25" : "bg-[#0B0F19]/85 border-[#1E293B] hover:border-slate-600") + "\">");
        html.push("      <div><span class=\"text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-800 text-emerald-300\">전종목 UNIVERSE</span><div class=\"text-sm font-extrabold text-white mt-2\">" + (state.market === "KR" ? "코스피·코스닥 보통주" : "미국 나스닥·S&amp;P 보통주") + "</div><div class=\"text-[11px] text-slate-400 mt-0.5\">검증 DB + 실시간 보완</div></div>");
        html.push("      <div class=\"mt-3 pt-2 border-t border-white/5 flex items-baseline justify-between tabular-nums\"><span class=\"text-[11px] text-slate-500\">보통주 대상</span><span class=\"text-xl font-extrabold text-white\">" + indexScoped.length.toLocaleString() + "<span class=\"text-xs font-normal text-slate-400 ml-0.5\">개</span></span></div>");
        html.push("    </button>");

        for (var ci = 0; ci < cards.length; ci++) {
          var c = cards[ci];
          var isCardActive = state.filterMode === "COMBO" ? state.comboSelected[c.k] : state.stageFilter === c.pipeStage;
          var pipeCnt = c.k === "fisher" ? c.cnt : indexScoped.filter(function (s) { return (s.pipelineStage || 0) >= Number(c.pipeStage); }).length;
          var displayCnt = state.filterMode === "COMBO" ? c.cnt : pipeCnt;
          var actionAttr = (state.filterMode === "COMBO" || c.k === "fisher") ? ("data-action=\"toggle-combo\" data-key=\"" + c.k + "\"") : ("data-action=\"set-stage\" data-stage=\"" + c.pipeStage + "\"");
          html.push("    <button type=\"button\" " + actionAttr + " class=\"text-left rounded-xl p-3.5 border transition-all flex flex-col justify-between " + (isCardActive ? ("ring-2 " + c.ring) : "bg-[#0B0F19]/85 border-[#1E293B] hover:border-slate-600") + "\">");
          html.push("      <div><div class=\"flex items-center gap-2.5\">" + getMasterAvatarSvg(c.k, "w-10 h-10") + "<div class=\"min-w-0 flex-1\"><div class=\"flex items-center justify-between gap-1\"><span class=\"text-[10px] font-bold " + c.badge + "\">" + c.step + "</span><span class=\"text-[10px] font-bold " + (isCardActive ? "text-emerald-300" : "text-slate-500") + "\">" + (isCardActive ? "✓" : "□") + "</span></div><div class=\"text-sm font-extrabold text-white truncate\">" + c.name + "</div></div></div><div class=\"text-[11px] text-slate-300 mt-2 leading-snug\">" + c.sub + "</div><div class=\"text-[10px] text-slate-500 mt-1\">" + c.rule + "</div></div>");
          html.push("      <div class=\"mt-2.5 pt-2 border-t border-white/5 flex items-baseline justify-between tabular-nums\"><span class=\"text-[11px] text-slate-500\">" + (state.filterMode === "COMBO" ? "단독 통과" : "누적 통과") + "</span><span class=\"text-lg font-extrabold text-white\">" + displayCnt.toLocaleString() + "<span class=\"text-xs font-normal text-slate-400 ml-0.5\">개</span></span></div>");
          html.push("    </button>");
        }
        html.push("  </div>");

        html.push(renderFisherBar());

        if (state.filterMode === "COMBO") {
          var pOR = countComboMatches(marketStocks, ["oneil", "livermore"]);
          var pMR = countComboMatches(marketStocks, ["minervini", "livermore"]);
          var pOL = countComboMatches(marketStocks, ["oneil", "lynch"]);
          var pOM = countComboMatches(marketStocks, ["oneil", "minervini"]);
          html.push("  <div class=\"flex flex-wrap items-center gap-1.5 pt-1 text-[11px]\">");
          html.push("    <span class=\"text-slate-500 font-bold mr-1\">원클릭 프리셋:</span>");
          html.push("    <button type=\"button\" data-action=\"apply-preset\" data-keys=\"fisher,minervini\" data-min=\"0\" class=\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-cyan-500/35 text-cyan-300\">🧾 켄피셔+미너비니 (" + countComboMatches(marketStocks, ["fisher", "minervini"]) + ")</button>");
          html.push("    <button type=\"button\" data-action=\"apply-preset\" data-keys=\"\" data-min=\"4\" class=\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-emerald-500/35 text-emerald-300 font-bold\">🏆 4관왕 (" + cCrown4 + ")</button>");
          html.push("    <button type=\"button\" data-action=\"apply-preset\" data-keys=\"\" data-min=\"3\" class=\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-200 font-bold\">🔥 3관왕↑ (" + cCrown3 + ")</button>");
          html.push("    <button type=\"button\" data-action=\"apply-preset\" data-keys=\"\" data-min=\"2\" class=\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-200 font-bold\">✨ 2관왕↑ (" + cCrown2 + ")</button>");
          html.push("    <button type=\"button\" data-action=\"apply-preset\" data-keys=\"oneil,livermore\" data-min=\"0\" class=\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-300\">⚡ 오닐+리버모어 (" + pOR + ")</button>");
          html.push("    <button type=\"button\" data-action=\"apply-preset\" data-keys=\"minervini,livermore\" data-min=\"0\" class=\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-300\">🎯 미너비니+리버모어 (" + pMR + ")</button>");
          html.push("    <button type=\"button\" data-action=\"apply-preset\" data-keys=\"oneil,lynch\" data-min=\"0\" class=\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-300\">💎 오닐+린치 (" + pOL + ")</button>");
          html.push("    <button type=\"button\" data-action=\"apply-preset\" data-keys=\"oneil,minervini\" data-min=\"0\" class=\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-300\">📈 오닐+미너비니 (" + pOM + ")</button>");
          html.push("  </div>");
        }
        html.push("</section>");

        // 4) 종목 리스트 테이블
        html.push("<section class=\"bg-[#131A2A] border border-[#1E293B] rounded-2xl overflow-hidden\">");
        html.push("  <div class=\"px-4 py-3 border-b border-[#1E293B] flex flex-wrap items-center justify-between gap-2 text-xs\">");
        html.push("    <div class=\"font-bold text-white\">검색 결과 <span class=\"text-emerald-400 tabular-nums\">" + filtered.length.toLocaleString() + "</span>개 보통주</div>");
        html.push("    <div class=\"text-slate-400\">종목을 클릭하면 5대 대가 정밀 진단 리포트가 열립니다.</div>");
        html.push("  </div>");
        if (state.loading && marketStocks.length === 0) {
          html.push("  <div class=\"p-10 text-center text-sm text-slate-400\">국내/미국 보통주 데이터를 불러와 검증 중입니다...</div>");
        } else if (filtered.length === 0) {
          html.push("  <div class=\"p-10 text-center text-sm text-slate-400\">선택한 조건에 해당하는 보통주가 없습니다.</div>");
        } else {
          var slice = filtered.slice(0, state.visibleLimit);
          html.push("  <div class=\"overflow-x-auto\">");
          html.push("    <table class=\"w-full text-left border-collapse text-xs\">");
          html.push("      <thead class=\"bg-[#0B0F19]/90 text-slate-400 border-b border-[#1E293B]\">");
          html.push("        <tr>");
          html.push("          <th class=\"px-4 py-3 cursor-pointer hover:text-white\" data-action=\"sort\" data-key=\"name\">종목</th>");
          html.push("          <th class=\"px-3 py-3 text-right cursor-pointer hover:text-white\" data-action=\"sort\" data-key=\"price\">현재가</th>");
          html.push("          <th class=\"px-3 py-3 text-center cursor-pointer hover:text-white\" data-action=\"sort\" data-key=\"passCount\">5대 대가 (오·린·미·리·켄)</th>");
          html.push("          <th class=\"px-3 py-3 text-right cursor-pointer hover:text-white\" data-action=\"sort\" data-key=\"rsRating\">RS</th>");
          html.push("          <th class=\"px-3 py-3 text-right cursor-pointer hover:text-white\" data-action=\"sort\" data-key=\"epsGrowthQ\">분기EPS</th>");
          html.push("          <th class=\"px-3 py-3 text-right cursor-pointer hover:text-white\" data-action=\"sort\" data-key=\"pegy\">PEGY</th>");
          html.push("          <th class=\"px-3 py-3 text-right cursor-pointer hover:text-white\" data-action=\"sort\" data-key=\"psr\">PSR</th>");
          html.push("          <th class=\"px-3 py-3 text-right cursor-pointer hover:text-white\" data-action=\"sort\" data-key=\"debtRatio\">부채비율</th>");
          html.push("          <th class=\"px-3 py-3 text-right cursor-pointer hover:text-white\" data-action=\"sort\" data-key=\"pivotGapPct\">피벗/거래량</th>");
          html.push("          <th class=\"px-3 py-3 text-center\">도구</th>");
          html.push("        </tr>");
          html.push("      </thead>");
          html.push("      <tbody class=\"divide-y divide-[#1E293B]/70\">");
          for (var ri = 0; ri < slice.length; ri++) {
            var s = slice[ri];
            var chgCls = isNum(s.changePct) && s.changePct >= 0 ? "text-emerald-400" : "text-rose-400";
            var st = s.statuses || {};
            html.push("        <tr class=\"hover:bg-slate-800/40 transition-colors cursor-pointer\" data-action=\"select-stock\" data-id=\"" + esc(s.id) + "\">");
            html.push("          <td class=\"px-4 py-3\"><div class=\"font-bold text-white\">" + esc(s.name) + "</div><div class=\"text-[11px] text-slate-400\">" + esc(s.ticker) + (s.indices && s.indices.length ? (" · " + esc(s.indices[0])) : "") + "</div></td>");
            html.push("          <td class=\"px-3 py-3 text-right tabular-nums\"><div class=\"font-bold text-white\">" + fmtPrice(s.price, s.market) + "</div><div class=\"text-[11px] font-semibold " + chgCls + "\">" + fmtPct(s.changePct, true) + "</div></td>");
            html.push("          <td class=\"px-3 py-3 text-center\"><div class=\"inline-flex items-center gap-1\">" + renderMiniDot(st.oneil, "오") + renderMiniDot(st.lynch, "린") + renderMiniDot(st.minervini, "미") + renderMiniDot(st.livermore, "리") + renderMiniDot(st.fisher, "켄") + "<span class=\"ml-1 font-extrabold tabular-nums " + ((s.passCount || 0) >= 3 ? "text-emerald-300" : "text-slate-300") + "\">" + (s.passCount || 0) + "/5</span></div></td>");
            html.push("          <td class=\"px-3 py-3 text-right tabular-nums font-bold " + (isNum(s.rsRating) && s.rsRating >= 80 ? "text-emerald-300" : "text-slate-300") + "\">" + (isNum(s.rsRating) ? Math.round(s.rsRating) : "N/A") + "</td>");
            html.push("          <td class=\"px-3 py-3 text-right tabular-nums\">" + fmtPct(s.epsGrowthQ, true) + "</td>");
            html.push("          <td class=\"px-3 py-3 text-right tabular-nums\">" + (isNum(s.pegy) ? s.pegy.toFixed(2) : "N/A") + "</td>");
            html.push("          <td class=\"px-3 py-3 text-right tabular-nums\">" + (isNum(s.psr) ? s.psr.toFixed(2) : "N/A") + "</td>");
            html.push("          <td class=\"px-3 py-3 text-right tabular-nums\">" + fmtPct(s.debtRatio, false) + "</td>");
            html.push("          <td class=\"px-3 py-3 text-right tabular-nums\"><div>" + fmtPct(s.pivotGapPct, true) + "</div><div class=\"text-[10px] text-slate-400\">" + (isNum(s.volRatio) ? (s.volRatio.toFixed(1) + "x") : "N/A") + "</div></td>");
            html.push("          <td class=\"px-3 py-3 text-center\"><button type=\"button\" data-action=\"open-stock-backtest\" data-ticker=\"" + esc(s.ticker) + "\" data-name=\"" + esc(s.name) + "\" data-market=\"" + esc(s.market) + "\" class=\"px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-300 text-[11px] font-bold\">백테스트</button></td>");
            html.push("        </tr>");
          }
          html.push("      </tbody>");
          html.push("    </table>");
          html.push("  </div>");
          if (filtered.length > state.visibleLimit) {
            html.push("  <div class=\"p-4 text-center border-t border-[#1E293B]\"><button type=\"button\" data-action=\"load-more\" class=\"px-5 py-2 rounded-xl bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-xs font-bold text-slate-200\">더 보기 (" + slice.length + " / " + filtered.length + ")</button></div>");
          }
        }
        html.push("</section>");
        root.innerHTML = html.join("\n");
        if (state.market === "US" && filtered.length > 0) {
          resolveVisibleUsKoNames(filtered.slice(0, state.visibleLimit));
        }
      }

      async function loadMarket(market, fresh) {
        state.loading = true;
        state.errorBanner = "";
        renderMain();
        try {
          var res = await fetch("/api/all-stocks?market=" + encodeURIComponent(market) + (fresh ? "&fresh=1" : ""));
          var json = await res.json();
          if (!json || !json.ok || !json.verifiedDb || !Array.isArray(json.verifiedDb.stocks)) {
            state.stocksByMarket[market] = [];
            state.errorBanner = "종목 데이터를 불러오지 못했습니다 (" + ((json && json.dbError) || "응답 없음") + ").";
          } else {
            if (market === "US") applyCachedUsKoNames(json.verifiedDb.stocks);
            state.stocksByMarket[market] = json.verifiedDb.stocks;
            decorateAll(market);
            state.metaByMarket[market] = {
              updatedAt: json.verifiedDb.updatedAt || json.fetchedAt || "",
              source: json.source || "",
              excludedNonCommon: json.excludedNonCommon || 0
            };
          }
        } catch (err) {
          state.errorBanner = "네트워크 오류: " + String(err.message || err);
        } finally {
          state.loading = false;
          renderMain();
        }
      }

      function renderSearchDropdown(q) {
        var dd = document.getElementById("search-dropdown");
        if (!dd) return;
        var query = String(q || "").trim().toUpperCase();
        if (!query) { dd.classList.add("hidden"); dd.innerHTML = ""; return; }
        var all = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
        var hits = all.filter(function (s) {
          return s.ticker.toUpperCase().indexOf(query) !== -1 || s.name.toUpperCase().indexOf(query) !== -1 || (s.engName && s.engName.toUpperCase().indexOf(query) !== -1);
        }).slice(0, 8);
        if (hits.length === 0) { dd.classList.add("hidden"); dd.innerHTML = ""; return; }
        dd.innerHTML = hits.map(function (s) {
          return "<button type=\"button\" data-action=\"pick-search\" data-id=\"" + esc(s.id) + "\" class=\"w-full px-4 py-2.5 text-left text-xs hover:bg-slate-800 flex items-center justify-between border-b border-[#1E293B] last:border-b-0\"><span><strong class=\"text-white\">" + esc(s.name) + "</strong> <span class=\"text-slate-400 ml-1\">" + esc(s.ticker) + " · " + esc(s.market) + "</span></span><span class=\"text-emerald-300 font-bold\">" + (s.passCount || 0) + "/5관왕</span></button>";
        }).join("");
        dd.classList.remove("hidden");
      }

      async function handleSearchSubmit() {
        var inp = document.getElementById("global-search-input");
        var q = inp ? inp.value.trim() : "";
        if (!q) return;
        var dd = document.getElementById("search-dropdown");
        if (dd) dd.classList.add("hidden");
        var all = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
        var up = q.toUpperCase();
        var local = all.find(function (s) { return s.ticker.toUpperCase() === up || s.name.toUpperCase() === up; }) || all.find(function (s) { return s.name.toUpperCase().indexOf(up) !== -1 || s.ticker.toUpperCase().indexOf(up) !== -1; });
        if (local) { state.selectedStock = local; renderMain(); return; }
        try {
          var res = await fetch("/api/stock?q=" + encodeURIComponent(q));
          var json = await res.json();
          if (json && json.ticker) { state.selectedStock = decorate(json); renderMain(); }
          else { state.errorBanner = (json && json.error) || "해당 종목을 찾지 못했습니다."; renderMain(); }
        } catch (err) {
          state.errorBanner = "검색 오류: " + String(err.message || err);
          renderMain();
        }
      }

      var MASTER_BT_SPECS = [
        {
          id: "oneil", name: "윌리엄 오닐", tag: "CAN SLIM · 역피라미드",
          buyRule: "매수: 12.5% 진입 → +2.5%시 +7.5% → +5%시 +5% (최대 25%)",
          sellRule: "청산: -8% 손절 · +25% 익절 (3주내 +20%시 8주 보유 후 50일선)",
          ring: "border-emerald-500/80 ring-2 ring-emerald-400/60 bg-emerald-950/20",
          badgeCls: "text-emerald-300"
        },
        {
          id: "lynch", name: "피터 린치", tag: "GARP · 확신 분할",
          buyRule: "매수: 15% 진입 → 200일선 위 -5% 눌림/또는 +8%시 +10% (최대 25%)",
          sellRule: "청산: 기계적 % 손절 없음 · 200일 장기 추세선 이탈까지 보유",
          ring: "border-amber-500/80 ring-2 ring-amber-400/60 bg-amber-950/20",
          badgeCls: "text-amber-300"
        },
        {
          id: "minervini", name: "마크 미너비니", tag: "SEPA · 2단 파일럿",
          buyRule: "매수: 12.5% 파일럿 진입 → +4% 상승 확인 시 +12.5% 불타기 (최대 25%)",
          sellRule: "청산: -7% 타이트 손절 · +15%시 본절(0%) 보호 · 20일선 이탈",
          ring: "border-blue-500/80 ring-2 ring-blue-400/60 bg-blue-950/20",
          badgeCls: "text-blue-300"
        },
        {
          id: "livermore", name: "제시 리버모어", tag: "원전 3단 프로빙",
          buyRule: "매수: 5% 정찰병 → +3%시 +10% → +7%시 +10% 불타기 (최대 25%)",
          sellRule: "청산: -10% 엄격 손절 · 고점 원데이 리버설 또는 50일선 이탈",
          ring: "border-rose-500/80 ring-2 ring-rose-400/60 bg-rose-950/20",
          badgeCls: "text-rose-300"
        }
      ];

      var BT_STRATEGY_LIST = [
        { key: "PIPE3", label: "1·2·3단계 순차 통과 (오닐+린치+미너비니)" },
        { key: "PIPE4", label: "1·2·3·4단계 전부 통과 (오·린·미·리)" },
        { key: "ONEIL_LYNCH", label: "1·2단계 통과 (오닐+린치)" },
        { key: "CROWN3", label: "3관왕 이상 (자유조합)" },
        { key: "CROWN2", label: "2관왕 이상 (자유조합)" },
        { key: "FISHER", label: "켄 피셔 통과 종목" },
        { key: "CURRENT", label: "현재 화면 필터 종목" }
      ];

      function getBacktestStrategyStocks(market, strategyKey) {
        var base = state.stocksByMarket[market] || [];
        var list = [];
        if (strategyKey === "PIPE4") {
          list = base.filter(function (s) { return (s.pipelineStage || 0) === 4; });
        } else if (strategyKey === "PIPE3") {
          list = base.filter(function (s) { return (s.pipelineStage || 0) >= 3; });
        } else if (strategyKey === "ONEIL_LYNCH") {
          list = base.filter(function (s) { return (s.pipelineStage || 0) >= 2; });
        } else if (strategyKey === "FISHER") {
          list = base.filter(function (s) { return s.statuses && s.statuses.fisher === "PASS"; });
        } else if (strategyKey === "CROWN3") {
          list = base.filter(function (s) { return (s.passCount || 0) >= 3; });
        } else if (strategyKey === "CROWN2") {
          list = base.filter(function (s) { return (s.passCount || 0) >= 2; });
        } else {
          list = market === state.market ? getFilteredStocks(base) : base.slice();
        }
        list.sort(function (a, b) {
          return ((b.passCount || 0) - (a.passCount || 0)) || ((b.rsRating || 0) - (a.rsRating || 0)) || ((b.marketCap || 0) - (a.marketCap || 0));
        });
        return list;
      }

      function calcSmaAt(bars, idx, period) {
        if (idx < period - 1) return null;
        var sum = 0;
        for (var i = idx - period + 1; i <= idx; i++) sum += bars[i].close;
        return sum / period;
      }

      function calcAvgVolAt(bars, idx, period) {
        if (idx < period) return null;
        var sum = 0;
        for (var i = idx - period; i < idx; i++) sum += (bars[i].volume || 0);
        return sum / period;
      }

      function calcPrevHighAt(bars, idx, period) {
        if (idx < period) return null;
        var hi = 0;
        for (var i = idx - period; i < idx; i++) {
          if (bars[i].high > hi) hi = bars[i].high;
        }
        return hi;
      }

      // 백테스트 검증 기간: 마지막 일봉 기준 최근 3년 (그 이전 구간은 200일선 등 이평선 준비용)
      function getTestStartDate(lastDate) {
        var d = new Date(String(lastDate) + "T00:00:00Z");
        if (isNaN(d.getTime())) return "";
        d.setUTCFullYear(d.getUTCFullYear() - 3);
        return d.toISOString().slice(0, 10);
      }

      function getSimStartIdx(bars, testStartDate) {
        var idx = bars.length > 210 ? 200 : 55;
        while (idx < bars.length && testStartDate && bars[idx].date < testStartDate) idx++;
        return idx;
      }

      // 종목 1개에 대가별 원전 매매 규칙을 적용해 "매매 계획"(분할 매수 체결일·가격·비중, 청산일·가격)을 만든다.
      // 실제 자금 배분(여러 종목 동시 보유, 현금 한도)은 runMasterPortfolio에서 계좌 단위로 처리한다.
      // 같은 날에는 장중 손절·청산을 먼저 판정하고, 살아남은 경우에만 종가에 추가 매수(불타기)한다.
      function simulateMasterOnBars(masterId, stockInfo, bars, testStartDate) {
        var trades = [];
        if (!Array.isArray(bars) || bars.length < 80) return trades;
        var startIdx = getSimStartIdx(bars, testStartDate);
        var pos = null;
        var cooldownUntil = -1;

        function addFill(i, w) {
          var px = bars[i].close;
          pos.avgPrice = (pos.avgPrice * pos.weight + px * w) / (pos.weight + w);
          pos.weight += w;
          pos.fills.push({ date: bars[i].date, price: px, w: w });
        }
        function closePos(i, px, reason) {
          trades.push({ ticker: stockInfo.ticker, name: stockInfo.name, entryDate: pos.entryDate, exitDate: bars[i].date, exitPx: px, fills: pos.fills, planWeight: pos.weight, reason: reason, open: false });
          pos = null;
          cooldownUntil = i + 5;
        }
        // 손절가는 갭하락으로 시가가 더 낮으면 시가에 체결, 목표가는 갭상승이면 시가에 체결
        function stopPx(bar, px) { return isNum(bar.open) && bar.open > 0 ? Math.min(px, bar.open) : px; }
        function targetPx(bar, px) { return isNum(bar.open) && bar.open > 0 ? Math.max(px, bar.open) : px; }

        for (var i = startIdx; i < bars.length; i++) {
          var bar = bars[i];
          var sma20 = calcSmaAt(bars, i, 20);
          var sma50 = calcSmaAt(bars, i, 50);
          var sma200 = calcSmaAt(bars, i, 200);
          var avgVol20 = calcAvgVolAt(bars, i, 20);
          var prevHigh20 = calcPrevHighAt(bars, i, 20);
          var close = bar.close;

          if (!pos) {
            if (i < cooldownUntil) continue;
            var aboveTrend = sma50 !== null && close > sma50 && (sma200 === null || close > sma200);
            if (!aboveTrend) continue;
            var isBreakout = prevHigh20 !== null && close >= prevHigh20 * 0.995;
            var volSurge = avgVol20 !== null && avgVol20 > 0 ? (bar.volume >= avgVol20 * 1.25) : true;
            var initW = 0;
            if (masterId === "lynch") {
              if (sma200 !== null && close > sma200 && close > sma50 && isBreakout) initW = 0.15;
            } else if (isBreakout && volSurge) {
              initW = masterId === "livermore" ? 0.05 : 0.125;
            }
            if (initW > 0) {
              pos = { entryIdx: i, entryDate: bar.date, avgPrice: close, weight: initW, stage: 1, peak: close, added: false, hold8w: false, beProtect: false, fills: [{ date: bar.date, price: close, w: initW }] };
            }
            continue;
          }

          if (bar.high > pos.peak) pos.peak = bar.high;
          var heldDays = i - pos.entryIdx;
          var currRet = (close - pos.avgPrice) / pos.avgPrice;
          var lowRet = (bar.low - pos.avgPrice) / pos.avgPrice;
          var highRet = (bar.high - pos.avgPrice) / pos.avgPrice;

          if (masterId === "oneil") {
            if (heldDays <= 15 && highRet >= 0.20) pos.hold8w = true;
            if (lowRet <= -0.08) { closePos(i, stopPx(bar, pos.avgPrice * 0.92), "-8% 손절"); continue; }
            if (!pos.hold8w && highRet >= 0.25) { closePos(i, targetPx(bar, pos.avgPrice * 1.25), "+25% 목표익절"); continue; }
            if (pos.hold8w && heldDays >= 40 && sma50 !== null && close < sma50) { closePos(i, close, "8주보유 후 50일선 이탈"); continue; }
            if (pos.stage === 1 && currRet >= 0.025) { addFill(i, 0.075); pos.stage = 2; }
            else if (pos.stage === 2 && currRet >= 0.05) { addFill(i, 0.05); pos.stage = 3; }
          } else if (masterId === "lynch") {
            if (sma200 !== null && close < sma200 && heldDays >= 5) { closePos(i, close, "200일선 이탈"); continue; }
            if (!pos.added && sma200 !== null && close > sma200 && (currRet <= -0.05 || currRet >= 0.08)) { addFill(i, 0.10); pos.added = true; }
          } else if (masterId === "minervini") {
            if (highRet >= 0.15) pos.beProtect = true;
            if (lowRet <= -0.07) { closePos(i, stopPx(bar, pos.avgPrice * 0.93), "-7% 손절"); continue; }
            if (pos.beProtect && lowRet <= 0) { closePos(i, stopPx(bar, pos.avgPrice), "본절(0%) 보호"); continue; }
            if (heldDays >= 5 && sma20 !== null && close < sma20) { closePos(i, close, "20일선 이탈"); continue; }
            if (pos.stage === 1 && currRet >= 0.04) { addFill(i, 0.125); pos.stage = 2; }
          } else {
            var prevBar = bars[i - 1];
            var oneDayRev = heldDays >= 5 && bar.high >= pos.peak * 0.99 && prevBar && close < prevBar.low && avgVol20 !== null && bar.volume >= avgVol20 * 1.6;
            if (lowRet <= -0.10) { closePos(i, stopPx(bar, pos.avgPrice * 0.90), "-10% 손절"); continue; }
            if (oneDayRev) { closePos(i, close, "원데이 리버설"); continue; }
            if (heldDays >= 5 && sma50 !== null && close < sma50) { closePos(i, close, "50일선 이탈"); continue; }
            if (pos.stage === 1 && currRet >= 0.03) { addFill(i, 0.10); pos.stage = 2; }
            else if (pos.stage === 2 && currRet >= 0.07) { addFill(i, 0.10); pos.stage = 3; }
          }
        }

        if (pos) {
          var lastBar = bars[bars.length - 1];
          trades.push({ ticker: stockInfo.ticker, name: stockInfo.name, entryDate: pos.entryDate, exitDate: lastBar.date, exitPx: lastBar.close, fills: pos.fills, planWeight: pos.weight, reason: "보유중(평가)", open: true });
        }
        return trades;
      }

      // 실제 계좌처럼 원금 100% 안에서만 매매(레버리지 없음)한다.
      // - 비중(12.5% 등)은 그날 계좌 평가금액 기준, 현금이 부족하면 남은 현금만큼만 체결
      // - 같은 날은 청산을 먼저 처리해 확보한 현금으로 신규·추가 매수
      // - 매일 종가로 계좌를 평가해 누적 수익률과 최대 낙폭(MDD)을 계산
      function runMasterPortfolio(plans, barsByTicker, testStartDate) {
        var closeByTicker = {};
        var dateSet = {};
        for (var tk in barsByTicker) {
          var m = {};
          var bs = barsByTicker[tk];
          var simStart = bs[getSimStartIdx(bs, testStartDate)];
          for (var b = 0; b < bs.length; b++) {
            m[bs[b].date] = bs[b].close;
            if (simStart && bs[b].date >= simStart.date) dateSet[bs[b].date] = true;
          }
          closeByTicker[tk] = m;
        }
        var dates = Object.keys(dateSet).sort();

        var fillsByDate = {};
        var exitsByDate = {};
        for (var p = 0; p < plans.length; p++) {
          var pl = plans[p];
          pl.idx = p;
          for (var f = 0; f < pl.fills.length; f++) {
            var fd = pl.fills[f].date;
            (fillsByDate[fd] = fillsByDate[fd] || []).push({ plan: pl, fill: pl.fills[f], first: f === 0 });
          }
          if (!pl.open) (exitsByDate[pl.exitDate] = exitsByDate[pl.exitDate] || []).push(pl);
        }

        var cash = 1;
        var equity = 1;
        var peak = 1;
        var mdd = 0;
        var holdings = {};
        var lastClose = {};
        var executed = [];
        var skipped = 0;

        for (var d = 0; d < dates.length; d++) {
          var dt = dates[d];
          for (var t2 in closeByTicker) {
            if (closeByTicker[t2][dt] !== undefined) lastClose[t2] = closeByTicker[t2][dt];
          }
          var exits = exitsByDate[dt] || [];
          for (var e = 0; e < exits.length; e++) {
            var h = holdings[exits[e].idx];
            if (!h) continue;
            h.exitValue = h.shares * exits[e].exitPx;
            cash += h.exitValue;
            executed.push(h);
            delete holdings[exits[e].idx];
          }
          var fills = fillsByDate[dt] || [];
          for (var q = 0; q < fills.length; q++) {
            var ev = fills[q];
            var hh = holdings[ev.plan.idx];
            if (!ev.first && !hh) continue;
            var amount = Math.min(ev.fill.w * equity, cash);
            if (amount < equity * 0.005) {
              if (ev.first) skipped++;
              continue;
            }
            if (!hh) {
              hh = { plan: ev.plan, shares: 0, cost: 0, entryEquity: equity };
              holdings[ev.plan.idx] = hh;
            }
            hh.shares += amount / ev.fill.price;
            hh.cost += amount;
            cash -= amount;
          }
          var mv = 0;
          for (var hk in holdings) {
            var hd = holdings[hk];
            var lc = lastClose[hd.plan.ticker];
            mv += isNum(lc) ? hd.shares * lc : hd.cost;
          }
          equity = cash + mv;
          if (equity > peak) peak = equity;
          var ddv = ((equity - peak) / peak) * 100;
          if (ddv < mdd) mdd = ddv;
        }
        for (var hk2 in holdings) {
          var ho = holdings[hk2];
          var lc2 = lastClose[ho.plan.ticker];
          ho.exitValue = ho.shares * (isNum(lc2) ? lc2 : ho.plan.exitPx);
          executed.push(ho);
        }

        var trades = executed.map(function (x) {
          return {
            ticker: x.plan.ticker,
            name: x.plan.name,
            entryDate: x.plan.entryDate,
            exitDate: x.plan.exitDate,
            weight: x.entryEquity > 0 ? x.cost / x.entryEquity : 0,
            rawRetPct: x.cost > 0 ? (x.exitValue / x.cost - 1) * 100 : 0,
            reason: x.plan.reason
          };
        });
        trades.sort(function (a, b) { return String(b.exitDate).localeCompare(String(a.exitDate)); });

        var wins = 0;
        var losses = 0;
        var sumWin = 0;
        var sumLoss = 0;
        var sumRaw = 0;
        for (var i = 0; i < trades.length; i++) {
          var r = trades[i].rawRetPct;
          sumRaw += r;
          if (r > 0) { wins++; sumWin += r; } else { losses++; sumLoss += Math.abs(r); }
        }
        var total = trades.length;
        var avgWin = wins > 0 ? sumWin / wins : 0;
        var avgLoss = losses > 0 ? sumLoss / losses : 0;
        var startDate = dates.length ? dates[0] : "";
        var endDate = dates.length ? dates[dates.length - 1] : "";
        var years = startDate && endDate ? (new Date(endDate + "T00:00:00Z") - new Date(startDate + "T00:00:00Z")) / (365.25 * 86400000) : 0;
        return {
          totalReturnPct: (equity - 1) * 100,
          cagr: years >= 0.5 && equity > 0 ? (Math.pow(equity, 1 / years) - 1) * 100 : null,
          winRate: total > 0 ? (wins / total) * 100 : 0,
          profitFactor: avgLoss > 0 ? (avgWin / avgLoss) : (wins > 0 ? 9.99 : 0),
          mdd: mdd,
          wins: wins,
          losses: losses,
          avgRet: total > 0 ? (sumRaw / total) : 0,
          skipped: skipped,
          startDate: startDate,
          endDate: endDate,
          trades: trades
        };
      }

      // 비교 기준: 같은 종목들을 검증 시작일에 같은 비중으로 사서 끝까지 들고 있었을 때의 수익률
      function calcBuyHoldBenchmark(barsByTicker, testStartDate) {
        var rets = [];
        for (var tk in barsByTicker) {
          var bs = barsByTicker[tk];
          var first = bs[getSimStartIdx(bs, testStartDate)];
          var last = bs[bs.length - 1];
          if (first && last && first.close > 0) rets.push(last.close / first.close - 1);
        }
        if (rets.length === 0) return null;
        var s = 0;
        for (var k = 0; k < rets.length; k++) s += rets[k];
        return (s / rets.length) * 100;
      }

      async function executeBacktest() {
        var bt = state.backtest;
        var runId = (bt.runId || 0) + 1;
        bt.runId = runId;
        function isStale() { return state.backtest.runId !== runId; }
        bt.loading = true;
        bt.error = "";
        bt.result = null;
        bt.progressText = "대상 종목 확인 중...";
        renderBacktestModal();

        try {
          if (bt.mode === "PORTFOLIO" && (state.stocksByMarket[bt.market] || []).length === 0) {
            bt.progressText = (bt.market === "KR" ? "국내" : "미국") + " 전종목 데이터 불러오는 중...";
            renderBacktestModal();
            await loadMarket(bt.market, false);
            if (isStale()) return;
          }

          var targets = [];
          var titleLabel = "";
          if (bt.mode === "SINGLE") {
            var tk = String(bt.ticker || "").trim().toUpperCase();
            if (!tk) {
              bt.error = "백테스트할 종목 티커를 입력해 주세요.";
              return;
            }
            targets = [{ ticker: tk, name: bt.name || tk, market: bt.market }];
            titleLabel = (bt.name || tk) + " (" + bt.market + ") — 단일 종목 4대 대가 비교";
          } else {
            var matched = getBacktestStrategyStocks(bt.market, bt.strategyKey);
            var stratObj = BT_STRATEGY_LIST.find(function (x) { return x.key === bt.strategyKey; });
            if (matched.length === 0) {
              bt.error = "현재 " + (bt.market === "KR" ? "국내" : "미국") + " 시장에서 [" + (stratObj ? stratObj.label : bt.strategyKey) + "] 조건을 충족하는 종목이 0개입니다. 다른 단계(예: 1·2·3단계 순차 통과)를 선택해 검증해 보세요.";
              return;
            }
            targets = matched.slice(0, bt.sampleLimit || 20);
            titleLabel = (stratObj ? stratObj.label : bt.strategyKey) + " — 4대 투자 대가별 수익률 비교";
          }

          var loaded = [];
          var maxDate = "";
          var batchSize = 5;
          for (var i = 0; i < targets.length; i += batchSize) {
            var chunk = targets.slice(i, i + batchSize);
            bt.progressText = "3년 일봉 실측 중 (" + Math.min(i + chunk.length, targets.length) + " / " + targets.length + "종목)...";
            renderBacktestModal();

            var responses = await Promise.all(chunk.map(async function (st) {
              try {
                var res = await fetch("/api/backtest-candles?market=" + encodeURIComponent(st.market || bt.market) + "&ticker=" + encodeURIComponent(st.ticker));
                if (!res.ok) return { stock: st, bars: [] };
                var j = await res.json();
                return { stock: st, bars: Array.isArray(j && j.bars) ? j.bars : [] };
              } catch (e) {
                return { stock: st, bars: [] };
              }
            }));
            if (isStale()) return;

            for (var r = 0; r < responses.length; r++) {
              var item = responses[r];
              if (!item.bars || item.bars.length < 80) continue;
              loaded.push(item);
              var lastD = item.bars[item.bars.length - 1].date;
              if (!maxDate || lastD > maxDate) maxDate = lastD;
            }
          }

          if (loaded.length === 0) {
            bt.error = "일봉 데이터를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.";
            return;
          }

          var testStart = getTestStartDate(maxDate);
          var barsByTicker = {};
          for (var li = 0; li < loaded.length; li++) barsByTicker[loaded[li].stock.ticker] = loaded[li].bars;

          var masters = {};
          var bestId = "oneil";
          var bestRet = -999999;
          for (var k = 0; k < MASTER_BT_SPECS.length; k++) {
            var id = MASTER_BT_SPECS[k].id;
            var plans = [];
            for (var si = 0; si < loaded.length; si++) {
              var trs = simulateMasterOnBars(id, loaded[si].stock, loaded[si].bars, testStart);
              for (var ti = 0; ti < trs.length; ti++) plans.push(trs[ti]);
            }
            var summary = runMasterPortfolio(plans, barsByTicker, testStart);
            masters[id] = summary;
            if (summary.totalReturnPct > bestRet) {
              bestRet = summary.totalReturnPct;
              bestId = id;
            }
          }

          var anyM = masters[MASTER_BT_SPECS[0].id];
          bt.result = {
            market: bt.market,
            title: titleLabel,
            period: (anyM.startDate || testStart).replace(/-/g, ".") + " ~ " + (anyM.endDate || maxDate).replace(/-/g, "."),
            measuredCount: loaded.length,
            benchmarkPct: calcBuyHoldBenchmark(barsByTicker, testStart),
            bestId: bestId,
            masters: masters
          };
        } catch (err) {
          if (!isStale()) bt.error = "백테스트 오류: " + String(err.message || err);
        } finally {
          if (!isStale()) {
            bt.loading = false;
            bt.progressText = "";
            renderBacktestModal();
          }
        }
      }

      function renderBacktestModal() {
        var root = document.getElementById("backtest-modal-root");
        if (!root) return;
        var bt = state.backtest;
        if (!bt.open) {
          root.classList.add("hidden");
          root.style.display = "none";
          root.innerHTML = "";
          return;
        }
        root.classList.remove("hidden");
        root.style.display = "flex";

        try {
        var html = [];
        html.push("<div class=\"w-full max-w-6xl bg-[#0F1624] border border-[#1E293B] rounded-2xl shadow-2xl overflow-hidden my-auto\">");
        html.push("  <div class=\"px-5 py-4 border-b border-[#1E293B] flex flex-wrap items-center justify-between gap-3 bg-[#131A2A]\">");
        html.push("    <div>");
        html.push("      <h2 class=\"text-base sm:text-lg font-extrabold text-white\">🏆 4대 투자 대가별 3년 복리 수익률 비교 백테스터</h2>");
        html.push("      <p class=\"text-[11px] text-slate-400 mt-0.5\">3단계 순차 통과 · 4단계 전부 통과(4관왕) 전략 종목군 및 개별 종목을 최근 3년 실제 일봉으로, 실제 계좌처럼(원금 100%·레버리지 없음) 검증합니다.</p>");
        html.push("    </div>");
        html.push("    <div class=\"flex items-center gap-2\">");
        html.push("      <div class=\"inline-flex p-1 rounded-xl bg-[#0B0F19] border border-[#1E293B] text-xs\">");
        html.push("        <button type=\"button\" data-action=\"set-bt-mode\" data-mode=\"PORTFOLIO\" class=\"px-3 py-1 rounded-lg font-bold " + (bt.mode === "PORTFOLIO" ? "bg-amber-500 text-[#0B0F19]" : "text-slate-400 hover:text-white") + "\">전략 종목군 비교</button>");
        html.push("        <button type=\"button\" data-action=\"set-bt-mode\" data-mode=\"SINGLE\" class=\"px-3 py-1 rounded-lg font-bold " + (bt.mode === "SINGLE" ? "bg-amber-500 text-[#0B0F19]" : "text-slate-400 hover:text-white") + "\">개별 종목 비교</button>");
        html.push("      </div>");
        html.push("      <button type=\"button\" data-action=\"close-backtest\" class=\"px-3 py-1.5 rounded-xl text-xs font-bold bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-300\">✕ 닫기</button>");
        html.push("    </div>");
        html.push("  </div>");

        html.push("  <div class=\"p-5 space-y-4 max-h-[82vh] overflow-y-auto\">");
        html.push("    <div class=\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-4 space-y-3\">");
        html.push("      <div class=\"flex flex-wrap items-center justify-between gap-2\">");
        html.push("        <div class=\"inline-flex p-1 rounded-xl bg-[#0B0F19] border border-[#1E293B] text-xs\">");
        html.push("          <button type=\"button\" data-action=\"set-bt-market\" data-market=\"KR\" class=\"px-3 py-1.5 rounded-lg font-bold " + (bt.market === "KR" ? "bg-blue-600 text-white" : "text-slate-400 hover:text-white") + "\">KR 국내</button>");
        html.push("          <button type=\"button\" data-action=\"set-bt-market\" data-market=\"US\" class=\"px-3 py-1.5 rounded-lg font-bold " + (bt.market === "US" ? "bg-emerald-500 text-[#0B0F19]" : "text-slate-400 hover:text-white") + "\">US 미국</button>");
        html.push("        </div>");
        if (bt.mode === "PORTFOLIO") {
          html.push("        <div class=\"flex flex-wrap items-center gap-2 text-xs\">");
          html.push("          <label class=\"text-slate-400\">실측 상한</label>");
          html.push("          <select data-action=\"bt-limit-select\" class=\"px-2.5 py-1.5 rounded-lg bg-[#0B0F19] border border-[#1E293B] text-slate-200 font-semibold\">");
          html.push("            <option value=\"10\" " + (bt.sampleLimit === 10 ? "selected" : "") + ">상위 10종목</option>");
          html.push("            <option value=\"20\" " + (bt.sampleLimit === 20 ? "selected" : "") + ">상위 20종목</option>");
          html.push("            <option value=\"30\" " + (bt.sampleLimit === 30 ? "selected" : "") + ">상위 30종목</option>");
          html.push("          </select>");
          html.push("          <button type=\"button\" data-action=\"run-backtest\" class=\"px-4 py-1.5 rounded-lg font-extrabold bg-amber-500 hover:bg-amber-400 text-[#0B0F19]\">▶ 3년 실측 실행</button>");
          html.push("        </div>");
        } else {
          html.push("        <div class=\"flex flex-wrap items-center gap-2 text-xs flex-1 justify-end\">");
          html.push("          <input type=\"text\" data-action=\"bt-ticker-input\" value=\"" + esc(bt.ticker) + "\" placeholder=\"티커 입력 (예: 005930, NVDA)\" class=\"px-3 py-1.5 rounded-lg bg-[#0B0F19] border border-[#1E293B] text-white w-48 outline-none focus:border-amber-400\" />");
          html.push("          <button type=\"button\" data-action=\"run-backtest\" class=\"px-4 py-1.5 rounded-lg font-extrabold bg-amber-500 hover:bg-amber-400 text-[#0B0F19]\">▶ 3년 실측 실행</button>");
          html.push("        </div>");
        }
        html.push("      </div>");

        if (bt.mode === "PORTFOLIO") {
          html.push("      <div class=\"flex flex-wrap items-center gap-1.5\">");
          for (var si = 0; si < BT_STRATEGY_LIST.length; si++) {
            var stItem = BT_STRATEGY_LIST[si];
            var cnt = getBacktestStrategyStocks(bt.market, stItem.key).length;
            var isSel = bt.strategyKey === stItem.key;
            var highlight = (stItem.key === "PIPE3" || stItem.key === "PIPE4");
            var cls = isSel ? "bg-emerald-500 text-[#0B0F19] border-emerald-400" : (highlight ? "bg-[#0B0F19] text-emerald-300 border-emerald-500/40 hover:bg-slate-800" : "bg-[#0B0F19] text-slate-300 border-[#1E293B] hover:bg-slate-800");
            html.push("        <button type=\"button\" data-action=\"set-bt-strategy\" data-strategy=\"" + stItem.key + "\" class=\"px-3 py-1.5 rounded-xl text-xs font-bold border transition-colors " + cls + "\">" + esc(stItem.label) + " (" + cnt + ")</button>");
          }
          html.push("      </div>");
        }
        html.push("    </div>");

        if (bt.loading) {
          html.push("    <div class=\"p-10 text-center bg-[#131A2A] border border-[#1E293B] rounded-xl text-sm text-amber-300 font-bold\">⏳ " + esc(bt.progressText || "3년 일봉 시뮬레이션 실행 중...") + "</div>");
        } else if (bt.error) {
          html.push("    <div class=\"p-5 bg-rose-950/40 border border-rose-500/40 rounded-xl text-xs sm:text-sm text-rose-200\">⚠ " + esc(bt.error) + "</div>");
        } else if (bt.result) {
          var res = bt.result;
          html.push("    <div class=\"flex flex-wrap items-center justify-between gap-2\">");
          html.push("      <div class=\"text-sm font-extrabold text-white\">🏆 " + esc(res.title) + " <span class=\"text-xs font-normal text-slate-400\">(카드 클릭 시 상세 내역)</span></div>");
          html.push("      <div class=\"flex items-center gap-2 text-xs\">");
          html.push("        <span class=\"px-2.5 py-1 rounded-lg bg-[#131A2A] border border-blue-500/40 text-blue-200 font-semibold\">📅 검증 기간: " + esc(res.period) + "</span>");
          if (isNum(res.benchmarkPct)) html.push("        <span class=\"px-2.5 py-1 rounded-lg bg-[#131A2A] border border-[#1E293B] text-slate-200 font-semibold\">비교: 같은 종목 단순 보유 " + fmtPct(res.benchmarkPct, true) + "</span>");
          html.push("        <span class=\"text-slate-400\">" + res.measuredCount + "종목 실측</span>");
          html.push("      </div>");
          html.push("    </div>");
          html.push("    <div class=\"px-4 py-3 rounded-xl bg-[#131A2A] border border-[#1E293B] text-[11px] text-slate-300 leading-relaxed space-y-1\">");
          html.push("      <div>📐 <strong class=\"text-white\">계산 방식</strong>: 원금 100%를 실제 계좌처럼 나눠 쓰며(레버리지 없음), 여러 종목을 동시에 보유한 상태를 매일 종가로 평가해 누적 수익률과 최대 낙폭(MDD)을 계산합니다. 현금이 부족한 날의 신규 매수 신호는 건너뛰고, 손절이 갭하락으로 시가에 걸리면 시가로 체결합니다.</div>");
          html.push("      <div class=\"text-amber-300\">⚠ 오늘 4대 대가 조건을 통과한 종목으로 과거 3년을 검증하므로, 실제 투자 성과보다 좋게 나올 수 있습니다(사후 선택 편향). 대가끼리의 상대 비교와 \"단순 보유\" 대비 차이 위주로 참고하세요.</div>");
          html.push("    </div>");

          html.push("    <div class=\"grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3\">");
          for (var mi = 0; mi < MASTER_BT_SPECS.length; mi++) {
            var spec = MASTER_BT_SPECS[mi];
            var mStat = res.masters[spec.id];
            var isPicked = bt.selectedMaster === spec.id;
            var isBest = res.bestId === spec.id;
            var retCls = mStat.totalReturnPct >= 0 ? "text-emerald-400" : "text-rose-400";
            html.push("      <button type=\"button\" data-action=\"select-bt-master\" data-master=\"" + spec.id + "\" class=\"text-left rounded-2xl p-4 border transition-all flex flex-col justify-between " + (isPicked ? spec.ring : "bg-[#131A2A] border-[#1E293B] hover:border-slate-600") + "\">");
            html.push("        <div class=\"space-y-2.5\">");
            html.push("          <div class=\"flex items-start justify-between gap-2\">");
            html.push("            <div class=\"flex items-center gap-2.5\">" + getMasterAvatarSvg(spec.id, "w-10 h-10") + "<div><div class=\"text-sm font-extrabold text-white\">" + spec.name + "</div><div class=\"text-[11px] font-bold " + spec.badgeCls + "\">" + spec.tag + "</div></div></div>");
            if (isBest) html.push("            <span class=\"px-2 py-0.5 rounded-md text-[10px] font-extrabold bg-amber-500/20 text-amber-300 border border-amber-500/40\">👑 1위</span>");
            html.push("          </div>");
            html.push("          <div class=\"text-[11px] text-slate-300 leading-relaxed\"><div>" + spec.buyRule + "</div><div class=\"text-slate-400 mt-1\">" + spec.sellRule + "</div></div>");
            html.push("        </div>");
            html.push("        <div class=\"mt-4 space-y-2.5\">");
            html.push("          <div class=\"flex items-baseline justify-between tabular-nums\"><span class=\"text-[11px] text-slate-400\">3년 복리 수익률</span><span class=\"text-2xl font-extrabold " + retCls + "\">" + fmtPct(mStat.totalReturnPct, true) + "</span></div>");
            html.push("          <div class=\"flex items-center justify-between text-[10px] text-slate-500 tabular-nums\"><span>연환산 " + (isNum(mStat.cagr) ? fmtPct(mStat.cagr, true) : "N/A") + "</span><span>" + (mStat.skipped > 0 ? ("현금 부족 미체결 " + mStat.skipped + "건") : "미체결 없음") + "</span></div>");
            html.push("          <div class=\"grid grid-cols-3 gap-1.5 text-center tabular-nums\">");
            html.push("            <div class=\"bg-[#0B0F19] rounded-lg p-2 border border-white/5\"><div class=\"text-[10px] text-slate-400\">승률</div><div class=\"text-xs font-extrabold text-white\">" + mStat.winRate.toFixed(1) + "%</div></div>");
            html.push("            <div class=\"bg-[#0B0F19] rounded-lg p-2 border border-white/5\"><div class=\"text-[10px] text-slate-400\">손익비</div><div class=\"text-xs font-extrabold text-blue-300\">" + mStat.profitFactor.toFixed(2) + "</div></div>");
            html.push("            <div class=\"bg-[#0B0F19] rounded-lg p-2 border border-white/5\"><div class=\"text-[10px] text-slate-400\">MDD</div><div class=\"text-xs font-extrabold text-rose-400\">" + mStat.mdd.toFixed(1) + "%</div></div>");
            html.push("          </div>");
            html.push("          <div class=\"flex items-center justify-between text-[11px] pt-1 text-slate-400 tabular-nums\"><span>" + mStat.wins + "승 " + mStat.losses + "패 · 평균 " + fmtPct(mStat.avgRet, true) + "</span><span class=\"" + (isPicked ? "text-emerald-300 font-bold" : "") + "\">" + (isPicked ? "● 상세 보기 중" : "클릭해 보기") + "</span></div>");
            html.push("        </div>");
            html.push("      </button>");
          }
          html.push("    </div>");

          var selSpec = MASTER_BT_SPECS.find(function (x) { return x.id === bt.selectedMaster; }) || MASTER_BT_SPECS[0];
          var selStat = res.masters[selSpec.id];
          html.push("    <div class=\"bg-[#131A2A] border border-[#1E293B] rounded-xl overflow-hidden\">");
          html.push("      <div class=\"px-4 py-2.5 border-b border-[#1E293B] flex items-center justify-between text-xs\"><span class=\"font-bold text-white\">" + selSpec.name + " 상세 매매 내역 (최근 " + Math.min(selStat.trades.length, 60) + " / 총 " + selStat.trades.length + "건)</span><span class=\"text-slate-400\">투입비중 = 진입 당시 계좌 평가금액 대비 실제 투입액</span></div>");
          if (selStat.trades.length === 0) {
            html.push("      <div class=\"p-6 text-center text-xs text-slate-400\">해당 조건에서 발생한 매매 시그널이 없습니다.</div>");
          } else {
            html.push("      <div class=\"overflow-x-auto max-h-64\">");
            html.push("        <table class=\"w-full text-left text-xs border-collapse\">");
            html.push("          <thead class=\"bg-[#0B0F19] text-slate-400 sticky top-0\"><tr><th class=\"px-3 py-2\">종목</th><th class=\"px-3 py-2\">진입일</th><th class=\"px-3 py-2\">청산일</th><th class=\"px-3 py-2 text-right\">투입비중</th><th class=\"px-3 py-2 text-right\">수익률</th><th class=\"px-3 py-2\">청산 사유</th></tr></thead>");
            html.push("          <tbody class=\"divide-y divide-[#1E293B]/60\">");
            var showTrades = selStat.trades.slice(0, 60);
            for (var ti = 0; ti < showTrades.length; ti++) {
              var tr = showTrades[ti];
              var tCls = tr.rawRetPct >= 0 ? "text-emerald-400" : "text-rose-400";
              html.push("            <tr class=\"hover:bg-slate-800/30\"><td class=\"px-3 py-2 font-bold text-white\">" + esc(tr.name) + " <span class=\"text-slate-400 font-normal\">" + esc(tr.ticker) + "</span></td><td class=\"px-3 py-2 tabular-nums text-slate-300\">" + esc(tr.entryDate) + "</td><td class=\"px-3 py-2 tabular-nums text-slate-300\">" + esc(tr.exitDate) + "</td><td class=\"px-3 py-2 text-right tabular-nums text-slate-300\">" + Math.round(tr.weight * 100) + "%</td><td class=\"px-3 py-2 text-right tabular-nums font-bold " + tCls + "\">" + fmtPct(tr.rawRetPct, true) + "</td><td class=\"px-3 py-2 text-slate-300\">" + esc(tr.reason) + "</td></tr>");
            }
            html.push("          </tbody>");
            html.push("        </table>");
            html.push("      </div>");
          }
          html.push("    </div>");
        }
        html.push("  </div>");
        html.push("</div>");
        root.innerHTML = html.join("\n");
        } catch (err) {
          root.innerHTML = "<div class=\"bg-[#131A2A] border border-rose-500/40 rounded-2xl p-6 text-sm text-rose-200 max-w-lg\">백테스트 렌더링 오류: " + esc(err && err.message ? err.message : err) + "<div class=\"mt-3\"><button type=\"button\" data-action=\"close-backtest\" class=\"px-3 py-1.5 rounded-lg bg-slate-800 text-white text-xs\">닫기</button></div></div>";
        }
      }

      // 진행 중인 백테스트를 무효화 (늦게 도착한 이전 결과가 화면을 덮어쓰지 않도록)
      function cancelBacktestRun() {
        state.backtest.runId = (state.backtest.runId || 0) + 1;
        state.backtest.loading = false;
        state.backtest.progressText = "";
      }

      document.addEventListener("click", function (e) {
        if (e.target && e.target.id === "backtest-modal-root") {
          cancelBacktestRun();
          state.backtest.open = false;
          renderBacktestModal();
          return;
        }
        var el = e.target.closest("[data-action]");
        if (el) {
          var act = el.getAttribute("data-action");
          if (handleExtra(act, el, e)) return;
          if (act === "open-portfolio-backtest") {
            state.backtest.open = true;
            state.backtest.mode = "PORTFOLIO";
            var prevM = state.backtest.market;
            state.backtest.market = state.market;
            if (prevM !== state.market) state.backtest.result = null;
            renderBacktestModal();
            if (!state.backtest.result || state.backtest.result.market !== state.market) executeBacktest();
            return;
          }
          if (act === "open-stock-backtest") {
            e.stopPropagation();
            state.backtest.open = true;
            state.backtest.mode = "SINGLE";
            state.backtest.ticker = el.getAttribute("data-ticker") || "";
            state.backtest.name = el.getAttribute("data-name") || "";
            state.backtest.market = el.getAttribute("data-market") || state.market;
            state.backtest.result = null;
            state.backtest.error = "";
            renderBacktestModal();
            executeBacktest();
            return;
          }
          if (act === "close-backtest") { cancelBacktestRun(); state.backtest.open = false; renderBacktestModal(); return; }
          if (act === "run-backtest") { executeBacktest(); return; }
          if (act === "set-bt-mode") {
            cancelBacktestRun();
            state.backtest.mode = el.getAttribute("data-mode") || "PORTFOLIO";
            state.backtest.result = null;
            state.backtest.error = "";
            renderBacktestModal();
            return;
          }
          if (act === "select-bt-master") {
            state.backtest.selectedMaster = el.getAttribute("data-master") || "oneil";
            renderBacktestModal();
            return;
          }
          if (act === "set-bt-market") {
            cancelBacktestRun();
            state.backtest.market = el.getAttribute("data-market") || "KR";
            state.backtest.result = null;
            state.backtest.error = "";
            renderBacktestModal();
            if (state.backtest.mode === "PORTFOLIO") executeBacktest();
            return;
          }
          if (act === "set-bt-strategy") {
            state.backtest.strategyKey = el.getAttribute("data-strategy") || "PIPE3";
            state.backtest.result = null;
            state.backtest.error = "";
            renderBacktestModal();
            executeBacktest();
            return;
          }
          if (act === "set-market") {
            var m = el.getAttribute("data-market");
            state.market = m; state.selectedIndex = "ALL"; state.selectedStock = null; state.visibleLimit = 80;
            if (state.stocksByMarket[m].length === 0) loadMarket(m, false); else renderMain();
            return;
          }
          if (act === "set-index") { state.selectedIndex = el.getAttribute("data-index"); state.visibleLimit = 80; renderMain(); return; }
          if (act === "reload-market") { loadMarket(state.market, true); return; }
          if (act === "set-signal-tab") { state.signalTab = el.getAttribute("data-tab"); renderMain(); return; }
          if (act === "set-filter-mode") { state.comboSelected.fisher = false; state.filterMode = el.getAttribute("data-mode"); renderMain(); return; }
          if (act === "set-combo-logic") { state.comboLogic = el.getAttribute("data-logic") || "AND"; state.visibleLimit = 80; renderMain(); return; }
          if (act === "toggle-warn-btn") { state.includeWarn = !state.includeWarn; state.visibleLimit = 80; renderMain(); return; }
          if (act === "reset-universe") {
            state.comboSelected = { oneil: false, lynch: false, minervini: false, livermore: false, fisher: false };
            state.minCrowns = 0; state.stageFilter = "ALL"; state.visibleLimit = 80; renderMain(); return;
          }
          if (act === "toggle-combo") {
            var k = el.getAttribute("data-key");
            state.filterMode = "COMBO";
            state.comboSelected[k] = !state.comboSelected[k];
            state.minCrowns = 0; state.visibleLimit = 80; renderMain(); return;
          }
          if (act === "set-stage") { state.stageFilter = el.getAttribute("data-stage"); state.visibleLimit = 80; renderMain(); return; }
          if (act === "apply-preset") {
            var keysStr = el.getAttribute("data-keys") || "";
            var minC = Number(el.getAttribute("data-min") || 0);
            state.comboSelected = { oneil: false, lynch: false, minervini: false, livermore: false, fisher: false };
            if (keysStr) { keysStr.split(",").forEach(function (kk) { if (kk) state.comboSelected[kk] = true; }); }
            state.comboLogic = "AND"; state.minCrowns = minC; state.visibleLimit = 80; renderMain(); return;
          }
          if (act === "sort") {
            var sk = el.getAttribute("data-key");
            if (state.sortKey === sk) state.sortDir = state.sortDir === "desc" ? "asc" : "desc";
            else { state.sortKey = sk; state.sortDir = "desc"; }
            renderMain(); return;
          }
          if (act === "load-more") { state.visibleLimit += 80; renderMain(); return; }
          if (act === "select-stock" || act === "pick-search") {
            var sid = el.getAttribute("data-id");
            var all = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
            var found = all.find(function (x) { return x.id === sid; });
            if (found) {
              state.selectedStock = found;
              var dd = document.getElementById("search-dropdown");
              if (dd) dd.classList.add("hidden");
              renderMain();
            }
            return;
          }
          if (act === "back-to-list") { state.selectedStock = null; renderMain(); return; }
          if (act === "close-guide") { state.showGuide = false; renderMain(); return; }
        }
      });

      document.addEventListener("change", function (e) {
        if (!e.target) return;
        if (e.target.getAttribute("data-action") === "fisher-from") fisherScan.from = Number(e.target.value);
        if (e.target.getAttribute("data-action") === "fisher-limit") fisherScan.limit = Number(e.target.value);
        var act = e.target.getAttribute("data-action");
        if (act === "toggle-complete") {
          state.onlyCompleteData = Boolean(e.target.checked);
          state.visibleLimit = 80;
          renderMain();
        } else if (act === "bt-limit-select") {
          state.backtest.sampleLimit = Number(e.target.value) || 20;
        } else if (act === "bt-ticker-input") {
          state.backtest.ticker = String(e.target.value || "").trim().toUpperCase();
          state.backtest.name = "";
        }
      });

      document.addEventListener("input", function (e) {
        if (e.target && e.target.getAttribute("data-action") === "bt-ticker-input") {
          state.backtest.ticker = String(e.target.value || "").trim().toUpperCase();
          state.backtest.name = "";
        }
      });

      document.getElementById("brand-home-btn").addEventListener("click", function () { state.selectedStock = null; renderMain(); });
      document.getElementById("toggle-guide-btn").addEventListener("click", function () { state.showGuide = !state.showGuide; renderMain(); });
      document.getElementById("reload-btn").addEventListener("click", function () { loadMarket(state.market, true); });
      document.getElementById("search-submit-btn").addEventListener("click", handleSearchSubmit);
      document.getElementById("global-search-input").addEventListener("input", function (e) { renderSearchDropdown(e.target.value); });
      document.getElementById("global-search-input").addEventListener("keydown", function (e) { if (e.key === "Enter") handleSearchSubmit(); });

      // ═══════════════ v11 추가 기능: 켄 피셔 · 종합 판단 · 가상매매일지 ═══════════════
      var FISHER_CACHE_KEY = "masterscreen_fisher_v1";
      var JOURNAL_KEY = "masterscreen_journal_v1";
      var INFLATION = 2.5;                 // 켄 피셔 '물가 차감 성장률' 가정(%)
      var fisherCache = {};
      try { fisherCache = JSON.parse(localStorage.getItem(FISHER_CACHE_KEY)) || {}; } catch (e) { fisherCache = {}; }
      var fisherScan = { running: false, stop: false, done: 0, total: 0, fail: 0, msg: "", limit: 100, from: 1 };
      var indexState = {};                 // { "^KS11": {up:true/false, bars:[]} | null }

      function fisherKey(s) { return s.market + ":" + s.ticker; }

      function evalFisher(s) {
        var d = fisherCache[fisherKey(s)];
        if (d && Date.now() - d.t > 7 * 86400000) d = null;
        var sec = String(s.sector || "");
        if (/금융|은행|보험|증권|지주|Financ|Bank|Insur/i.test(sec)) {
          return { status: d ? "FAIL" : "NO_DATA", psr: null, checks: [{ label: "금융·지주 업종은 PSR 기준 제외", val: sec, ok: false }] };
        }
        var cyc = /산업재|소재|에너지|화학|철강|기계|조선|건설|자동차|운송|Industrial|Material|Energy|Cyclical|Manufactur|Transport/i.test(sec);
        var tech = /기술|반도체|전자|소프트|IT|제약|바이오|의료|헬스|Tech|Health|Software|Semiconductor|Pharma|Biotech/i.test(sec);
        var cap = cyc ? 0.8 : 1.5;
        d = d || {};
        var psr = isNum(s.marketCap) && s.marketCap > 0 && isNum(d.revenueTtm) && d.revenueTtm > 0 ? s.marketCap / d.revenueTtm : null;
        var debt = isNum(d.debtEq) ? d.debtEq : null;
        var margin = isNum(d.netMargin3y) ? d.netMargin3y : null;
        var realG = isNum(d.epsCagr) ? ((1 + d.epsCagr / 100) / (1 + INFLATION / 100) - 1) * 100 : null;
        var fcf = isNum(d.fcf) ? d.fcf : null;
        function chk(label, v, fn, shown) { return { label: label, val: v === null ? "N/A" : shown, ok: v === null ? null : fn(v) }; }
        var checks = [
          chk("PSR 주가매출비율 (≤" + cap + (cyc ? " 경기민감" : "") + ", ≤0.75 슈퍼스톡)", psr, function (v) { return v <= cap; }, psr === null ? "" : psr.toFixed(2) + (psr <= 0.75 ? " ★슈퍼스톡" : "")),
          chk("부채/자본 (≤40%)", debt, function (v) { return v >= 0 && v <= 40; }, debt === null ? "" : debt.toFixed(1) + "%"),
          chk("3년 평균 순이익률 (≥5%)", margin, function (v) { return v >= 5; }, fmtPct(margin, false)),
          chk("물가 차감 EPS 성장률 (≥15%)", realG, function (v) { return v >= 15; }, fmtPct(realG, true)),
          chk("잉여현금흐름 FCF (>0)", fcf, function (v) { return v > 0; }, fcf > 0 ? "흑자" : "적자")
        ];
        if (tech && isNum(d.rnd) && d.rnd > 0 && isNum(s.marketCap)) {
          var prr = s.marketCap / d.rnd;
          checks.push(chk("PRR 시총/연구개발비 (≤10)", prr, function (v) { return v <= 10; }, prr.toFixed(1)));
        }
        var pass = checks.filter(function (c) { return c.ok === true; }).length;
        var known = checks.filter(function (c) { return c.ok !== null; }).length;
        var status;
        if (psr === null) status = "NO_DATA";
        else if (checks[0].ok === false || checks[1].ok === false) status = (checks[0].ok && pass >= 3) ? "WARN" : "FAIL";
        else if (known / checks.length < 0.8 || checks[1].ok === null) status = "NO_DATA";
        else if (pass / checks.length >= 0.8) status = "PASS";
        else status = pass / checks.length >= 0.6 ? "WARN" : "FAIL";
        return { status: status, psr: psr, checks: checks };
      }

      // 서버가 준 4대 판정은 건드리지 않고, 켄 피셔 결과만 덧붙인다.
      function decorate(s) {
        if (!s) return s;
        if (s._basePass === undefined) s._basePass = s.passCount || 0;
        var f = evalFisher(s);
        s.statuses = Object.assign({ oneil: "NO_DATA", lynch: "NO_DATA", minervini: "NO_DATA", livermore: "NO_DATA" }, s.statuses, { fisher: f.status });
        s.psr = f.psr;
        s.passCount = s._basePass + (f.status === "PASS" ? 1 : 0);
        return s;
      }
      function decorateAll(market) { (state.stocksByMarket[market] || []).forEach(decorate); }

      async function fetchFisher(s) {
        var res = await fetch("/api/fisher?market=" + s.market + "&ticker=" + encodeURIComponent(s.ticker) + "&board=" + encodeURIComponent((s.indices || []).join(",")));
        var j = await res.json();
        if (!j || !j.ok) throw new Error((j && j.error) || "재무 조회 실패");
        j.t = Date.now();
        fisherCache[fisherKey(s)] = j;
        decorate(s);
      }
      function saveFisher() { try { localStorage.setItem(FISHER_CACHE_KEY, JSON.stringify(fisherCache)); } catch (e) {} }

      async function runFisherScan() {
        if (fisherScan.running) { fisherScan.stop = true; return; }
        var market = state.market;
        var pool = getIndexScoped(state.stocksByMarket[market] || []).slice()
          .sort(function (a, b) { return (b.marketCap || 0) - (a.marketCap || 0); })
          .slice(fisherScan.from - 1);
        if (fisherScan.limit > 0) pool = pool.slice(0, fisherScan.limit);
        fisherScan.running = true; fisherScan.stop = false; fisherScan.done = 0; fisherScan.fail = 0; fisherScan.msg = "";
        fisherScan.total = pool.length;
        renderMain();
        var next = 0, streak = 0;
        async function worker() {
          while (next < pool.length && !fisherScan.stop) {
            var s = pool[next++];
            var c = fisherCache[fisherKey(s)];
            if (!c || Date.now() - c.t > 7 * 86400000) {
              try { await fetchFisher(s); streak = 0; }
              catch (e) {
                fisherScan.fail++; streak++; fisherScan.msg = String(e.message || e);
                if (streak >= 15) fisherScan.stop = true;
              }
            } else decorate(s);
            fisherScan.done++;
            if (fisherScan.done % 20 === 0) { saveFisher(); renderMain(); }
          }
        }
        await Promise.all([worker(), worker(), worker(), worker()]);
        fisherScan.running = false;
        saveFisher();
        renderMain();
      }

      function renderFisherBar() {
        var opt = function (v, l, cur) { return "<option value=\"" + v + "\"" + (cur === v ? " selected" : "") + ">" + l + "</option>"; };
        var sel = "px-2 py-1.5 rounded-lg bg-[#0B0F19] border border-[#1E293B] text-slate-200 font-semibold";
        var h = "<div class=\"flex flex-wrap items-center gap-2 text-xs bg-cyan-950/25 border border-cyan-500/30 rounded-xl px-3 py-2.5\">";
        h += "<span class=\"font-extrabold text-cyan-300\">🧾 켄 피셔 PSR 분석</span>";
        h += "<select data-action=\"fisher-from\" class=\"" + sel + "\">" + opt(1, "시총 1위부터", fisherScan.from) + opt(101, "101위부터", fisherScan.from) + opt(201, "201위부터 (중소형)", fisherScan.from) + opt(501, "501위부터 (소형)", fisherScan.from) + "</select>";
        h += "<select data-action=\"fisher-limit\" class=\"" + sel + "\">" + opt(100, "100종목", fisherScan.limit) + opt(300, "300종목", fisherScan.limit) + opt(0, "끝까지", fisherScan.limit) + "</select>";
        h += "<button type=\"button\" data-action=\"fisher-scan\" class=\"px-3.5 py-1.5 rounded-lg font-extrabold bg-cyan-400 hover:bg-cyan-300 text-[#0B0F19]\">" + (fisherScan.running ? "■ 중지" : "▶ 분석 실행") + "</button>";
        h += "<span class=\"text-slate-400 tabular-nums\">" + (fisherScan.total ? (fisherScan.done + " / " + fisherScan.total + (fisherScan.fail ? " · 실패 " + fisherScan.fail + " (" + esc(fisherScan.msg) + ")" : "")) : "분석 전 종목은 '미확인'으로 표시됩니다.") + "</span></div>";
        return h;
      }

      // ── 종합 투자 판단 ──
      function indexSymbol(s) {
        if (s.market === "US") return "^GSPC";
        return (s.indices || []).indexOf("KOSDAQ") !== -1 ? "^KQ11" : "^KS11";
      }
      async function loadIndex(sym) {
        if (indexState[sym] !== undefined) return;
        indexState[sym] = null;
        try {
          var res = await fetch("/api/index?symbol=" + encodeURIComponent(sym));
          var j = await res.json();
          if (j && j.ok) indexState[sym] = j;
        } catch (e) {}
        renderMain();
      }

      function judge(s) {
        var idx = indexState[indexSymbol(s)];
        var st = s.statuses || {};
        var unknown = ["oneil", "lynch", "minervini", "livermore", "fisher"].filter(function (k) { return !st[k] || st[k] === "NO_DATA"; }).length;
        var items = [
          { label: "대가 2명 이상 통과", val: (s.passCount || 0) + " / 5", ok: (s.passCount || 0) >= 2 },
          { label: "시장 지수가 200일선 위", val: idx ? (idx.up ? "상승장" : "약세장") : "확인 불가", ok: idx ? idx.up : null },
          { label: "주가가 200일선 위", val: fmtPrice(s.ma200, s.market), ok: isNum(s.price) && isNum(s.ma200) ? s.price > s.ma200 : null },
          { label: "피벗 대비 +10% 이내 (추격 금지)", val: fmtPct(s.pivotGapPct, true), ok: isNum(s.pivotGapPct) ? s.pivotGapPct <= 10 : null }
        ];
        var v, cls;
        if (unknown >= 3) { v = "판정보류"; cls = "text-slate-300 border-slate-600 bg-slate-800/60"; }
        else if ((s.passCount || 0) === 0) { v = "제외"; cls = "text-rose-300 border-rose-500/40 bg-rose-500/15"; }
        else if ((s.passCount || 0) === 1) { v = "관망"; cls = "text-slate-200 border-slate-600 bg-slate-800/60"; }
        else if (items.every(function (i) { return i.ok === true; })) { v = "매수검토"; cls = "text-emerald-300 border-emerald-500/40 bg-emerald-500/20"; }
        else { v = "타이밍 대기"; cls = "text-amber-300 border-amber-500/40 bg-amber-500/20"; }
        return { verdict: v, cls: cls, items: items };
      }

      function renderJudgePanel(s) {
        var j = judge(s);
        var h = "<section class=\"bg-[#131A2A] border border-[#1E293B] rounded-2xl p-4 sm:p-5 space-y-3\">";
        h += "<div class=\"flex flex-wrap items-center justify-between gap-2\"><div class=\"flex items-center gap-2\"><h3 class=\"text-base font-extrabold text-white\">🧭 종합 투자 판단</h3><span class=\"px-3 py-1 rounded-full text-sm font-extrabold border " + j.cls + "\">" + j.verdict + "</span></div>";
        h += "<div class=\"flex gap-2\"><button type=\"button\" data-action=\"trade-open\" data-id=\"" + esc(s.id) + "\" class=\"px-3.5 py-2 rounded-xl text-xs font-bold bg-emerald-500 hover:bg-emerald-400 text-[#0B0F19]\">📒 가상 매수·매도</button></div></div>";
        h += "<div class=\"grid grid-cols-1 sm:grid-cols-2 gap-2\">";
        j.items.forEach(function (i) {
          var b = i.ok === true ? "<span class=\"text-emerald-400 font-bold\">✓</span>" : i.ok === false ? "<span class=\"text-rose-400 font-bold\">✕</span>" : "<span class=\"text-slate-500 font-bold\">?</span>";
          h += "<div class=\"flex items-center justify-between text-xs bg-[#0B0F19]/80 px-3 py-2 rounded-lg border border-white/5\"><span class=\"text-slate-300\">" + i.label + "</span><span class=\"font-bold text-white flex gap-2\">" + esc(i.val) + " " + b + "</span></div>";
        });
        h += "</div>";
        if (isNum(s.price)) h += "<p class=\"text-[11px] text-slate-400\">손절 -8%: <b class=\"text-rose-300\">" + fmtPrice(s.price * 0.92, s.market) + "</b> · 1차 목표 +20%: <b class=\"text-emerald-300\">" + fmtPrice(s.price * 1.2, s.market) + "</b> · 손절 시 총자산의 1%만 잃으려면 이 종목 비중은 최대 12.5%</p>";
        return h + "</section>";
      }

      // ── 가상매매일지 ──
      var journal = { trades: [], capital: { KR: 10000000, US: 10000 } };
      try {
        var savedJ = JSON.parse(localStorage.getItem(JOURNAL_KEY));
        if (savedJ && Array.isArray(savedJ.trades)) journal = savedJ;
      } catch (e) {}
      var jv = { open: false, market: "KR", form: null, error: "", bars: {}, loading: false, chart: null };

      function saveJournal() {
        try { localStorage.setItem(JOURNAL_KEY, JSON.stringify(journal)); return true; }
        catch (e) { jv.error = "브라우저 저장에 실패했습니다. '백업 저장'으로 파일을 받아 두세요."; return false; }
      }
      function marketTrades(m, list) {
        return (list || journal.trades).filter(function (t) { return t.market === m; })
          .sort(function (a, b) { return a.date.localeCompare(b.date) || a.id - b.id; });
      }
      function replay(trades, capital) {
        var cash = capital, hold = {}, realized = [];
        for (var i = 0; i < trades.length; i++) {
          var t = trades[i], h = hold[t.ticker] || { qty: 0, cost: 0, name: t.name };
          if (t.side === "BUY") {
            cash -= t.qty * t.price + t.fee; h.qty += t.qty; h.cost += t.qty * t.price + t.fee;
            if (cash < -1e-6) return { error: t.date + " " + t.name + ": 가상 예수금이 부족합니다." };
          } else {
            if (t.qty > h.qty + 1e-9) return { error: t.date + " " + t.name + ": 보유수량보다 많이 팔 수 없습니다." };
            var avg = h.cost / h.qty, pnl = t.qty * t.price - t.fee - avg * t.qty;
            cash += t.qty * t.price - t.fee; h.qty -= t.qty; h.cost -= avg * t.qty;
            realized.push({ date: t.date, name: t.name, pnl: pnl, pct: pnl / (avg * t.qty) * 100 });
          }
          hold[t.ticker] = h;
        }
        return { cash: cash, hold: hold, realized: realized };
      }
      function equityCurve(trades, capital, barsMap) {
        if (!trades.length) return [];
        var first = trades[0].date, days = {}, close = {};
        trades.forEach(function (t) {
          days[t.date] = true;
          (barsMap[t.ticker] || []).forEach(function (b) {
            if (b.date >= first) { days[b.date] = true; (close[t.ticker] = close[t.ticker] || {})[b.date] = b.close; }
          });
        });
        var cash = capital, qty = {}, last = {}, i = 0;
        return Object.keys(days).sort().map(function (d) {
          while (i < trades.length && trades[i].date <= d) {
            var t = trades[i++], sign = t.side === "BUY" ? 1 : -1;
            cash += -sign * t.qty * t.price - t.fee;
            qty[t.ticker] = (qty[t.ticker] || 0) + sign * t.qty;
            last[t.ticker] = t.price;
          }
          var v = cash;
          for (var tk in qty) {
            if (close[tk] && close[tk][d] !== undefined) last[tk] = close[tk][d];
            v += qty[tk] * last[tk];
          }
          return { date: d, equity: v, pct: (v / capital - 1) * 100 };
        });
      }

      function todayIso() { var d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); }

      function openJournal(stock) {
        jv.open = true; jv.error = "";
        jv.market = stock ? stock.market : state.market;
        jv.form = stock ? { ticker: stock.ticker, name: stock.name, price: stock.price } : null;
        renderJournal(); loadJournalData();
      }
      async function loadJournalData() {
        var need = {};
        marketTrades(jv.market).forEach(function (t) { if (!jv.bars[t.ticker]) need[t.ticker] = true; });
        var list = Object.keys(need);
        jv.loading = list.length > 0; if (jv.loading) renderJournal();
        for (var i = 0; i < list.length; i++) {
          try {
            var res = await fetch("/api/backtest-candles?market=" + jv.market + "&ticker=" + encodeURIComponent(list[i]));
            var j = await res.json();
            var bars = normalizeKrChartBars(j && Array.isArray(j.bars) ? j.bars : []);
            if (bars.length) jv.bars[list[i]] = bars;
          } catch (e) {}
        }
        var sym = jv.market === "US" ? "^GSPC" : "^KS11";
        await loadIndex(sym);
        jv.loading = false;
        if (jv.open) renderJournal();
      }

      function renderJournal() {
        var root = document.getElementById("journal-modal-root");
        if (jv.chart) { try { jv.chart.remove(); } catch (e) {} jv.chart = null; }
        if (!jv.open) { root.style.display = "none"; root.innerHTML = ""; return; }
        root.style.display = "flex";
        var m = jv.market, cap = journal.capital[m], trades = marketTrades(m);
        var rp = replay(trades, cap);
        var curve = rp.error ? [] : equityCurve(trades, cap, jv.bars);
        var last = curve.length ? curve[curve.length - 1] : { equity: cap, pct: 0 };
        var peak = cap, mdd = 0;
        curve.forEach(function (p) { peak = Math.max(peak, p.equity); mdd = Math.min(mdd, (p.equity / peak - 1) * 100); });
        var wins = (rp.realized || []).filter(function (r) { return r.pnl > 0; }).length;
        var inp = "w-full px-2.5 py-1.5 rounded-lg bg-[#0B0F19] border border-[#1E293B] text-white outline-none focus:border-emerald-500";
        var btn = "px-3 py-1.5 rounded-lg text-xs font-bold bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-300";
        var box = "bg-[#131A2A] border border-[#1E293B] rounded-xl";
        function field(label, inner) { return "<label class=\"block\"><span class=\"text-[10px] text-slate-400\">" + label + "</span>" + inner + "</label>"; }
        function metric(label, val, cls) { return "<div class=\"" + box + " p-3\"><div class=\"text-[10px] text-slate-400\">" + label + "</div><div class=\"text-base font-extrabold " + (cls || "text-white") + "\">" + val + "</div></div>"; }
        function table(head, rows) { return "<div class=\"" + box + " overflow-x-auto\"><table class=\"w-full text-left text-xs\"><thead class=\"bg-[#0B0F19] text-slate-400\"><tr>" + head.map(function (x) { return "<th class=\"px-3 py-2\">" + x + "</th>"; }).join("") + "</tr></thead><tbody class=\"divide-y divide-[#1E293B]/60\">" + rows.map(function (r) { return "<tr>" + r.map(function (c) { return "<td class=\"px-3 py-2\">" + c + "</td>"; }).join("") + "</tr>"; }).join("") + "</tbody></table></div>"; }
        function color(v) { return v >= 0 ? "text-emerald-400" : "text-rose-400"; }

        var f = jv.form || { ticker: "", name: "", price: "" };
        var options = (state.stocksByMarket[m] || []).map(function (s) { return "<option value=\"" + esc(s.ticker) + "\">" + esc(s.name) + "</option>"; }).join("");
        var h = "<div class=\"w-full max-w-6xl bg-[#0F1624] border border-[#1E293B] rounded-2xl shadow-2xl my-auto\">";
        h += "<div class=\"px-5 py-4 border-b border-[#1E293B] bg-[#131A2A] rounded-t-2xl flex flex-wrap items-center justify-between gap-2\"><h2 class=\"text-base sm:text-lg font-extrabold text-white\">📒 가상매매일지 · 누적수익률</h2><div class=\"flex gap-2\">";
        ["KR", "US"].forEach(function (k) { h += "<button type=\"button\" data-action=\"j-market\" data-market=\"" + k + "\" class=\"px-3 py-1.5 rounded-lg text-xs font-bold " + (m === k ? "bg-blue-600 text-white" : "bg-[#0B0F19] text-slate-400") + "\">" + (k === "KR" ? "원화 계좌" : "달러 계좌") + "</button>"; });
        h += "<button type=\"button\" data-action=\"j-close\" class=\"" + btn + "\">✕ 닫기</button></div></div><div class=\"p-5 space-y-4\">";

        h += "<div class=\"grid grid-cols-2 sm:grid-cols-5 gap-2 tabular-nums\">" + metric("총 평가자산", fmtPrice(last.equity, m)) + metric("누적수익률", fmtPct(last.pct, true), color(last.pct)) + metric("최대낙폭 MDD", fmtPct(mdd, false), "text-rose-400") + metric("승률", rp.realized && rp.realized.length ? Math.round(wins / rp.realized.length * 100) + "% (" + rp.realized.length + "건)" : "N/A") + metric("예수금", fmtPrice(rp.error ? NaN : rp.cash, m)) + "</div>";
        if (rp.error || jv.error) h += "<div class=\"px-4 py-3 rounded-xl bg-rose-950/50 border border-rose-500/40 text-rose-200 text-xs\">⚠ " + esc(jv.error || rp.error) + "</div>";

        h += "<div class=\"" + box + " p-3 space-y-2\"><div class=\"flex flex-wrap justify-between text-xs\"><b class=\"text-white\">📈 누적수익률(%)</b><span><span class=\"text-emerald-400\">━ 내 계좌</span> &nbsp;<span class=\"text-slate-400\">━ " + (m === "KR" ? "코스피" : "S&P 500") + "</span></span></div><div id=\"journal-chart\" class=\"h-[260px] flex items-center justify-center text-xs text-slate-400\">" + (jv.loading ? "시세 불러오는 중…" : curve.length ? "" : "거래를 기록하면 그래프가 그려집니다.") + "</div></div>";

        h += "<form id=\"journal-form\" class=\"" + box + " p-4 grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs\">";
        h += field("종목 (티커 또는 검색)", "<input name=\"ticker\" list=\"j-list\" required value=\"" + esc(f.ticker) + "\" class=\"" + inp + "\"><datalist id=\"j-list\">" + options + "</datalist>");
        h += field("구분", "<select name=\"side\" class=\"" + inp + "\"><option value=\"BUY\">매수</option><option value=\"SELL\">매도</option></select>");
        h += field("거래일", "<input name=\"date\" type=\"date\" required max=\"" + todayIso() + "\" value=\"" + todayIso() + "\" class=\"" + inp + "\">");
        h += field("수량", "<input name=\"qty\" type=\"number\" min=\"1\" step=\"1\" required value=\"1\" class=\"" + inp + "\">");
        h += field("체결가", "<input name=\"price\" type=\"number\" min=\"0.01\" step=\"any\" required value=\"" + esc(f.price || "") + "\" class=\"" + inp + "\">");
        h += field("수수료(%)", "<input name=\"comm\" type=\"number\" min=\"0\" step=\"any\" value=\"0.015\" class=\"" + inp + "\">");
        h += field("매도 거래세(%)", "<input name=\"tax\" type=\"number\" min=\"0\" step=\"any\" value=\"" + (m === "KR" ? 0.2 : 0) + "\" class=\"" + inp + "\">");
        h += field("메모 (진입 근거·손절가)", "<input name=\"memo\" maxlength=\"200\" class=\"" + inp + "\">");
        h += "<button type=\"submit\" class=\"col-span-2 sm:col-span-4 py-2 rounded-lg font-extrabold bg-emerald-500 hover:bg-emerald-400 text-[#0B0F19]\">거래 저장</button></form>";

        var holds = [];
        for (var tk in rp.hold || {}) {
          var p = rp.hold[tk];
          if (p.qty <= 0) continue;
          var bs = jv.bars[tk], lastTrade = trades.filter(function (t) { return t.ticker === tk; }).pop();
          var px = bs ? bs[bs.length - 1].close : lastTrade.price;
          var avg = p.cost / p.qty, ret = (px / avg - 1) * 100;
          holds.push(["<b class=\"text-white\">" + esc(p.name) + "</b> " + esc(tk), p.qty, fmtPrice(avg, m), fmtPrice(px, m) + (bs ? "" : " (시세 없음)"), "<span class=\"font-bold " + color(ret) + "\">" + fmtPct(ret, true) + "</span>", fmtPrice(avg * 0.92, m) + (px <= avg * 0.92 ? " <b class=\"text-rose-400\">이탈!</b>" : "")]);
        }
        if (holds.length) h += table(["보유 종목", "수량", "평균단가", "현재가", "수익률", "손절선(-8%)"], holds);
        if (trades.length) h += table(["거래일", "종목", "구분", "수량", "체결가", "수수료·세금", "메모", ""], trades.slice().reverse().map(function (t) {
          return [esc(t.date), esc(t.name), t.side === "BUY" ? "<span class=\"text-rose-400 font-bold\">매수</span>" : "<span class=\"text-blue-400 font-bold\">매도</span>", t.qty, fmtPrice(t.price, m), fmtPrice(t.fee, m), esc(t.memo), "<button type=\"button\" data-action=\"j-del\" data-tid=\"" + t.id + "\" class=\"text-slate-500 hover:text-rose-400\">삭제</button>"];
        }));
        h += "<div class=\"flex flex-wrap items-center gap-2 text-xs\"><span class=\"text-slate-400\">시작 가상자금</span><input data-action=\"j-capital\" type=\"number\" min=\"1\" value=\"" + cap + "\" class=\"w-36 px-2.5 py-1.5 rounded-lg bg-[#0B0F19] border border-[#1E293B] text-white\"><button type=\"button\" data-action=\"j-export\" class=\"" + btn + "\">백업 저장</button><label class=\"" + btn + " cursor-pointer\">백업 불러오기<input data-action=\"j-import\" type=\"file\" accept=\".json\" class=\"hidden\"></label><span class=\"text-[11px] text-slate-500\">기록은 이 브라우저에만 저장됩니다.</span></div>";
        root.innerHTML = h + "</div></div>";
        if (curve.length && !jv.loading) drawEquity(curve, m);
      }

      async function drawEquity(curve, m) {
        try {
          var lib = await loadKrChartLib();
          var el = document.getElementById("journal-chart");
          if (!el || !jv.open || jv.market !== m) return;
          el.className = "h-[260px]"; el.textContent = "";
          if (jv.chart) { try { jv.chart.remove(); } catch (e) {} }
          jv.chart = lib.createChart(el, { autoSize: true, layout: { background: { type: "solid", color: "#131A2A" }, textColor: "#94A3B8" }, grid: { vertLines: { visible: false }, horzLines: { color: "#1E293B" } }, localization: { priceFormatter: function (v) { return v.toFixed(2) + "%"; } } });
          var start = new Date(curve[0].date + "T00:00:00Z"); start.setUTCDate(start.getUTCDate() - 1);
          var mine = [{ time: start.toISOString().slice(0, 10), value: 0 }].concat(curve.map(function (p) { return { time: p.date, value: p.pct }; }));
          jv.chart.addLineSeries({ color: "#34D399", lineWidth: 2 }).setData(mine);
          var idx = indexState[m === "US" ? "^GSPC" : "^KS11"];
          if (idx && idx.bars) {
            var before = idx.bars.filter(function (b) { return b.date <= mine[0].time; }).pop();
            if (before) jv.chart.addLineSeries({ color: "#64748B", lineWidth: 1, priceLineVisible: false }).setData(idx.bars.filter(function (b) { return b.date >= before.date; }).map(function (b) { return { time: b.date, value: (b.close / before.close - 1) * 100 }; }));
          }
          jv.chart.timeScale().fitContent();
        } catch (e) {
          var box = document.getElementById("journal-chart");
          if (box) box.textContent = "그래프를 그리지 못했습니다: " + (e.message || e);
        }
      }

      function tradeMarkers(stock, bars) {
        return marketTrades(stock.market).filter(function (t) { return t.ticker === stock.ticker; }).map(function (t) {
          var bar = bars.find(function (b) { return b.date >= t.date; }) || bars[bars.length - 1];
          var buy = t.side === "BUY";
          return { time: bar.date, position: buy ? "belowBar" : "aboveBar", shape: buy ? "arrowUp" : "arrowDown", color: buy ? "#F87171" : "#60A5FA", text: (buy ? "매수 " : "매도 ") + t.qty };
        });
      }

      document.getElementById("open-journal-btn").addEventListener("click", function () { openJournal(state.selectedStock); });
      document.getElementById("journal-modal-root").addEventListener("submit", function (e) {
        e.preventDefault();
        var d = new FormData(e.target), m = jv.market;
        var ticker = String(d.get("ticker")).trim().toUpperCase();
        var stock = (state.stocksByMarket[m] || []).find(function (s) { return s.ticker.toUpperCase() === ticker || s.name.toUpperCase() === ticker; });
        jv.error = "";
        if (stock) ticker = stock.ticker;
        else if (!(m === "KR" ? /^[0-9A-Z]{6}$/ : /^[A-Z][A-Z.\-]{0,6}$/).test(ticker)) { jv.error = "종목을 찾지 못했습니다. 목록에서 선택하거나 티커를 입력하세요."; renderJournal(); return; }
        var qty = Number(d.get("qty")), price = Number(d.get("price")), side = d.get("side");
        if (!(qty > 0 && price > 0)) { jv.error = "수량과 체결가를 확인하세요."; renderJournal(); return; }
        var fee = qty * price * (Number(d.get("comm")) + (side === "SELL" ? Number(d.get("tax")) : 0)) / 100;
        var t = { id: Date.now(), market: m, ticker: ticker, name: stock ? stock.name : (jv.form && jv.form.ticker === ticker ? jv.form.name : ticker), side: side, date: d.get("date"), qty: qty, price: price, fee: fee, memo: String(d.get("memo") || "") };
        var check = replay(marketTrades(m, journal.trades.concat([t])), journal.capital[m]);
        if (check.error) { jv.error = check.error; renderJournal(); return; }
        journal.trades.push(t); saveJournal(); jv.form = null;
        renderJournal(); loadJournalData(); renderMain();
      });
      document.getElementById("journal-modal-root").addEventListener("change", function (e) {
        var act = e.target.getAttribute("data-action");
        if (e.target.name === "ticker") {
          var s = (state.stocksByMarket[jv.market] || []).find(function (x) { return x.ticker === e.target.value.trim().toUpperCase(); });
          if (s) { e.target.form.price.value = s.price; jv.form = { ticker: s.ticker, name: s.name, price: s.price }; }
        }
        if (act === "j-capital") {
          var v = Number(e.target.value);
          var check = v > 0 ? replay(marketTrades(jv.market), v) : { error: "0보다 큰 금액을 입력하세요." };
          jv.error = check.error || "";
          if (!check.error) { journal.capital[jv.market] = v; saveJournal(); }
          renderJournal();
        }
        if (act === "j-import" && e.target.files[0]) {
          e.target.files[0].text().then(function (txt) {
            var j = JSON.parse(txt);
            var ok = j && j.capital && j.capital.KR > 0 && j.capital.US > 0 && Array.isArray(j.trades) && j.trades.every(function (t) {
              return (t.market === "KR" || t.market === "US") && (t.side === "BUY" || t.side === "SELL") && /^\d{4}-\d{2}-\d{2}$/.test(t.date) && t.qty > 0 && t.price > 0 && t.fee >= 0 && isNum(t.id) && typeof t.ticker === "string";
            });
            if (!ok) throw new Error("형식 오류");
            journal = j; saveJournal(); jv.error = ""; renderJournal(); loadJournalData();
          }).catch(function () { jv.error = "올바른 백업 파일이 아닙니다."; renderJournal(); });
        }
      });

      function handleExtra(act, el, e) {
        if (act === "fisher-scan") { runFisherScan(); return true; }
        if (act === "fisher-one") {
          var s = state.selectedStock;
          el.textContent = "불러오는 중…";
          fetchFisher(s).then(function () { saveFisher(); renderMain(); }).catch(function (err) { el.textContent = "실패: " + err.message; });
          return true;
        }
        if (act === "trade-open") { openJournal(state.selectedStock); return true; }
        if (act === "j-close") { jv.open = false; renderJournal(); return true; }
        if (act === "j-market") { jv.market = el.getAttribute("data-market"); jv.form = null; jv.error = ""; renderJournal(); loadJournalData(); return true; }
        if (act === "j-del") {
          var id = Number(el.getAttribute("data-tid"));
          var left = journal.trades.filter(function (t) { return t.id !== id; });
          var check = replay(marketTrades(jv.market, left), journal.capital[jv.market]);
          if (check.error) jv.error = "이 기록을 지우면 장부가 맞지 않습니다. " + check.error;
          else if (confirm("이 거래 기록을 삭제할까요?")) { journal.trades = left; saveJournal(); jv.error = ""; }
          renderJournal(); renderMain(); return true;
        }
        if (act === "j-export") {
          var a = document.createElement("a");
          a.href = URL.createObjectURL(new Blob([JSON.stringify(journal)], { type: "application/json" }));
          a.download = "masterscreen_journal_" + todayIso() + ".json";
          a.click(); URL.revokeObjectURL(a.href); return true;
        }
        if (act === "us-chart") { state.usChart = el.getAttribute("data-mode"); renderMain(); return true; }
        return false;
      }

      loadMarket("KR", false);
    })();
  </script>
</body>
</html>'''

if __name__ == "__main__":
    main()
