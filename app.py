"""
MASTERSCREEN - 5대 투자 대가 스크리너 + 트레이딩뷰 차트 + 가상매매일지

실행: streamlit run app.py
데이터: FinanceDataReader(국내 종목목록), Yahoo Finance(시세·재무, yfinance)
주의: 투자 참고용 도구이며 매수·매도 권유가 아닙니다.
"""
import json
import math
import re
import sqlite3
from contextlib import closing
from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

try:
    import FinanceDataReader as fdr
except ImportError:
    fdr = None

DB_PATH = "trade_journal.db"

# ───────────────────────── 1. 판단 기준 (숫자는 여기서만 수정) ─────────────────────────
CFG = {
    "oneil": {"q_eps_yoy": 0.25, "eps_cagr": 0.25, "roe": 0.17, "from_high": 0.15, "rs": 80, "vol_x": 1.4},
    "lynch": {"peg": 1.0, "growth_lo": 0.15, "growth_hi": 0.50, "debt_eq": 0.80},
    "minervini": {"above_low": 0.30, "from_high": 0.25, "rs": 70, "slope_days": 22},
    "livermore": {"pivot_days": 60, "max_chase": 0.05, "vol_x": 1.5},
    "fisher": {"psr_super": 0.75, "psr_max": 1.5, "psr_cyclical": 0.8, "prr_max": 10.0,
               "debt_eq": 0.40, "margin_3y": 0.05, "real_growth": 0.15},
}
GRADE_PASS, GRADE_WATCH, MIN_COVERAGE = 0.80, 0.60, 0.80
# 시장이 200일선 아래면 '대기'로 낮추는 전략 (린치·피셔는 시장 타이밍을 보지 않음)
MARKET_GATED = {"oneil", "minervini", "livermore"}
GURUS = {
    "oneil": "윌리엄 오닐 (CAN SLIM)",
    "lynch": "피터 린치 (GARP)",
    "minervini": "마크 미너비니 (트렌드 템플릿)",
    "livermore": "제시 리버모어 (피벗 돌파)",
    "fisher": "켄 피셔 (슈퍼 스톡 PSR)",
}
CYCLICAL_SECTORS = {"Industrials", "Basic Materials", "Energy", "Consumer Cyclical"}
TECH_MED_SECTORS = {"Technology", "Healthcare"}
BENCH = {"KOSPI": "^KS11", "KOSDAQ": "^KQ11", "US": "^GSPC"}


# ───────────────────────── 2. 데이터 ─────────────────────────
def clean_universe(df: pd.DataFrame) -> pd.DataFrame:
    """국내 보통주만 남긴다 (우선주·스팩·리츠·ETF·ETN·코넥스 제외)."""
    df = df.copy()
    df["Code"] = df["Code"].astype(str).str.zfill(6)
    df = df[df["Market"].astype(str).str.upper().str.startswith(("KOSPI", "KOSDAQ"))]
    df = df[df["Code"].str.match(r"^\d{5}0$") | df["Code"].str.match(r"^\d{4}[0-9A-Z]0$")]
    bad = r"스팩|기업인수목적|리츠|ETF|ETN|인프라투융자|선박투자"
    df = df[~df["Name"].str.contains(bad, regex=True, na=False)]
    if "Marcap" in df.columns:
        df = df.sort_values("Marcap", ascending=False)
    df["Ticker"] = df["Code"] + df["Market"].str.upper().map(lambda m: ".KQ" if m.startswith("KOSDAQ") else ".KS")
    return df.reset_index(drop=True)


@st.cache_data(ttl=60 * 60 * 12, show_spinner="국내 종목목록 불러오는 중…")
def load_krx() -> pd.DataFrame:
    if fdr is None:
        raise RuntimeError("finance-datareader가 설치되지 않았습니다.")
    return clean_universe(fdr.StockListing("KRX"))


@st.cache_data(ttl=60 * 15, show_spinner="시세 불러오는 중…")
def load_prices(tickers: tuple, period: str = "2y") -> dict:
    """{ticker: OHLCV DataFrame}. 가격은 액면분할만 반영(배당 미반영)."""
    out = {}
    for i in range(0, len(tickers), 100):
        chunk = list(tickers[i:i + 100])
        try:
            raw = yf.download(chunk, period=period, group_by="ticker", auto_adjust=False,
                              actions=True, progress=False, threads=True)
        except Exception as e:
            st.warning(f"시세 조회 실패: {e}")
            continue
        for t in chunk:
            try:
                d = raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw
                d = d.dropna(subset=["Close"])
            except KeyError:
                continue
            if len(d):
                d = d.copy()
                d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
                out[t] = d
    return out


def _row(df, *names):
    """재무제표에서 항목 한 줄을 최신순 Series로 반환."""
    if df is None or df.empty:
        return pd.Series(dtype=float)
    for n in names:
        if n in df.index:
            s = pd.to_numeric(df.loc[n], errors="coerce").dropna()
            s.index = pd.to_datetime(s.index)
            return s.sort_index(ascending=False)
    return pd.Series(dtype=float)


def _cagr(s: pd.Series):
    """최신순 연간 값의 CAGR. 최근 값이 적자면 -100%(불합격), 기준연도가 적자면 N/A."""
    if len(s) < 3:
        return None
    new, old = s.iloc[0], s.iloc[min(3, len(s) - 1)]
    years = (s.index[0] - s.index[min(3, len(s) - 1)]).days / 365.25
    if new <= 0:
        return -1.0
    if old <= 0 or years <= 0:
        return None
    return (new / old) ** (1 / years) - 1


def _ttm(q: pd.Series, a: pd.Series):
    if len(q) >= 4 and (q.index[0] - q.index[3]).days <= 300:
        return q.iloc[:4].sum()
    return a.iloc[0] if len(a) else None


def _div(a, b):
    if a is None or b is None or pd.isna(a) or pd.isna(b) or b == 0:
        return None
    return a / b


@st.cache_data(ttl=60 * 60 * 12, show_spinner=False)
def _fetch_fundamentals(ticker: str) -> dict:
    t = yf.Ticker(ticker)
    info = t.info or {}
    inc, qinc = t.income_stmt, t.quarterly_income_stmt
    bs, cf = t.balance_sheet, t.cashflow
    if inc is None or inc.empty:
        raise ValueError("재무제표 없음")   # 예외는 캐시되지 않아 다음에 다시 시도됨

    rev, qrev = _row(inc, "Total Revenue"), _row(qinc, "Total Revenue")
    ni, qni = _row(inc, "Net Income", "Net Income Common Stockholders"), _row(qinc, "Net Income", "Net Income Common Stockholders")
    eps, qeps = _row(inc, "Diluted EPS", "Basic EPS"), _row(qinc, "Diluted EPS", "Basic EPS")
    if len(eps) < 3:
        eps = ni
    if len(qeps) < 5:
        qeps = qni
    rnd, qrnd = _row(inc, "Research And Development"), _row(qinc, "Research And Development")
    debt = _row(bs, "Total Debt")
    equity = _row(bs, "Stockholders Equity", "Common Stock Equity")
    inv = _row(bs, "Inventory")
    fcf = _row(cf, "Free Cash Flow")

    q_yoy = None
    if len(qeps):
        prev = [v for d, v in qeps.items() if 345 <= (qeps.index[0] - d).days <= 385]
        if prev and prev[0] > 0:
            q_yoy = qeps.iloc[0] / prev[0] - 1

    cur, fin_cur = info.get("currency"), info.get("financialCurrency")
    same_ccy = not (cur and fin_cur and cur != fin_cur)
    mcap = info.get("marketCap") if same_ccy else None
    rev_ttm, ni_ttm = _ttm(qrev, rev), _ttm(qni, ni)
    pe = _div(mcap, ni_ttm)
    growth = _cagr(eps)
    peg = pe / (growth * 100) if pe and pe > 0 and growth and growth > 0 else None

    margin_3y = None
    n = min(3, len(rev), len(ni))
    if n == 3:
        margin_3y = _div(ni.iloc[:3].sum(), rev.iloc[:3].sum())
    eq = equity.iloc[0] if len(equity) else None
    debt_eq = None
    if eq is not None and len(debt):
        debt_eq = debt.iloc[0] / eq if eq > 0 else 99.0
    roe = _div(ni_ttm, eq) if eq and eq > 0 else None
    inv_ok = None
    if len(inv) >= 2 and len(rev) >= 2 and inv.iloc[1] > 0 and rev.iloc[1] > 0:
        inv_ok = bool((inv.iloc[0] / inv.iloc[1]) <= (rev.iloc[0] / rev.iloc[1]) + 0.05)

    return {
        "sector": info.get("sector"), "mcap": mcap, "q_eps_yoy": q_yoy, "eps_cagr": growth,
        "roe": roe, "pe": pe, "peg": peg, "debt_eq": debt_eq, "inv_ok": inv_ok,
        "psr": _div(mcap, rev_ttm), "prr": _div(mcap, _ttm(qrnd, rnd)),
        "margin_3y": margin_3y, "fcf": fcf.iloc[0] if len(fcf) else None,
    }


def load_fundamentals(ticker: str) -> dict:
    try:
        return _fetch_fundamentals(ticker)
    except Exception:
        return {}


# ───────────────────────── 3. 기술 지표 ─────────────────────────
def technicals(d: pd.DataFrame):
    if d is None or len(d) < 60:
        return None
    c, h, lo, v = d["Close"], d["High"], d["Low"], d["Volume"]
    ma50, ma150, ma200 = (c.rolling(n).mean() for n in (50, 150, 200))
    full = len(d) >= 252
    n = CFG["livermore"]["pivot_days"]
    sd = CFG["minervini"]["slope_days"]

    def last(s):
        x = s.iloc[-1]
        return None if pd.isna(x) else float(x)

    rs_raw = None
    if len(c) >= 253:
        r = {k: c.iloc[-1] / c.iloc[-1 - k] - 1 for k in (63, 126, 189, 252)}
        rs_raw = 0.4 * r[63] + 0.2 * r[126] + 0.2 * r[189] + 0.2 * r[252]
    ma200_prev = None
    if len(d) >= 200 + sd:
        ma200_prev = float(ma200.iloc[-1 - sd])
    avg_vol = v.iloc[-51:-1].mean()
    return {
        "close": float(c.iloc[-1]), "date": d.index[-1].date(),
        "ma50": last(ma50), "ma150": last(ma150), "ma200": last(ma200), "ma200_prev": ma200_prev,
        "hi52": float(h.iloc[-252:].max()) if full else None,
        "lo52": float(lo.iloc[-252:].min()) if full else None,
        "pivot": float(h.iloc[-n - 1:-1].max()) if len(d) > n else None,
        "vol_x": float(v.iloc[-1] / avg_vol) if avg_vol > 0 else None,
        "rs_raw": rs_raw,
    }


def rs_ratings(tech: dict) -> dict:
    """조회 대상 안에서의 상대강도 백분위(1~99). 30종목 미만이면 신뢰할 수 없어 N/A."""
    raw = pd.Series({t: x["rs_raw"] for t, x in tech.items() if x and x["rs_raw"] is not None}, dtype=float)
    if len(raw) < 30:
        return {}
    return (raw.rank(pct=True) * 98 + 1).round().to_dict()


def market_state(bench: str):
    d = load_prices((bench,)).get(bench)
    if d is None or len(d) < 200:
        return None
    return bool(d["Close"].iloc[-1] > d["Close"].rolling(200).mean().iloc[-1])


def bench_of(ticker: str) -> str:
    if ticker.endswith(".KS"):
        return BENCH["KOSPI"]
    if ticker.endswith(".KQ"):
        return BENCH["KOSDAQ"]
    return BENCH["US"]


# ───────────────────────── 4. 대가별 평가 ─────────────────────────
def pct(x):
    return "N/A" if x is None else f"{x * 100:.1f}%"


def num(x, d=2):
    return "N/A" if x is None else f"{x:,.{d}f}"


def rule(label, value, fn, shown, required=False):
    """value 중 하나라도 없으면 N/A(None). 가짜 기본값을 넣지 않는다."""
    vals = value if isinstance(value, tuple) else (value,)
    ok = None if any(v is None for v in vals) else bool(fn(*vals))
    return {"조건": label, "현재값": shown, "결과": ok, "필수": required}


def evaluate(key: str, f: dict, t: dict, rs, inflation: float) -> list:
    c = CFG[key]
    close = t["close"]
    off_high = None if t["hi52"] is None else 1 - close / t["hi52"]

    if key == "oneil":
        return [
            rule(f"C 최근분기 EPS YoY ≥ {pct(c['q_eps_yoy'])}", f.get("q_eps_yoy"), lambda x: x >= c["q_eps_yoy"], pct(f.get("q_eps_yoy")), True),
            rule(f"A 연간 EPS 3년 CAGR ≥ {pct(c['eps_cagr'])}", f.get("eps_cagr"), lambda x: x >= c["eps_cagr"], pct(f.get("eps_cagr")), True),
            rule(f"A ROE ≥ {pct(c['roe'])}", f.get("roe"), lambda x: x >= c["roe"], pct(f.get("roe"))),
            rule(f"N 52주 고점 대비 -{pct(c['from_high'])} 이내", off_high, lambda x: x <= c["from_high"], pct(off_high)),
            rule(f"S 거래량 50일 평균의 {c['vol_x']}배 이상", t["vol_x"], lambda x: x >= c["vol_x"], num(t["vol_x"]) + "배"),
            rule(f"L RS 등급 ≥ {c['rs']}", rs, lambda x: x >= c["rs"], num(rs, 0)),
        ]
    if key == "lynch":
        return [
            rule(f"PEG ≤ {c['peg']}", f.get("peg"), lambda x: 0 < x <= c["peg"], num(f.get("peg")), True),
            rule(f"EPS 성장률 {pct(c['growth_lo'])}~{pct(c['growth_hi'])}", f.get("eps_cagr"), lambda x: c["growth_lo"] <= x <= c["growth_hi"], pct(f.get("eps_cagr")), True),
            rule(f"부채/자본 ≤ {pct(c['debt_eq'])}", f.get("debt_eq"), lambda x: x <= c["debt_eq"], pct(f.get("debt_eq"))),
            rule("재고 증가율 ≤ 매출 증가율(+5%p)", f.get("inv_ok"), lambda x: x, {True: "양호", False: "재고 과다", None: "N/A"}[f.get("inv_ok")]),
            rule("잉여현금흐름(FCF) 흑자", f.get("fcf"), lambda x: x > 0, num(f.get("fcf"), 0)),
        ]
    if key == "minervini":
        m50, m150, m200, prev = t["ma50"], t["ma150"], t["ma200"], t["ma200_prev"]
        above_low = None if t["lo52"] is None else close / t["lo52"] - 1
        return [
            rule("① 주가 > 150일선, 200일선", (m150, m200), lambda a, b: close > a and close > b, num(close, 0), True),
            rule("② 150일선 > 200일선", (m150, m200), lambda a, b: a > b, f"{num(m150, 0)} / {num(m200, 0)}", True),
            rule("③ 200일선 1개월 이상 상승", (m200, prev), lambda a, b: a > b, f"{num(prev, 0)} → {num(m200, 0)}", True),
            rule("④ 50일선 > 150일선 > 200일선", (m50, m150, m200), lambda a, b, d: a > b > d, num(m50, 0), True),
            rule("⑤ 주가 > 50일선", m50, lambda a: close > a, num(m50, 0), True),
            rule(f"⑥ 52주 저점 대비 +{pct(c['above_low'])} 이상", above_low, lambda x: x >= c["above_low"], pct(above_low)),
            rule(f"⑦ 52주 고점 대비 -{pct(c['from_high'])} 이내", off_high, lambda x: x <= c["from_high"], pct(off_high)),
            rule(f"⑧ RS 등급 ≥ {c['rs']}", rs, lambda x: x >= c["rs"], num(rs, 0)),
        ]
    if key == "livermore":
        pv = t["pivot"]
        brk = None if pv is None else close / pv - 1
        return [
            rule(f"직전 {c['pivot_days']}일 고점(피벗) 돌파", brk, lambda x: x > 0, pct(brk), True),
            rule(f"피벗 대비 +{pct(c['max_chase'])} 이내 (추격매수 금지)", brk, lambda x: x <= c["max_chase"], pct(brk), True),
            rule(f"거래량 50일 평균의 {c['vol_x']}배 이상", t["vol_x"], lambda x: x >= c["vol_x"], num(t["vol_x"]) + "배", True),
            rule("주가 > 200일선 (최소저항선 상향)", t["ma200"], lambda a: close > a, num(t["ma200"], 0), True),
            rule("50일선 > 200일선", (t["ma50"], t["ma200"]), lambda a, b: a > b, num(t["ma50"], 0)),
        ]

    # ── 켄 피셔 ──
    sector = f.get("sector")
    if sector == "Financial Services":
        return [rule("금융업은 PSR 기준 적용 제외", True, lambda _: False, "금융업", True)]
    cyc = sector in CYCLICAL_SECTORS
    psr_cap = c["psr_cyclical"] if cyc else c["psr_max"]
    psr, prr = f.get("psr"), f.get("prr")
    g = f.get("eps_cagr")
    real_g = None if g is None else (1 + g) / (1 + inflation) - 1
    rows = [
        rule(f"PSR ≤ {psr_cap} ({'경기민감' if cyc else '일반'}, {c['psr_super']} 이하면 슈퍼스톡)", psr, lambda x: 0 < x <= psr_cap, num(psr), True),
        rule(f"부채/자본 ≤ {pct(c['debt_eq'])}", f.get("debt_eq"), lambda x: x <= c["debt_eq"], pct(f.get("debt_eq")), True),
        rule(f"3년 평균 순이익률 ≥ {pct(c['margin_3y'])}", f.get("margin_3y"), lambda x: x >= c["margin_3y"], pct(f.get("margin_3y"))),
        rule(f"물가 차감 EPS 성장률 ≥ {pct(c['real_growth'])}", real_g, lambda x: x >= c["real_growth"], pct(real_g)),
        rule("잉여현금흐름(FCF) 흑자", f.get("fcf"), lambda x: x > 0, num(f.get("fcf"), 0)),
    ]
    if sector in TECH_MED_SECTORS:
        rows.append(rule(f"PRR(시총/연구개발비) ≤ {c['prr_max']:.0f} (5 이하 최상)", prr, lambda x: 0 < x <= c["prr_max"], num(prr, 1)))
    return rows


def grade(rows: list):
    total = len(rows)
    passed = sum(r["결과"] is True for r in rows)
    coverage = sum(r["결과"] is not None for r in rows) / total
    score = passed / total
    required = [r["결과"] for r in rows if r["필수"]]
    if any(x is False for x in required):
        g = "관심" if score >= GRADE_WATCH else "제외"
    elif coverage < MIN_COVERAGE or any(x is None for x in required):
        g = "판정보류"
    elif score >= GRADE_PASS:
        g = "적합"
    else:
        g = "관심" if score >= GRADE_WATCH else "제외"
    return g, score, coverage


def verdict(key: str, g: str, market_up):
    if g != "적합":
        return g
    if key in MARKET_GATED:
        if market_up is None:
            return "시장확인필요"
        if not market_up:
            return "대기(약세장)"
    return "매수검토"


def scan(universe: pd.DataFrame, keys: list, inflation: float):
    tickers = tuple(universe["Ticker"])
    prices = load_prices(tickers)
    tech = {t: technicals(prices.get(t)) for t in tickers}
    rs = rs_ratings(tech)
    markets = {b: market_state(b) for b in {bench_of(t) for t in tickers}}
    need_fund = bool(set(keys) & {"oneil", "lynch", "fisher"})
    bar = st.progress(0.0, "분석 중…")
    out = []
    for i, r in enumerate(universe.itertuples(), 1):
        bar.progress(i / len(universe), f"{r.Name} ({i}/{len(universe)})")
        x = tech.get(r.Ticker)
        if not x:
            continue
        f = load_fundamentals(r.Ticker) if need_fund else {}
        for k in keys:
            g, score, cov = grade(evaluate(k, f, x, rs.get(r.Ticker), inflation))
            out.append({
                "대가": GURUS[k], "판정": verdict(k, g, markets[bench_of(r.Ticker)]),
                "종목명": r.Name, "티커": r.Ticker, "점수": round(score * 100),
                "데이터충족": round(cov * 100), "현재가": x["close"], "RS": rs.get(r.Ticker),
                "PSR": f.get("psr"), "PEG": f.get("peg"), "기준일": x["date"],
            })
    bar.empty()
    return pd.DataFrame(out)


# ───────────────────────── 5. 트레이딩뷰 ─────────────────────────
def tv_symbol(ticker: str) -> str:
    t = re.sub(r"[^A-Za-z0-9.\-]", "", ticker).upper()
    if t.endswith((".KS", ".KQ")):
        return "KRX:" + t[:-3]        # 코스닥도 트레이딩뷰에서는 KRX 접두어
    return t.replace("-", ".")


def embed(html: str, height: int):
    if hasattr(st, "iframe"):
        st.iframe(html, height=height)
    else:
        import streamlit.components.v1 as components
        components.html(html, height=height)


def lightweight_chart(d: pd.DataFrame, trades: pd.DataFrame):
    """트레이딩뷰의 오픈소스 Lightweight Charts + 내 가상매매 표시."""
    def pts(s):
        return [{"time": i.strftime("%Y-%m-%d"), "value": float(v)} for i, v in s.dropna().items()]

    candles = [{"time": i.strftime("%Y-%m-%d"), "open": float(r.Open), "high": float(r.High),
                "low": float(r.Low), "close": float(r.Close)}
               for i, r in d.dropna(subset=["Open", "High", "Low"]).iterrows()]
    vol = [{"time": i.strftime("%Y-%m-%d"), "value": float(v)} for i, v in d["Volume"].fillna(0).items()]
    mas = [{"color": col, "data": pts(d["Close"].rolling(n).mean())}
           for n, col in ((50, "#f5a623"), (150, "#4a90e2"), (200, "#9013fe"))]
    marks = []
    for r in trades.itertuples():
        later = d.index[d.index >= pd.Timestamp(r.date)]
        if len(later):
            buy = r.side == "매수"
            marks.append({"time": later[0].strftime("%Y-%m-%d"), "position": "belowBar" if buy else "aboveBar",
                          "shape": "arrowUp" if buy else "arrowDown", "color": "#d32f2f" if buy else "#1565c0",
                          "text": f"{r.side} {r.qty:g}"})
    marks.sort(key=lambda m: m["time"])
    data = json.dumps({"c": candles, "v": vol, "m": mas, "k": marks}).replace("<", "\\u003c")
    embed(f"""<div id="c" style="height:520px"></div>
<script src="https://cdn.jsdelivr.net/npm/lightweight-charts@5.0.8/dist/lightweight-charts.standalone.production.js"></script>
<script>
const D={data}, L=LightweightCharts;
const ch=L.createChart(document.getElementById('c'),{{autoSize:true}});
const s=ch.addSeries(L.CandlestickSeries,{{upColor:'#d32f2f',downColor:'#1565c0',wickUpColor:'#d32f2f',wickDownColor:'#1565c0',borderVisible:false}});
s.setData(D.c);
D.m.forEach(m=>ch.addSeries(L.LineSeries,{{color:m.color,lineWidth:1,priceLineVisible:false,lastValueVisible:false}}).setData(m.data));
const v=ch.addSeries(L.HistogramSeries,{{priceScaleId:'vol',priceFormat:{{type:'volume'}},color:'#9e9e9e66'}});
v.setData(D.v); ch.priceScale('vol').applyOptions({{scaleMargins:{{top:0.82,bottom:0}}}});
L.createSeriesMarkers(s,D.k); ch.timeScale().fitContent();
</script>""", 530)


def tradingview_widget(symbol: str):
    cfg = json.dumps({"symbol": symbol, "interval": "D", "timezone": "Asia/Seoul", "locale": "kr",
                      "theme": "light", "autosize": True, "allow_symbol_change": True,
                      "studies": ["STD;SMA"]})
    embed(f"""<div class="tradingview-widget-container" style="height:520px;width:100%">
<div class="tradingview-widget-container__widget" style="height:100%;width:100%"></div>
<script src="https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js" async>{cfg}</script>
</div>""", 530)


# ───────────────────────── 6. 가상매매일지 ─────────────────────────
COLS = ["id", "account", "date", "ticker", "name", "side", "qty", "price", "fee", "strategy", "memo"]


def db():
    con = sqlite3.connect(DB_PATH)
    con.execute("""CREATE TABLE IF NOT EXISTS trades(
        id INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT, date TEXT, ticker TEXT, name TEXT,
        side TEXT, qty REAL, price REAL, fee REAL, strategy TEXT, memo TEXT)""")
    return con


def read_trades(account: str) -> pd.DataFrame:
    with closing(db()) as con:
        return pd.read_sql("SELECT * FROM trades WHERE account=? ORDER BY date,id", con, params=(account,))


def check_ledger(trades: pd.DataFrame, capital: float):
    """날짜순으로 재생해 잔고 부족·보유수량 초과 매도를 찾는다."""
    cash, hold = capital, {}
    for r in trades.sort_values("date", kind="stable").itertuples():
        if r.side == "매수":
            cash -= r.qty * r.price + r.fee
            hold[r.ticker] = hold.get(r.ticker, 0) + r.qty
            if cash < -1e-6:
                return f"{r.date} {r.ticker}: 가상 예수금이 부족합니다."
        else:
            if r.qty > hold.get(r.ticker, 0) + 1e-9:
                return f"{r.date} {r.ticker}: 보유수량보다 많이 팔 수 없습니다."
            hold[r.ticker] -= r.qty
            cash += r.qty * r.price - r.fee
    return None


def split_adjust(trades: pd.DataFrame, prices: dict) -> pd.DataFrame:
    """거래 이후 액면분할이 있었으면 수량·가격을 현재 기준으로 환산."""
    t = trades.copy()
    t["qty"], t["price"] = t["qty"].astype(float), t["price"].astype(float)
    for i, r in t.iterrows():
        d = prices.get(r["ticker"])
        if d is None or "Stock Splits" not in d:
            continue
        s = d.loc[d.index > pd.Timestamp(r["date"]), "Stock Splits"]
        ratio = math.prod(x for x in s.fillna(0) if x > 0)
        t.loc[i, ["qty", "price"]] = [r["qty"] * ratio, r["price"] / ratio]
    return t


def portfolio(trades: pd.DataFrame, prices: dict, capital: float):
    """일별 평가자산, 보유종목, 실현손익."""
    t = trades.sort_values(["date", "id"], kind="stable").copy()
    t["date"] = pd.to_datetime(t["date"])
    start = t["date"].iloc[0]
    days = set(t["date"])
    for tk in t["ticker"].unique():
        if tk in prices:
            days |= set(prices[tk].index[prices[tk].index >= start])
    days = sorted(days)
    closes = {tk: prices[tk]["Close"] for tk in t["ticker"].unique() if tk in prices}

    cash, hold, last_px, curve, realized = capital, {}, {}, [], []
    for day in days:
        for r in t[t["date"] == day].itertuples():
            qty, cost = hold.get(r.ticker, (0.0, 0.0))
            if r.side == "매수":
                cash -= r.qty * r.price + r.fee
                hold[r.ticker] = (qty + r.qty, cost + r.qty * r.price + r.fee)
                last_px.setdefault(r.ticker, r.price)
            else:
                avg = cost / qty
                pnl = r.qty * r.price - r.fee - avg * r.qty
                cash += r.qty * r.price - r.fee
                hold[r.ticker] = (qty - r.qty, cost - avg * r.qty)
                last_px[r.ticker] = r.price
                realized.append({"매도일": day.date(), "종목": r.name, "실현손익": pnl,
                                 "수익률(%)": pnl / (avg * r.qty) * 100, "전략": r.strategy})
        value = cash
        for tk, (qty, _) in hold.items():
            if qty > 1e-9:
                if tk in closes and day in closes[tk].index:
                    last_px[tk] = float(closes[tk].loc[day])
                value += qty * last_px[tk]
        curve.append((day, value))

    eq = pd.Series(dict(curve))
    eq = pd.concat([pd.Series({start - timedelta(days=1): capital}), eq])
    names = dict(zip(t["ticker"], t["name"]))
    holdings = []
    for tk, (qty, cost) in hold.items():
        if qty > 1e-9:
            px = last_px[tk]
            holdings.append({"종목": names[tk], "티커": tk, "수량": qty, "평균단가": cost / qty, "현재가": px,
                             "평가손익": qty * px - cost, "수익률(%)": (qty * px / cost - 1) * 100,
                             "손절선(-8%)": cost / qty * 0.92, "시세": "정상" if tk in closes else "조회실패"})
    return eq, pd.DataFrame(holdings), pd.DataFrame(realized), cash


# ───────────────────────── 7. 화면 ─────────────────────────
def pick_stock(prefix: str, krx: pd.DataFrame):
    """국내 종목 검색 또는 티커 직접 입력 → (ticker, name)."""
    manual = st.text_input("티커 직접 입력 (예: AAPL, 005930.KS) — 비우면 아래 목록 사용", key=prefix + "m").strip().upper()
    if manual:
        hit = krx[krx["Ticker"] == manual] if len(krx) else krx
        return manual, (hit["Name"].iloc[0] if len(hit) else manual)
    if not len(krx):
        return None, None
    labels = dict(zip(krx["Ticker"], krx["Name"] + " (" + krx["Code"] + ")"))
    tk = st.selectbox("국내 종목", list(labels), format_func=labels.get, key=prefix + "s")
    return tk, labels[tk].rsplit(" (", 1)[0]


def main():
    st.set_page_config(page_title="MASTERSCREEN", layout="wide")
    try:
        password = st.secrets.get("APP_PASSWORD")
    except Exception:
        password = None
    if password and st.text_input("비밀번호", type="password") != password:
        st.stop()

    st.title("MASTERSCREEN — 5대 투자 대가 검증")
    try:
        krx = load_krx()
    except Exception as e:
        st.warning(f"국내 종목목록을 불러오지 못했습니다 ({e}). CSV(Code,Name,Market)를 올리거나 티커를 직접 입력하세요.")
        up = st.file_uploader("종목목록 CSV", type="csv")
        krx = clean_universe(pd.read_csv(up, dtype={"Code": str})) if up else pd.DataFrame(columns=["Code", "Name", "Ticker"])

    with st.sidebar:
        st.header("설정")
        inflation = st.number_input("물가상승률 가정(%) — 켄 피셔용", 0.0, 20.0, 2.5, 0.1) / 100
        for label, b in (("코스피", BENCH["KOSPI"]), ("코스닥", BENCH["KOSDAQ"]), ("S&P500", BENCH["US"])):
            up_ = market_state(b)
            st.write(f"{label}: " + ("N/A" if up_ is None else "🟢 200일선 위" if up_ else "🔴 200일선 아래"))
        if st.button("데이터 새로고침"):
            st.cache_data.clear()
            st.rerun()

    tab_scan, tab_diag, tab_chart, tab_journal, tab_rule = st.tabs(
        ["종목 추천", "정밀진단", "차트(TradingView)", "가상매매일지", "판단 기준"])

    # ── 추천 ──
    with tab_scan:
        keys = st.multiselect("투자 대가", list(GURUS), default=list(GURUS), format_func=GURUS.get)
        a, b = st.columns(2)
        first = a.number_input("시가총액 순위 시작 (피셔는 중소형주 구간 권장, 예: 200)", 1, 3000, 1)
        count = b.slider("분석 종목 수 (많을수록 오래 걸림)", 30, 500, 100, 10)
        if st.button("스캔 시작", type="primary", disabled=not (keys and len(krx))):
            st.session_state["scan"] = scan(krx.iloc[first - 1:first - 1 + count], keys, inflation)
        res = st.session_state.get("scan")
        if res is not None:
            if res.empty:
                st.error("시세를 받지 못했습니다. 잠시 후 다시 시도하세요.")
            else:
                order = {"매수검토": 0, "대기(약세장)": 1, "시장확인필요": 2, "관심": 3, "판정보류": 4, "제외": 5}
                res = res.assign(_o=res["판정"].map(order)).sort_values(["_o", "점수", "RS"], ascending=[True, False, False]).drop(columns="_o")
                for k in [k for k in GURUS if GURUS[k] in set(res["대가"])]:
                    sub = res[res["대가"] == GURUS[k]]
                    top = sub[sub["판정"].isin(["매수검토", "대기(약세장)", "시장확인필요"])]
                    st.subheader(f"{GURUS[k]} — 기준 적합 {len(top)}종목")
                    if len(top):
                        st.dataframe(top.drop(columns="대가").head(20), hide_index=True)
                    else:
                        st.caption("이번 분석 범위에서는 적합 종목이 없습니다.")
                st.download_button("전체 결과 CSV", res.to_csv(index=False).encode("utf-8-sig"), "scan.csv", "text/csv")

    # ── 진단 ──
    with tab_diag:
        tk, name = pick_stock("d", krx)
        if tk and st.button("진단하기"):
            st.session_state["diag"] = (tk, name)
        if "diag" in st.session_state:
            tk, name = st.session_state["diag"]
            # RS 비교군: 국내는 시총 상위 200종목
            peers = tuple(krx["Ticker"].head(200)) if tk.endswith((".KS", ".KQ")) else ()
            prices = load_prices(tuple(dict.fromkeys(peers + (tk,))))
            x = technicals(prices.get(tk))
            if not x:
                st.error("시세가 없거나 60거래일 미만입니다.")
            else:
                rs = rs_ratings({t: technicals(d) for t, d in prices.items()}).get(tk)
                f = load_fundamentals(tk)
                up_ = market_state(bench_of(tk))
                st.subheader(f"{name} · {x['close']:,.2f} ({x['date']} 기준)")
                if not f:
                    st.warning("재무 데이터를 받지 못해 재무 조건은 N/A입니다.")
                for k in GURUS:
                    rows = evaluate(k, f, x, rs, inflation)
                    g, score, cov = grade(rows)
                    with st.expander(f"{GURUS[k]} → {verdict(k, g, up_)} · 점수 {score:.0%} · 데이터 {cov:.0%}"):
                        show = pd.DataFrame(rows)
                        show["결과"] = show["결과"].map(lambda v: "✅" if v is True else "❌" if v is False else "N/A")
                        show["필수"] = show["필수"].map(lambda v: "★" if v else "")
                        st.dataframe(show, hide_index=True)
                st.markdown("#### 매수 수량 계산 (손실 제한 방식)")
                a, b, c = st.columns(3)
                asset = a.number_input("총 투자자산", 0.0, value=10_000_000.0, step=1_000_000.0)
                risk = b.number_input("1회 최대 손실(%)", 0.1, 5.0, 1.0, 0.1)
                stop = c.number_input("손절폭(%)", 1.0, 25.0, 8.0, 0.5)
                qty = math.floor(min(asset * risk / 100 / (x["close"] * stop / 100), asset / x["close"]))
                st.info(f"{qty:,}주 · 매수금액 {qty * x['close']:,.0f} · 손절가 {x['close'] * (1 - stop / 100):,.2f}")

    # ── 차트 ──
    with tab_chart:
        tk, name = pick_stock("c", krx)
        if tk:
            sym = tv_symbol(tk)
            st.link_button(f"TradingView에서 {sym} 열기", f"https://kr.tradingview.com/chart/?symbol={sym}")
            kr = sym.startswith("KRX:")
            modes = ["내 차트(매매표시)", "TradingView 위젯"]
            mode = st.radio("차트 종류", modes, horizontal=True, index=0 if kr else 1)
            if mode == modes[1]:
                if kr:
                    st.caption("국내(KRX) 종목은 외부 위젯에서 표시가 제한될 수 있습니다. 안 보이면 '내 차트'나 위 버튼을 사용하세요.")
                tradingview_widget(sym)
            else:
                d = load_prices((tk,)).get(tk)
                if d is None:
                    st.error("시세를 받지 못했습니다.")
                else:
                    mine = pd.concat([read_trades("KRW"), read_trades("USD")])
                    lightweight_chart(d, split_adjust(mine[mine["ticker"] == tk], {tk: d}))
                    st.caption("이동평균 50(주황)·150(파랑)·200(보라) · Charts by TradingView Lightweight Charts™")

    # ── 일지 ──
    with tab_journal:
        account = st.radio("계좌", ["KRW", "USD"], horizontal=True)
        capital = st.number_input("시작 가상자금", 100.0, value=10_000_000.0 if account == "KRW" else 10_000.0, key="cap" + account)
        trades = read_trades(account)

        with st.expander("거래 기록하기", expanded=trades.empty):
            tk, name = pick_stock("j", krx)
            is_kr = bool(tk) and tk.endswith((".KS", ".KQ"))
            if tk and is_kr != (account == "KRW"):
                st.warning("국내 종목은 KRW, 해외 종목은 USD 계좌에 기록하세요.")
                tk = None
            last = None
            if tk:
                d = load_prices((tk,)).get(tk)
                last = None if d is None else float(d["Close"].iloc[-1])
            with st.form("trade", clear_on_submit=True):
                a, b, c, e = st.columns(4)
                day = a.date_input("거래일", date.today(), min_value=date.today() - timedelta(days=700), max_value=date.today())
                side = b.selectbox("구분", ["매수", "매도"])
                qty = c.number_input("수량", 1, step=1)
                price = e.number_input("체결가 (0 = 최근 종가)", 0.0)
                a, b, c = st.columns(3)
                comm = a.number_input("수수료(%)", 0.0, 1.0, 0.015, 0.001, format="%.3f")
                tax = b.number_input("매도 거래세(%)", 0.0, 1.0, 0.20 if account == "KRW" else 0.0, 0.01)
                strategy = c.selectbox("근거 전략", list(GURUS.values()) + ["기타"])
                memo = st.text_input("메모 (진입 이유, 손절·목표가)")
                if st.form_submit_button("저장", disabled=not tk):
                    px = price or last
                    if not px:
                        st.error("체결가를 입력하세요.")
                    else:
                        fee = qty * px * (comm + (tax if side == "매도" else 0)) / 100
                        row = dict(zip(COLS[1:], [account, day.isoformat(), tk, name, side, qty, px, fee, strategy, memo]))
                        new = pd.concat([trades, pd.DataFrame([{**row, "id": 10 ** 12}])], ignore_index=True)
                        hist = load_prices(tuple(sorted(new["ticker"].unique())))
                        err = check_ledger(split_adjust(new, hist), capital)
                        if err:
                            st.error(err)
                        else:
                            with closing(db()) as con, con:
                                con.execute(f"INSERT INTO trades({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))
                            st.rerun()

        if not trades.empty:
            prices = load_prices(tuple(sorted(trades["ticker"].unique())))
            adj = split_adjust(trades, prices)
            problem = check_ledger(adj, capital)
            if problem:
                st.error("시작자금 또는 기록을 확인하세요. " + problem)
            else:
                eq, holdings, realized, cash = portfolio(adj, prices, capital)
                ret = (eq / capital - 1) * 100
                mdd = (eq / eq.cummax() - 1).min() * 100
                wins = (realized["실현손익"] > 0).mean() * 100 if len(realized) else None
                m = st.columns(5)
                m[0].metric("총 평가자산", f"{eq.iloc[-1]:,.0f}")
                m[1].metric("누적수익률", f"{ret.iloc[-1]:+.2f}%")
                m[2].metric("최대낙폭(MDD)", f"{mdd:.2f}%")
                m[3].metric("승률", "N/A" if wins is None else f"{wins:.0f}%")
                m[4].metric("예수금", f"{cash:,.0f}")

                fig = go.Figure(go.Scatter(x=ret.index, y=ret, name="내 가상계좌", mode="lines+markers"))
                bkey = BENCH["KOSPI"] if account == "KRW" else BENCH["US"]
                bench = load_prices((bkey,)).get(bkey)
                if bench is not None:
                    bc = bench["Close"]
                    base = bc[bc.index <= eq.index[0]]
                    if len(base):
                        line = (bc[bc.index >= base.index[-1]] / base.iloc[-1] - 1) * 100
                        fig.add_scatter(x=line.index, y=line, name="KOSPI" if account == "KRW" else "S&P500", line=dict(dash="dot"))
                fig.update_layout(title="누적수익률 (%)", yaxis_ticksuffix="%", hovermode="x unified", height=420)
                st.plotly_chart(fig)

                st.markdown("#### 보유 종목")
                if len(holdings):
                    st.dataframe(holdings, hide_index=True)
                    for h in holdings.itertuples():
                        if h.현재가 <= h.평균단가 * 0.92:
                            st.error(f"{h.종목}: 손절선(-8%) 이탈")
                else:
                    st.caption("보유 종목 없음")
                if len(realized):
                    st.markdown("#### 실현 손익")
                    st.dataframe(realized, hide_index=True)

            st.markdown("#### 매매 기록")
            st.dataframe(trades.drop(columns="account"), hide_index=True)
            a, b = st.columns(2)
            del_id = a.selectbox("삭제할 기록 id", trades["id"])
            if a.button("삭제"):
                left = trades[trades["id"] != del_id]
                err = check_ledger(split_adjust(left, prices), capital) if len(left) else None
                if err:
                    a.error("이 기록을 지우면 장부가 맞지 않습니다. " + err)
                else:
                    with closing(db()) as con, con:
                        con.execute("DELETE FROM trades WHERE id=?", (int(del_id),))
                    st.rerun()
            b.download_button("일지 백업(CSV)", trades.to_csv(index=False).encode("utf-8-sig"), f"journal_{account}.csv", "text/csv")

        up = st.file_uploader("백업 CSV 복원 (현재 계좌 기록을 덮어씀)", type="csv", key="restore" + account)
        if up and st.button("복원 실행"):
            try:
                new = pd.read_csv(up, encoding="utf-8-sig", dtype={"memo": str})
                new = new[new["account"] == account][COLS]
                ok = len(new) and new["side"].isin(["매수", "매도"]).all() and (new[["qty", "price"]] > 0).all().all()
                if not ok:
                    st.error("이 계좌의 올바른 백업 파일이 아닙니다.")
                else:
                    with closing(db()) as con, con:
                        con.execute("DELETE FROM trades WHERE account=?", (account,))
                        new.drop(columns="id").to_sql("trades", con, if_exists="append", index=False)
                    st.rerun()
            except (KeyError, ValueError) as e:
                st.error(f"복원 실패: {e}")

    # ── 기준 ──
    with tab_rule:
        st.markdown(f"""
### 공통 판정 규칙
| 판정 | 조건 |
|---|---|
| **매수검토** | 필수조건(★) 전부 통과 + 점수 {GRADE_PASS:.0%} 이상 + (오닐·미너비니·리버모어는) 지수가 200일선 위 |
| **대기(약세장)** | 종목은 적합하지만 지수가 200일선 아래 |
| **관심** | 점수 {GRADE_WATCH:.0%} 이상 |
| **판정보류** | 데이터 충족률 {MIN_COVERAGE:.0%} 미만 또는 필수조건 데이터 없음 |
| **제외** | 그 외 |

- 점수 = 통과 조건 수 ÷ 전체 조건 수. **N/A는 통과로 치지 않습니다.**
- 손절 기본값 -8%, 1회 최대 손실은 총자산의 1%.

### 데이터 한계
- EPS 성장률은 Yahoo가 주는 최근 3년 내외 연간 자료로 계산합니다(장기 성장률의 근사치).
- RS 등급은 전 시장이 아니라 **분석한 종목들 안에서의** 순위입니다.
- 오닐의 I(기관 매수)는 신뢰할 데이터가 없어 제외했습니다.
- 리버모어는 수치 기준을 남기지 않아 피벗 돌파 원칙을 수치로 해석한 것입니다.
- 켄 피셔 기준은 1984년 『Super Stocks』를 바탕으로 한 공개 요약치이며, 피셔 본인은 이후 방식을 바꿨습니다.
- 장중에는 당일 거래량이 덜 쌓여 거래량 조건이 낮게 나옵니다. 장 마감 후 스캔하세요.
""")
        for k, v in CFG.items():
            st.write(GURUS[k], v)


if __name__ == "__main__":
    main()
