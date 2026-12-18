import io
import json
import os
import re
import threading
import time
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

# 2. 비보통주 제외 필터
ETF_BRANDS = (
    "KODEX", "TIGER", "ACE", "SOL", "RISE", "PLUS", "KIWOOM", "HANARO",
    "ARIRANG", "KOSEF", "KBSTAR", "TIMEFOLIO", "WOORI", "FOCUS", "TREX",
    "KTOP", "HK ", "ETN", "스팩", "SPAC", "리츠", "REIT", "인프라", "맥쿼리인프라"
)

def is_valid_kr_common_stock(code, name):
    if not re.match(r"^\d{6}$", str(code)):
        return False
    if code[-1] in ("5", "7", "8", "9"):
        return False
    up_name = str(name).upper().strip()
    if up_name.endswith("우") or up_name.endswith("우B") or up_name.endswith("우C") or "(전환)" in up_name:
        return False
    for kw in ETF_BRANDS:
        if kw in up_name:
            return False
    return True

# 3. 기본 디렉토리 상수 및 국내·해외 전종목 수집
BUILTIN_KR_MASTER = [
    ("005930", "삼성전자", "KOSPI"), ("000660", "SK하이닉스", "KOSPI"), ("373220", "LG에너지솔루션", "KOSPI"),
    ("207940", "삼성바이오로직스", "KOSPI"), ("005380", "현대차", "KOSPI"), ("000270", "기아", "KOSPI"),
    ("068270", "셀트리온", "KOSPI"), ("105560", "KB금융", "KOSPI"), ("055550", "신한지주", "KOSPI"),
    ("086790", "하나금융지주", "KOSPI"), ("316140", "우리금융지주", "KOSPI"), ("138040", "메리츠금융지주", "KOSPI"),
    ("175330", "JB금융지주", "KOSPI"), ("139130", "DGB금융지주", "KOSPI"), ("024110", "기업은행", "KOSPI"),
    ("005490", "POSCO홀딩스", "KOSPI"), ("003670", "포스코퓨처엠", "KOSPI"), ("051910", "LG화학", "KOSPI"),
    ("006400", "삼성SDI", "KOSPI"), ("035420", "NAVER", "KOSPI"), ("035720", "카카오", "KOSPI"),
    ("323410", "카카오뱅크", "KOSPI"), ("377300", "카카오페이", "KOSPI"), ("012330", "현대모비스", "KOSPI"),
    ("005850", "에스엘", "KOSPI"), ("086280", "현대글로비스", "KOSPI"), ("028260", "삼성물산", "KOSPI"),
    ("032830", "삼성생명", "KOSPI"), ("000810", "삼성화재", "KOSPI"), ("009150", "삼성전기", "KOSPI"),
    ("018260", "삼성에스디에스", "KOSPI"), ("010140", "삼성중공업", "KOSPI"), ("066570", "LG전자", "KOSPI"),
    ("011070", "LG이노텍", "KOSPI"), ("017670", "SK텔레콤", "KOSPI"), ("030200", "KT", "KOSPI"),
    ("034730", "SK", "KOSPI"), ("096770", "SK이노베이션", "KOSPI"), ("402340", "SK스퀘어", "KOSPI"),
    ("012450", "한화에어로스페이스", "KOSPI"), ("042660", "한화오션", "KOSPI"), ("009830", "한화솔루션", "KOSPI"),
    ("272210", "한화시스템", "KOSPI"), ("079550", "LIG넥스원", "KOSPI"), ("064350", "현대로템", "KOSPI"),
    ("047810", "한국항공우주", "KOSPI"), ("329180", "HD현대중공업", "KOSPI"), ("009540", "HD한국조선해양", "KOSPI"),
    ("267260", "HD현대일렉트릭", "KOSPI"), ("298040", "효성중공업", "KOSPI"), ("010120", "LS ELECTRIC", "KOSPI"),
    ("001440", "대한전선", "KOSPI"), ("034020", "두산에너빌리티", "KOSPI"), ("454910", "두산로보틱스", "KOSPI"),
    ("052690", "한전기술", "KOSPI"), ("015760", "한국전력", "KOSPI"), ("042700", "한미반도체", "KOSPI"),
    ("307950", "현대오토에버", "KOSPI"), ("012750", "에스원", "KOSPI"), ("278470", "에이피알", "KOSPI"),
    ("090430", "아모레퍼시픽", "KOSPI"), ("033780", "KT&G", "KOSPI"), ("003230", "삼양식품", "KOSPI"),
    ("271560", "오리온", "KOSPI"), ("097950", "CJ제일제당", "KOSPI"), ("010130", "고려아연", "KOSPI"),
    ("000720", "현대건설", "KOSPI"), ("003490", "대한항공", "KOSPI"), ("011200", "HMM", "KOSPI"),
    ("000100", "유한양행", "KOSPI"), ("128940", "한미약품", "KOSPI"), ("259960", "크래프톤", "KOSPI"),
    ("352820", "하이브", "KOSPI"), ("005940", "NH투자증권", "KOSPI"), ("006800", "미래에셋증권", "KOSPI"),
    ("071050", "한국금융지주", "KOSPI"), ("016360", "삼성증권", "KOSPI"), ("039490", "키움증권", "KOSPI"),
    ("196170", "알테오젠", "KOSDAQ"), ("247540", "에코프로비엠", "KOSDAQ"), ("086520", "에코프로", "KOSDAQ"),
    ("028300", "HLB", "KOSDAQ"), ("058470", "리노공업", "KOSDAQ"), ("403870", "HPSP", "KOSDAQ"),
    ("277810", "레인보우로보틱스", "KOSDAQ"), ("108490", "로보티즈", "KOSDAQ"), ("036930", "주성엔지니어링", "KOSDAQ"),
    ("222800", "심텍", "KOSDAQ"), ("039030", "이오테크닉스", "KOSDAQ"), ("240810", "원익IPS", "KOSDAQ"),
    ("095340", "ISC", "KOSDAQ"), ("084370", "유진테크", "KOSDAQ"), ("319660", "피에스케이", "KOSDAQ"),
    ("005290", "동진쎄미켐", "KOSDAQ"), ("067310", "하나마이크론", "KOSDAQ"), ("089030", "테크윙", "KOSDAQ"),
    ("357780", "솔브레인", "KOSDAQ"), ("348370", "엔켐", "KOSDAQ"), ("214450", "파마리서치", "KOSDAQ"),
    ("145020", "휴젤", "KOSDAQ"), ("214150", "클래시스", "KOSDAQ"), ("141080", "리가켐바이오", "KOSDAQ"),
    ("087010", "펩트론", "KOSDAQ"), ("298380", "에이비엘바이오", "KOSDAQ"), ("000250", "삼천당제약", "KOSDAQ"),
    ("263860", "지니언스", "KOSDAQ"), ("053800", "안랩", "KOSDAQ"), ("030520", "한글과컴퓨터", "KOSDAQ"),
]

US_KO_NAMES = {
    "NVDA": "엔비디아", "AMD": "에이엠디", "TSM": "티에스엠씨", "GLW": "코닝", "AVGO": "브로드컴",
    "MU": "마이크론", "MRVL": "마벨", "QCOM": "퀄컴", "INTC": "인텔", "ARM": "암", "ASML": "ASML",
    "AMAT": "어플라이드", "LRCX": "램리서치", "KLAC": "KLA", "SMCI": "슈퍼마이크로", "VRT": "버티브",
    "AAPL": "애플", "MSFT": "마이크로소프트", "AMZN": "아마존", "META": "메타", "GOOGL": "알파벳",
    "ORCL": "오라클", "CRM": "세일즈포스", "ADBE": "어도비", "PLTR": "팔란티어", "NOW": "서비스나우",
    "APP": "앱러빈", "PANW": "팔로알토", "CRWD": "크라우드스트라이크", "NET": "클라우드플레어",
    "SNOW": "스노우플레이크", "LLY": "일라이릴리", "UNH": "유나이티드헬스", "ISRG": "인튜이티브",
    "WMT": "월마트", "COST": "코스트코", "NFLX": "넷플릭스", "JPM": "제이피모건", "V": "비자",
    "MA": "마스터카드", "BRK-B": "버크셔", "GEV": "GE버노바", "CEG": "컨스텔레이션", "VST": "비스트라",
    "RKLB": "로켓랩", "TSLA": "테슬라", "COIN": "코인베이스", "HOOD": "로빈후드", "SOFI": "소파이"
}

EXTRA_US_TICKERS = [
    ("NVDA", "NVIDIA", "Semiconductors", ["NASDAQ", "SP500"]), ("AAPL", "Apple", "Big Tech", ["NASDAQ", "SP500"]),
    ("MSFT", "Microsoft", "Big Tech", ["NASDAQ", "SP500"]), ("AMZN", "Amazon", "Big Tech", ["NASDAQ", "SP500"]),
    ("META", "Meta Platforms", "Big Tech", ["NASDAQ", "SP500"]), ("GOOGL", "Alphabet", "Big Tech", ["NASDAQ", "SP500"]),
    ("TSLA", "Tesla", "EV & AI", ["NASDAQ", "SP500"]), ("AVGO", "Broadcom", "Semiconductors", ["NASDAQ", "SP500"]),
    ("AMD", "AMD", "Semiconductors", ["NASDAQ", "SP500"]), ("TSM", "TSMC", "Semiconductors", ["NYSE"]),
    ("MU", "Micron", "Semiconductors", ["NASDAQ", "SP500"]), ("GLW", "Corning", "Tech Hardware", ["NYSE", "SP500"]),
    ("PLTR", "Palantir", "AI Software", ["NASDAQ", "SP500"]), ("ORCL", "Oracle", "Cloud & AI", ["NYSE", "SP500"]),
    ("LLY", "Eli Lilly", "Healthcare", ["NYSE", "SP500"]), ("JPM", "JPMorgan Chase", "Financials", ["NYSE", "SP500"]),
    ("V", "Visa", "Payments", ["NYSE", "SP500"]), ("MA", "Mastercard", "Payments", ["NYSE", "SP500"]),
    ("COST", "Costco", "Consumer", ["NASDAQ", "SP500"]), ("WMT", "Walmart", "Consumer", ["NYSE", "SP500"]),
    ("NFLX", "Netflix", "Streaming", ["NASDAQ", "SP500"]), ("CRWD", "CrowdStrike", "Cybersecurity", ["NASDAQ", "SP500"]),
    ("PANW", "Palo Alto", "Cybersecurity", ["NASDAQ", "SP500"]), ("GEV", "GE Vernova", "Power", ["NYSE", "SP500"]),
    ("CEG", "Constellation", "Nuclear", ["NASDAQ", "SP500"]), ("VST", "Vistra", "Power", ["NYSE", "SP500"]),
    ("RKLB", "Rocket Lab", "Space", ["NASDAQ"]), ("APP", "AppLovin", "AI Software", ["NASDAQ"]),
    ("ARM", "Arm Holdings", "Semiconductors", ["NASDAQ"]), ("ASML", "ASML", "Semiconductors", ["NASDAQ"]),
    ("VRT", "Vertiv", "AI Infra", ["NYSE"]), ("NET", "Cloudflare", "Cybersecurity", ["NYSE"]),
    ("HOOD", "Robinhood", "Fintech", ["NASDAQ"]), ("COIN", "Coinbase", "Fintech", ["NASDAQ"]),
]

UA = {"User-Agent": "Mozilla/5.0"}
NAVER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148",
    "Referer": "https://m.stock.naver.com/"
}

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
                        code, name, mkt_raw = str(row.get("종목코드", "")).strip().zfill(6), str(row.get("회사명", "")).strip(), str(row.get("시장구분", "")).strip()
                        if is_valid_kr_common_stock(code, name) and code not in kr_map:
                            kr_map[code] = {"ticker": code, "name": name, "market": "KR", "indices": ["KOSDAQ" if "코스닥" in mkt_raw else "KOSPI"], "searchKeys": f"{code} {name}".upper()}
        except Exception:
            pass

    for code, name, mkt in BUILTIN_KR_MASTER:
        if code not in kr_map:
            kr_map[code] = {"ticker": code, "name": name, "market": "KR", "indices": [mkt], "searchKeys": f"{code} {name}".upper()}

    us_map = {}
    for sym, eng, sec, idxs in EXTRA_US_TICKERS:
        ko = US_KO_NAMES.get(sym, "")
        disp = f"{ko} ({eng})" if ko else eng
        us_map[sym] = {"ticker": sym, "name": disp, "engName": eng, "searchKeys": f"{sym} {ko} {eng}".upper(), "market": "US", "sector": sec, "indices": list(idxs)}

    try:
        r_sp = requests.get("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", headers=UA, timeout=5)
        for _, row in pd.read_html(io.StringIO(r_sp.text))[0].iterrows():
            sym, eng, sec = str(row["Symbol"]).strip().replace(".", "-"), str(row["Security"]).strip(), str(row.get("GICS Sector", "Equities")).strip()
            ko = US_KO_NAMES.get(sym, "")
            disp = f"{ko} ({eng})" if ko else eng
            if sym not in us_map:
                us_map[sym] = {"ticker": sym, "name": disp, "engName": eng, "searchKeys": f"{sym} {ko} {eng}".upper(), "market": "US", "sector": sec, "indices": ["SP500"]}
            elif "SP500" not in us_map[sym]["indices"]:
                us_map[sym]["indices"].append("SP500")
    except Exception:
        pass

    return list(kr_map.values()), list(us_map.values())

# 4. 전종목 스캐너 (OOM 방지: max_workers=4, 배치 20, 450일로 MA 계산 후 210일 압축 저장)
SCAN_CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".full_scan_cache.json")

def naver_json(code, path):
    try:
        r = requests.get(f"https://m.stock.naver.com/api/stock/{code}/{path}", headers=NAVER_HEADERS, timeout=3.5)
        return r.json() if r.status_code == 200 else {}
    except Exception:
        return {}

def naver_table(code, period):
    info = (naver_json(code, f"finance/{period}") or {}).get("financeInfo") or {}
    keys = sorted(t.get("key") for t in info.get("trTitleList", []) if t.get("key") and t.get("isConsensus") != "Y")
    out = {}
    for row in info.get("rowList", []):
        cols = row.get("columns") or {}
        out[str(row.get("title", "")).strip()] = [num((cols.get(k) or {}).get("value")) for k in keys]
    return out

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
    except Exception:
        return None

def fetch_kr_news_and_disclosures(code):
    items = []
    try:
        r = requests.get(f"https://m.stock.naver.com/api/news/stock/{code}?pageSize=5&page=1", headers=NAVER_HEADERS, timeout=3)
        if r.status_code == 200:
            j = r.json()
            for cl in (j if isinstance(j, list) else j.get("clusters", [])):
                for a in (cl.get("items", [cl]) if isinstance(cl, dict) else []):
                    tit = re.sub(r"<[^>]+>", "", str(a.get("title", ""))).strip()
                    if tit:
                        items.append(f"[뉴스] {tit}")
                        break
    except Exception:
        pass
    return items[:6]

def fetch_us_news(yf_ticker):
    items = []
    try:
        for n in (yf.Ticker(yf_ticker).news or [])[:5]:
            tit = n.get("title") or (n.get("content") or {}).get("title")
            if tit: items.append(f"[US News] {tit}")
    except Exception:
        pass
    return items[:5]

def scan_one_kr_stock(meta_item, bench_ret_6m, now_str):
    code, name, indices = meta_item["ticker"], meta_item["name"], meta_item["indices"]
    rows = fetch_naver_bars_fast(code, count=450)
    if not rows: return None
    closes, highs, vols = np.array([r[4] for r in rows], dtype=float), np.array([r[2] for r in rows], dtype=float), np.array([r[5] for r in rows], dtype=float)
    price = float(meta_item.get("price") or closes[-1])
    prev = float(closes[-2]) if len(closes) >= 2 else price
    chg_pct = float(meta_item["chg"]) if meta_item.get("chg") is not None else ((price - prev) / prev * 100 if prev > 0 else 0.0)
    closes[-1] = price

    ma50 = float(np.mean(closes[-50:])) if len(closes) >= 50 else price
    ma150 = float(np.mean(closes[-150:])) if len(closes) >= 150 else ma50
    ma200 = float(np.mean(closes[-200:])) if len(closes) >= 200 else ma150
    ma200_prev = float(np.mean(closes[-221:-21])) if len(closes) >= 221 else ma200
    ma200_slope, ma200_gap, ma50_gap = ma200 - ma200_prev, (price - ma200) / ma200 * 100 if ma200 > 0 else 0.0, (price - ma50) / ma50 * 100 if ma50 > 0 else 0.0
    high52, low52 = float(np.max(closes[-252:])), float(np.min(closes[-252:]))
    ret_6d = (price / float(closes[-7]) - 1) * 100 if len(closes) >= 7 else chg_pct
    ret_20d = (price / float(closes[-21]) - 1) * 100 if len(closes) >= 21 else ret_6d
    ret_6m = (price / float(closes[-126]) - 1) * 100 if len(closes) >= 126 else 0.0
    rs_rating = float(np.clip(50 + (ret_6m - bench_ret_6m) * 1.1, 10, 99))
    rets = np.diff(closes) / closes[:-1]
    vol_w = float(np.std(rets[-5:]) * np.sqrt(5) * 100) if len(rets) >= 5 else 4.0
    vol_m = float(np.std(rets[-20:]) * np.sqrt(20) * 100) if len(rets) >= 20 else 7.0
    pivot_price = float(np.max(highs[-21:-1])) if len(highs) >= 21 else high52
    pivot_gap = (price - pivot_price) / pivot_price * 100 if pivot_price > 0 else 0.0
    avg_vol20 = float(np.mean(vols[-21:-1])) if len(vols) >= 21 else float(np.mean(vols))
    vol_ratio = float(vols[-1]) / avg_vol20 if avg_vol20 > 0 else 1.0

    integ = naver_json(code, "integration")
    items = {str(i.get("code", "")): i.get("value") for i in integ.get("totalInfos", [])}
    q, a = naver_table(code, "quarter"), naver_table(code, "annual")
    mcap_eok = meta_item.get("mcap_eok")
    if not mcap_eok and items.get("marketValue"):
        s_mv = str(items.get("marketValue")).replace(",", "").replace(" ", "")
        jo, ek = re.search(r"(\d+)조", s_mv), re.search(r"(\d+)억", s_mv)
        if jo or ek: mcap_eok = (int(jo.group(1)) * 10000 if jo else 0) + (int(ek.group(1)) if ek else 0)
    mcap = mcap_eok * 1e8 if (mcap_eok and mcap_eok > 0) else None
    eps_ttm, bps, div_y = first_of(t_sum4(q, "EPS"), num(items.get("eps"))), first_of(t_last(q, "BPS"), num(items.get("bps"))), num(items.get("dividendYieldRatio"))
    rev_eok, op_eok = t_sum4(q, "매출액"), t_sum4(q, "영업이익")
    rev, ebit = (rev_eok * 1e8 if rev_eok is not None else None), (op_eok * 1e8 if op_eok is not None else None)
    roe, debt = first_of(t_last(a, "ROE"), t_last(q, "ROE")), first_of(t_last(q, "부채비율"), t_last(a, "부채비율"))
    eps_q, eps_y, rev_g = growth(t_last(q, "EPS"), t_last(q, "EPS", 4)), growth(t_last(a, "EPS"), t_last(a, "EPS", 1)), growth(t_last(q, "매출액"), t_last(q, "매출액", 4))
    loss = (eps_ttm is not None and eps_ttm <= 0)
    per = pos_div(price, eps_ttm) if eps_ttm is not None else None
    if per is not None and per <= 0: per = None
    pbr, psr = pos_div(price, bps), pos_div(mcap, rev)
    ey = round((ebit / mcap) * 100.0, 2) if (ebit is not None and mcap and mcap > 0) else None
    roic = round(roe / (1.0 + max(debt or 0.0, 0.0) / 220.0), 2) if (roe is not None and roe > 0) else roe
    g = first_of(eps_y, eps_q)
    pegy = round(per / (g + (div_y or 0.0)), 2) if (per is not None and g is not None and g + (div_y or 0.0) > 0) else None
    ocf = ebit

    def ge(v, x): return v is not None and v >= x
    def le(v, x): return v is not None and v <= x
    cash_ok = ocf is not None and ocf > 0
    st_oneil = "PASS" if (ge(eps_q, 25) and (ge(rev_g, 15) or ge(eps_y, 20)) and ge(roe, 17) and rs_rating >= 80 and cash_ok) else ("WARN" if (ge(eps_q, 15) and ge(roe, 14) and rs_rating >= 70) else "FAIL")
    st_lynch = "PASS" if (ge(per, 0) and le(pegy, 1.0) and le(debt, 80) and cash_ok) else ("WARN" if (ge(per, 0) and le(pegy, 1.3) and le(debt, 90)) else "FAIL")
    trend_score = int(sum([price > ma150, price > ma200, ma150 > ma200, ma200_slope > 0, ma50 > ma150, price > ma50, price >= low52 * 1.25, price >= high52 * 0.75]))
    st_miner = "PASS" if (trend_score >= 7 and ma50 > ma150 > ma200 and ma200_slope > 0) else ("WARN" if (trend_score >= 5 and price > ma50) else "FAIL")
    st_liver = "PASS" if (-2.0 <= pivot_gap <= 10.0 and vol_ratio >= 1.5 and price > ma50) else ("WARN" if (-5.0 <= pivot_gap <= 12.0 and vol_ratio >= 1.15) else "FAIL")
    st_fisher = "PASS" if (le(psr, 1.5) and le(debt, 80) and cash_ok and ma200_gap >= -10.0) else ("WARN" if (le(psr, 2.2) and le(debt, 85) and cash_ok and ma200_gap >= -15.0) else "FAIL")
    st_green = "PASS" if (ge(ey, 8.0) and ge(roic, 15.0) and le(debt, 80) and cash_ok) else ("WARN" if (ge(ey, 6.0) and ge(roic, 11.0) and le(debt, 90) and cash_ok) else "FAIL")

    def r2(v): return None if v is None else round(float(v), 2)
    statuses = {"oneil": st_oneil, "lynch": st_lynch, "minervini": st_miner, "livermore": st_liver, "fisher": st_fisher, "greenblatt": st_green}
    pass_cnt = sum(1 for k in ["oneil", "lynch", "minervini", "livermore", "fisher"] if statuses[k] == "PASS")
    pipe_stage = 0
    for idx_s, k_s in enumerate(["oneil", "lynch", "minervini", "livermore", "fisher"], 1):
        if statuses[k_s] == "PASS": pipe_stage = idx_s
        else: break

    # 450일 전체로 MA50/150/200 미리 계산 후 최근 210일만 담아 전송 (이평선이 앞쪽부터 끝까지 표시됨)
    bars_list = []
    start_i = max(0, len(rows) - 210)
    for i in range(start_i, len(rows)):
        r = rows[i]
        m50 = round(float(np.mean(closes[max(0, i - 49):i + 1])), 2) if i >= 49 else None
        m150 = round(float(np.mean(closes[max(0, i - 149):i + 1])), 2) if i >= 149 else None
        m200 = round(float(np.mean(closes[max(0, i - 199):i + 1])), 2) if i >= 199 else None
        bars_list.append({
            "date": f"{r[0][:4]}-{r[0][4:6]}-{r[0][6:8]}",
            "open": round(r[1], 2), "high": round(r[2], 2), "low": round(r[3], 2),
            "close": round(price if i == len(rows) - 1 else r[4], 2), "volume": r[5],
            "ma50": m50, "ma150": m150, "ma200": m200
        })

    return {
        "id": f"KR:{code}", "market": "KR", "exchange": indices[0], "session": "KRX", "ticker": code, "name": name, "engName": name,
        "sector": "KRX 보통주", "indices": indices, "fetchedAt": now_str, "dataComplete": all(v is not None for v in (psr, roe, debt, ocf)),
        "price": round(price, 2), "changePct": round(chg_pct, 2), "mcapEok": r2(mcap_eok), "ret6d": round(ret_6d, 2), "ret20d": round(ret_20d, 2),
        "ma50GapPct": round(ma50_gap, 2), "per": r2(per), "pbr": r2(pbr), "psr": r2(psr), "pegy": r2(pegy), "divYield": r2(div_y),
        "roe": r2(roe), "roic": r2(roic), "earningsYield": r2(ey), "debtRatio": r2(debt), "isLoss": loss, "epsGrowthQ": r2(eps_q),
        "epsGrowthY": r2(eps_y), "revGrowth": r2(rev_g), "ocfTtm": ocf, "rsRating": round(rs_rating, 1), "ma50": round(ma50, 2),
        "ma150": round(ma150, 2), "ma200": round(ma200, 2), "ma200Slope": round(ma200_slope, 4), "ma200GapPct": round(ma200_gap, 2),
        "high52w": round(high52, 2), "low52w": round(low52, 2), "volW": round(vol_w, 2), "volM": round(vol_m, 2),
        "pivotPrice": round(pivot_price, 2), "pivotGapPct": round(pivot_gap, 2), "volRatio": round(vol_ratio, 2),
        "trendScore": trend_score, "statuses": statuses, "passCount": pass_cnt, "pipelineStage": pipe_stage, "bars": bars_list
    }

def scan_one_us_stock(meta_item, df_bars, bench_ret_6m, now_str):
    sym, name, indices, sector = meta_item["ticker"], meta_item["name"], meta_item["indices"], meta_item.get("sector", "US Equities")
    if df_bars is None or len(df_bars) < 30: return None
    closes, highs, vols = df_bars["Close"].to_numpy(dtype=float), df_bars["High"].to_numpy(dtype=float), df_bars["Volume"].to_numpy(dtype=float)
    price = float(closes[-1])
    prev = float(closes[-2]) if len(closes) >= 2 else price
    chg_pct = (price - prev) / prev * 100 if prev > 0 else 0.0
    ma50 = float(np.mean(closes[-50:])) if len(closes) >= 50 else price
    ma150 = float(np.mean(closes[-150:])) if len(closes) >= 150 else ma50
    ma200 = float(np.mean(closes[-200:])) if len(closes) >= 200 else ma150
    ma200_prev = float(np.mean(closes[-221:-21])) if len(closes) >= 221 else ma200
    ma200_slope, ma200_gap, ma50_gap = ma200 - ma200_prev, (price - ma200) / ma200 * 100 if ma200 > 0 else 0.0, (price - ma50) / ma50 * 100 if ma50 > 0 else 0.0
    high52, low52 = float(np.max(closes[-252:])), float(np.min(closes[-252:]))
    ret_6d = (price / float(closes[-7]) - 1) * 100 if len(closes) >= 7 else chg_pct
    ret_20d = (price / float(closes[-21]) - 1) * 100 if len(closes) >= 21 else ret_6d
    ret_6m = (price / float(closes[-126]) - 1) * 100 if len(closes) >= 126 else 0.0
    rs_rating = float(np.clip(50 + (ret_6m - bench_ret_6m) * 1.1, 10, 99))
    rets = np.diff(closes) / closes[:-1]
    vol_w = float(np.std(rets[-5:]) * np.sqrt(5) * 100) if len(rets) >= 5 else 4.0
    vol_m = float(np.std(rets[-20:]) * np.sqrt(20) * 100) if len(rets) >= 20 else 7.0
    pivot_price = float(np.max(highs[-21:-1])) if len(highs) >= 21 else high52
    pivot_gap = (price - pivot_price) / pivot_price * 100 if pivot_price > 0 else 0.0
    avg_vol20 = float(np.mean(vols[-21:-1])) if len(vols) >= 21 else float(np.mean(vols))
    vol_ratio = float(vols[-1]) / avg_vol20 if avg_vol20 > 0 else 1.0

    try: info = yf.Ticker(sym).info or {}
    except Exception: info = {}
    shares = num(info.get("sharesOutstanding"))
    mcap = (price * shares) if (shares and shares > 0) else num(info.get("marketCap"))
    ni, tot_rev, ebitda = num(info.get("netIncomeToCommon")), num(info.get("totalRevenue")), num(info.get("ebitda") or info.get("operatingCashflow"))
    tot_debt, tot_cash, bv = num(info.get("totalDebt")) or 0.0, num(info.get("totalCash")) or 0.0, num(info.get("bookValue"))
    per = pos_div(mcap, ni) if (mcap and ni and ni > 0) else num(info.get("trailingPE") or info.get("forwardPE"))
    pbr = pos_div(price, bv) if (bv and bv > 0) else num(info.get("priceToBook"))
    psr = pos_div(mcap, tot_rev) if (mcap and tot_rev and tot_rev > 0) else num(info.get("priceToSalesTrailing12Months"))
    roe = num(info.get("returnOnEquity"))
    roe = roe * 100.0 if roe is not None else None
    debt = num(info.get("debtToEquity"))
    eps_q = num(info.get("earningsQuarterlyGrowth") or info.get("earningsGrowth"))
    eps_q = eps_q * 100.0 if eps_q is not None else None
    rev_g = num(info.get("revenueGrowth"))
    rev_g = rev_g * 100.0 if rev_g is not None else None
    ocf = num(info.get("operatingCashflow"))
    div_rate = num(info.get("dividendRate") or info.get("trailingAnnualDividendRate"))
    div_y = round((div_rate / price) * 100.0, 2) if (div_rate is not None and price > 0) else 0.0
    if div_y > 20.0: div_y = 0.0
    ev = max(mcap + tot_debt - tot_cash, mcap * 0.7) if mcap else None
    ey = round((ebitda / ev) * 100.0, 2) if (ebitda and ev and ev > 0) else None
    roic = round(roe / (1.0 + max(debt or 0.0, 0.0) / 220.0), 2) if (roe is not None and roe > 0) else roe
    pegy = round(per / (eps_q + div_y), 2) if (per and per > 0 and eps_q and eps_q + div_y > 0) else None

    def ge(v, x): return v is not None and v >= x
    def le(v, x): return v is not None and v <= x
    cash_ok = ocf is not None and ocf > 0
    st_oneil = "PASS" if (ge(eps_q, 25) and ge(rev_g, 15) and ge(roe, 17) and rs_rating >= 80 and cash_ok) else ("WARN" if (ge(eps_q, 15) and ge(roe, 14) and rs_rating >= 70) else "FAIL")
    st_lynch = "PASS" if (ge(per, 0) and le(pegy, 1.0) and le(debt, 80) and cash_ok) else ("WARN" if (ge(per, 0) and le(pegy, 1.3) and le(debt, 90)) else "FAIL")
    trend_score = int(sum([price > ma150, price > ma200, ma150 > ma200, ma200_slope > 0, ma50 > ma150, price > ma50, price >= low52 * 1.25, price >= high52 * 0.75]))
    st_miner = "PASS" if (trend_score >= 7 and ma50 > ma150 > ma200 and ma200_slope > 0) else ("WARN" if (trend_score >= 5 and price > ma50) else "FAIL")
    st_liver = "PASS" if (-2.0 <= pivot_gap <= 10.0 and vol_ratio >= 1.5 and price > ma50) else ("WARN" if (-5.0 <= pivot_gap <= 12.0 and vol_ratio >= 1.15) else "FAIL")
    st_fisher = "PASS" if (le(psr, 1.5) and le(debt, 80) and cash_ok and ma200_gap >= -10.0) else ("WARN" if (le(psr, 2.2) and le(debt, 85) and cash_ok and ma200_gap >= -15.0) else "FAIL")
    st_green = "PASS" if (ge(ey, 8.0) and ge(roic, 15.0) and le(debt, 80) and cash_ok) else ("WARN" if (ge(ey, 6.0) and ge(roic, 11.0) and le(debt, 90) and cash_ok) else "FAIL")

    def r2(v): return None if v is None else round(float(v), 2)
    statuses = {"oneil": st_oneil, "lynch": st_lynch, "minervini": st_miner, "livermore": st_liver, "fisher": st_fisher, "greenblatt": st_green}
    pass_cnt = sum(1 for k in ["oneil", "lynch", "minervini", "livermore", "fisher"] if statuses[k] == "PASS")
    pipe_stage = 0
    for idx_s, k_s in enumerate(["oneil", "lynch", "minervini", "livermore", "fisher"], 1):
        if statuses[k_s] == "PASS": pipe_stage = idx_s
        else: break

    bars_list = []
    start_i = max(0, len(df_bars) - 210)
    for i in range(start_i, len(df_bars)):
        dt = df_bars.index[i]
        r = df_bars.iloc[i]
        m50 = round(float(np.mean(closes[max(0, i - 49):i + 1])), 2) if i >= 49 else None
        m150 = round(float(np.mean(closes[max(0, i - 149):i + 1])), 2) if i >= 149 else None
        m200 = round(float(np.mean(closes[max(0, i - 199):i + 1])), 2) if i >= 199 else None
        bars_list.append({
            "date": str(dt)[:10],
            "open": round(float(r["Open"]), 2), "high": round(float(r["High"]), 2),
            "low": round(float(r["Low"]), 2), "close": round(float(r["Close"]), 2), "volume": float(r["Volume"]),
            "ma50": m50, "ma150": m150, "ma200": m200
        })

    return {
        "id": f"US:{sym}", "market": "US", "exchange": indices[0], "session": "US", "ticker": sym, "name": name, "engName": name,
        "sector": sector, "indices": indices, "fetchedAt": now_str, "dataComplete": all(v is not None for v in (psr, roe, debt, ocf)),
        "price": round(price, 2), "changePct": round(chg_pct, 2), "mcapEok": None, "ret6d": round(ret_6d, 2), "ret20d": round(ret_20d, 2),
        "ma50GapPct": round(ma50_gap, 2), "per": r2(per), "pbr": r2(pbr), "psr": r2(psr), "pegy": r2(pegy), "divYield": r2(div_y),
        "roe": r2(roe), "roic": r2(roic), "earningsYield": r2(ey), "debtRatio": r2(debt), "isLoss": (ni is not None and ni <= 0),
        "epsGrowthQ": r2(eps_q), "epsGrowthY": r2(eps_q), "revGrowth": r2(rev_g), "ocfTtm": ocf, "rsRating": round(rs_rating, 1),
        "ma50": round(ma50, 2), "ma150": round(ma150, 2), "ma200": round(ma200, 2), "ma200Slope": round(ma200_slope, 4),
        "ma200GapPct": round(ma200_gap, 2), "high52w": round(high52, 2), "low52w": round(low52, 2), "volW": round(vol_w, 2),
        "volM": round(vol_m, 2), "pivotPrice": round(pivot_price, 2), "pivotGapPct": round(pivot_gap, 2), "volRatio": round(vol_ratio, 2),
        "trendScore": trend_score, "statuses": statuses, "passCount": pass_cnt, "pipelineStage": pipe_stage, "bars": bars_list
    }

@st.cache_resource
def global_scanner_store():
    kr_records, us_records, updated_at = {}, {}, ""
    try:
        if os.path.exists(SCAN_CACHE_FILE):
            with open(SCAN_CACHE_FILE, encoding="utf-8") as fp:
                saved = json.load(fp)
            kr_records, us_records, updated_at = saved.get("KR", {}), saved.get("US", {}), saved.get("updatedAt", "")
    except Exception:
        pass
    return {"KR": kr_records, "US": us_records, "updatedAt": updated_at, "lock": threading.Lock(), "running": False}

def persist_scan_cache(store):
    try:
        with store["lock"]:
            with open(SCAN_CACHE_FILE + ".tmp", "w", encoding="utf-8") as fp:
                json.dump({"updatedAt": store["updatedAt"], "KR": store["KR"], "US": store["US"]}, fp, ensure_ascii=False)
            os.replace(SCAN_CACHE_FILE + ".tmp", SCAN_CACHE_FILE)
    except Exception:
        pass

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
                for m_k, b_sym in [("KR", "^KS11"), ("US", "^GSPC")]:
                    bdf = b_raw[b_sym].dropna(subset=["Close"])
                    if len(bdf) >= 126:
                        r6 = (float(bdf["Close"].iloc[-1]) / float(bdf["Close"].iloc[-126]) - 1) * 100
                        if m_k == "KR": bench_kr = r6
                        else: bench_us = r6
            except Exception:
                pass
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
                    def proc_us(it):
                        try: df_sub = raw_us[it["ticker"]].dropna(subset=["Close"]) if raw_us is not None else None
                        except Exception: df_sub = None
                        return scan_one_us_stock(it, df_sub, bench_us, now_str)
                    with ThreadPoolExecutor(max_workers=4) as ex:
                        for rec in ex.map(proc_us, sub):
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
        except Exception:
            pass
        st.rerun()

    query_str, open_id, lookup_warn = st.query_params.get("q", "").strip(), st.query_params.get("open", "").strip(), ""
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
        d_mkt, d_tk = open_id.split(":", 1)
        detail_news[d_tk] = fetch_kr_news_and_disclosures(d_tk) if d_mkt == "KR" else fetch_us_news(d_tk)

    kr_stocks_list, us_stocks_list = list(store["KR"].values()), list(store["US"].values())
    payload_json = json.dumps({
        "KR": {"ok": True, "source": f"국내 전종목 스캐너 ({len(kr_stocks_list):,} / {len(kr_dir):,}개)", "fetchedAt": store["updatedAt"], "verifiedDb": {"updatedAt": store["updatedAt"], "stocks": kr_stocks_list}},
        "US": {"ok": True, "source": f"미국 전종목 스캐너 ({len(us_stocks_list):,} / {len(us_dir):,}개)", "fetchedAt": store["updatedAt"], "verifiedDb": {"updatedAt": store["updatedAt"], "stocks": us_stocks_list}},
        "DIR": kr_dir + us_dir, "DETAIL_NEWS": detail_news,
        "SCAN_STATUS": {"running": store["running"], "krDone": len(kr_stocks_list), "krTotal": len(kr_dir), "usDone": len(us_stocks_list), "usTotal": len(us_dir)},
        "UPDATED_AT": store["updatedAt"], "OPEN": open_id, "LOOKUP_WARN": lookup_warn, "GEMINI_KEY": gemini_api_key
    }, ensure_ascii=False).replace("</", "<\\/")

    # 6. 프론트엔드 (풀버전 UI + 하단 여백 pb-24 + 차트 천단위 콤마 + 긴 150/200일선)
    full_html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>FitValue Investing — 국내·해외 전종목 5대 투자 대가 스캐너</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <script src="https://unpkg.com/lightweight-charts@4.2.3/dist/lightweight-charts.standalone.production.js"></script>
  <style>
    :root {{ --bg-app: #F6F5F0; --bg-header: #F6F5F0; --bg-card: #FFFFFF; --bg-sub: #EFEDE6; --bg-hover: #E7E4DA; --border-main: #DCD8CC; --border-strong: #C5C0B2; --text-primary: #111827; --text-secondary: #374151; --text-muted: #6B7280; --accent-gold: #D97706; --accent-green: #059669; --accent-red: #DC2626; --accent-blue: #1D4ED8; --accent-purple: #7C3AED; --card-shadow: 0 2px 8px rgba(17,24,39,0.04); }}
    body.theme-onyx {{ --bg-app: #07090D; --bg-header: #07090D; --bg-card: #11151C; --bg-sub: #0B0E14; --bg-hover: #19202B; --border-main: #2A3241; --border-strong: #3B4659; --text-primary: #F8FAFC; --text-secondary: #CBD5E1; --text-muted: #94A3B8; --accent-gold: #F59E0B; --accent-green: #22C55E; --accent-red: #F43F5E; --accent-blue: #38BDF8; --accent-purple: #C084FC; --card-shadow: 0 4px 16px rgba(0,0,0,0.45); }}
    html, body {{ height: 100vh; margin: 0; padding: 0; overflow-y: auto; overflow-x: hidden; background-color: var(--bg-app); color: var(--text-primary); font-family: Inter, -apple-system, BlinkMacSystemFont, "Noto Sans KR", sans-serif; transition: background-color 0.2s, color 0.2s; }}
    .tabular-nums {{ font-variant-numeric: tabular-nums; }}
    .fv-header {{ background-color: var(--bg-header); border-bottom: 1px solid var(--border-main); }}
    .fv-card {{ background-color: var(--bg-card); border: 1px solid var(--border-main); box-shadow: var(--card-shadow); }}
    .fv-sub {{ background-color: var(--bg-sub); border: 1px solid var(--border-main); }}
    .fv-sticky-th {{ position: sticky; top: 0; z-index: 30; background-color: var(--bg-sub); box-shadow: 0 2px 4px rgba(0,0,0,0.06), inset 0 -1px 0 var(--border-strong); }}
    .fv-input {{ background-color: var(--bg-card); border: 1px solid var(--border-strong); color: var(--text-primary); }}
    .fv-row:hover {{ background-color: var(--bg-hover); }}
    .fv-text-main {{ color: var(--text-primary); }} .fv-text-sub {{ color: var(--text-secondary); }} .fv-text-muted {{ color: var(--text-muted); }}
    .fv-up {{ color: var(--accent-green); }} .fv-down {{ color: var(--accent-red); }} .fv-gold {{ color: var(--accent-gold); }} .fv-blue {{ color: var(--accent-blue); }} .fv-purple {{ color: var(--accent-purple); }}
  </style>
  <script>
    window.__MS_DATA__ = {payload_json};
    const _origFetch = window.fetch.bind(window);
  </script>
</head>
<body class="antialiased">
  <header class="fv-header">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 py-3 space-y-2.5">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <button id="brand-home-btn" type="button" class="flex items-center gap-3 text-left">
          <div class="w-9 h-9 rounded-xl bg-emerald-600 text-white flex items-center justify-center font-extrabold shadow-sm">FV</div>
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <span class="text-base sm:text-lg font-extrabold fv-text-main">FitValue <span class="fv-up">Investing</span></span>
              <span class="px-2 py-0.5 text-[10px] font-bold rounded-full bg-emerald-500/15 fv-up border border-emerald-500/35">● 국내·미국 전종목 풀스캔 엔진</span>
            </div>
            <p id="header-subtitle" class="text-[11px] fv-text-muted">윌리엄 오닐 · 피터 린치 · 마크 미너비니 · 제시 리버모어 · 켄 피셔 5대 투자대가 전종목 AI 검증</p>
          </div>
        </button>
        <div class="flex flex-wrap items-center gap-2 shrink-0">
          <button id="theme-toggle-btn" type="button" data-action="toggle-theme" class="px-3 py-2 rounded-xl text-xs font-extrabold fv-card fv-text-main">🌙 다크(오닉스)</button>
          <button id="toggle-ai-btn" type="button" data-action="toggle-ai-drawer" class="px-3 py-2 rounded-xl text-xs font-extrabold bg-indigo-600 text-white shadow-sm">✨ Gemini AI 질문</button>
          <button id="open-backtest-btn" type="button" data-action="open-portfolio-backtest" class="px-3 py-2 rounded-xl text-xs font-bold bg-amber-500/15 border border-amber-500/40 fv-gold">📊 백테스트</button>
          <button id="toggle-guide-btn" type="button" class="hidden sm:inline-flex px-3 py-2 rounded-xl text-xs font-semibold fv-card fv-text-sub">⚙ 5대 기준</button>
          <button id="scan-sync-btn" type="button" data-action="sync-scan" class="px-3 py-2 rounded-xl text-xs font-bold fv-card fv-blue">↻ 스캔반영 ({len(kr_stocks_list):,}/{len(kr_dir):,})</button>
        </div>
      </div>
      <div id="search-wrapper" class="relative">
        <div class="flex items-center gap-2">
          <input id="global-search-input" type="text" autocomplete="off" placeholder="국내({len(kr_dir):,}개)·미국({len(us_dir):,}개) 전종목 검색 (삼, 현, 아, 에이피알, 코닝, GLW...)" class="flex-1 px-4 py-2 text-sm rounded-xl fv-input outline-none" />
          <button id="search-submit-btn" type="button" class="px-4 py-2 rounded-xl text-xs sm:text-sm font-bold bg-emerald-600 text-white shrink-0">정밀진단</button>
        </div>
        <div id="search-dropdown" class="hidden absolute left-0 right-0 mt-1.5 fv-card rounded-xl shadow-2xl overflow-hidden z-[90] max-h-80 overflow-y-auto"></div>
      </div>
    </div>
  </header>
  <main id="main-root" class="max-w-7xl mx-auto px-4 sm:px-6 pt-4 pb-24 space-y-4"></main>
  <div id="backtest-modal-root" style="display:none;" class="hidden fixed inset-0 z-[100] bg-black/65 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5 overflow-y-auto"></div>
  <div id="ai-drawer-root" style="display:none;" class="fixed top-0 right-0 bottom-0 z-[110] w-full sm:w-[450px] fv-card border-l border-indigo-500/40 shadow-2xl flex flex-col pb-12"></div>
  <script>
    (function () {{
      var savedTheme = "ivory", savedSlot5 = "fisher";
      try {{ savedTheme = localStorage.getItem("fv_ui_theme") || "ivory"; savedSlot5 = localStorage.getItem("fv_slot5_master") || "fisher"; }} catch (e) {{}}
      var state = {{
        theme: savedTheme, slot5Master: savedSlot5 === "greenblatt" ? "greenblatt" : "fisher",
        market: "KR", selectedIndex: "ALL", filterMode: "COMBO", comboLogic: "AND", stageFilter: "ALL",
        comboSelected: {{ oneil: false, lynch: false, minervini: false, livermore: false, fisher: false, greenblatt: false }},
        minCrowns: 0, includeWarn: false, shortTrendMode: false, sortKey: "passCount", sortDir: "desc", visibleLimit: 200,
        selectedStock: null, showGuide: false,
        stocksByMarket: {{ KR: (window.__MS_DATA__.KR.verifiedDb.stocks || []), US: (window.__MS_DATA__.US.verifiedDb.stocks || []) }},
        metaByMarket: {{ KR: window.__MS_DATA__.KR, US: window.__MS_DATA__.US }},
        ai: {{ open: false, apiKey: window.__MS_DATA__.GEMINI_KEY || localStorage.getItem("fv_gemini_key") || "", forceResearch: false, input: "", loading: false, messages: [{{ role: "assistant", text: "안녕하세요! FitValue Investing 실전 트레이딩 AI 애널리스트입니다.\\n\\n• 종목을 선택하고 타점·과열도·손절가·재료를 질문해 보세요." }}] }},
        backtest: {{ open: false, mode: "PORTFOLIO", market: "KR", strategyKey: "CROWN3", sampleLimit: 20, ticker: "", selectedMaster: "fisher", error: "", result: null }}
      }};

      function getActiveMasterKeys() {{ return ["oneil", "lynch", "minervini", "livermore", state.slot5Master]; }}
      function getDynamicPassCount(stock) {{ var st = stock.statuses || {{}}, keys = getActiveMasterKeys(), cnt = 0; for (var i = 0; i < keys.length; i++) if (st[keys[i]] === "PASS") cnt++; return cnt; }}
      function getDynamicPipelineStage(stock) {{ var st = stock.statuses || {{}}, keys = getActiveMasterKeys(), stg = 0; for (var i = 0; i < keys.length; i++) {{ if (st[keys[i]] === "PASS") stg = i + 1; else break; }} return stg; }}
      function updateHeaderSubtitle() {{ var el = document.getElementById("header-subtitle"); if (el) el.textContent = "윌리엄 오닐 · 피터 린치 · 마크 미너비니 · 제시 리버모어 · " + (state.slot5Master === "greenblatt" ? "조엘 그린블라트 (마법공식)" : "켄 피셔 (PSR)") + " 5대 투자대가 전종목 AI 검증"; }}
      function applyTheme(t) {{ state.theme = t === "onyx" ? "onyx" : "ivory"; if (state.theme === "onyx") document.body.classList.add("theme-onyx"); else document.body.classList.remove("theme-onyx"); var b = document.getElementById("theme-toggle-btn"); if (b) b.innerHTML = state.theme === "onyx" ? "☀️ 아이보리" : "🌙 다크(오닉스)"; try {{ localStorage.setItem("fv_ui_theme", state.theme); }} catch (e) {{}} }}
      applyTheme(state.theme); updateHeaderSubtitle();

      function isNum(v) {{ return typeof v === "number" && isFinite(v); }}
      function esc(v) {{ return String(v == null ? "" : v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }}
      function fmtPrice(v, m) {{ return !isNum(v) ? "N/A" : (m === "KR" ? (Math.round(v).toLocaleString() + "원") : ("$" + v.toLocaleString(undefined, {{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}))); }}
      function fmtPct(v, p) {{ return !isNum(v) ? "N/A" : ((p && v > 0 ? "+" : "") + v.toFixed(1) + "%"); }}
      function isShortTermTrendMomentum(s) {{ var st = s.statuses || {{}}; return (st.minervini === "PASS" || st.minervini === "WARN") && s.price > s.ma50 && (st.livermore === "PASS" || st.livermore === "WARN") && s.volRatio >= 1.2 && s.pivotGapPct >= -3.0 && s.pivotGapPct <= 12.0 && isNum(s.changePct) && s.changePct >= 0.5; }}

      function selectStockInstant(s) {{ if (!s) return; state.market = s.market; state.selectedStock = s; renderMain(); window.scrollTo({{ top: 0, behavior: "smooth" }}); if (state.ai.open) renderAiDrawer(); }}
      function openStockByTickerOrQuery(q, m, n) {{
        var s = String(q || "").trim(); if (!s) return;
        var dd = document.getElementById("search-dropdown"); if (dd) dd.classList.add("hidden");
        var hit = state.stocksByMarket.KR.concat(state.stocksByMarket.US).find(function (x) {{ return x.ticker.toUpperCase() === s.toUpperCase() || x.name.toUpperCase() === s.toUpperCase(); }});
        if (hit) {{ selectStockInstant(hit); return; }}
        try {{ var u = new URL(window.parent.location.href); u.searchParams.set("q", s); u.searchParams.delete("open"); window.parent.location.href = u.toString(); }} catch (e) {{ window.location.href = "?q=" + encodeURIComponent(s); }}
      }}

      function renderMetricCardWithTooltip(o) {{
        var fc = o.fitType === "GOOD" ? "fv-up" : (o.fitType === "WARN" ? "fv-gold" : "fv-down");
        return "<div class=\\"group relative fv-card hover:border-indigo-500/60 rounded-xl p-3 cursor-help flex flex-col justify-between\\"><div class=\\"flex items-center justify-between gap-1\\"><span class=\\"text-[10px] truncate " + (o.titleCls || "fv-text-muted") + "\\">" + esc(o.title) + "</span><span class=\\"text-[10px] fv-text-muted\\">ⓘ</span></div><div class=\\"font-bold mt-1 truncate " + (o.valCls || "fv-text-main") + "\\">" + esc(o.displayVal) + "</div><div class=\\"hidden group-hover:block absolute left-1/2 -translate-x-1/2 top-full mt-2 w-60 p-3 rounded-xl fv-card border-2 border-indigo-500/70 shadow-2xl z-[80] text-[11px] pointer-events-none\\"><div class=\\"font-extrabold border-b border-[var(--border-main)] pb-1 mb-1\\">" + esc(o.tipHeader) + "</div><div class=\\"fv-text-sub\\">• " + esc(o.tipCompare) + "</div><div class=\\"mt-1 font-extrabold " + fc + "\\">" + esc(o.tipVerdict) + "</div></div></div>";
      }}

      function buildMetricCardsHtml(s) {{
        var c = [], pbrTxt = isNum(s.pbr) ? s.pbr.toFixed(2) : "N/A", pv = s.per > 0;
        c.push(renderMetricCardWithTooltip({{ title: "PER / PBR", displayVal: (pv ? s.per.toFixed(1) : "N/A") + " / " + pbrTxt, tipHeader: "PER / PBR", tipCompare: pv ? "가치주 기준 ≤20배" : "적자/없음", fitType: (pv && s.per <= 20) ? "GOOD" : "WARN", tipVerdict: (pv && s.per <= 20) ? "● 저평가 적합" : "▲ 확인 필요" }}));
        if (state.slot5Master === "greenblatt") c.push(renderMetricCardWithTooltip({{ title: "EY / ROIC", titleCls: "fv-purple font-bold", valCls: "fv-purple", displayVal: fmtPct(s.earningsYield, false) + " / " + fmtPct(s.roic, false), tipHeader: "마법공식", tipCompare: "EY≥8%, ROIC≥15%", fitType: (s.earningsYield >= 8 && s.roic >= 15) ? "GOOD" : "BAD", tipVerdict: (s.earningsYield >= 8 && s.roic >= 15) ? "● 적합" : "✕ 미달" }}));
        else c.push(renderMetricCardWithTooltip({{ title: "PSR (피셔)", titleCls: "fv-purple font-bold", valCls: "fv-purple", displayVal: s.psr > 0 ? (s.psr.toFixed(2) + "배") : "N/A", tipHeader: "PSR (피셔)", tipCompare: "기준 ≤1.5배", fitType: (s.psr > 0 && s.psr <= 1.5) ? "GOOD" : "BAD", tipVerdict: (s.psr > 0 && s.psr <= 1.5) ? "● 적합" : "✕ 미달" }}));
        var pyv = isNum(s.pegy) && s.pegy > 0 && s.pegy < 50;
        c.push(renderMetricCardWithTooltip({{ title: "PEGY / 배당", displayVal: (pyv ? s.pegy.toFixed(2) : "N/A") + " / " + fmtPct(s.divYield, false), tipHeader: "PEGY", tipCompare: "린치 ≤1.0", fitType: (pyv && s.pegy <= 1.0) ? "GOOD" : "BAD", tipVerdict: (pyv && s.pegy <= 1.0) ? "● 적합" : "✕ 미달" }}));
        c.push(renderMetricCardWithTooltip({{ title: "ROE / 부채비율", displayVal: fmtPct(s.roe, false) + " / " + fmtPct(s.debtRatio, false), tipHeader: "ROE / 부채", tipCompare: "ROE≥17%, 부채≤80%", fitType: (s.roe >= 17 && isNum(s.debtRatio) && s.debtRatio <= 80) ? "GOOD" : "BAD", tipVerdict: (s.roe >= 17 && isNum(s.debtRatio) && s.debtRatio <= 80) ? "● 적합" : "✕ 미달" }}));
        c.push(renderMetricCardWithTooltip({{ title: "RS 상대강도", valCls: s.rsRating >= 80 ? "fv-up" : "fv-text-main", displayVal: Math.round(s.rsRating) + "점", tipHeader: "RS 상대강도", tipCompare: "오닐 ≥80점", fitType: s.rsRating >= 80 ? "GOOD" : "BAD", tipVerdict: s.rsRating >= 80 ? "● 주도주" : "✕ 약세" }}));
        c.push(renderMetricCardWithTooltip({{ title: "50일선", displayVal: fmtPrice(s.ma50, s.market), tipHeader: "50일선", tipCompare: s.price > s.ma50 ? "위 지지" : "하회", fitType: s.price > s.ma50 ? "GOOD" : "BAD", tipVerdict: s.price > s.ma50 ? "● 양호" : "✕ 이탈" }}));
        c.push(renderMetricCardWithTooltip({{ title: "150일선", displayVal: fmtPrice(s.ma150, s.market), tipHeader: "150일선", tipCompare: s.price > s.ma150 ? "상회" : "하회", fitType: s.price > s.ma150 ? "GOOD" : "BAD", tipVerdict: s.price > s.ma150 ? "● 양호" : "✕ 미달" }}));
        c.push(renderMetricCardWithTooltip({{ title: "200일선", displayVal: fmtPrice(s.ma200, s.market), tipHeader: "200일선", tipCompare: "괴리 " + fmtPct(s.ma200GapPct, true), fitType: (s.price > s.ma200 && s.ma200Slope > 0) ? "GOOD" : "BAD", tipVerdict: (s.price > s.ma200 && s.ma200Slope > 0) ? "● 상승추세" : "✕ 하락/횡보" }}));
        c.push(renderMetricCardWithTooltip({{ title: "52주 고 / 저", displayVal: fmtPrice(s.high52w, s.market) + " / " + fmtPrice(s.low52w, s.market), tipHeader: "52주 최고/최저", tipCompare: "신고가 근접", fitType: (s.price >= s.high52w * 0.75) ? "GOOD" : "BAD", tipVerdict: (s.price >= s.high52w * 0.75) ? "● 양호" : "✕ 낙폭과다" }}));
        return c.join("\\n");
      }}

      function buildLiveContextSummary() {{
        var all = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
        var lines = ["[5대 대가 기준] 1.오닐(EPS≥25%, 매출≥15%, ROE≥17%, RS≥80) | 2.린치(PEGY≤1.0, 부채≤80%) | 3.미너비니(정배열 50>150>200) | 4.리버모어(피벗 돌파, 거래량≥1.5x) | 5." + (state.slot5Master === "greenblatt" ? "그린블라트(EY≥8%, ROIC≥15%)" : "켄 피셔(PSR≤1.5)")];
        if (state.selectedStock) {{
          var s = state.selectedStock;
          var s8 = s.market === "KR" ? Math.round(s.price * 0.92).toLocaleString() + "원" : "$" + (s.price * 0.92).toFixed(2);
          var s10 = s.market === "KR" ? Math.round(s.price * 0.90).toLocaleString() + "원" : "$" + (s.price * 0.90).toFixed(2);
          lines.push("[선택 종목] " + s.name + "(" + s.ticker + "): 현재가 " + fmtPrice(s.price, s.market) + ", 전일대비 " + fmtPct(s.changePct, true) + ", 6일등락 " + fmtPct(s.ret6d, true) + ", 20일등락 " + fmtPct(s.ret20d, true) + ", " + getDynamicPassCount(s) + "/5관왕 " + JSON.stringify(s.statuses) + ", PER=" + s.per + ", PSR=" + s.psr + ", ROE=" + s.roe + "%, RS=" + Math.round(s.rsRating) + ", 거래량배수=" + s.volRatio + "x, 오닐손절(-8%)=" + s8 + ", 리버모어손절(-10%)=" + s10);
          var nList = (window.__MS_DATA__.DETAIL_NEWS && window.__MS_DATA__.DETAIL_NEWS[s.ticker]) || [];
          if (nList.length) lines.push("[최신 뉴스] " + nList.join(" | "));
        }}
        var top = all.slice().sort(function(a, b) {{ return getDynamicPassCount(b) - getDynamicPassCount(a); }}).slice(0, 60);
        for (var i = 0; i < top.length; i++) lines.push("- " + top[i].name + "(" + top[i].ticker + "): " + getDynamicPassCount(top[i]) + "/5관왕, " + top[i].price + ", RS " + Math.round(top[i].rsRating));
        return lines.join("\\n");
      }}

      async function askGeminiAI(q) {{
        var text = String(q || "").trim(); if (!text || state.ai.loading) return;
        var key = String(state.ai.apiKey || "").trim();
        if (!key) {{ state.ai.messages.push({{ role: "user", text: text }}, {{ role: "assistant", text: "⚠ Gemini API 키가 설정되지 않았습니다." }}); state.ai.input = ""; renderAiDrawer(); return; }}
        state.ai.messages.push({{ role: "user", text: text }}); state.ai.input = ""; state.ai.loading = true; renderAiDrawer();
        var sys = "당신은 여의도·월스트리트 프랍 트레이딩 수석 애널리스트입니다. 서론/양비론 없이 첫 문장부터 직설적 결론과 구체적 수치(이격도, 급등폭, 진입/손절 가격)를 제시하세요.\\n" + buildLiveContextSummary();
        var contents = state.ai.messages.filter(function (m) {{ return !m.isError; }}).slice(-6).map(function (m) {{ return {{ role: m.role === "user" ? "user" : "model", parts: [{{ text: m.raw || m.text }}] }}; }});
        while (contents.length && contents[0].role !== "user") contents.shift();
        var models = ["gemini-2.5-flash", "gemini-3.5-flash-lite", "gemini-3-flash-preview"], errors = [], reply = "", used = "";
        for (var i = 0; i < models.length && !reply; i++) {{
          try {{
            var res = await _origFetch("https://generativelanguage.googleapis.com/v1beta/models/" + models[i] + ":generateContent", {{ method: "POST", headers: {{ "Content-Type": "application/json", "x-goog-api-key": key }}, body: JSON.stringify({{ systemInstruction: {{ parts: [{{ text: sys }}] }}, contents: contents, generationConfig: {{ temperature: 0.3, maxOutputTokens: 4096 }} }}) }});
            var data = await res.json();
            if (!res.ok) {{ errors.push(models[i] + ": " + res.status); continue; }}
            var cand = (data.candidates && data.candidates[0]) || {{}};
            reply = ((cand.content && cand.content.parts) || []).filter(function (x) {{ return !x.thought; }}).map(function (x) {{ return x.text || ""; }}).join("");
            if (reply) used = models[i];
          }} catch (err) {{ errors.push(models[i] + ": " + String(err.message || err)); }}
        }}
        if (reply) state.ai.messages.push({{ role: "assistant", text: reply + "\\n\\n— " + used, raw: reply }});
        else state.ai.messages.push({{ role: "assistant", isError: true, text: "⚠ API 호출 오류\\n" + errors.join("\\n") }});
        state.ai.loading = false; renderAiDrawer();
      }}

      function renderAiDrawer() {{
        var root = document.getElementById("ai-drawer-root"); if (!root) return;
        if (!state.ai.open) {{ root.style.display = "none"; root.innerHTML = ""; return; }}
        root.style.display = "flex";
        var h = ["<div class=\\"px-4 py-3 border-b border-[var(--border-main)] fv-sub flex items-center justify-between\\"><div><div class=\\"text-sm font-extrabold\\">✨ Gemini 실전 트레이딩 애널리스트</div><div class=\\"text-[11px] text-indigo-500\\">" + (state.selectedStock ? ("선택: " + esc(state.selectedStock.name)) : "종목 선택 후 질문") + "</div></div><button type=\\"button\\" data-action=\\"close-ai-drawer\\" class=\\"px-2.5 py-1 rounded-lg text-xs font-bold fv-card\\">✕ 닫기</button></div>"];
        if (!state.ai.apiKey) h.push("<div class=\\"px-4 py-2 bg-amber-500/15 flex gap-2\\"><input type=\\"password\\" data-action=\\"ai-key-input\\" placeholder=\\"Gemini API Key\\" class=\\"flex-1 px-2.5 py-1.5 rounded-lg fv-input text-xs\\" /><button type=\\"button\\" data-action=\\"save-ai-key\\" class=\\"px-3 py-1.5 rounded-lg bg-amber-500 text-white text-xs font-bold\\">저장</button></div>");
        h.push("<div id=\\"ai-chat-scroll\\" class=\\"flex-1 p-3.5 overflow-y-auto space-y-2.5 text-xs\\">");
        for (var m = 0; m < state.ai.messages.length; m++) {{
          var msg = state.ai.messages[m];
          h.push(msg.role === "user" ? "<div class=\\"flex justify-end\\"><div class=\\"max-w-[85%] bg-indigo-600 text-white px-3.5 py-2 rounded-2xl\\">" + esc(msg.text) + "</div></div>" : "<div class=\\"flex justify-start\\"><div class=\\"max-w-[92%] fv-sub px-3.5 py-2.5 rounded-2xl\\">" + esc(msg.text).replace(/\\*\\*(.+?)\\*\\*/g, "<strong>$1</strong>").replace(/\\n/g, "<br>") + "</div></div>");
        }}
        if (state.ai.loading) h.push("<div class=\\"text-indigo-500 font-bold\\">⏳ 분석 중...</div>");
        h.push("</div><div class=\\"p-3 border-t border-[var(--border-main)] fv-sub flex gap-2\\"><input id=\\"ai-chat-input\\" type=\\"text\\" value=\\"" + esc(state.ai.input) + "\\" placeholder=\\"진입 타점, 과열 여부, 손절가 질문...\\" class=\\"flex-1 px-3 py-2 rounded-xl fv-input text-xs\\" /><button type=\\"button\\" data-action=\\"ai-send-btn\\" class=\\"px-4 py-2 rounded-xl bg-indigo-600 text-white text-xs font-bold\\">질문</button></div>");
        root.innerHTML = h.join("\\n");
        var sc = document.getElementById("ai-chat-scroll"); if (sc) sc.scrollTop = sc.scrollHeight;
      }}

      function getMasterAvatarSvg(id, sizeCls) {{
        var cls = sizeCls || "w-11 h-11";
        if (id === "oneil") return "<svg viewBox=\\"0 0 64 64\\" class=\\"" + cls + " rounded-full shrink-0 border-2 border-emerald-500/70 bg-emerald-950/60\\"><circle cx=\\"32\\" cy=\\"32\\" r=\\"31\\" fill=\\"#064E3B\\"/><path d=\\"M14 58c2-11 10-16 18-16s16 5 18 16\\" fill=\\"#1E293B\\"/><path d=\\"M26 42l6 8 6-8\\" fill=\\"#F8FAFC\\"/><path d=\\"M31 44h2l1 12h-4z\\" fill=\\"#10B981\\"/><circle cx=\\"32\\" cy=\\"26\\" r=\\"12\\" fill=\\"#F1C27D\\"/><path d=\\"M20 24c1-9 7-13 12-13 7 0 11 5 12 12-4-3-8-4-12-4s-8 1-12 5z\\" fill=\\"#CBD5E1\\"/><rect x=\\"23\\" y=\\"24\\" width=\\"7\\" height=\\"5\\" rx=\\"2\\" fill=\\"none\\" stroke=\\"#334155\\" stroke-width=\\"1.6\\"/><rect x=\\"34\\" y=\\"24\\" width=\\"7\\" height=\\"5\\" rx=\\"2\\" fill=\\"none\\" stroke=\\"#334155\\" stroke-width=\\"1.6\\"/><line x1=\\"30\\" y1=\\"26\\" x2=\\"34\\" y2=\\"26\\" stroke=\\"#334155\\" stroke-width=\\"1.6\\"/></svg>";
        if (id === "lynch") return "<svg viewBox=\\"0 0 64 64\\" class=\\"" + cls + " rounded-full shrink-0 border-2 border-amber-500/70 bg-amber-950/60\\"><circle cx=\\"32\\" cy=\\"32\\" r=\\"31\\" fill=\\"#451A03\\"/><path d=\\"M14 58c2-11 10-16 18-16s16 5 18 16\\" fill=\\"#334155\\"/><path d=\\"M26 42l6 7 6-7\\" fill=\\"#FEF3C7\\"/><path d=\\"M31 44h2l1 12h-4z\\" fill=\\"#F59E0B\\"/><circle cx=\\"32\\" cy=\\"27\\" r=\\"12\\" fill=\\"#F5CBA7\\"/><path d=\\"M19 25c0-10 6-14 13-14s13 4 13 14c-3-5-8-6-13-6s-10 1-13 6z\\" fill=\\"#F8FAFC\\"/></svg>";
        if (id === "minervini") return "<svg viewBox=\\"0 0 64 64\\" class=\\"" + cls + " rounded-full shrink-0 border-2 border-blue-500/70 bg-blue-950/60\\"><circle cx=\\"32\\" cy=\\"32\\" r=\\"31\\" fill=\\"#172554\\"/><path d=\\"M14 58c2-11 10-16 18-16s16 5 18 16\\" fill=\\"#0F172A\\"/><path d=\\"M27 42l5 8 5-8\\" fill=\\"#E2E8F0\\"/><path d=\\"M31 45h2l1 11h-4z\\" fill=\\"#3B82F6\\"/><circle cx=\\"32\\" cy=\\"26\\" r=\\"12\\" fill=\\"#E0AC69\\"/><path d=\\"M20 24c1-8 6-12 12-12 7 0 11 4 12 12-4-4-8-5-12-5s-8 1-12 5z\\" fill=\\"#1E293B\\"/></svg>";
        if (id === "livermore") return "<svg viewBox=\\"0 0 64 64\\" class=\\"" + cls + " rounded-full shrink-0 border-2 border-rose-500/70 bg-rose-950/60\\"><circle cx=\\"32\\" cy=\\"32\\" r=\\"31\\" fill=\\"#4C0519\\"/><path d=\\"M14 58c2-11 10-16 18-16s16 5 18 16\\" fill=\\"#1E293B\\"/><path d=\\"M26 42l6 8 6-8\\" fill=\\"#F8FAFC\\"/><path d=\\"M29 44l3 3 3-3v5l-3-2-3 2z\\" fill=\\"#F43F5E\\"/><circle cx=\\"32\\" cy=\\"26\\" r=\\"12\\" fill=\\"#F3D2B3\\"/><path d=\\"M20 23c1-8 6-12 12-12 6 0 11 4 12 12-3-4-7-6-12-6s-9 2-12 6z\\" fill=\\"#94A3B8\\"/></svg>";
        if (id === "greenblatt") return "<svg viewBox=\\"0 0 64 64\\" class=\\"" + cls + " rounded-full shrink-0 border-2 border-teal-500/70 bg-teal-950/60\\"><circle cx=\\"32\\" cy=\\"32\\" r=\\"31\\" fill=\\"#115E59\\"/><path d=\\"M14 58c2-11 10-16 18-16s16 5 18 16\\" fill=\\"#1E293B\\"/><path d=\\"M26 42l6 8 6-8\\" fill=\\"#F8FAFC\\"/><path d=\\"M31 44h2l1 12h-4z\\" fill=\\"#14B8A6\\"/><circle cx=\\"32\\" cy=\\"26\\" r=\\"12\\" fill=\\"#F5CBA7\\"/><path d=\\"M21 23c1-7 6-11 11-11 6 0 10 4 11 11-3-3-7-4-11-4s-8 1-11 4z\\" fill=\\"#475569\\"/><circle cx=\\"27\\" cy=\\"26\\" r=\\"3.2\\" fill=\\"none\\" stroke=\\"#1E293B\\" stroke-width=\\"1.5\\"/><circle cx=\\"37\\" cy=\\"26\\" r=\\"3.2\\" fill=\\"none\\" stroke=\\"#1E293B\\" stroke-width=\\"1.5\\"/></svg>";
        return "<svg viewBox=\\"0 0 64 64\\" class=\\"" + cls + " rounded-full shrink-0 border-2 border-purple-500/70 bg-purple-950/60\\"><circle cx=\\"32\\" cy=\\"32\\" r=\\"31\\" fill=\\"#2E1065\\"/><path d=\\"M14 58c2-11 10-16 18-16s16 5 18 16\\" fill=\\"#1E1B4B\\"/><path d=\\"M26 42l6 8 6-8\\" fill=\\"#F8FAFC\\"/><path d=\\"M31 44h2l1 12h-4z\\" fill=\\"#A855F7\\"/><circle cx=\\"32\\" cy=\\"26\\" r=\\"12\\" fill=\\"#F3D2B3\\"/><path d=\\"M20 22c2-7 7-11 12-11 6 0 10 4 12 11-4-3-8-4-12-4s-8 1-12 4z\\" fill=\\"#E2E8F0\\"/></svg>";
      }}

      function buildEvaluations(s) {{
        var st = s.statuses || {{}};
        var slot5Card = state.slot5Master === "greenblatt"
          ? {{
              id: "greenblatt", step: 5, master: "조엘 그린블라트", role: "MAGIC FORMULA · 마법공식 우량주", status: st.greenblatt || "FAIL",
              checks: [
                {{ label: "이익수익률 EY (≥8.0%)", val: fmtPct(s.earningsYield, false), ok: s.earningsYield >= 8.0 }},
                {{ label: "투하자본수익률 ROIC (≥15.0%)", val: fmtPct(s.roic, false), ok: s.roic >= 15.0 }},
                {{ label: "부채비율 (≤80%)", val: fmtPct(s.debtRatio, false), ok: isNum(s.debtRatio) && s.debtRatio <= 80 }},
                {{ label: "영업현금흐름 OCF (>0)", val: !isNum(s.ocfTtm) ? "N/A" : (s.ocfTtm > 0 ? "흑자" : "적자"), ok: s.ocfTtm > 0 }}
              ]
            }}
          : {{
              id: "fisher", step: 5, master: "켄 피셔", role: "PSR · 슈퍼스톡스 가치추세", status: st.fisher || "FAIL",
              checks: [
                {{ label: "주가매출비율 PSR (≤1.5배)", val: s.psr > 0 ? s.psr.toFixed(2) + "배" : "N/A", ok: (s.psr > 0 && s.psr <= 1.5) }},
                {{ label: "200일선 추세 괴리 (≥-10%)", val: fmtPct(s.ma200GapPct, true), ok: s.ma200GapPct >= -10 }},
                {{ label: "부채비율 (≤80%)", val: fmtPct(s.debtRatio, false), ok: isNum(s.debtRatio) && s.debtRatio <= 80 }},
                {{ label: "영업현금흐름 OCF (>0)", val: !isNum(s.ocfTtm) ? "N/A" : (s.ocfTtm > 0 ? "흑자" : "적자"), ok: s.ocfTtm > 0 }}
              ]
            }};
        return [
          {{
            id: "oneil", step: 1, master: "윌리엄 오닐", role: "CAN SLIM · 실적 주도주", status: st.oneil,
            checks: [
              {{ label: "분기/연간 EPS 성장률 (≥25%)", val: fmtPct(s.epsGrowthQ, true), ok: s.epsGrowthQ >= 25 }},
              {{ label: "매출 ≥15% 또는 연간 EPS ≥20%", val: fmtPct(s.revGrowth, true) + " / EPS " + fmtPct(s.epsGrowthY, true), ok: (s.revGrowth >= 15 || s.epsGrowthY >= 20) }},
              {{ label: "자기자본이익률 ROE (≥17%)", val: fmtPct(s.roe, false), ok: s.roe >= 17 }},
              {{ label: "상대강도 RS (≥80)", val: String(Math.round(s.rsRating)), ok: s.rsRating >= 80 }},
              {{ label: "영업현금흐름 OCF (>0)", val: !isNum(s.ocfTtm) ? "N/A" : (s.ocfTtm > 0 ? "흑자" : "적자"), ok: s.ocfTtm > 0 }}
            ]
          }},
          {{
            id: "lynch", step: 2, master: "피터 린치", role: "GARP · 저평가 재무건전", status: st.lynch,
            checks: [
              {{ label: "배당포함 PEGY (≤1.0)", val: isNum(s.pegy) && s.pegy < 50 ? s.pegy.toFixed(2) : "N/A", ok: (s.pegy > 0 && s.pegy <= 1.0) }},
              {{ label: "부채비율 (≤80%)", val: fmtPct(s.debtRatio, false), ok: isNum(s.debtRatio) && s.debtRatio <= 80 }},
              {{ label: "PER (>0)", val: s.per > 0 ? s.per.toFixed(1) + "배" : (s.isLoss ? "적자(N/A)" : "N/A"), ok: s.per > 0 }},
              {{ label: "영업현금흐름 OCF (>0)", val: !isNum(s.ocfTtm) ? "N/A" : (s.ocfTtm > 0 ? "흑자" : "적자"), ok: s.ocfTtm > 0 }}
            ]
          }},
          {{
            id: "minervini", step: 3, master: "마크 미너비니", role: "SEPA · 정배열 & VCP", status: st.minervini,
            checks: [
              {{ label: "트렌드 템플릿 8원칙", val: s.trendScore + " / 8", ok: s.trendScore >= 7 }},
              {{ label: "이평선 정배열 (50>150>200)", val: (s.ma50 > s.ma150 && s.ma150 > s.ma200) ? "정배열" : "미충족", ok: (s.ma50 > s.ma150 && s.ma150 > s.ma200) }},
              {{ label: "200일선 우상향", val: s.ma200Slope > 0 ? "상승" : "하락", ok: s.ma200Slope > 0 }},
              {{ label: "주간 변동성 (≤6.5%)", val: fmtPct(s.volW, false), ok: s.volW <= 6.5 }},
              {{ label: "월간 변동성 (≤9.5%)", val: fmtPct(s.volM, false), ok: s.volM <= 9.5 }}
            ]
          }},
          {{
            id: "livermore", step: 4, master: "제시 리버모어", role: "PIVOT · 피벗 돌파 & 수급", status: st.livermore,
            checks: [
              {{ label: "피벗 저항선 가격", val: fmtPrice(s.pivotPrice, s.market), ok: true }},
              {{ label: "피벗 대비 괴리 (-2~+10%)", val: fmtPct(s.pivotGapPct, true), ok: (s.pivotGapPct >= -2 && s.pivotGapPct <= 10) }},
              {{ label: "거래량 배수 (≥1.5x)", val: s.volRatio.toFixed(2) + "x", ok: s.volRatio >= 1.5 }},
              {{ label: "자동 손절선 (-10%)", val: fmtPrice(s.price * 0.9, s.market), ok: true }}
            ]
          }},
          slot5Card
        ];
      }}

      function renderStatusPill(st) {{ return st === "PASS" ? "<span class=\\"px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-500/20 fv-up border border-emerald-500/40\\">● 통과</span>" : (st === "WARN" ? "<span class=\\"px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-amber-500/20 fv-gold border border-amber-500/40\\">▲ 임박</span>" : "<span class=\\"px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-rose-500/15 fv-down border border-rose-500/35\\">✕ 탈락</span>"); }}
      function renderMiniDot(st, lb) {{ var c = st === "PASS" ? "bg-emerald-500/20 fv-up border-emerald-500/45" : (st === "WARN" ? "bg-amber-500/20 fv-gold border-amber-500/40" : "bg-rose-500/10 fv-down border-rose-500/30"); return "<span class=\\"inline-flex items-center justify-center w-5 h-5 rounded-md text-[10px] font-extrabold border " + c + "\\">" + lb + "</span>"; }}
      function getIndexScoped(stocks) {{ return state.selectedIndex === "ALL" ? stocks : stocks.filter(function (s) {{ return Array.isArray(s.indices) && s.indices.indexOf(state.selectedIndex) !== -1; }}); }}
      function countComboMatches(stocks, keys) {{ return getIndexScoped(stocks).filter(function (s) {{ return keys.every(function (k) {{ var st = s.statuses ? s.statuses[k] : ""; return st === "PASS" || (state.includeWarn && st === "WARN"); }}); }}).length; }}

      function getFilteredStocks(stocks) {{
        var allK = getActiveMasterKeys();
        var list = getIndexScoped(stocks).filter(function (s) {{
          if (state.shortTrendMode) return isShortTermTrendMomentum(s);
          if (state.filterMode === "PIPELINE") return Number(state.stageFilter || 0) > 0 ? getDynamicPipelineStage(s) >= Number(state.stageFilter) : true;
          if (state.minCrowns > 0) return getDynamicPassCount(s) >= state.minCrowns;
          var sel = allK.filter(function (k) {{ return Boolean(state.comboSelected[k]); }});
          if (!sel.length) return true;
          return state.comboLogic === "OR" ? sel.some(function (k) {{ var st = s.statuses[k]; return st === "PASS" || (state.includeWarn && st === "WARN"); }}) : sel.every(function (k) {{ var st = s.statuses[k]; return st === "PASS" || (state.includeWarn && st === "WARN"); }});
        }});
        var dir = state.sortDir === "asc" ? 1 : -1, key = state.sortKey || "passCount";
        list.sort(function (a, b) {{
          if (key === "name") return String(a.name || "").localeCompare(String(b.name || "")) * dir;
          var va = key === "passCount" ? getDynamicPassCount(a) : (isNum(a[key]) ? a[key] : (dir === 1 ? 1e15 : -1e15));
          var vb = key === "passCount" ? getDynamicPassCount(b) : (isNum(b[key]) ? b[key] : (dir === 1 ? 1e15 : -1e15));
          return va !== vb ? (va - vb) * dir : (getDynamicPassCount(b) - getDynamicPassCount(a));
        }});
        return list;
      }}

      var chartInstance = null;
      function calcSmaLine(bars, period) {{ var out = [], sum = 0; for (var i = 0; i < bars.length; i++) {{ sum += bars[i].close; if (i >= period) sum -= bars[i - period].close; if (i >= period - 1) out.push({{ time: bars[i].date, value: sum / period }}); }} return out; }}
      function mountLightweightChart(stock) {{
        var box = document.getElementById("lw_chart_box"); if (!box || !stock || !window.LightweightCharts) return;
        if (chartInstance) {{ try {{ chartInstance.remove(); }} catch (e) {{}} chartInstance = null; }}
        var bars = (stock.bars && stock.bars.length > 0) ? stock.bars : [];
        if (!bars.length) {{ box.innerHTML = "<button type=\\"button\\" data-action=\\"force-rescan\\" class=\\"px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-bold\\">🔄 재스캔으로 차트 채우기</button>"; return; }}
        box.textContent = "";
        var isKR = stock.market === "KR", isOnyx = state.theme === "onyx";
        var chart = window.LightweightCharts.createChart(box, {{
          autoSize: true,
          layout: {{ background: {{ type: "solid", color: isOnyx ? "#07090D" : "#FFFFFF" }}, textColor: isOnyx ? "#94A3B8" : "#374151", fontSize: 11 }},
          grid: {{ vertLines: {{ color: isOnyx ? "rgba(42,50,65,0.55)" : "rgba(220,216,204,0.65)" }}, horzLines: {{ color: isOnyx ? "rgba(42,50,65,0.55)" : "rgba(220,216,204,0.65)" }} }},
          rightPriceScale: {{ borderColor: isOnyx ? "#2A3241" : "#DCD8CC" }},
          timeScale: {{ borderColor: isOnyx ? "#2A3241" : "#DCD8CC" }},
          localization: {{
            locale: isKR ? "ko-KR" : "en-US",
            priceFormatter: function (p) {{ return isKR ? Math.round(p).toLocaleString("ko-KR") : "$" + p.toLocaleString("en-US", {{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}); }}
          }}
        }});
        chartInstance = chart;
        var candle = chart.addCandlestickSeries({{
          upColor: isKR ? "#DC2626" : "#059669", downColor: isKR ? "#2563EB" : "#DC2626",
          borderUpColor: isKR ? "#DC2626" : "#059669", borderDownColor: isKR ? "#2563EB" : "#DC2626",
          wickUpColor: isKR ? "#DC2626" : "#059669", wickDownColor: isKR ? "#2563EB" : "#DC2626"
        }});
        candle.priceScale().applyOptions({{ scaleMargins: {{ top: 0.08, bottom: 0.22 }} }});
        candle.setData(bars.map(function (b) {{ return {{ time: b.date, open: b.open, high: b.high, low: b.low, close: b.close }}; }}));
        var vol = chart.addHistogramSeries({{ priceFormat: {{ type: "volume" }}, priceScaleId: "vol", lastValueVisible: false, priceLineVisible: false }});
        chart.priceScale("vol").applyOptions({{ scaleMargins: {{ top: 0.82, bottom: 0 }} }});
        vol.setData(bars.map(function (b) {{ return {{ time: b.date, value: b.volume, color: b.close >= b.open ? "rgba(220,38,38,0.35)" : "rgba(37,99,235,0.35)" }}; }}));
        [[50, "ma50", "#D97706"], [150, "ma150", "#7C3AED"], [200, "ma200", "#059669"]].forEach(function (md) {{
          var pre = bars.filter(function (b) {{ return isNum(b[md[1]]); }}).map(function (b) {{ return {{ time: b.date, value: b[md[1]] }}; }});
          var data = pre.length > 0 ? pre : calcSmaLine(bars, md[0]);
          chart.addLineSeries({{ color: md[2], lineWidth: 1.8, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }}).setData(data);
        }});
        chart.timeScale().setVisibleLogicalRange({{ from: Math.max(0, bars.length - 180), to: bars.length + 3 }});
      }}

      function renderDetailView(stock) {{
        var evals = buildEvaluations(stock), passNow = getDynamicPassCount(stock), tvSym = (stock.market === "KR" ? "KRX:" : (stock.exchange + ":")) + stock.ticker;
        var h = ["<div class=\\"space-y-4\\"><div class=\\"flex flex-wrap items-center justify-between gap-3 fv-card rounded-2xl p-4 sm:p-5\\"><div class=\\"space-y-1\\"><div class=\\"flex flex-wrap items-center gap-2\\"><button type=\\"button\\" data-action=\\"back-to-list\\" class=\\"px-3 py-1 rounded-lg text-xs font-bold fv-sub\\">← 목록으로</button><span class=\\"px-2 py-0.5 rounded-md text-[11px] font-bold bg-blue-500/15 fv-blue\\">" + esc(stock.market) + " · " + esc(stock.ticker) + "</span><span class=\\"px-2 py-0.5 rounded-md text-[11px] font-bold bg-emerald-500/15 fv-up\\">" + passNow + "/5 관왕</span><button type=\\"button\\" data-action=\\"switch-slot5\\" class=\\"px-2.5 py-0.5 rounded-md text-[11px] font-bold bg-purple-500/15 fv-purple\\">⇄ 5번 대가 전환</button></div><h2 class=\\"text-xl sm:text-2xl font-extrabold\\">" + esc(stock.name) + "</h2></div><div class=\\"flex items-center gap-3\\"><div class=\\"text-right tabular-nums\\"><div class=\\"text-2xl font-extrabold\\">" + fmtPrice(stock.price, stock.market) + "</div><div class=\\"text-xs font-bold " + (isNum(stock.changePct) && stock.changePct >= 0 ? "fv-up" : "fv-down") + "\\">" + fmtPct(stock.changePct, true) + "</div></div><button type=\\"button\\" data-action=\\"ask-ai-about-stock\\" class=\\"px-3.5 py-2.5 rounded-xl text-xs font-extrabold bg-indigo-600 text-white\\">✨ AI 분석 질문</button><button type=\\"button\\" data-action=\\"open-stock-backtest\\" data-ticker=\\"" + esc(stock.ticker) + "\\" data-name=\\"" + esc(stock.name) + "\\" data-market=\\"" + esc(stock.market) + "\\" class=\\"px-3.5 py-2.5 rounded-xl text-xs font-bold bg-amber-500/15 fv-gold\\">📊 백테스트</button></div></div>"];
        h.push("<div class=\\"grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-9 gap-2 text-xs tabular-nums\\">" + buildMetricCardsHtml(stock) + "</div>");
        h.push("<section class=\\"fv-card rounded-2xl overflow-hidden\\"><div class=\\"px-4 py-3 border-b border-[var(--border-main)] flex justify-between text-xs\\"><span class=\\"font-extrabold\\">📈 일봉 차트 (" + esc(tvSym) + ")</span><a href=\\"https://kr.tradingview.com/chart/?symbol=" + encodeURIComponent(tvSym) + "\\" target=\\"_blank\\" class=\\"fv-blue font-bold\\">TradingView ↗</a></div><div class=\\"w-full h-[380px] relative\\"><div class=\\"absolute top-2 left-3 z-10 flex gap-3 text-[11px] font-bold pointer-events-none\\"><span class=\\"fv-gold\\">━ 50일선</span><span class=\\"fv-purple\\">━ 150일선</span><span class=\\"fv-up\\">━ 200일선</span></div><div id=\\"lw_chart_box\\" class=\\"w-full h-full flex items-center justify-center text-xs fv-text-muted\\">일봉 차트 불러오는 중…</div></div></section>");
        h.push("<div class=\\"grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4\\">");
        for (var i = 0; i < evals.length; i++) {{
          var ev = evals[i];
          h.push("<article class=\\"fv-card border-l-4 " + (ev.status === "PASS" ? "border-l-emerald-500" : (ev.status === "WARN" ? "border-l-amber-500" : "border-l-rose-500")) + " rounded-2xl p-5 space-y-3\\"><div class=\\"flex items-start justify-between gap-2\\"><div class=\\"flex items-center gap-3\\">" + getMasterAvatarSvg(ev.id, "w-11 h-11") + "<div><span class=\\"text-[11px] font-bold fv-blue\\">" + ev.step + "단계 · " + esc(ev.role) + "</span><h3 class=\\"text-base font-extrabold fv-text-main mt-0.5\\">" + esc(ev.master) + "</h3></div></div>" + renderStatusPill(ev.status) + "</div><div class=\\"space-y-2 pt-1\\">");
          for (var j = 0; j < ev.checks.length; j++) {{
            var ck = ev.checks[j];
            h.push("<div class=\\"flex items-center justify-between text-xs fv-sub px-3 py-2 rounded-lg\\"><span class=\\"fv-text-sub\\">" + esc(ck.label) + "</span><span class=\\"tabular-nums font-bold fv-text-main flex items-center gap-2\\">" + esc(ck.val) + " " + (ck.ok === true ? "<span class=\\"fv-up font-bold\\">✓</span>" : "<span class=\\"fv-down font-bold\\">✕</span>") + "</span></div>");
          }}
          h.push("</div></article>");
        }}
        h.push("</div></div>");
        return h.join("\\n");
      }}

      function getMasterBtSpecs() {{
        return [
          {{ id: "oneil", name: "윌리엄 오닐", tag: "CAN SLIM" }}, {{ id: "lynch", name: "피터 린치", tag: "GARP" }},
          {{ id: "minervini", name: "마크 미너비니", tag: "SEPA" }}, {{ id: "livermore", name: "제시 리버모어", tag: "PIVOT" }},
          state.slot5Master === "greenblatt" ? {{ id: "greenblatt", name: "조엘 그린블라트", tag: "마법공식" }} : {{ id: "fisher", name: "켄 피셔", tag: "PSR" }}
        ];
      }}
      function calcSmaAt(bars, idx, period) {{ if (idx < period - 1) return null; var s = 0; for (var i = idx - period + 1; i <= idx; i++) s += bars[i].close; return s / period; }}
      function simulateMasterOnBars(masterId, stockInfo, bars) {{
        var trades = []; if (!Array.isArray(bars) || bars.length < 30) return trades;
        var pos = null;
        for (var i = Math.min(50, Math.floor(bars.length / 3)); i < bars.length; i++) {{
          var b = bars[i], sma50 = b.ma50 || calcSmaAt(bars, i, 50), sma200 = b.ma200 || calcSmaAt(bars, i, 200);
          if (!pos) {{
            if (sma50 && b.close > sma50 && (!sma200 || b.close > sma200)) pos = {{ entryDate: b.date, avgPrice: b.close }};
            continue;
          }}
          var ret = (b.close - pos.avgPrice) / pos.avgPrice;
          var exit = (masterId === "oneil" && (ret <= -0.08 || ret >= 0.25)) || (masterId === "minervini" && (ret <= -0.07 || ret >= 0.20)) || (masterId === "livermore" && ret <= -0.10) || (sma50 && b.close < sma50 * 0.96);
          if (exit) {{ trades.push({{ name: stockInfo.name, entryDate: pos.entryDate, exitDate: b.date, retPct: ret * 100 }}); pos = null; }}
        }}
        if (pos) {{ var lb = bars[bars.length - 1]; trades.push({{ name: stockInfo.name, entryDate: pos.entryDate, exitDate: lb.date, retPct: (lb.close / pos.avgPrice - 1) * 100 }}); }}
        return trades;
      }}
      function executeBacktest() {{
        var bt = state.backtest, specs = getMasterBtSpecs(), all = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
        bt.error = ""; bt.result = null;
        var targets = bt.mode === "SINGLE" ? all.filter(function (x) {{ return x.ticker.toUpperCase() === String(bt.ticker || "").toUpperCase() || x.name === bt.ticker; }}) : getFilteredStocks(state.stocksByMarket[bt.market] || []).slice(0, 20);
        if (!targets.length) {{ bt.error = "조건에 맞는 스캔 종목이 없습니다."; renderBacktestModal(); return; }}
        var masters = {{}};
        specs.forEach(function (sp) {{
          var trs = []; targets.forEach(function (t) {{ trs = trs.concat(simulateMasterOnBars(sp.id, t, t.bars || [])); }});
          var wins = trs.filter(function (x) {{ return x.retPct > 0; }}).length;
          var avg = trs.length ? trs.reduce(function (a, b) {{ return a + b.retPct; }}, 0) / trs.length : 0;
          masters[sp.id] = {{ count: trs.length, winRate: trs.length ? (wins / trs.length) * 100 : 0, avgRet: avg, trades: trs.slice(0, 25) }};
        }});
        bt.result = {{ targetsCount: targets.length, masters: masters }}; renderBacktestModal();
      }}
      function renderBacktestModal() {{
        var root = document.getElementById("backtest-modal-root"); if (!root) return;
        var bt = state.backtest; if (!bt.open) {{ root.classList.add("hidden"); root.style.display = "none"; return; }}
        root.classList.remove("hidden"); root.style.display = "flex";
        var specs = getMasterBtSpecs();
        var h = ["<div class=\\"w-full max-w-5xl fv-card rounded-2xl p-5 space-y-4\\"><div class=\\"flex justify-between items-center\\"><h2 class=\\"font-extrabold text-base\\">🏆 5대 투자 대가 전략 비교 백테스터</h2><button type=\\"button\\" data-action=\\"close-backtest\\" class=\\"px-3 py-1 rounded-lg fv-sub text-xs font-bold\\">✕ 닫기</button></div>"];
        if (bt.error) h.push("<div class=\\"p-3 rounded-xl bg-rose-500/10 fv-down text-xs\\">" + esc(bt.error) + "</div>");
        else if (bt.result) {{
          h.push("<div class=\\"grid grid-cols-1 sm:grid-cols-5 gap-2.5\\">");
          specs.forEach(function (sp) {{
            var m = bt.result.masters[sp.id];
            h.push("<div class=\\"fv-sub rounded-xl p-3 space-y-1.5 text-center\\"><div class=\\"flex justify-center\\">" + getMasterAvatarSvg(sp.id, "w-9 h-9") + "</div><div class=\\"font-bold text-xs\\">" + sp.name + "</div><div class=\\"text-lg font-extrabold " + (m.avgRet >= 0 ? "fv-up" : "fv-down") + "\\">" + fmtPct(m.avgRet, true) + "</div><div class=\\"text-[10px] fv-text-muted\\">승률 " + m.winRate.toFixed(1) + "% · " + m.count + "건</div></div>");
          }});
          h.push("</div>");
        }}
        h.push("</div>"); root.innerHTML = h.join("\\n");
      }}

      function renderMain() {{
        var root = document.getElementById("main-root"); if (!root) return;
        if (state.selectedStock) {{ root.innerHTML = renderDetailView(state.selectedStock); mountLightweightChart(state.selectedStock); return; }}

        var scanSt = window.__MS_DATA__.SCAN_STATUS || {{ running: false, krDone: 0, krTotal: 0, usDone: 0, usTotal: 0 }};
        var krDirCnt = scanSt.krTotal || 2373, usDirCnt = scanSt.usTotal || 508;
        var mStocks = state.stocksByMarket[state.market] || [], meta = state.metaByMarket[state.market], indexScoped = getIndexScoped(mStocks), filtered = getFilteredStocks(mStocks);
        var h = [];
        if (window.__MS_DATA__.LOOKUP_WARN) h.push("<div class=\\"p-3.5 rounded-xl bg-amber-500/15 border border-amber-500/40 text-xs font-bold fv-gold\\">⚠ " + esc(window.__MS_DATA__.LOOKUP_WARN) + "</div>");
        if (state.showGuide) h.push("<section class=\\"fv-card border-emerald-500/40 rounded-2xl p-4 sm:p-5 space-y-3\\"><div class=\\"flex items-center justify-between gap-2\\"><h2 class=\\"text-sm sm:text-base font-extrabold fv-text-main\\">⚙ 5대 투자 대가 엄격 검증 기준</h2><button type=\\"button\\" onclick=\\"document.getElementById('toggle-guide-btn').click()\\" class=\\"px-2.5 py-1 rounded-lg text-xs font-bold fv-sub fv-text-sub\\">✕ 닫기</button></div><div class=\\"grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 text-xs\\"><div class=\\"fv-sub rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold fv-up\\">1. 윌리엄 오닐 (CAN SLIM)</div><div class=\\"fv-text-sub\\">EPS ≥ 25% · 매출 ≥ 15% · ROE ≥ 17% · RS ≥ 80 · OCF 흑자</div></div><div class=\\"fv-sub rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold fv-gold\\">2. 피터 린치 (GARP)</div><div class=\\"fv-text-sub\\">PER &gt; 0 · 배당포함 PEGY ≤ 1.0 · 부채비율 ≤ 80% · OCF 흑자</div></div><div class=\\"fv-sub rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold fv-blue\\">3. 마크 미너비니 (SEPA)</div><div class=\\"fv-text-sub\\">트렌드 8원칙 정배열 · 주간변동성 ≤ 6.5% · 월간 ≤ 9.5%</div></div><div class=\\"fv-sub rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold fv-down\\">4. 제시 리버모어 (PIVOT)</div><div class=\\"fv-text-sub\\">피벗 저항선 -2% ~ +10% 돌파 · 거래량 배수 ≥ 1.5x</div></div><div class=\\"fv-sub rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold fv-purple\\">5. " + (state.slot5Master === "greenblatt" ? "조엘 그린블라트 (마법공식)" : "켄 피셔 (PSR)") + "</div><div class=\\"fv-text-sub\\">" + (state.slot5Master === "greenblatt" ? "EY ≥ 8% · ROIC ≥ 15% · 부채 ≤ 80% · OCF 흑자" : "PSR ≤ 1.5배 · 200일선 ≥ -10% · 부채 ≤ 80% · OCF 흑자") + "</div></div></div></section>");
        if (scanSt.running) h.push("<div class=\\"px-4 py-2.5 rounded-xl bg-blue-500/10 border border-blue-500/35 text-xs flex flex-wrap items-center justify-between gap-2\\"><span class=\\"fv-blue font-bold\\">🔄 전종목 실시간 풀스캔 진행 중: 국내 " + scanSt.krDone.toLocaleString() + " / " + krDirCnt.toLocaleString() + "개 · 미국 " + scanSt.usDone.toLocaleString() + " / " + usDirCnt.toLocaleString() + "개 완료</span><button type=\\"button\\" data-action=\\"sync-scan\\" class=\\"px-2.5 py-1 rounded-lg bg-blue-600 text-white font-bold\\">방금 스캔된 종목 즉시 반영 ↻</button></div>");

        h.push("<section class=\\"flex flex-wrap items-center justify-between gap-3\\"><div class=\\"inline-flex p-1 rounded-2xl fv-card\\"><button type=\\"button\\" data-action=\\"set-market\\" data-market=\\"KR\\" class=\\"px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold transition-colors " + (state.market === "KR" ? "bg-blue-600 text-white shadow" : "fv-text-muted") + "\\">KR 국내 전종목 (" + state.stocksByMarket.KR.length.toLocaleString() + " / " + krDirCnt.toLocaleString() + ")</button><button type=\\"button\\" data-action=\\"set-market\\" data-market=\\"US\\" class=\\"px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold transition-colors " + (state.market === "US" ? "bg-emerald-600 text-white shadow" : "fv-text-muted") + "\\">US 미국 전종목 (" + state.stocksByMarket.US.length.toLocaleString() + " / " + usDirCnt.toLocaleString() + ")</button></div><div class=\\"flex items-center gap-1.5\\">");
        (state.market === "KR" ? [{{ k: "ALL", l: "전체" }}, {{ k: "KOSPI", l: "코스피" }}, {{ k: "KOSDAQ", l: "코스닥" }}] : [{{ k: "ALL", l: "전체" }}, {{ k: "NASDAQ", l: "나스닥" }}, {{ k: "SP500", l: "S&P 500" }}]).forEach(function (io) {{
          h.push("<button type=\\"button\\" data-action=\\"set-index\\" data-index=\\"" + io.k + "\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold transition-colors " + (state.selectedIndex === io.k ? "bg-slate-900 text-white shadow-sm" : "fv-card fv-text-sub") + "\\">" + io.l + "</button>");
        }});
        h.push("</div></section>");

        var topPicks = indexScoped.filter(function(x) {{ return getDynamicPassCount(x) >= 3; }}).slice(0, 7);
        if (topPicks.length > 0) {{
          h.push("<section class=\\"fv-card rounded-2xl px-4 py-2.5 flex flex-wrap items-center justify-between gap-2\\"><div class=\\"flex flex-wrap items-center gap-2\\"><span class=\\"text-xs font-extrabold fv-text-main\\">🔥 전종목 스캔 3·4·5관왕 포착:</span>");
          topPicks.forEach(function(tp) {{ h.push("<button type=\\"button\\" data-action=\\"select-stock\\" data-id=\\"" + esc(tp.id) + "\\" class=\\"px-2.5 py-1 rounded-lg text-xs font-bold bg-emerald-500/15 border border-emerald-500/35 fv-up\\">" + esc(tp.name) + " (" + getDynamicPassCount(tp) + "/5)</button>"); }});
          h.push("</div><div class=\\"text-[11px] fv-text-muted\\">" + esc((meta && meta.source) || "") + " · " + esc((meta && meta.updatedAt) || "") + "</div></section>");
        }}

        var s5Key = state.slot5Master;
        var cOneil = countComboMatches(mStocks, ["oneil"]), cLynch = countComboMatches(mStocks, ["lynch"]), cMin = countComboMatches(mStocks, ["minervini"]), cLiv = countComboMatches(mStocks, ["livermore"]), cSlot5 = countComboMatches(mStocks, [s5Key]);
        var cCrown2 = indexScoped.filter(function (s) {{ return getDynamicPassCount(s) >= 2; }}).length, cCrown3 = indexScoped.filter(function (s) {{ return getDynamicPassCount(s) >= 3; }}).length, cCrown4 = indexScoped.filter(function (s) {{ return getDynamicPassCount(s) >= 4; }}).length, cCrown5 = indexScoped.filter(function (s) {{ return getDynamicPassCount(s) >= 5; }}).length, cShortTrend = indexScoped.filter(isShortTermTrendMomentum).length;

        h.push("<section class=\\"fv-card rounded-2xl p-4 space-y-3.5\\"><div class=\\"flex flex-wrap items-center justify-between gap-2\\"><div class=\\"flex flex-wrap items-center gap-2\\"><div class=\\"inline-flex p-1 rounded-xl fv-sub\\"><button type=\\"button\\" data-action=\\"set-filter-mode\\" data-mode=\\"COMBO\\" class=\\"px-3 py-1.5 rounded-lg text-xs font-bold " + (state.filterMode === "COMBO" ? "bg-emerald-600 text-white shadow-sm" : "fv-text-muted") + "\\">자유 조합 (멀티 선택)</button><button type=\\"button\\" data-action=\\"set-filter-mode\\" data-mode=\\"PIPELINE\\" class=\\"px-3 py-1.5 rounded-lg text-xs font-bold " + (state.filterMode === "PIPELINE" ? "bg-blue-600 text-white shadow-sm" : "fv-text-muted") + "\\">순차 파이프라인 (1→5단계)</button></div>");
        if (state.filterMode === "COMBO") h.push("<div class=\\"inline-flex p-1 rounded-xl fv-sub\\"><button type=\\"button\\" data-action=\\"set-combo-logic\\" data-logic=\\"AND\\" class=\\"px-2.5 py-1 rounded-lg text-[11px] font-bold " + (state.comboLogic === "AND" ? "bg-blue-600 text-white" : "fv-text-muted") + "\\">AND 모두충족</button><button type=\\"button\\" data-action=\\"set-combo-logic\\" data-logic=\\"OR\\" class=\\"px-2.5 py-1 rounded-lg text-[11px] font-bold " + (state.comboLogic === "OR" ? "bg-amber-500 text-white" : "fv-text-muted") + "\\">OR 하나이상</button></div>");
        h.push("<button type=\\"button\\" data-action=\\"toggle-warn-btn\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold border " + (state.includeWarn ? "bg-amber-500/20 fv-gold border-amber-500/45" : "fv-sub fv-text-sub") + "\\">▲ 임박포함</button><button type=\\"button\\" data-action=\\"reset-universe\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold fv-sub fv-text-main\\">전체 보기</button></div><button type=\\"button\\" data-action=\\"force-rescan\\" class=\\"px-2.5 py-1 rounded-lg bg-rose-500/10 hover:bg-rose-500/20 fv-down border border-rose-500/30 font-semibold text-[11px]\\">🔄 전종목 처음부터 재스캔</button></div>");

        var slot5CardDef = s5Key === "greenblatt"
          ? {{ k: "greenblatt", step: "5단계·마법공식", name: "조엘 그린블라트", sub: "자본효율성(ROIC)과 이익수익률이 높은 우량주", rule: "EY≥8% · ROIC≥15% · 부채≤80%", cnt: cSlot5, pipeStage: "5", ring: "ring-2 ring-teal-500 border-teal-500 bg-teal-500/10", badge: "fv-purple", switchLabel: "⇄피셔" }}
          : {{ k: "fisher", step: "5단계·PSR", name: "켄 피셔", sub: "매출 대비 저평가 슈퍼스톡 가치추세주", rule: "PSR≤1.5배 · 200일선≥-10% · OCF 흑자", cnt: cSlot5, pipeStage: "5", ring: "ring-2 ring-purple-500 border-purple-500 bg-purple-500/10", badge: "fv-purple", switchLabel: "⇄그린블라트" }};
        var cards = [
          {{ k: "oneil", step: "1단계 · CAN SLIM", name: "윌리엄 오닐", sub: "실적이 폭발하는 시장 최강 주도주", rule: "EPS≥25% · 매출≥15% · ROE≥17% · RS≥80", cnt: cOneil, pipeStage: "1", ring: "ring-2 ring-emerald-500 border-emerald-500 bg-emerald-500/10", badge: "fv-up" }},
          {{ k: "lynch", step: "2단계 · GARP", name: "피터 린치", sub: "망하지 않고 성장 대비 싼 알짜 기업", rule: "PEGY≤1.0 · 부채비율≤80%", cnt: cLynch, pipeStage: "2", ring: "ring-2 ring-amber-500 border-amber-500 bg-amber-500/10", badge: "fv-gold" }},
          {{ k: "minervini", step: "3단계 · SEPA", name: "마크 미너비니", sub: "매집 완료 2단계 상승 초입주", rule: "50>150>200 정배열 · VCP 수렴", cnt: cMin, pipeStage: "3", ring: "ring-2 ring-blue-500 border-blue-500 bg-blue-500/10", badge: "fv-blue" }},
          {{ k: "livermore", step: "4단계 · PIVOT", name: "제시 리버모어", sub: "피벗 저항선 거래량 돌파주", rule: "피벗 -2~+10% · 거래량≥1.5x", cnt: cLiv, pipeStage: "4", ring: "ring-2 ring-rose-500 border-rose-500 bg-rose-500/10", badge: "fv-down" }},
          slot5CardDef
        ];
        var isUniActive = state.filterMode === "COMBO" ? (!state.shortTrendMode && !state.comboSelected.oneil && !state.comboSelected.lynch && !state.comboSelected.minervini && !state.comboSelected.livermore && !state.comboSelected[s5Key] && state.minCrowns === 0) : state.stageFilter === "ALL";
        h.push("<div class=\\"grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5\\"><button type=\\"button\\" data-action=\\"reset-universe\\" class=\\"text-left rounded-xl p-3.5 transition-all flex flex-col justify-between " + (isUniActive ? "fv-card ring-2 ring-emerald-500 border-emerald-500" : "fv-sub hover:opacity-90") + "\\"><div><span class=\\"text-[10px] font-bold px-1.5 py-0.5 rounded bg-emerald-500/15 fv-up\\">전종목 UNIVERSE</span><div class=\\"text-sm font-extrabold fv-text-main mt-2\\">" + (state.market === "KR" ? "코스피·코스닥 전종목" : "미국 상장 전종목") + "</div><div class=\\"text-[11px] fv-text-muted mt-0.5\\">전체 대상 실시간 스캔 완료분</div></div><div class=\\"mt-3 pt-2 border-t border-[var(--border-main)] flex items-baseline justify-between tabular-nums\\"><span class=\\"text-[11px] fv-text-muted\\">스캔 완료 종목</span><span class=\\"text-xl font-extrabold fv-text-main\\">" + mStocks.length.toLocaleString() + "<span class=\\"text-xs font-normal fv-text-muted ml-0.5\\">개</span></span></div></button>");
        cards.forEach(function (c) {{
          var isCardActive = state.filterMode === "COMBO" ? state.comboSelected[c.k] : state.stageFilter === c.pipeStage;
          var displayCnt = state.filterMode === "COMBO" ? c.cnt : indexScoped.filter(function (s) {{ return getDynamicPipelineStage(s) >= Number(c.pipeStage); }}).length;
          var actionAttr = state.filterMode === "COMBO" ? ("data-action=\\"toggle-combo\\" data-key=\\"" + c.k + "\\"") : ("data-action=\\"set-stage\\" data-stage=\\"" + c.pipeStage + "\\"");
          h.push("<div " + actionAttr + " role=\\"button\\" tabindex=\\"0\\" class=\\"cursor-pointer text-left rounded-xl p-3.5 transition-all flex flex-col justify-between " + (isCardActive ? ("fv-card " + c.ring) : "fv-sub hover:opacity-90") + "\\"><div><div class=\\"flex items-center gap-2\\">" + getMasterAvatarSvg(c.k, "w-9 h-9") + "<div class=\\"min-w-0 flex-1\\"><div class=\\"flex items-center justify-between gap-1 flex-nowrap\\"><span class=\\"text-[10px] font-bold whitespace-nowrap truncate " + c.badge + "\\">" + c.step + "</span>" + (c.switchLabel ? ("<button type=\\"button\\" data-action=\\"switch-slot5\\" class=\\"px-1.5 py-0.5 rounded bg-purple-500/20 hover:bg-purple-500/30 fv-purple text-[9px] font-extrabold whitespace-nowrap shrink-0\\">" + c.switchLabel + "</button>") : ("<span class=\\"text-[10px] font-bold shrink-0 " + (isCardActive ? "fv-up" : "fv-text-muted") + "\\">" + (isCardActive ? "✓" : "□") + "</span>")) + "</div><div class=\\"text-sm font-extrabold fv-text-main truncate mt-0.5\\">" + c.name + "</div></div></div><div class=\\"text-[11px] fv-text-sub mt-2 leading-snug\\">" + c.sub + "</div><div class=\\"text-[10px] fv-text-muted mt-1\\">" + c.rule + "</div></div><div class=\\"mt-2.5 pt-2 border-t border-[var(--border-main)] flex items-baseline justify-between tabular-nums\\"><span class=\\"text-[11px] fv-text-muted\\">" + (state.filterMode === "COMBO" ? "단독 통과" : "누적 통과") + "</span><span class=\\"text-lg font-extrabold fv-text-main\\">" + displayCnt.toLocaleString() + "<span class=\\"text-xs font-normal fv-text-muted ml-0.5\\">개</span></span></div></div>");
        }});
        h.push("</div>");

        if (state.filterMode === "COMBO") {{
          var s5Short = s5Key === "greenblatt" ? "그린블라트" : "피셔";
          h.push("<div class=\\"flex flex-wrap items-center gap-1.5 pt-1 text-[11px]\\"><span class=\\"fv-text-muted font-bold mr-1\\">원클릭 프리셋:</span><button type=\\"button\\" data-action=\\"apply-short-trend\\" class=\\"px-2.5 py-1 rounded-lg font-extrabold border transition-all " + (state.shortTrendMode ? "bg-rose-600 text-white border-rose-500 shadow-sm" : "bg-rose-500/15 fv-down border-rose-500/40 hover:bg-rose-500/25") + "\\">🚀 단기추세추종 (" + cShortTrend + ")</button><button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"\\" data-min=\\"5\\" class=\\"px-2.5 py-1 rounded-lg fv-sub border-purple-500/40 fv-purple font-bold\\">👑 5관왕 (" + cCrown5 + ")</button><button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"\\" data-min=\\"4\\" class=\\"px-2.5 py-1 rounded-lg fv-sub border-emerald-500/35 fv-up font-bold\\">🏆 4관왕↑ (" + cCrown4 + ")</button><button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"\\" data-min=\\"3\\" class=\\"px-2.5 py-1 rounded-lg fv-sub fv-text-main font-bold\\">🔥 3관왕↑ (" + cCrown3 + ")</button><button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"\\" data-min=\\"2\\" class=\\"px-2.5 py-1 rounded-lg fv-sub fv-text-main font-bold\\">✨ 2관왕↑ (" + cCrown2 + ")</button><button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"lynch," + s5Key + "\\" data-min=\\"0\\" class=\\"px-2.5 py-1 rounded-lg fv-sub border-purple-500/30 fv-purple\\">🟣 린치+" + s5Short + " (" + countComboMatches(mStocks, ["lynch", s5Key]) + ")</button><button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"oneil," + s5Key + "\\" data-min=\\"0\\" class=\\"px-2.5 py-1 rounded-lg fv-sub fv-text-sub\\">⚡ 오닐+" + s5Short + " (" + countComboMatches(mStocks, ["oneil", s5Key]) + ")</button><button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"oneil,livermore\\" data-min=\\"0\\" class=\\"px-2.5 py-1 rounded-lg fv-sub fv-text-sub\\">🔥 오닐+리버모어 (" + countComboMatches(mStocks, ["oneil", "livermore"]) + ")</button><button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"oneil,lynch\\" data-min=\\"0\\" class=\\"px-2.5 py-1 rounded-lg fv-sub fv-text-sub\\">💎 오닐+린치 (" + countComboMatches(mStocks, ["oneil", "lynch"]) + ")</button></div>");
        }}
        h.push("</section>");

        var col5Header = s5Key === "greenblatt" ? "EY/ROIC" : "PSR", dot5Label = s5Key === "greenblatt" ? "그" : "피";
        h.push("<section class=\\"fv-card rounded-2xl overflow-visible\\"><div class=\\"px-4 py-3 border-b border-[var(--border-main)] flex flex-wrap items-center justify-between gap-2 text-xs\\"><div class=\\"font-bold fv-text-main\\">조건 추출 결과 <span class=\\"fv-up tabular-nums\\">" + filtered.length.toLocaleString() + "</span>개 보통주</div><div class=\\"fv-text-muted\\">종목 클릭 시 투자지표와 일봉 차트가 즉시 표출됩니다</div></div><table class=\\"w-full text-left border-collapse text-xs\\"><thead><tr><th class=\\"fv-sticky-th px-4 py-3 fv-text-muted font-bold cursor-pointer\\" data-action=\\"sort\\" data-key=\\"name\\">종목</th><th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"price\\">현재가</th><th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-center cursor-pointer\\" data-action=\\"sort\\" data-key=\\"passCount\\">5대 대가 (오·린·미·리·" + dot5Label + ")</th><th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"rsRating\\">RS</th><th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"per\\">PER</th><th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"pegy\\">PEGY</th><th class=\\"fv-sticky-th px-3 py-3 font-extrabold text-center fv-purple cursor-pointer\\" data-action=\\"sort\\" data-key=\\"" + (s5Key === "greenblatt" ? "roic" : "psr") + "\\">" + col5Header + "</th><th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"debtRatio\\">부채비율</th><th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"pivotGapPct\\">피벗/거래량</th><th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-center\\">도구</th></tr></thead><tbody class=\\"divide-y divide-[var(--border-main)]\\">");
        filtered.slice(0, state.visibleLimit).forEach(function (s) {{
          var st = s.statuses || {{}}, pCnt = getDynamicPassCount(s), chgCls = isNum(s.changePct) && s.changePct >= 0 ? "fv-up" : "fv-down";
          var col5ValHtml = s5Key === "greenblatt" ? ("<td class=\\"px-3 py-3 text-center tabular-nums font-bold " + (st.greenblatt === "PASS" ? "fv-purple" : "fv-text-muted") + "\\">" + fmtPct(s.earningsYield, false) + " / " + fmtPct(s.roic, false) + "</td>") : ("<td class=\\"px-3 py-3 text-center tabular-nums font-bold " + (s.psr > 0 && s.psr <= 1.5 ? "fv-purple" : "fv-text-muted") + "\\">" + (s.psr > 0 ? s.psr.toFixed(2) : "N/A") + "</td>");
          h.push("<tr class=\\"fv-row transition-colors cursor-pointer\\" data-action=\\"select-stock\\" data-id=\\"" + esc(s.id) + "\\"><td class=\\"px-4 py-3\\"><div class=\\"font-bold fv-text-main\\">" + esc(s.name) + "</div><div class=\\"text-[11px] fv-text-muted\\">" + esc(s.ticker) + (s.indices && s.indices.length ? (" · " + esc(s.indices.join("/"))) : "") + "</div></td><td class=\\"px-3 py-3 text-right tabular-nums\\"><div class=\\"font-bold fv-text-main\\">" + fmtPrice(s.price, s.market) + "</div><div class=\\"text-[11px] font-semibold " + chgCls + "\\">" + fmtPct(s.changePct, true) + "</div></td><td class=\\"px-3 py-3 text-center\\"><div class=\\"inline-flex items-center gap-1\\">" + renderMiniDot(st.oneil, "오") + renderMiniDot(st.lynch, "린") + renderMiniDot(st.minervini, "미") + renderMiniDot(st.livermore, "리") + renderMiniDot(st[s5Key], dot5Label) + "<span class=\\"ml-1 font-extrabold tabular-nums " + (pCnt >= 3 ? "fv-up" : "fv-text-sub") + "\\">" + pCnt + "/5</span></div></td><td class=\\"px-3 py-3 text-right tabular-nums font-bold " + (isNum(s.rsRating) && s.rsRating >= 80 ? "fv-up" : "fv-text-sub") + "\\">" + Math.round(s.rsRating) + "</td><td class=\\"px-3 py-3 text-right tabular-nums font-bold fv-text-main\\">" + (s.per > 0 ? s.per.toFixed(1) : "N/A") + "</td><td class=\\"px-3 py-3 text-right tabular-nums fv-text-sub\\">" + (isNum(s.pegy) && s.pegy < 50 ? s.pegy.toFixed(2) : "N/A") + "</td>" + col5ValHtml + "<td class=\\"px-3 py-3 text-right tabular-nums fv-text-sub\\">" + fmtPct(s.debtRatio, false) + "</td><td class=\\"px-3 py-3 text-right tabular-nums\\"><div class=\\"fv-text-main\\">" + fmtPct(s.pivotGapPct, true) + "</div><div class=\\"text-[10px] font-bold " + (s.volRatio >= 1.5 ? "fv-down" : "fv-text-muted") + "\\">" + s.volRatio.toFixed(1) + "x</div></td><td class=\\"px-3 py-3 text-center\\"><button type=\\"button\\" data-action=\\"open-stock-backtest\\" data-ticker=\\"" + esc(s.ticker) + "\\" data-name=\\"" + esc(s.name) + "\\" data-market=\\"" + esc(s.market) + "\\" class=\\"px-2.5 py-1 rounded-lg bg-amber-500/15 border border-amber-500/35 fv-gold text-[11px] font-bold\\">백테스트</button></td></tr>");
        }});
        h.push("</tbody></table></section>"); root.innerHTML = h.join("\\n");
      }}

      function renderSearchDropdown(q) {{
        var dd = document.getElementById("search-dropdown"); if (!dd) return;
        var up = String(q || "").trim().toUpperCase(); if (!up) {{ dd.classList.add("hidden"); return; }}
        var hits = (window.__MS_DATA__.DIR || []).filter(function (x) {{ return String(x.searchKeys || "").indexOf(up) !== -1; }}).slice(0, 15);
        dd.innerHTML = hits.map(function (it) {{ return "<button type=\\"button\\" data-action=\\"pick-dir-item\\" data-ticker=\\"" + esc(it.ticker) + "\\" data-name=\\"" + esc(it.name) + "\\" class=\\"w-full px-4 py-2 text-left text-xs fv-row flex justify-between border-b border-[var(--border-main)]\\"><span><strong>" + esc(it.name) + "</strong> (" + esc(it.ticker) + ")</span><span class=\\"fv-blue\\">조회 ↗</span></button>"; }}).join("");
        dd.classList.remove("hidden");
      }}

      document.addEventListener("click", function (e) {{
        var sw = document.getElementById("search-wrapper"), dd = document.getElementById("search-dropdown");
        if (sw && dd && !sw.contains(e.target)) dd.classList.add("hidden");
        var el = e.target.closest("[data-action]"); if (!el) return;
        var act = el.getAttribute("data-action");
        if (act === "sync-scan") {{ try {{ window.parent.location.reload(); }} catch (err) {{ window.location.reload(); }} }}
        else if (act === "force-rescan") {{ try {{ var u = new URL(window.parent.location.href); u.searchParams.set("rescan", "1"); window.parent.location.href = u.toString(); }} catch (err) {{ window.location.href = "?rescan=1"; }} }}
        else if (act === "switch-slot5") {{ e.stopPropagation(); state.slot5Master = state.slot5Master === "fisher" ? "greenblatt" : "fisher"; state.comboSelected.fisher = false; state.comboSelected.greenblatt = false; updateHeaderSubtitle(); renderMain(); }}
        else if (act === "toggle-theme") {{ applyTheme(state.theme === "onyx" ? "ivory" : "onyx"); renderMain(); }}
        else if (act === "toggle-ai-drawer") {{ state.ai.open = !state.ai.open; renderAiDrawer(); }}
        else if (act === "close-ai-drawer") {{ state.ai.open = false; renderAiDrawer(); }}
        else if (act === "save-ai-key") {{ var k = document.querySelector("[data-action='ai-key-input']"); if (k && k.value.trim()) {{ state.ai.apiKey = k.value.trim(); try {{ localStorage.setItem("fv_gemini_key", state.ai.apiKey); }} catch (err) {{}} renderAiDrawer(); }} }}
        else if (act === "ai-send-btn") {{ var c = document.getElementById("ai-chat-input"); if (c) askGeminiAI(c.value); }}
        else if (act === "ask-ai-about-stock") {{ state.ai.open = true; renderAiDrawer(); if (state.selectedStock) askGeminiAI(state.selectedStock.name + " 진입 타점·과열도·손절가 분석해줘."); }}
        else if (act === "open-portfolio-backtest") {{ state.backtest.open = true; state.backtest.mode = "PORTFOLIO"; state.backtest.market = state.market; renderBacktestModal(); executeBacktest(); }}
        else if (act === "open-stock-backtest") {{ e.stopPropagation(); state.backtest.open = true; state.backtest.mode = "SINGLE"; state.backtest.ticker = el.getAttribute("data-ticker"); renderBacktestModal(); executeBacktest(); }}
        else if (act === "close-backtest") {{ state.backtest.open = false; renderBacktestModal(); }}
        else if (act === "pick-dir-item") openStockByTickerOrQuery(el.getAttribute("data-ticker"), "", el.getAttribute("data-name"));
        else if (act === "set-market") {{ state.market = el.getAttribute("data-market"); state.selectedIndex = "ALL"; state.selectedStock = null; renderMain(); }}
        else if (act === "set-index") {{ state.selectedIndex = el.getAttribute("data-index"); renderMain(); }}
        else if (act === "set-filter-mode") {{ state.filterMode = el.getAttribute("data-mode"); state.shortTrendMode = false; renderMain(); }}
        else if (act === "set-combo-logic") {{ state.comboLogic = el.getAttribute("data-logic"); state.shortTrendMode = false; renderMain(); }}
        else if (act === "set-stage") {{ state.stageFilter = el.getAttribute("data-stage"); state.shortTrendMode = false; renderMain(); }}
        else if (act === "toggle-warn-btn") {{ state.includeWarn = !state.includeWarn; renderMain(); }}
        else if (act === "apply-short-trend") {{ state.shortTrendMode = !state.shortTrendMode; renderMain(); }}
        else if (act === "reset-universe") {{ state.comboSelected = {{ oneil: false, lynch: false, minervini: false, livermore: false, fisher: false, greenblatt: false }}; state.minCrowns = 0; state.stageFilter = "ALL"; state.shortTrendMode = false; renderMain(); }}
        else if (act === "toggle-combo") {{ var k2 = el.getAttribute("data-key"); state.comboSelected[k2] = !state.comboSelected[k2]; state.minCrowns = 0; state.shortTrendMode = false; renderMain(); }}
        else if (act === "apply-preset") {{
          var ks = el.getAttribute("data-keys") || "", mc = Number(el.getAttribute("data-min") || 0);
          state.comboSelected = {{ oneil: false, lynch: false, minervini: false, livermore: false, fisher: false, greenblatt: false }};
          if (ks) ks.split(",").forEach(function (kk) {{ if (kk) state.comboSelected[kk] = true; }});
          state.comboLogic = "AND"; state.minCrowns = mc; state.shortTrendMode = false; state.sortKey = "passCount"; state.sortDir = "desc"; renderMain();
        }}
        else if (act === "sort") {{ var sk = el.getAttribute("data-key"); if (state.sortKey === sk) state.sortDir = state.sortDir === "desc" ? "asc" : "desc"; else {{ state.sortKey = sk; state.sortDir = "desc"; }} renderMain(); }}
        else if (act === "select-stock") {{ var f = state.stocksByMarket.KR.concat(state.stocksByMarket.US).find(function (x) {{ return x.id === el.getAttribute("data-id"); }}); if (f) selectStockInstant(f); }}
        else if (act === "back-to-list") {{ state.selectedStock = null; renderMain(); }}
      }});
      document.addEventListener("input", function (e) {{ if (e.target && e.target.id === "ai-chat-input") state.ai.input = e.target.value; }});
      document.addEventListener("keydown", function (e) {{ if (e.target && e.target.id === "ai-chat-input" && e.key === "Enter") {{ e.preventDefault(); askGeminiAI(e.target.value); }} }});
      document.getElementById("brand-home-btn").addEventListener("click", function () {{ state.selectedStock = null; renderMain(); }});
      document.getElementById("toggle-guide-btn").addEventListener("click", function () {{ state.showGuide = !state.showGuide; renderMain(); }});
      document.getElementById("search-submit-btn").addEventListener("click", function () {{ var inp = document.getElementById("global-search-input"); if (inp && inp.value.trim()) openStockByTickerOrQuery(inp.value.trim(), "", inp.value.trim()); }});
      document.getElementById("global-search-input").addEventListener("input", function (e) {{ renderSearchDropdown(e.target.value); }});
      document.getElementById("global-search-input").addEventListener("keydown", function (e) {{ if (e.key === "Enter" && e.target.value.trim()) openStockByTickerOrQuery(e.target.value.trim(), "", e.target.value.trim()); }});

      var openId = window.__MS_DATA__.OPEN;
      if (openId) {{ var fi = state.stocksByMarket.KR.concat(state.stocksByMarket.US).find(function (x) {{ return x.id === openId; }}); if (fi) {{ state.market = fi.market; state.selectedStock = fi; }} }}
      renderMain();
    }})();
  </script>
</body>
</html>"""

    components.html(full_html, height=1000, scrolling=False)

except Exception as e:
    st.error("앱 실행 중 오류가 발생했습니다. 아래 상세 로그를 확인해 주세요.")
    st.code(traceback.format_exc())
