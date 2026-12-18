import io
import json
import os
import re
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import numpy as np
import pandas as pd
import requests
import yfinance as yf
import streamlit as st
import streamlit.components.v1 as components

# 1. 페이지 설정 및 API 키 로드
st.set_page_config(
    page_title="FitValue Investing — 국내·해외 전종목 5대 투자 대가 스캐너",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed"
)

gemini_api_key = ""
try:
    gemini_api_key = st.secrets.get("GEMINI_API_KEY", "") or os.environ.get("GEMINI_API_KEY", "")
except Exception:
    gemini_api_key = os.environ.get("GEMINI_API_KEY", "")

st.markdown("""
<style>
    header[data-testid="stHeader"] { display: none !important; }
    footer { display: none !important; }
    #MainMenu { display: none !important; }
    html, body, .stApp { background-color: #F6F5F0 !important; margin: 0 !important; padding: 0 !important; height: 100vh !important; overflow: hidden !important; }
    .block-container { padding: 0 !important; margin: 0 !important; max-width: 100% !important; height: 100vh !important; overflow: hidden !important; }
    div[data-testid="stHtml"], iframe { border: none !important; display: block !important; width: 100% !important; height: 100vh !important; min-height: 100vh !important; max-height: 100vh !important; }
</style>
""", unsafe_allow_html=True)

# 2. 비보통주 제외 필터 & 기본 마스터
ETF_BRANDS = ("KODEX","TIGER","ACE","SOL","RISE","PLUS","KIWOOM","HANARO","ARIRANG","KOSEF","KBSTAR","TIMEFOLIO","WOORI","FOCUS","TREX","KTOP","HK ","ETN","스팩","SPAC","리츠","REIT","인프라","맥쿼리인프라")

def is_valid_kr_common_stock(code, name):
    if not re.match(r"^\d{6}$", str(code)) or code[-1] in ("5","7","8","9"): return False
    up = str(name).upper().strip()
    if up.endswith(("우","우B","우C")) or "(전환)" in up: return False
    return not any(kw in up for kw in ETF_BRANDS)

BUILTIN_KR_MASTER = [
    ("005930","삼성전자","KOSPI"),("000660","SK하이닉스","KOSPI"),("373220","LG에너지솔루션","KOSPI"),("207940","삼성바이오로직스","KOSPI"),
    ("005380","현대차","KOSPI"),("000270","기아","KOSPI"),("068270","셀트리온","KOSPI"),("105560","KB금융","KOSPI"),
    ("055550","신한지주","KOSPI"),("086790","하나금융지주","KOSPI"),("316140","우리금융지주","KOSPI"),("138040","메리츠금융지주","KOSPI"),
    ("005490","POSCO홀딩스","KOSPI"),("003670","포스코퓨처엠","KOSPI"),("051910","LG화학","KOSPI"),("006400","삼성SDI","KOSPI"),
    ("035420","NAVER","KOSPI"),("035720","카카오","KOSPI"),("012330","현대모비스","KOSPI"),("028260","삼성물산","KOSPI"),
    ("032830","삼성생명","KOSPI"),("000810","삼성화재","KOSPI"),("009150","삼성전기","KOSPI"),("010140","삼성중공업","KOSPI"),
    ("066570","LG전자","KOSPI"),("011070","LG이노텍","KOSPI"),("017670","SK텔레콤","KOSPI"),("034730","SK","KOSPI"),
    ("012450","한화에어로스페이스","KOSPI"),("042660","한화오션","KOSPI"),("079550","LIG넥스원","KOSPI"),("064350","현대로템","KOSPI"),
    ("329180","HD현대중공업","KOSPI"),("267260","HD현대일렉트릭","KOSPI"),("298040","효성중공업","KOSPI"),("034020","두산에너빌리티","KOSPI"),
    ("015760","한국전력","KOSPI"),("042700","한미반도체","KOSPI"),("278470","에이피알","KOSPI"),("003230","삼양식품","KOSPI"),
    ("196170","알테오젠","KOSDAQ"),("247540","에코프로비엠","KOSDAQ"),("086520","에코프로","KOSDAQ"),("028300","HLB","KOSDAQ"),
    ("058470","리노공업","KOSDAQ"),("403870","HPSP","KOSDAQ"),("277810","레인보우로보틱스","KOSDAQ"),("039030","이오테크닉스","KOSDAQ"),
    ("240810","원익IPS","KOSDAQ"),("095340","ISC","KOSDAQ"),("214450","파마리서치","KOSDAQ"),("145020","휴젤","KOSDAQ"),
]

US_KO_NAMES = {
    "NVDA":"엔비디아","AMD":"에이엠디","TSM":"티에스엠씨","GLW":"코닝","AVGO":"브로드컴","MU":"마이크론","ARM":"암",
    "ASML":"ASML","AMAT":"어플라이드","LRCX":"램리서치","KLAC":"KLA","VRT":"버티브","AAPL":"애플","MSFT":"마이크로소프트",
    "AMZN":"아마존","META":"메타","GOOGL":"알파벳","ORCL":"오라클","CRM":"세일즈포스","PLTR":"팔란티어","APP":"앱러빈",
    "PANW":"팔로알토","CRWD":"크라우드스트라이크","NET":"클라우드플레어","LLY":"일라이릴리","WMT":"월마트","COST":"코스트코",
    "NFLX":"넷플릭스","JPM":"제이피모건","V":"비자","MA":"마스터카드","GEV":"GE버노바","CEG":"컨스텔레이션","VST":"비스트라",
    "RKLB":"로켓랩","TSLA":"테슬라","COIN":"코인베이스","HOOD":"로빈후드"
}

EXTRA_US_TICKERS = [
    ("NVDA","NVIDIA","Semiconductors",["NASDAQ","SP500"]),("AAPL","Apple","Big Tech",["NASDAQ","SP500"]),
    ("MSFT","Microsoft","Big Tech",["NASDAQ","SP500"]),("AMZN","Amazon","Big Tech",["NASDAQ","SP500"]),
    ("META","Meta Platforms","Big Tech",["NASDAQ","SP500"]),("GOOGL","Alphabet","Big Tech",["NASDAQ","SP500"]),
    ("TSLA","Tesla","EV & AI",["NASDAQ","SP500"]),("AVGO","Broadcom","Semiconductors",["NASDAQ","SP500"]),
    ("AMD","AMD","Semiconductors",["NASDAQ","SP500"]),("TSM","TSMC","Semiconductors",["NYSE"]),
    ("MU","Micron","Semiconductors",["NASDAQ","SP500"]),("GLW","Corning","Tech Hardware",["NYSE","SP500"]),
    ("PLTR","Palantir","AI Software",["NASDAQ","SP500"]),("ORCL","Oracle","Cloud & AI",["NYSE","SP500"]),
    ("LLY","Eli Lilly","Healthcare",["NYSE","SP500"]),("JPM","JPMorgan Chase","Financials",["NYSE","SP500"]),
    ("V","Visa","Payments",["NYSE","SP500"]),("MA","Mastercard","Payments",["NYSE","SP500"]),
    ("COST","Costco","Consumer",["NASDAQ","SP500"]),("WMT","Walmart","Consumer",["NYSE","SP500"]),
    ("NFLX","Netflix","Streaming",["NASDAQ","SP500"]),("CRWD","CrowdStrike","Cybersecurity",["NASDAQ","SP500"]),
    ("PANW","Palo Alto","Cybersecurity",["NASDAQ","SP500"]),("GEV","GE Vernova","Power",["NYSE","SP500"]),
    ("CEG","Constellation","Nuclear",["NASDAQ","SP500"]),("VST","Vistra","Power",["NYSE","SP500"]),
    ("RKLB","Rocket Lab","Space",["NASDAQ"]),("APP","AppLovin","AI Software",["NASDAQ"]),
]

UA = {"User-Agent": "Mozilla/5.0"}
NAVER_HEADERS = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148", "Referer": "https://m.stock.naver.com/"}

def num(v):
    if v is None: return None
    try: x = float(re.sub(r"[,%배원억원조\s]", "", str(v)))
    except ValueError: return None
    return x if np.isfinite(x) else None

def pos_div(a, b): return a / b if (a is not None and b is not None and b > 0) else None
def growth(cur, prev): return (cur - prev) / abs(prev) * 100.0 if (cur is not None and prev is not None and prev != 0) else None
def first_of(*vals):
    for v in vals:
        if v is not None: return v
    return None

# 3. 국내·해외 전종목 디렉토리
def fetch_naver_mobile_market_page(args):
    mkt, page = args
    out = []
    try:
        r = requests.get(f"https://m.stock.naver.com/api/stocks/marketValue/{mkt}?page={page}&pageSize=100", headers=NAVER_HEADERS, timeout=5)
        if r.status_code != 200: return out
        for s in (r.json().get("stocks") or []):
            code, name = str(s.get("itemCode") or s.get("stockCode") or "").strip(), str(s.get("stockName") or "").strip()
            if not is_valid_kr_common_stock(code, name): continue
            out.append({"ticker": code, "name": name, "market": "KR", "indices": [mkt], "price": num(s.get("closePrice")), "chg": num(s.get("fluctuationsRatio")), "mcap_eok": num(s.get("marketValue")), "searchKeys": f"{code} {name}".upper()})
    except Exception:
        pass
    return out

@st.cache_data(ttl=3600 * 6, show_spinner=False)
def get_all_market_directories():
    kr_map = {}
    tasks = [("KOSPI", p) for p in range(1, 13)] + [("KOSDAQ", p) for p in range(1, 21)]
    with ThreadPoolExecutor(max_workers=6) as ex:
        for rows in ex.map(fetch_naver_mobile_market_page, tasks):
            for item in rows:
                if item["ticker"] not in kr_map: kr_map[item["ticker"]] = item
    if len(kr_map) < 500:
        try:
            r_kind = requests.get("https://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13", headers=UA, timeout=5)
            if r_kind.status_code == 200 and len(r_kind.content) > 1000:
                tables = pd.read_html(io.BytesIO(r_kind.content), encoding="euc-kr")
                if tables:
                    for _, row in tables[0].iterrows():
                        code, name, mkt_raw = str(row.get("종목코드","")).strip().zfill(6), str(row.get("회사명","")).strip(), str(row.get("시장구분","")).strip()
                        if is_valid_kr_common_stock(code, name) and code not in kr_map:
                            kr_map[code] = {"ticker": code, "name": name, "market": "KR", "indices": ["KOSDAQ" if "코스닥" in mkt_raw else "KOSPI"], "searchKeys": f"{code} {name}".upper()}
        except Exception:
            pass
    for code, name, mkt in BUILTIN_KR_MASTER:
        if code not in kr_map: kr_map[code] = {"ticker": code, "name": name, "market": "KR", "indices": [mkt], "searchKeys": f"{code} {name}".upper()}

    us_map = {}
    for sym, eng, sec, idxs in EXTRA_US_TICKERS:
        ko = US_KO_NAMES.get(sym, "")
        disp = f"{ko} ({eng})" if ko else eng
        us_map[sym] = {"ticker": sym, "name": disp, "engName": eng, "searchKeys": f"{sym} {ko} {eng}".upper(), "market": "US", "sector": sec, "indices": list(idxs)}
    try:
        r_sp = requests.get("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", headers=UA, timeout=5)
        for _, row in pd.read_html(io.StringIO(r_sp.text))[0].iterrows():
            sym, eng, sec = str(row["Symbol"]).strip().replace(".", "-"), str(row["Security"]).strip(), str(row.get("GICS Sector","Equities")).strip()
            ko = US_KO_NAMES.get(sym, "")
            disp = f"{ko} ({eng})" if ko else eng
            if sym not in us_map: us_map[sym] = {"ticker": sym, "name": disp, "engName": eng, "searchKeys": f"{sym} {ko} {eng}".upper(), "market": "US", "sector": sec, "indices": ["SP500"]}
            elif "SP500" not in us_map[sym]["indices"]: us_map[sym]["indices"].append("SP500")
    except Exception:
        pass
    return list(kr_map.values()), list(us_map.values())

# 4. 캐시·관왕 변동 시그널·스캐너
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCAN_CACHE_FILE = os.path.join(BASE_DIR, ".full_scan_cache.json")
CROWN_HISTORY_FILE = os.path.join(BASE_DIR, ".crown_history.json")

def update_and_get_crown_signals(kr_list, us_list, now_str):
    today_tag = (datetime.utcnow() + timedelta(hours=9)).strftime("%y.%m.%d")
    hist = {"trackingStart": today_tag, "prevDate": today_tag, "KR": {}, "US": {}}
    try:
        if os.path.exists(CROWN_HISTORY_FILE):
            with open(CROWN_HISTORY_FILE, encoding="utf-8") as fp:
                loaded = json.load(fp)
            if isinstance(loaded, dict): hist.update(loaded)
    except Exception:
        pass

    def _calc(mkt, items):
        prev_map = hist.get(mkt) or {}
        signals = []
        if not prev_map:
            hist[mkt] = {x["ticker"]: int(x.get("passCount", 0)) for x in items}
            return signals
        for x in items:
            tk, cur = x["ticker"], int(x.get("passCount", 0))
            if tk not in prev_map: continue
            prev = int(prev_map[tk])
            if cur > prev and cur >= 2: signals.append({"id": x["id"], "ticker": tk, "name": x["name"], "prev": prev, "cur": cur, "dir": "UP"})
            elif cur < prev and prev >= 2: signals.append({"id": x["id"], "ticker": tk, "name": x["name"], "prev": prev, "cur": cur, "dir": "DOWN"})
        signals.sort(key=lambda s: (0 if s["dir"] == "UP" else 1, -s["cur"], -(s["cur"] - s["prev"])))
        return signals

    kr_sig, us_sig = _calc("KR", kr_list), _calc("US", us_list)
    if hist.get("prevDate") != today_tag or not os.path.exists(CROWN_HISTORY_FILE):
        hist["prevDate"] = today_tag
        hist["KR"] = {x["ticker"]: int(x.get("passCount", 0)) for x in kr_list}
        hist["US"] = {x["ticker"]: int(x.get("passCount", 0)) for x in us_list}
        try:
            with open(CROWN_HISTORY_FILE + ".tmp", "w", encoding="utf-8") as fp: json.dump(hist, fp, ensure_ascii=False)
            os.replace(CROWN_HISTORY_FILE + ".tmp", CROWN_HISTORY_FILE)
        except Exception:
            pass
    return {"trackingStart": hist.get("trackingStart", today_tag), "updatedAt": now_str, "KR": kr_sig, "US": us_sig}

def naver_json(code, path):
    try:
        r = requests.get(f"https://m.stock.naver.com/api/stock/{code}/{path}", headers=NAVER_HEADERS, timeout=3.5)
        return r.json() if r.status_code == 200 else {}
    except Exception: return {}

def naver_table(code, period):
    info = (naver_json(code, f"finance/{period}") or {}).get("financeInfo") or {}
    keys = sorted(t.get("key") for t in info.get("trTitleList", []) if t.get("key") and t.get("isConsensus") != "Y")
    return {str(row.get("title","")).strip(): [num(((row.get("columns") or {}).get(k) or {}).get("value")) for k in keys] for row in info.get("rowList", [])}

def t_last(tbl, name, back=0):
    vals = tbl.get(name) or []
    return vals[-1 - back] if len(vals) > back else None

def t_sum4(tbl, name):
    vals = (tbl.get(name) or [])[-4:]
    return sum(vals) if len(vals) == 4 and all(v is not None for v in vals) else None

def fetch_naver_bars_fast(code, count=450):
    try:
        r = requests.get(f"https://fchart.stock.naver.com/sise.nhn?symbol={code}&timeframe=day&count={count}&requestType=0", headers=UA, timeout=4)
        rows = []
        for item in re.findall(r'data="([^"]+)"', r.text):
            p = item.split("|")
            if len(p) >= 6 and len(p[0]) == 8 and (num(p[4]) or 0) > 0:
                c = num(p[4])
                rows.append((p[0], num(p[1]) or c, num(p[2]) or c, num(p[3]) or c, c, num(p[5]) or 0.0))
        return rows if len(rows) >= 30 else None
    except Exception: return None

def fetch_kr_news(code):
    items = []
    try:
        r = requests.get(f"https://m.stock.naver.com/api/news/stock/{code}?pageSize=5&page=1", headers=NAVER_HEADERS, timeout=3)
        if r.status_code == 200:
            j = r.json()
            for cl in (j if isinstance(j, list) else j.get("clusters", [])):
                for a in (cl.get("items", [cl]) if isinstance(cl, dict) else []):
                    tit = re.sub(r"<[^>]+>", "", str(a.get("title",""))).strip()
                    if tit:
                        items.append(f"[뉴스] {tit}")
                        break
    except Exception: pass
    return items[:6]

def fetch_us_news(tk):
    items = []
    try:
        for n in (yf.Ticker(tk).news or [])[:5]:
            tit = n.get("title") or (n.get("content") or {}).get("title")
            if tit: items.append(f"[US News] {tit}")
    except Exception: pass
    return items[:5]

def _eval_masters(price, ma50, ma150, ma200, ma200_slope, ma200_gap, high52, low52, pivot_gap, vol_ratio, rs_rating, eps_q, eps_y, rev_g, roe, per, pegy, psr, ey, roic, debt, ocf):
    def ge(v, x): return v is not None and v >= x
    def le(v, x): return v is not None and v <= x
    cash_ok = ocf is not None and ocf > 0
    st_o = "PASS" if (ge(eps_q,25) and (ge(rev_g,15) or ge(eps_y,20)) and ge(roe,17) and rs_rating>=80 and cash_ok) else ("WARN" if (ge(eps_q,15) and ge(roe,14) and rs_rating>=70) else "FAIL")
    st_l = "PASS" if (ge(per,0) and le(pegy,1.0) and le(debt,80) and cash_ok) else ("WARN" if (ge(per,0) and le(pegy,1.3) and le(debt,90)) else "FAIL")
    t_score = int(sum([price>ma150, price>ma200, ma150>ma200, ma200_slope>0, ma50>ma150, price>ma50, price>=low52*1.25, price>=high52*0.75]))
    st_m = "PASS" if (t_score>=7 and ma50>ma150>ma200 and ma200_slope>0) else ("WARN" if (t_score>=5 and price>ma50) else "FAIL")
    st_r = "PASS" if (-2.0<=pivot_gap<=10.0 and vol_ratio>=1.5 and price>ma50) else ("WARN" if (-5.0<=pivot_gap<=12.0 and vol_ratio>=1.15) else "FAIL")
    st_f = "PASS" if (le(psr,1.5) and le(debt,80) and cash_ok and ma200_gap>=-10.0) else ("WARN" if (le(psr,2.2) and le(debt,85) and cash_ok and ma200_gap>=-15.0) else "FAIL")
    st_g = "PASS" if (ge(ey,8.0) and ge(roic,15.0) and le(debt,80) and cash_ok) else ("WARN" if (ge(ey,6.0) and ge(roic,11.0) and le(debt,90) and cash_ok) else "FAIL")
    statuses = {"oneil": st_o, "lynch": st_l, "minervini": st_m, "livermore": st_r, "fisher": st_f, "greenblatt": st_g}
    p_cnt = sum(1 for k in ("oneil","lynch","minervini","livermore","fisher") if statuses[k] == "PASS")
    p_stg = 0
    for i, k in enumerate(("oneil","lynch","minervini","livermore","fisher"), 1):
        if statuses[k] == "PASS": p_stg = i
        else: break
    return statuses, p_cnt, p_stg, t_score

def scan_one_kr_stock(meta_item, bench_ret_6m, now_str):
    code, name, indices = meta_item["ticker"], meta_item["name"], meta_item["indices"]
    rows = fetch_naver_bars_fast(code, count=450)
    if not rows: return None
    closes, highs, vols = np.array([r[4] for r in rows], float), np.array([r[2] for r in rows], float), np.array([r[5] for r in rows], float)
    price = float(meta_item.get("price") or closes[-1])
    prev = float(closes[-2]) if len(closes) >= 2 else price
    chg_pct = float(meta_item["chg"]) if meta_item.get("chg") is not None else ((price - prev) / prev * 100 if prev > 0 else 0.0)
    closes[-1] = price

    ma50 = float(np.mean(closes[-50:])) if len(closes) >= 50 else price
    ma150 = float(np.mean(closes[-150:])) if len(closes) >= 150 else ma50
    ma200 = float(np.mean(closes[-200:])) if len(closes) >= 200 else ma150
    ma200_prev = float(np.mean(closes[-221:-21])) if len(closes) >= 221 else ma200
    ma200_slope, ma200_gap, ma50_gap = ma200 - ma200_prev, (price - ma200)/ma200*100 if ma200>0 else 0.0, (price - ma50)/ma50*100 if ma50>0 else 0.0
    high52, low52 = float(np.max(closes[-252:])), float(np.min(closes[-252:]))
    ret_6d = (price/float(closes[-7])-1)*100 if len(closes)>=7 else chg_pct
    ret_20d = (price/float(closes[-21])-1)*100 if len(closes)>=21 else ret_6d
    ret_6m = (price/float(closes[-126])-1)*100 if len(closes)>=126 else 0.0
    rs_rating = float(np.clip(50 + (ret_6m - bench_ret_6m) * 1.1, 10, 99))
    rets = np.diff(closes) / closes[:-1]
    vol_w = float(np.std(rets[-5:]) * np.sqrt(5) * 100) if len(rets)>=5 else 4.0
    vol_m = float(np.std(rets[-20:]) * np.sqrt(20) * 100) if len(rets)>=20 else 7.0
    pivot_price = float(np.max(highs[-21:-1])) if len(highs)>=21 else high52
    pivot_gap = (price - pivot_price)/pivot_price*100 if pivot_price>0 else 0.0
    avg_vol20 = float(np.mean(vols[-21:-1])) if len(vols)>=21 else float(np.mean(vols))
    vol_ratio = float(vols[-1])/avg_vol20 if avg_vol20>0 else 1.0

    integ = naver_json(code, "integration")
    items = {str(i.get("code","")): i.get("value") for i in integ.get("totalInfos", [])}
    q, a = naver_table(code, "quarter"), naver_table(code, "annual")
    mcap_eok = meta_item.get("mcap_eok")
    if not mcap_eok and items.get("marketValue"):
        s_mv = str(items.get("marketValue")).replace(",","").replace(" ","")
        jo, ek = re.search(r"(\d+)조", s_mv), re.search(r"(\d+)억", s_mv)
        if jo or ek: mcap_eok = (int(jo.group(1))*10000 if jo else 0) + (int(ek.group(1)) if ek else 0)
    mcap = mcap_eok * 1e8 if (mcap_eok and mcap_eok > 0) else None
    eps_ttm, bps, div_y = first_of(t_sum4(q,"EPS"), num(items.get("eps"))), first_of(t_last(q,"BPS"), num(items.get("bps"))), num(items.get("dividendYieldRatio"))
    rev_eok, op_eok = t_sum4(q,"매출액"), t_sum4(q,"영업이익")
    rev, ebit = (rev_eok*1e8 if rev_eok is not None else None), (op_eok*1e8 if op_eok is not None else None)
    roe, debt = first_of(t_last(a,"ROE"), t_last(q,"ROE")), first_of(t_last(q,"부채비율"), t_last(a,"부채비율"))
    eps_q, eps_y, rev_g = growth(t_last(q,"EPS"), t_last(q,"EPS",4)), growth(t_last(a,"EPS"), t_last(a,"EPS",1)), growth(t_last(q,"매출액"), t_last(q,"매출액",4))
    per = pos_div(price, eps_ttm) if (eps_ttm is not None and eps_ttm > 0) else None
    pbr, psr = pos_div(price, bps), pos_div(mcap, rev)
    ey = round((ebit/mcap)*100.0, 2) if (ebit is not None and mcap and mcap>0) else None
    roic = round(roe/(1.0+max(debt or 0.0, 0.0)/220.0), 2) if (roe is not None and roe>0) else roe
    g = first_of(eps_y, eps_q)
    pegy = round(per/(g+(div_y or 0.0)), 2) if (per is not None and g is not None and g+(div_y or 0.0)>0) else None
    ocf = ebit
    statuses, pass_cnt, pipe_stage, trend_score = _eval_masters(price, ma50, ma150, ma200, ma200_slope, ma200_gap, high52, low52, pivot_gap, vol_ratio, rs_rating, eps_q, eps_y, rev_g, roe, per, pegy, psr, ey, roic, debt, ocf)

    bars_list = []
    for i in range(max(0, len(rows)-210), len(rows)):
        r = rows[i]
        bars_list.append({
            "date": f"{r[0][:4]}-{r[0][4:6]}-{r[0][6:8]}", "open": round(r[1],2), "high": round(r[2],2), "low": round(r[3],2),
            "close": round(price if i==len(rows)-1 else r[4], 2), "volume": r[5],
            "ma50": round(float(np.mean(closes[i-49:i+1])),2) if i>=49 else None,
            "ma150": round(float(np.mean(closes[i-149:i+1])),2) if i>=149 else None,
            "ma200": round(float(np.mean(closes[i-199:i+1])),2) if i>=199 else None,
        })
    r2 = lambda v: None if v is None else round(float(v), 2)
    return {
        "id": f"KR:{code}", "market": "KR", "exchange": indices[0], "ticker": code, "name": name, "indices": indices, "fetchedAt": now_str,
        "price": round(price,2), "changePct": round(chg_pct,2), "mcapEok": r2(mcap_eok), "ret6d": round(ret_6d,2), "ret20d": round(ret_20d,2),
        "ma50GapPct": round(ma50_gap,2), "per": r2(per), "pbr": r2(pbr), "psr": r2(psr), "pegy": r2(pegy), "divYield": r2(div_y),
        "roe": r2(roe), "roic": r2(roic), "earningsYield": r2(ey), "debtRatio": r2(debt), "isLoss": (eps_ttm is not None and eps_ttm<=0),
        "epsGrowthQ": r2(eps_q), "epsGrowthY": r2(eps_y), "revGrowth": r2(rev_g), "ocfTtm": ocf, "rsRating": round(rs_rating,1),
        "ma50": round(ma50,2), "ma150": round(ma150,2), "ma200": round(ma200,2), "ma200Slope": round(ma200_slope,4), "ma200GapPct": round(ma200_gap,2),
        "high52w": round(high52,2), "low52w": round(low52,2), "volW": round(vol_w,2), "volM": round(vol_m,2), "pivotPrice": round(pivot_price,2),
        "pivotGapPct": round(pivot_gap,2), "volRatio": round(vol_ratio,2), "trendScore": trend_score, "statuses": statuses,
        "passCount": pass_cnt, "pipelineStage": pipe_stage, "bars": bars_list
    }

def scan_one_us_stock(meta_item, df_bars, bench_ret_6m, now_str):
    sym, name, indices = meta_item["ticker"], meta_item["name"], meta_item["indices"]
    if df_bars is None or len(df_bars) < 30: return None
    closes, highs, vols = df_bars["Close"].to_numpy(float), df_bars["High"].to_numpy(float), df_bars["Volume"].to_numpy(float)
    price = float(closes[-1])
    prev = float(closes[-2]) if len(closes) >= 2 else price
    chg_pct = (price - prev)/prev*100 if prev > 0 else 0.0
    ma50 = float(np.mean(closes[-50:])) if len(closes)>=50 else price
    ma150 = float(np.mean(closes[-150:])) if len(closes)>=150 else ma50
    ma200 = float(np.mean(closes[-200:])) if len(closes)>=200 else ma150
    ma200_prev = float(np.mean(closes[-221:-21])) if len(closes)>=221 else ma200
    ma200_slope, ma200_gap, ma50_gap = ma200 - ma200_prev, (price-ma200)/ma200*100 if ma200>0 else 0.0, (price-ma50)/ma50*100 if ma50>0 else 0.0
    high52, low52 = float(np.max(closes[-252:])), float(np.min(closes[-252:]))
    ret_6d = (price/float(closes[-7])-1)*100 if len(closes)>=7 else chg_pct
    ret_20d = (price/float(closes[-21])-1)*100 if len(closes)>=21 else ret_6d
    ret_6m = (price/float(closes[-126])-1)*100 if len(closes)>=126 else 0.0
    rs_rating = float(np.clip(50 + (ret_6m - bench_ret_6m)*1.1, 10, 99))
    rets = np.diff(closes)/closes[:-1]
    vol_w = float(np.std(rets[-5:])*np.sqrt(5)*100) if len(rets)>=5 else 4.0
    vol_m = float(np.std(rets[-20:])*np.sqrt(20)*100) if len(rets)>=20 else 7.0
    pivot_price = float(np.max(highs[-21:-1])) if len(highs)>=21 else high52
    pivot_gap = (price-pivot_price)/pivot_price*100 if pivot_price>0 else 0.0
    avg_vol20 = float(np.mean(vols[-21:-1])) if len(vols)>=21 else float(np.mean(vols))
    vol_ratio = float(vols[-1])/avg_vol20 if avg_vol20>0 else 1.0

    try: info = yf.Ticker(sym).info or {}
    except Exception: info = {}
    shares = num(info.get("sharesOutstanding"))
    mcap = (price * shares) if (shares and shares>0) else num(info.get("marketCap"))
    ni, tot_rev, ebitda = num(info.get("netIncomeToCommon")), num(info.get("totalRevenue")), num(info.get("ebitda") or info.get("operatingCashflow"))
    tot_debt, tot_cash, bv = num(info.get("totalDebt")) or 0.0, num(info.get("totalCash")) or 0.0, num(info.get("bookValue"))
    per = pos_div(mcap, ni) if (mcap and ni and ni>0) else num(info.get("trailingPE") or info.get("forwardPE"))
    pbr = pos_div(price, bv) if (bv and bv>0) else num(info.get("priceToBook"))
    psr = pos_div(mcap, tot_rev) if (mcap and tot_rev and tot_rev>0) else num(info.get("priceToSalesTrailing12Months"))
    roe = num(info.get("returnOnEquity"))
    roe = roe * 100.0 if roe is not None else None
    debt = num(info.get("debtToEquity"))
    eps_q = num(info.get("earningsQuarterlyGrowth") or info.get("earningsGrowth"))
    eps_q = eps_q * 100.0 if eps_q is not None else None
    rev_g = num(info.get("revenueGrowth"))
    rev_g = rev_g * 100.0 if rev_g is not None else None
    ocf = num(info.get("operatingCashflow"))
    div_rate = num(info.get("dividendRate") or info.get("trailingAnnualDividendRate"))
    div_y = round((div_rate/price)*100.0, 2) if (div_rate is not None and price>0) else 0.0
    if div_y > 20.0: div_y = 0.0
    ev = max(mcap+tot_debt-tot_cash, mcap*0.7) if mcap else None
    ey = round((ebitda/ev)*100.0, 2) if (ebitda and ev and ev>0) else None
    roic = round(roe/(1.0+max(debt or 0.0, 0.0)/220.0), 2) if (roe is not None and roe>0) else roe
    pegy = round(per/(eps_q+div_y), 2) if (per and per>0 and eps_q and eps_q+div_y>0) else None
    statuses, pass_cnt, pipe_stage, trend_score = _eval_masters(price, ma50, ma150, ma200, ma200_slope, ma200_gap, high52, low52, pivot_gap, vol_ratio, rs_rating, eps_q, eps_q, rev_g, roe, per, pegy, psr, ey, roic, debt, ocf)

    bars_list = []
    for i in range(max(0, len(df_bars)-210), len(df_bars)):
        dt, r = df_bars.index[i], df_bars.iloc[i]
        bars_list.append({
            "date": str(dt)[:10], "open": round(float(r["Open"]),2), "high": round(float(r["High"]),2), "low": round(float(r["Low"]),2),
            "close": round(float(r["Close"]),2), "volume": float(r["Volume"]),
            "ma50": round(float(np.mean(closes[i-49:i+1])),2) if i>=49 else None,
            "ma150": round(float(np.mean(closes[i-149:i+1])),2) if i>=149 else None,
            "ma200": round(float(np.mean(closes[i-199:i+1])),2) if i>=199 else None,
        })
    r2 = lambda v: None if v is None else round(float(v), 2)
    return {
        "id": f"US:{sym}", "market": "US", "exchange": indices[0], "ticker": sym, "name": name, "indices": indices, "fetchedAt": now_str,
        "price": round(price,2), "changePct": round(chg_pct,2), "mcapEok": None, "ret6d": round(ret_6d,2), "ret20d": round(ret_20d,2),
        "ma50GapPct": round(ma50_gap,2), "per": r2(per), "pbr": r2(pbr), "psr": r2(psr), "pegy": r2(pegy), "divYield": r2(div_y),
        "roe": r2(roe), "roic": r2(roic), "earningsYield": r2(ey), "debtRatio": r2(debt), "isLoss": (ni is not None and ni<=0),
        "epsGrowthQ": r2(eps_q), "epsGrowthY": r2(eps_q), "revGrowth": r2(rev_g), "ocfTtm": ocf, "rsRating": round(rs_rating,1),
        "ma50": round(ma50,2), "ma150": round(ma150,2), "ma200": round(ma200,2), "ma200Slope": round(ma200_slope,4), "ma200GapPct": round(ma200_gap,2),
        "high52w": round(high52,2), "low52w": round(low52,2), "volW": round(vol_w,2), "volM": round(vol_m,2), "pivotPrice": round(pivot_price,2),
        "pivotGapPct": round(pivot_gap,2), "volRatio": round(vol_ratio,2), "trendScore": trend_score, "statuses": statuses,
        "passCount": pass_cnt, "pipelineStage": pipe_stage, "bars": bars_list
    }

@st.cache_resource
def global_scanner_store():
    kr, us, upd = {}, {}, ""
    try:
        if os.path.exists(SCAN_CACHE_FILE):
            with open(SCAN_CACHE_FILE, encoding="utf-8") as fp:
                d = json.load(fp)
            kr, us, upd = d.get("KR", {}), d.get("US", {}), d.get("updatedAt", "")
    except Exception: pass
    return {"KR": kr, "US": us, "updatedAt": upd, "lock": threading.Lock(), "running": False}

def persist_scan_cache(store):
    try:
        with store["lock"]:
            with open(SCAN_CACHE_FILE + ".tmp", "w", encoding="utf-8") as fp: json.dump({"updatedAt": store["updatedAt"], "KR": store["KR"], "US": store["US"]}, fp, ensure_ascii=False)
            os.replace(SCAN_CACHE_FILE + ".tmp", SCAN_CACHE_FILE)
    except Exception: pass

def start_full_universe_scanner(store, kr_dir, us_dir):
    if store["running"]: return
    kr_todo = [x for x in kr_dir if x["ticker"] not in store["KR"]]
    us_todo = [x for x in us_dir if x["ticker"] not in store["US"]]
    if not kr_todo and not us_todo: return
    store["running"] = True
    now_str = (datetime.utcnow() + timedelta(hours=9)).strftime("%Y.%m.%d %H:%M KST")
    store["updatedAt"] = now_str

    def worker():
        try:
            bench_kr, bench_us = 0.0, 0.0
            try:
                b_raw = yf.download(["^KS11", "^GSPC"], period="2y", group_by="ticker", progress=False)
                for m_k, b_sym in (("KR","^KS11"), ("US","^GSPC")):
                    bdf = b_raw[b_sym].dropna(subset=["Close"])
                    if len(bdf) >= 126:
                        r6 = (float(bdf["Close"].iloc[-1]) / float(bdf["Close"].iloc[-126]) - 1) * 100
                        if m_k == "KR": bench_kr = r6
                        else: bench_us = r6
            except Exception: pass
            if kr_todo:
                with ThreadPoolExecutor(max_workers=4) as ex:
                    for idx, rec in enumerate(ex.map(lambda it: scan_one_kr_stock(it, bench_kr, now_str), kr_todo), 1):
                        if rec:
                            with store["lock"]: store["KR"][rec["ticker"]] = rec
                        if idx % 25 == 0: persist_scan_cache(store)
                persist_scan_cache(store)
            if us_todo:
                for start_i in range(0, len(us_todo), 20):
                    sub = us_todo[start_i:start_i + 20]
                    try: raw_us = yf.download([x["ticker"] for x in sub], period="2y", group_by="ticker", threads=True, progress=False, auto_adjust=True)
                    except Exception: raw_us = None
                    with ThreadPoolExecutor(max_workers=4) as ex:
                        for rec in ex.map(lambda it: scan_one_us_stock(it, raw_us[it["ticker"]].dropna(subset=["Close"]) if raw_us is not None else None, bench_us, now_str), sub):
                            if rec:
                                with store["lock"]: store["US"][rec["ticker"]] = rec
                    persist_scan_cache(store)
        finally:
            store["running"] = False
            persist_scan_cache(store)
    threading.Thread(target=worker, daemon=True).start()

# 5. 메인 실행부
try:
    kr_dir, us_dir = get_all_market_directories()
    store = global_scanner_store()
    if len(store["KR"]) < 15:
        now_init = (datetime.utcnow() + timedelta(hours=9)).strftime("%Y.%m.%d %H:%M KST")
        with ThreadPoolExecutor(max_workers=4) as ex:
            for r in ex.map(lambda it: scan_one_kr_stock(it, 0.0, now_init), kr_dir[:20]):
                if r: store["KR"][r["ticker"]] = r
        store["updatedAt"] = now_init
        persist_scan_cache(store)
    if len(store["US"]) < 10:
        now_init = store["updatedAt"] or (datetime.utcnow() + timedelta(hours=9)).strftime("%Y.%m.%d %H:%M KST")
        seed_us = us_dir[:15]
        try: raw_s = yf.download([x["ticker"] for x in seed_us], period="2y", group_by="ticker", threads=True, progress=False, auto_adjust=True)
        except Exception: raw_s = None
        with ThreadPoolExecutor(max_workers=4) as ex:
            for r in ex.map(lambda it: scan_one_us_stock(it, raw_s[it["ticker"]].dropna(subset=["Close"]) if raw_s is not None else None, 0.0, now_init), seed_us):
                if r: store["US"][r["ticker"]] = r
        persist_scan_cache(store)

    start_full_universe_scanner(store, kr_dir, us_dir)

    if st.query_params.get("rescan") == "1":
        with store["lock"]:
            store["KR"].clear()
            store["US"].clear()
        try:
            if os.path.exists(SCAN_CACHE_FILE): os.remove(SCAN_CACHE_FILE)
            del st.query_params["rescan"]
        except Exception: pass
        st.rerun()

    query_str, open_id, lookup_warn = st.query_params.get("q","").strip(), st.query_params.get("open","").strip(), ""
    if query_str:
        up_q = query_str.upper()
        hit_dir = next((x for x in (kr_dir + us_dir) if up_q in (x["ticker"].upper(), x["name"].upper())), None) or next((x for x in (kr_dir + us_dir) if up_q in x["searchKeys"]), None)
        if hit_dir:
            tk, mk = hit_dir["ticker"], hit_dir["market"]
            if mk == "KR" and tk not in store["KR"]:
                rec_new = scan_one_kr_stock(hit_dir, 0.0, store["updatedAt"] or "실시간")
                if rec_new: store["KR"][tk] = rec_new
            elif mk == "US" and tk not in store["US"]:
                df_u = yf.download(tk, period="2y", progress=False, auto_adjust=True)
                if isinstance(df_u.columns, pd.MultiIndex): df_u.columns = df_u.columns.get_level_values(0)
                rec_new = scan_one_us_stock(hit_dir, df_u.dropna(subset=["Close"]), 0.0, store["updatedAt"] or "실시간")
                if rec_new: store["US"][tk] = rec_new
            open_id = f"{mk}:{tk}"
        else:
            lookup_warn = f"'{query_str}' 종목을 전종목 디렉토리에서 찾지 못했습니다."

    detail_news = {}
    if open_id and ":" in open_id:
        dm, dt = open_id.split(":", 1)
        detail_news[dt] = fetch_kr_news(dt) if dm == "KR" else fetch_us_news(dt)

    kr_list, us_list = list(store["KR"].values()), list(store["US"].values())
    signals = update_and_get_crown_signals(kr_list, us_list, store["updatedAt"])

    payload_json = json.dumps({
        "KR": {"ok": True, "source": f"국내 전종목 스캐너 ({len(kr_list):,} / {len(kr_dir):,}개)", "fetchedAt": store["updatedAt"], "verifiedDb": {"updatedAt": store["updatedAt"], "stocks": kr_list}},
        "US": {"ok": True, "source": f"미국 전종목 스캐너 ({len(us_list):,} / {len(us_dir):,}개)", "fetchedAt": store["updatedAt"], "verifiedDb": {"updatedAt": store["updatedAt"], "stocks": us_list}},
        "DIR": kr_dir + us_dir, "DETAIL_NEWS": detail_news, "SIGNALS": signals,
        "SCAN_STATUS": {"running": store["running"], "krDone": len(kr_list), "krTotal": len(kr_dir), "usDone": len(us_list), "usTotal": len(us_dir)},
        "OPEN": open_id, "LOOKUP_WARN": lookup_warn, "GEMINI_KEY": gemini_api_key
    }, ensure_ascii=False).replace("</", "<\\/")

    # 6. 프론트엔드 (풀버전 UI + 시그널 배너 + 천단위 콤마 + 긴 150/200일선 + 하단 여백)
    full_html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>FitValue Investing</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <script src="https://unpkg.com/lightweight-charts@4.2.3/dist/lightweight-charts.standalone.production.js"></script>
  <style>
    :root {{ --bg-app:#F6F5F0;--bg-header:#F6F5F0;--bg-card:#FFFFFF;--bg-sub:#EFEDE6;--bg-hover:#E7E4DA;--border-main:#DCD8CC;--border-strong:#C5C0B2;--text-primary:#111827;--text-secondary:#374151;--text-muted:#6B7280;--accent-gold:#D97706;--accent-green:#059669;--accent-red:#DC2626;--accent-blue:#1D4ED8;--accent-purple:#7C3AED; }}
    body.theme-onyx {{ --bg-app:#07090D;--bg-header:#07090D;--bg-card:#11151C;--bg-sub:#0B0E14;--bg-hover:#19202B;--border-main:#2A3241;--border-strong:#3B4659;--text-primary:#F8FAFC;--text-secondary:#CBD5E1;--text-muted:#94A3B8;--accent-gold:#F59E0B;--accent-green:#22C55E;--accent-red:#F43F5E;--accent-blue:#38BDF8;--accent-purple:#C084FC; }}
    html,body {{ height:100vh;margin:0;padding:0;overflow-y:auto;overflow-x:hidden;background:var(--bg-app);color:var(--text-primary);font-family:Inter,-apple-system,"Noto Sans KR",sans-serif; }}
    .tabular-nums {{ font-variant-numeric:tabular-nums; }}
    .fv-header {{ background:var(--bg-header);border-bottom:1px solid var(--border-main); }}
    .fv-card {{ background:var(--bg-card);border:1px solid var(--border-main);box-shadow:0 2px 8px rgba(17,24,39,.04); }}
    .fv-sub {{ background:var(--bg-sub);border:1px solid var(--border-main); }}
    .fv-sticky-th {{ position:sticky;top:0;z-index:30;background:var(--bg-sub);box-shadow:0 2px 4px rgba(0,0,0,.06),inset 0 -1px 0 var(--border-strong); }}
    .fv-input {{ background:var(--bg-card);border:1px solid var(--border-strong);color:var(--text-primary); }}
    .fv-row:hover {{ background:var(--bg-hover); }}
    .fv-text-main {{ color:var(--text-primary); }}.fv-text-sub {{ color:var(--text-secondary); }}.fv-text-muted {{ color:var(--text-muted); }}
    .fv-up {{ color:var(--accent-green); }}.fv-down {{ color:var(--accent-red); }}.fv-gold {{ color:var(--accent-gold); }}.fv-blue {{ color:var(--accent-blue); }}.fv-purple {{ color:var(--accent-purple); }}
  </style>
  <script>window.__MS_DATA__ = {payload_json}; const _origFetch = window.fetch.bind(window);</script>
</head>
<body class="antialiased">
  <header class="fv-header"><div class="max-w-7xl mx-auto px-4 sm:px-6 py-3 space-y-2.5">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <button id="brand-home-btn" type="button" class="flex items-center gap-3 text-left">
        <div class="w-9 h-9 rounded-xl bg-emerald-600 text-white flex items-center justify-center font-extrabold">FV</div>
        <div><div class="flex items-center gap-2"><span class="text-base sm:text-lg font-extrabold">FitValue <span class="fv-up">Investing</span></span><span class="px-2 py-0.5 text-[10px] font-bold rounded-full bg-emerald-500/15 fv-up border border-emerald-500/35">● 국내·미국 전종목 풀스캔</span></div><p id="header-subtitle" class="text-[11px] fv-text-muted">윌리엄 오닐 · 피터 린치 · 마크 미너비니 · 제시 리버모어 · 켄 피셔 5대 투자대가 검증</p></div>
      </button>
      <div class="flex flex-wrap items-center gap-2">
        <button id="theme-toggle-btn" type="button" data-action="toggle-theme" class="px-3 py-2 rounded-xl text-xs font-extrabold fv-card">🌙 다크(오닉스)</button>
        <button type="button" data-action="toggle-ai-drawer" class="px-3 py-2 rounded-xl text-xs font-extrabold bg-indigo-600 text-white">✨ Gemini AI 질문</button>
        <button type="button" data-action="open-portfolio-backtest" class="px-3 py-2 rounded-xl text-xs font-bold bg-amber-500/15 border border-amber-500/40 fv-gold">📊 백테스트</button>
        <button id="toggle-guide-btn" type="button" class="px-3 py-2 rounded-xl text-xs font-semibold fv-card fv-text-sub">⚙ 5대 기준</button>
        <button type="button" data-action="sync-scan" class="px-3 py-2 rounded-xl text-xs font-bold fv-card fv-blue">↻ 스캔반영 ({len(kr_list):,}/{len(kr_dir):,})</button>
      </div>
    </div>
    <div id="search-wrapper" class="relative"><div class="flex gap-2"><input id="global-search-input" type="text" autocomplete="off" placeholder="국내({len(kr_dir):,}개)·미국({len(us_dir):,}개) 전종목 검색 (삼, 현, 아, 에이피알, 코닝, GLW...)" class="flex-1 px-4 py-2 text-sm rounded-xl fv-input outline-none" /><button id="search-submit-btn" type="button" class="px-4 py-2 rounded-xl text-xs sm:text-sm font-bold bg-emerald-600 text-white">정밀진단</button></div><div id="search-dropdown" class="hidden absolute left-0 right-0 mt-1.5 fv-card rounded-xl shadow-2xl overflow-hidden z-[90] max-h-80 overflow-y-auto"></div></div>
  </div></header>
  <main id="main-root" class="max-w-7xl mx-auto px-4 sm:px-6 pt-4 pb-24 space-y-4"></main>
  <div id="backtest-modal-root" style="display:none;" class="hidden fixed inset-0 z-[100] bg-black/65 flex items-center justify-center p-4 overflow-y-auto"></div>
  <div id="ai-drawer-root" style="display:none;" class="fixed top-0 right-0 bottom-0 z-[110] w-full sm:w-[450px] fv-card border-l border-indigo-500/40 shadow-2xl flex flex-col pb-12"></div>
  <script>
    (function () {{
      var t0="ivory", s5="fisher"; try {{ t0=localStorage.getItem("fv_ui_theme")||"ivory"; s5=localStorage.getItem("fv_slot5_master")||"fisher"; }} catch(e){{}}
      var state = {{
        theme:t0, slot5Master:s5==="greenblatt"?"greenblatt":"fisher", market:"KR", selectedIndex:"ALL",
        filterMode:"COMBO", comboLogic:"AND", stageFilter:"ALL", signalFilter:"UP",
        comboSelected:{{oneil:false,lynch:false,minervini:false,livermore:false,fisher:false,greenblatt:false}},
        minCrowns:0, includeWarn:false, shortTrendMode:false, sortKey:"passCount", sortDir:"desc", visibleLimit:200,
        selectedStock:null, showGuide:false,
        stocksByMarket:{{ KR:window.__MS_DATA__.KR.verifiedDb.stocks||[], US:window.__MS_DATA__.US.verifiedDb.stocks||[] }},
        metaByMarket:{{ KR:window.__MS_DATA__.KR, US:window.__MS_DATA__.US }},
        ai:{{ open:false, apiKey:window.__MS_DATA__.GEMINI_KEY||localStorage.getItem("fv_gemini_key")||"", input:"", loading:false, messages:[{{role:"assistant",text:"종목을 선택하고 진입 타점·과열도·손절가·재료를 질문해 보세요."}}] }},
        backtest:{{ open:false, mode:"PORTFOLIO", market:"KR", ticker:"", error:"", result:null }}
      }};
      const keys5 = () => ["oneil","lynch","minervini","livermore",state.slot5Master];
      const passCnt = s => keys5().reduce((a,k)=>a+((s.statuses&&s.statuses[k]==="PASS")?1:0),0);
      const pipeStg = s => {{ let n=0; for(const k of keys5()){{ if(s.statuses&&s.statuses[k]==="PASS") n++; else break; }} return n; }};
      const isNum = v => typeof v==="number" && isFinite(v);
      const esc = v => String(v==null?"":v).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
      const fmtPx = (v,m) => !isNum(v)?"N/A":(m==="KR"?Math.round(v).toLocaleString()+"원":"$"+v.toLocaleString(undefined,{{minimumFractionDigits:2,maximumFractionDigits:2}}));
      const fmtPct = (v,p) => !isNum(v)?"N/A":((p&&v>0?"+":"")+v.toFixed(1)+"%");
      const isShort = s => {{ const st=s.statuses||{{}}; return (st.minervini==="PASS"||st.minervini==="WARN")&&s.price>s.ma50&&(st.livermore==="PASS"||st.livermore==="WARN")&&s.volRatio>=1.2&&s.pivotGapPct>=-3&&s.pivotGapPct<=12&&isNum(s.changePct)&&s.changePct>=0.5; }};
      function applyTheme(t) {{ state.theme=t==="onyx"?"onyx":"ivory"; document.body.classList.toggle("theme-onyx",state.theme==="onyx"); const b=document.getElementById("theme-toggle-btn"); if(b) b.innerHTML=state.theme==="onyx"?"☀️ 아이보리":"🌙 다크(오닉스)"; try{{localStorage.setItem("fv_ui_theme",state.theme);}}catch(e){{}} }}
      applyTheme(state.theme);

      function avatar(id,sz) {{
        const c=sz||"w-10 h-10";
        const m={{oneil:"#064E3B",lynch:"#451A03",minervini:"#172554",livermore:"#4C0519",greenblatt:"#115E59",fisher:"#2E1065"}};
        return `<svg viewBox="0 0 64 64" class="${{c}} rounded-full shrink-0 border-2 border-white/40"><circle cx="32" cy="32" r="31" fill="${{m[id]||"#2E1065"}}"/><circle cx="32" cy="26" r="12" fill="#F1C27D"/><path d="M14 58c2-11 10-16 18-16s16 5 18 16" fill="#1E293B"/></svg>`;
      }}
      function pill(st) {{ return st==="PASS"?`<span class="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-500/20 fv-up">● 통과</span>`:st==="WARN"?`<span class="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-amber-500/20 fv-gold">▲ 임박</span>`:`<span class="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-rose-500/15 fv-down">✕ 탈락</span>`; }}
      function dot(st,lb) {{ const c=st==="PASS"?"bg-emerald-500/20 fv-up border-emerald-500/45":st==="WARN"?"bg-amber-500/20 fv-gold border-amber-500/40":"bg-rose-500/10 fv-down border-rose-500/30"; return `<span class="inline-flex items-center justify-center w-5 h-5 rounded-md text-[10px] font-extrabold border ${{c}}">${{lb}}</span>`; }}
      const scoped = arr => state.selectedIndex==="ALL"?arr:arr.filter(s=>Array.isArray(s.indices)&&s.indices.includes(state.selectedIndex));
      const cntCombo = (arr,ks) => scoped(arr).filter(s=>ks.every(k=>{{const st=s.statuses?s.statuses[k]:""; return st==="PASS"||(state.includeWarn&&st==="WARN");}})).length;
      function filtered(arr) {{
        const allK=keys5(), list=scoped(arr).filter(s=>{{
          if(state.shortTrendMode) return isShort(s);
          if(state.filterMode==="PIPELINE") return Number(state.stageFilter||0)>0?pipeStg(s)>=Number(state.stageFilter):true;
          if(state.minCrowns>0) return passCnt(s)>=state.minCrowns;
          const sel=allK.filter(k=>state.comboSelected[k]); if(!sel.length) return true;
          return state.comboLogic==="OR"?sel.some(k=>s.statuses[k]==="PASS"||(state.includeWarn&&s.statuses[k]==="WARN")):sel.every(k=>s.statuses[k]==="PASS"||(state.includeWarn&&s.statuses[k]==="WARN"));
        }});
        const d=state.sortDir==="asc"?1:-1, k=state.sortKey||"passCount";
        return list.sort((a,b)=>k==="name"?String(a.name).localeCompare(String(b.name))*d:(((k==="passCount"?passCnt(a):(isNum(a[k])?a[k]:(d===1?1e15:-1e15)))-(k==="passCount"?passCnt(b):(isNum(b[k])?b[k]:(d===1?1e15:-1e15))))*d||(passCnt(b)-passCnt(a))));
      }}

      let chartInst=null;
      function mountChart(stock) {{
        const box=document.getElementById("lw_chart_box"); if(!box||!window.LightweightCharts) return;
        if(chartInst){{try{{chartInst.remove();}}catch(e){{}}chartInst=null;}}
        const bars=stock.bars||[]; if(!bars.length){{box.innerHTML=`<button data-action="force-rescan" class="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-bold">🔄 재스캔으로 차트 채우기</button>`;return;}}
        box.textContent=""; const isKR=stock.market==="KR", ox=state.theme==="onyx";
        const ch=window.LightweightCharts.createChart(box,{{
          autoSize:true,
          layout:{{background:{{type:"solid",color:ox?"#07090D":"#FFFFFF"}},textColor:ox?"#94A3B8":"#374151",fontSize:11}},
          grid:{{vertLines:{{color:ox?"rgba(42,50,65,.55)":"rgba(220,216,204,.65)"}},horzLines:{{color:ox?"rgba(42,50,65,.55)":"rgba(220,216,204,.65)"}}}},
          localization:{{locale:isKR?"ko-KR":"en-US",priceFormatter:p=>isKR?Math.round(p).toLocaleString("ko-KR"):"$"+p.toLocaleString("en-US",{{minimumFractionDigits:2,maximumFractionDigits:2}})}}
        }}); chartInst=ch;
        const cs=ch.addCandlestickSeries({{upColor:isKR?"#DC2626":"#059669",downColor:isKR?"#2563EB":"#DC2626",borderUpColor:isKR?"#DC2626":"#059669",borderDownColor:isKR?"#2563EB":"#DC2626"}});
        cs.priceScale().applyOptions({{scaleMargins:{{top:.08,bottom:.22}}}});
        cs.setData(bars.map(b=>({{time:b.date,open:b.open,high:b.high,low:b.low,close:b.close}})));
        const vs=ch.addHistogramSeries({{priceFormat:{{type:"volume"}},priceScaleId:"vol",lastValueVisible:false,priceLineVisible:false}});
        ch.priceScale("vol").applyOptions({{scaleMargins:{{top:.82,bottom:0}}}});
        vs.setData(bars.map(b=>({{time:b.date,value:b.volume,color:b.close>=b.open?"rgba(220,38,38,.35)":"rgba(37,99,235,.35)"}})));
        [[50,"ma50","#D97706"],[150,"ma150","#7C3AED"],[200,"ma200","#059669"]].forEach(md=>{{
          const pre=bars.filter(b=>isNum(b[md[1]])).map(b=>({{time:b.date,value:b[md[1]]}}));
          ch.addLineSeries({{color:md[2],lineWidth:1.8,priceLineVisible:false,lastValueVisible:false}}).setData(pre);
        }});
        ch.timeScale().setVisibleLogicalRange({{from:Math.max(0,bars.length-180),to:bars.length+3}});
      }}

      function evalCards(s) {{
        const st=s.statuses||{{}};
        const s5c=state.slot5Master==="greenblatt"
          ? {{id:"greenblatt",step:5,m:"조엘 그린블라트",r:"MAGIC FORMULA",st:st.greenblatt||"FAIL",c:[["이익수익률 EY (≥8%)",fmtPct(s.earningsYield),s.earningsYield>=8],["ROIC (≥15%)",fmtPct(s.roic),s.roic>=15],["부채비율 (≤80%)",fmtPct(s.debtRatio),isNum(s.debtRatio)&&s.debtRatio<=80],["영업현금흐름 OCF (>0)",!isNum(s.ocfTtm)?"N/A":(s.ocfTtm>0?"흑자":"적자"),s.ocfTtm>0]]}}
          : {{id:"fisher",step:5,m:"켄 피셔",r:"PSR · 슈퍼스톡스",st:st.fisher||"FAIL",c:[["PSR (≤1.5배)",s.psr>0?s.psr.toFixed(2)+"배":"N/A",s.psr>0&&s.psr<=1.5],["200일선 괴리 (≥-10%)",fmtPct(s.ma200GapPct,true),s.ma200GapPct>=-10],["부채비율 (≤80%)",fmtPct(s.debtRatio),isNum(s.debtRatio)&&s.debtRatio<=80],["영업현금흐름 OCF (>0)",!isNum(s.ocfTtm)?"N/A":(s.ocfTtm>0?"흑자":"적자"),s.ocfTtm>0]]}};
        return [
          {{id:"oneil",step:1,m:"윌리엄 오닐",r:"CAN SLIM",st:st.oneil,c:[["분기/연간 EPS (≥25%)",fmtPct(s.epsGrowthQ,true),s.epsGrowthQ>=25],["매출≥15%/연간EPS≥20%",fmtPct(s.revGrowth,true)+" / "+fmtPct(s.epsGrowthY,true),s.revGrowth>=15||s.epsGrowthY>=20],["ROE (≥17%)",fmtPct(s.roe),s.roe>=17],["상대강도 RS (≥80)",Math.round(s.rsRating),s.rsRating>=80],["OCF (>0)",!isNum(s.ocfTtm)?"N/A":(s.ocfTtm>0?"흑자":"적자"),s.ocfTtm>0]]}},
          {{id:"lynch",step:2,m:"피터 린치",r:"GARP",st:st.lynch,c:[["PEGY (≤1.0)",isNum(s.pegy)&&s.pegy<50?s.pegy.toFixed(2):"N/A",s.pegy>0&&s.pegy<=1],["부채비율 (≤80%)",fmtPct(s.debtRatio),isNum(s.debtRatio)&&s.debtRatio<=80],["PER (>0)",s.per>0?s.per.toFixed(1)+"배":"N/A",s.per>0],["OCF (>0)",!isNum(s.ocfTtm)?"N/A":(s.ocfTtm>0?"흑자":"적자"),s.ocfTtm>0]]}},
          {{id:"minervini",step:3,m:"마크 미너비니",r:"SEPA",st:st.minervini,c:[["트렌드 8원칙",s.trendScore+" / 8",s.trendScore>=7],["정배열 (50>150>200)",s.ma50>s.ma150&&s.ma150>s.ma200?"정배열":"미충족",s.ma50>s.ma150&&s.ma150>s.ma200],["200일선 우상향",s.ma200Slope>0?"상승":"하락",s.ma200Slope>0],["주간 변동성 (≤6.5%)",fmtPct(s.volW),s.volW<=6.5],["월간 변동성 (≤9.5%)",fmtPct(s.volM),s.volM<=9.5]]}},
          {{id:"livermore",step:4,m:"제시 리버모어",r:"PIVOT",st:st.livermore,c:[["피벗 저항선",fmtPx(s.pivotPrice,s.market),true],["피벗 괴리 (-2~+10%)",fmtPct(s.pivotGapPct,true),s.pivotGapPct>=-2&&s.pivotGapPct<=10],["거래량 배수 (≥1.5x)",s.volRatio.toFixed(2)+"x",s.volRatio>=1.5],["자동 손절선 (-10%)",fmtPx(s.price*0.9,s.market),true]]}},
          s5c
        ];
      }}

      function renderDetail(s) {{
        const tv=(s.market==="KR"?"KRX:":(s.exchange+":"))+s.ticker;
        const ev=evalCards(s).map(e=>`<article class="fv-card border-l-4 ${{e.st==="PASS"?"border-l-emerald-500":e.st==="WARN"?"border-l-amber-500":"border-l-rose-500"}} rounded-2xl p-4 space-y-2"><div class="flex justify-between items-center"><div class="flex items-center gap-2.5">${{avatar(e.id,"w-10 h-10")}}<div><div class="text-[11px] font-bold fv-blue">${{e.step}}단계 · ${{e.r}}</div><div class="font-extrabold">${{e.m}}</div></div></div>${{pill(e.st)}}</div>${{e.c.map(x=>`<div class="flex justify-between text-xs fv-sub px-3 py-1.5 rounded-lg"><span>${{x[0]}}</span><span class="font-bold">${{x[1]}} ${{x[2]?`<span class="fv-up">✓</span>`:`<span class="fv-down">✕</span>`}}</span></div>`).join("")}}</article>`).join("");
        const mcs=[["PER / PBR",(s.per>0?s.per.toFixed(1):"N/A")+" / "+(isNum(s.pbr)?s.pbr.toFixed(2):"N/A")],state.slot5Master==="greenblatt"?["EY / ROIC",fmtPct(s.earningsYield)+" / "+fmtPct(s.roic)]:["PSR (피셔)",s.psr>0?s.psr.toFixed(2)+"배":"N/A"],["PEGY / 배당",(isNum(s.pegy)&&s.pegy<50?s.pegy.toFixed(2):"N/A")+" / "+fmtPct(s.divYield)],["ROE / 부채",fmtPct(s.roe)+" / "+fmtPct(s.debtRatio)],["RS 상대강도",Math.round(s.rsRating)+"점"],["50일선",fmtPx(s.ma50,s.market)],["150일선",fmtPx(s.ma150,s.market)],["200일선",fmtPx(s.ma200,s.market)],["52주 고/저",fmtPx(s.high52w,s.market)+"/"+fmtPx(s.low52w,s.market)]].map(x=>`<div class="fv-card rounded-xl p-2.5 text-xs"><div class="text-[10px] fv-text-muted">${{x[0]}}</div><div class="font-bold mt-0.5 truncate">${{x[1]}}</div></div>`).join("");
        return `<div class="space-y-4"><div class="flex flex-wrap justify-between items-center gap-3 fv-card rounded-2xl p-4"><div><div class="flex flex-wrap gap-2 items-center"><button data-action="back-to-list" class="px-3 py-1 rounded-lg text-xs font-bold fv-sub">← 목록으로</button><span class="px-2 py-0.5 rounded text-[11px] font-bold bg-blue-500/15 fv-blue">${{s.market}} · ${{esc(s.ticker)}}</span><span class="px-2 py-0.5 rounded text-[11px] font-bold bg-emerald-500/15 fv-up">${{passCnt(s)}}/5 관왕</span><button data-action="switch-slot5" class="px-2.5 py-0.5 rounded text-[11px] font-bold bg-purple-500/15 fv-purple">⇄ 5번 대가 전환</button></div><h2 class="text-xl sm:text-2xl font-extrabold mt-1">${{esc(s.name)}}</h2></div><div class="flex items-center gap-3"><div class="text-right tabular-nums"><div class="text-2xl font-extrabold">${{fmtPx(s.price,s.market)}}</div><div class="text-xs font-bold ${{s.changePct>=0?"fv-up":"fv-down"}}">${{fmtPct(s.changePct,true)}}</div></div><button data-action="ask-ai-about-stock" class="px-3.5 py-2.5 rounded-xl text-xs font-bold bg-indigo-600 text-white">✨ AI 분석</button><button data-action="open-stock-backtest" data-ticker="${{esc(s.ticker)}}" class="px-3.5 py-2.5 rounded-xl text-xs font-bold bg-amber-500/15 fv-gold">📊 백테스트</button></div></div><div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-9 gap-2">${{mcs}}</div><section class="fv-card rounded-2xl overflow-hidden"><div class="px-4 py-2.5 border-b border-[var(--border-main)] flex justify-between text-xs"><span class="font-extrabold">📈 일봉 차트 (${{esc(tv)}}) · 50(주황) / 150(보라) / 200(초록)</span><a href="https://kr.tradingview.com/chart/?symbol=${{encodeURIComponent(tv)}}" target="_blank" class="fv-blue font-bold">TradingView ↗</a></div><div class="w-full h-[380px] relative"><div id="lw_chart_box" class="w-full h-full flex items-center justify-center text-xs fv-text-muted">차트 불러오는 중…</div></div></section><div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">${{ev}}</div></div>`;
      }}

      async function askAI(q) {{
        const t=String(q||"").trim(); if(!t||state.ai.loading) return;
        const k=String(state.ai.apiKey||"").trim(); if(!k){{state.ai.messages.push({{role:"user",text:t}},{{role:"assistant",text:"⚠ Gemini API 키를 입력하세요."}});renderAI();return;}}
        state.ai.messages.push({{role:"user",text:t}}); state.ai.input=""; state.ai.loading=true; renderAI();
        const s=state.selectedStock, ctx=s?`[선택종목] ${{s.name}}(${{s.ticker}}): 현재가 ${{fmtPx(s.price,s.market)}}, 등락 ${{fmtPct(s.changePct,true)}}, ${{passCnt(s)}}/5관왕, PER=${{s.per}}, PSR=${{s.psr}}, ROE=${{s.roe}}%, RS=${{Math.round(s.rsRating)}}, 거래량=${{s.volRatio}}x, 200일선괴리=${{fmtPct(s.ma200GapPct,true)}}`:"전종목 스캔 요약";
        let reply="", errs=[];
        for(const m of ["gemini-2.5-flash","gemini-3.5-flash-lite"]) {{
          try {{
            const r=await _origFetch(`https://generativelanguage.googleapis.com/v1beta/models/${{m}}:generateContent`,{{method:"POST",headers:{{"Content-Type":"application/json","x-goog-api-key":k}},body:JSON.stringify({{systemInstruction:{{parts:[{{text:"프랍 트레이딩 애널리스트로서 서론 없이 수치 기반으로 진입·손절 전략을 제시하세요.\\n"+ctx}}]}},contents:[{{role:"user",parts:[{{text:t}}]}}]}})}});
            const d=await r.json(); if(!r.ok){{errs.push(m+": "+r.status);continue;}}
            reply=((d.candidates&&d.candidates[0]&&d.candidates[0].content&&d.candidates[0].content.parts)||[]).map(x=>x.text||"").join(""); if(reply) break;
          }} catch(e){{errs.push(m+": "+e);}}
        }}
        state.ai.messages.push({{role:"assistant",text:reply||("⚠ 호출 오류\\n"+errs.join("\\n"))}}); state.ai.loading=false; renderAI();
      }}
      function renderAI() {{
        const root=document.getElementById("ai-drawer-root"); if(!root) return;
        if(!state.ai.open){{root.style.display="none";return;}} root.style.display="flex";
        root.innerHTML=`<div class="px-4 py-3 border-b border-[var(--border-main)] fv-sub flex justify-between"><span class="font-extrabold text-sm">✨ Gemini AI 애널리스트</span><button data-action="close-ai-drawer" class="px-2 py-1 rounded fv-card text-xs">✕</button></div>${{!state.ai.apiKey?`<div class="p-2 flex gap-2 bg-amber-500/15"><input type="password" data-action="ai-key-input" placeholder="API Key" class="flex-1 px-2 py-1 rounded fv-input text-xs"/><button data-action="save-ai-key" class="px-3 py-1 rounded bg-amber-500 text-white text-xs">저장</button></div>`:""}}<div id="ai-sc" class="flex-1 p-3 overflow-y-auto space-y-2 text-xs">${{state.ai.messages.map(m=>m.role==="user"?`<div class="flex justify-end"><div class="bg-indigo-600 text-white px-3 py-2 rounded-2xl">${{esc(m.text)}}</div></div>`:`<div class="flex justify-start"><div class="fv-sub px-3 py-2 rounded-2xl">${{esc(m.text).replace(/\n/g,"<br>")}}</div></div>`).join("")}}${{state.ai.loading?`<div class="text-indigo-500 font-bold">⏳ 분석 중...</div>`:""}}</div><div class="p-3 border-t border-[var(--border-main)] flex gap-2"><input id="ai-inp" value="${{esc(state.ai.input)}}" placeholder="질문 입력..." class="flex-1 px-3 py-2 rounded-xl fv-input text-xs"/><button data-action="ai-send-btn" class="px-4 py-2 rounded-xl bg-indigo-600 text-white text-xs font-bold">질문</button></div>`;
        const sc=document.getElementById("ai-sc"); if(sc) sc.scrollTop=sc.scrollHeight;
      }}
      function renderBT() {{
        const root=document.getElementById("backtest-modal-root"), bt=state.backtest; if(!root) return;
        if(!bt.open){{root.classList.add("hidden");root.style.display="none";return;}}
        root.classList.remove("hidden");root.style.display="flex";
        const all=state.stocksByMarket.KR.concat(state.stocksByMarket.US);
        const tg=bt.mode==="SINGLE"?all.filter(x=>x.ticker.toUpperCase()===String(bt.ticker||"").toUpperCase()):filtered(state.stocksByMarket[bt.market]||[]).slice(0,20);
        const avg=tg.length?tg.reduce((a,x)=>a+(x.ret20d||0),0)/tg.length:0;
        root.innerHTML=`<div class="w-full max-w-2xl fv-card rounded-2xl p-5 space-y-4"><div class="flex justify-between"><h2 class="font-extrabold">📊 5대 대가 대상군 요약 백테스트</h2><button data-action="close-backtest" class="px-3 py-1 rounded fv-sub text-xs font-bold">✕ 닫기</button></div><div class="fv-sub rounded-xl p-4 text-sm">대상 <strong>${{tg.length}}개</strong> 종목 최근 20거래일 평균 수익률: <strong class="${{avg>=0?"fv-up":"fv-down"}}">${{fmtPct(avg,true)}}</strong></div></div>`;
      }}

      function renderMain() {{
        const root=document.getElementById("main-root"); if(!root) return;
        if(state.selectedStock){{root.innerHTML=renderDetail(state.selectedStock);mountChart(state.selectedStock);return;}}
        const ss=window.__MS_DATA__.SCAN_STATUS, mS=state.stocksByMarket[state.market]||[], sc=scoped(mS), fl=filtered(mS), s5=state.slot5Master, d5=s5==="greenblatt"?"그":"피";
        const sigAll=(window.__MS_DATA__.SIGNALS&&window.__MS_DATA__.SIGNALS[state.market])||[], sigStart=(window.__MS_DATA__.SIGNALS&&window.__MS_DATA__.SIGNALS.trackingStart)||"";
        const sigUp=sigAll.filter(x=>x.dir==="UP"), sigDn=sigAll.filter(x=>x.dir==="DOWN");
        const sigShow=state.signalFilter==="UP"?sigUp:(state.signalFilter==="DOWN"?sigDn:sigAll);
        const h=[];
        if(ss.running) h.push(`<div class="px-4 py-2 rounded-xl bg-blue-500/10 border border-blue-500/35 text-xs flex justify-between items-center"><span class="fv-blue font-bold">🔄 백그라운드 스캔 중: 국내 ${{ss.krDone}}/${{ss.krTotal}} · 미국 ${{ss.usDone}}/${{ss.usTotal}}</span><button data-action="sync-scan" class="px-2.5 py-1 rounded bg-blue-600 text-white font-bold">스캔반영 ↻</button></div>`);
        h.push(`<section class="flex flex-wrap justify-between gap-2"><div class="inline-flex p-1 rounded-2xl fv-card"><button data-action="set-market" data-market="KR" class="px-4 py-2 rounded-xl text-xs font-extrabold ${{state.market==="KR"?"bg-blue-600 text-white":"fv-text-muted"}}">KR 국내 전종목 (${{state.stocksByMarket.KR.length}}/${{ss.krTotal}})</button><button data-action="set-market" data-market="US" class="px-4 py-2 rounded-xl text-xs font-extrabold ${{state.market==="US"?"bg-emerald-600 text-white":"fv-text-muted"}}">US 미국 전종목 (${{state.stocksByMarket.US.length}}/${{ss.usTotal}})</button></div><div class="flex gap-1.5">${{(state.market==="KR"?[["ALL","전체"],["KOSPI","코스피"],["KOSDAQ","코스닥"]]:[["ALL","전체"],["NASDAQ","나스닥"],["SP500","S&P 500"]]).map(o=>`<button data-action="set-index" data-index="${{o[0]}}" class="px-3 py-1.5 rounded-xl text-xs font-bold ${{state.selectedIndex===o[0]?"bg-slate-900 text-white":"fv-card fv-text-sub"}}">${{o[1]}}</button>`).join("")}}</div></section>`);
        h.push(`<section class="fv-card rounded-2xl p-4 space-y-3"><div class="flex flex-wrap justify-between gap-2"><div><div class="flex items-center gap-2"><span class="text-sm sm:text-base font-extrabold">🔔 신규 2·3·4관왕 포착 &amp; 관왕 변동 시그널</span>${{sigStart?`<span class="px-2 py-0.5 rounded text-[10px] font-bold fv-sub fv-text-muted">추적 시작: ${{esc(sigStart)}}</span>`:""}}</div><div class="text-[11px] fv-text-muted mt-0.5">갱신: ${{esc(state.metaByMarket[state.market].updatedAt||"")}} · ${{esc(state.metaByMarket[state.market].source||"")}}</div></div><div class="flex gap-1.5 text-xs"><button data-action="set-sf" data-sf="UP" class="px-3 py-1.5 rounded-full font-bold border ${{state.signalFilter==="UP"?"bg-emerald-500/20 fv-up border-emerald-500/50":"fv-sub fv-text-sub"}}">상승 포착 (${{sigUp.length}})</button><button data-action="set-sf" data-sf="DOWN" class="px-3 py-1.5 rounded-full font-bold border ${{state.signalFilter==="DOWN"?"bg-rose-500/20 fv-down border-rose-500/50":"fv-sub fv-text-sub"}}">하락 변동 (${{sigDn.length}})</button><button data-action="set-sf" data-sf="ALL" class="px-3 py-1.5 rounded-full font-bold border ${{state.signalFilter==="ALL"?"bg-slate-800 text-white border-slate-600":"fv-sub fv-text-sub"}}">전체 (${{sigAll.length}})</button></div></div>${{sigShow.length?`<div class="flex flex-wrap gap-1.5">${{sigShow.map(sg=>`<button data-action="select-stock" data-id="${{esc(sg.id)}}" class="px-3 py-1.5 rounded-full text-xs font-bold border ${{sg.dir==="UP"?"bg-emerald-500/15 border-emerald-500/45 fv-up":"bg-rose-500/15 border-rose-500/45 fv-down"}}">${{esc(sg.name)}} (${{sg.prev}}→${{sg.cur}}관왕)</button>`).join("")}}</div>`:`<div class="text-xs fv-text-muted">현재 기준일 대비 신규 변동 시그널이 없습니다. (다음 거래일 스캔부터 자동 누적됩니다)</div>`}}</section>`);

        const cards=[
          {{k:"oneil",st:"1단계 · CAN SLIM",n:"윌리엄 오닐",s:"실적이 폭발하는 주도주",r:"EPS≥25% · ROE≥17% · RS≥80",p:"1"}},
          {{k:"lynch",st:"2단계 · GARP",n:"피터 린치",s:"성장 대비 싼 알짜 기업",r:"PEGY≤1.0 · 부채≤80%",p:"2"}},
          {{k:"minervini",st:"3단계 · SEPA",n:"마크 미너비니",s:"2단계 상승 초입주",r:"50>150>200 정배열 · VCP",p:"3"}},
          {{k:"livermore",st:"4단계 · PIVOT",n:"제시 리버모어",s:"피벗 저항선 거래량 돌파",r:"피벗 -2~+10% · 거래량≥1.5x",p:"4"}},
          s5==="greenblatt"?{{k:"greenblatt",st:"5단계·마법공식",n:"조엘 그린블라트",s:"자본효율 우량 저평가",r:"EY≥8% · ROIC≥15%",p:"5",sw:"⇄피셔"}}:{{k:"fisher",st:"5단계·PSR",n:"켄 피셔",s:"매출 대비 저평가 슈퍼스톡",r:"PSR≤1.5 · 200일선≥-10%",p:"5",sw:"⇄그린블라트"}}
        ];
        const s5n=s5==="greenblatt"?"그린블라트":"피셔";
        h.push(`<section class="fv-card rounded-2xl p-4 space-y-3"><div class="flex flex-wrap justify-between gap-2"><div class="flex flex-wrap gap-2"><div class="inline-flex p-1 rounded-xl fv-sub"><button data-action="set-fm" data-m="COMBO" class="px-3 py-1 rounded-lg text-xs font-bold ${{state.filterMode==="COMBO"?"bg-emerald-600 text-white":"fv-text-muted"}}">자유 조합</button><button data-action="set-fm" data-m="PIPELINE" class="px-3 py-1 rounded-lg text-xs font-bold ${{state.filterMode==="PIPELINE"?"bg-blue-600 text-white":"fv-text-muted"}}">순차 파이프라인</button></div><div class="inline-flex p-1 rounded-xl fv-sub"><button data-action="set-lg" data-l="AND" class="px-2.5 py-1 rounded-lg text-[11px] font-bold ${{state.comboLogic==="AND"?"bg-blue-600 text-white":"fv-text-muted"}}">AND</button><button data-action="set-lg" data-l="OR" class="px-2.5 py-1 rounded-lg text-[11px] font-bold ${{state.comboLogic==="OR"?"bg-amber-500 text-white":"fv-text-muted"}}">OR</button></div><button data-action="toggle-warn" class="px-3 py-1 rounded-xl text-xs font-bold border ${{state.includeWarn?"bg-amber-500/20 fv-gold":"fv-sub"}}">▲ 임박포함</button><button data-action="reset" class="px-3 py-1 rounded-xl text-xs font-bold fv-sub">전체 보기</button></div><button data-action="force-rescan" class="px-2.5 py-1 rounded-lg bg-rose-500/10 fv-down text-[11px] font-semibold">🔄 처음부터 재스캔</button></div><div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5"><button data-action="reset" class="text-left rounded-xl p-3.5 fv-card flex flex-col justify-between"><div><span class="text-[10px] font-bold fv-up">전종목 UNIVERSE</span><div class="text-sm font-extrabold mt-1">${{state.market==="KR"?"코스피·코스닥":"미국 상장"}}</div></div><div class="text-xl font-extrabold mt-2">${{mS.length.toLocaleString()}}개</div></button>${{cards.map(c=>`<div data-action="${{state.filterMode==="COMBO"?"toggle-c":"set-stg"}}" data-key="${{c.k}}" data-stg="${{c.p}}" class="cursor-pointer rounded-xl p-3.5 ${{state.comboSelected[c.k]?"fv-card ring-2 ring-emerald-500":"fv-sub"}} flex flex-col justify-between"><div><div class="flex items-center gap-2">${{avatar(c.k,"w-9 h-9")}}<div class="min-w-0 flex-1"><div class="flex justify-between items-center"><span class="text-[10px] font-bold fv-blue truncate">${{c.st}}</span>${{c.sw?`<button data-action="switch-slot5" class="px-1 rounded bg-purple-500/20 fv-purple text-[9px]">${{c.sw}}</button>`:""}}</div><div class="text-sm font-extrabold truncate">${{c.n}}</div></div></div><div class="text-[11px] fv-text-sub mt-1.5">${{c.s}}</div><div class="text-[10px] fv-text-muted">${{c.r}}</div></div><div class="mt-2 pt-2 border-t border-[var(--border-main)] flex justify-between text-xs"><span class="fv-text-muted">${{state.filterMode==="COMBO"?"단독":"누적"}}</span><span class="text-lg font-extrabold">${{state.filterMode==="COMBO"?cntCombo(mS,[c.k]):sc.filter(x=>pipeStg(x)>=Number(c.p)).length}}개</span></div></div>`).join("")}}</div><div class="flex flex-wrap items-center gap-1.5 text-[11px]"><span class="fv-text-muted font-bold">원클릭 프리셋:</span><button data-action="short" class="px-2.5 py-1 rounded-lg font-bold ${{state.shortTrendMode?"bg-rose-600 text-white":"bg-rose-500/15 fv-down"}}">🚀 단기추세추종 (${{sc.filter(isShort).length}})</button><button data-action="preset" data-min="5" class="px-2.5 py-1 rounded-lg fv-sub fv-purple font-bold">👑 5관왕</button><button data-action="preset" data-min="4" class="px-2.5 py-1 rounded-lg fv-sub fv-up font-bold">🏆 4관왕↑</button><button data-action="preset" data-min="3" class="px-2.5 py-1 rounded-lg fv-sub font-bold">🔥 3관왕↑</button><button data-action="preset" data-min="2" class="px-2.5 py-1 rounded-lg fv-sub font-bold">✨ 2관왕↑</button><button data-action="preset" data-keys="lynch,${{s5}}" class="px-2.5 py-1 rounded-lg fv-sub fv-purple">🟣 린치+${{s5n}} (${{cntCombo(mS,["lynch",s5])}})</button><button data-action="preset" data-keys="oneil,${{s5}}" class="px-2.5 py-1 rounded-lg fv-sub">⚡ 오닐+${{s5n}} (${{cntCombo(mS,["oneil",s5])}})</button><button data-action="preset" data-keys="oneil,livermore" class="px-2.5 py-1 rounded-lg fv-sub">🔥 오닐+리버모어 (${{cntCombo(mS,["oneil","livermore"])}})</button><button data-action="preset" data-keys="oneil,lynch" class="px-2.5 py-1 rounded-lg fv-sub">💎 오닐+린치 (${{cntCombo(mS,["oneil","lynch"])}})</button></div></section>`);

        h.push(`<section class="fv-card rounded-2xl overflow-visible"><div class="px-4 py-3 border-b border-[var(--border-main)] flex justify-between text-xs"><span class="font-bold">조건 추출 결과 <span class="fv-up">${{fl.length.toLocaleString()}}</span>개</span><span class="fv-text-muted">종목 클릭 시 차트·지표 즉시 표출</span></div><table class="w-full text-left border-collapse text-xs"><thead><tr><th class="fv-sticky-th px-4 py-3 cursor-pointer" data-action="sort" data-key="name">종목</th><th class="fv-sticky-th px-3 py-3 text-right cursor-pointer" data-action="sort" data-key="price">현재가</th><th class="fv-sticky-th px-3 py-3 text-center cursor-pointer" data-action="sort" data-key="passCount">5대 대가 (오·린·미·리·${{d5}})</th><th class="fv-sticky-th px-3 py-3 text-right cursor-pointer" data-action="sort" data-key="rsRating">RS</th><th class="fv-sticky-th px-3 py-3 text-right cursor-pointer" data-action="sort" data-key="per">PER</th><th class="fv-sticky-th px-3 py-3 text-center">${{s5==="greenblatt"?"EY/ROIC":"PSR"}}</th><th class="fv-sticky-th px-3 py-3 text-right">부채비율</th><th class="fv-sticky-th px-3 py-3 text-right">피벗/거래량</th><th class="fv-sticky-th px-3 py-3 text-center">도구</th></tr></thead><tbody class="divide-y divide-[var(--border-main)]">${{fl.slice(0,state.visibleLimit).map(s=>{{const st=s.statuses||{{}};return `<tr class="fv-row cursor-pointer" data-action="select-stock" data-id="${{esc(s.id)}}"><td class="px-4 py-3"><div class="font-bold">${{esc(s.name)}}</div><div class="text-[11px] fv-text-muted">${{esc(s.ticker)}} · ${{esc((s.indices||[]).join("/"))}}</div></td><td class="px-3 py-3 text-right tabular-nums"><div class="font-bold">${{fmtPx(s.price,s.market)}}</div><div class="text-[11px] ${{s.changePct>=0?"fv-up":"fv-down"}}">${{fmtPct(s.changePct,true)}}</div></td><td class="px-3 py-3 text-center"><div class="inline-flex gap-1 items-center">${{dot(st.oneil,"오")}}${{dot(st.lynch,"린")}}${{dot(st.minervini,"미")}}${{dot(st.livermore,"리")}}${{dot(st[s5],d5)}}<span class="ml-1 font-bold">${{passCnt(s)}}/5</span></div></td><td class="px-3 py-3 text-right font-bold ${{s.rsRating>=80?"fv-up":""}}">${{Math.round(s.rsRating)}}</td><td class="px-3 py-3 text-right">${{s.per>0?s.per.toFixed(1):"N/A"}}</td><td class="px-3 py-3 text-center">${{s5==="greenblatt"?fmtPct(s.earningsYield)+"/"+fmtPct(s.roic):(s.psr>0?s.psr.toFixed(2):"N/A")}}</td><td class="px-3 py-3 text-right">${{fmtPct(s.debtRatio)}}</td><td class="px-3 py-3 text-right">${{fmtPct(s.pivotGapPct,true)}} (${{s.volRatio.toFixed(1)}}x)</td><td class="px-3 py-3 text-center"><button data-action="open-stock-backtest" data-ticker="${{esc(s.ticker)}}" class="px-2 py-1 rounded bg-amber-500/15 fv-gold text-[11px] font-bold">백테스트</button></td></tr>`;}}).join("")}}</tbody></table></section>`);
        root.innerHTML=h.join("\\n");
      }}

      document.addEventListener("click", e => {{
        const sw=document.getElementById("search-wrapper"), dd=document.getElementById("search-dropdown");
        if(sw&&dd&&!sw.contains(e.target)) dd.classList.add("hidden");
        const el=e.target.closest("[data-action]"); if(!el) return;
        const a=el.getAttribute("data-action");
        if(a==="sync-scan") try{{window.parent.location.reload();}}catch(_){{location.reload();}}
        else if(a==="force-rescan") try{{const u=new URL(window.parent.location.href);u.searchParams.set("rescan","1");window.parent.location.href=u.toString();}}catch(_){{location.href="?rescan=1";}}
        else if(a==="switch-slot5") {{ e.stopPropagation(); state.slot5Master=state.slot5Master==="fisher"?"greenblatt":"fisher"; state.comboSelected.fisher=false; state.comboSelected.greenblatt=false; renderMain(); }}
        else if(a==="toggle-theme") {{ applyTheme(state.theme==="onyx"?"ivory":"onyx"); renderMain(); }}
        else if(a==="toggle-ai-drawer") {{ state.ai.open=!state.ai.open; renderAI(); }}
        else if(a==="close-ai-drawer") {{ state.ai.open=false; renderAI(); }}
        else if(a==="save-ai-key") {{ const k=document.querySelector("[data-action='ai-key-input']"); if(k&&k.value.trim()){{state.ai.apiKey=k.value.trim();try{{localStorage.setItem("fv_gemini_key",state.ai.apiKey);}}catch(_){{}}renderAI();}} }}
        else if(a==="ai-send-btn") {{ const c=document.getElementById("ai-inp"); if(c) askAI(c.value); }}
        else if(a==="ask-ai-about-stock") {{ state.ai.open=true; renderAI(); if(state.selectedStock) askAI(state.selectedStock.name+" 진입 타점·과열도·손절가 분석해줘."); }}
        else if(a==="open-portfolio-backtest") {{ state.backtest.open=true; state.backtest.mode="PORTFOLIO"; state.backtest.market=state.market; renderBT(); }}
        else if(a==="open-stock-backtest") {{ e.stopPropagation(); state.backtest.open=true; state.backtest.mode="SINGLE"; state.backtest.ticker=el.getAttribute("data-ticker"); renderBT(); }}
        else if(a==="close-backtest") {{ state.backtest.open=false; renderBT(); }}
        else if(a==="set-market") {{ state.market=el.getAttribute("data-market"); state.selectedIndex="ALL"; state.selectedStock=null; renderMain(); }}
        else if(a==="set-index") {{ state.selectedIndex=el.getAttribute("data-index"); renderMain(); }}
        else if(a==="set-fm") {{ state.filterMode=el.getAttribute("data-m"); state.shortTrendMode=false; renderMain(); }}
        else if(a==="set-lg") {{ state.comboLogic=el.getAttribute("data-l"); renderMain(); }}
        else if(a==="set-stg") {{ state.stageFilter=el.getAttribute("data-stg"); state.shortTrendMode=false; renderMain(); }}
        else if(a==="set-sf") {{ state.signalFilter=el.getAttribute("data-sf"); renderMain(); }}
        else if(a==="toggle-warn") {{ state.includeWarn=!state.includeWarn; renderMain(); }}
        else if(a==="short") {{ state.shortTrendMode=!state.shortTrendMode; renderMain(); }}
        else if(a==="reset") {{ state.comboSelected={{oneil:false,lynch:false,minervini:false,livermore:false,fisher:false,greenblatt:false}}; state.minCrowns=0; state.stageFilter="ALL"; state.shortTrendMode=false; renderMain(); }}
        else if(a==="toggle-c") {{ const k=el.getAttribute("data-key"); state.comboSelected[k]=!state.comboSelected[k]; state.minCrowns=0; state.shortTrendMode=false; renderMain(); }}
        else if(a==="preset") {{ const ks=el.getAttribute("data-keys")||"", mc=Number(el.getAttribute("data-min")||0); state.comboSelected={{oneil:false,lynch:false,minervini:false,livermore:false,fisher:false,greenblatt:false}}; if(ks) ks.split(",").forEach(x=>{{if(x) state.comboSelected[x]=true;}}); state.comboLogic="AND"; state.minCrowns=mc; state.shortTrendMode=false; renderMain(); }}
        else if(a==="sort") {{ const k=el.getAttribute("data-key"); if(state.sortKey===k) state.sortDir=state.sortDir==="desc"?"asc":"desc"; else {{state.sortKey=k;state.sortDir="desc";}} renderMain(); }}
        else if(a==="select-stock") {{ const f=state.stocksByMarket.KR.concat(state.stocksByMarket.US).find(x=>x.id===el.getAttribute("data-id")); if(f){{state.market=f.market;state.selectedStock=f;renderMain();window.scrollTo({{top:0,behavior:"smooth"}});}} }}
        else if(a==="back-to-list") {{ state.selectedStock=null; renderMain(); }}
        else if(a==="pick-dir") {{ const q=el.getAttribute("data-tk"); const f=state.stocksByMarket.KR.concat(state.stocksByMarket.US).find(x=>x.ticker===q); if(f){{state.market=f.market;state.selectedStock=f;renderMain();}} else try{{const u=new URL(window.parent.location.href);u.searchParams.set("q",q);window.parent.location.href=u.toString();}}catch(_){{location.href="?q="+encodeURIComponent(q);}} }}
      }});
      document.addEventListener("input", e => {{ if(e.target&&e.target.id==="ai-inp") state.ai.input=e.target.value; }});
      document.addEventListener("keydown", e => {{ if(e.target&&e.target.id==="ai-inp"&&e.key==="Enter") askAI(e.target.value); }});
      document.getElementById("brand-home-btn").onclick = () => {{ state.selectedStock=null; renderMain(); }};
      document.getElementById("toggle-guide-btn").onclick = () => {{ state.showGuide=!state.showGuide; renderMain(); }};
      document.getElementById("search-submit-btn").onclick = () => {{ const v=document.getElementById("global-search-input").value.trim(); if(v) try{{const u=new URL(window.parent.location.href);u.searchParams.set("q",v);window.parent.location.href=u.toString();}}catch(_){{location.href="?q="+encodeURIComponent(v);}} }};
      document.getElementById("global-search-input").oninput = e => {{
        const q=e.target.value.trim().toUpperCase(), dd=document.getElementById("search-dropdown"); if(!q){{dd.classList.add("hidden");return;}}
        dd.innerHTML=(window.__MS_DATA__.DIR||[]).filter(x=>String(x.searchKeys||"").includes(q)).slice(0,12).map(x=>`<button data-action="pick-dir" data-tk="${{esc(x.ticker)}}" class="w-full px-4 py-2 text-left text-xs fv-row flex justify-between border-b border-[var(--border-main)]"><span><strong>${{esc(x.name)}}</strong> (${{esc(x.ticker)}})</span><span class="fv-blue">조회 ↗</span></button>`).join("");
        dd.classList.remove("hidden");
      }};
      if(window.__MS_DATA__.OPEN) {{ const fi=state.stocksByMarket.KR.concat(state.stocksByMarket.US).find(x=>x.id===window.__MS_DATA__.OPEN); if(fi){{state.market=fi.market;state.selectedStock=fi;}} }}
      renderMain();
    }})();
  </script>
</body>
</html>"""

    components.html(full_html, height=1000, scrolling=False)

except Exception:
    st.error("앱 실행 중 오류가 발생했습니다.")
    st.code(traceback.format_exc())
