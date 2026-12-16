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

# =========================================================
# 1. 페이지 설정 및 API 키 로드
# =========================================================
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
    html, body, .stApp {
        background-color: #F6F5F0 !important;
        margin: 0 !important;
        padding: 0 !important;
        height: 100vh !important;
        overflow: hidden !important;
    }
    .block-container {
        padding: 0 !important;
        margin: 0 !important;
        max-width: 100% !important;
        height: 100vh !important;
        overflow: hidden !important;
    }
    div[data-testid="stHtml"], iframe {
        border: none !important;
        display: block !important;
        width: 100% !important;
        height: 100vh !important;
        min-height: 100vh !important;
        max-height: 100vh !important;
    }
</style>
""", unsafe_allow_html=True)

# =========================================================
# 2. 비보통주 제외 필터 & 마스터 상수
# =========================================================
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

BUILTIN_KR_MASTER = [
    ("005930", "삼성전자", "KOSPI"), ("000660", "SK하이닉스", "KOSPI"), ("373220", "LG에너지솔루션", "KOSPI"),
    ("207940", "삼성바이오로직스", "KOSPI"), ("005380", "현대차", "KOSPI"), ("000270", "기아", "KOSPI"),
    ("068270", "셀트리온", "KOSPI"), ("105560", "KB금융", "KOSPI"), ("055550", "신한지주", "KOSPI"),
    ("086790", "하나금융지주", "KOSPI"), ("316140", "우리금융지주", "KOSPI"), ("138040", "메리츠금융지주", "KOSPI"),
    ("175330", "JB금융지주", "KOSPI"), ("024110", "기업은행", "KOSPI"), ("005490", "POSCO홀딩스", "KOSPI"),
    ("003670", "포스코퓨처엠", "KOSPI"), ("051910", "LG화학", "KOSPI"), ("006400", "삼성SDI", "KOSPI"),
    ("035420", "NAVER", "KOSPI"), ("035720", "카카오", "KOSPI"), ("323410", "카카오뱅크", "KOSPI"),
    ("012330", "현대모비스", "KOSPI"), ("005850", "에스엘", "KOSPI"), ("086280", "현대글로비스", "KOSPI"),
    ("028260", "삼성물산", "KOSPI"), ("032830", "삼성생명", "KOSPI"), ("000810", "삼성화재", "KOSPI"),
    ("009150", "삼성전기", "KOSPI"), ("018260", "삼성에스디에스", "KOSPI"), ("010140", "삼성중공업", "KOSPI"),
    ("066570", "LG전자", "KOSPI"), ("011070", "LG이노텍", "KOSPI"), ("017670", "SK텔레콤", "KOSPI"),
    ("030200", "KT", "KOSPI"), ("034730", "SK", "KOSPI"), ("096770", "SK이노베이션", "KOSPI"),
    ("402340", "SK스퀘어", "KOSPI"), ("326030", "SK바이오팜", "KOSPI"), ("012450", "한화에어로스페이스", "KOSPI"),
    ("042660", "한화오션", "KOSPI"), ("009830", "한화솔루션", "KOSPI"), ("272210", "한화시스템", "KOSPI"),
    ("079550", "LIG넥스원", "KOSPI"), ("064350", "현대로템", "KOSPI"), ("047810", "한국항공우주", "KOSPI"),
    ("329180", "HD현대중공업", "KOSPI"), ("009540", "HD한국조선해양", "KOSPI"), ("267260", "HD현대일렉트릭", "KOSPI"),
    ("298040", "효성중공업", "KOSPI"), ("010120", "LS ELECTRIC", "KOSPI"), ("001440", "대한전선", "KOSPI"),
    ("034020", "두산에너빌리티", "KOSPI"), ("454910", "두산로보틱스", "KOSPI"), ("052690", "한전기술", "KOSPI"),
    ("015760", "한국전력", "KOSPI"), ("042700", "한미반도체", "KOSPI"), ("307950", "현대오토에버", "KOSPI"),
    ("012750", "에스원", "KOSPI"), ("278470", "에이피알", "KOSPI"), ("090430", "아모레퍼시픽", "KOSPI"),
    ("033780", "KT&G", "KOSPI"), ("003230", "삼양식품", "KOSPI"), ("271560", "오리온", "KOSPI"),
    ("097950", "CJ제일제당", "KOSPI"), ("010130", "고려아연", "KOSPI"), ("010950", "S-Oil", "KOSPI"),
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
    "NVDA": "엔비디아", "AMD": "에이엠디", "TSM": "티에스엠씨", "GLW": "코닝",
    "AVGO": "브로드컴", "MU": "마이크론 테크놀로지", "MRVL": "마벨 테크놀로지",
    "QCOM": "퀄컴", "INTC": "인텔", "ARM": "암 홀딩스", "ASML": "에이에스엠엘",
    "AMAT": "어플라이드 머티어리얼즈", "LRCX": "램리서치", "KLAC": "케이엘에이",
    "SMCI": "슈퍼마이크로컴퓨터", "VRT": "버티브", "AAPL": "애플",
    "MSFT": "마이크로소프트", "AMZN": "아마존", "META": "메타 플랫폼스",
    "GOOGL": "알파벳 구글", "ORCL": "오라클", "CRM": "세일즈포스",
    "ADBE": "어도비", "PLTR": "팔란티어", "NOW": "서비스나우",
    "APP": "앱러빈", "PANW": "팔로알토 네트웍스", "CRWD": "크라우드스트라이크",
    "NET": "클라우드플레어", "SNOW": "스노우플레이크", "LLY": "일라이릴리",
    "UNH": "유나이티드헬스", "ISRG": "인튜이티브 서지컬", "JNJ": "존슨앤존슨",
    "WMT": "월마트", "COST": "코스트코", "NFLX": "넷플릭스",
    "JPM": "제이피모건 체이스", "V": "비자", "MA": "마스터카드",
    "BRK-B": "버크셔 해서웨이", "GEV": "지에이버노바", "CEG": "컨스텔레이션 에너지",
    "VST": "비스트라 에너지", "RKLB": "로켓랩", "TSLA": "테슬라"
}

EXTRA_US_TICKERS = [
    ("NVDA", "NVIDIA", "Semiconductors", ["NASDAQ", "SP500"]),
    ("AAPL", "Apple", "Big Tech", ["NASDAQ", "SP500"]),
    ("MSFT", "Microsoft", "Big Tech", ["NASDAQ", "SP500"]),
    ("AMZN", "Amazon", "Big Tech", ["NASDAQ", "SP500"]),
    ("META", "Meta Platforms", "Big Tech", ["NASDAQ", "SP500"]),
    ("GOOGL", "Alphabet Class A", "Big Tech", ["NASDAQ", "SP500"]),
    ("TSLA", "Tesla", "EV & AI", ["NASDAQ", "SP500"]),
    ("AVGO", "Broadcom", "Semiconductors", ["NASDAQ", "SP500"]),
    ("AMD", "Advanced Micro Devices", "Semiconductors", ["NASDAQ", "SP500"]),
    ("TSM", "Taiwan Semiconductor", "Semiconductors", ["NYSE"]),
    ("MU", "Micron Technology", "Semiconductors", ["NASDAQ", "SP500"]),
    ("GLW", "Corning Incorporated", "Tech Hardware", ["NYSE", "SP500"]),
    ("PLTR", "Palantir Technologies", "AI Software", ["NASDAQ", "SP500"]),
    ("ORCL", "Oracle", "Cloud & AI", ["NYSE", "SP500"]),
    ("LLY", "Eli Lilly", "Healthcare", ["NYSE", "SP500"]),
    ("JPM", "JPMorgan Chase", "Financials", ["NYSE", "SP500"]),
    ("V", "Visa", "Payments", ["NYSE", "SP500"]),
    ("MA", "Mastercard", "Payments", ["NYSE", "SP500"]),
    ("COST", "Costco Wholesale", "Consumer", ["NASDAQ", "SP500"]),
    ("WMT", "Walmart", "Consumer", ["NYSE", "SP500"]),
    ("NFLX", "Netflix", "Streaming", ["NASDAQ", "SP500"]),
    ("CRWD", "CrowdStrike", "Cybersecurity", ["NASDAQ", "SP500"]),
    ("PANW", "Palo Alto Networks", "Cybersecurity", ["NASDAQ", "SP500"]),
    ("GEV", "GE Vernova", "Power & Grid", ["NYSE", "SP500"]),
    ("CEG", "Constellation Energy", "Nuclear Power", ["NASDAQ", "SP500"]),
    ("VST", "Vistra Corp", "Power", ["NYSE", "SP500"]),
    ("RKLB", "Rocket Lab", "Space & Defense", ["NASDAQ"]),
    ("APP", "AppLovin", "AI Software", ["NASDAQ"]),
]

UA = {"User-Agent": "Mozilla/5.0"}
NAVER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148",
    "Referer": "https://m.stock.naver.com/"
}
SCAN_CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".full_scan_cache_v2.json")

def num(v):
    if v is None:
        return None
    try:
        x = float(re.sub(r"[,%배원억원조\s]", "", str(v)))
    except ValueError:
        return None
    return x if np.isfinite(x) else None

def pos_div(a, b):
    return a / b if (a is not None and b is not None and b > 0) else None

def growth(cur, prev):
    if cur is None or prev is None or prev == 0:
        return None
    return (cur - prev) / abs(prev) * 100.0

def first_of(*vals):
    for v in vals:
        if v is not None:
            return v
    return None

# =========================================================
# 3. 경량 디렉토리 로더 (부팅 지연 최소화)
# =========================================================
def fetch_naver_mobile_market_page(args):
    mkt, page = args
    out = []
    try:
        url = f"https://m.stock.naver.com/api/stocks/marketValue/{mkt}?page={page}&pageSize=100"
        r = requests.get(url, headers=NAVER_HEADERS, timeout=4)
        if r.status_code != 200:
            return out
        for s in (r.json().get("stocks") or []):
            code = str(s.get("itemCode") or s.get("stockCode") or "").strip()
            name = str(s.get("stockName") or "").strip()
            if not is_valid_kr_common_stock(code, name):
                continue
            out.append({
                "ticker": code, "name": name, "market": "KR", "indices": [mkt],
                "price": num(s.get("closePrice")), "chg": num(s.get("fluctuationsRatio")),
                "mcap_eok": num(s.get("marketValue")), "searchKeys": f"{code} {name}".upper()
            })
    except Exception:
        pass
    return out

@st.cache_data(ttl=3600 * 6, show_spinner=False)
def get_all_market_directories():
    kr_map = {}
    for code, name, mkt in BUILTIN_KR_MASTER:
        kr_map[code] = {"ticker": code, "name": name, "market": "KR", "indices": [mkt], "searchKeys": f"{code} {name}".upper()}

    tasks = [("KOSPI", p) for p in range(1, 11)] + [("KOSDAQ", p) for p in range(1, 19)]
    with ThreadPoolExecutor(max_workers=12) as ex:
        for rows in ex.map(fetch_naver_mobile_market_page, tasks):
            for item in rows:
                cd = item["ticker"]
                if cd in kr_map:
                    kr_map[cd].update({k: v for k, v in item.items() if v is not None})
                else:
                    kr_map[cd] = item

    us_map = {}
    for sym, eng, sec, idxs in EXTRA_US_TICKERS:
        ko = US_KO_NAMES.get(sym, "")
        disp = f"{ko} ({eng})" if ko else eng
        us_map[sym] = {"ticker": sym, "name": disp, "engName": eng, "searchKeys": f"{sym} {ko} {eng}".upper(), "market": "US", "sector": sec, "indices": list(idxs)}

    try:
        r_sp = requests.get("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", headers=UA, timeout=4)
        df_sp = pd.read_html(io.StringIO(r_sp.text))[0]
        for _, row in df_sp.iterrows():
            sym = str(row["Symbol"]).strip().replace(".", "-")
            eng = str(row["Security"]).strip()
            sec = str(row.get("GICS Sector", "Equities")).strip()
            ko = US_KO_NAMES.get(sym, "")
            disp = f"{ko} ({eng})" if ko else eng
            if sym not in us_map:
                us_map[sym] = {"ticker": sym, "name": disp, "engName": eng, "searchKeys": f"{sym} {ko} {eng}".upper(), "market": "US", "sector": sec, "indices": ["SP500"]}
            elif "SP500" not in us_map[sym]["indices"]:
                us_map[sym]["indices"].append("SP500")
    except Exception:
        pass

    return list(kr_map.values()), list(us_map.values())

# =========================================================
# 4. 개별 종목 스캔 & 백그라운드 워커 (메모리 안전 설계)
# =========================================================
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

def fetch_naver_bars_fast(code, count=260):
    try:
        url = f"https://fchart.stock.naver.com/sise.nhn?symbol={code}&timeframe=day&count={count}&requestType=0"
        r = requests.get(url, headers=UA, timeout=4)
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
        r_news = requests.get(f"https://m.stock.naver.com/api/news/stock/{code}?pageSize=5&page=1", headers=NAVER_HEADERS, timeout=3)
        if r_news.status_code == 200:
            j = r_news.json()
            clusters = j if isinstance(j, list) else j.get("clusters", [])
            for cl in clusters:
                arts = cl.get("items", [cl]) if isinstance(cl, dict) else []
                for a in arts:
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
            if tit:
                items.append(f"[US News] {tit}")
    except Exception:
        pass
    return items[:5]

def scan_one_kr_stock(meta_item, bench_ret_6m, now_str):
    code = meta_item["ticker"]
    name = meta_item["name"]
    indices = meta_item["indices"]
    rows = fetch_naver_bars_fast(code, count=260)
    if not rows:
        return None

    closes = np.array([r[4] for r in rows], dtype=float)
    highs = np.array([r[2] for r in rows], dtype=float)
    vols = np.array([r[5] for r in rows], dtype=float)

    price = float(meta_item.get("price") or closes[-1])
    prev = float(closes[-2]) if len(closes) >= 2 else price
    chg_pct = float(meta_item["chg"]) if meta_item.get("chg") is not None else ((price - prev) / prev * 100 if prev > 0 else 0.0)
    closes[-1] = price

    ma50 = float(np.mean(closes[-50:])) if len(closes) >= 50 else price
    ma150 = float(np.mean(closes[-150:])) if len(closes) >= 150 else ma50
    ma200 = float(np.mean(closes[-200:])) if len(closes) >= 200 else ma150
    ma200_prev = float(np.mean(closes[-221:-21])) if len(closes) >= 221 else ma200
    ma200_slope = ma200 - ma200_prev
    ma200_gap = (price - ma200) / ma200 * 100 if ma200 > 0 else 0.0
    ma50_gap = (price - ma50) / ma50 * 100 if ma50 > 0 else 0.0

    high52 = float(np.max(closes[-252:]))
    low52 = float(np.min(closes[-252:]))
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
        jo = re.search(r"(\d+)조", s_mv)
        ek = re.search(r"(\d+)억", s_mv)
        if jo or ek:
            mcap_eok = (int(jo.group(1)) * 10000 if jo else 0) + (int(ek.group(1)) if ek else 0)
    mcap = mcap_eok * 1e8 if (mcap_eok and mcap_eok > 0) else None

    eps_ttm = first_of(t_sum4(q, "EPS"), num(items.get("eps")))
    bps = first_of(t_last(q, "BPS"), num(items.get("bps")))
    div_y = num(items.get("dividendYieldRatio"))
    rev_eok, op_eok = t_sum4(q, "매출액"), t_sum4(q, "영업이익")
    rev = rev_eok * 1e8 if rev_eok is not None else None
    ebit = op_eok * 1e8 if op_eok is not None else None
    roe = first_of(t_last(a, "ROE"), t_last(q, "ROE"))
    debt = first_of(t_last(q, "부채비율"), t_last(a, "부채비율"))
    eps_q = growth(t_last(q, "EPS"), t_last(q, "EPS", 4))
    eps_y = growth(t_last(a, "EPS"), t_last(a, "EPS", 1))
    rev_g = growth(t_last(q, "매출액"), t_last(q, "매출액", 4))

    loss = (eps_ttm is not None and eps_ttm <= 0)
    per = pos_div(price, eps_ttm) if eps_ttm is not None else None
    if per is not None and per <= 0:
        per = None
    pbr = pos_div(price, bps)
    psr = pos_div(mcap, rev)

    ey = round((ebit / mcap) * 100.0, 2) if (ebit is not None and mcap and mcap > 0) else None
    roic = round(roe / (1.0 + max(debt or 0.0, 0.0) / 220.0), 2) if (roe is not None and roe > 0) else roe

    g = first_of(eps_y, eps_q)
    pegy = round(per / (g + (div_y or 0.0)), 2) if (per is not None and g is not None and g + (div_y or 0.0) > 0) else None
    ocf = ebit

    def ge(v, x): return v is not None and v >= x
    def le(v, x): return v is not None and v <= x
    cash_ok = ocf is not None and ocf > 0

    o_pass = ge(eps_q, 25) and (ge(rev_g, 15) or ge(eps_y, 20)) and ge(roe, 17) and (rs_rating >= 80) and cash_ok
    o_warn = (not o_pass) and ge(eps_q, 15) and ge(roe, 14) and (rs_rating >= 70)
    st_oneil = "PASS" if o_pass else ("WARN" if o_warn else "FAIL")

    l_pass = ge(per, 0) and le(pegy, 1.0) and le(debt, 80) and cash_ok
    l_warn = (not l_pass) and ge(per, 0) and le(pegy, 1.3) and le(debt, 90)
    st_lynch = "PASS" if l_pass else ("WARN" if l_warn else "FAIL")

    t_checks = [price > ma150, price > ma200, ma150 > ma200, ma200_slope > 0, ma50 > ma150, price > ma50, price >= low52 * 1.25, price >= high52 * 0.75]
    trend_score = int(sum(t_checks))
    m_pass = (trend_score >= 7) and (ma50 > ma150 > ma200) and (ma200_slope > 0)
    m_warn = (not m_pass) and (trend_score >= 5) and (price > ma50)
    st_miner = "PASS" if m_pass else ("WARN" if m_warn else "FAIL")

    r_pass = (-2.0 <= pivot_gap <= 10.0) and (vol_ratio >= 1.5) and (price > ma50)
    r_warn = (not r_pass) and (-5.0 <= pivot_gap <= 12.0) and (vol_ratio >= 1.15)
    st_liver = "PASS" if r_pass else ("WARN" if r_warn else "FAIL")

    f_pass = le(psr, 1.5) and le(debt, 80) and cash_ok and (ma200_gap >= -10.0)
    f_warn = (not f_pass) and le(psr, 2.2) and le(debt, 85) and cash_ok and (ma200_gap >= -15.0)
    st_fisher = "PASS" if f_pass else ("WARN" if f_warn else "FAIL")

    g_pass = ge(ey, 8.0) and ge(roic, 15.0) and le(debt, 80) and cash_ok
    g_warn = (not g_pass) and ge(ey, 6.0) and ge(roic, 11.0) and le(debt, 90) and cash_ok
    st_green = "PASS" if g_pass else ("WARN" if g_warn else "FAIL")

    def r2(v): return None if v is None else round(float(v), 2)
    statuses = {"oneil": st_oneil, "lynch": st_lynch, "minervini": st_miner, "livermore": st_liver, "fisher": st_fisher, "greenblatt": st_green}
    pass_cnt = sum(1 for k in ["oneil", "lynch", "minervini", "livermore", "fisher"] if statuses[k] == "PASS")
    pipe_stage = 0
    for idx_s, k_s in enumerate(["oneil", "lynch", "minervini", "livermore", "fisher"], 1):
        if statuses[k_s] == "PASS":
            pipe_stage = idx_s
        else:
            break

    bars_list = [
        {"date": f"{r[0][:4]}-{r[0][4:6]}-{r[0][6:8]}", "open": round(r[1], 2), "high": round(r[2], 2),
         "low": round(r[3], 2), "close": round(r[4], 2), "volume": r[5]}
        for r in rows
    ]
    if bars_list:
        bars_list[-1]["close"] = round(price, 2)

    return {
        "id": f"KR:{code}", "market": "KR", "exchange": indices[0], "session": "KRX",
        "ticker": code, "name": name, "engName": name, "sector": "KRX 보통주", "indices": indices,
        "fetchedAt": now_str, "dataComplete": all(v is not None for v in (psr, roe, debt, ocf)),
        "price": round(price, 2), "changePct": round(chg_pct, 2), "mcapEok": r2(mcap_eok),
        "ret6d": round(ret_6d, 2), "ret20d": round(ret_20d, 2), "ma50GapPct": round(ma50_gap, 2),
        "per": r2(per), "pbr": r2(pbr), "psr": r2(psr), "pegy": r2(pegy), "divYield": r2(div_y),
        "roe": r2(roe), "roic": r2(roic), "earningsYield": r2(ey), "debtRatio": r2(debt), "isLoss": loss,
        "epsGrowthQ": r2(eps_q), "epsGrowthY": r2(eps_y), "revGrowth": r2(rev_g), "ocfTtm": ocf,
        "rsRating": round(rs_rating, 1), "ma50": round(ma50, 2), "ma150": round(ma150, 2), "ma200": round(ma200, 2),
        "ma200Slope": round(ma200_slope, 4), "ma200GapPct": round(ma200_gap, 2), "high52w": round(high52, 2), "low52w": round(low52, 2),
        "volW": round(vol_w, 2), "volM": round(vol_m, 2), "pivotPrice": round(pivot_price, 2), "pivotGapPct": round(pivot_gap, 2),
        "volRatio": round(vol_ratio, 2), "trendScore": trend_score, "statuses": statuses, "passCount": pass_cnt, "pipelineStage": pipe_stage,
        "bars": bars_list
    }

def scan_one_us_stock(meta_item, df_bars, bench_ret_6m, now_str):
    sym = meta_item["ticker"]
    name = meta_item["name"]
    indices = meta_item["indices"]
    sector = meta_item.get("sector", "US Equities")
    if df_bars is None or len(df_bars) < 30:
        return None

    closes = df_bars["Close"].to_numpy(dtype=float)
    highs = df_bars["High"].to_numpy(dtype=float)
    vols = df_bars["Volume"].to_numpy(dtype=float)
    price = float(closes[-1])
    prev = float(closes[-2]) if len(closes) >= 2 else price
    chg_pct = (price - prev) / prev * 100 if prev > 0 else 0.0

    ma50 = float(np.mean(closes[-50:])) if len(closes) >= 50 else price
    ma150 = float(np.mean(closes[-150:])) if len(closes) >= 150 else ma50
    ma200 = float(np.mean(closes[-200:])) if len(closes) >= 200 else ma150
    ma200_prev = float(np.mean(closes[-221:-21])) if len(closes) >= 221 else ma200
    ma200_slope = ma200 - ma200_prev
    ma200_gap = (price - ma200) / ma200 * 100 if ma200 > 0 else 0.0
    ma50_gap = (price - ma50) / ma50 * 100 if ma50 > 0 else 0.0

    high52 = float(np.max(closes[-252:]))
    low52 = float(np.min(closes[-252:]))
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

    try:
        info = yf.Ticker(sym).info or {}
    except Exception:
        info = {}

    shares = num(info.get("sharesOutstanding"))
    mcap = (price * shares) if (shares and shares > 0) else num(info.get("marketCap"))
    ni = num(info.get("netIncomeToCommon"))
    tot_rev = num(info.get("totalRevenue"))
    ebitda = num(info.get("ebitda") or info.get("operatingCashflow"))
    tot_debt = num(info.get("totalDebt")) or 0.0
    tot_cash = num(info.get("totalCash")) or 0.0
    bv = num(info.get("bookValue"))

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
    if div_y > 20.0:
        div_y = 0.0

    ev = max(mcap + tot_debt - tot_cash, mcap * 0.7) if mcap else None
    ey = round((ebitda / ev) * 100.0, 2) if (ebitda and ev and ev > 0) else None
    roic = round(roe / (1.0 + max(debt or 0.0, 0.0) / 220.0), 2) if (roe is not None and roe > 0) else roe
    pegy = round(per / (eps_q + div_y), 2) if (per and per > 0 and eps_q and eps_q + div_y > 0) else None

    def ge(v, x): return v is not None and v >= x
    def le(v, x): return v is not None and v <= x
    cash_ok = ocf is not None and ocf > 0

    o_pass = ge(eps_q, 25) and ge(rev_g, 15) and ge(roe, 17) and (rs_rating >= 80) and cash_ok
    o_warn = (not o_pass) and ge(eps_q, 15) and ge(roe, 14) and (rs_rating >= 70)
    st_oneil = "PASS" if o_pass else ("WARN" if o_warn else "FAIL")

    l_pass = ge(per, 0) and le(pegy, 1.0) and le(debt, 80) and cash_ok
    l_warn = (not l_pass) and ge(per, 0) and le(pegy, 1.3) and le(debt, 90)
    st_lynch = "PASS" if l_pass else ("WARN" if l_warn else "FAIL")

    t_checks = [price > ma150, price > ma200, ma150 > ma200, ma200_slope > 0, ma50 > ma150, price > ma50, price >= low52 * 1.25, price >= high52 * 0.75]
    trend_score = int(sum(t_checks))
    m_pass = (trend_score >= 7) and (ma50 > ma150 > ma200) and (ma200_slope > 0)
    m_warn = (not m_pass) and (trend_score >= 5) and (price > ma50)
    st_miner = "PASS" if m_pass else ("WARN" if m_warn else "FAIL")

    r_pass = (-2.0 <= pivot_gap <= 10.0) and (vol_ratio >= 1.5) and (price > ma50)
    r_warn = (not r_pass) and (-5.0 <= pivot_gap <= 12.0) and (vol_ratio >= 1.15)
    st_liver = "PASS" if r_pass else ("WARN" if r_warn else "FAIL")

    f_pass = le(psr, 1.5) and le(debt, 80) and cash_ok and (ma200_gap >= -10.0)
    f_warn = (not f_pass) and le(psr, 2.2) and le(debt, 85) and cash_ok and (ma200_gap >= -15.0)
    st_fisher = "PASS" if f_pass else ("WARN" if f_warn else "FAIL")

    g_pass = ge(ey, 8.0) and ge(roic, 15.0) and le(debt, 80) and cash_ok
    g_warn = (not g_pass) and ge(ey, 6.0) and ge(roic, 11.0) and le(debt, 90) and cash_ok
    st_green = "PASS" if g_pass else ("WARN" if g_warn else "FAIL")

    def r2(v): return None if v is None else round(float(v), 2)
    statuses = {"oneil": st_oneil, "lynch": st_lynch, "minervini": st_miner, "livermore": st_liver, "fisher": st_fisher, "greenblatt": st_green}
    pass_cnt = sum(1 for k in ["oneil", "lynch", "minervini", "livermore", "fisher"] if statuses[k] == "PASS")
    pipe_stage = 0
    for idx_s, k_s in enumerate(["oneil", "lynch", "minervini", "livermore", "fisher"], 1):
        if statuses[k_s] == "PASS":
            pipe_stage = idx_s
        else:
            break

    bars_list = [
        {"date": str(dt)[:10], "open": round(float(r["Open"]), 2), "high": round(float(r["High"]), 2),
         "low": round(float(r["Low"]), 2), "close": round(float(r["Close"]), 2), "volume": float(r["Volume"])}
        for dt, r in df_bars.iterrows()
    ]

    return {
        "id": f"US:{sym}", "market": "US", "exchange": indices[0], "session": "US",
        "ticker": sym, "name": name, "engName": name, "sector": sector, "indices": indices,
        "fetchedAt": now_str, "dataComplete": all(v is not None for v in (psr, roe, debt, ocf)),
        "price": round(price, 2), "changePct": round(chg_pct, 2), "mcapEok": None,
        "ret6d": round(ret_6d, 2), "ret20d": round(ret_20d, 2), "ma50GapPct": round(ma50_gap, 2),
        "per": r2(per), "pbr": r2(pbr), "psr": r2(psr), "pegy": r2(pegy), "divYield": r2(div_y),
        "roe": r2(roe), "roic": r2(roic), "earningsYield": r2(ey), "debtRatio": r2(debt), "isLoss": (ni is not None and ni <= 0),
        "epsGrowthQ": r2(eps_q), "epsGrowthY": r2(eps_q), "revGrowth": r2(rev_g), "ocfTtm": ocf,
        "rsRating": round(rs_rating, 1), "ma50": round(ma50, 2), "ma150": round(ma150, 2), "ma200": round(ma200, 2),
        "ma200Slope": round(ma200_slope, 4), "ma200GapPct": round(ma200_gap, 2), "high52w": round(high52, 2), "low52w": round(low52, 2),
        "volW": round(vol_w, 2), "volM": round(vol_m, 2), "pivotPrice": round(pivot_price, 2), "pivotGapPct": round(pivot_gap, 2),
        "volRatio": round(vol_ratio, 2), "trendScore": trend_score, "statuses": statuses, "passCount": pass_cnt, "pipelineStage": pipe_stage,
        "bars": bars_list
    }

@st.cache_resource
def global_scanner_store():
    kr_records, us_records = {}, {}
    updated_at = ""
    try:
        if os.path.exists(SCAN_CACHE_FILE):
            with open(SCAN_CACHE_FILE, encoding="utf-8") as fp:
                saved = json.load(fp)
            kr_records = saved.get("KR", {})
            us_records = saved.get("US", {})
            updated_at = saved.get("updatedAt", "")
    except Exception:
        pass
    return {"KR": kr_records, "US": us_records, "updatedAt": updated_at, "lock": threading.Lock(), "running": False}

def persist_scan_cache(store):
    try:
        with store["lock"]:
            payload = {"updatedAt": store["updatedAt"], "KR": store["KR"], "US": store["US"]}
            with open(SCAN_CACHE_FILE + ".tmp", "w", encoding="utf-8") as fp:
                json.dump(payload, fp, ensure_ascii=False)
            os.replace(SCAN_CACHE_FILE + ".tmp", SCAN_CACHE_FILE)
    except Exception:
        pass

def start_full_universe_scanner(store, kr_dir, us_dir):
    if store["running"]:
        return
    kr_todo = [x for x in kr_dir if x["ticker"] not in store["KR"]]
    us_todo = [x for x in us_dir if x["ticker"] not in store["US"]]
    if not kr_todo and not us_todo:
        return

    store["running"] = True
    now_str = (datetime.utcnow() + timedelta(hours=9)).strftime("%Y.%m.%d %H:%M KST")
    store["updatedAt"] = now_str

    def worker():
        try:
            if kr_todo:
                with ThreadPoolExecutor(max_workers=12) as ex:
                    for idx, rec in enumerate(ex.map(lambda it: scan_one_kr_stock(it, 0.0, now_str), kr_todo), 1):
                        if rec:
                            with store["lock"]:
                                store["KR"][rec["ticker"]] = rec
                        if idx % 50 == 0:
                            persist_scan_cache(store)
                persist_scan_cache(store)

            if us_todo:
                for start_i in range(0, len(us_todo), 40):
                    sub = us_todo[start_i:start_i + 40]
                    syms = [x["ticker"] for x in sub]
                    try:
                        raw_us = yf.download(syms, period="1y", group_by="ticker", threads=True, progress=False, auto_adjust=True)
                    except Exception:
                        raw_us = None

                    def proc_us(it):
                        df_sub = None
                        if raw_us is not None:
                            try:
                                df_sub = raw_us[it["ticker"]].dropna(subset=["Close"])
                            except Exception:
                                df_sub = None
                        return scan_one_us_stock(it, df_sub, 0.0, now_str)

                    with ThreadPoolExecutor(max_workers=8) as ex:
                        for rec in ex.map(proc_us, sub):
                            if rec:
                                with store["lock"]:
                                    store["US"][rec["ticker"]] = rec
                    persist_scan_cache(store)
        except Exception:
            pass
        finally:
            store["running"] = False
            persist_scan_cache(store)

    t = threading.Thread(target=worker, daemon=True)
    t.start()

# =========================================================
# 5. 메인 실행부 (에러 방어 래퍼 적용)
# =========================================================
try:
    kr_dir, us_dir = get_all_market_directories()
    store = global_scanner_store()

    # 초기 실행 시 상위 20개만 빠르게 채워 즉시 부팅 보장 (나머지 전종목은 백그라운드 워커가 수집)
    if len(store["KR"]) < 15:
        now_init = (datetime.utcnow() + timedelta(hours=9)).strftime("%Y.%m.%d %H:%M KST")
        with ThreadPoolExecutor(max_workers=10) as ex:
            for r in ex.map(lambda it: scan_one_kr_stock(it, 0.0, now_init), kr_dir[:20]):
                if r:
                    store["KR"][r["ticker"]] = r
        store["updatedAt"] = now_init
        persist_scan_cache(store)

    if len(store["US"]) < 10:
        now_init = store["updatedAt"] or (datetime.utcnow() + timedelta(hours=9)).strftime("%Y.%m.%d %H:%M KST")
        seed_us = us_dir[:15]
        try:
            raw_s = yf.download([x["ticker"] for x in seed_us], period="1y", group_by="ticker", threads=True, progress=False, auto_adjust=True)
        except Exception:
            raw_s = None
        with ThreadPoolExecutor(max_workers=8) as ex:
            def _seed_u(it):
                df_s = raw_s[it["ticker"]].dropna(subset=["Close"]) if raw_s is not None else None
                return scan_one_us_stock(it, df_s, 0.0, now_init)
            for r in ex.map(_seed_u, seed_us):
                if r:
                    store["US"][r["ticker"]] = r
        persist_scan_cache(store)

    start_full_universe_scanner(store, kr_dir, us_dir)

    if st.query_params.get("rescan") == "1":
        with store["lock"]:
            store["KR"].clear()
            store["US"].clear()
        try:
            if os.path.exists(SCAN_CACHE_FILE):
                os.remove(SCAN_CACHE_FILE)
            del st.query_params["rescan"]
        except Exception:
            pass
        st.rerun()

    query_str = st.query_params.get("q", "").strip()
    open_id = ""
    lookup_warn = ""

    if query_str:
        up_q = query_str.upper()
        hit_dir = next((x for x in (kr_dir + us_dir) if up_q in (x["ticker"].upper(), x["name"].upper())), None) or \
                  next((x for x in (kr_dir + us_dir) if up_q in x["searchKeys"]), None)
        if hit_dir:
            tk = hit_dir["ticker"]
            mk = hit_dir["market"]
            if mk == "KR" and tk not in store["KR"]:
                rec_new = scan_one_kr_stock(hit_dir, 0.0, store["updatedAt"] or "실시간")
                if rec_new:
                    store["KR"][tk] = rec_new
            elif mk == "US" and tk not in store["US"]:
                df_u = yf.download(tk, period="1y", progress=False, auto_adjust=True)
                if isinstance(df_u.columns, pd.MultiIndex):
                    df_u.columns = df_u.columns.get_level_values(0)
                rec_new = scan_one_us_stock(hit_dir, df_u.dropna(subset=["Close"]), 0.0, store["updatedAt"] or "실시간")
                if rec_new:
                    store["US"][tk] = rec_new
            open_id = f"{mk}:{tk}"
        else:
            lookup_warn = f"'{query_str}' 종목을 전종목 디렉토리에서 찾지 못했습니다."

    kr_stocks_list = list(store["KR"].values())
    us_stocks_list = list(store["US"].values())

    payload_json = json.dumps({
        "KR": {
            "ok": True,
            "source": f"국내 전종목 스캐너 ({len(kr_stocks_list):,} / {len(kr_dir):,}개 스캔 완료)",
            "fetchedAt": store["updatedAt"],
            "verifiedDb": {"updatedAt": store["updatedAt"], "stocks": kr_stocks_list}
        },
        "US": {
            "ok": True,
            "source": f"미국 전종목 스캐너 ({len(us_stocks_list):,} / {len(us_dir):,}개 스캔 완료)",
            "fetchedAt": store["updatedAt"],
            "verifiedDb": {"updatedAt": store["updatedAt"], "stocks": us_stocks_list}
        },
        "DIR": kr_dir + us_dir,
        "SCAN_STATUS": {
            "running": store["running"],
            "krDone": len(kr_stocks_list),
            "krTotal": len(kr_dir),
            "usDone": len(us_stocks_list),
            "usTotal": len(us_dir)
        },
        "UPDATED_AT": store["updatedAt"],
        "OPEN": open_id,
        "LOOKUP_WARN": lookup_warn,
        "GEMINI_KEY": gemini_api_key
    }, ensure_ascii=False).replace("</", "<\\/")

    # =========================================================
    # 6. 프론트엔드 (안전한 JS 문자열 이스케이프 적용)
    # =========================================================
    full_html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>FitValue Investing — 국내·해외 전종목 5대 투자 대가 스캐너</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <script src="https://unpkg.com/lightweight-charts@4.2.3/dist/lightweight-charts.standalone.production.js"></script>
  <style>
    :root {{
      --bg-app: #F6F5F0; --bg-header: #F6F5F0; --bg-card: #FFFFFF; --bg-sub: #EFEDE6; --bg-hover: #E7E4DA;
      --border-main: #DCD8CC; --border-strong: #C5C0B2; --text-primary: #111827; --text-secondary: #374151; --text-muted: #6B7280;
      --accent-gold: #D97706; --accent-green: #059669; --accent-red: #DC2626; --accent-blue: #1D4ED8; --accent-purple: #7C3AED;
      --card-shadow: 0 2px 8px rgba(17, 24, 39, 0.04);
    }}
    body.theme-onyx {{
      --bg-app: #07090D; --bg-header: #07090D; --bg-card: #11151C; --bg-sub: #0B0E14; --bg-hover: #19202B;
      --border-main: #2A3241; --border-strong: #3B4659; --text-primary: #F8FAFC; --text-secondary: #CBD5E1; --text-muted: #94A3B8;
      --accent-gold: #F59E0B; --accent-green: #22C55E; --accent-red: #F43F5E; --accent-blue: #38BDF8; --accent-purple: #C084FC;
      --card-shadow: 0 4px 16px rgba(0, 0, 0, 0.45);
    }}
    html, body {{
      height: 100vh; margin: 0; padding: 0; overflow-y: auto; overflow-x: hidden;
      background-color: var(--bg-app); color: var(--text-primary);
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Noto Sans KR", sans-serif;
    }}
    .tabular-nums {{ font-variant-numeric: tabular-nums; }}
    .fv-header {{ background-color: var(--bg-header); border-bottom: 1px solid var(--border-main); }}
    .fv-card {{ background-color: var(--bg-card); border: 1px solid var(--border-main); box-shadow: var(--card-shadow); }}
    .fv-sub {{ background-color: var(--bg-sub); border: 1px solid var(--border-main); }}
    .fv-sticky-th {{
      position: sticky; top: 0; z-index: 30; background-color: var(--bg-sub);
      box-shadow: 0 2px 4px rgba(0, 0, 0, 0.06), inset 0 -1px 0 var(--border-strong);
    }}
    .fv-input {{ background-color: var(--bg-card); border: 1px solid var(--border-strong); color: var(--text-primary); }}
    .fv-row:hover {{ background-color: var(--bg-hover); }}
    .fv-text-main {{ color: var(--text-primary); }}
    .fv-text-sub {{ color: var(--text-secondary); }}
    .fv-text-muted {{ color: var(--text-muted); }}
    .fv-up {{ color: var(--accent-green); }}
    .fv-down {{ color: var(--accent-red); }}
    .fv-gold {{ color: var(--accent-gold); }}
    .fv-blue {{ color: var(--accent-blue); }}
    .fv-purple {{ color: var(--accent-purple); }}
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
        <button id="brand-home-btn" type="button" class="flex items-center gap-3 text-left group">
          <div class="w-9 h-9 rounded-xl bg-emerald-600 text-white flex items-center justify-center font-extrabold shadow-sm">FV</div>
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <span class="text-base sm:text-lg font-extrabold tracking-tight fv-text-main">FitValue <span class="fv-up">Investing</span></span>
              <span class="px-2 py-0.5 text-[10px] font-bold rounded-full bg-emerald-500/15 fv-up border border-emerald-500/35">● 국내·미국 전종목 풀스캔</span>
            </div>
            <p id="header-subtitle" class="text-[11px] fv-text-muted">윌리엄 오닐 · 피터 린치 · 마크 미너비니 · 제시 리버모어 · 켄 피셔 5대 투자대가 검증</p>
          </div>
        </button>
        <div class="flex flex-wrap items-center gap-2 shrink-0">
          <button id="theme-toggle-btn" type="button" data-action="toggle-theme" class="px-3 py-2 rounded-xl text-xs font-extrabold fv-card fv-text-main">🌙 다크(오닉스)</button>
          <button id="toggle-ai-btn" type="button" data-action="toggle-ai-drawer" class="px-3 py-2 rounded-xl text-xs font-extrabold bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm">✨ Gemini AI 질문</button>
          <button id="open-backtest-btn" type="button" data-action="open-portfolio-backtest" class="px-3 py-2 rounded-xl text-xs font-bold bg-amber-500/15 border border-amber-500/40 fv-gold">📊 백테스트</button>
          <button id="toggle-guide-btn" type="button" class="hidden sm:inline-flex px-3 py-2 rounded-xl text-xs font-semibold fv-card fv-text-sub">⚙ 5대 기준</button>
          <button id="scan-sync-btn" type="button" data-action="sync-scan" class="px-3 py-2 rounded-xl text-xs font-bold fv-card fv-blue">↻ 스캔반영 ({len(kr_stocks_list):,}/{len(kr_dir):,})</button>
        </div>
      </div>

      <div id="search-wrapper" class="relative">
        <div class="flex items-center gap-2">
          <div class="relative flex-1">
            <input id="global-search-input" type="text" autocomplete="off" placeholder="국내({len(kr_dir):,}개)·미국({len(us_dir):,}개) 전종목 검색 (한 글자만 쳐도 자동완성: 삼, 현, 아, 에이피알, 코닝, GLW...)" class="w-full px-4 py-2 text-sm rounded-xl fv-input focus:border-emerald-500 outline-none" />
          </div>
          <button id="search-submit-btn" type="button" class="px-4 py-2 rounded-xl text-xs sm:text-sm font-bold bg-emerald-600 hover:bg-emerald-500 text-white shrink-0 shadow-sm">정밀진단</button>
        </div>
        <div id="search-dropdown" class="hidden absolute left-0 right-0 mt-1.5 fv-card rounded-xl shadow-2xl overflow-hidden z-[90] max-h-80 overflow-y-auto"></div>
      </div>
    </div>
  </header>

  <main id="main-root" class="max-w-7xl mx-auto px-4 sm:px-6 py-4 space-y-4"></main>
  <div id="backtest-modal-root" style="display:none;" class="hidden fixed inset-0 z-[100] bg-black/65 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5 overflow-y-auto"></div>
  <div id="ai-drawer-root" style="display:none;" class="fixed top-0 right-0 bottom-0 z-[110] w-full sm:w-[450px] fv-card border-l border-indigo-500/40 shadow-2xl flex flex-col pb-12"></div>

  <script>
    (function () {{
      var savedTheme = "ivory", savedSlot5 = "fisher";
      try {{
        savedTheme = localStorage.getItem("fv_ui_theme") || "ivory";
        savedSlot5 = localStorage.getItem("fv_slot5_master") || "fisher";
      }} catch (e) {{}}

      var state = {{
        theme: savedTheme,
        slot5Master: savedSlot5 === "greenblatt" ? "greenblatt" : "fisher",
        market: "KR", selectedIndex: "ALL", filterMode: "COMBO", comboLogic: "AND", stageFilter: "ALL",
        comboSelected: {{ oneil: false, lynch: false, minervini: false, livermore: false, fisher: false, greenblatt: false }},
        minCrowns: 0, includeWarn: false, shortTrendMode: false,
        sortKey: "passCount", sortDir: "desc", visibleLimit: 200,
        selectedStock: null, showGuide: false,
        stocksByMarket: {{
          KR: (window.__MS_DATA__.KR && window.__MS_DATA__.KR.verifiedDb && window.__MS_DATA__.KR.verifiedDb.stocks) || [],
          US: (window.__MS_DATA__.US && window.__MS_DATA__.US.verifiedDb && window.__MS_DATA__.US.verifiedDb.stocks) || []
        }},
        metaByMarket: {{ KR: window.__MS_DATA__.KR || {{}}, US: window.__MS_DATA__.US || {{}} }},
        ai: {{
          open: false,
          apiKey: window.__MS_DATA__.GEMINI_KEY || localStorage.getItem("fv_gemini_key") || "",
          forceResearch: false, input: "", loading: false,
          messages: [{{ role: "assistant", text: "안녕하세요! FitValue Investing 실전 트레이딩 AI 애널리스트입니다.\\n\\n• 종목을 선택한 뒤 '들어가도 될까?', '손절가와 타점은?', '급등 이유 알려줘'처럼 질문해 보세요." }}]
        }},
        backtest: {{ open: false, mode: "PORTFOLIO", market: "KR", strategyKey: "CROWN3", sampleLimit: 20, ticker: "", selectedMaster: "fisher", error: "", result: null }}
      }};

      function getActiveMasterKeys() {{ return ["oneil", "lynch", "minervini", "livermore", state.slot5Master]; }}
      function getDynamicPassCount(stock) {{
        var st = stock.statuses || {{}}, keys = getActiveMasterKeys(), cnt = 0;
        for (var i = 0; i < keys.length; i++) if (st[keys[i]] === "PASS") cnt++;
        return cnt;
      }}
      function getDynamicPipelineStage(stock) {{
        var st = stock.statuses || {{}}, keys = getActiveMasterKeys(), stg = 0;
        for (var i = 0; i < keys.length; i++) {{ if (st[keys[i]] === "PASS") stg = i + 1; else break; }}
        return stg;
      }}
      function applyTheme(themeName) {{
        state.theme = themeName === "onyx" ? "onyx" : "ivory";
        if (state.theme === "onyx") document.body.classList.add("theme-onyx");
        else document.body.classList.remove("theme-onyx");
        var btn = document.getElementById("theme-toggle-btn");
        if (btn) btn.innerHTML = state.theme === "onyx" ? "☀️ 아이보리" : "🌙 다크(오닉스)";
        try {{ localStorage.setItem("fv_ui_theme", state.theme); }} catch (e) {{}}
      }}
      applyTheme(state.theme);

      function isNum(v) {{ return typeof v === "number" && isFinite(v); }}
      function esc(v) {{ return String(v == null ? "" : v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }}
      function fmtPrice(v, market) {{
        if (!isNum(v)) return "N/A";
        return market === "KR" ? (Math.round(v).toLocaleString() + "원") : ("$" + v.toLocaleString(undefined, {{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}));
      }}
      function fmtPct(v, showPlus) {{
        if (!isNum(v)) return "N/A";
        return (showPlus && v > 0 ? "+" : "") + v.toFixed(1) + "%";
      }}

      function isShortTermTrendMomentum(s) {{
        var st = s.statuses || {{}};
        var trendOk = (st.minervini === "PASS" || st.minervini === "WARN") && (s.price > s.ma50);
        var pivotVolOk = (st.livermore === "PASS" || st.livermore === "WARN") && (s.volRatio >= 1.2) && (s.pivotGapPct >= -3.0 && s.pivotGapPct <= 12.0);
        var intradayAlive = isNum(s.changePct) && s.changePct >= 0.5;
        return trendOk && pivotVolOk && intradayAlive;
      }}

      function selectStockInstant(stockObj) {{
        if (!stockObj) return;
        state.market = stockObj.market;
        state.selectedStock = stockObj;
        renderMain();
        window.scrollTo({{ top: 0, behavior: "smooth" }});
        if (state.ai.open) renderAiDrawer();
      }}

      function openStockByTickerOrQuery(tickerOrQuery, mktHint, nameHint) {{
        var q = String(tickerOrQuery || "").trim();
        if (!q) return;
        var dd = document.getElementById("search-dropdown");
        if (dd) dd.classList.add("hidden");
        var up = q.toUpperCase();
        var loadedAll = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
        var hit = loadedAll.find(function (x) {{ return x.ticker.toUpperCase() === up || x.name.toUpperCase() === up; }});
        if (hit) {{
          selectStockInstant(hit);
          return;
        }}
        try {{
          var targetUrl = new URL(window.parent.location.href);
          targetUrl.searchParams.set("q", q);
          window.parent.location.href = targetUrl.toString();
        }} catch (err) {{
          window.location.href = "?q=" + encodeURIComponent(q);
        }}
      }}

      function renderMetricCardWithTooltip(opts) {{
        var fitCls = opts.fitType === "GOOD" ? "fv-up" : (opts.fitType === "WARN" ? "fv-gold" : "fv-down");
        return "<div class=\\"group relative fv-card hover:border-indigo-500/60 rounded-xl p-3 cursor-help flex flex-col justify-between\\">" +
          "<div class=\\"flex items-center justify-between gap-1\\"><span class=\\"text-[10px] whitespace-nowrap truncate " + (opts.titleCls || "fv-text-muted") + "\\">" + esc(opts.title) + "</span><span class=\\"text-[10px] fv-text-muted shrink-0\\">ⓘ</span></div>" +
          "<div class=\\"font-bold mt-1 whitespace-nowrap truncate " + (opts.valCls || "fv-text-main") + "\\">" + esc(opts.displayVal) + "</div>" +
          "<div class=\\"hidden group-hover:block absolute left-1/2 -translate-x-1/2 top-full mt-2 w-60 p-3 rounded-xl fv-card border-2 border-indigo-500/70 shadow-2xl z-[80] text-[11px] leading-relaxed pointer-events-none whitespace-normal\\">" +
          "<div class=\\"font-extrabold fv-text-main border-b border-[var(--border-main)] pb-1 mb-1.5\\">" + esc(opts.tipHeader) + "</div>" +
          "<div class=\\"fv-text-sub\\">• " + esc(opts.tipCompare) + "</div>" +
          "<div class=\\"mt-1 font-extrabold " + fitCls + "\\">" + esc(opts.tipVerdict) + "</div>" +
          "</div></div>";
      }}

      function buildMetricCardsHtml(stock) {{
        var cards = [];
        var pbrTxt = isNum(stock.pbr) ? stock.pbr.toFixed(2) : "N/A";
        var perValid = stock.per > 0, perGood = perValid && stock.per <= 20;
        cards.push(renderMetricCardWithTooltip({{
          title: "PER / PBR", displayVal: (perValid ? stock.per.toFixed(1) : "N/A") + " / " + pbrTxt,
          tipHeader: "PER " + (perValid ? stock.per.toFixed(1) + "배" : "N/A") + " · PBR " + pbrTxt,
          tipCompare: perValid ? ("가치주 기준(PER ≤20배) 대비 " + (stock.per <= 20 ? "낮음" : "높음")) : "이익 데이터 없음",
          fitType: perGood ? "GOOD" : (perValid ? "WARN" : "BAD"), tipVerdict: perGood ? "● 밸류에이션 매력 높음" : "▲ 성장프리미엄 확인"
        }}));

        if (state.slot5Master === "greenblatt") {{
          var eyGood = stock.earningsYield >= 8.0 && stock.roic >= 15.0;
          cards.push(renderMetricCardWithTooltip({{
            title: "EY / ROIC", titleCls: "fv-purple font-bold", valCls: "fv-purple",
            displayVal: fmtPct(stock.earningsYield, false) + " / " + fmtPct(stock.roic, false),
            tipHeader: "마법공식 · EY " + fmtPct(stock.earningsYield, false) + " · ROIC " + fmtPct(stock.roic, false),
            tipCompare: "그린블라트 기준(EY ≥8%, ROIC ≥15%)",
            fitType: eyGood ? "GOOD" : "BAD", tipVerdict: eyGood ? "● 마법공식 적합" : "✕ 기준 미달"
          }}));
        }} else {{
          var psrValid = stock.psr > 0, psrGood = psrValid && stock.psr <= 1.5;
          cards.push(renderMetricCardWithTooltip({{
            title: "PSR (피셔)", titleCls: "fv-purple font-bold", valCls: "fv-purple",
            displayVal: psrValid ? (stock.psr.toFixed(2) + "배") : "N/A",
            tipHeader: "PSR (피셔) : " + (psrValid ? stock.psr.toFixed(2) + "배" : "N/A"),
            tipCompare: "켄 피셔 기준(≤1.5배)",
            fitType: psrGood ? "GOOD" : "BAD", tipVerdict: psrGood ? "● 켄 피셔 적합" : "✕ 기준 초과"
          }}));
        }}

        var pegyValid = isNum(stock.pegy) && stock.pegy > 0 && stock.pegy < 50, pegyGood = pegyValid && stock.pegy <= 1.0;
        cards.push(renderMetricCardWithTooltip({{
          title: "PEGY / 배당", displayVal: (pegyValid ? stock.pegy.toFixed(2) : "N/A") + " / " + fmtPct(stock.divYield, false),
          tipHeader: "PEGY " + (pegyValid ? stock.pegy.toFixed(2) : "N/A"),
          tipCompare: "피터 린치 기준(≤1.0)",
          fitType: pegyGood ? "GOOD" : "BAD", tipVerdict: pegyGood ? "● 피터 린치 적합" : "✕ 기준 미달"
        }}));

        var roeGood = stock.roe >= 17 && isNum(stock.debtRatio) && stock.debtRatio <= 80;
        cards.push(renderMetricCardWithTooltip({{
          title: "ROE / 부채비율", displayVal: fmtPct(stock.roe, false) + " / " + fmtPct(stock.debtRatio, false),
          tipHeader: "ROE " + fmtPct(stock.roe, false) + " · 부채 " + fmtPct(stock.debtRatio, false),
          tipCompare: "ROE ≥17% · 부채 ≤80%",
          fitType: roeGood ? "GOOD" : "BAD", tipVerdict: roeGood ? "● 수익성·안정성 적합" : "✕ 기준 미달"
        }}));

        var rsGood = stock.rsRating >= 80;
        cards.push(renderMetricCardWithTooltip({{
          title: "RS 상대강도", valCls: rsGood ? "fv-up" : "fv-text-main", displayVal: Math.round(stock.rsRating) + "점",
          tipHeader: "RS 상대강도 : " + Math.round(stock.rsRating) + "점",
          tipCompare: "오닐 주도주 기준(≥80점)",
          fitType: rsGood ? "GOOD" : "BAD", tipVerdict: rsGood ? "● 주도주 모멘텀 적합" : "✕ 상대 약세"
        }}));

        var above50 = stock.price > stock.ma50;
        cards.push(renderMetricCardWithTooltip({{
          title: "50일선", displayVal: fmtPrice(stock.ma50, stock.market),
          tipHeader: "50일 이평선 : " + fmtPrice(stock.ma50, stock.market),
          tipCompare: above50 ? "50일선 위 지지" : "50일선 하회",
          fitType: above50 ? "GOOD" : "BAD", tipVerdict: above50 ? "● 중기 추세 양호" : "✕ 추세 이탈"
        }}));

        var above150 = stock.price > stock.ma150 && stock.ma50 > stock.ma150;
        cards.push(renderMetricCardWithTooltip({{
          title: "150일선", displayVal: fmtPrice(stock.ma150, stock.market),
          tipHeader: "150일 이평선 : " + fmtPrice(stock.ma150, stock.market),
          tipCompare: above150 ? "정배열 충족" : "역배열",
          fitType: above150 ? "GOOD" : "BAD", tipVerdict: above150 ? "● 상승 추세 적합" : "✕ 미충족"
        }}));

        var above200 = stock.price > stock.ma200 && stock.ma200Slope > 0;
        cards.push(renderMetricCardWithTooltip({{
          title: "200일선", displayVal: fmtPrice(stock.ma200, stock.market),
          tipHeader: "200일 이평선 : " + fmtPrice(stock.ma200, stock.market),
          tipCompare: "괴리 " + fmtPct(stock.ma200GapPct, true),
          fitType: above200 ? "GOOD" : "BAD", tipVerdict: above200 ? "● 장기 상승 추세" : "✕ 장기 추세 미달"
        }}));

        var highGood = (stock.price >= stock.high52w * 0.75) && (stock.price >= stock.low52w * 1.25);
        cards.push(renderMetricCardWithTooltip({{
          title: "52주 고 / 저", displayVal: fmtPrice(stock.high52w, stock.market) + " / " + fmtPrice(stock.low52w, stock.market),
          tipHeader: "52주 최고/최저",
          tipCompare: "신고가 영역 여부",
          fitType: highGood ? "GOOD" : "BAD", tipVerdict: highGood ? "● 신고가 근접 양호" : "✕ 낙폭 과다/바닥권"
        }}));

        return cards.join("\\n");
      }}

      function buildLiveContextSummary() {{
        var all = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
        var lines = ["[5대 투자대가 기준] 1.오닐(EPS≥25%, 매출≥15%, ROE≥17%, RS≥80) | 2.린치(PEGY≤1.0, 부채≤80%) | 3.미너비니(정배열 50>150>200) | 4.리버모어(피벗 돌파, 거래량≥1.5x) | 5.피셔(PSR≤1.5)/그린블라트(EY≥8%, ROIC≥15%)"];
        if (state.selectedStock) {{
          var s = state.selectedStock;
          var stop8 = s.market === "KR" ? Math.round(s.price * 0.92).toLocaleString() + "원" : "$" + (s.price * 0.92).toFixed(2);
          var stop10 = s.market === "KR" ? Math.round(s.price * 0.90).toLocaleString() + "원" : "$" + (s.price * 0.90).toFixed(2);
          lines.push("[선택 종목] " + s.name + "(" + s.ticker + "," + s.market + "): 현재가=" + fmtPrice(s.price, s.market) + ", 전일대비=" + fmtPct(s.changePct, true) + ", 6일등락=" + fmtPct(s.ret6d, true) + ", 20일등락=" + fmtPct(s.ret20d, true) + ", 관왕=" + getDynamicPassCount(s) + "/5 " + JSON.stringify(s.statuses) + ", PER=" + s.per + ", PBR=" + s.pbr + ", PSR=" + s.psr + ", ROE=" + s.roe + "%, 부채=" + s.debtRatio + "%, RS=" + Math.round(s.rsRating) + ", 50일선=" + fmtPrice(s.ma50, s.market) + ", 200일선=" + fmtPrice(s.ma200, s.market) + "(괴리 " + fmtPct(s.ma200GapPct, true) + "), 거래량배수=" + s.volRatio + "x, 오닐손절(-8%)=" + stop8 + ", 리버모어손절(-10%)=" + stop10);
        }}
        var topSorted = all.slice().sort(function(a, b) {{ return getDynamicPassCount(b) - getDynamicPassCount(a); }}).slice(0, 60);
        for (var i = 0; i < topSorted.length; i++) {{
          var x = topSorted[i];
          lines.push("- " + x.name + "(" + x.ticker + "): " + getDynamicPassCount(x) + "/5관왕, 현재가 " + x.price + ", 등락 " + x.changePct + "%, RS " + Math.round(x.rsRating));
        }}
        return lines.join("\\n");
      }}

      async function askGeminiAI(questionText) {{
        var q = String(questionText || "").trim();
        if (!q || state.ai.loading) return;
        var key = String(state.ai.apiKey || "").trim();
        if (!key) {{
          state.ai.messages.push({{ role: "user", text: q }}, {{ role: "assistant", text: "⚠ Gemini API 키가 설정되지 않았습니다." }});
          state.ai.input = ""; renderAiDrawer(); return;
        }}
        state.ai.messages.push({{ role: "user", text: q }});
        state.ai.input = ""; state.ai.loading = true; renderAiDrawer();

        var sysPrompt = "당신은 월스트리트 및 여의도 프랍 트레이딩 데스크 출신의 수석 퀀트·매매 전략 애널리스트입니다. 서론이나 교과서적 양비론 없이 현재가, 단기 급등폭(6일/20일), 50일선·200일선 이격도, PER·PSR 밸류에이션, 구체적 진입 타점과 손절 가격(원/$)을 직설적으로 분석하세요.\\n\\n" + buildLiveContextSummary();
        var contents = state.ai.messages.filter(function (m) {{ return !m.isError; }}).slice(-6).map(function (m) {{
          return {{ role: m.role === "user" ? "user" : "model", parts: [{{ text: m.raw || m.text }}] }};
        }});
        while (contents.length && contents[0].role !== "user") contents.shift();

        var models = ["gemini-2.5-flash", "gemini-3.5-flash-lite", "gemini-3-flash-preview"];
        var errors = [], reply = "", usedModel = "";
        for (var i = 0; i < models.length && !reply; i++) {{
          try {{
            var res = await _origFetch("https://generativelanguage.googleapis.com/v1beta/models/" + models[i] + ":generateContent", {{
              method: "POST",
              headers: {{ "Content-Type": "application/json", "x-goog-api-key": key }},
              body: JSON.stringify({{ systemInstruction: {{ parts: [{{ text: sysPrompt }}] }}, contents: contents, generationConfig: {{ temperature: 0.3, maxOutputTokens: 4096 }} }})
            }});
            var data = await res.json();
            if (!res.ok) {{ errors.push(models[i] + ": " + res.status + " " + ((data.error && data.error.message) || "")); continue; }}
            var cand = (data.candidates && data.candidates[0]) || {{}};
            reply = ((cand.content && cand.content.parts) || []).filter(function (x) {{ return !x.thought; }}).map(function (x) {{ return x.text || ""; }}).join("");
            if (reply) usedModel = models[i];
          }} catch (err) {{ errors.push(models[i] + ": " + String(err.message || err)); }}
        }}

        if (reply) state.ai.messages.push({{ role: "assistant", text: reply + "\\n\\n— " + usedModel, raw: reply }});
        else state.ai.messages.push({{ role: "assistant", isError: true, text: "⚠ API 호출 오류\\n" + errors.join("\\n") }});
        state.ai.loading = false; renderAiDrawer();
      }}

      function formatAiMarkdown(txt) {{ return esc(txt).replace(/\\*\\*(.+?)\\*\\*/g, "<strong class=\\"fv-text-main font-extrabold\\">$1</strong>").replace(/\\n/g, "<br>"); }}

      function renderAiDrawer() {{
        var root = document.getElementById("ai-drawer-root");
        if (!root) return;
        if (!state.ai.open) {{ root.style.display = "none"; root.innerHTML = ""; return; }}
        root.style.display = "flex";
        var html = [];
        html.push("<div class=\\"px-4 py-3 border-b border-[var(--border-main)] fv-sub flex items-center justify-between shrink-0\\"><div><div class=\\"text-sm font-extrabold fv-text-main\\">✨ Gemini 실전 트레이딩 애널리스트</div><div class=\\"text-[11px] text-indigo-500 font-semibold\\">" + (state.selectedStock ? ("선택: " + esc(state.selectedStock.name)) : "종목 선택 후 타점·손절가 질문") + "</div></div><button type=\\"button\\" data-action=\\"close-ai-drawer\\" class=\\"px-2.5 py-1 rounded-lg text-xs font-bold fv-card fv-text-sub\\">✕ 닫기</button></div>");
        if (!state.ai.apiKey) {{
          html.push("<div class=\\"px-4 py-2 bg-amber-500/15 border-b border-amber-500/30 flex items-center gap-2 shrink-0\\"><input type=\\"password\\" data-action=\\"ai-key-input\\" placeholder=\\"Gemini API Key 입력 후 저장\\" class=\\"flex-1 px-2.5 py-1.5 rounded-lg fv-input text-xs outline-none\\" /><button type=\\"button\\" data-action=\\"save-ai-key\\" class=\\"px-3 py-1.5 rounded-lg bg-amber-500 text-white text-xs font-extrabold\\">저장</button></div>");
        }}
        var quickPrompts = state.selectedStock
          ? [state.selectedStock.name + " 지금 들어가도 될까? 과열도·손절가·타점 분석해줘", state.selectedStock.name + "의 5대 대가 통과·탈락 사유는?", "오늘 단기추세추종 추천 종목 알려줘"]
          : ["오늘 단기추세추종으로 바로 매매할 종목과 손절가 알려줘", "현재 3관왕 이상 주도주 핵심 비교해줘"];
        html.push("<div class=\\"px-3.5 py-2 border-b border-[var(--border-main)] fv-sub flex flex-wrap gap-1.5 shrink-0\\">");
        for (var qp = 0; qp < quickPrompts.length; qp++) html.push("<button type=\\"button\\" data-action=\\"ai-quick-ask\\" data-q=\\"" + esc(quickPrompts[qp]) + "\\" class=\\"px-2.5 py-1 rounded-lg text-[11px] fv-card fv-text-sub text-left\\">💬 " + esc(quickPrompts[qp]) + "</button>");
        html.push("</div>");
        html.push("<div id=\\"ai-chat-scroll\\" class=\\"flex-1 p-3.5 overflow-y-auto space-y-2.5 text-xs leading-relaxed min-h-0\\">");
        for (var m = 0; m < state.ai.messages.length; m++) {{
          var msg = state.ai.messages[m];
          if (msg.role === "user") html.push("<div class=\\"flex justify-end\\"><div class=\\"max-w-[85%] bg-indigo-600 text-white px-3.5 py-2 rounded-2xl\\">" + esc(msg.text) + "</div></div>");
          else html.push("<div class=\\"flex justify-start\\"><div class=\\"max-w-[92%] fv-sub fv-text-main px-3.5 py-2.5 rounded-2xl\\">" + formatAiMarkdown(msg.text) + "</div></div>");
        }}
        if (state.ai.loading) html.push("<div class=\\"flex justify-start\\"><div class=\\"fv-sub text-indigo-500 px-3.5 py-2 rounded-2xl font-bold\\">⏳ 정밀 분석 중입니다...</div></div>");
        html.push("</div>");
        html.push("<div class=\\"p-3 border-t border-[var(--border-main)] fv-sub flex items-center gap-2 shrink-0\\"><input id=\\"ai-chat-input\\" type=\\"text\\" value=\\"" + esc(state.ai.input) + "\\" placeholder=\\"질문을 입력하세요...\\" class=\\"flex-1 px-3.5 py-2.5 rounded-xl fv-input text-xs outline-none\\" /><button type=\\"button\\" data-action=\\"ai-send-btn\\" class=\\"px-4 py-2.5 rounded-xl bg-indigo-600 text-white text-xs font-extrabold shrink-0\\">질문</button></div>");
        root.innerHTML = html.join("\\n");
        var sc = document.getElementById("ai-chat-scroll"); if (sc) sc.scrollTop = sc.scrollHeight;
      }}

      function getMasterAvatarSvg(id, sizeCls) {{
        var cls = sizeCls || "w-10 h-10";
        var colors = {{ oneil: "#064E3B", lynch: "#451A03", minervini: "#172554", livermore: "#4C0519", greenblatt: "#115E59", fisher: "#2E1065" }};
        var labels = {{ oneil: "오닐", lynch: "린치", minervini: "미너", livermore: "리버", greenblatt: "그린", fisher: "피셔" }};
        return "<div class=\\"" + cls + " rounded-full shrink-0 flex items-center justify-center text-white text-[11px] font-extrabold\\" style=\\"background:" + (colors[id] || "#1E293B") + "\\">" + (labels[id] || "FV") + "</div>";
      }}

      function buildEvaluations(s) {{
        var st = s.statuses || {{}};
        var slot5Card = state.slot5Master === "greenblatt"
          ? {{ id: "greenblatt", step: 5, master: "조엘 그린블라트", role: "MAGIC FORMULA", status: st.greenblatt || "FAIL", checks: [{{ label: "EY (≥8.0%)", val: fmtPct(s.earningsYield, false), ok: s.earningsYield >= 8.0 }}, {{ label: "ROIC (≥15.0%)", val: fmtPct(s.roic, false), ok: s.roic >= 15.0 }}] }}
          : {{ id: "fisher", step: 5, master: "켄 피셔", role: "PSR · 슈퍼스톡스", status: st.fisher || "FAIL", checks: [{{ label: "PSR (≤1.5배)", val: s.psr > 0 ? s.psr.toFixed(2) + "배" : "N/A", ok: (s.psr > 0 && s.psr <= 1.5) }}, {{ label: "200일선 괴리 (≥-10%)", val: fmtPct(s.ma200GapPct, true), ok: s.ma200GapPct >= -10 }}] }};
        return [
          {{ id: "oneil", step: 1, master: "윌리엄 오닐", role: "CAN SLIM", status: st.oneil, checks: [{{ label: "EPS 성장률 (≥25%)", val: fmtPct(s.epsGrowthQ, true), ok: s.epsGrowthQ >= 25 }}, {{ label: "ROE (≥17%)", val: fmtPct(s.roe, false), ok: s.roe >= 17 }}, {{ label: "RS (≥80)", val: String(Math.round(s.rsRating)), ok: s.rsRating >= 80 }}] }},
          {{ id: "lynch", step: 2, master: "피터 린치", role: "GARP", status: st.lynch, checks: [{{ label: "PEGY (≤1.0)", val: isNum(s.pegy) && s.pegy < 50 ? s.pegy.toFixed(2) : "N/A", ok: (s.pegy > 0 && s.pegy <= 1.0) }}, {{ label: "부채비율 (≤80%)", val: fmtPct(s.debtRatio, false), ok: isNum(s.debtRatio) && s.debtRatio <= 80 }}] }},
          {{ id: "minervini", step: 3, master: "마크 미너비니", role: "SEPA", status: st.minervini, checks: [{{ label: "트렌드 8원칙", val: s.trendScore + " / 8", ok: s.trendScore >= 7 }}, {{ label: "정배열 (50>150>200)", val: (s.ma50 > s.ma150 && s.ma150 > s.ma200) ? "정배열" : "미충족", ok: (s.ma50 > s.ma150 && s.ma150 > s.ma200) }}] }},
          {{ id: "livermore", step: 4, master: "제시 리버모어", role: "PIVOT", status: st.livermore, checks: [{{ label: "피벗 괴리 (-2~+10%)", val: fmtPct(s.pivotGapPct, true), ok: (s.pivotGapPct >= -2 && s.pivotGapPct <= 10) }}, {{ label: "거래량 배수 (≥1.5x)", val: s.volRatio.toFixed(2) + "x", ok: s.volRatio >= 1.5 }}] }},
          slot5Card
        ];
      }}

      function renderStatusPill(status) {{
        if (status === "PASS") return "<span class=\\"px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-500/20 fv-up border border-emerald-500/40\\">● 통과</span>";
        if (status === "WARN") return "<span class=\\"px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-amber-500/20 fv-gold border border-amber-500/40\\">▲ 임박</span>";
        return "<span class=\\"px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-rose-500/15 fv-down border border-rose-500/35\\">✕ 탈락</span>";
      }}

      function renderMiniDot(status, label) {{
        var cls = status === "PASS" ? "bg-emerald-500/20 fv-up border-emerald-500/45" : status === "WARN" ? "bg-amber-500/20 fv-gold border-amber-500/40" : "bg-rose-500/10 fv-down border-rose-500/30";
        return "<span class=\\"inline-flex items-center justify-center w-5 h-5 rounded-md text-[10px] font-extrabold border " + cls + "\\">" + label + "</span>";
      }}

      function getIndexScoped(stocks) {{
        return state.selectedIndex === "ALL" ? stocks : stocks.filter(function (s) {{ return Array.isArray(s.indices) && s.indices.indexOf(state.selectedIndex) !== -1; }});
      }}

      function countComboMatches(marketStocks, keys) {{
        return getIndexScoped(marketStocks).filter(function (s) {{
          for (var i = 0; i < keys.length; i++) {{
            var st = s.statuses ? s.statuses[keys[i]] : "NO_DATA";
            if (!(st === "PASS" || (state.includeWarn && st === "WARN"))) return false;
          }}
          return true;
        }}).length;
      }}

      function getFilteredStocks(marketStocks) {{
        var activeKeysAll = getActiveMasterKeys();
        var list = getIndexScoped(marketStocks).filter(function (s) {{
          if (state.shortTrendMode) return isShortTermTrendMomentum(s);
          if (state.filterMode === "PIPELINE") {{
            var stg = Number(state.stageFilter || 0);
            return stg > 0 ? (getDynamicPipelineStage(s) >= stg) : true;
          }}
          if (state.minCrowns > 0) return getDynamicPassCount(s) >= state.minCrowns;
          var activeSelected = activeKeysAll.filter(function (k) {{ return Boolean(state.comboSelected[k]); }});
          if (activeSelected.length === 0) return true;
          return state.comboLogic === "OR"
            ? activeSelected.some(function (k) {{ var st = s.statuses ? s.statuses[k] : "NO_DATA"; return st === "PASS" || (state.includeWarn && st === "WARN"); }})
            : activeSelected.every(function (k) {{ var st = s.statuses ? s.statuses[k] : "NO_DATA"; return st === "PASS" || (state.includeWarn && st === "WARN"); }});
        }});
        var dir = state.sortDir === "asc" ? 1 : -1, key = state.sortKey || "passCount";
        list.sort(function (a, b) {{
          if (key === "name") return String(a.name || "").localeCompare(String(b.name || "")) * dir;
          var va = key === "passCount" ? getDynamicPassCount(a) : (isNum(a[key]) ? a[key] : (dir === 1 ? 1e15 : -1e15));
          var vb = key === "passCount" ? getDynamicPassCount(b) : (isNum(b[key]) ? b[key] : (dir === 1 ? 1e15 : -1e15));
          return (va - vb) * dir;
        }});
        return list;
      }}

      var chartInstance = null;
      function calcSmaLine(bars, period) {{
        var out = [], sum = 0;
        for (var i = 0; i < bars.length; i++) {{
          sum += bars[i].close;
          if (i >= period) sum -= bars[i - period].close;
          if (i >= period - 1) out.push({{ time: bars[i].date, value: sum / period }});
        }}
        return out;
      }}

      function mountLightweightChart(stock) {{
        var box = document.getElementById("lw_chart_box");
        if (!box || !stock || !window.LightweightCharts) return;
        if (chartInstance) {{ try {{ chartInstance.remove(); }} catch (e) {{}} chartInstance = null; }}
        var bars = (stock.bars && stock.bars.length > 0) ? stock.bars : [];
        if (bars.length === 0) {{ box.textContent = "차트 데이터가 없습니다."; return; }}
        box.textContent = "";
        var isKR = stock.market === "KR", isOnyx = state.theme === "onyx";
        var chart = window.LightweightCharts.createChart(box, {{
          autoSize: true,
          layout: {{ background: {{ type: "solid", color: isOnyx ? "#07090D" : "#FFFFFF" }}, textColor: isOnyx ? "#94A3B8" : "#374151", fontSize: 11 }},
          grid: {{ vertLines: {{ color: isOnyx ? "rgba(42,50,65,0.55)" : "rgba(220,216,204,0.65)" }}, horzLines: {{ color: isOnyx ? "rgba(42,50,65,0.55)" : "rgba(220,216,204,0.65)" }} }},
          rightPriceScale: {{ borderColor: isOnyx ? "#2A3241" : "#DCD8CC" }}, timeScale: {{ borderColor: isOnyx ? "#2A3241" : "#DCD8CC" }},
          localization: {{ locale: isKR ? "ko-KR" : "en-US", priceFormatter: function (p) {{ return isKR ? Math.round(p).toLocaleString("ko-KR") : "$" + p.toFixed(2); }} }}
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
        var maDefs = [[50, "#D97706"], [150, "#7C3AED"], [200, "#059669"]];
        for (var m = 0; m < maDefs.length; m++) {{
          var line = chart.addLineSeries({{ color: maDefs[m][1], lineWidth: 1.8, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }});
          line.setData(calcSmaLine(bars, maDefs[m][0]));
        }}
        chart.timeScale().setVisibleLogicalRange({{ from: Math.max(0, bars.length - 220), to: bars.length + 3 }});
      }}

      function renderDetailView(stock) {{
        var evals = buildEvaluations(stock), passNow = getDynamicPassCount(stock);
        var tvSym = (stock.market === "KR" ? "KRX:" : (stock.exchange + ":")) + stock.ticker;
        var html = ["<div class=\\"space-y-4\\">"];
        html.push("  <div class=\\"flex flex-wrap items-center justify-between gap-3 fv-card rounded-2xl p-4 sm:p-5\\">");
        html.push("    <div class=\\"space-y-1\\">");
        html.push("      <div class=\\"flex flex-wrap items-center gap-2\\">");
        html.push("        <button type=\\"button\\" data-action=\\"back-to-list\\" class=\\"px-3 py-1 rounded-lg text-xs font-bold fv-sub fv-text-sub\\">← 목록으로</button>");
        html.push("        <span class=\\"px-2 py-0.5 rounded-md text-[11px] font-bold bg-blue-500/15 fv-blue\\">" + esc(stock.market) + " · " + esc(stock.ticker) + "</span>");
        html.push("        <span class=\\"px-2 py-0.5 rounded-md text-[11px] font-bold bg-emerald-500/15 fv-up\\">" + passNow + "/5 관왕</span>");
        html.push("      </div>");
        html.push("      <h2 class=\\"text-xl sm:text-2xl font-extrabold fv-text-main\\">" + esc(stock.name) + "</h2>");
        html.push("    </div>");
        html.push("    <div class=\\"flex items-center gap-3\\">");
        html.push("      <div class=\\"text-right tabular-nums mr-1\\"><div class=\\"text-2xl font-extrabold fv-text-main\\">" + fmtPrice(stock.price, stock.market) + "</div><div class=\\"text-xs font-bold " + (isNum(stock.changePct) && stock.changePct >= 0 ? "fv-up" : "fv-down") + "\\">" + fmtPct(stock.changePct, true) + "</div></div>");
        html.push("      <button type=\\"button\\" data-action=\\"ask-ai-about-stock\\" class=\\"px-3.5 py-2.5 rounded-xl text-xs font-extrabold bg-indigo-600 text-white\\">✨ AI 분석 질문</button>");
        html.push("    </div>");
        html.push("  </div>");
        html.push("  <div class=\\"grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-9 gap-2 text-xs tabular-nums\\">" + buildMetricCardsHtml(stock) + "</div>");
        html.push("  <section class=\\"fv-card rounded-2xl overflow-hidden\\">");
        html.push("    <div class=\\"px-4 py-3 border-b border-[var(--border-main)] flex items-center justify-between text-xs\\"><span class=\\"font-extrabold fv-text-main\\">📈 일봉 차트 (" + esc(tvSym) + ")</span></div>");
        html.push("    <div class=\\"w-full h-[380px] relative\\"><div id=\\"lw_chart_box\\" class=\\"w-full h-full flex items-center justify-center text-xs fv-text-muted\\">일봉 차트 불러오는 중…</div></div>");
        html.push("  </section>");
        html.push("  <div class=\\"grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4\\">");
        for (var ei = 0; ei < evals.length; ei++) {{
          var ev = evals[ei];
          html.push("    <article class=\\"fv-card rounded-2xl p-4 space-y-2\\"><div class=\\"flex items-center justify-between\\"><div class=\\"flex items-center gap-2\\">" + getMasterAvatarSvg(ev.id, "w-9 h-9") + "<div><div class=\\"text-[11px] fv-blue font-bold\\">" + esc(ev.role) + "</div><div class=\\"font-extrabold fv-text-main\\">" + esc(ev.master) + "</div></div></div>" + renderStatusPill(ev.status) + "</div>");
          for (var ci = 0; ci < ev.checks.length; ci++) {{
            var chk = ev.checks[ci];
            html.push("      <div class=\\"flex justify-between text-xs fv-sub px-3 py-1.5 rounded-lg\\"><span>" + esc(chk.label) + "</span><span class=\\"font-bold\\">" + esc(chk.val) + "</span></div>");
          }}
          html.push("    </article>");
        }}
        html.push("  </div></div>");
        return html.join("\\n");
      }}

      function executeBacktest() {{
        var bt = state.backtest;
        var allStocks = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
        var targets = [];
        if (bt.mode === "SINGLE") {{
          var tk = String(bt.ticker || "").trim().toUpperCase();
          var hit = allStocks.find(function (x) {{ return x.ticker.toUpperCase() === tk || x.name.toUpperCase() === tk; }});
          if (!hit) {{ bt.error = "스캔 목록에 없는 종목입니다."; renderBacktestModal(); return; }}
          targets = [hit];
        }} else {{
          targets = getFilteredStocks(state.stocksByMarket[bt.market] || []).slice(0, 20);
        }}
        if (!targets.length) {{ bt.error = "대상 종목이 0개입니다."; renderBacktestModal(); return; }}
        var avgRet = targets.reduce(function(acc, x) {{ return acc + (x.ret20d || 0); }}, 0) / targets.length;
        bt.result = {{ count: targets.length, avg20d: avgRet }};
        renderBacktestModal();
      }}

      function renderBacktestModal() {{
        var root = document.getElementById("backtest-modal-root");
        if (!root) return;
        var bt = state.backtest;
        if (!bt.open) {{ root.classList.add("hidden"); root.style.display = "none"; return; }}
        root.classList.remove("hidden"); root.style.display = "flex";
        var html = ["<div class=\\"w-full max-w-2xl fv-card rounded-2xl p-5 space-y-4\\">"];
        html.push("<div class=\\"flex justify-between items-center\\"><h2 class=\\"font-extrabold fv-text-main\\">📊 선택 종목군 단기 모멘텀 요약 백테스트</h2><button type=\\"button\\" data-action=\\"close-backtest\\" class=\\"px-3 py-1 rounded-lg fv-sub text-xs font-bold\\">✕ 닫기</button></div>");
        if (bt.error) html.push("<div class=\\"text-xs fv-down\\">" + esc(bt.error) + "</div>");
        else if (bt.result) html.push("<div class=\\"p-4 fv-sub rounded-xl text-sm\\">대상 종목 <strong>" + bt.result.count + "개</strong>의 최근 20거래일 평균 수익률: <strong class=\\"fv-up\\">" + fmtPct(bt.result.avg20d, true) + "</strong></div>");
        html.push("</div>");
        root.innerHTML = html.join("\\n");
      }}

      function renderMain() {{
        var root = document.getElementById("main-root");
        if (!root) return;
        if (state.selectedStock) {{
          root.innerHTML = renderDetailView(state.selectedStock);
          mountLightweightChart(state.selectedStock);
          return;
        }}

        var scanSt = window.__MS_DATA__.SCAN_STATUS || {{ running: false, krDone: 0, krTotal: 0, usDone: 0, usTotal: 0 }};
        var marketStocks = state.stocksByMarket[state.market] || [];
        var indexScoped = getIndexScoped(marketStocks);
        var filtered = getFilteredStocks(marketStocks);
        var s5Key = state.slot5Master;
        var dot5Label = s5Key === "greenblatt" ? "그" : "피";
        var col5Header = s5Key === "greenblatt" ? "EY/ROIC" : "PSR";

        var html = [];
        if (scanSt.running) {{
          html.push("<div class=\\"px-4 py-2.5 rounded-xl bg-blue-500/10 border border-blue-500/35 text-xs flex flex-wrap items-center justify-between gap-2\\"><span class=\\"fv-blue font-bold\\">🔄 전종목 실시간 풀스캔 진행 중: 국내 " + scanSt.krDone.toLocaleString() + " / " + scanSt.krTotal.toLocaleString() + "개 · 미국 " + scanSt.usDone.toLocaleString() + " / " + scanSt.usTotal.toLocaleString() + "개 완료</span><button type=\\"button\\" data-action=\\"sync-scan\\" class=\\"px-2.5 py-1 rounded-lg bg-blue-600 text-white font-bold\\">방금 스캔된 종목 즉시 반영 ↻</button></div>");
        }}

        html.push("<section class=\\"flex flex-wrap items-center justify-between gap-3\\">");
        html.push("  <div class=\\"inline-flex p-1 rounded-2xl fv-card\\">");
        html.push("    <button type=\\"button\\" data-action=\\"set-market\\" data-market=\\"KR\\" class=\\"px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold " + (state.market === "KR" ? "bg-blue-600 text-white" : "fv-text-muted") + "\\">KR 국내 전종목 (" + state.stocksByMarket.KR.length.toLocaleString() + " / " + scanSt.krTotal.toLocaleString() + ")</button>");
        html.push("    <button type=\\"button\\" data-action=\\"set-market\\" data-market=\\"US\\" class=\\"px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold " + (state.market === "US" ? "bg-emerald-600 text-white" : "fv-text-muted") + "\\">US 미국 전종목 (" + state.stocksByMarket.US.length.toLocaleString() + " / " + scanSt.usTotal.toLocaleString() + ")</button>");
        html.push("  </div>");
        html.push("  <div class=\\"flex items-center gap-2\\"><button type=\\"button\\" data-action=\\"apply-short-trend\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-extrabold " + (state.shortTrendMode ? "bg-rose-600 text-white" : "bg-rose-500/15 fv-down border border-rose-500/40") + "\\">🚀 단기추세추종 (" + indexScoped.filter(isShortTermTrendMomentum).length + ")</button><button type=\\"button\\" data-action=\\"reset-universe\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold fv-card\\">전체 보기</button></div>");
        html.push("</section>");

        var cards = [
          {{ k: "oneil", name: "윌리엄 오닐", cnt: countComboMatches(marketStocks, ["oneil"]) }},
          {{ k: "lynch", name: "피터 린치", cnt: countComboMatches(marketStocks, ["lynch"]) }},
          {{ k: "minervini", name: "마크 미너비니", cnt: countComboMatches(marketStocks, ["minervini"]) }},
          {{ k: "livermore", name: "제시 리버모어", cnt: countComboMatches(marketStocks, ["livermore"]) }},
          {{ k: s5Key, name: s5Key === "greenblatt" ? "그린블라트" : "켄 피셔", cnt: countComboMatches(marketStocks, [s5Key]) }}
        ];
        html.push("<section class=\\"grid grid-cols-2 sm:grid-cols-5 gap-2.5\\">");
        for (var ci = 0; ci < cards.length; ci++) {{
          var c = cards[ci], act = state.comboSelected[c.k];
          html.push("<div data-action=\\"toggle-combo\\" data-key=\\"" + c.k + "\\" class=\\"cursor-pointer rounded-xl p-3.5 " + (act ? "fv-card ring-2 ring-emerald-500" : "fv-sub") + "\\"><div class=\\"flex items-center justify-between\\"><span class=\\"font-extrabold fv-text-main\\">" + c.name + "</span><span class=\\"text-lg font-extrabold fv-up\\">" + c.cnt + "개</span></div></div>");
        }}
        html.push("</section>");

        html.push("<section class=\\"fv-card rounded-2xl overflow-visible\\">");
        html.push("  <div class=\\"px-4 py-3 border-b border-[var(--border-main)] flex justify-between text-xs\\"><span class=\\"font-bold\\">조건 추출 결과 <span class=\\"fv-up\\">" + filtered.length + "</span>개</span><span class=\\"fv-text-muted\\">종목 클릭 시 즉시 차트 및 지표 표출</span></div>");
        var slice = filtered.slice(0, state.visibleLimit);
        html.push("  <table class=\\"w-full text-left border-collapse text-xs\\"><thead><tr><th class=\\"fv-sticky-th px-4 py-3\\">종목</th><th class=\\"fv-sticky-th px-3 py-3 text-right\\">현재가</th><th class=\\"fv-sticky-th px-3 py-3 text-center\\">5대 대가</th><th class=\\"fv-sticky-th px-3 py-3 text-right\\">RS</th><th class=\\"fv-sticky-th px-3 py-3 text-right\\">PER</th><th class=\\"fv-sticky-th px-3 py-3 text-center\\">" + col5Header + "</th><th class=\\"fv-sticky-th px-3 py-3 text-right\\">피벗/거래량</th></tr></thead><tbody class=\\"divide-y divide-[var(--border-main)]\\">");
        for (var ri = 0; ri < slice.length; ri++) {{
          var s = slice[ri], chgCls = isNum(s.changePct) && s.changePct >= 0 ? "fv-up" : "fv-down", st = s.statuses || {{}}, pCnt = getDynamicPassCount(s);
          html.push("<tr class=\\"fv-row cursor-pointer\\" data-action=\\"select-stock\\" data-id=\\"" + esc(s.id) + "\\"><td class=\\"px-4 py-3\\"><div class=\\"font-bold\\">" + esc(s.name) + "</div><div class=\\"text-[11px] fv-text-muted\\">" + esc(s.ticker) + "</div></td><td class=\\"px-3 py-3 text-right tabular-nums\\"><div class=\\"font-bold\\">" + fmtPrice(s.price, s.market) + "</div><div class=\\"text-[11px] " + chgCls + "\\">" + fmtPct(s.changePct, true) + "</div></td><td class=\\"px-3 py-3 text-center\\"><div class=\\"inline-flex items-center gap-1\\">" + renderMiniDot(st.oneil, "오") + renderMiniDot(st.lynch, "린") + renderMiniDot(st.minervini, "미") + renderMiniDot(st.livermore, "리") + renderMiniDot(st[s5Key], dot5Label) + "<span class=\\"ml-1 font-bold\\">" + pCnt + "/5</span></div></td><td class=\\"px-3 py-3 text-right font-bold\\">" + Math.round(s.rsRating) + "</td><td class=\\"px-3 py-3 text-right\\">" + (s.per > 0 ? s.per.toFixed(1) : "N/A") + "</td><td class=\\"px-3 py-3 text-center\\">" + (s.psr > 0 ? s.psr.toFixed(2) : "N/A") + "</td><td class=\\"px-3 py-3 text-right\\">" + fmtPct(s.pivotGapPct, true) + " (" + s.volRatio.toFixed(1) + "x)</td></tr>");
        }}
        html.push("  </tbody></table></section>");
        root.innerHTML = html.join("\\n");
      }}

      function renderSearchDropdown(q) {{
        var dd = document.getElementById("search-dropdown");
        if (!dd) return;
        var rawQ = String(q || "").trim(), query = rawQ.toUpperCase();
        if (!query) {{ dd.classList.add("hidden"); return; }}
        var dirList = window.__MS_DATA__.DIR || [];
        var hits = dirList.filter(function (it) {{ return String(it.searchKeys || "").indexOf(query) !== -1; }}).slice(0, 15);
        var rows = hits.map(function (it) {{
          return "<button type=\\"button\\" data-action=\\"pick-dir-item\\" data-ticker=\\"" + esc(it.ticker) + "\\" data-name=\\"" + esc(it.name) + "\\" class=\\"w-full px-4 py-2 text-left text-xs fv-row flex justify-between border-b border-[var(--border-main)]\\"><span><strong>" + esc(it.name) + "</strong> (" + esc(it.ticker) + ")</span><span class=\\"fv-blue\\">조회 ↗</span></button>";
        }});
        dd.innerHTML = rows.join(""); dd.classList.remove("hidden");
      }}

      function handleSearchSubmit() {{
        var inp = document.getElementById("global-search-input"), q = inp ? inp.value.trim() : "";
        if (q) openStockByTickerOrQuery(q, "", q);
      }}

      document.addEventListener("click", function (e) {{
        var sw = document.getElementById("search-wrapper"), dd = document.getElementById("search-dropdown");
        if (sw && dd && !sw.contains(e.target)) dd.classList.add("hidden");
        var el = e.target.closest("[data-action]");
        if (!el) return;
        var act = el.getAttribute("data-action");
        if (act === "sync-scan") {{ try {{ window.parent.location.reload(); }} catch (err) {{ window.location.reload(); }} return; }}
        if (act === "toggle-theme") {{ applyTheme(state.theme === "onyx" ? "ivory" : "onyx"); renderMain(); return; }}
        if (act === "toggle-ai-drawer") {{ state.ai.open = !state.ai.open; renderAiDrawer(); return; }}
        if (act === "close-ai-drawer") {{ state.ai.open = false; renderAiDrawer(); return; }}
        if (act === "save-ai-key") {{ var kInp = document.querySelector("[data-action='ai-key-input']"); if (kInp && kInp.value.trim()) {{ state.ai.apiKey = kInp.value.trim(); try {{ localStorage.setItem("fv_gemini_key", state.ai.apiKey); }} catch (err) {{}} renderAiDrawer(); }} return; }}
        if (act === "ai-quick-ask") {{ askGeminiAI(el.getAttribute("data-q") || ""); return; }}
        if (act === "ai-send-btn") {{ var cInp = document.getElementById("ai-chat-input"); if (cInp) askGeminiAI(cInp.value); return; }}
        if (act === "ask-ai-about-stock") {{ state.ai.open = true; renderAiDrawer(); if (state.selectedStock) askGeminiAI(state.selectedStock.name + " 지금 들어가도 될까? 과열도·손절가·타점 분석해줘."); return; }}
        if (act === "open-portfolio-backtest") {{ state.backtest.open = true; state.backtest.market = state.market; renderBacktestModal(); executeBacktest(); return; }}
        if (act === "close-backtest") {{ state.backtest.open = false; renderBacktestModal(); return; }}
        if (act === "pick-dir-item") {{ openStockByTickerOrQuery(el.getAttribute("data-ticker"), "", el.getAttribute("data-name")); return; }}
        if (act === "set-market") {{ state.market = el.getAttribute("data-market"); state.selectedStock = null; renderMain(); return; }}
        if (act === "apply-short-trend") {{ state.shortTrendMode = !state.shortTrendMode; renderMain(); return; }}
        if (act === "reset-universe") {{ state.comboSelected = {{ oneil: false, lynch: false, minervini: false, livermore: false, fisher: false, greenblatt: false }}; state.shortTrendMode = false; renderMain(); return; }}
        if (act === "toggle-combo") {{ var k = el.getAttribute("data-key"); state.comboSelected[k] = !state.comboSelected[k]; state.shortTrendMode = false; renderMain(); return; }}
        if (act === "select-stock") {{
          var sid = el.getAttribute("data-id");
          var found = state.stocksByMarket.KR.concat(state.stocksByMarket.US).find(function (x) {{ return x.id === sid; }});
          if (found) selectStockInstant(found);
          return;
        }}
        if (act === "back-to-list") {{ state.selectedStock = null; renderMain(); return; }}
      }});

      document.addEventListener("input", function (e) {{ if (e.target && e.target.id === "ai-chat-input") state.ai.input = e.target.value; }});
      document.addEventListener("keydown", function (e) {{ if (e.target && e.target.id === "ai-chat-input" && e.key === "Enter") {{ e.preventDefault(); askGeminiAI(e.target.value); }} }});

      document.getElementById("brand-home-btn").addEventListener("click", function () {{ state.selectedStock = null; renderMain(); }});
      document.getElementById("search-submit-btn").addEventListener("click", handleSearchSubmit);
      var searchInp = document.getElementById("global-search-input");
      searchInp.addEventListener("input", function (e) {{ renderSearchDropdown(e.target.value); }});
      searchInp.addEventListener("keydown", function (e) {{ if (e.key === "Enter") handleSearchSubmit(); }});

      var openId = window.__MS_DATA__.OPEN;
      if (openId) {{
        var foundInit = state.stocksByMarket.KR.concat(state.stocksByMarket.US).find(function (x) {{ return x.id === openId; }});
        if (foundInit) {{ state.market = foundInit.market; state.selectedStock = foundInit; }}
      }}
      renderMain();
    }})();
  </script>
</body>
</html>"""

    components.html(full_html, height=900, scrolling=False)

except Exception as e:
    st.error("앱 실행 중 일시적인 오류가 발생했습니다. 아래 상세 내용을 확인해 주세요.")
    st.code(traceback.format_exc())
