import io
import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import requests
import streamlit as st
import yfinance as yf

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
