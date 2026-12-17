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
# 2. 비보통주(ETF·ETN·스팩·리츠·우선주) 제외 필터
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

# =========================================================
# 3. 기본 디렉토리 상수 및 국내·해외 전종목 수집
# =========================================================
BUILTIN_KR_MASTER = [
    ("005930", "삼성전자", "KOSPI"), ("000660", "SK하이닉스", "KOSPI"), ("373220", "LG에너지솔루션", "KOSPI"),
    ("207940", "삼성바이오로직스", "KOSPI"), ("005380", "현대차", "KOSPI"), ("000270", "기아", "KOSPI"),
    ("068270", "셀트리온", "KOSPI"), ("105560", "KB금융", "KOSPI"), ("055550", "신한지주", "KOSPI"),
    ("086790", "하나금융지주", "KOSPI"), ("316140", "우리금융지주", "KOSPI"), ("138040", "메리츠금융지주", "KOSPI"),
    ("175330", "JB금융지주", "KOSPI"), ("139130", "DGB금융지주", "KOSPI"), ("024110", "기업은행", "KOSPI"),
    ("005490", "POSCO홀딩스", "KOSPI"), ("003670", "포스코퓨처엠", "KOSPI"), ("051910", "LG화학", "KOSPI"),
    ("006400", "삼성SDI", "KOSPI"), ("035420", "NAVER", "KOSPI"), ("035720", "카카오", "KOSPI"),
    ("323410", "카카오뱅크", "KOSPI"), ("377300", "카카오페이", "KOSPI"), ("012330", "현대모비스", "KOSPI"),
    ("005850", "에스엘", "KOSPI"), ("086280", "현대글로비스", "KOSPI"), ("011210", "현대위아", "KOSPI"),
    ("018880", "한온시스템", "KOSPI"), ("161390", "한국타이어앤테크놀로지", "KOSPI"), ("000240", "한국앤컴퍼니", "KOSPI"),
    ("028260", "삼성물산", "KOSPI"), ("032830", "삼성생명", "KOSPI"), ("000810", "삼성화재", "KOSPI"),
    ("009150", "삼성전기", "KOSPI"), ("018260", "삼성에스디에스", "KOSPI"), ("010140", "삼성중공업", "KOSPI"),
    ("066570", "LG전자", "KOSPI"), ("034220", "LG디스플레이", "KOSPI"), ("011070", "LG이노텍", "KOSPI"),
    ("051900", "LG생활건강", "KOSPI"), ("003550", "LG", "KOSPI"), ("032640", "LG유플러스", "KOSPI"),
    ("017670", "SK텔레콤", "KOSPI"), ("030200", "KT", "KOSPI"), ("034730", "SK", "KOSPI"),
    ("096770", "SK이노베이션", "KOSPI"), ("402340", "SK스퀘어", "KOSPI"), ("326030", "SK바이오팜", "KOSPI"),
    ("302440", "SK바이오사이언스", "KOSPI"), ("012450", "한화에어로스페이스", "KOSPI"), ("042660", "한화오션", "KOSPI"),
    ("009830", "한화솔루션", "KOSPI"), ("000880", "한화", "KOSPI"), ("272210", "한화시스템", "KOSPI"),
    ("079550", "LIG넥스원", "KOSPI"), ("064350", "현대로템", "KOSPI"), ("047810", "한국항공우주", "KOSPI"),
    ("329180", "HD현대중공업", "KOSPI"), ("009540", "HD한국조선해양", "KOSPI"), ("267260", "HD현대일렉트릭", "KOSPI"),
    ("267250", "HD현대", "KOSPI"), ("042670", "HD현대인프라코어", "KOSPI"), ("267270", "HD현대건설기계", "KOSPI"),
    ("298040", "효성중공업", "KOSPI"), ("010120", "LS ELECTRIC", "KOSPI"), ("006260", "LS", "KOSPI"),
    ("001440", "대한전선", "KOSPI"), ("034020", "두산에너빌리티", "KOSPI"), ("454910", "두산로보틱스", "KOSPI"),
    ("000150", "두산", "KOSPI"), ("336260", "두산퓨얼셀", "KOSPI"), ("052690", "한전기술", "KOSPI"),
    ("015760", "한국전력", "KOSPI"), ("036460", "한국가스공사", "KOSPI"), ("042700", "한미반도체", "KOSPI"),
    ("307950", "현대오토에버", "KOSPI"), ("012750", "에스원", "KOSPI"), ("278470", "에이피알", "KOSPI"),
    ("090430", "아모레퍼시픽", "KOSPI"), ("002790", "아모레퍼시픽홀딩스", "KOSPI"), ("033780", "KT&G", "KOSPI"),
    ("003230", "삼양식품", "KOSPI"), ("271560", "오리온", "KOSPI"), ("097950", "CJ제일제당", "KOSPI"),
    ("001040", "CJ", "KOSPI"), ("079160", "CJ CGV", "KOSPI"), ("000120", "CJ대한통운", "KOSPI"),
    ("010130", "고려아연", "KOSPI"), ("010950", "S-Oil", "KOSPI"), ("011170", "롯데케미칼", "KOSPI"),
    ("004990", "롯데지주", "KOSPI"), ("023530", "롯데쇼핑", "KOSPI"), ("139480", "이마트", "KOSPI"),
    ("004170", "신세계", "KOSPI"), ("028050", "삼성E&A", "KOSPI"), ("000720", "현대건설", "KOSPI"),
    ("047040", "대우건설", "KOSPI"), ("006360", "GS건설", "KOSPI"), ("078930", "GS", "KOSPI"),
    ("003490", "대한항공", "KOSPI"), ("020560", "아시아나항공", "KOSPI"), ("011200", "HMM", "KOSPI"),
    ("028670", "팬오션", "KOSPI"), ("000100", "유한양행", "KOSPI"), ("128940", "한미약품", "KOSPI"),
    ("006280", "녹십자", "KOSPI"), ("185750", "종근당", "KOSPI"), ("069620", "대웅제약", "KOSPI"),
    ("259960", "크래프톤", "KOSPI"), ("036570", "엔씨소프트", "KOSPI"), ("251270", "넷마블", "KOSPI"),
    ("352820", "하이브", "KOSPI"), ("035900", "JYP Ent.", "KOSPI"), ("041510", "에스엠", "KOSPI"),
    ("122870", "와이지엔터테인먼트", "KOSPI"), ("005940", "NH투자증권", "KOSPI"), ("006800", "미래에셋증권", "KOSPI"),
    ("071050", "한국금융지주", "KOSPI"), ("016360", "삼성증권", "KOSPI"), ("039490", "키움증권", "KOSPI"),
    ("196170", "알테오젠", "KOSDAQ"), ("247540", "에코프로비엠", "KOSDAQ"), ("086520", "에코프로", "KOSDAQ"),
    ("028300", "HLB", "KOSDAQ"), ("058470", "리노공업", "KOSDAQ"), ("403870", "HPSP", "KOSDAQ"),
    ("277810", "레인보우로보틱스", "KOSDAQ"), ("108490", "로보티즈", "KOSDAQ"), ("036930", "주성엔지니어링", "KOSDAQ"),
    ("222800", "심텍", "KOSDAQ"), ("039030", "이오테크닉스", "KOSDAQ"), ("240810", "원익IPS", "KOSDAQ"),
    ("095340", "ISC", "KOSDAQ"), ("084370", "유진테크", "KOSDAQ"), ("319660", "피에스케이", "KOSDAQ"),
    ("005290", "동진쎄미켐", "KOSDAQ"), ("067310", "하나마이크론", "KOSDAQ"), ("131970", "두산테스나", "KOSDAQ"),
    ("089030", "테크윙", "KOSDAQ"), ("357780", "솔브레인", "KOSDAQ"), ("348370", "엔켐", "KOSDAQ"),
    ("214450", "파마리서치", "KOSDAQ"), ("145020", "휴젤", "KOSDAQ"), ("214150", "클래시스", "KOSDAQ"),
    ("048410", "현대바이오", "KOSDAQ"), ("141080", "리가켐바이오", "KOSDAQ"), ("087010", "펩트론", "KOSDAQ"),
    ("298380", "에이비엘바이오", "KOSDAQ"), ("000250", "삼천당제약", "KOSDAQ"), ("237690", "에스티팜", "KOSDAQ"),
    ("263860", "지니언스", "KOSDAQ"), ("053800", "안랩", "KOSDAQ"), ("030520", "한글과컴퓨터", "KOSDAQ"),
    ("293490", "카카오게임즈", "KOSDAQ"), ("112040", "위메이드", "KOSDAQ"), ("263750", "펄어비스", "KOSDAQ"),
    ("253450", "스튜디오드래곤", "KOSDAQ"), ("035760", "CJ ENM", "KOSDAQ"), ("068760", "셀트리온제약", "KOSDAQ"),
    ("066970", "엘앤에프", "KOSDAQ"), ("078600", "대주전자재료", "KOSDAQ"), ("365340", "성일하이텍", "KOSDAQ"),
    ("064760", "티씨케이", "KOSDAQ"), ("036830", "솔브레인홀딩스", "KOSDAQ"),
]

US_KO_NAMES = {
    "NVDA": "엔비디아", "AMD": "에이엠디", "TSM": "티에스엠씨", "GLW": "코닝",
    "AVGO": "브로드컴", "MU": "마이크론 테크놀로지", "MRVL": "마벨 테크놀로지",
    "QCOM": "퀄컴", "INTC": "인텔", "ARM": "암 홀딩스", "ASML": "에이에스엠엘",
    "AMAT": "어플라이드 머티어리얼즈", "LRCX": "램리서치", "KLAC": "케이엘에이",
    "SMCI": "슈퍼마이크로컴퓨터", "VRT": "버티브", "CRWV": "코어위브",
    "NBIS": "네비우스 그룹", "ALAB": "아스테라 랩스", "AAPL": "애플",
    "MSFT": "마이크로소프트", "AMZN": "아마존", "META": "메타 플랫폼스",
    "GOOGL": "알파벳 구글", "GOOG": "알파벳 C", "ORCL": "오라클",
    "CRM": "세일즈포스", "ADBE": "어도비", "PLTR": "팔란티어",
    "NOW": "서비스나우", "APP": "앱러빈", "PANW": "팔로알토 네트웍스",
    "CRWD": "크라우드스트라이크", "NET": "클라우드플레어", "SNOW": "스노우플레이크",
    "DDOG": "데이터독", "MDB": "몽고디비", "ZS": "지스케일러",
    "LLY": "일라이릴리", "UNH": "유나이티드헬스", "ISRG": "인튜이티브 서지컬",
    "JNJ": "존슨앤존슨", "ABBV": "애브비", "MRK": "머크", "PFE": "화이자",
    "AMGN": "암젠", "GILD": "길리어드 사이언스", "TMO": "써모피셔 사이언티픽",
    "WMT": "월마트", "COST": "코스트코", "HD": "홈디포", "LOW": "로우스",
    "MCD": "맥도날드", "SBUX": "스타벅스", "NKE": "나이키", "KO": "코카콜라",
    "PEP": "펩시코", "PG": "프록터앤갬블", "DIS": "디즈니", "NFLX": "넷플릭스",
    "UBER": "우버", "ABNB": "에어비앤비", "BKNG": "부킹홀딩스",
    "JPM": "제이피모건 체이스", "BAC": "뱅크오브아메리카", "WFC": "웰스파고",
    "GS": "골드만삭스", "MS": "모건스탠리", "BLK": "블랙록",
    "V": "비자", "MA": "마스터카드", "AXP": "아메리칸익스프레스",
    "PYPL": "페이팔", "HOOD": "로빈후드", "COIN": "코인베이스",
    "SOFI": "소파이", "NU": "누홀딩스", "BRK-B": "버크셔 해서웨이",
    "GEV": "지에이버노바", "GE": "제너럴일렉트릭", "CEG": "컨스텔레이션 에너지",
    "VST": "비스트라 에너지", "OKLO": "오클로", "SMR": "뉴스케일파워",
    "RKLB": "로켓랩", "BA": "보잉", "LMT": "록히드마틴", "RTX": "알티엑스 레이시온",
    "CAT": "캐터필러", "DE": "디어앤컴퍼니", "HON": "하니웰",
    "BE": "블룸에너지", "IONQ": "아이온큐", "RGTI": "리게티 컴퓨팅",
    "QBTS": "디웨이브 퀀텀", "TEM": "템퍼스 AI", "SOUN": "사운드하운드 AI",
    "TSLA": "테슬라", "RIVN": "리비안", "XOM": "엑슨모빌", "CVX": "셰브론",
    "IBM": "아이비엠", "CSCO": "시스코", "TXN": "텍사스 인스트루먼트", "DECK": "데커스 아웃도어"
}

EXTRA_US_TICKERS = [
    ("TSM", "Taiwan Semiconductor", "Semiconductors", ["NYSE"]),
    ("ARM", "Arm Holdings", "Semiconductors", ["NASDAQ"]),
    ("ASML", "ASML Holding", "Semiconductors", ["NASDAQ"]),
    ("MRVL", "Marvell Technology", "Semiconductors", ["NASDAQ"]),
    ("VRT", "Vertiv Holdings", "AI Infrastructure", ["NYSE"]),
    ("CRWV", "CoreWeave", "AI Cloud", ["NASDAQ"]),
    ("NBIS", "Nebius Group", "AI Cloud", ["NASDAQ"]),
    ("ALAB", "Astera Labs", "Semiconductors", ["NASDAQ"]),
    ("APP", "AppLovin", "AI Software", ["NASDAQ"]),
    ("NET", "Cloudflare", "Cybersecurity", ["NYSE"]),
    ("SNOW", "Snowflake", "Data Cloud", ["NYSE"]),
    ("DDOG", "Datadog", "Cloud SW", ["NASDAQ"]),
    ("MDB", "MongoDB", "Database", ["NASDAQ"]),
    ("ZS", "Zscaler", "Cybersecurity", ["NASDAQ"]),
    ("HOOD", "Robinhood Markets", "Fintech", ["NASDAQ"]),
    ("COIN", "Coinbase Global", "Fintech", ["NASDAQ"]),
    ("SOFI", "SoFi Technologies", "Fintech", ["NASDAQ"]),
    ("NU", "Nu Holdings", "Fintech", ["NYSE"]),
    ("OKLO", "Oklo Inc", "Nuclear Power", ["NYSE"]),
    ("SMR", "NuScale Power", "Nuclear Power", ["NYSE"]),
    ("RKLB", "Rocket Lab", "Space & Defense", ["NASDAQ"]),
    ("BE", "Bloom Energy", "Clean Energy", ["NYSE"]),
    ("IONQ", "IonQ", "Quantum", ["NYSE"]),
    ("RGTI", "Rigetti Computing", "Quantum", ["NASDAQ"]),
    ("QBTS", "D-Wave Quantum", "Quantum", ["NYSE"]),
    ("TEM", "Tempus AI", "Healthcare AI", ["NASDAQ"]),
    ("SOUN", "SoundHound AI", "Voice AI", ["NASDAQ"]),
    ("RIVN", "Rivian Automotive", "EV", ["NASDAQ"]),
]

UA = {"User-Agent": "Mozilla/5.0"}
NAVER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148",
    "Referer": "https://m.stock.naver.com/"
}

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

def fetch_naver_mobile_market_page(args):
    mkt, page = args
    out = []
    try:
        url = f"https://m.stock.naver.com/api/stocks/marketValue/{mkt}?page={page}&pageSize=100"
        r = requests.get(url, headers=NAVER_HEADERS, timeout=5)
        if r.status_code != 200:
            return out
        stocks = r.json().get("stocks") or []
        for s in stocks:
            code = str(s.get("itemCode") or s.get("stockCode") or "").strip()
            name = str(s.get("stockName") or "").strip()
            if not is_valid_kr_common_stock(code, name):
                continue
            px = num(s.get("closePrice"))
            chg = num(s.get("fluctuationsRatio"))
            mcap_eok = num(s.get("marketValue"))
            out.append({
                "ticker": code, "name": name, "market": "KR", "indices": [mkt],
                "price": px, "chg": chg, "mcap_eok": mcap_eok,
                "searchKeys": f"{code} {name}".upper()
            })
    except Exception:
        pass
    return out

@st.cache_data(ttl=3600 * 6, show_spinner=False)
def get_all_market_directories():
    kr_map = {}

    tasks = [("KOSPI", p) for p in range(1, 13)] + [("KOSDAQ", p) for p in range(1, 21)]
    with ThreadPoolExecutor(max_workers=16) as ex:
        for rows in ex.map(fetch_naver_mobile_market_page, tasks):
            for item in rows:
                cd = item["ticker"]
                if cd not in kr_map:
                    kr_map[cd] = item

    if len(kr_map) < 500:
        try:
            kind_url = "https://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13"
            r_kind = requests.get(kind_url, headers=UA, timeout=5)
            if r_kind.status_code == 200 and len(r_kind.content) > 1000:
                tables = pd.read_html(io.BytesIO(r_kind.content), encoding="euc-kr")
                if tables:
                    for _, row in tables[0].iterrows():
                        code = str(row.get("종목코드", "")).strip().zfill(6)
                        name = str(row.get("회사명", "")).strip()
                        mkt_raw = str(row.get("시장구분", "")).strip()
                        if is_valid_kr_common_stock(code, name) and code not in kr_map:
                            idx_lbl = "KOSDAQ" if "코스닥" in mkt_raw else "KOSPI"
                            kr_map[code] = {
                                "ticker": code, "name": name, "market": "KR",
                                "indices": [idx_lbl], "searchKeys": f"{code} {name}".upper()
                            }
        except Exception:
            pass

    for code, name, mkt in BUILTIN_KR_MASTER:
        if code not in kr_map:
            kr_map[code] = {
                "ticker": code, "name": name, "market": "KR",
                "indices": [mkt], "searchKeys": f"{code} {name}".upper()
            }

    us_map = {}
    for sym, eng, sec, idxs in EXTRA_US_TICKERS:
        ko = US_KO_NAMES.get(sym, "")
        disp = f"{ko} ({eng})" if ko else eng
        us_map[sym] = {"ticker": sym, "name": disp, "engName": eng, "searchKeys": f"{sym} {ko} {eng}".upper(), "market": "US", "sector": sec, "indices": list(idxs)}

    try:
        r_sp = requests.get("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", headers=UA, timeout=5)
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

    try:
        r_ndx = requests.get("https://en.wikipedia.org/wiki/Nasdaq-100", headers=UA, timeout=5)
        for tbl in pd.read_html(io.StringIO(r_ndx.text)):
            if "Ticker" in tbl.columns and "Company" in tbl.columns:
                for _, row in tbl.iterrows():
                    sym = str(row["Ticker"]).strip().replace(".", "-")
                    eng = str(row["Company"]).strip()
                    sec = str(row.get("GICS Sector", "Technology")).strip()
                    ko = US_KO_NAMES.get(sym, "")
                    disp = f"{ko} ({eng})" if ko else eng
                    if sym not in us_map:
                        us_map[sym] = {"ticker": sym, "name": disp, "engName": eng, "searchKeys": f"{sym} {ko} {eng}".upper(), "market": "US", "sector": sec, "indices": ["NASDAQ"]}
                    elif "NASDAQ" not in us_map[sym]["indices"]:
                        us_map[sym]["indices"].append("NASDAQ")
                break
    except Exception:
        pass

    return list(kr_map.values()), list(us_map.values())

# =========================================================
# 4. 전종목 고속 배치 스캐너 + 영구 캐시 + 일봉 차트 내장
# =========================================================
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

def fetch_naver_bars_fast(code, count=300):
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
        r_news = requests.get(f"https://m.stock.naver.com/api/news/stock/{code}?pageSize=6&page=1", headers=NAVER_HEADERS, timeout=3.5)
        if r_news.status_code == 200:
            j = r_news.json()
            clusters = j if isinstance(j, list) else j.get("clusters", [])
            for cl in clusters:
                arts = cl.get("items", [cl]) if isinstance(cl, dict) else []
                for a in arts:
                    tit = re.sub(r"<[^>]+>", "", str(a.get("title", ""))).strip()
                    dt = str(a.get("datetime", ""))[:8]
                    if dt and len(dt) == 8:
                        dt = f"{dt[:4]}.{dt[4:6]}.{dt[6:8]}"
                    if tit:
                        items.append(f"[뉴스 {dt}] {tit}")
                        break
    except Exception:
        pass
    try:
        r_disc = requests.get(f"https://m.stock.naver.com/api/stock/{code}/disclosure?pageSize=4&page=1", headers=NAVER_HEADERS, timeout=3.5)
        if r_disc.status_code == 200:
            jd = r_disc.json()
            d_list = jd if isinstance(jd, list) else jd.get("disclosures", [])
            for d in d_list[:4]:
                tit = re.sub(r"<[^>]+>", "", str(d.get("title") or d.get("reportName") or "")).strip()
                dt = str(d.get("date") or d.get("rceptDt") or "")[:10]
                if tit:
                    items.append(f"[공시 {dt}] {tit}")
    except Exception:
        pass
    return items[:8]

def fetch_us_news(yf_ticker):
    items = []
    try:
        raw_news = yf.Ticker(yf_ticker).news or []
        for n in raw_news[:6]:
            tit = n.get("title") or (n.get("content") or {}).get("title")
            pub_ts = n.get("providerPublishTime")
            dt = datetime.fromtimestamp(pub_ts).strftime("%Y.%m.%d") if pub_ts else ""
            if tit:
                items.append(f"[US News {dt}] {tit}")
    except Exception:
        pass
    return items[:6]

def scan_one_kr_stock(meta_item, bench_ret_6m, now_str):
    code = meta_item["ticker"]
    name = meta_item["name"]
    indices = meta_item["indices"]
    rows = fetch_naver_bars_fast(code, count=300)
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
            bench_kr, bench_us = 0.0, 0.0
            try:
                b_raw = yf.download(["^KS11", "^GSPC"], period="1y", group_by="ticker", progress=False)
                for m_k, b_sym in [("KR", "^KS11"), ("US", "^GSPC")]:
                    bdf = b_raw[b_sym].dropna(subset=["Close"])
                    if len(bdf) >= 126:
                        r6 = (float(bdf["Close"].iloc[-1]) / float(bdf["Close"].iloc[-126]) - 1) * 100
                        if m_k == "KR":
                            bench_kr = r6
                        else:
                            bench_us = r6
            except Exception:
                pass

            if kr_todo:
                with ThreadPoolExecutor(max_workers=12) as ex:
                    for idx, rec in enumerate(ex.map(lambda it: scan_one_kr_stock(it, bench_kr, now_str), kr_todo), 1):
                        if rec:
                            with store["lock"]:
                                store["KR"][rec["ticker"]] = rec
                        if idx % 50 == 0:
                            persist_scan_cache(store)
                persist_scan_cache(store)

            if us_todo:
                for start_i in range(0, len(us_todo), 50):
                    sub = us_todo[start_i:start_i + 50]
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
                        return scan_one_us_stock(it, df_sub, bench_us, now_str)

                    with ThreadPoolExecutor(max_workers=8) as ex:
                        for rec in ex.map(proc_us, sub):
                            if rec:
                                with store["lock"]:
                                    store["US"][rec["ticker"]] = rec
                    persist_scan_cache(store)
        finally:
            store["running"] = False
            persist_scan_cache(store)

    t = threading.Thread(target=worker, daemon=True)
    t.start()

# =========================================================
# 5. 메인 실행부 (안전 부팅 + 에러 방어)
# =========================================================
try:
    kr_dir, us_dir = get_all_market_directories()
    store = global_scanner_store()

    # 메모리 초과 방지를 위해 최초 부팅 시 상위 20개만 즉시 동기 스캔, 나머지는 백그라운드 스캔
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
    open_id = st.query_params.get("open", "").strip()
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

    detail_news = {}
    if open_id and ":" in open_id:
        d_mkt, d_tk = open_id.split(":", 1)
        detail_news[d_tk] = fetch_kr_news_and_disclosures(d_tk) if d_mkt == "KR" else fetch_us_news(d_tk)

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
        "DETAIL_NEWS": detail_news,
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
    # 6. 프론트엔드 (기존 포맷 100% 유지 + 오류 3건 수정)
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
      transition: background-color 0.2s ease, color 0.2s ease;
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
    .fv-input::placeholder {{ color: var(--text-muted); }}
    .fv-row:hover {{ background-color: var(--bg-hover); }}
    .fv-text-main {{ color: var(--text-primary); }}
    .fv-text-sub {{ color: var(--text-secondary); }}
    .fv-text-muted {{ color: var(--text-muted); }}
    .fv-up {{ color: var(--accent-green); }}
    .fv-down {{ color: var(--accent-red); }}
    .fv-gold {{ color: var(--accent-gold); }}
    .fv-blue {{ color: var(--accent-blue); }}
    .fv-purple {{ color: var(--accent-purple); }}
    ::-webkit-scrollbar {{ width: 7px; height: 7px; }}
    ::-webkit-scrollbar-track {{ background: var(--bg-app); }}
    ::-webkit-scrollbar-thumb {{ background: var(--border-strong); border-radius: 9999px; }}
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
              <span class="px-2 py-0.5 text-[10px] font-bold rounded-full bg-emerald-500/15 fv-up border border-emerald-500/35">● 국내·미국 전종목 풀스캔 엔진</span>
            </div>
            <p id="header-subtitle" class="text-[11px] fv-text-muted">윌리엄 오닐 · 피터 린치 · 마크 미너비니 · 제시 리버모어 · 켄 피셔 5대 투자대가 전종목 AI 검증</p>
          </div>
        </button>
        <div class="flex flex-wrap items-center gap-2 shrink-0">
          <button id="theme-toggle-btn" type="button" data-action="toggle-theme" class="px-3 py-2 rounded-xl text-xs font-extrabold fv-card fv-text-main hover:opacity-85 transition-all">🌙 다크(오닉스)</button>
          <button id="toggle-ai-btn" type="button" data-action="toggle-ai-drawer" class="px-3 py-2 rounded-xl text-xs font-extrabold bg-indigo-600 hover:bg-indigo-500 text-white transition-all shadow-sm">✨ Gemini AI 질문</button>
          <button id="open-backtest-btn" type="button" data-action="open-portfolio-backtest" class="px-3 py-2 rounded-xl text-xs font-bold bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 fv-gold transition-colors">📊 백테스트</button>
          <button id="toggle-guide-btn" type="button" class="hidden sm:inline-flex px-3 py-2 rounded-xl text-xs font-semibold fv-card fv-text-sub hover:opacity-80 transition-colors">⚙ 5대 기준</button>
          <button id="scan-sync-btn" type="button" data-action="sync-scan" class="px-3 py-2 rounded-xl text-xs font-bold fv-card fv-blue hover:opacity-80 transition-colors" title="백그라운드 전종목 스캔 누적 결과 반영">↻ 스캔반영 ({len(kr_stocks_list):,}/{len(kr_dir):,})</button>
        </div>
      </div>

      <div id="search-wrapper" class="relative">
        <div class="flex items-center gap-2">
          <div class="relative flex-1">
            <input id="global-search-input" type="text" autocomplete="off" placeholder="국내({len(kr_dir):,}개)·미국({len(us_dir):,}개) 전종목 검색 (한 글자만 쳐도 자동완성: 삼, 현, 아, 에이피알, 코닝, GLW...)" class="w-full px-4 py-2 text-sm rounded-xl fv-input focus:border-emerald-500 outline-none" />
          </div>
          <button id="search-submit-btn" type="button" class="px-4 py-2 rounded-xl text-xs sm:text-sm font-bold bg-emerald-600 hover:bg-emerald-500 text-white transition-colors shrink-0 shadow-sm">정밀진단</button>
        </div>
        <div id="search-dropdown" class="hidden absolute left-0 right-0 mt-1.5 fv-card rounded-xl shadow-2xl overflow-hidden z-[90] max-h-80 overflow-y-auto"></div>
      </div>
    </div>
  </header>

  <main id="main-root" class="max-w-7xl mx-auto px-4 sm:px-6 py-4 space-y-4"></main>

  <footer class="max-w-7xl mx-auto px-4 sm:px-6 py-5 mt-2 border-t border-[var(--border-main)] text-[11px] fv-text-muted flex flex-col sm:flex-row justify-between gap-2">
    <span>FitValue Investing · 국내·해외 전종목 실시간 시총(현재가×상장주식수) ÷ TTM 확정 실적 풀스캔</span>
    <span>종목 클릭 시 투자지표와 일봉 차트가 즉시 표출됩니다.</span>
  </footer>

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
        metaByMarket: {{
          KR: window.__MS_DATA__.KR || {{}},
          US: window.__MS_DATA__.US || {{}}
        }},
        ai: {{
          open: false,
          apiKey: window.__MS_DATA__.GEMINI_KEY || localStorage.getItem("fv_gemini_key") || "",
          forceResearch: false, input: "", loading: false,
          messages: [{{ role: "assistant", text: "안녕하세요! FitValue Investing 실전 트레이딩 AI 애널리스트입니다.\\n\\n• 국내·해외 전종목 스캔 결과에서 종목을 선택한 뒤 '들어가도 될까?', '손절가와 타점은?', '급등 이유와 뉴스 알려줘'처럼 질문해 보세요." }}]
        }},
        backtest: {{ open: false, mode: "PORTFOLIO", market: "KR", strategyKey: "CROWN3", sampleLimit: 20, ticker: "", name: "", selectedMaster: "fisher", loading: false, error: "", result: null }}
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
      function updateHeaderSubtitle() {{
        var el = document.getElementById("header-subtitle");
        if (!el) return;
        var m5Label = state.slot5Master === "greenblatt" ? "조엘 그린블라트 (마법공식)" : "켄 피셔 (PSR)";
        el.textContent = "윌리엄 오닐 · 피터 린치 · 마크 미너비니 · 제시 리버모어 · " + m5Label + " 5대 투자대가 전종목 AI 검증";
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
      updateHeaderSubtitle();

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
        var root = document.getElementById("main-root");
        if (root) {{
          root.innerHTML = "<div class=\\"p-12 text-center fv-card rounded-2xl space-y-2\\"><div class=\\"text-sm fv-up font-bold\\">⏳ '" + esc(nameHint || q) + "' 실시간 현재가·시총 및 TTM 재무제표를 불러오는 중입니다...</div><div class=\\"text-xs fv-text-muted\\">잠시만 기다려 주세요.</div></div>";
        }}
        try {{
          var targetUrl = new URL(window.parent.location.href);
          targetUrl.searchParams.set("q", q);
          targetUrl.searchParams.delete("open");
          window.parent.location.href = targetUrl.toString();
        }} catch (err) {{
          window.location.href = "?q=" + encodeURIComponent(q);
        }}
      }}

      function renderMetricCardWithTooltip(opts) {{
        var fitCls = opts.fitType === "GOOD" ? "fv-up" : (opts.fitType === "WARN" ? "fv-gold" : "fv-down");
        return "<div class=\\"group relative fv-card hover:border-indigo-500/60 rounded-xl p-3 cursor-help transition-colors flex flex-col justify-between\\">" +
          "<div class=\\"flex items-center justify-between gap-1\\"><span class=\\"text-[10px] whitespace-nowrap truncate " + (opts.titleCls || "fv-text-muted") + "\\">" + esc(opts.title) + "</span><span class=\\"text-[10px] fv-text-muted group-hover:text-indigo-500 shrink-0\\">ⓘ</span></div>" +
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
          tipHeader: "PER " + (perValid ? stock.per.toFixed(1) + "배" : (stock.isLoss ? "적자" : "N/A")) + " · PBR " + pbrTxt,
          tipCompare: perValid ? ("가치주 기준(PER ≤20배) 대비 " + (stock.per <= 20 ? "낮음 (저평가)" : "높음 (성장프리미엄 반영)")) : (stock.isLoss ? "순이익 적자로 PER 산출 불가" : "이익 데이터 없음"),
          fitType: perGood ? "GOOD" : (perValid ? "WARN" : "BAD"), tipVerdict: perGood ? "● 밸류에이션 매력 높음 (투자 적합)" : (perValid ? "▲ 고성장주 여부 병행 확인 필요" : (stock.isLoss ? "✕ 적자 기업 (피터 린치 부적합)" : "✕ 데이터 없음"))
        }}));

        if (state.slot5Master === "greenblatt") {{
          var eyGood = stock.earningsYield >= 8.0 && stock.roic >= 15.0;
          var eyWarn = stock.earningsYield >= 6.0 && stock.roic >= 11.0;
          cards.push(renderMetricCardWithTooltip({{
            title: "EY / ROIC", titleCls: "fv-purple font-bold", valCls: "fv-purple",
            displayVal: fmtPct(stock.earningsYield, false) + " / " + fmtPct(stock.roic, false),
            tipHeader: "마법공식 · EY " + fmtPct(stock.earningsYield, false) + " · ROIC " + fmtPct(stock.roic, false),
            tipCompare: "그린블라트 기준(EY ≥8%, ROIC ≥15%) 대비 " + (eyGood ? "충족 (우량 저평가)" : "미달"),
            fitType: eyGood ? "GOOD" : (eyWarn ? "WARN" : "BAD"), tipVerdict: eyGood ? "● 마법공식 고퀄리티 저평가 적합" : (eyWarn ? "▲ 주의 구간" : "✕ 마법공식 기준 부적합")
          }}));
        }} else {{
          var psrValid = stock.psr > 0, psrGood = psrValid && stock.psr <= 1.5, psrWarn = psrValid && stock.psr <= 2.2;
          cards.push(renderMetricCardWithTooltip({{
            title: "PSR (피셔)", titleCls: "fv-purple font-bold", valCls: "fv-purple",
            displayVal: psrValid ? (stock.psr.toFixed(2) + "배") : "N/A",
            tipHeader: "PSR (피셔) : " + (psrValid ? stock.psr.toFixed(2) + "배" : "N/A"),
            tipCompare: psrValid ? ("켄 피셔 기준(≤1.5배) 대비 " + (psrGood ? "낮음 (저평가 구간)" : "높음 (" + (stock.psr - 1.5).toFixed(2) + "배 초과)")) : "매출 데이터 부족",
            fitType: psrGood ? "GOOD" : (psrWarn ? "WARN" : "BAD"), tipVerdict: psrGood ? "● 켄 피셔 슈퍼스톡 기준 적합" : (psrWarn ? "▲ 주의 구간 (2.2배 이하)" : "✕ 켄 피셔 기준 부적합")
          }}));
        }}

        var pegyValid = isNum(stock.pegy) && stock.pegy > 0 && stock.pegy < 50, pegyGood = pegyValid && stock.pegy <= 1.0, pegyWarn = pegyValid && stock.pegy <= 1.3;
        cards.push(renderMetricCardWithTooltip({{
          title: "PEGY / 배당", displayVal: (pegyValid ? stock.pegy.toFixed(2) : "N/A") + " / " + fmtPct(stock.divYield, false),
          tipHeader: "PEGY " + (pegyValid ? stock.pegy.toFixed(2) : "N/A") + " · 배당 " + fmtPct(stock.divYield, false),
          tipCompare: pegyValid ? ("피터 린치 기준(≤1.0) 대비 " + (pegyGood ? "낮음 (성장+배당 대비 저평가)" : "높음 (" + (stock.pegy - 1.0).toFixed(2) + " 초과)")) : "이익성장률 또는 PER 미달",
          fitType: pegyGood ? "GOOD" : (pegyWarn ? "WARN" : "BAD"), tipVerdict: pegyGood ? "● 피터 린치 GARP 기준 적합" : (pegyWarn ? "▲ 주의 구간 (1.3 이하)" : "✕ 피터 린치 기준 부적합")
        }}));

        var roeGood = stock.roe >= 17 && isNum(stock.debtRatio) && stock.debtRatio <= 80, roeWarn = stock.roe >= 12 && isNum(stock.debtRatio) && stock.debtRatio <= 100;
        cards.push(renderMetricCardWithTooltip({{
          title: "ROE / 부채비율", displayVal: fmtPct(stock.roe, false) + " / " + fmtPct(stock.debtRatio, false),
          tipHeader: "ROE " + fmtPct(stock.roe, false) + " · 부채비율 " + fmtPct(stock.debtRatio, false),
          tipCompare: "오닐 ROE 기준(≥17%) " + (stock.roe >= 17 ? "충족" : "미달") + " · 부채 기준(≤80%) " + (!isNum(stock.debtRatio) ? "데이터 없음" : (stock.debtRatio <= 80 ? "안정" : "높음")),
          fitType: roeGood ? "GOOD" : (roeWarn ? "WARN" : "BAD"), tipVerdict: roeGood ? "● 수익성·재무안정성 모두 적합" : (roeWarn ? "▲ 수익성 또는 부채 일부 보완 필요" : "✕ 자본효율·재무건전성 부적합")
        }}));

        var rsGood = stock.rsRating >= 80, rsWarn = stock.rsRating >= 70;
        cards.push(renderMetricCardWithTooltip({{
          title: "RS 상대강도", valCls: rsGood ? "fv-up" : "fv-text-main", displayVal: Math.round(stock.rsRating) + "점",
          tipHeader: "RS 상대강도 : " + Math.round(stock.rsRating) + "점 / 99점",
          tipCompare: "오닐 주도주 기준(≥80점) 대비 " + (rsGood ? "높음 (시장 상위 20% 주도주)" : "낮음 (" + (80 - Math.round(stock.rsRating)) + "점 부족)"),
          fitType: rsGood ? "GOOD" : (rsWarn ? "WARN" : "BAD"), tipVerdict: rsGood ? "● 윌리엄 오닐 모멘텀 기준 적합" : (rsWarn ? "▲ 모멘텀 회복 관찰 구간" : "✕ 시장 대비 상대 약세 (부적합)")
        }}));

        var above50 = stock.price > stock.ma50, gap50 = stock.ma50 > 0 ? ((stock.price - stock.ma50) / stock.ma50 * 100) : 0;
        cards.push(renderMetricCardWithTooltip({{
          title: "50일선", displayVal: fmtPrice(stock.ma50, stock.market),
          tipHeader: "50일 이평선 : " + fmtPrice(stock.ma50, stock.market),
          tipCompare: "현재가 대비 " + fmtPct(gap50, true) + " (" + (above50 ? "50일선 위 지지" : "50일선 하회") + ")",
          fitType: above50 ? "GOOD" : "BAD", tipVerdict: above50 ? "● 중기 추세 양호 (리버모어·미너비니 적합)" : "✕ 중기 추세 이탈 (관망 권장)"
        }}));

        var above150 = stock.price > stock.ma150 && stock.ma50 > stock.ma150, gap150 = stock.ma150 > 0 ? ((stock.price - stock.ma150) / stock.ma150 * 100) : 0;
        cards.push(renderMetricCardWithTooltip({{
          title: "150일선", displayVal: fmtPrice(stock.ma150, stock.market),
          tipHeader: "150일 이평선 : " + fmtPrice(stock.ma150, stock.market),
          tipCompare: "현재가 대비 " + fmtPct(gap150, true) + " · 50일선>150일선 " + (stock.ma50 > stock.ma150 ? "정배열" : "역배열"),
          fitType: above150 ? "GOOD" : "BAD", tipVerdict: above150 ? "● 미너비니 2단계 상승 추세 적합" : "✕ 중장기 이평선 정배열 미충족"
        }}));

        var above200 = stock.price > stock.ma200 && stock.ma200Slope > 0, warn200 = stock.ma200GapPct >= -10.0;
        cards.push(renderMetricCardWithTooltip({{
          title: "200일선", displayVal: fmtPrice(stock.ma200, stock.market),
          tipHeader: "200일 이평선 : " + fmtPrice(stock.ma200, stock.market),
          tipCompare: "200일선 괴리 " + fmtPct(stock.ma200GapPct, true) + " · 기울기 " + (stock.ma200Slope > 0 ? "우상향(상승)" : "하락"),
          fitType: above200 ? "GOOD" : (warn200 ? "WARN" : "BAD"), tipVerdict: above200 ? "● 장기 상승 추세 확인 (투자 적합)" : (warn200 ? "▲ 하방 허용치(≥-10%) 이내" : "✕ 장기 하락 추세 구간 (부적합)")
        }}));

        var fromHighPct = stock.high52w > 0 ? ((stock.price - stock.high52w) / stock.high52w * 100) : 0;
        var fromLowPct = stock.low52w > 0 ? ((stock.price - stock.low52w) / stock.low52w * 100) : 0;
        var highGood = (stock.price >= stock.high52w * 0.75) && (stock.price >= stock.low52w * 1.25);
        cards.push(renderMetricCardWithTooltip({{
          title: "52주 고 / 저", displayVal: fmtPrice(stock.high52w, stock.market) + " / " + fmtPrice(stock.low52w, stock.market),
          tipHeader: "52주 고점 대비 " + fmtPct(fromHighPct, false) + " / 저점 대비 +" + fromLowPct.toFixed(1) + "%",
          tipCompare: "미너비니 기준(고점 -25% 이내 & 저점 +25% 이상) " + (highGood ? "충족" : "미충족"),
          fitType: highGood ? "GOOD" : "BAD", tipVerdict: highGood ? "● 신고가 영역 매물 소화 양호 (적합)" : "✕ 고점 대비 낙폭 과다 또는 바닥권 (부적합)"
        }}));

        return cards.join("\\n");
      }}

      function buildLiveContextSummary() {{
        var all = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
        var slot5Desc = state.slot5Master === "greenblatt"
          ? "5.조엘 그린블라트(마법공식: EY≥8%, ROIC≥15%, 부채≤80%, OCF>0)"
          : "5.켄 피셔(PSR≤1.5배, 200일선괴리≥-10%, 부채비율≤80%, OCF>0)";
        var lines = ["[시스템 기준] 1.윌리엄 오닐(EPS≥25%, 매출≥15% 또는 EPS≥20%, ROE≥17%, RS≥80, OCF>0) | 2.피터 린치(PER>0, PEGY≤1.0, 부채≤80%, OCF>0) | 3.마크 미너비니(트렌드8원칙≥7, 50>150>200 정배열, 200일선 상승) | 4.제시 리버모어(피벗괴리 -2~+10%, 거래량≥1.5x, 50일선↑) | " + slot5Desc];

        if (state.selectedStock) {{
          var s = state.selectedStock;
          var stop7 = s.market === "KR" ? Math.round(s.price * 0.93).toLocaleString() + "원" : "$" + (s.price * 0.93).toFixed(2);
          var stop8 = s.market === "KR" ? Math.round(s.price * 0.92).toLocaleString() + "원" : "$" + (s.price * 0.92).toFixed(2);
          var stop10 = s.market === "KR" ? Math.round(s.price * 0.90).toLocaleString() + "원" : "$" + (s.price * 0.90).toFixed(2);
          lines.push("[현재 정밀진단 종목 상세 데이터]");
          lines.push("- 종목: " + s.name + " (" + s.ticker + ", " + s.market + " " + (s.indices || []).join("/") + ")");
          lines.push("- 현재가: " + fmtPrice(s.price, s.market) + " (전일대비 " + fmtPct(s.changePct, true) + ", 최근 6거래일 등락: " + fmtPct(s.ret6d, true) + ", 최근 20거래일 등락: " + fmtPct(s.ret20d, true) + ")");
          if (s.mcapEok) lines.push("- 현재 시가총액: 약 " + s.mcapEok.toLocaleString() + "억 원");
          lines.push("- 5대 대가 판정: " + getDynamicPassCount(s) + "/5관왕 " + JSON.stringify(s.statuses));
          lines.push("- 밸류에이션(실시간 시총 기준): PER=" + s.per + ", PBR=" + s.pbr + ", PSR=" + s.psr + ", PEGY=" + s.pegy + ", ROE=" + s.roe + "%, ROIC=" + s.roic + "%, 이익수익률EY=" + s.earningsYield + "%, 부채비율=" + s.debtRatio + "%, 분기EPS성장=" + s.epsGrowthQ + "%, 매출성장=" + s.revGrowth + "%");
          lines.push("- 차트/이평선/수급: RS=" + Math.round(s.rsRating) + ", 50일선=" + fmtPrice(s.ma50, s.market) + " (괴리 " + fmtPct(s.ma50GapPct, true) + "), 150일선=" + fmtPrice(s.ma150, s.market) + ", 200일선=" + fmtPrice(s.ma200, s.market) + " (괴리 " + fmtPct(s.ma200GapPct, true) + "), 52주고가=" + fmtPrice(s.high52w, s.market) + ", 20일피벗=" + fmtPrice(s.pivotPrice, s.market) + " (피벗괴리 " + fmtPct(s.pivotGapPct, true) + "), 거래량배수=" + s.volRatio + "x");
          lines.push("- 기계적 손절 기준가: 미너비니(-7%)=" + stop7 + " | 오닐(-8%)=" + stop8 + " | 리버모어(-10%)=" + stop10);
          var serverNews = (window.__MS_DATA__.DETAIL_NEWS && window.__MS_DATA__.DETAIL_NEWS[s.ticker]) || [];
          if (serverNews.length > 0) {{
            lines.push("[서버가 직접 수집한 최신 뉴스·공시 헤드라인]");
            for (var ni = 0; ni < serverNews.length; ni++) lines.push("  * " + serverNews[ni]);
          }}
        }}

        lines.push("[전종목 스캔 상위 주도주 요약]");
        var topSorted = all.slice().sort(function(a, b) {{ return getDynamicPassCount(b) - getDynamicPassCount(a); }}).slice(0, 120);
        for (var i = 0; i < topSorted.length; i++) {{
          var x = topSorted[i];
          lines.push("- " + x.name + "(" + x.ticker + "," + x.market + "): " + getDynamicPassCount(x) + "/5관왕 " + JSON.stringify(x.statuses) + " | 현재가:" + x.price + " | 등락:" + x.changePct + "% | 6일:" + x.ret6d + "% | 거래량:" + x.volRatio + "x | RS:" + Math.round(x.rsRating) + " | PER:" + x.per + " | PSR:" + x.psr + " | EY:" + x.earningsYield + "% | ROIC:" + x.roic + "%");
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
        state.ai.messages.push({{ role: "user", text: q, modeTag: "🎯 실전 타점·리스크·재료 정밀 분석" }});
        state.ai.input = ""; state.ai.loading = true; renderAiDrawer();

        var today = new Date().toLocaleDateString("ko-KR", {{ timeZone: "Asia/Seoul" }});
        var s = state.selectedStock;
        var context = buildLiveContextSummary();
        if (s) context = context.split("[전종목 스캔 상위 주도주 요약]")[0];

        var sysPrompt = [
          "오늘은 " + today + "입니다. 당신은 월스트리트 및 여의도 프랍 트레이딩 데스크 출신의 수석 퀀트·매매 전략 애널리스트입니다.",
          "서론이나 '단정적으로 답변드릴 수 없습니다', '신중히 판단하시기 바랍니다' 같은 교과서적 양비론·면책 문구를 절대 쓰지 말고 첫 문장부터 핵심 결론으로 직설적으로 답하세요.",
          "1) [현재 위치 & 과열/밸류 진단]: 현재가, 최근 6거래일/20거래일 급등폭, 50일선·200일선 이격도(%), 실시간 PER·PSR·EY 수치를 근거로 지금이 추격 매수 위험 구간인지 눌림목/돌파 초입인지 명확히 판정하세요.",
          "2) [재료·공시·수급 체크]: 제공된 최신 뉴스·공시 헤드라인과 거래량 배수(volRatio)를 바탕으로 상승 재료의 강도와 수급 지속성을 짚어주세요.",
          "3) [실전 진입·손절·비중 전략]: 추격 자제 후 눌림목 대기 가격대와 오닐(-8%)·리버모어(-10%) 기준 구체적 손절 가격(원/$)을 제시하세요.",
          "4) 확인되지 않은 뉴스나 수치는 절대 지어내지 말고, 없는 항목은 '데이터 없음'으로 간결히 표기하세요. 한국어로 1,500자 이내 불릿 정리.",
          s ? ("현재 질문 대상 종목은 " + s.name + "(" + s.ticker + ")입니다.") : "",
          "\\n" + context
        ].join("\\n");

        var contents = state.ai.messages.filter(function (m) {{ return !m.isError; }}).slice(-7).map(function (m) {{
          return {{ role: m.role === "user" ? "user" : "model", parts: [{{ text: m.raw || m.text }}] }};
        }});
        while (contents.length && contents[0].role !== "user") contents.shift();

        var models = ["gemini-2.5-flash", "gemini-3.5-flash-lite", "gemini-3-flash-preview"];
        var errors = [], reply = "", sources = [], usedModel = "";
        var passes = state.ai.forceResearch ? [true, false] : [false];

        for (var p = 0; p < passes.length && !reply; p++) {{
          for (var i = 0; i < models.length && !reply; i++) {{
            var body = {{
              systemInstruction: {{ parts: [{{ text: sysPrompt }}] }},
              contents: contents,
              generationConfig: {{ temperature: 0.3, maxOutputTokens: 4096 }}
            }};
            if (passes[p]) body.tools = [{{ googleSearch: {{}} }}];
            var label = models[i] + (passes[p] ? " (웹검색)" : "");
            try {{
              var res = await _origFetch("https://generativelanguage.googleapis.com/v1beta/models/" + models[i] + ":generateContent", {{
                method: "POST",
                headers: {{ "Content-Type": "application/json", "x-goog-api-key": key }},
                body: JSON.stringify(body)
              }});
              var data = await res.json();
              if (!res.ok) {{
                errors.push(label + ": " + res.status + " " + ((data.error && data.error.message) || ""));
                continue;
              }}
              var cand = (data.candidates && data.candidates[0]) || {{}};
              reply = ((cand.content && cand.content.parts) || []).filter(function (x) {{ return !x.thought; }}).map(function (x) {{ return x.text || ""; }}).join("");
              if (!reply) {{
                errors.push(label + ": 빈 응답");
                continue;
              }}
              usedModel = models[i];
              var chunks = (cand.groundingMetadata && cand.groundingMetadata.groundingChunks) || [];
              sources = chunks.filter(function (c) {{ return c.web && c.web.uri; }}).slice(0, 5).map(function (c) {{ return {{ title: c.web.title || "출처", url: c.web.uri }}; }});
            }} catch (err) {{
              errors.push(label + ": " + String(err.message || err));
            }}
          }}
        }}

        if (reply) {{
          state.ai.messages.push({{ role: "assistant", text: reply + "\\n\\n— " + usedModel, raw: reply, sources: sources }});
        }} else {{
          state.ai.messages.push({{ role: "assistant", isError: true, text: "⚠ API 호출 오류\\n" + errors.join("\\n") }});
        }}
        state.ai.loading = false; renderAiDrawer();
      }}

      function formatAiMarkdown(txt) {{ return esc(txt).replace(/\\*\\*(.+?)\\*\\*/g, "<strong class=\\"fv-text-main font-extrabold\\">$1</strong>").replace(/\\n/g, "<br>"); }}

      function renderAiDrawer() {{
        var root = document.getElementById("ai-drawer-root");
        if (!root) return;
        if (!state.ai.open) {{ root.style.display = "none"; root.innerHTML = ""; return; }}
        root.style.display = "flex";
        var html = [];
        html.push("<div class=\\"px-4 py-3 border-b border-[var(--border-main)] fv-sub flex items-center justify-between shrink-0\\">");
        html.push("  <div><div class=\\"text-sm font-extrabold fv-text-main flex items-center gap-1.5\\">✨ Gemini 실전 트레이딩 애널리스트</div><div class=\\"text-[11px] text-indigo-500 font-semibold\\">" + (state.selectedStock ? ("현재 선택: " + esc(state.selectedStock.name) + " (" + esc(state.selectedStock.ticker) + ")") : "종목 선택 후 타점·과열·손절가·재료 질문") + "</div></div>");
        html.push("  <button type=\\"button\\" data-action=\\"close-ai-drawer\\" class=\\"px-2.5 py-1 rounded-lg text-xs font-bold fv-card fv-text-sub hover:opacity-80\\">✕ 닫기</button>");
        html.push("</div>");
        if (!state.ai.apiKey) {{
          html.push("<div class=\\"px-4 py-2 bg-amber-500/15 border-b border-amber-500/30 flex items-center gap-2 shrink-0\\"><input type=\\"password\\" data-action=\\"ai-key-input\\" placeholder=\\"Gemini API Key 입력 후 저장\\" class=\\"flex-1 px-2.5 py-1.5 rounded-lg fv-input text-xs outline-none\\" /><button type=\\"button\\" data-action=\\"save-ai-key\\" class=\\"px-3 py-1.5 rounded-lg bg-amber-500 text-white text-xs font-extrabold\\">저장</button></div>");
        }}
        html.push("<div class=\\"px-3.5 py-2 border-b border-[var(--border-main)] fv-sub space-y-1.5 shrink-0\\">");
        html.push("  <div class=\\"flex items-center justify-between gap-2\\"><span class=\\"text-[10px] font-bold fv-text-muted\\">서버 뉴스·공시·이평선 실시간 연동됨</span><button type=\\"button\\" data-action=\\"toggle-ai-research\\" class=\\"px-2 py-0.5 rounded-md text-[10px] font-bold border " + (state.ai.forceResearch ? "bg-emerald-500/20 fv-up border-emerald-500/45" : "fv-card fv-text-sub") + "\\">" + (state.ai.forceResearch ? "🌐 Google 웹검색 강제 ON" : "⚡ 서버 직결 분석 (429 방지)") + "</button></div>");
        var quickPrompts = state.selectedStock
          ? [state.selectedStock.name + " 지금 들어가도 될까? 과열도·손절가·타점 분석해줘", state.selectedStock.name + "의 5대 대가 통과·탈락 사유와 가장 맞는 전략은?", "오늘 단기추세추종으로 바로 매매할 종목 추천해줘"]
          : ["오늘 단기추세추종으로 바로 매매할 종목과 손절가 알려줘", "현재 3관왕 이상 주도주 핵심 비교해줘", "린치+마법공식 저평가 우량주 추천해줘"];
        html.push("  <div class=\\"flex flex-wrap gap-1.5\\">");
        for (var qp = 0; qp < quickPrompts.length; qp++) html.push("<button type=\\"button\\" data-action=\\"ai-quick-ask\\" data-q=\\"" + esc(quickPrompts[qp]) + "\\" class=\\"px-2.5 py-1 rounded-lg text-[11px] fv-card hover:border-indigo-500 fv-text-sub text-left\\">💬 " + esc(quickPrompts[qp]) + "</button>");
        html.push("  </div></div>");
        html.push("<div id=\\"ai-chat-scroll\\" class=\\"flex-1 p-3.5 overflow-y-auto space-y-2.5 text-xs leading-relaxed min-h-0\\">");
        for (var m = 0; m < state.ai.messages.length; m++) {{
          var msg = state.ai.messages[m];
          if (msg.role === "user") html.push("<div class=\\"flex justify-end\\"><div class=\\"max-w-[85%] bg-indigo-600 text-white px-3.5 py-2 rounded-2xl rounded-tr-sm font-medium shadow-sm\\">" + (msg.modeTag ? "<div class=\\"text-[10px] text-indigo-200 mb-0.5\\">" + esc(msg.modeTag) + "</div>" : "") + esc(msg.text) + "</div></div>");
          else html.push("<div class=\\"flex justify-start\\"><div class=\\"max-w-[92%] fv-sub fv-text-main px-3.5 py-2.5 rounded-2xl rounded-tl-sm\\">" + formatAiMarkdown(msg.text) + (msg.sources || []).map(function (c) {{ return /^https?:/.test(c.url) ? "<div><a class=\\"fv-blue underline\\" target=\\"_blank\\" rel=\\"noopener\\" href=\\"" + esc(c.url) + "\\">" + esc(c.title) + "</a></div>" : ""; }}).join("") + "</div></div>");
        }}
        if (state.ai.loading) html.push("<div class=\\"flex justify-start\\"><div class=\\"fv-sub border-indigo-500/40 text-indigo-500 px-3.5 py-2 rounded-2xl font-bold\\">⏳ 이평선 이격·과열도·밸류에이션·뉴스를 정밀 분석 중입니다...</div></div>");
        html.push("</div>");
        html.push("<div class=\\"p-3 border-t border-[var(--border-main)] fv-sub flex items-center gap-2 shrink-0\\"><input id=\\"ai-chat-input\\" type=\\"text\\" value=\\"" + esc(state.ai.input) + "\\" placeholder=\\"진입 타점, 과열 여부, 손절가, 재료 질문을 입력하세요...\\" class=\\"flex-1 px-3.5 py-2.5 rounded-xl fv-input focus:border-indigo-500 text-xs outline-none\\" /><button type=\\"button\\" data-action=\\"ai-send-btn\\" class=\\"px-4 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-extrabold shrink-0\\">질문</button></div>");
        root.innerHTML = html.join("\\n");
        var sc = document.getElementById("ai-chat-scroll"); if (sc) sc.scrollTop = sc.scrollHeight;
        var inpEl = document.getElementById("ai-chat-input"); if (inpEl && !state.ai.loading) inpEl.focus();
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
          if (state.minCrowns > 0) {{
            if (state.includeWarn) {{
              var stObj = s.statuses || {{}}, cntW = 0;
              activeKeysAll.forEach(function (k) {{ if (stObj[k] === "PASS" || stObj[k] === "WARN") cntW++; }});
              return cntW >= state.minCrowns;
            }}
            return getDynamicPassCount(s) >= state.minCrowns;
          }}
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
          if (va !== vb) return (va - vb) * dir;
          return (getDynamicPassCount(b) - getDynamicPassCount(a)) || ((b.rsRating || 0) - (a.rsRating || 0));
        }});
        return list;
      }}

      function renderGuidePanel() {{
        var slot5Guide = state.slot5Master === "greenblatt"
          ? "<div class=\\"fv-sub rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold fv-purple\\">5. 조엘 그린블라트 (마법공식)</div><div class=\\"fv-text-sub\\">이익수익률 EY ≥ 8% · 투하자본수익률 ROIC ≥ 15% · 부채비율 ≤ 80% · OCF 흑자</div></div>"
          : "<div class=\\"fv-sub rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold fv-purple\\">5. 켄 피셔 (PSR)</div><div class=\\"fv-text-sub\\">PSR ≤ 1.5배 · 200일선 추세 괴리 ≥ -10% · 부채비율 ≤ 80% · OCF 흑자</div></div>";
        return "<section class=\\"fv-card border-emerald-500/40 rounded-2xl p-4 sm:p-5 space-y-3\\">" +
          "<div class=\\"flex items-center justify-between gap-2\\"><h2 class=\\"text-sm sm:text-base font-extrabold fv-text-main\\">⚙ 5대 투자 대가 엄격 검증 기준</h2><button type=\\"button\\" data-action=\\"close-guide\\" class=\\"px-2.5 py-1 rounded-lg text-xs font-bold fv-sub fv-text-sub\\">✕ 닫기</button></div>" +
          "<div class=\\"grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 text-xs\\">" +
          "<div class=\\"fv-sub rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold fv-up\\">1. 윌리엄 오닐 (CAN SLIM)</div><div class=\\"fv-text-sub\\">EPS ≥ 25% · 매출 ≥ 15% · ROE ≥ 17% · RS ≥ 80 · OCF 흑자</div></div>" +
          "<div class=\\"fv-sub rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold fv-gold\\">2. 피터 린치 (GARP)</div><div class=\\"fv-text-sub\\">PER &gt; 0 · 배당포함 PEGY ≤ 1.0 · 부채비율 ≤ 80% · OCF 흑자</div></div>" +
          "<div class=\\"fv-sub rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold fv-blue\\">3. 마크 미너비니 (SEPA)</div><div class=\\"fv-text-sub\\">트렌드 템플릿 8원칙 정배열 · 주간변동성 ≤ 6.5% · 월간 ≤ 9.5%</div></div>" +
          "<div class=\\"fv-sub rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold fv-down\\">4. 제시 리버모어 (PIVOT)</div><div class=\\"fv-text-sub\\">피벗 저항선 -2% ~ +10% 돌파 · 거래량 배수 ≥ 1.5x</div></div>" +
          slot5Guide + "</div></section>";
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
        if (bars.length === 0) {{
          box.innerHTML = "<div class=\\"text-center space-y-2\\"><div class=\\"fv-text-sub font-bold\\">차트 데이터가 아직 캐시에 없습니다.</div><button type=\\"button\\" data-action=\\"force-rescan\\" class=\\"px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-bold\\">🔄 전종목 재스캔으로 차트 채우기</button></div>";
          return;
        }}
        box.textContent = "";
        var isKR = stock.market === "KR", isOnyx = state.theme === "onyx";
        var chart = window.LightweightCharts.createChart(box, {{
          autoSize: true,
          layout: {{ background: {{ type: "solid", color: isOnyx ? "#07090D" : "#FFFFFF" }}, textColor: isOnyx ? "#94A3B8" : "#374151", fontSize: 11 }},
          grid: {{ vertLines: {{ color: isOnyx ? "rgba(42,50,65,0.55)" : "rgba(220,216,204,0.65)" }}, horzLines: {{ color: isOnyx ? "rgba(42,50,65,0.55)" : "rgba(220,216,204,0.65)" }} }},
          rightPriceScale: {{ borderColor: isOnyx ? "#2A3241" : "#DCD8CC" }}, timeScale: {{ borderColor: isOnyx ? "#2A3241" : "#DCD8CC" }},
          crosshair: {{ mode: 0 }},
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
        var tvExtUrl = "https://kr.tradingview.com/chart/?symbol=" + encodeURIComponent(tvSym);
        var finExtUrl = stock.market === "KR" ? ("https://finance.naver.com/item/main.naver?code=" + encodeURIComponent(stock.ticker)) : ("https://finance.yahoo.com/quote/" + encodeURIComponent(stock.ticker));
        var finExtLabel = stock.market === "KR" ? "네이버 증권 ↗" : "Yahoo Finance ↗";
        var switchBtnLabel = state.slot5Master === "greenblatt" ? "⇄ 5번 대가: 켄 피셔(PSR)로 전환" : "⇄ 5번 대가: 그린블라트(마법공식)로 전환";

        var html = ["<div class=\\"space-y-4\\">"];
        html.push("  <div class=\\"flex flex-wrap items-center justify-between gap-3 fv-card rounded-2xl p-4 sm:p-5\\">");
        html.push("    <div class=\\"space-y-1\\">");
        html.push("      <div class=\\"flex flex-wrap items-center gap-2\\">");
        html.push("        <button type=\\"button\\" data-action=\\"back-to-list\\" class=\\"px-3 py-1 rounded-lg text-xs font-bold fv-sub fv-text-sub hover:opacity-80\\">← 목록으로</button>");
        html.push("        <span class=\\"px-2 py-0.5 rounded-md text-[11px] font-bold bg-blue-500/15 fv-blue\\">" + esc(stock.market) + " · " + esc(stock.ticker) + "</span>");
        html.push("        <span class=\\"px-2 py-0.5 rounded-md text-[11px] font-bold bg-emerald-500/15 fv-up\\">" + passNow + "/5 관왕</span>");
        html.push("        <button type=\\"button\\" data-action=\\"switch-slot5\\" class=\\"px-2.5 py-0.5 rounded-md text-[11px] font-bold bg-purple-500/15 fv-purple border border-purple-500/35 hover:opacity-85 whitespace-nowrap\\">" + switchBtnLabel + "</button>");
        html.push("      </div>");
        html.push("      <h2 class=\\"text-xl sm:text-2xl font-extrabold fv-text-main\\">" + esc(stock.name) + "</h2>");
        html.push("      <p class=\\"text-xs fv-text-muted\\">" + esc(stock.indices.join(" · ")) + " · " + esc(stock.sector || "보통주") + " · 기준 " + esc(stock.fetchedAt || "") + " <span class=\\"text-indigo-500 font-semibold ml-1\\">(아래 지표에 마우스를 올리면 해석 말풍선이 표시됩니다)</span></p>");
        html.push("    </div>");
        html.push("    <div class=\\"flex items-center gap-3\\">");
        html.push("      <div class=\\"text-right tabular-nums mr-1\\"><div class=\\"text-2xl font-extrabold fv-text-main\\">" + fmtPrice(stock.price, stock.market) + "</div><div class=\\"text-xs font-bold " + (isNum(stock.changePct) && stock.changePct >= 0 ? "fv-up" : "fv-down") + "\\">" + fmtPct(stock.changePct, true) + "</div></div>");
        html.push("      <button type=\\"button\\" data-action=\\"ask-ai-about-stock\\" class=\\"px-3.5 py-2.5 rounded-xl text-xs font-extrabold bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm\\">✨ AI 분석 질문</button>");
        html.push("      <button type=\\"button\\" data-action=\\"open-stock-backtest\\" data-ticker=\\"" + esc(stock.ticker) + "\\" data-name=\\"" + esc(stock.name) + "\\" data-market=\\"" + esc(stock.market) + "\\" class=\\"px-3.5 py-2.5 rounded-xl text-xs font-bold bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 fv-gold\\">📊 일봉 백테스트</button>");
        html.push("    </div>");
        html.push("  </div>");

        html.push("  <div class=\\"grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-9 gap-2 text-xs tabular-nums overflow-visible items-stretch\\">" + buildMetricCardsHtml(stock) + "</div>");

        html.push("  <section class=\\"fv-card rounded-2xl overflow-hidden\\">");
        html.push("    <div class=\\"px-4 py-3 border-b border-[var(--border-main)] flex flex-wrap items-center justify-between gap-2 text-xs\\"><div class=\\"flex items-center gap-2\\"><span class=\\"font-extrabold fv-text-main\\">📈 일봉 차트 (FitValue 차트 엔진)</span><span class=\\"px-2 py-0.5 rounded fv-sub text-[11px] fv-text-sub\\">" + esc(tvSym) + "</span></div><div class=\\"flex items-center gap-2\\"><a href=\\"" + tvExtUrl + "\\" target=\\"_blank\\" rel=\\"noopener noreferrer\\" class=\\"px-2.5 py-1 rounded-lg bg-blue-500/15 border border-blue-500/35 fv-blue font-bold\\">TradingView 크게 보기 ↗</a><a href=\\"" + finExtUrl + "\\" target=\\"_blank\\" rel=\\"noopener noreferrer\\" class=\\"px-2.5 py-1 rounded-lg fv-sub fv-text-sub font-bold\\">" + finExtLabel + "</a></div></div>");
        html.push("    <div class=\\"w-full h-[400px] relative\\"><div class=\\"absolute top-2 left-3 z-10 flex gap-3 text-[11px] font-bold pointer-events-none\\"><span class=\\"fv-gold\\">━ 50일선</span><span class=\\"fv-purple\\">━ 150일선</span><span class=\\"fv-up\\">━ 200일선</span></div><div id=\\"lw_chart_box\\" class=\\"w-full h-full flex items-center justify-center text-xs fv-text-muted\\">일봉 차트 불러오는 중…</div></div>");
        html.push("  </section>");

        html.push("  <div class=\\"grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4\\">");
        for (var ei = 0; ei < evals.length; ei++) {{
          var ev = evals[ei], bdr = ev.status === "PASS" ? "border-l-emerald-500" : ev.status === "WARN" ? "border-l-amber-500" : "border-l-rose-500";
          html.push("    <article class=\\"fv-card border-l-4 " + bdr + " rounded-2xl p-5 space-y-3\\">");
          html.push("      <div class=\\"flex items-start justify-between gap-2\\"><div class=\\"flex items-center gap-3\\">" + getMasterAvatarSvg(ev.id, "w-11 h-11") + "<div><span class=\\"text-[11px] font-bold fv-blue\\">" + ev.step + "단계 · " + esc(ev.role) + "</span><h3 class=\\"text-base font-extrabold fv-text-main mt-0.5\\">" + esc(ev.master) + "</h3></div></div>" + renderStatusPill(ev.status) + "</div>");
          html.push("      <div class=\\"space-y-2 pt-1\\">");
          for (var ci = 0; ci < ev.checks.length; ci++) {{
            var chk = ev.checks[ci], badge = chk.ok === true ? "<span class=\\"fv-up font-bold\\">✓</span>" : chk.ok === false ? "<span class=\\"fv-down font-bold\\">✕</span>" : "<span class=\\"fv-text-muted font-bold\\">?</span>";
            html.push("        <div class=\\"flex items-center justify-between text-xs fv-sub px-3 py-2 rounded-lg\\"><span class=\\"fv-text-sub\\">" + esc(chk.label) + "</span><span class=\\"tabular-nums font-bold fv-text-main flex items-center gap-2\\">" + esc(chk.val) + " " + badge + "</span></div>");
          }}
          html.push("      </div></article>");
        }}
        html.push("  </div></div>");
        return html.join("\\n");
      }}

      // =========================================================
      // 5대 대가 백테스터
      // =========================================================
      function getMasterBtSpecs() {{
        var slot5Bt = state.slot5Master === "greenblatt"
          ? {{ id: "greenblatt", name: "조엘 그린블라트", tag: "마법공식 · 자본효율 가치", buyRule: "매수: 200일선 위 우량가치 돌파 20% 진입 → +10%시 +10% 추가 (최대 30%)", sellRule: "청산: 200일 장기 추세선 이탈 또는 목표 수익률 +40% 도달 시 청산", ring: "ring-2 ring-teal-500 border-teal-500", badgeCls: "fv-purple" }}
          : {{ id: "fisher", name: "켄 피셔", tag: "PSR · 슈퍼스톡 가치추세", buyRule: "매수: 200일선 위 50일선 돌파 20% 진입 → +10% 상승 시 +10% 추가 (최대 30%)", sellRule: "청산: 200일 장기 추세선 이탈 또는 목표 수익률 +45% 도달 시 청산", ring: "ring-2 ring-purple-500 border-purple-500", badgeCls: "fv-purple" }};
        return [
          {{ id: "oneil", name: "윌리엄 오닐", tag: "CAN SLIM · 역피라미드", buyRule: "매수: 12.5% 진입 → +2.5%시 +7.5% → +5%시 +5% (최대 25%)", sellRule: "청산: -8% 손절 · +25% 익절 (3주내 +20%시 8주 보유 후 50일선)", ring: "ring-2 ring-emerald-500 border-emerald-500", badgeCls: "fv-up" }},
          {{ id: "lynch", name: "피터 린치", tag: "GARP · 확신 분할", buyRule: "매수: 15% 진입 → 200일선 위 -5% 눌림/또는 +8%시 +10% (최대 25%)", sellRule: "청산: 기계적 % 손절 없음 · 200일 장기 추세선 이탈까지 보유", ring: "ring-2 ring-amber-500 border-amber-500", badgeCls: "fv-gold" }},
          {{ id: "minervini", name: "마크 미너비니", tag: "SEPA · 2단 파일럿", buyRule: "매수: 12.5% 파일럿 진입 → +4% 상승 확인 시 +12.5% 불타기 (최대 25%)", sellRule: "청산: -7% 타이트 손절 · +15%시 본절(0%) 보호 · 20일선 이탈", ring: "ring-2 ring-blue-500 border-blue-500", badgeCls: "fv-blue" }},
          {{ id: "livermore", name: "제시 리버모어", tag: "원전 3단 프로빙", buyRule: "매수: 5% 정찰병 → +3%시 +10% → +7%시 +10% 불타기 (최대 25%)", sellRule: "청산: -10% 엄격 손절 · 고점 원데이 리버설 또는 50일선 이탈", ring: "ring-2 ring-rose-500 border-rose-500", badgeCls: "fv-down" }},
          slot5Bt
        ];
      }}

      function getBtStrategyList() {{
        var s5Name = state.slot5Master === "greenblatt" ? "그린블라트 마법공식" : "켄 피셔 PSR";
        return [
          {{ key: "SHORT_TREND", label: "🚀 단기추세추종 (당일 수급·돌파)" }},
          {{ key: "CROWN3", label: "3관왕 이상 (자유조합)" }}, {{ key: "CROWN2", label: "2관왕 이상 (자유조합)" }},
          {{ key: "SLOT5_PASS", label: s5Name + " 통과 종목군" }}, {{ key: "LYNCH_SLOT5", label: "린치 + " + s5Name + " 동시 통과" }},
          {{ key: "PIPE3", label: "1·2·3단계 순차 통과" }}, {{ key: "CURRENT", label: "현재 화면 필터 종목" }}
        ];
      }}

      function getBacktestStrategyStocks(market, strategyKey) {{
        var base = state.stocksByMarket[market] || [], s5 = state.slot5Master, list = [];
        if (strategyKey === "SHORT_TREND") list = base.filter(isShortTermTrendMomentum);
        else if (strategyKey === "PIPE3") list = base.filter(function (s) {{ return getDynamicPipelineStage(s) >= 3; }});
        else if (strategyKey === "CROWN3") list = base.filter(function (s) {{ return getDynamicPassCount(s) >= 3; }});
        else if (strategyKey === "CROWN2") list = base.filter(function (s) {{ return getDynamicPassCount(s) >= 2; }});
        else if (strategyKey === "SLOT5_PASS") list = base.filter(function (s) {{ return s.statuses && s.statuses[s5] === "PASS"; }});
        else if (strategyKey === "LYNCH_SLOT5") list = base.filter(function (s) {{ return s.statuses && s.statuses.lynch === "PASS" && s.statuses[s5] === "PASS"; }});
        else list = market === state.market ? getFilteredStocks(base) : base.slice();
        list.sort(function (a, b) {{ return (getDynamicPassCount(b) - getDynamicPassCount(a)) || ((b.rsRating || 0) - (a.rsRating || 0)); }});
        return list;
      }}

      function calcSmaAt(bars, idx, period) {{ if (idx < period - 1) return null; var s = 0; for (var i = idx - period + 1; i <= idx; i++) s += bars[i].close; return s / period; }}
      function calcAvgVolAt(bars, idx, period) {{ if (idx < period) return null; var s = 0; for (var i = idx - period; i < idx; i++) s += (bars[i].volume || 0); return s / period; }}
      function calcPrevHighAt(bars, idx, period) {{ if (idx < period) return null; var hi = 0; for (var i = idx - period; i < idx; i++) if (bars[i].high > hi) hi = bars[i].high; return hi; }}
      function getSimStartIdx(bars) {{ return bars.length > 210 ? 200 : Math.min(20, Math.floor(bars.length / 3)); }}

      function simulateMasterOnBars(masterId, stockInfo, bars) {{
        var trades = [];
        if (!Array.isArray(bars) || bars.length < 25) return trades;
        var startIdx = getSimStartIdx(bars);
        var pos = null, cooldownUntil = -1;
        function addFill(i, w) {{ var px = bars[i].close; pos.avgPrice = (pos.avgPrice * pos.weight + px * w) / (pos.weight + w); pos.weight += w; pos.fills.push({{ date: bars[i].date, price: px, w: w }}); }}
        function closePos(i, px, reason) {{ trades.push({{ ticker: stockInfo.ticker, name: stockInfo.name, entryDate: pos.entryDate, exitDate: bars[i].date, exitPx: px, fills: pos.fills, planWeight: pos.weight, reason: reason, open: false }}); pos = null; cooldownUntil = i + 5; }}
        function stopPx(bar, px) {{ return isNum(bar.open) && bar.open > 0 ? Math.min(px, bar.open) : px; }}
        function targetPx(bar, px) {{ return isNum(bar.open) && bar.open > 0 ? Math.max(px, bar.open) : px; }}

        for (var i = startIdx; i < bars.length; i++) {{
          var bar = bars[i], sma20 = calcSmaAt(bars, i, 20), sma50 = calcSmaAt(bars, i, 50), sma200 = calcSmaAt(bars, i, 200), avgVol20 = calcAvgVolAt(bars, i, 20), prevHigh20 = calcPrevHighAt(bars, i, 20), close = bar.close;
          if (!pos) {{
            if (i < cooldownUntil) continue;
            if (!(sma50 !== null && close > sma50 && (sma200 === null || close > sma200))) continue;
            var isBreakout = prevHigh20 !== null && close >= prevHigh20 * 0.995, volSurge = avgVol20 !== null && avgVol20 > 0 ? (bar.volume >= avgVol20 * 1.25) : true, initW = 0;
            if (masterId === "lynch") {{ if (close > sma50 && isBreakout) initW = 0.15; }}
            else if (masterId === "fisher" || masterId === "greenblatt") {{ if (close > sma50) initW = 0.20; }}
            else if (isBreakout && volSurge) initW = masterId === "livermore" ? 0.05 : 0.125;
            if (initW > 0) pos = {{ entryIdx: i, entryDate: bar.date, avgPrice: close, weight: initW, stage: 1, peak: close, added: false, hold8w: false, beProtect: false, fills: [{{ date: bar.date, price: close, w: initW }}] }};
            continue;
          }}
          if (bar.high > pos.peak) pos.peak = bar.high;
          var heldDays = i - pos.entryIdx, currRet = (close - pos.avgPrice) / pos.avgPrice, lowRet = (bar.low - pos.avgPrice) / pos.avgPrice, highRet = (bar.high - pos.avgPrice) / pos.avgPrice;
          if (masterId === "oneil") {{
            if (heldDays <= 15 && highRet >= 0.20) pos.hold8w = true;
            if (lowRet <= -0.08) {{ closePos(i, stopPx(bar, pos.avgPrice * 0.92), "-8% 손절"); continue; }}
            if (!pos.hold8w && highRet >= 0.25) {{ closePos(i, targetPx(bar, pos.avgPrice * 1.25), "+25% 목표익절"); continue; }}
            if (pos.hold8w && heldDays >= 40 && sma50 !== null && close < sma50) {{ closePos(i, close, "8주보유 후 50일선 이탈"); continue; }}
            if (pos.stage === 1 && currRet >= 0.025) {{ addFill(i, 0.075); pos.stage = 2; }} else if (pos.stage === 2 && currRet >= 0.05) {{ addFill(i, 0.05); pos.stage = 3; }}
          }} else if (masterId === "lynch") {{
            if (sma200 !== null && close < sma200 && heldDays >= 5) {{ closePos(i, close, "200일선 이탈"); continue; }}
            if (!pos.added && (currRet <= -0.05 || currRet >= 0.08)) {{ addFill(i, 0.10); pos.added = true; }}
          }} else if (masterId === "fisher" || masterId === "greenblatt") {{
            var tpTarget = masterId === "greenblatt" ? 0.40 : 0.45;
            if (highRet >= tpTarget) {{ closePos(i, targetPx(bar, pos.avgPrice * (1 + tpTarget)), "+" + Math.round(tpTarget * 100) + "% 목표 익절"); continue; }}
            if (sma200 !== null && close < sma200 * 0.95 && heldDays >= 10) {{ closePos(i, close, "200일 추세선 이탈"); continue; }}
            if (!pos.added && currRet >= 0.10) {{ addFill(i, 0.10); pos.added = true; }}
          }} else if (masterId === "minervini") {{
            if (highRet >= 0.15) pos.beProtect = true;
            if (lowRet <= -0.07) {{ closePos(i, stopPx(bar, pos.avgPrice * 0.93), "-7% 손절"); continue; }}
            if (pos.beProtect && lowRet <= 0) {{ closePos(i, stopPx(bar, pos.avgPrice), "본절(0%) 보호"); continue; }}
            if (heldDays >= 5 && sma20 !== null && close < sma20) {{ closePos(i, close, "20일선 이탈"); continue; }}
            if (pos.stage === 1 && currRet >= 0.04) {{ addFill(i, 0.125); pos.stage = 2; }}
          }} else {{
            var prevBar = bars[i - 1], oneDayRev = heldDays >= 5 && bar.high >= pos.peak * 0.99 && prevBar && close < prevBar.low && avgVol20 !== null && bar.volume >= avgVol20 * 1.6;
            if (lowRet <= -0.10) {{ closePos(i, stopPx(bar, pos.avgPrice * 0.90), "-10% 손절"); continue; }}
            if (oneDayRev) {{ closePos(i, close, "원데이 리버설"); continue; }}
            if (heldDays >= 5 && sma50 !== null && close < sma50) {{ closePos(i, close, "50일선 이탈"); continue; }}
            if (pos.stage === 1 && currRet >= 0.03) {{ addFill(i, 0.10); pos.stage = 2; }} else if (pos.stage === 2 && currRet >= 0.07) {{ addFill(i, 0.10); pos.stage = 3; }}
          }}
        }}
        if (pos) {{ var lastBar = bars[bars.length - 1]; trades.push({{ ticker: stockInfo.ticker, name: stockInfo.name, entryDate: pos.entryDate, exitDate: lastBar.date, exitPx: lastBar.close, fills: pos.fills, planWeight: pos.weight, reason: "보유중(평가)", open: true }}); }}
        return trades;
      }}

      function runMasterPortfolio(plans, barsByTicker) {{
        var closeByTicker = {{}}, dateSet = {{}};
        for (var tk in barsByTicker) {{
          var m = {{}}, bs = barsByTicker[tk], sIdx = getSimStartIdx(bs);
          var simStart = bs[sIdx];
          for (var b = 0; b < bs.length; b++) {{ m[bs[b].date] = bs[b].close; if (simStart && bs[b].date >= simStart.date) dateSet[bs[b].date] = true; }}
          closeByTicker[tk] = m;
        }}
        var dates = Object.keys(dateSet).sort(), fillsByDate = {{}}, exitsByDate = {{}};
        for (var p = 0; p < plans.length; p++) {{
          var pl = plans[p]; pl.idx = p;
          for (var f = 0; f < pl.fills.length; f++) (fillsByDate[pl.fills[f].date] = fillsByDate[pl.fills[f].date] || []).push({{ plan: pl, fill: pl.fills[f], first: f === 0 }});
          if (!pl.open) (exitsByDate[pl.exitDate] = exitsByDate[pl.exitDate] || []).push(pl);
        }}
        var cash = 1, equity = 1, peak = 1, mdd = 0, holdings = {{}}, lastClose = {{}}, executed = [];
        for (var d = 0; d < dates.length; d++) {{
          var dt = dates[d];
          for (var t2 in closeByTicker) if (closeByTicker[t2][dt] !== undefined) lastClose[t2] = closeByTicker[t2][dt];
          var exits = exitsByDate[dt] || [];
          for (var e = 0; e < exits.length; e++) {{ var h = holdings[exits[e].idx]; if (!h) continue; h.exitValue = h.shares * exits[e].exitPx; cash += h.exitValue; executed.push(h); delete holdings[exits[e].idx]; }}
          var fills = fillsByDate[dt] || [];
          for (var q = 0; q < fills.length; q++) {{
            var ev = fills[q], hh = holdings[ev.plan.idx];
            if (!ev.first && !hh) continue;
            var amount = Math.min(ev.fill.w * equity, cash);
            if (amount < equity * 0.005) continue;
            if (!hh) {{ hh = {{ plan: ev.plan, shares: 0, cost: 0, entryEquity: equity }}; holdings[ev.plan.idx] = hh; }}
            hh.shares += amount / ev.fill.price; hh.cost += amount; cash -= amount;
          }}
          var mv = 0;
          for (var hk in holdings) {{ var hd = holdings[hk], lc = lastClose[hd.plan.ticker]; mv += isNum(lc) ? hd.shares * lc : hd.cost; }}
          equity = cash + mv; if (equity > peak) peak = equity;
          var ddv = ((equity - peak) / peak) * 100; if (ddv < mdd) mdd = ddv;
        }}
        for (var hk2 in holdings) {{ var ho = holdings[hk2], lc2 = lastClose[ho.plan.ticker]; ho.exitValue = ho.shares * (isNum(lc2) ? lc2 : ho.plan.exitPx); executed.push(ho); }}
        var trades = executed.map(function (x) {{ return {{ ticker: x.plan.ticker, name: x.plan.name, entryDate: x.plan.entryDate, exitDate: x.plan.exitDate, rawRetPct: x.cost > 0 ? (x.exitValue / x.cost - 1) * 100 : 0, reason: x.plan.reason }}; }});
        trades.sort(function (a, b) {{ return String(b.exitDate).localeCompare(String(a.exitDate)); }});
        var wins = 0, losses = 0, sumWin = 0, sumLoss = 0;
        for (var i = 0; i < trades.length; i++) {{ var r = trades[i].rawRetPct; if (r > 0) {{ wins++; sumWin += r; }} else {{ losses++; sumLoss += Math.abs(r); }} }}
        var total = trades.length, avgWin = wins > 0 ? sumWin / wins : 0, avgLoss = losses > 0 ? sumLoss / losses : 0;
        return {{ totalReturnPct: (equity - 1) * 100, winRate: total > 0 ? (wins / total) * 100 : 0, profitFactor: avgLoss > 0 ? (avgWin / avgLoss) : (wins > 0 ? 9.99 : 0), mdd: mdd, wins: wins, losses: losses, startDate: dates[0] || "", endDate: dates[dates.length - 1] || "", trades: trades }};
      }}

      function calcBuyHoldBenchmark(barsByTicker) {{
        var rets = [];
        for (var tk in barsByTicker) {{
          var bs = barsByTicker[tk], sIdx = getSimStartIdx(bs);
          if (bs[sIdx] && bs[bs.length - 1] && bs[sIdx].close > 0) rets.push(bs[bs.length - 1].close / bs[sIdx].close - 1);
        }}
        return rets.length ? (rets.reduce(function (a, b) {{ return a + b; }}, 0) / rets.length) * 100 : null;
      }}

      function executeBacktest() {{
        var bt = state.backtest, specs = getMasterBtSpecs(), stratList = getBtStrategyList();
        bt.error = ""; bt.result = null;
        var allStocks = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
        var targets = [], titleLabel = "";
        if (bt.mode === "SINGLE") {{
          var tk = String(bt.ticker || "").trim().toUpperCase();
          var hit = allStocks.find(function (x) {{ return x.ticker.toUpperCase() === tk || x.name.toUpperCase() === tk; }});
          if (!hit) {{ bt.error = "스캔 완료 목록에 없는 종목입니다."; renderBacktestModal(); return; }}
          targets = [hit];
          titleLabel = hit.name + " (" + hit.market + ") — 단일 종목 5대 대가 비교";
        }} else {{
          var matched = getBacktestStrategyStocks(bt.market, bt.strategyKey);
          var stratObj = stratList.find(function (x) {{ return x.key === bt.strategyKey; }});
          if (matched.length === 0) {{ bt.error = "조건을 충족하는 종목이 0개입니다."; renderBacktestModal(); return; }}
          targets = matched.slice(0, bt.sampleLimit || 20);
          titleLabel = (stratObj ? stratObj.label : bt.strategyKey) + " — 5대 투자 대가별 수익률 비교";
        }}
        var loaded = [], maxDate = "";
        for (var i = 0; i < targets.length; i++) {{
          var st = targets[i];
          if (st.bars && st.bars.length >= 25) {{
            loaded.push({{ stock: st, bars: st.bars }});
            var lastD = st.bars[st.bars.length - 1].date;
            if (!maxDate || lastD > maxDate) maxDate = lastD;
          }}
        }}
        if (loaded.length === 0) {{ bt.error = "해당 종목의 일봉 데이터가 부족합니다."; renderBacktestModal(); return; }}
        var bMap = {{}};
        for (var li = 0; li < loaded.length; li++) bMap[loaded[li].stock.ticker] = loaded[li].bars;
        var masters = {{}}, bestId = "oneil", bestRet = -999999;
        for (var k = 0; k < specs.length; k++) {{
          var id = specs[k].id, plans = [];
          for (var si = 0; si < loaded.length; si++) plans = plans.concat(simulateMasterOnBars(id, loaded[si].stock, loaded[si].bars));
          var summary = runMasterPortfolio(plans, bMap);
          masters[id] = summary;
          if (summary.totalReturnPct > bestRet) {{ bestRet = summary.totalReturnPct; bestId = id; }}
        }}
        var anyM = masters[specs[0].id];
        bt.result = {{ market: bt.market, title: titleLabel, period: (anyM.startDate || "").replace(/-/g, ".") + " ~ " + (anyM.endDate || maxDate).replace(/-/g, "."), measuredCount: loaded.length, benchmarkPct: calcBuyHoldBenchmark(bMap), bestId: bestId, masters: masters }};
        renderBacktestModal();
      }}

      function renderBacktestModal() {{
        var root = document.getElementById("backtest-modal-root");
        if (!root) return;
        var bt = state.backtest;
        if (!bt.open) {{ root.classList.add("hidden"); root.style.display = "none"; root.innerHTML = ""; return; }}
        root.classList.remove("hidden"); root.style.display = "flex";
        var specs = getMasterBtSpecs(), stratList = getBtStrategyList();
        if (!specs.some(function (x) {{ return x.id === bt.selectedMaster; }})) bt.selectedMaster = state.slot5Master;

        var html = ["<div class=\\"w-full max-w-6xl fv-card rounded-2xl shadow-2xl overflow-hidden my-auto\\">"];
        html.push("  <div class=\\"px-5 py-4 border-b border-[var(--border-main)] flex flex-wrap items-center justify-between gap-3 fv-sub\\"><div><h2 class=\\"text-base sm:text-lg font-extrabold fv-text-main\\">🏆 FitValue 5대 투자 대가별 수익률 비교 백테스터</h2><p class=\\"text-[11px] fv-text-muted mt-0.5\\">오닐 · 린치 · 미너비니 · 리버모어 · " + (state.slot5Master === "greenblatt" ? "조엘 그린블라트" : "켄 피셔") + " 전략을 실제 일봉으로 검증합니다.</p></div><div class=\\"flex items-center gap-2\\"><div class=\\"inline-flex p-1 rounded-xl fv-card text-xs\\"><button type=\\"button\\" data-action=\\"set-bt-mode\\" data-mode=\\"PORTFOLIO\\" class=\\"px-3 py-1 rounded-lg font-bold " + (bt.mode === "PORTFOLIO" ? "bg-amber-500 text-white" : "fv-text-muted") + "\\">전략 종목군 비교</button><button type=\\"button\\" data-action=\\"set-bt-mode\\" data-mode=\\"SINGLE\\" class=\\"px-3 py-1 rounded-lg font-bold " + (bt.mode === "SINGLE" ? "bg-amber-500 text-white" : "fv-text-muted") + "\\">개별 종목 비교</button></div><button type=\\"button\\" data-action=\\"close-backtest\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold fv-card fv-text-sub\\">✕ 닫기</button></div></div>");
        html.push("  <div class=\\"p-5 space-y-4 max-h-[80vh] overflow-y-auto\\"><div class=\\"fv-sub rounded-xl p-4 space-y-3\\"><div class=\\"flex flex-wrap items-center justify-between gap-2\\"><div class=\\"inline-flex p-1 rounded-xl fv-card text-xs\\"><button type=\\"button\\" data-action=\\"set-bt-market\\" data-market=\\"KR\\" class=\\"px-3 py-1.5 rounded-lg font-bold " + (bt.market === "KR" ? "bg-blue-600 text-white" : "fv-text-muted") + "\\">KR 국내</button><button type=\\"button\\" data-action=\\"set-bt-market\\" data-market=\\"US\\" class=\\"px-3 py-1.5 rounded-lg font-bold " + (bt.market === "US" ? "bg-emerald-600 text-white" : "fv-text-muted") + "\\">US 미국</button></div>" + (bt.mode === "PORTFOLIO" ? "<button type=\\"button\\" data-action=\\"run-backtest\\" class=\\"px-4 py-1.5 rounded-lg text-xs font-extrabold bg-amber-500 text-white\\">▶ 실측 실행</button>" : "<div class=\\"flex items-center gap-2 text-xs\\"><input type=\\"text\\" data-action=\\"bt-ticker-input\\" value=\\"" + esc(bt.ticker) + "\\" placeholder=\\"티커 입력 (예: 005930, NVDA)\\" class=\\"px-3 py-1.5 rounded-lg fv-input w-52 outline-none\\" /><button type=\\"button\\" data-action=\\"run-backtest\\" class=\\"px-4 py-1.5 rounded-lg font-extrabold bg-amber-500 text-white\\">▶ 실측 실행</button></div>") + "</div>");
        if (bt.mode === "PORTFOLIO") {{
          html.push("<div class=\\"flex flex-wrap items-center gap-1.5\\">");
          for (var si = 0; si < stratList.length; si++) {{
            var stItem = stratList[si], cnt = getBacktestStrategyStocks(bt.market, stItem.key).length, isSel = bt.strategyKey === stItem.key;
            html.push("<button type=\\"button\\" data-action=\\"set-bt-strategy\\" data-strategy=\\"" + stItem.key + "\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold " + (isSel ? "bg-emerald-600 text-white" : "fv-card fv-text-sub") + "\\">" + esc(stItem.label) + " (" + cnt + ")</button>");
          }}
          html.push("</div>");
        }}
        html.push("</div>");
        if (bt.error) html.push("<div class=\\"p-5 bg-rose-500/10 border border-rose-500/40 rounded-xl text-xs fv-down\\">⚠ " + esc(bt.error) + "</div>");
        else if (bt.result) {{
          var res = bt.result;
          html.push("<div class=\\"flex flex-wrap items-center justify-between gap-2\\"><div class=\\"text-sm font-extrabold fv-text-main\\">🏆 " + esc(res.title) + "</div><div class=\\"flex items-center gap-2 text-xs\\"><span class=\\"px-2.5 py-1 rounded-lg fv-sub fv-blue font-semibold\\">📅 " + esc(res.period) + "</span>" + (isNum(res.benchmarkPct) ? "<span class=\\"px-2.5 py-1 rounded-lg fv-sub fv-text-sub font-semibold\\">비교: 단순 보유 " + fmtPct(res.benchmarkPct, true) + "</span>" : "") + "</div></div>");
          html.push("<div class=\\"grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5\\">");
          for (var mi = 0; mi < specs.length; mi++) {{
            var spec = specs[mi], mStat = res.masters[spec.id], isPicked = bt.selectedMaster === spec.id, isBest = res.bestId === spec.id;
            html.push("<button type=\\"button\\" data-action=\\"select-bt-master\\" data-master=\\"" + spec.id + "\\" class=\\"text-left rounded-2xl p-3.5 transition-all flex flex-col justify-between " + (isPicked ? ("fv-card " + spec.ring) : "fv-sub hover:opacity-90") + "\\"><div class=\\"space-y-2\\"><div class=\\"flex items-start justify-between gap-1\\"><div class=\\"flex items-center gap-2\\">" + getMasterAvatarSvg(spec.id, "w-9 h-9") + "<div><div class=\\"text-sm font-extrabold fv-text-main\\">" + spec.name + "</div><div class=\\"text-[10px] font-bold " + spec.badgeCls + "\\">" + spec.tag + "</div></div></div>" + (isBest ? "<span class=\\"px-1.5 py-0.5 rounded text-[10px] font-extrabold bg-amber-500/20 fv-gold\\">👑1위</span>" : "") + "</div><div class=\\"text-[10px] fv-text-sub leading-relaxed\\"><div>" + spec.buyRule + "</div><div class=\\"fv-text-muted mt-1\\">" + spec.sellRule + "</div></div></div><div class=\\"mt-3 space-y-2\\"><div class=\\"flex items-baseline justify-between tabular-nums\\"><span class=\\"text-[10px] fv-text-muted\\">누적 복리</span><span class=\\"text-xl font-extrabold " + (mStat.totalReturnPct >= 0 ? "fv-up" : "fv-down") + "\\">" + fmtPct(mStat.totalReturnPct, true) + "</span></div><div class=\\"grid grid-cols-3 gap-1 text-center tabular-nums\\"><div class=\\"fv-card rounded-lg p-1.5\\"><div class=\\"text-[9px] fv-text-muted\\">승률</div><div class=\\"text-[11px] font-extrabold fv-text-main\\">" + mStat.winRate.toFixed(1) + "%</div></div><div class=\\"fv-card rounded-lg p-1.5\\"><div class=\\"text-[9px] fv-text-muted\\">손익비</div><div class=\\"text-[11px] font-extrabold fv-blue\\">" + mStat.profitFactor.toFixed(2) + "</div></div><div class=\\"fv-card rounded-lg p-1.5\\"><div class=\\"text-[9px] fv-text-muted\\">MDD</div><div class=\\"text-[11px] font-extrabold fv-down\\">" + mStat.mdd.toFixed(1) + "%</div></div></div></div></button>");
          }}
          html.push("</div>");
          var selSpec = specs.find(function (x) {{ return x.id === bt.selectedMaster; }}) || specs[0], selStat = res.masters[selSpec.id];
          html.push("<div class=\\"fv-card rounded-xl overflow-hidden\\"><div class=\\"px-4 py-2.5 border-b border-[var(--border-main)] flex items-center justify-between text-xs\\"><span class=\\"font-bold fv-text-main\\">" + selSpec.name + " 상세 매매 내역 (총 " + selStat.trades.length + "건)</span></div><div class=\\"overflow-x-auto max-h-52\\"><table class=\\"w-full text-left text-xs border-collapse\\"><thead class=\\"fv-sub fv-text-muted sticky top-0\\"><tr><th class=\\"px-3 py-2\\">종목</th><th class=\\"px-3 py-2\\">진입일</th><th class=\\"px-3 py-2\\">청산일</th><th class=\\"px-3 py-2 text-right\\">수익률</th><th class=\\"px-3 py-2\\">청산 사유</th></tr></thead><tbody class=\\"divide-y divide-[var(--border-main)]\\">");
          for (var ti = 0; ti < Math.min(selStat.trades.length, 40); ti++) {{
            var tr = selStat.trades[ti];
            html.push("<tr><td class=\\"px-3 py-2 font-bold fv-text-main\\">" + esc(tr.name) + "</td><td class=\\"px-3 py-2 fv-text-sub\\">" + esc(tr.entryDate) + "</td><td class=\\"px-3 py-2 fv-text-sub\\">" + esc(tr.exitDate) + "</td><td class=\\"px-3 py-2 text-right font-bold " + (tr.rawRetPct >= 0 ? "fv-up" : "fv-down") + "\\">" + fmtPct(tr.rawRetPct, true) + "</td><td class=\\"px-3 py-2 fv-text-sub\\">" + esc(tr.reason) + "</td></tr>");
          }}
          html.push("</tbody></table></div></div>");
        }}
        html.push("</div></div>");
        root.innerHTML = html.join("\\n");
      }}

      function renderMain() {{
        var root = document.getElementById("main-root");
        if (!root) return;
        if (state.selectedStock) {{
          root.innerHTML = (state.showGuide ? renderGuidePanel() : "") + renderDetailView(state.selectedStock);
          mountLightweightChart(state.selectedStock);
          return;
        }}

        var scanSt = window.__MS_DATA__.SCAN_STATUS || {{ running: false, krDone: 0, krTotal: 0, usDone: 0, usTotal: 0 }};
        var krDirCnt = scanSt.krTotal || 2500;
        var usDirCnt = scanSt.usTotal || 524;
        var marketStocks = state.stocksByMarket[state.market] || [];
        var meta = state.metaByMarket[state.market];
        var indexScoped = getIndexScoped(marketStocks);
        var filtered = getFilteredStocks(marketStocks);

        var html = [];
        if (window.__MS_DATA__.LOOKUP_WARN) {{
          html.push("<div class=\\"p-3.5 rounded-xl bg-amber-500/15 border border-amber-500/40 text-xs font-bold fv-gold flex items-center justify-between\\"><span>⚠ " + esc(window.__MS_DATA__.LOOKUP_WARN) + "</span><button type=\\"button\\" onclick=\\"this.parentElement.remove()\\" class=\\"underline\\">닫기</button></div>");
        }}
        if (state.showGuide) html.push(renderGuidePanel());

        if (scanSt.running) {{
          html.push("<div class=\\"px-4 py-2.5 rounded-xl bg-blue-500/10 border border-blue-500/35 text-xs flex flex-wrap items-center justify-between gap-2\\"><span class=\\"fv-blue font-bold\\">🔄 전종목 실시간 풀스캔 진행 중: 국내 " + scanSt.krDone.toLocaleString() + " / " + krDirCnt.toLocaleString() + "개 · 미국 " + scanSt.usDone.toLocaleString() + " / " + usDirCnt.toLocaleString() + "개 완료</span><button type=\\"button\\" data-action=\\"sync-scan\\" class=\\"px-2.5 py-1 rounded-lg bg-blue-600 text-white font-bold\\">방금 스캔된 종목 즉시 반영 ↻</button></div>");
        }}

        html.push("<section class=\\"flex flex-wrap items-center justify-between gap-3\\">");
        html.push("  <div class=\\"inline-flex p-1 rounded-2xl fv-card\\">");
        html.push("    <button type=\\"button\\" data-action=\\"set-market\\" data-market=\\"KR\\" class=\\"px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold transition-colors " + (state.market === "KR" ? "bg-blue-600 text-white shadow" : "fv-text-muted") + "\\">KR 국내 전종목 (" + state.stocksByMarket.KR.length.toLocaleString() + " / " + krDirCnt.toLocaleString() + ")</button>");
        html.push("    <button type=\\"button\\" data-action=\\"set-market\\" data-market=\\"US\\" class=\\"px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold transition-colors " + (state.market === "US" ? "bg-emerald-600 text-white shadow" : "fv-text-muted") + "\\">US 미국 전종목 (" + state.stocksByMarket.US.length.toLocaleString() + " / " + usDirCnt.toLocaleString() + ")</button>");
        html.push("  </div>");
        var idxOpts = state.market === "KR" ? [{{ k: "ALL", l: "전체" }}, {{ k: "KOSPI", l: "코스피" }}, {{ k: "KOSDAQ", l: "코스닥" }}] : [{{ k: "ALL", l: "전체" }}, {{ k: "NASDAQ", l: "나스닥" }}, {{ k: "SP500", l: "S&P 500" }}];
        html.push("  <div class=\\"flex items-center gap-1.5\\">");
        for (var ii = 0; ii < idxOpts.length; ii++) {{
          var io = idxOpts[ii];
          html.push("    <button type=\\"button\\" data-action=\\"set-index\\" data-index=\\"" + io.k + "\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold transition-colors " + (state.selectedIndex === io.k ? "bg-slate-900 text-white dark:bg-white dark:text-slate-900 shadow-sm" : "fv-card fv-text-sub") + "\\">" + io.l + "</button>");
        }}
        html.push("  </div></section>");

        var topPicks = indexScoped.filter(function(x) {{ return getDynamicPassCount(x) >= 3; }}).slice(0, 7);
        if (topPicks.length > 0) {{
          html.push("<section class=\\"fv-card rounded-2xl px-4 py-2.5 flex flex-wrap items-center justify-between gap-2\\">");
          html.push("  <div class=\\"flex flex-wrap items-center gap-2\\"><span class=\\"text-xs font-extrabold fv-text-main\\">🔥 전종목 스캔 3·4·5관왕 포착:</span>");
          for (var tp = 0; tp < topPicks.length; tp++) html.push("<button type=\\"button\\" data-action=\\"select-stock\\" data-id=\\"" + esc(topPicks[tp].id) + "\\" class=\\"px-2.5 py-1 rounded-lg text-xs font-bold bg-emerald-500/15 border border-emerald-500/35 fv-up\\">" + esc(topPicks[tp].name) + " (" + getDynamicPassCount(topPicks[tp]) + "/5)</button>");
          html.push("  </div><div class=\\"text-[11px] fv-text-muted\\">" + esc((meta && meta.source) || "") + " · " + esc((meta && meta.updatedAt) || "") + "</div></section>");
        }}

        var s5Key = state.slot5Master;
        var cOneil = countComboMatches(marketStocks, ["oneil"]), cLynch = countComboMatches(marketStocks, ["lynch"]), cMin = countComboMatches(marketStocks, ["minervini"]), cLiv = countComboMatches(marketStocks, ["livermore"]), cSlot5 = countComboMatches(marketStocks, [s5Key]);
        var cCrown2 = indexScoped.filter(function (s) {{ return getDynamicPassCount(s) >= 2; }}).length;
        var cCrown3 = indexScoped.filter(function (s) {{ return getDynamicPassCount(s) >= 3; }}).length;
        var cCrown4 = indexScoped.filter(function (s) {{ return getDynamicPassCount(s) >= 4; }}).length;
        var cCrown5 = indexScoped.filter(function (s) {{ return getDynamicPassCount(s) >= 5; }}).length;
        var cShortTrend = indexScoped.filter(isShortTermTrendMomentum).length;

        html.push("<section class=\\"fv-card rounded-2xl p-4 space-y-3.5\\">");
        html.push("  <div class=\\"flex flex-wrap items-center justify-between gap-2\\">");
        html.push("    <div class=\\"flex flex-wrap items-center gap-2\\">");
        html.push("      <div class=\\"inline-flex p-1 rounded-xl fv-sub\\"><button type=\\"button\\" data-action=\\"set-filter-mode\\" data-mode=\\"COMBO\\" class=\\"px-3 py-1.5 rounded-lg text-xs font-bold " + (state.filterMode === "COMBO" ? "bg-emerald-600 text-white shadow-sm" : "fv-text-muted") + "\\">자유 조합 (멀티 선택)</button><button type=\\"button\\" data-action=\\"set-filter-mode\\" data-mode=\\"PIPELINE\\" class=\\"px-3 py-1.5 rounded-lg text-xs font-bold " + (state.filterMode === "PIPELINE" ? "bg-blue-600 text-white shadow-sm" : "fv-text-muted") + "\\">순차 파이프라인 (1→5단계)</button></div>");
        if (state.filterMode === "COMBO") html.push("      <div class=\\"inline-flex p-1 rounded-xl fv-sub\\"><button type=\\"button\\" data-action=\\"set-combo-logic\\" data-logic=\\"AND\\" class=\\"px-2.5 py-1 rounded-lg text-[11px] font-bold " + (state.comboLogic === "AND" ? "bg-blue-600 text-white" : "fv-text-muted") + "\\">AND 모두충족</button><button type=\\"button\\" data-action=\\"set-combo-logic\\" data-logic=\\"OR\\" class=\\"px-2.5 py-1 rounded-lg text-[11px] font-bold " + (state.comboLogic === "OR" ? "bg-amber-500 text-white" : "fv-text-muted") + "\\">OR 하나이상</button></div>");
        html.push("      <button type=\\"button\\" data-action=\\"toggle-warn-btn\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold border " + (state.includeWarn ? "bg-amber-500/20 fv-gold border-amber-500/45" : "fv-sub fv-text-sub") + "\\">▲ 임박포함</button>");
        html.push("      <button type=\\"button\\" data-action=\\"reset-universe\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold fv-sub fv-text-main\\">전체 보기</button>");
        html.push("    </div>");
        html.push("    <button type=\\"button\\" data-action=\\"force-rescan\\" class=\\"px-2.5 py-1 rounded-lg bg-rose-500/10 hover:bg-rose-500/20 fv-down border border-rose-500/30 font-semibold text-[11px]\\">🔄 전종목 처음부터 재스캔</button>");
        html.push("  </div>");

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
        var isUniActive = state.filterMode === "COMBO"
          ? (!state.shortTrendMode && !state.comboSelected.oneil && !state.comboSelected.lynch && !state.comboSelected.minervini && !state.comboSelected.livermore && !state.comboSelected[s5Key] && state.minCrowns === 0)
          : state.stageFilter === "ALL";

        html.push("  <div class=\\"grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5\\">");
        html.push("    <button type=\\"button\\" data-action=\\"reset-universe\\" class=\\"text-left rounded-xl p-3.5 transition-all flex flex-col justify-between " + (isUniActive ? "fv-card ring-2 ring-emerald-500 border-emerald-500" : "fv-sub hover:opacity-90") + "\\">");
        html.push("      <div><span class=\\"text-[10px] font-bold px-1.5 py-0.5 rounded bg-emerald-500/15 fv-up\\">전종목 UNIVERSE</span><div class=\\"text-sm font-extrabold fv-text-main mt-2\\">" + (state.market === "KR" ? "코스피·코스닥 전종목" : "미국 상장 전종목") + "</div><div class=\\"text-[11px] fv-text-muted mt-0.5\\">전체 대상 실시간 스캔 완료분</div></div>");
        html.push("      <div class=\\"mt-3 pt-2 border-t border-[var(--border-main)] flex items-baseline justify-between tabular-nums\\"><span class=\\"text-[11px] fv-text-muted\\">스캔 완료 종목</span><span class=\\"text-xl font-extrabold fv-text-main\\">" + marketStocks.length.toLocaleString() + "<span class=\\"text-xs font-normal fv-text-muted ml-0.5\\">개</span></span></div>");
        html.push("    </button>");

        for (var ci = 0; ci < cards.length; ci++) {{
          var c = cards[ci];
          var isCardActive = state.filterMode === "COMBO" ? state.comboSelected[c.k] : state.stageFilter === c.pipeStage;
          var pipeCnt = indexScoped.filter(function (s) {{ return getDynamicPipelineStage(s) >= Number(c.pipeStage); }}).length;
          var displayCnt = state.filterMode === "COMBO" ? c.cnt : pipeCnt;
          var actionAttr = state.filterMode === "COMBO" ? ("data-action=\\"toggle-combo\\" data-key=\\"" + c.k + "\\"") : ("data-action=\\"set-stage\\" data-stage=\\"" + c.pipeStage + "\\"");
          html.push("    <div " + actionAttr + " role=\\"button\\" tabindex=\\"0\\" class=\\"cursor-pointer text-left rounded-xl p-3.5 transition-all flex flex-col justify-between " + (isCardActive ? ("fv-card " + c.ring) : "fv-sub hover:opacity-90") + "\\">");
          html.push("      <div><div class=\\"flex items-center gap-2\\">" + getMasterAvatarSvg(c.k, "w-9 h-9") + "<div class=\\"min-w-0 flex-1\\"><div class=\\"flex items-center justify-between gap-1 flex-nowrap\\"><span class=\\"text-[10px] font-bold whitespace-nowrap truncate " + c.badge + "\\">" + c.step + "</span>" + (c.switchLabel ? ("<button type=\\"button\\" data-action=\\"switch-slot5\\" class=\\"px-1.5 py-0.5 rounded bg-purple-500/20 hover:bg-purple-500/30 fv-purple text-[9px] font-extrabold whitespace-nowrap shrink-0\\">" + c.switchLabel + "</button>") : ("<span class=\\"text-[10px] font-bold shrink-0 " + (isCardActive ? "fv-up" : "fv-text-muted") + "\\">" + (isCardActive ? "✓" : "□") + "</span>")) + "</div><div class=\\"text-sm font-extrabold fv-text-main truncate mt-0.5\\">" + c.name + "</div></div></div><div class=\\"text-[11px] fv-text-sub mt-2 leading-snug\\">" + c.sub + "</div><div class=\\"text-[10px] fv-text-muted mt-1\\">" + c.rule + "</div></div>");
          html.push("      <div class=\\"mt-2.5 pt-2 border-t border-[var(--border-main)] flex items-baseline justify-between tabular-nums\\"><span class=\\"text-[11px] fv-text-muted\\">" + (state.filterMode === "COMBO" ? "단독 통과" : "누적 통과") + "</span><span class=\\"text-lg font-extrabold fv-text-main\\">" + displayCnt.toLocaleString() + "<span class=\\"text-xs font-normal fv-text-muted ml-0.5\\">개</span></span></div>");
          html.push("    </div>");
        }}
        html.push("  </div>");

        if (state.filterMode === "COMBO") {{
          var s5Short = s5Key === "greenblatt" ? "그린블라트" : "피셔";
          var pL5 = countComboMatches(marketStocks, ["lynch", s5Key]);
          var pO5 = countComboMatches(marketStocks, ["oneil", s5Key]);
          var pOR = countComboMatches(marketStocks, ["oneil", "livermore"]);
          var pOL = countComboMatches(marketStocks, ["oneil", "lynch"]);
          html.push("  <div class=\\"flex flex-wrap items-center gap-1.5 pt-1 text-[11px]\\">");
          html.push("    <span class=\\"fv-text-muted font-bold mr-1\\">원클릭 프리셋:</span>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-short-trend\\" class=\\"px-2.5 py-1 rounded-lg font-extrabold border transition-all " + (state.shortTrendMode ? "bg-rose-600 text-white border-rose-500 shadow-sm" : "bg-rose-500/15 fv-down border-rose-500/40 hover:bg-rose-500/25") + "\\">🚀 단기추세추종 (" + cShortTrend + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"\\" data-min=\\"5\\" class=\\"px-2.5 py-1 rounded-lg fv-sub border-purple-500/40 fv-purple font-bold\\">👑 5관왕 (" + cCrown5 + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"\\" data-min=\\"4\\" class=\\"px-2.5 py-1 rounded-lg fv-sub border-emerald-500/35 fv-up font-bold\\">🏆 4관왕↑ (" + cCrown4 + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"\\" data-min=\\"3\\" class=\\"px-2.5 py-1 rounded-lg fv-sub fv-text-main font-bold\\">🔥 3관왕↑ (" + cCrown3 + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"\\" data-min=\\"2\\" class=\\"px-2.5 py-1 rounded-lg fv-sub fv-text-main font-bold\\">✨ 2관왕↑ (" + cCrown2 + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"lynch," + s5Key + "\\" data-min=\\"0\\" class=\\"px-2.5 py-1 rounded-lg fv-sub border-purple-500/30 fv-purple\\">🟣 린치+" + s5Short + " (" + pL5 + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"oneil," + s5Key + "\\" data-min=\\"0\\" class=\\"px-2.5 py-1 rounded-lg fv-sub fv-text-sub\\">⚡ 오닐+" + s5Short + " (" + pO5 + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"oneil,livermore\\" data-min=\\"0\\" class=\\"px-2.5 py-1 rounded-lg fv-sub fv-text-sub\\">🔥 오닐+리버모어 (" + pOR + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"oneil,lynch\\" data-min=\\"0\\" class=\\"px-2.5 py-1 rounded-lg fv-sub fv-text-sub\\">💎 오닐+린치 (" + pOL + ")</button>");
          html.push("  </div>");
        }}
        html.push("</section>");

        var col5Header = s5Key === "greenblatt" ? "EY/ROIC" : "PSR";
        var dot5Label = s5Key === "greenblatt" ? "그" : "피";

        html.push("<section class=\\"fv-card rounded-2xl overflow-visible\\">");
        html.push("  <div class=\\"px-4 py-3 border-b border-[var(--border-main)] flex flex-wrap items-center justify-between gap-2 text-xs\\"><div class=\\"font-bold fv-text-main\\">조건 추출 결과 <span class=\\"fv-up tabular-nums\\">" + filtered.length.toLocaleString() + "</span>개 보통주</div><div class=\\"fv-text-muted\\">종목 클릭 시 투자지표와 일봉 차트가 즉시 표출됩니다</div></div>");
        var slice = filtered.slice(0, state.visibleLimit);
        html.push("  <table class=\\"w-full text-left border-collapse text-xs\\">");
        html.push("    <thead><tr>");
        html.push("      <th class=\\"fv-sticky-th px-4 py-3 fv-text-muted font-bold cursor-pointer\\" data-action=\\"sort\\" data-key=\\"name\\">종목</th>");
        html.push("      <th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"price\\">현재가</th>");
        html.push("      <th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-center cursor-pointer\\" data-action=\\"sort\\" data-key=\\"passCount\\">5대 대가 (오·린·미·리·" + dot5Label + ")</th>");
        html.push("      <th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"rsRating\\">RS</th>");
        html.push("      <th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"per\\">PER</th>");
        html.push("      <th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"pegy\\">PEGY</th>");
        html.push("      <th class=\\"fv-sticky-th px-3 py-3 font-extrabold text-center fv-purple cursor-pointer\\" data-action=\\"sort\\" data-key=\\"" + (s5Key === "greenblatt" ? "roic" : "psr") + "\\">" + col5Header + "</th>");
        html.push("      <th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"debtRatio\\">부채비율</th>");
        html.push("      <th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"pivotGapPct\\">피벗/거래량</th>");
        html.push("      <th class=\\"fv-sticky-th px-3 py-3 fv-text-muted font-bold text-center\\">도구</th>");
        html.push("    </tr></thead>");
        html.push("    <tbody class=\\"divide-y divide-[var(--border-main)]\\">");
        for (var ri = 0; ri < slice.length; ri++) {{
          var s = slice[ri], chgCls = isNum(s.changePct) && s.changePct >= 0 ? "fv-up" : "fv-down", st = s.statuses || {{}}, pCnt = getDynamicPassCount(s);
          var col5ValHtml = s5Key === "greenblatt"
            ? ("<td class=\\"px-3 py-3 text-center tabular-nums font-bold " + (st.greenblatt === "PASS" ? "fv-purple" : "fv-text-muted") + "\\">" + fmtPct(s.earningsYield, false) + " / " + fmtPct(s.roic, false) + "</td>")
            : ("<td class=\\"px-3 py-3 text-center tabular-nums font-bold " + (s.psr > 0 && s.psr <= 1.5 ? "fv-purple" : "fv-text-muted") + "\\">" + (s.psr > 0 ? s.psr.toFixed(2) : "N/A") + "</td>");
          html.push("<tr class=\\"fv-row transition-colors cursor-pointer\\" data-action=\\"select-stock\\" data-id=\\"" + esc(s.id) + "\\"><td class=\\"px-4 py-3\\"><div class=\\"font-bold fv-text-main\\">" + esc(s.name) + "</div><div class=\\"text-[11px] fv-text-muted\\">" + esc(s.ticker) + (s.indices && s.indices.length ? (" · " + esc(s.indices.join("/"))) : "") + "</div></td><td class=\\"px-3 py-3 text-right tabular-nums\\"><div class=\\"font-bold fv-text-main\\">" + fmtPrice(s.price, s.market) + "</div><div class=\\"text-[11px] font-semibold " + chgCls + "\\">" + fmtPct(s.changePct, true) + "</div></td><td class=\\"px-3 py-3 text-center\\"><div class=\\"inline-flex items-center gap-1\\">" + renderMiniDot(st.oneil, "오") + renderMiniDot(st.lynch, "린") + renderMiniDot(st.minervini, "미") + renderMiniDot(st.livermore, "리") + renderMiniDot(st[s5Key], dot5Label) + "<span class=\\"ml-1 font-extrabold tabular-nums " + (pCnt >= 3 ? "fv-up" : "fv-text-sub") + "\\">" + pCnt + "/5</span></div></td><td class=\\"px-3 py-3 text-right tabular-nums font-bold " + (isNum(s.rsRating) && s.rsRating >= 80 ? "fv-up" : "fv-text-sub") + "\\">" + Math.round(s.rsRating) + "</td><td class=\\"px-3 py-3 text-right tabular-nums font-bold fv-text-main\\">" + (s.per > 0 ? s.per.toFixed(1) : "N/A") + "</td><td class=\\"px-3 py-3 text-right tabular-nums fv-text-sub\\">" + (isNum(s.pegy) && s.pegy < 50 ? s.pegy.toFixed(2) : "N/A") + "</td>" + col5ValHtml + "<td class=\\"px-3 py-3 text-right tabular-nums fv-text-sub\\">" + fmtPct(s.debtRatio, false) + "</td><td class=\\"px-3 py-3 text-right tabular-nums\\"><div class=\\"fv-text-main\\">" + fmtPct(s.pivotGapPct, true) + "</div><div class=\\"text-[10px] font-bold " + (s.volRatio >= 1.5 ? "fv-down" : "fv-text-muted") + "\\">" + s.volRatio.toFixed(1) + "x</div></td><td class=\\"px-3 py-3 text-center\\"><button type=\\"button\\" data-action=\\"open-stock-backtest\\" data-ticker=\\"" + esc(s.ticker) + "\\" data-name=\\"" + esc(s.name) + "\\" data-market=\\"" + esc(s.market) + "\\" class=\\"px-2.5 py-1 rounded-lg bg-amber-500/15 border border-amber-500/35 fv-gold text-[11px] font-bold\\">백테스트</button></td></tr>");
        }}
        html.push("    </tbody></table>");
        if (filtered.length > state.visibleLimit) {{
          html.push("<div class=\\"p-4 text-center border-t border-[var(--border-main)]\\"><button type=\\"button\\" data-action=\\"load-more\\" class=\\"px-4 py-2 rounded-xl fv-sub fv-text-main text-xs font-bold\\">더 보기 (" + (filtered.length - state.visibleLimit) + "개 남음)</button></div>");
        }}
        html.push("</section>");
        root.innerHTML = html.join("\\n");
      }}

      function renderSearchDropdown(q) {{
        var dd = document.getElementById("search-dropdown");
        if (!dd) return;
        var rawQ = String(q || "").trim(), query = rawQ.toUpperCase();
        if (!query) {{ dd.classList.add("hidden"); dd.innerHTML = ""; return; }}
        var dirList = window.__MS_DATA__.DIR || [], loadedAll = state.stocksByMarket.KR.concat(state.stocksByMarket.US), loadedMap = {{}};
        for (var i = 0; i < loadedAll.length; i++) loadedMap[loadedAll[i].ticker.toUpperCase()] = loadedAll[i];
        var prefixHits = [], containsHits = [];
        for (var d = 0; d < dirList.length; d++) {{
          var item = dirList[d], tkUp = String(item.ticker || "").toUpperCase(), nmUp = String(item.name || "").toUpperCase(), keysUp = String(item.searchKeys || (tkUp + " " + nmUp)).toUpperCase();
          if (tkUp.indexOf(query) === 0 || nmUp.indexOf(query) === 0) prefixHits.push(item);
          else if (keysUp.indexOf(query) !== -1) containsHits.push(item);
        }}
        var merged = prefixHits.concat(containsHits).slice(0, 15);
        var rows = merged.map(function (it) {{
          var loadedObj = loadedMap[it.ticker.toUpperCase()];
          var mktFlag = it.market === "KR" ? "<span class=\\"px-1.5 py-0.5 rounded bg-blue-500/15 fv-blue text-[10px] font-bold mr-1.5\\">KRX</span>" : "<span class=\\"px-1.5 py-0.5 rounded bg-emerald-500/15 fv-up text-[10px] font-bold mr-1.5\\">US</span>";
          var statusTag = loadedObj ? "<span class=\\"fv-up font-bold\\">" + getDynamicPassCount(loadedObj) + "/5관왕 ⚡</span>" : "<span class=\\"fv-blue text-[11px] font-semibold\\">즉시 진단 ↗</span>";
          return "<button type=\\"button\\" data-action=\\"pick-dir-item\\" data-ticker=\\"" + esc(it.ticker) + "\\" data-name=\\"" + esc(it.name) + "\\" data-market=\\"" + esc(it.market) + "\\" class=\\"w-full px-4 py-2.5 text-left text-xs fv-row flex items-center justify-between border-b border-[var(--border-main)]\\"><span>" + mktFlag + "<strong class=\\"fv-text-main\\">" + esc(it.name) + "</strong> <span class=\\"fv-text-muted ml-1.5\\">" + esc(it.ticker) + " · " + esc((it.indices || []).join(" · ")) + "</span></span>" + statusTag + "</button>";
        }});
        rows.push("<button type=\\"button\\" data-action=\\"pick-dir-item\\" data-ticker=\\"" + esc(rawQ) + "\\" data-name=\\"" + esc(rawQ) + "\\" data-market=\\"\\" class=\\"w-full px-4 py-2.5 text-left text-xs bg-emerald-500/10 hover:bg-emerald-500/20 fv-up font-bold flex items-center justify-between\\"><span>🔍 '" + esc(rawQ) + "' 전종목 검색 및 5대 대가 정밀진단 실행</span><span>Enter ↵</span></button>");
        dd.innerHTML = rows.join(""); dd.classList.remove("hidden");
      }}

      function handleSearchSubmit() {{
        var inp = document.getElementById("global-search-input"), q = inp ? inp.value.trim() : "";
        if (!q) return;
        var dirList = window.__MS_DATA__.DIR || [], up = q.toUpperCase();
        var target = dirList.find(function (x) {{ return x.ticker.toUpperCase() === up || x.name.toUpperCase() === up; }}) ||
                     dirList.find(function (x) {{ return x.ticker.toUpperCase().indexOf(up) === 0 || x.name.toUpperCase().indexOf(up) === 0; }}) ||
                     dirList.find(function (x) {{ return String(x.searchKeys || "").indexOf(up) !== -1; }});
        if (target) openStockByTickerOrQuery(target.ticker, target.market, target.name);
        else openStockByTickerOrQuery(q, "", q);
      }}

      document.addEventListener("click", function (e) {{
        var sw = document.getElementById("search-wrapper"), dd = document.getElementById("search-dropdown");
        if (sw && dd && !sw.contains(e.target)) dd.classList.add("hidden");
        if (e.target && e.target.id === "backtest-modal-root") {{ state.backtest.open = false; renderBacktestModal(); return; }}
        var el = e.target.closest("[data-action]");
        if (!el) return;
        var act = el.getAttribute("data-action");
        if (act === "sync-scan") {{
          try {{
            var u = new URL(window.parent.location.href);
            window.parent.location.href = u.toString();
          }} catch (err) {{
            window.location.reload();
          }}
          return;
        }}
        if (act === "force-rescan") {{
          try {{
            var u2 = new URL(window.parent.location.href);
            u2.searchParams.set("rescan", "1");
            window.parent.location.href = u2.toString();
          }} catch (err) {{
            window.location.href = "?rescan=1";
          }}
          return;
        }}
        if (act === "load-more") {{ state.visibleLimit += 200; renderMain(); return; }}
        if (act === "switch-slot5") {{
          e.stopPropagation();
          state.slot5Master = state.slot5Master === "fisher" ? "greenblatt" : "fisher";
          state.comboSelected.fisher = false; state.comboSelected.greenblatt = false;
          try {{ localStorage.setItem("fv_slot5_master", state.slot5Master); }} catch (err) {{}}
          updateHeaderSubtitle(); renderMain();
          if (state.ai.open) renderAiDrawer();
          return;
        }}
        if (act === "apply-short-trend") {{
          state.filterMode = "COMBO";
          state.shortTrendMode = !state.shortTrendMode;
          state.comboSelected = {{ oneil: false, lynch: false, minervini: false, livermore: false, fisher: false, greenblatt: false }};
          state.minCrowns = 0;
          state.sortKey = state.shortTrendMode ? "volRatio" : "passCount";
          state.sortDir = "desc";
          renderMain();
          return;
        }}
        if (act === "toggle-theme") {{ applyTheme(state.theme === "onyx" ? "ivory" : "onyx"); renderMain(); if (state.ai.open) renderAiDrawer(); if (state.backtest.open) renderBacktestModal(); return; }}
        if (act === "toggle-ai-drawer") {{ state.ai.open = !state.ai.open; renderAiDrawer(); return; }}
        if (act === "close-ai-drawer") {{ state.ai.open = false; renderAiDrawer(); return; }}
        if (act === "toggle-ai-research") {{ state.ai.forceResearch = !state.ai.forceResearch; renderAiDrawer(); return; }}
        if (act === "save-ai-key") {{ var kInp = document.querySelector("[data-action='ai-key-input']"); if (kInp && kInp.value.trim()) {{ state.ai.apiKey = kInp.value.trim(); try {{ localStorage.setItem("fv_gemini_key", state.ai.apiKey); }} catch (err) {{}} renderAiDrawer(); }} return; }}
        if (act === "ai-quick-ask") {{ askGeminiAI(el.getAttribute("data-q") || ""); return; }}
        if (act === "ai-send-btn") {{ var cInp = document.getElementById("ai-chat-input"); if (cInp) askGeminiAI(cInp.value); return; }}
        if (act === "ask-ai-about-stock") {{ state.ai.open = true; renderAiDrawer(); if (state.selectedStock) askGeminiAI(state.selectedStock.name + "(" + state.selectedStock.ticker + ") 지금 들어가도 될까? 과열도·손절가·타점 분석해줘."); return; }}
        if (act === "pick-dir-item") {{ openStockByTickerOrQuery(el.getAttribute("data-ticker"), el.getAttribute("data-market"), el.getAttribute("data-name")); return; }}
        if (act === "open-portfolio-backtest") {{ state.backtest.open = true; state.backtest.mode = "PORTFOLIO"; state.backtest.market = state.market; if (state.shortTrendMode) state.backtest.strategyKey = "SHORT_TREND"; renderBacktestModal(); executeBacktest(); return; }}
        if (act === "open-stock-backtest") {{ e.stopPropagation(); state.backtest.open = true; state.backtest.mode = "SINGLE"; state.backtest.ticker = el.getAttribute("data-ticker"); state.backtest.name = el.getAttribute("data-name"); state.backtest.market = el.getAttribute("data-market"); renderBacktestModal(); executeBacktest(); return; }}
        if (act === "close-backtest") {{ state.backtest.open = false; renderBacktestModal(); return; }}
        if (act === "run-backtest") {{ executeBacktest(); return; }}
        if (act === "set-bt-mode") {{ state.backtest.mode = el.getAttribute("data-mode"); state.backtest.result = null; renderBacktestModal(); return; }}
        if (act === "select-bt-master") {{ state.backtest.selectedMaster = el.getAttribute("data-master"); renderBacktestModal(); return; }}
        if (act === "set-bt-market") {{ state.backtest.market = el.getAttribute("data-market"); state.backtest.result = null; renderBacktestModal(); if (state.backtest.mode === "PORTFOLIO") executeBacktest(); return; }}
        if (act === "set-bt-strategy") {{ state.backtest.strategyKey = el.getAttribute("data-strategy"); renderBacktestModal(); executeBacktest(); return; }}
        if (act === "set-market") {{ state.market = el.getAttribute("data-market"); state.selectedIndex = "ALL"; state.selectedStock = null; renderMain(); return; }}
        if (act === "set-index") {{ state.selectedIndex = el.getAttribute("data-index"); renderMain(); return; }}
        if (act === "set-filter-mode") {{ state.filterMode = el.getAttribute("data-mode"); state.shortTrendMode = false; renderMain(); return; }}
        if (act === "set-combo-logic") {{ state.comboLogic = el.getAttribute("data-logic"); state.shortTrendMode = false; renderMain(); return; }}
        if (act === "toggle-warn-btn") {{ state.includeWarn = !state.includeWarn; state.shortTrendMode = false; renderMain(); return; }}
        if (act === "reset-universe") {{ state.comboSelected = {{ oneil: false, lynch: false, minervini: false, livermore: false, fisher: false, greenblatt: false }}; state.minCrowns = 0; state.stageFilter = "ALL"; state.shortTrendMode = false; state.sortKey = "passCount"; state.sortDir = "desc"; renderMain(); return; }}
        if (act === "toggle-combo") {{ var k = el.getAttribute("data-key"); state.comboSelected[k] = !state.comboSelected[k]; state.minCrowns = 0; state.shortTrendMode = false; renderMain(); return; }}
        if (act === "set-stage") {{ state.stageFilter = el.getAttribute("data-stage"); state.shortTrendMode = false; renderMain(); return; }}
        if (act === "apply-preset") {{
          var ks = el.getAttribute("data-keys") || "", mc = Number(el.getAttribute("data-min") || 0);
          state.comboSelected = {{ oneil: false, lynch: false, minervini: false, livermore: false, fisher: false, greenblatt: false }};
          if (ks) ks.split(",").forEach(function (kk) {{ if (kk) state.comboSelected[kk] = true; }});
          state.comboLogic = "AND"; state.minCrowns = mc; state.shortTrendMode = false; state.sortKey = "passCount"; state.sortDir = "desc"; renderMain(); return;
        }}
        if (act === "sort") {{ var sk = el.getAttribute("data-key"); if (state.sortKey === sk) state.sortDir = state.sortDir === "desc" ? "asc" : "desc"; else {{ state.sortKey = sk; state.sortDir = "desc"; }} renderMain(); return; }}
        if (act === "select-stock") {{
          var sid = el.getAttribute("data-id");
          var found = state.stocksByMarket.KR.concat(state.stocksByMarket.US).find(function (x) {{ return x.id === sid; }});
          if (found) selectStockInstant(found);
          return;
        }}
        if (act === "back-to-list") {{ state.selectedStock = null; renderMain(); if (state.ai.open) renderAiDrawer(); return; }}
        if (act === "close-guide") {{ state.showGuide = false; renderMain(); return; }}
      }});

      document.addEventListener("input", function (e) {{
        if (e.target && e.target.getAttribute("data-action") === "bt-ticker-input") state.backtest.ticker = String(e.target.value || "").trim().toUpperCase();
        if (e.target && e.target.id === "ai-chat-input") state.ai.input = e.target.value;
      }});
      document.addEventListener("keydown", function (e) {{ if (e.target && e.target.id === "ai-chat-input" && e.key === "Enter") {{ e.preventDefault(); askGeminiAI(e.target.value); }} }});

      document.getElementById("brand-home-btn").addEventListener("click", function () {{ state.selectedStock = null; renderMain(); }});
      document.getElementById("toggle-guide-btn").addEventListener("click", function () {{ state.showGuide = !state.showGuide; renderMain(); }});
      document.getElementById("search-submit-btn").addEventListener("click", handleSearchSubmit);

      var searchInp = document.getElementById("global-search-input");
      searchInp.addEventListener("input", function (e) {{ renderSearchDropdown(e.target.value); }});
      searchInp.addEventListener("compositionupdate", function (e) {{ renderSearchDropdown(e.target.value); }});
      searchInp.addEventListener("keyup", function (e) {{ if (e.key !== "Enter") renderSearchDropdown(e.target.value); }});
      searchInp.addEventListener("focus", function (e) {{ if (e.target.value.trim()) renderSearchDropdown(e.target.value); }});
      searchInp.addEventListener("keydown", function (e) {{ if (e.key === "Enter") handleSearchSubmit(); }});

      var openId = window.__MS_DATA__.OPEN;
      if (openId) {{
        var foundInit = state.stocksByMarket.KR.concat(state.stocksByMarket.US).find(function (x) {{ return x.id === openId; }});
        if (foundInit) {{
          state.market = foundInit.market;
          state.selectedStock = foundInit;
        }}
      }}
      renderMain();
    }})();
  </script>
</body>
</html>"""

    components.html(full_html, height=900, scrolling=False)

except Exception as e:
    st.error("앱 실행 중 오류가 발생했습니다. 아래 상세 로그를 확인해 주세요.")
    st.code(traceback.format_exc())
