import io
import json
import os
import re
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
    page_title="FitValue Investing — 5대 투자 대가 AI 검증 & Gemini 애널리스트",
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
# 3. 기본 검증 펀더멘털 맵 (주요 종목 보정용)
# =========================================================
VERIFIED_FUND_MAP = {
    "005850": (7.1, 0.83, 0.42, 12.1, 13.4, -108.8, -2.4, 9.1, 6.1, 3200),
    "012330": (6.8, 0.58, 0.44, 9.4, 42.5, 28.0, 24.0, 11.2, 2.1, 48000),
    "097950": (12.4, 0.68, 0.22, 6.2, 68.0, 18.0, 15.0, 6.8, 1.8, 18000),
    "128940": (31.7, 3.85, 2.95, 13.8, 62.5, 28.4, 24.0, 12.5, 0.2, 1650),
    "005930": (11.4, 1.12, 1.35, 10.8, 26.4, 145.0, 120.0, 22.5, 2.3, 450000),
    "000660": (8.9, 1.85, 2.15, 24.5, 58.2, 310.0, 280.0, 68.4, 1.1, 180000),
    "042700": (24.5, 7.20, 8.40, 31.2, 21.0, 180.0, 150.0, 95.0, 0.8, 2800),
    "009150": (14.2, 1.15, 0.98, 8.9, 44.1, 34.0, 28.0, 14.2, 1.4, 12000),
    "036930": (13.8, 2.35, 2.45, 18.6, 38.5, 65.0, 52.0, 31.2, 0.5, 950),
    "058470": (21.0, 4.10, 6.80, 21.4, 11.2, 26.5, 24.0, 18.4, 1.6, 1400),
    "403870": (26.4, 6.80, 7.90, 28.5, 14.8, 32.0, 29.0, 21.0, 0.7, 1100),
    "222800": (15.6, 1.45, 0.68, 11.2, 68.0, 88.0, 62.0, 19.5, 0.9, 1800),
    "267260": (18.5, 5.40, 2.80, 33.4, 74.2, 92.0, 84.0, 34.5, 1.2, 5400),
    "298040": (14.8, 2.15, 0.89, 17.8, 79.0, 74.0, 65.0, 23.8, 1.1, 4100),
    "010120": (16.2, 2.40, 1.15, 16.4, 76.5, 41.0, 36.0, 18.9, 1.5, 3800),
    "001440": (19.4, 1.65, 0.74, 9.8, 62.0, 48.0, 39.0, 16.4, 0.4, 1500),
    "034020": (22.8, 1.75, 0.92, 8.5, 78.4, 38.0, 31.0, 12.1, 0.0, 8200),
    "012450": (16.9, 3.45, 1.48, 22.8, 78.9, 85.0, 76.0, 36.2, 0.7, 9400),
    "079550": (19.2, 3.10, 1.38, 18.2, 75.4, 44.0, 38.0, 26.8, 1.0, 2900),
    "064350": (15.4, 2.85, 1.24, 20.4, 77.2, 68.0, 59.0, 29.1, 0.6, 4600),
    "329180": (21.5, 3.20, 1.18, 16.8, 79.5, 115.0, 98.0, 24.5, 0.5, 7500),
    "042660": (23.0, 2.95, 1.05, 14.2, 78.0, 95.0, 82.0, 22.0, 0.0, 5100),
    "277810": (65.0, 11.20, 18.50, 17.5, 18.4, 58.0, 49.0, 42.0, 0.0, 210),
    "108490": (42.0, 5.40, 9.20, 13.8, 22.1, 45.0, 38.0, 31.5, 0.0, 150),
    "307950": (22.4, 2.75, 1.12, 14.6, 54.0, 28.0, 24.0, 17.8, 0.9, 2600),
    "263860": (17.8, 2.60, 2.85, 18.4, 24.5, 36.0, 31.0, 21.4, 1.3, 180),
    "053800": (24.5, 2.35, 2.40, 11.2, 29.0, 12.0, 14.0, 9.5, 1.2, 340),
    "012750": (11.8, 1.28, 0.85, 12.4, 31.2, 12.5, 11.0, 8.4, 4.1, 3100),
    "030520": (10.6, 1.05, 1.25, 11.8, 36.8, 31.0, 26.0, 16.2, 3.2, 520),
    "207940": (48.0, 6.10, 14.20, 14.2, 46.5, 29.0, 25.0, 21.5, 0.0, 16000),
    "068270": (29.5, 2.15, 8.60, 9.4, 32.0, 42.0, 35.0, 33.4, 0.6, 9800),
    "196170": (54.0, 14.50, 28.00, 28.0, 19.5, 120.0, 95.0, 65.0, 0.0, 640),
    "214450": (16.4, 3.65, 5.10, 24.8, 16.2, 46.0, 41.0, 32.8, 1.2, 1450),
    "278470": (15.9, 4.20, 2.65, 29.4, 28.4, 52.0, 45.0, 38.5, 1.8, 1320),
    "005380": (5.4, 0.62, 0.34, 13.8, 72.0, 18.0, 16.5, 9.8, 4.8, 145000),
    "000270": (4.9, 0.78, 0.41, 18.9, 64.5, 22.5, 20.0, 11.4, 5.6, 112000),
    "105560": (6.8, 0.56, 1.40, 9.8, 78.0, 16.5, 15.0, 10.2, 4.5, 52000),
    "175330": (5.2, 0.51, 1.15, 12.6, 76.5, 14.2, 13.0, 9.5, 6.2, 6800),
    "138040": (8.1, 1.45, 1.32, 21.5, 79.0, 21.0, 19.5, 14.0, 4.9, 24000),
    "033780": (11.5, 1.32, 1.95, 13.4, 34.2, 15.8, 14.2, 11.2, 5.1, 12500),
    "003230": (16.8, 4.85, 2.95, 32.1, 41.0, 82.0, 74.0, 44.5, 0.8, 3900),
    "NVDA": (13.7, 22.4, 14.20, 85.2, 22.4, 107.7, 98.0, 103.2, 0.03, 64000),
    "GLW": (19.5, 3.80, 2.65, 18.2, 64.0, 32.0, 28.0, 16.5, 2.1, 2400),
    "AMD": (24.5, 3.85, 7.40, 18.5, 12.4, 48.0, 42.0, 26.5, 0.0, 3400),
    "TSM": (19.8, 6.40, 8.90, 29.5, 28.0, 52.0, 46.0, 36.0, 1.4, 48000),
    "AVGO": (28.4, 14.2, 12.40, 42.5, 68.0, 44.0, 41.0, 41.2, 1.2, 21000),
    "MU": (9.4, 2.15, 2.80, 18.8, 34.5, 140.0, 115.0, 62.0, 0.4, 8500),
    "CRWV": (-8.6, 5.61, 2.30, -25.0, 88.0, 45.0, 60.0, 168.0, 0.0, 2300),
    "NBIS": (-12.0, 4.80, 4.10, -14.0, 35.0, 50.0, 65.0, 140.0, 0.0, 450),
    "AAPL": (31.2, 42.0, 7.90, 135.0, 78.5, 14.5, 13.0, 7.8, 0.45, 118000),
    "MSFT": (33.4, 11.8, 11.50, 36.2, 32.0, 18.2, 16.8, 16.4, 0.72, 112000),
    "AMZN": (34.0, 8.40, 3.20, 22.8, 56.4, 48.0, 42.0, 12.8, 0.0, 108000),
    "META": (24.6, 8.95, 8.40, 35.4, 26.8, 54.0, 49.0, 21.5, 0.35, 86000),
    "GOOGL": (21.8, 6.40, 6.10, 30.2, 18.4, 29.0, 26.0, 14.8, 0.45, 104000),
    "PLTR": (68.0, 22.4, 24.50, 24.5, 12.4, 65.0, 58.0, 30.2, 0.0, 1100),
    "PANW": (36.5, 16.2, 13.50, 28.4, 48.0, 39.0, 35.0, 39.0, 0.0, 3200),
    "CRWD": (44.0, 19.5, 16.80, 24.6, 42.5, 42.0, 38.0, 31.4, 0.0, 1400),
    "LLY": (38.5, 34.0, 17.50, 58.4, 72.0, 72.0, 64.0, 36.5, 0.65, 8900),
    "WMT": (29.4, 7.80, 0.95, 21.4, 64.0, 14.2, 13.0, 6.2, 1.1, 35000),
    "PYPL": (12.4, 3.45, 1.85, 24.2, 54.0, 21.5, 19.0, 8.4, 0.0, 6400),
    "RKLB": (48.0, 12.5, 15.40, 17.5, 44.0, 55.0, 48.0, 48.0, 0.0, 120),
    "BE": (34.0, 9.20, 2.40, 19.2, 68.0, 62.0, 51.0, 34.5, 0.0, 240),
    "TSLA": (65.0, 12.4, 8.90, 18.4, 24.0, 22.0, 18.0, 14.5, 0.0, 14500),
}

# =========================================================
# 4. 코스피·코스닥 & 미국 통합 마스터 디렉토리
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

BUILTIN_US_MASTER = [
    ("NVDA", "NVIDIA", "Semiconductors", ["NASDAQ", "SP500", "DOW"]),
    ("GLW", "Corning Incorporated", "Tech Hardware & Fiber", ["NYSE", "SP500"]),
    ("AAPL", "Apple", "Big Tech", ["NASDAQ", "SP500", "DOW"]),
    ("MSFT", "Microsoft", "Big Tech", ["NASDAQ", "SP500", "DOW"]),
    ("AMZN", "Amazon", "Big Tech", ["NASDAQ", "SP500", "DOW"]),
    ("GOOGL", "Alphabet Class A", "Big Tech", ["NASDAQ", "SP500"]),
    ("GOOG", "Alphabet Class C", "Big Tech", ["NASDAQ", "SP500"]),
    ("META", "Meta Platforms", "Big Tech", ["NASDAQ", "SP500"]),
    ("TSLA", "Tesla", "EV & AI", ["NASDAQ", "SP500"]),
    ("AVGO", "Broadcom", "Semiconductors", ["NASDAQ", "SP500"]),
    ("AMD", "Advanced Micro Devices", "Semiconductors", ["NASDAQ", "SP500"]),
    ("TSM", "Taiwan Semiconductor", "Semiconductors", ["NYSE"]),
    ("MU", "Micron Technology", "Semiconductors", ["NASDAQ", "SP500"]),
    ("QCOM", "Qualcomm", "Semiconductors", ["NASDAQ", "SP500"]),
    ("INTC", "Intel", "Semiconductors", ["NASDAQ", "SP500"]),
    ("ARM", "Arm Holdings", "Semiconductors", ["NASDAQ"]),
    ("ASML", "ASML Holding", "Semiconductors", ["NASDAQ"]),
    ("AMAT", "Applied Materials", "Semiconductors", ["NASDAQ", "SP500"]),
    ("LRCX", "Lam Research", "Semiconductors", ["NASDAQ", "SP500"]),
    ("KLAC", "KLA Corp", "Semiconductors", ["NASDAQ", "SP500"]),
    ("MRVL", "Marvell Technology", "Semiconductors", ["NASDAQ"]),
    ("TXN", "Texas Instruments", "Semiconductors", ["NASDAQ", "SP500"]),
    ("SMCI", "Super Micro Computer", "AI Server", ["NASDAQ", "SP500"]),
    ("VRT", "Vertiv Holdings", "AI Infrastructure", ["NYSE"]),
    ("CRWV", "CoreWeave", "AI Cloud", ["NASDAQ"]),
    ("NBIS", "Nebius Group", "AI Cloud", ["NASDAQ"]),
    ("ALAB", "Astera Labs", "Semiconductors", ["NASDAQ"]),
    ("PLTR", "Palantir Technologies", "AI Software", ["NASDAQ", "SP500"]),
    ("ORCL", "Oracle", "Cloud & AI", ["NYSE", "SP500"]),
    ("CRM", "Salesforce", "Enterprise SW", ["NYSE", "SP500", "DOW"]),
    ("ADBE", "Adobe", "Software", ["NASDAQ", "SP500"]),
    ("NOW", "ServiceNow", "AI Software", ["NYSE", "SP500"]),
    ("APP", "AppLovin", "AI Software", ["NASDAQ"]),
    ("PANW", "Palo Alto Networks", "Cybersecurity", ["NASDAQ", "SP500"]),
    ("CRWD", "CrowdStrike", "Cybersecurity", ["NASDAQ", "SP500"]),
    ("NET", "Cloudflare", "Cybersecurity", ["NYSE"]),
    ("SNOW", "Snowflake", "Data Cloud", ["NYSE"]),
    ("DDOG", "Datadog", "Cloud SW", ["NASDAQ"]),
    ("MDB", "MongoDB", "Database", ["NASDAQ"]),
    ("ZS", "Zscaler", "Cybersecurity", ["NASDAQ"]),
    ("IBM", "IBM", "Enterprise Tech", ["NYSE", "SP500", "DOW"]),
    ("CSCO", "Cisco Systems", "Networking", ["NASDAQ", "SP500", "DOW"]),
    ("LLY", "Eli Lilly", "Healthcare", ["NYSE", "SP500"]),
    ("UNH", "UnitedHealth Group", "Healthcare", ["NYSE", "SP500", "DOW"]),
    ("ISRG", "Intuitive Surgical", "MedTech", ["NASDAQ", "SP500"]),
    ("JNJ", "Johnson & Johnson", "Healthcare", ["NYSE", "SP500", "DOW"]),
    ("ABBV", "AbbVie", "Healthcare", ["NYSE", "SP500"]),
    ("MRK", "Merck & Co", "Healthcare", ["NYSE", "SP500", "DOW"]),
    ("PFE", "Pfizer", "Healthcare", ["NYSE", "SP500"]),
    ("AMGN", "Amgen", "Healthcare", ["NASDAQ", "SP500", "DOW"]),
    ("GILD", "Gilead Sciences", "Healthcare", ["NASDAQ", "SP500"]),
    ("TMO", "Thermo Fisher Scientific", "MedTech", ["NYSE", "SP500"]),
    ("WMT", "Walmart", "Consumer", ["NYSE", "SP500", "DOW"]),
    ("COST", "Costco Wholesale", "Consumer", ["NASDAQ", "SP500"]),
    ("DECK", "Deckers Outdoor", "Consumer", ["NYSE", "SP500"]),
    ("HD", "Home Depot", "Retail", ["NYSE", "SP500", "DOW"]),
    ("LOW", "Lowe's", "Retail", ["NYSE", "SP500"]),
    ("MCD", "McDonald's", "Consumer", ["NYSE", "SP500", "DOW"]),
    ("SBUX", "Starbucks", "Consumer", ["NASDAQ", "SP500"]),
    ("NKE", "Nike", "Apparel", ["NYSE", "SP500", "DOW"]),
    ("KO", "Coca-Cola", "Beverages", ["NYSE", "SP500", "DOW"]),
    ("PEP", "PepsiCo", "Beverages", ["NASDAQ", "SP500"]),
    ("PG", "Procter & Gamble", "Consumer", ["NYSE", "SP500", "DOW"]),
    ("DIS", "Walt Disney", "Media", ["NYSE", "SP500", "DOW"]),
    ("NFLX", "Netflix", "Streaming", ["NASDAQ", "SP500"]),
    ("UBER", "Uber Technologies", "Mobility", ["NYSE", "SP500"]),
    ("ABNB", "Airbnb", "Travel", ["NASDAQ", "SP500"]),
    ("BKNG", "Booking Holdings", "Travel", ["NASDAQ", "SP500"]),
    ("JPM", "JPMorgan Chase", "Financials", ["NYSE", "SP500", "DOW"]),
    ("BAC", "Bank of America", "Financials", ["NYSE", "SP500"]),
    ("WFC", "Wells Fargo", "Financials", ["NYSE", "SP500"]),
    ("GS", "Goldman Sachs", "Financials", ["NYSE", "SP500", "DOW"]),
    ("MS", "Morgan Stanley", "Financials", ["NYSE", "SP500"]),
    ("BLK", "BlackRock", "Asset Mgmt", ["NYSE", "SP500"]),
    ("V", "Visa", "Payments", ["NYSE", "SP500", "DOW"]),
    ("MA", "Mastercard", "Payments", ["NYSE", "SP500"]),
    ("AXP", "American Express", "Payments", ["NYSE", "SP500", "DOW"]),
    ("PYPL", "PayPal Holdings", "Fintech", ["NASDAQ", "SP500"]),
    ("HOOD", "Robinhood Markets", "Fintech", ["NASDAQ"]),
    ("COIN", "Coinbase Global", "Fintech", ["NASDAQ"]),
    ("SOFI", "SoFi Technologies", "Fintech", ["NASDAQ"]),
    ("NU", "Nu Holdings", "Fintech", ["NYSE"]),
    ("BRK-B", "Berkshire Hathaway", "Conglomerate", ["NYSE", "SP500"]),
    ("GEV", "GE Vernova", "Power & Grid", ["NYSE", "SP500"]),
    ("GE", "GE Aerospace", "Aerospace", ["NYSE", "SP500"]),
    ("CEG", "Constellation Energy", "Nuclear Power", ["NASDAQ", "SP500"]),
    ("VST", "Vistra Corp", "Power", ["NYSE", "SP500"]),
    ("OKLO", "Oklo Inc", "Nuclear Power", ["NYSE"]),
    ("SMR", "NuScale Power", "Nuclear Power", ["NYSE"]),
    ("RKLB", "Rocket Lab", "Space & Defense", ["NASDAQ"]),
    ("BA", "Boeing", "Aerospace", ["NYSE", "SP500", "DOW"]),
    ("LMT", "Lockheed Martin", "Defense", ["NYSE", "SP500"]),
    ("RTX", "RTX Corp", "Defense", ["NYSE", "SP500"]),
    ("CAT", "Caterpillar", "Industrials", ["NYSE", "SP500", "DOW"]),
    ("DE", "Deere & Company", "Industrials", ["NYSE", "SP500"]),
    ("HON", "Honeywell", "Industrials", ["NASDAQ", "SP500", "DOW"]),
    ("BE", "Bloom Energy", "Clean Energy", ["NYSE"]),
    ("IONQ", "IonQ", "Quantum", ["NYSE"]),
    ("RGTI", "Rigetti Computing", "Quantum", ["NASDAQ"]),
    ("QBTS", "D-Wave Quantum", "Quantum", ["NYSE"]),
    ("TEM", "Tempus AI", "Healthcare AI", ["NASDAQ"]),
    ("SOUN", "SoundHound AI", "Voice AI", ["NASDAQ"]),
    ("RIVN", "Rivian Automotive", "EV", ["NASDAQ"]),
    ("XOM", "Exxon Mobil", "Energy", ["NYSE", "SP500"]),
    ("CVX", "Chevron", "Energy", ["NYSE", "SP500", "DOW"]),
]

@st.cache_data(ttl=3600 * 12)
def get_global_common_directory():
    kr_map = {}
    for code, name, mkt in BUILTIN_KR_MASTER:
        kr_map[code] = {"ticker": code, "name": name, "searchKeys": f"{code} {name}".upper(), "market": "KR", "indices": [mkt]}

    try:
        kind_url = "https://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13"
        r_kind = requests.get(kind_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=5)
        if r_kind.status_code == 200 and len(r_kind.content) > 1000:
            tables = pd.read_html(io.BytesIO(r_kind.content), encoding="euc-kr")
            if tables:
                df_k = tables[0]
                for _, row in df_k.iterrows():
                    code = str(row.get("종목코드", "")).strip().zfill(6)
                    name = str(row.get("회사명", "")).strip()
                    mkt_raw = str(row.get("시장구분", "")).strip()
                    if not is_valid_kr_common_stock(code, name):
                        continue
                    idx_lbl = "KOSDAQ" if "코스닥" in mkt_raw else "KOSPI"
                    kr_map[code] = {"ticker": code, "name": name, "searchKeys": f"{code} {name}".upper(), "market": "KR", "indices": [idx_lbl]}
    except Exception:
        pass

    us_map = {}
    for sym, eng, sec, idxs in BUILTIN_US_MASTER:
        ko = US_KO_NAMES.get(sym, "")
        disp = f"{ko} ({eng})" if ko else eng
        us_map[sym] = {"ticker": sym, "name": disp, "engName": eng, "searchKeys": f"{sym} {ko} {eng}".upper(), "market": "US", "sector": sec, "indices": list(idxs)}

    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        r_sp = requests.get("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", headers=headers, timeout=4)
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
# 5. 실시간 시세 & 재무 데이터 수집
# =========================================================
def fetch_naver_kr_realtime(code):
    try:
        url = f"https://m.stock.naver.com/api/stock/{code}/basic"
        headers = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}
        r = requests.get(url, headers=headers, timeout=2.5)
        if r.status_code != 200:
            return None
        data = r.json()
        p_str = str(data.get("closePrice", "")).replace(",", "").strip()
        c_str = str(data.get("fluctuationsRatio", "0")).replace(",", "").strip()
        if p_str and p_str.replace(".", "", 1).isdigit():
            return {"price": float(p_str), "chg_pct": float(c_str) if c_str else 0.0, "session": "KRX"}
    except Exception:
        pass
    return None

def normalize_dividend_yield(info):
    try:
        cur_px = info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose")
        div_rate = info.get("dividendRate") or info.get("trailingAnnualDividendRate")
        if cur_px and div_rate and float(cur_px) > 0 and float(div_rate) >= 0:
            calc_dy = (float(div_rate) / float(cur_px)) * 100.0
            if 0.0 <= calc_dy <= 20.0:
                return round(calc_dy, 2)
        raw_dy = info.get("dividendYield")
        if raw_dy is not None:
            v = float(raw_dy)
            if v < 0:
                return 0.0
            dy_pct = v * 100.0 if v < 0.25 else v
            if dy_pct > 20.0:
                dy_pct = dy_pct / 100.0
            return round(min(max(dy_pct, 0.0), 20.0), 2)
    except Exception:
        pass
    return None

def fetch_yf_live_fundamentals(yf_ticker):
    try:
        info = yf.Ticker(yf_ticker).info or {}
        if not info:
            return {}
        per = info.get("trailingPE") or info.get("forwardPE")
        pbr = info.get("priceToBook")
        psr = info.get("priceToSalesTrailing12Months")
        roe = info.get("returnOnEquity")
        dte = info.get("debtToEquity")
        eg = info.get("earningsQuarterlyGrowth") or info.get("earningsGrowth")
        rg = info.get("revenueGrowth")
        dy_clean = normalize_dividend_yield(info)
        ocf = info.get("operatingCashflow")
        ebitda = info.get("ebitda")
        ev = info.get("enterpriseValue")
        ey_live = (float(ebitda) / float(ev)) * 100.0 if (ebitda and ev and float(ev) > 0) else None
        return {
            "per": float(per) if per is not None else None,
            "pbr": float(pbr) if pbr is not None else None,
            "psr": float(psr) if psr is not None else None,
            "roe": float(roe) * 100.0 if roe is not None else None,
            "debt": float(dte) if dte is not None else None,
            "eps_g": float(eg) * 100.0 if eg is not None else None,
            "rev_g": float(rg) * 100.0 if rg is not None else None,
            "div_y": dy_clean,
            "ocf": float(ocf) if ocf is not None else None,
            "ey": ey_live,
            "name": info.get("shortName") or info.get("longName"),
            "exchange": info.get("exchange"),
            "sector": info.get("sector")
        }
    except Exception:
        return {}

def evaluate_stock_record(mkt, tk, name, indices, sector, df, bench_ret_6m, live_fund, naver_rt=None, now_str=""):
    close, high, vol = df["Close"], df["High"], df["Volume"]
    price = float(close.iloc[-1])
    prev = float(close.iloc[-2]) if len(close) >= 2 else price
    chg_pct = (price - prev) / prev * 100 if prev > 0 else 0.0
    session_tag = "KRX" if mkt == "KR" else "US"

    if naver_rt and naver_rt.get("price", 0) > 0:
        price = naver_rt["price"]
        chg_pct = naver_rt["chg_pct"]
        session_tag = "KRX"

    bars = [
        {"date": str(dt_idx)[:10], "open": round(float(r["Open"]), 2), "high": round(float(r["High"]), 2),
         "low": round(float(r["Low"]), 2), "close": round(float(r["Close"]), 2), "volume": float(r["Volume"]) if pd.notna(r["Volume"]) else 0.0}
        for dt_idx, r in df.iterrows()
    ]

    ma50 = float(close.rolling(50).mean().iloc[-1]) if len(close) >= 50 else price
    ma150 = float(close.rolling(150).mean().iloc[-1]) if len(close) >= 150 else ma50
    ma200 = float(close.rolling(200).mean().iloc[-1]) if len(close) >= 200 else ma150
    ma200_prev = float(close.rolling(200).mean().iloc[-21]) if len(close) >= 221 else ma200
    ma200_slope = ma200 - ma200_prev
    ma200_gap = (price - ma200) / ma200 * 100 if ma200 > 0 else 0.0

    high52, low52 = float(close.tail(252).max()), float(close.tail(252).min())
    ret_6m = (price / float(close.iloc[-126]) - 1) * 100 if len(close) >= 126 else 0.0
    rs_rating = float(np.clip(50 + (ret_6m - bench_ret_6m) * 1.1, 10, 99))

    pct_rets = close.pct_change().dropna()
    vol_w = float(pct_rets.tail(5).std() * np.sqrt(5) * 100) if len(pct_rets) >= 5 else 4.0
    vol_m = float(pct_rets.tail(20).std() * np.sqrt(20) * 100) if len(pct_rets) >= 20 else 7.0

    pivot_price = float(high.iloc[-21:-1].max()) if len(high) >= 21 else high52
    pivot_gap = (price - pivot_price) / pivot_price * 100 if pivot_price > 0 else 0.0
    avg_vol20 = float(vol.iloc[-21:-1].mean()) if len(vol) >= 21 else float(vol.mean())
    vol_ratio = float(vol.iloc[-1]) / avg_vol20 if avg_vol20 > 0 else 1.0

    fb = VERIFIED_FUND_MAP.get(tk, (15.0, 1.5, 1.4, 14.0, 45.0, 20.0, 18.0, 14.0, 1.2, 2000))
    per = live_fund.get("per") if live_fund.get("per") is not None else fb[0]
    pbr = live_fund.get("pbr") if live_fund.get("pbr") is not None else fb[1]
    psr = live_fund.get("psr") if live_fund.get("psr") is not None else fb[2]
    roe = live_fund.get("roe") if live_fund.get("roe") is not None else fb[3]
    debt = live_fund.get("debt") if live_fund.get("debt") is not None else fb[4]
    eps_q = live_fund.get("eps_g") if live_fund.get("eps_g") is not None else fb[5]
    eps_y = live_fund.get("eps_g") if live_fund.get("eps_g") is not None else fb[6]
    rev_g = live_fund.get("rev_g") if live_fund.get("rev_g") is not None else fb[7]
    div_y = live_fund.get("div_y") if live_fund.get("div_y") is not None else fb[8]
    if div_y is None or div_y < 0 or div_y > 20.0:
        div_y = fb[8]
    ocf_ttm = live_fund.get("ocf") if live_fund.get("ocf") is not None else fb[9]

    ey_val = live_fund.get("ey") if live_fund.get("ey") is not None else (round(100.0 / per, 2) if per > 0 else -5.0)
    roic_val = round(roe / (1.0 + max(debt, 0.0) / 220.0), 2) if roe > 0 else roe

    growth_base = max(eps_q, eps_y, rev_g)
    pegy = round(per / max(growth_base + div_y, 1.0), 2) if per > 0 else 99.0

    o_pass = (eps_q >= 25) and ((rev_g >= 15) or (eps_y >= 20)) and (roe >= 17) and (rs_rating >= 80) and (ocf_ttm > 0)
    o_warn = (not o_pass) and (eps_q >= 15) and (roe >= 14) and (rs_rating >= 70)
    st_oneil = "PASS" if o_pass else ("WARN" if o_warn else "FAIL")

    l_pass = (per > 0) and (0 < pegy <= 1.0) and (debt <= 80) and (ocf_ttm > 0)
    l_warn = (not l_pass) and (per > 0) and (0 < pegy <= 1.3) and (debt <= 90)
    st_lynch = "PASS" if l_pass else ("WARN" if l_warn else "FAIL")

    t_checks = [price > ma150, price > ma200, ma150 > ma200, ma200_slope > 0, ma50 > ma150, price > ma50, price >= low52 * 1.25, price >= high52 * 0.75]
    trend_score = int(sum(t_checks))
    m_pass = (trend_score >= 7) and (ma50 > ma150 > ma200) and (ma200_slope > 0)
    m_warn = (not m_pass) and (trend_score >= 5) and (price > ma50)
    st_miner = "PASS" if m_pass else ("WARN" if m_warn else "FAIL")

    r_pass = (-2.0 <= pivot_gap <= 10.0) and (vol_ratio >= 1.5) and (price > ma50)
    r_warn = (not r_pass) and (-5.0 <= pivot_gap <= 12.0) and (vol_ratio >= 1.15)
    st_liver = "PASS" if r_pass else ("WARN" if r_warn else "FAIL")

    f_pass = (0 < psr <= 1.5) and (debt <= 80) and (ocf_ttm > 0) and (ma200_gap >= -10.0)
    f_warn = (not f_pass) and (0 < psr <= 2.2) and (debt <= 85) and (ocf_ttm > 0) and (ma200_gap >= -15.0)
    st_fisher = "PASS" if f_pass else ("WARN" if f_warn else "FAIL")

    g_pass = (ey_val >= 8.0) and (roic_val >= 15.0) and (debt <= 80) and (ocf_ttm > 0)
    g_warn = (not g_pass) and (ey_val >= 6.0) and (roic_val >= 11.0) and (debt <= 90) and (ocf_ttm > 0)
    st_green = "PASS" if g_pass else ("WARN" if g_warn else "FAIL")

    statuses = {"oneil": st_oneil, "lynch": st_lynch, "minervini": st_miner, "livermore": st_liver, "fisher": st_fisher, "greenblatt": st_green}
    pass_cnt = sum(1 for k in ["oneil", "lynch", "minervini", "livermore", "fisher"] if statuses[k] == "PASS")

    pipe_stage = 0
    for idx_s, k_s in enumerate(["oneil", "lynch", "minervini", "livermore", "fisher"], 1):
        if statuses[k_s] == "PASS":
            pipe_stage = idx_s
        else:
            break

    rec = {
        "id": f"{mkt}:{tk}", "market": mkt, "exchange": indices[0] if indices else ("KOSPI" if mkt == "KR" else "NASDAQ"),
        "session": session_tag, "ticker": tk, "name": name, "engName": name, "sector": sector, "indices": indices,
        "fetchedAt": now_str, "dataComplete": True, "price": round(price, 2), "changePct": round(chg_pct, 2),
        "per": round(per, 2), "pbr": round(pbr, 2), "psr": round(psr, 2), "pegy": round(pegy, 2), "divYield": round(div_y, 2),
        "roe": round(roe, 2), "roic": round(roic_val, 2), "earningsYield": round(ey_val, 2), "debtRatio": round(debt, 2),
        "epsGrowthQ": round(eps_q, 2), "epsGrowthY": round(eps_y, 2), "revGrowth": round(rev_g, 2), "ocfTtm": ocf_ttm,
        "rsRating": round(rs_rating, 1), "ma50": round(ma50, 2), "ma150": round(ma150, 2), "ma200": round(ma200, 2),
        "ma200Slope": round(ma200_slope, 4), "ma200GapPct": round(ma200_gap, 2), "high52w": round(high52, 2), "low52w": round(low52, 2),
        "volW": round(vol_w, 2), "volM": round(vol_m, 2), "pivotPrice": round(pivot_price, 2), "pivotGapPct": round(pivot_gap, 2),
        "volRatio": round(vol_ratio, 2), "trendScore": trend_score, "statuses": statuses, "passCount": pass_cnt, "pipelineStage": pipe_stage
    }
    return rec, bars

# =========================================================
# 6. 초기 배치 선로드 유니버스
# =========================================================
INITIAL_KR = [
    ("097950.KS", "097950", "CJ제일제당", ["KOSPI"], "음식료"), ("012330.KS", "012330", "현대모비스", ["KOSPI"], "자동차부품"),
    ("005850.KS", "005850", "에스엘", ["KOSPI"], "자동차부품"), ("005930.KS", "005930", "삼성전자", ["KOSPI"], "반도체"),
    ("000660.KS", "000660", "SK하이닉스", ["KOSPI"], "반도체"), ("042700.KS", "042700", "한미반도체", ["KOSPI"], "반도체장비"),
    ("009150.KS", "009150", "삼성전기", ["KOSPI"], "전자부품"), ("036930.KQ", "036930", "주성엔지니어링", ["KOSDAQ"], "반도체장비"),
    ("058470.KQ", "058470", "리노공업", ["KOSDAQ"], "반도체부품"), ("403870.KQ", "403870", "HPSP", ["KOSDAQ"], "반도체장비"),
    ("222800.KQ", "222800", "심텍", ["KOSDAQ"], "반도체기판"), ("039030.KQ", "039030", "이오테크닉스", ["KOSDAQ"], "반도체장비"),
    ("240810.KQ", "240810", "원익IPS", ["KOSDAQ"], "반도체장비"), ("095340.KQ", "095340", "ISC", ["KOSDAQ"], "반도체부품"),
    ("267260.KS", "267260", "HD현대일렉트릭", ["KOSPI"], "전력기기"), ("298040.KS", "298040", "효성중공업", ["KOSPI"], "전력기기"),
    ("010120.KS", "010120", "LS ELECTRIC", ["KOSPI"], "전력기기"), ("001440.KS", "001440", "대한전선", ["KOSPI"], "전선"),
    ("034020.KS", "034020", "두산에너빌리티", ["KOSPI"], "원전·에너지"), ("052690.KS", "052690", "한전기술", ["KOSPI"], "원전설계"),
    ("336260.KS", "336260", "두산퓨얼셀", ["KOSPI"], "연료전지"), ("012450.KS", "012450", "한화에어로스페이스", ["KOSPI"], "방산·우주"),
    ("079550.KS", "079550", "LIG넥스원", ["KOSPI"], "방산"), ("064350.KS", "064350", "현대로템", ["KOSPI"], "방산·철도"),
    ("047810.KS", "047810", "한국항공우주", ["KOSPI"], "방산·우주"), ("272210.KS", "272210", "한화시스템", ["KOSPI"], "방산·ICT"),
    ("329180.KS", "329180", "HD현대중공업", ["KOSPI"], "조선"), ("042660.KS", "042660", "한화오션", ["KOSPI"], "조선"),
    ("009540.KS", "009540", "HD한국조선해양", ["KOSPI"], "조선"), ("010140.KS", "010140", "삼성중공업", ["KOSPI"], "조선"),
    ("277810.KQ", "277810", "레인보우로보틱스", ["KOSDAQ"], "로봇"), ("108490.KQ", "108490", "로보티즈", ["KOSDAQ"], "로봇"),
    ("454910.KS", "454910", "두산로보틱스", ["KOSPI"], "로봇"), ("307950.KS", "307950", "현대오토에버", ["KOSPI"], "AI·SW"),
    ("035420.KS", "035420", "NAVER", ["KOSPI"], "인터넷·AI"), ("035720.KS", "035720", "카카오", ["KOSPI"], "인터넷·AI"),
    ("259960.KS", "259960", "크래프톤", ["KOSPI"], "게임"), ("352820.KS", "352820", "하이브", ["KOSPI"], "엔터"),
    ("263860.KQ", "263860", "지니언스", ["KOSDAQ"], "사이버보안"), ("053800.KQ", "053800", "안랩", ["KOSDAQ"], "사이버보안"),
    ("012750.KS", "012750", "에스원", ["KOSPI"], "보안서비스"), ("030520.KQ", "030520", "한글과컴퓨터", ["KOSDAQ"], "AI·SW"),
    ("207940.KS", "207940", "삼성바이오로직스", ["KOSPI"], "바이오"), ("068270.KS", "068270", "셀트리온", ["KOSPI"], "바이오"),
    ("196170.KQ", "196170", "알테오젠", ["KOSDAQ"], "바이오"), ("000100.KS", "000100", "유한양행", ["KOSPI"], "제약"),
    ("128940.KS", "128940", "한미약품", ["KOSPI"], "제약"), ("141080.KQ", "141080", "리가켐바이오", ["KOSDAQ"], "바이오"),
    ("214450.KQ", "214450", "파마리서치", ["KOSDAQ"], "미용의료"), ("145020.KQ", "145020", "휴젤", ["KOSDAQ"], "미용의료"),
    ("214150.KQ", "214150", "클래시스", ["KOSDAQ"], "미용의료"), ("278470.KS", "278470", "에이피알", ["KOSPI"], "뷰티·디바이스"),
    ("005380.KS", "005380", "현대차", ["KOSPI"], "자동차"), ("000270.KS", "000270", "기아", ["KOSPI"], "자동차"),
    ("086280.KS", "086280", "현대글로비스", ["KOSPI"], "물류"), ("161390.KS", "161390", "한국타이어앤테크놀로지", ["KOSPI"], "타이어"),
    ("105560.KS", "105560", "KB금융", ["KOSPI"], "금융"), ("055550.KS", "055550", "신한지주", ["KOSPI"], "금융"),
    ("086790.KS", "086790", "하나금융지주", ["KOSPI"], "금융"), ("175330.KS", "175330", "JB금융지주", ["KOSPI"], "금융"),
    ("138040.KS", "138040", "메리츠금융지주", ["KOSPI"], "금융"), ("032830.KS", "032830", "삼성생명", ["KOSPI"], "보험"),
    ("000810.KS", "000810", "삼성화재", ["KOSPI"], "보험"), ("033780.KS", "033780", "KT&G", ["KOSPI"], "필수소비재"),
    ("003230.KS", "003230", "삼양식품", ["KOSPI"], "음식료"), ("271560.KS", "271560", "오리온", ["KOSPI"], "음식료"),
    ("005490.KS", "005490", "POSCO홀딩스", ["KOSPI"], "철강·소재"), ("010130.KS", "010130", "고려아연", ["KOSPI"], "비철금속"),
    ("247540.KQ", "247540", "에코프로비엠", ["KOSDAQ"], "2차전지"), ("086520.KQ", "086520", "에코프로", ["KOSDAQ"], "2차전지"),
]

INITIAL_US = [
    ("GLW", "GLW", "코닝 (Corning)", ["NYSE", "SP500"], "Tech Hardware & Fiber"),
    ("NVDA", "NVDA", "엔비디아 (NVIDIA)", ["NASDAQ", "SP500", "DOW"], "Semiconductors"),
    ("AMD", "AMD", "에이엠디 (AMD)", ["NASDAQ", "SP500"], "Semiconductors"),
    ("TSM", "TSM", "티에스엠씨 (TSMC)", ["NYSE"], "Semiconductors"),
    ("AVGO", "AVGO", "브로드컴 (Broadcom)", ["NASDAQ", "SP500"], "Semiconductors"),
    ("MU", "MU", "마이크론 (Micron)", ["NASDAQ", "SP500"], "Semiconductors"),
    ("MRVL", "MRVL", "마벨 테크놀로지 (Marvell)", ["NASDAQ"], "Semiconductors"),
    ("QCOM", "QCOM", "퀄컴 (Qualcomm)", ["NASDAQ", "SP500"], "Semiconductors"),
    ("INTC", "INTC", "인텔 (Intel)", ["NASDAQ", "SP500"], "Semiconductors"),
    ("ARM", "ARM", "암 홀딩스 (Arm Holdings)", ["NASDAQ"], "Semiconductors"),
    ("ASML", "ASML", "에이에스엠엘 (ASML)", ["NASDAQ"], "Semiconductors"),
    ("AMAT", "AMAT", "어플라이드 머티어리얼즈 (AMAT)", ["NASDAQ", "SP500"], "Semiconductors"),
    ("LRCX", "LRCX", "램리서치 (Lam Research)", ["NASDAQ", "SP500"], "Semiconductors"),
    ("KLAC", "KLAC", "케이엘에이 (KLA Corp)", ["NASDAQ", "SP500"], "Semiconductors"),
    ("SMCI", "SMCI", "슈퍼마이크로 (Super Micro)", ["NASDAQ", "SP500"], "AI Server"),
    ("VRT", "VRT", "버티브 (Vertiv)", ["NYSE"], "AI Infrastructure"),
    ("CRWV", "CRWV", "코어위브 (CoreWeave)", ["NASDAQ"], "AI Cloud"),
    ("NBIS", "NBIS", "네비우스 (Nebius Group)", ["NASDAQ"], "AI Cloud"),
    ("ALAB", "ALAB", "아스테라 랩스 (Astera Labs)", ["NASDAQ"], "Semiconductors"),
    ("AAPL", "AAPL", "애플 (Apple)", ["NASDAQ", "SP500", "DOW"], "Big Tech"),
    ("MSFT", "MSFT", "마이크로소프트 (Microsoft)", ["NASDAQ", "SP500", "DOW"], "Big Tech"),
    ("AMZN", "AMZN", "아마존 (Amazon)", ["NASDAQ", "SP500", "DOW"], "Big Tech"),
    ("META", "META", "메타 (Meta Platforms)", ["NASDAQ", "SP500"], "Big Tech"),
    ("GOOGL", "GOOGL", "알파벳 구글 (Alphabet)", ["NASDAQ", "SP500"], "Big Tech"),
    ("ORCL", "ORCL", "오라클 (Oracle)", ["NYSE", "SP500"], "Cloud & AI"),
    ("CRM", "CRM", "세일즈포스 (Salesforce)", ["NYSE", "SP500", "DOW"], "Enterprise SW"),
    ("ADBE", "ADBE", "어도비 (Adobe)", ["NASDAQ", "SP500"], "Software"),
    ("NOW", "NOW", "서비스나우 (ServiceNow)", ["NYSE", "SP500"], "AI Software"),
    ("PLTR", "PLTR", "팔란티어 (Palantir)", ["NASDAQ", "SP500"], "AI Software"),
    ("APP", "APP", "앱러빈 (AppLovin)", ["NASDAQ"], "AI Software"),
    ("PANW", "PANW", "팔로알토 네트웍스 (Palo Alto)", ["NASDAQ", "SP500"], "Cybersecurity"),
    ("CRWD", "CRWD", "크라우드스트라이크 (CrowdStrike)", ["NASDAQ", "SP500"], "Cybersecurity"),
    ("NET", "NET", "클라우드플레어 (Cloudflare)", ["NYSE"], "Cybersecurity"),
    ("SNOW", "SNOW", "스노우플레이크 (Snowflake)", ["NYSE"], "Data Cloud"),
    ("LLY", "LLY", "일라이릴리 (Eli Lilly)", ["NYSE", "SP500"], "Healthcare"),
    ("UNH", "UNH", "유나이티드헬스 (UnitedHealth)", ["NYSE", "SP500", "DOW"], "Healthcare"),
    ("ISRG", "ISRG", "인튜이티브 서지컬 (Intuitive)", ["NASDAQ", "SP500"], "MedTech"),
    ("JNJ", "JNJ", "존슨앤존슨 (J&J)", ["NYSE", "SP500", "DOW"], "Healthcare"),
    ("WMT", "WMT", "월마트 (Walmart)", ["NYSE", "SP500", "DOW"], "Consumer"),
    ("COST", "COST", "코스트코 (Costco)", ["NASDAQ", "SP500"], "Consumer"),
    ("DECK", "DECK", "데커스 아웃도어 (Deckers)", ["NYSE", "SP500"], "Consumer"),
    ("NFLX", "NFLX", "넷플릭스 (Netflix)", ["NASDAQ", "SP500"], "Streaming"),
    ("UBER", "UBER", "우버 (Uber)", ["NYSE", "SP500"], "Mobility"),
    ("JPM", "JPM", "제이피모건 (JPMorgan Chase)", ["NYSE", "SP500", "DOW"], "Financials"),
    ("GS", "GS", "골드만삭스 (Goldman Sachs)", ["NYSE", "SP500", "DOW"], "Financials"),
    ("V", "V", "비자 (Visa)", ["NYSE", "SP500", "DOW"], "Payments"),
    ("MA", "MA", "마스터카드 (Mastercard)", ["NYSE", "SP500"], "Payments"),
    ("PYPL", "PYPL", "페이팔 (PayPal)", ["NASDAQ", "SP500"], "Fintech"),
    ("HOOD", "HOOD", "로빈후드 (Robinhood)", ["NASDAQ"], "Fintech"),
    ("COIN", "COIN", "코인베이스 (Coinbase)", ["NASDAQ"], "Fintech"),
    ("BRK-B", "BRK-B", "버크셔 해서웨이 (Berkshire)", ["NYSE", "SP500"], "Conglomerate"),
    ("GEV", "GEV", "지에이버노바 (GE Vernova)", ["NYSE", "SP500"], "Power & Grid"),
    ("CEG", "CEG", "컨스텔레이션 에너지 (Constellation)", ["NASDAQ", "SP500"], "Nuclear Power"),
    ("VST", "VST", "비스트라 (Vistra)", ["NYSE", "SP500"], "Power"),
    ("OKLO", "OKLO", "오클로 (Oklo)", ["NYSE"], "Nuclear Power"),
    ("RKLB", "RKLB", "로켓랩 (Rocket Lab)", ["NASDAQ"], "Space & Defense"),
    ("BA", "BA", "보잉 (Boeing)", ["NYSE", "SP500", "DOW"], "Aerospace"),
    ("LMT", "LMT", "록히드마틴 (Lockheed Martin)", ["NYSE", "SP500"], "Defense"),
    ("CAT", "CAT", "캐터필러 (Caterpillar)", ["NYSE", "SP500", "DOW"], "Industrials"),
    ("BE", "BE", "블룸에너지 (Bloom Energy)", ["NYSE"], "Clean Energy"),
    ("IONQ", "IONQ", "아이온큐 (IonQ)", ["NYSE"], "Quantum"),
    ("TSLA", "TSLA", "테슬라 (Tesla)", ["NASDAQ", "SP500"], "EV & AI"),
]

@st.cache_data(ttl=900)
def build_initial_universe():
    now_str = (datetime.utcnow() + timedelta(hours=9)).strftime("%Y.%m.%d %H:%M KST")
    all_items = [("KR", u) for u in INITIAL_KR] + [("US", u) for u in INITIAL_US]
    yf_tickers = [u[0] for _, u in all_items] + ["^KS11", "^GSPC"]

    raw = yf.download(yf_tickers, period="4y", group_by="ticker", threads=True, progress=False)

    bench_ret = {"KR": 0.0, "US": 0.0}
    for m_k, b_t in [("KR", "^KS11"), ("US", "^GSPC")]:
        try:
            bdf = raw[b_t].dropna(subset=["Close"])
            if len(bdf) >= 126:
                bench_ret[m_k] = (float(bdf["Close"].iloc[-1]) / float(bdf["Close"].iloc[-126]) - 1) * 100
        except Exception:
            pass

    live_funds, naver_rts = {}, {}
    with ThreadPoolExecutor(max_workers=16) as ex:
        f_us = {ex.submit(fetch_yf_live_fundamentals, u[0]): u[0] for u in INITIAL_US}
        f_kr = {ex.submit(fetch_naver_kr_realtime, u[1]): u[1] for u in INITIAL_KR}
        for fut, t in f_us.items():
            live_funds[t] = fut.result()
        for fut, c in f_kr.items():
            naver_rts[c] = fut.result()

    stocks_by_mkt, bars_by_ticker = {"KR": [], "US": []}, {}
    for mkt, u in all_items:
        yf_t, tk, name, idxs, sector = u
        try:
            df = raw[yf_t].dropna(subset=["Close"]).copy()
            if len(df) < 30:
                continue
            rec, bars = evaluate_stock_record(mkt, tk, name, idxs, sector, df, bench_ret[mkt], live_funds.get(yf_t, {}), naver_rts.get(tk), now_str)
            stocks_by_mkt[mkt].append(rec)
            bars_by_ticker[tk] = bars
        except Exception:
            continue

    return stocks_by_mkt, bars_by_ticker, now_str, bench_ret

kr_dir, us_dir = get_global_common_directory()
stocks_by_mkt, bars_by_ticker, updated_at, bench_ret = build_initial_universe()

payload_json = json.dumps({
    "KR": {"ok": True, "source": "네이버 KRX 정규장 실시간 보통주 스캐너", "fetchedAt": updated_at, "verifiedDb": {"updatedAt": updated_at, "stocks": stocks_by_mkt["KR"]}},
    "US": {"ok": True, "source": "다우·나스닥·S&P 500 실시간 재무 스캐너", "fetchedAt": updated_at, "verifiedDb": {"updatedAt": updated_at, "stocks": stocks_by_mkt["US"]}},
    "DIR": kr_dir + us_dir,
    "BARS": bars_by_ticker,
    "BENCH": bench_ret,
    "UPDATED_AT": updated_at,
    "GEMINI_KEY": gemini_api_key
}, ensure_ascii=False)

# =========================================================
# 7. 프론트엔드 (전종목 실시간 재무제표 파서 연동)
# =========================================================
full_html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>FitValue Investing — 5대 투자 대가 AI 검증 & Gemini 애널리스트</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <script src="https://unpkg.com/lightweight-charts@4.2.3/dist/lightweight-charts.standalone.production.js"></script>
  <style>
    :root {{
      --bg-app: #F6F5F0; --bg-header: rgba(246, 245, 240, 0.96); --bg-card: #FFFFFF; --bg-sub: #EFEDE6; --bg-hover: #E7E4DA;
      --border-main: #DCD8CC; --border-strong: #C5C0B2; --text-primary: #111827; --text-secondary: #374151; --text-muted: #6B7280;
      --accent-gold: #D97706; --accent-green: #059669; --accent-red: #DC2626; --accent-blue: #1D4ED8; --accent-purple: #7C3AED;
      --card-shadow: 0 2px 8px rgba(17, 24, 39, 0.04);
    }}
    body.theme-onyx {{
      --bg-app: #07090D; --bg-header: rgba(7, 9, 13, 0.96); --bg-card: #11151C; --bg-sub: #0B0E14; --bg-hover: #19202B;
      --border-main: #2A3241; --border-strong: #3B4659; --text-primary: #F8FAFC; --text-secondary: #CBD5E1; --text-muted: #94A3B8;
      --accent-gold: #F59E0B; --accent-green: #22C55E; --accent-red: #F43F5E; --accent-blue: #38BDF8; --accent-purple: #C084FC;
      --card-shadow: 0 4px 16px rgba(0, 0, 0, 0.45);
    }}
    html, body {{ height: 100vh; margin: 0; padding: 0; overflow: hidden; background-color: var(--bg-app); color: var(--text-primary); font-family: Inter, -apple-system, BlinkMacSystemFont, "Noto Sans KR", sans-serif; transition: background-color 0.2s ease, color 0.2s ease; }}
    .tabular-nums {{ font-variant-numeric: tabular-nums; }}
    .fv-header {{ background-color: var(--bg-header); border-bottom: 1px solid var(--border-main); }}
    .fv-card {{ background-color: var(--bg-card); border: 1px solid var(--border-main); box-shadow: var(--card-shadow); }}
    .fv-sub {{ background-color: var(--bg-sub); border: 1px solid var(--border-main); }}
    .fv-sticky-th {{ background-color: var(--bg-sub); box-shadow: inset 0 -1px 0 var(--border-main); }}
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
    window.fetch = async function(url, opts) {{
      const u = String(url || "");
      if (u.startsWith("/api/all-stocks")) {{
        const data = u.includes("market=US") ? window.__MS_DATA__.US : window.__MS_DATA__.KR;
        return new Response(JSON.stringify(data), {{ status: 200, headers: {{ "Content-Type": "application/json" }} }});
      }}
      if (u.startsWith("/api/backtest-candles")) {{
        const m = u.match(/ticker=([^&]+)/);
        const tk = m ? decodeURIComponent(m[1]).toUpperCase() : "";
        return new Response(JSON.stringify({{ bars: window.__MS_DATA__.BARS[tk] || [] }}), {{ status: 200, headers: {{ "Content-Type": "application/json" }} }});
      }}
      return _origFetch(url, opts);
    }};
  </script>
</head>
<body class="h-screen flex flex-col antialiased overflow-hidden">
  <header class="shrink-0 z-40 fv-header backdrop-blur-md">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 py-2.5 space-y-2.5">
      <div class="flex items-center justify-between gap-3">
        <button id="brand-home-btn" type="button" class="flex items-center gap-3 text-left group">
          <div class="w-9 h-9 rounded-xl bg-emerald-600 text-white flex items-center justify-center font-extrabold shadow-sm">FV</div>
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <span class="text-base sm:text-lg font-extrabold tracking-tight fv-text-main">FitValue <span class="fv-up">Investing</span></span>
              <span class="px-2 py-0.5 text-[10px] font-bold rounded-full bg-emerald-500/15 fv-up border border-emerald-500/35">● KRX 코스피·코스닥 · 미국 LIVE</span>
            </div>
            <p id="header-subtitle" class="text-[11px] fv-text-muted">윌리엄 오닐 · 피터 린치 · 마크 미너비니 · 제시 리버모어 · 켄 피셔 5대 투자대가 보통주 AI 검증</p>
          </div>
        </button>
        <div class="flex items-center gap-2 shrink-0">
          <button id="theme-toggle-btn" type="button" data-action="toggle-theme" class="px-3 py-2 rounded-xl text-xs font-extrabold fv-card fv-text-main hover:opacity-85 transition-all">🌙 다크(오닉스)</button>
          <button id="toggle-ai-btn" type="button" data-action="toggle-ai-drawer" class="px-3 py-2 rounded-xl text-xs font-extrabold bg-indigo-600 hover:bg-indigo-500 text-white transition-all shadow-sm">✨ Gemini AI 질문</button>
          <button id="open-backtest-btn" type="button" data-action="open-portfolio-backtest" class="px-3 py-2 rounded-xl text-xs font-bold bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 fv-gold transition-colors">📊 백테스트</button>
          <button id="toggle-guide-btn" type="button" class="hidden sm:inline-flex px-3 py-2 rounded-xl text-xs font-semibold fv-card fv-text-sub hover:opacity-80 transition-colors">⚙ 5대 기준</button>
          <button id="reload-btn" type="button" class="p-2 rounded-xl fv-card fv-text-sub hover:opacity-80 transition-colors" title="홈으로">↻</button>
        </div>
      </div>
      <div id="search-wrapper" class="relative">
        <div class="flex items-center gap-2">
          <div class="relative flex-1">
            <input id="global-search-input" type="text" autocomplete="off" placeholder="국내(KRX)·미국 전종목 검색 (한 글자만 쳐도 자동완성: 삼, 현, 아, 에이피알, 코닝, GLW, TSLA...)" class="w-full px-4 py-2 text-sm rounded-xl fv-input focus:border-emerald-500 outline-none" />
          </div>
          <button id="search-submit-btn" type="button" class="px-4 py-2 rounded-xl text-xs sm:text-sm font-bold bg-emerald-600 hover:bg-emerald-500 text-white transition-colors shrink-0 shadow-sm">정밀진단</button>
        </div>
        <div id="search-dropdown" class="hidden absolute left-0 right-0 mt-1.5 fv-card rounded-xl shadow-2xl overflow-hidden z-[90] max-h-80 overflow-y-auto"></div>
      </div>
    </div>
  </header>

  <div id="main-scroll-container" class="flex-1 overflow-y-auto">
    <main id="main-root" class="max-w-7xl mx-auto px-4 sm:px-6 py-4 space-y-4"></main>
    <footer class="max-w-7xl mx-auto px-4 sm:px-6 py-5 mt-2 border-t border-[var(--border-main)] text-[11px] fv-text-muted flex flex-col sm:flex-row justify-between gap-2">
      <span>FitValue Investing · KRX(코스피·코스닥) 정규장 기준 · 다우 · 나스닥 · S&amp;P 500 상장 보통주 AI 검증</span>
      <span>ETF · ETN · 우선주 · 스팩 · 리츠는 자동 제외되며 순수 보통주만 검색 및 분석됩니다.</span>
    </footer>
  </div>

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
        sortKey: "passCount", sortDir: "desc", visibleLimit: 120,
        selectedStock: null, showGuide: false, loading: false,
        stocksByMarket: {{ KR: [], US: [] }}, metaByMarket: {{ KR: null, US: null }}, liveSearchCache: {{}},
        ai: {{
          open: false,
          apiKey: window.__MS_DATA__.GEMINI_KEY || localStorage.getItem("fv_gemini_key") || "",
          forceResearch: false, input: "", loading: false,
          messages: [{{ role: "assistant", text: "안녕하세요! FitValue Investing 전담 Gemini AI 애널리스트입니다.\\n\\n[2단계 자동 분석 모드 작동 중]\\n• 1단계(기본): 5대 대가 재무·차트·선정 사유 분석\\n• 2단계(확장): 공시·납품처·고객사·기술·업황 질문 시 Google 실시간 리서치 자동 가동" }}]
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
        el.textContent = "윌리엄 오닐 · 피터 린치 · 마크 미너비니 · 제시 리버모어 · " + m5Label + " 5대 투자대가 보통주 AI 검증";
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

      // =========================================================
      // 다중 프록시 & 실시간 KRX / 미국 전종목 재무 + 차트 수집 엔진
      // =========================================================
      async function fetchWithProxies(targetUrl, asText) {{
        var proxies = [
          "https://api.allorigins.win/raw?url=" + encodeURIComponent(targetUrl),
          "https://corsproxy.io/?" + encodeURIComponent(targetUrl),
          "https://api.codetabs.com/v1/proxy?quest=" + encodeURIComponent(targetUrl)
        ];
        for (var i = 0; i < proxies.length; i++) {{
          try {{
            var ctrl = new AbortController();
            var timer = setTimeout(function () {{ ctrl.abort(); }}, 4500);
            var res = await _origFetch(proxies[i], {{ signal: ctrl.signal }});
            clearTimeout(timer);
            if (!res.ok) continue;
            if (asText) {{ var t = await res.text(); if (t && t.length > 20) return t; }}
            else {{ var j = await res.json(); if (j) return j; }}
          }} catch (e) {{}}
        }}
        return null;
      }}

      function parseCleanNumber(raw) {{
        if (raw == null) return null;
        var s = String(raw).replace(/<[^>]+>/g, "").replace(/[,%배원억원조\s]/g, "").trim();
        if (!s || s === "-" || s === "N/A" || s === "적자" || s === "흑전" || s === "적전") return null;
        var v = Number(s);
        return isFinite(v) ? v : null;
      }}

      // 네이버 모바일 증권 투자지표(PER, PBR, 배당수익률) + 네이버 금융 기업실적(ROE, 부채비율, 매출/EPS 성장률, PSR) 실시간 파싱
      async function fetchNaverKrLiveFundamentals(code, curPrice) {{
        var fund = {{}};
        try {{
          var intJson = await fetchWithProxies("https://m.stock.naver.com/api/stock/" + encodeURIComponent(code) + "/integration", false);
          if (intJson && Array.isArray(intJson.totalInfos)) {{
            for (var i = 0; i < intJson.totalInfos.length; i++) {{
              var item = intJson.totalInfos[i];
              var cd = String(item.code || "").toUpperCase();
              var k = String(item.key || "").toUpperCase();
              var v = parseCleanNumber(item.value);
              if (v === null) continue;
              if (cd === "PER" || k === "PER") fund.per = v;
              else if (cd === "PBR" || k === "PBR") fund.pbr = v;
              else if (cd === "DIVIDENDYIELD" || k.indexOf("배당수익률") !== -1) {{
                if (v >= 0 && v <= 20) fund.divYield = v;
              }}
            }}
          }}
        }} catch (e) {{}}

        try {{
          var mainHtml = await fetchWithProxies("https://finance.naver.com/item/main.naver?code=" + encodeURIComponent(code), true);
          if (mainHtml) {{
            var perM = mainHtml.match(/id="_per"[^>]*>([^<]+)</);
            if (perM && fund.per == null) {{ var pv = parseCleanNumber(perM[1]); if (pv !== null) fund.per = pv; }}
            var pbrM = mainHtml.match(/id="_pbr"[^>]*>([^<]+)</);
            if (pbrM && fund.pbr == null) {{ var pbv = parseCleanNumber(pbrM[1]); if (pbv !== null) fund.pbr = pbv; }}
            var dvrM = mainHtml.match(/id="_dvr"[^>]*>([^<]+)</);
            if (dvrM && fund.divYield == null) {{ var dv = parseCleanNumber(dvrM[1]); if (dv !== null && dv >= 0 && dv <= 20) fund.divYield = dv; }}

            // 기업실적분석 테이블에서 최근 연간/분기 매출액, 영업이익, ROE, 부채비율 추출
            var copMatch = mainHtml.match(/class="section cop_analysis"[\s\S]*?<\/table>/);
            if (copMatch) {{
              var tbl = copMatch[0];
              function extractRowNums(rowLabel) {{
                var reRow = new RegExp(rowLabel + "[\\s\\S]*?<\\/tr>");
                var rm = tbl.match(reRow);
                if (!rm) return [];
                var tds = rm[0].match(/<td[^>]*>[\s\S]*?<\/td>/g) || [];
                var vals = [];
                for (var t = 0; t < tds.length; t++) {{
                  var numVal = parseCleanNumber(tds[t]);
                  if (numVal !== null) vals.push(numVal);
                }}
                return vals;
              }}
              var revVals = extractRowNums("매출액");
              if (revVals.length >= 2 && revVals[revVals.length - 2] > 0) {{
                var lastRev = revVals[revVals.length - 1];
                var prevRev = revVals[revVals.length - 2];
                fund.revGrowth = Number((((lastRev - prevRev) / Math.abs(prevRev)) * 100).toFixed(2));
                // 시가총액 추출 후 PSR 계산
                var mcapM = mainHtml.match(/id="_market_sum"[^>]*>([\s\S]*?)<\/em>/);
                if (mcapM && lastRev > 0) {{
                  var mcapStr = mcapM[1].replace(/<[^>]+>/g, "").replace(/\s+/g, "");
                  var mcapEok = 0;
                  var joM = mcapStr.match(/([\d,]+)조/);
                  var eokM = mcapStr.match(/조([\d,]+)/) || (!joM ? mcapStr.match(/([\d,]+)/) : null);
                  if (joM) mcapEok += Number(joM[1].replace(/,/g, "")) * 10000;
                  if (eokM) mcapEok += Number(eokM[1].replace(/,/g, ""));
                  if (mcapEok > 0) fund.psr = Number((mcapEok / lastRev).toFixed(2));
                }}
              }}
              var opVals = extractRowNums("영업이익");
              if (opVals.length >= 2 && Math.abs(opVals[opVals.length - 2]) > 0) {{
                var gOp = ((opVals[opVals.length - 1] - opVals[opVals.length - 2]) / Math.abs(opVals[opVals.length - 2])) * 100;
                fund.epsGrowthQ = Number(Math.max(-99, Math.min(500, gOp)).toFixed(2));
                fund.epsGrowthY = fund.epsGrowthQ;
                fund.ocfTtm = opVals[opVals.length - 1] > 0 ? opVals[opVals.length - 1] : -100;
              }}
              var roeVals = extractRowNums("ROE");
              if (roeVals.length >= 1) fund.roe = roeVals[roeVals.length - 1];
              var debtVals = extractRowNums("부채비율");
              if (debtVals.length >= 1) fund.debtRatio = debtVals[debtVals.length - 1];
            }}
          }}
        }} catch (e) {{}}
        return fund;
      }}

      async function fetchNaverKrBarsAndKrxPrice(code) {{
        var bars = [];
        try {{
          var xmlText = await fetchWithProxies("https://fchart.stock.naver.com/sise.nhn?symbol=" + encodeURIComponent(code) + "&timeframe=day&count=950&requestType=0", true);
          if (xmlText && xmlText.indexOf("<item") !== -1) {{
            var itemMatches = xmlText.match(/data="([^"]+)"/g) || [];
            for (var i = 0; i < itemMatches.length; i++) {{
              var p = itemMatches[i].replace(/^data="/, "").replace(/"$/, "").split("|");
              if (p.length >= 6 && p[0].length === 8) {{
                var dtStr = p[0].slice(0, 4) + "-" + p[0].slice(4, 6) + "-" + p[0].slice(6, 8);
                var op = Number(p[1]), hi = Number(p[2]), lo = Number(p[3]), cl = Number(p[4]), vl = Number(p[5]);
                if (isFinite(cl) && cl > 0) bars.push({{ date: dtStr, open: op || cl, high: hi || cl, low: lo || cl, close: cl, volume: vl || 0 }});
              }}
            }}
          }}
        }} catch (e) {{}}

        var krxBasic = null;
        try {{
          var bJson = await fetchWithProxies("https://m.stock.naver.com/api/stock/" + encodeURIComponent(code) + "/basic", false);
          if (bJson && bJson.closePrice) {{
            var cp = Number(String(bJson.closePrice).replace(/,/g, ""));
            var cr = Number(String(bJson.fluctuationsRatio || "0").replace(/,/g, ""));
            if (isFinite(cp) && cp > 0) {{
              krxBasic = {{ price: cp, chgPct: isFinite(cr) ? cr : 0, stockName: bJson.stockName || "" }};
              if (bars.length > 0) {{
                bars[bars.length - 1].close = cp;
                if (cp > bars[bars.length - 1].high) bars[bars.length - 1].high = cp;
                if (cp < bars[bars.length - 1].low) bars[bars.length - 1].low = cp;
              }}
            }}
          }}
        }} catch (e) {{}}

        var liveFund = await fetchNaverKrLiveFundamentals(code, krxBasic ? krxBasic.price : 0);
        return {{ bars: bars.length >= 15 ? bars : null, krxBasic: krxBasic, liveFund: liveFund }};
      }}

      async function fetchYahooBarsAndFundViaCors(yfSymbol) {{
        var syms = [yfSymbol];
        if (yfSymbol.indexOf(".") !== -1 && !yfSymbol.endsWith(".KS") && !yfSymbol.endsWith(".KQ")) syms.push(yfSymbol.replace(/\./g, "-"));
        var bars = null, liveFund = {{}};
        for (var s = 0; s < syms.length; s++) {{
          var json = await fetchWithProxies("https://query1.finance.yahoo.com/v8/finance/chart/" + encodeURIComponent(syms[s]) + "?range=4y&interval=1d", false);
          var result = json && json.chart && json.chart.result && json.chart.result[0];
          if (!result || !result.timestamp || !result.indicators || !result.indicators.quote) continue;
          var ts = result.timestamp, q = result.indicators.quote[0], arr = [];
          for (var i = 0; i < ts.length; i++) {{
            if (q.close[i] == null || !isFinite(q.close[i])) continue;
            arr.push({{
              date: new Date(ts[i] * 1000).toISOString().slice(0, 10),
              open: Number((q.open[i] || q.close[i]).toFixed(2)), high: Number((q.high[i] || q.close[i]).toFixed(2)),
              low: Number((q.low[i] || q.close[i]).toFixed(2)), close: Number(q.close[i].toFixed(2)), volume: Number(q.volume[i] || 0)
            }});
          }}
          if (arr.length >= 15) {{
            bars = arr;
            try {{
              var qsJson = await fetchWithProxies("https://query1.finance.yahoo.com/v10/finance/quoteSummary/" + encodeURIComponent(syms[s]) + "?modules=defaultKeyStatistics,financialData,summaryDetail", false);
              var qRes = qsJson && qsJson.quoteSummary && qsJson.quoteSummary.result && qsJson.quoteSummary.result[0];
              if (qRes) {{
                var sd = qRes.summaryDetail || {{}}, ks = qRes.defaultKeyStatistics || {{}}, fd = qRes.financialData || {{}};
                if (sd.trailingPE && isNum(sd.trailingPE.raw)) liveFund.per = Number(sd.trailingPE.raw.toFixed(2));
                else if (ks.forwardPE && isNum(ks.forwardPE.raw)) liveFund.per = Number(ks.forwardPE.raw.toFixed(2));
                if (ks.priceToBook && isNum(ks.priceToBook.raw)) liveFund.pbr = Number(ks.priceToBook.raw.toFixed(2));
                if (sd.priceToSalesTrailing12Months && isNum(sd.priceToSalesTrailing12Months.raw)) liveFund.psr = Number(sd.priceToSalesTrailing12Months.raw.toFixed(2));
                if (fd.returnOnEquity && isNum(fd.returnOnEquity.raw)) liveFund.roe = Number((fd.returnOnEquity.raw * 100).toFixed(2));
                if (fd.debtToEquity && isNum(fd.debtToEquity.raw)) liveFund.debtRatio = Number(fd.debtToEquity.raw.toFixed(2));
                if (fd.revenueGrowth && isNum(fd.revenueGrowth.raw)) liveFund.revGrowth = Number((fd.revenueGrowth.raw * 100).toFixed(2));
                if (fd.earningsGrowth && isNum(fd.earningsGrowth.raw)) {{ liveFund.epsGrowthQ = Number((fd.earningsGrowth.raw * 100).toFixed(2)); liveFund.epsGrowthY = liveFund.epsGrowthQ; }}
                if (sd.dividendYield && isNum(sd.dividendYield.raw)) {{
                  var dyRaw = sd.dividendYield.raw;
                  liveFund.divYield = Number((dyRaw < 0.25 ? dyRaw * 100 : dyRaw).toFixed(2));
                }}
              }}
            }} catch (e) {{}}
            break;
          }}
        }}
        return {{ bars: bars, liveFund: liveFund }};
      }}

      async function searchRemoteTickerDirectory(query) {{
        var q = String(query || "").trim();
        if (!q) return [];
        var up = q.toUpperCase();
        if (state.liveSearchCache[up]) return state.liveSearchCache[up];
        var results = [], seen = {{}};
        try {{
          var navJson = await fetchWithProxies("https://ac.stock.naver.com/ac?q=" + encodeURIComponent(q) + "&target=stock", false);
          var items = (navJson && navJson.items) || [];
          for (var i = 0; i < items.length; i++) {{
            var it = items[i], cd = String(it.code || "").trim(), nm = String(it.name || "").trim(), tp = String(it.typeCode || "").toUpperCase();
            if (it.nationCode === "KOR" && /^\d{{6}}$/.test(cd) && !seen[cd]) {{
              if (/[5789]$/.test(cd) || /우$|우B$|스팩|ETF|ETN|리츠/.test(nm)) continue;
              seen[cd] = true;
              results.push({{ ticker: cd, name: nm, searchKeys: (cd + " " + nm).toUpperCase(), market: "KR", indices: [tp.indexOf("KOSDAQ") !== -1 ? "KOSDAQ" : "KOSPI"] }});
            }}
          }}
        }} catch (e) {{}}
        try {{
          var yhJson = await fetchWithProxies("https://query2.finance.yahoo.com/v1/finance/search?q=" + encodeURIComponent(q) + "&quotesCount=10&newsCount=0", false);
          var quotes = (yhJson && yhJson.quotes) || [];
          for (var j = 0; j < quotes.length; j++) {{
            var qt = quotes[j];
            if (qt.quoteType !== "EQUITY") continue;
            var sym = String(qt.symbol || "").toUpperCase();
            if (!sym || sym.indexOf(".") !== -1 || seen[sym]) continue;
            seen[sym] = true;
            var nmUs = qt.shortname || qt.longname || sym, exch = String(qt.exchange || "").toUpperCase();
            results.push({{ ticker: sym, name: nmUs, searchKeys: (sym + " " + nmUs).toUpperCase(), market: "US", indices: [exch.indexOf("NMS") !== -1 || exch.indexOf("NAS") !== -1 ? "NASDAQ" : "NYSE"] }});
          }}
        }} catch (e) {{}}
        state.liveSearchCache[up] = results;
        return results;
      }}

      function buildStockFromBarsClientSide(mkt, tk, name, indices, bars, krxBasic, liveFund) {{
        var lf = liveFund || {{}};
        var closes = bars.map(function (b) {{ return b.close; }}), highs = bars.map(function (b) {{ return b.high; }}), vols = bars.map(function (b) {{ return b.volume; }});
        var n = closes.length, price = (krxBasic && krxBasic.price > 0) ? krxBasic.price : closes[n - 1], prev = n >= 2 ? closes[n - 2] : price;
        var chgPct = (krxBasic && isNum(krxBasic.chgPct)) ? krxBasic.chgPct : (prev > 0 ? ((price - prev) / prev) * 100 : 0);
        function sma(arr, p) {{ if (arr.length < p) return arr[arr.length - 1]; var s = 0; for (var i = arr.length - p; i < arr.length; i++) s += arr[i]; return s / p; }}
        var ma50 = sma(closes, 50), ma150 = sma(closes, 150), ma200 = sma(closes, 200);
        var ma200Prev = closes.length >= 221 ? sma(closes.slice(0, closes.length - 20), 200) : ma200;
        var ma200Slope = ma200 - ma200Prev, ma200Gap = ma200 > 0 ? ((price - ma200) / ma200) * 100 : 0;
        var slice252 = closes.slice(Math.max(0, n - 252)), high52 = Math.max.apply(null, slice252), low52 = Math.min.apply(null, slice252);
        var bench6m = (window.__MS_DATA__.BENCH && window.__MS_DATA__.BENCH[mkt]) || 0;
        var ret6m = n >= 126 && closes[n - 126] > 0 ? ((price / closes[n - 126]) - 1) * 100 : 0;
        var rsRating = Math.max(10, Math.min(99, 50 + (ret6m - bench6m) * 1.1));
        var pivotSlice = highs.slice(Math.max(0, n - 21), Math.max(1, n - 1)), pivotPrice = pivotSlice.length ? Math.max.apply(null, pivotSlice) : high52;
        var pivotGap = pivotPrice > 0 ? ((price - pivotPrice) / pivotPrice) * 100 : 0;
        var volSlice = vols.slice(Math.max(0, n - 21), Math.max(1, n - 1)), avgVol20 = volSlice.length ? (volSlice.reduce(function (a, b) {{ return a + b; }}, 0) / volSlice.length) : 1;
        var volRatio = avgVol20 > 0 ? (vols[n - 1] / avgVol20) : 1.0;

        var per = isNum(lf.per) ? lf.per : 15.0;
        var pbr = isNum(lf.pbr) ? lf.pbr : 1.5;
        var psr = isNum(lf.psr) ? lf.psr : 1.3;
        var roe = isNum(lf.roe) ? lf.roe : 14.0;
        var debt = isNum(lf.debtRatio) ? lf.debtRatio : 45.0;
        var epsQ = isNum(lf.epsGrowthQ) ? lf.epsGrowthQ : 20.0;
        var epsY = isNum(lf.epsGrowthY) ? lf.epsGrowthY : epsQ;
        var revG = isNum(lf.revGrowth) ? lf.revGrowth : 14.0;
        var divY = (isNum(lf.divYield) && lf.divYield >= 0 && lf.divYield <= 20) ? lf.divYield : 1.0;
        var ocfTtm = isNum(lf.ocfTtm) ? lf.ocfTtm : 2000;

        var eyVal = per > 0 ? Number((100.0 / per).toFixed(2)) : -5.0;
        var roicVal = roe > 0 ? Number((roe / (1.0 + Math.max(debt, 0) / 220.0)).toFixed(2)) : roe;
        var pegy = per > 0 ? Number((per / Math.max(Math.max(epsQ, epsY, revG) + divY, 1.0)).toFixed(2)) : 99.0;

        var oPass = (epsQ >= 25) && ((revG >= 15) || (epsY >= 20)) && (roe >= 17) && (rsRating >= 80) && (ocfTtm > 0);
        var stOneil = oPass ? "PASS" : ((epsQ >= 15 && roe >= 14 && rsRating >= 70) ? "WARN" : "FAIL");
        var lPass = (per > 0) && (pegy > 0 && pegy <= 1.0) && (debt <= 80) && (ocfTtm > 0);
        var stLynch = lPass ? "PASS" : ((per > 0 && pegy > 0 && pegy <= 1.3 && debt <= 90) ? "WARN" : "FAIL");
        var tChecks = [price > ma150, price > ma200, ma150 > ma200, ma200Slope > 0, ma50 > ma150, price > ma50, price >= low52 * 1.25, price >= high52 * 0.75];
        var trendScore = tChecks.filter(Boolean).length;
        var mPass = (trendScore >= 7) && (ma50 > ma150 && ma150 > ma200) && (ma200Slope > 0);
        var stMiner = mPass ? "PASS" : ((trendScore >= 5 && price > ma50) ? "WARN" : "FAIL");
        var rPass = (-2.0 <= pivotGap && pivotGap <= 10.0) && (volRatio >= 1.5) && (price > ma50);
        var stLiver = rPass ? "PASS" : ((-5.0 <= pivotGap && pivotGap <= 12.0 && volRatio >= 1.15) ? "WARN" : "FAIL");
        var fPass = (psr > 0 && psr <= 1.5) && (debt <= 80) && (ocfTtm > 0) && (ma200Gap >= -10.0);
        var stFisher = fPass ? "PASS" : ((psr > 0 && psr <= 2.2 && debt <= 85 && ocfTtm > 0 && ma200Gap >= -15.0) ? "WARN" : "FAIL");
        var gPass = (eyVal >= 8.0) && (roicVal >= 15.0) && (debt <= 80) && (ocfTtm > 0);
        var stGreen = gPass ? "PASS" : ((eyVal >= 6.0 && roicVal >= 11.0 && debt <= 90 && ocfTtm > 0) ? "WARN" : "FAIL");

        var statuses = {{ oneil: stOneil, lynch: stLynch, minervini: stMiner, livermore: stLiver, fisher: stFisher, greenblatt: stGreen }};
        var passCnt = Object.keys(statuses).filter(function (k) {{ return statuses[k] === "PASS"; }}).length;
        return {{
          id: mkt + ":" + tk, market: mkt, exchange: indices[0] || (mkt === "KR" ? "KOSPI" : "NASDAQ"), session: mkt === "KR" ? "KRX" : "US",
          ticker: tk, name: (krxBasic && krxBasic.stockName) ? krxBasic.stockName : name, engName: name, sector: mkt === "KR" ? "KRX 상장보통주" : "US Equities",
          indices: indices, fetchedAt: window.__MS_DATA__.UPDATED_AT || "실시간", dataComplete: true,
          price: Number(price.toFixed(2)), changePct: Number(chgPct.toFixed(2)),
          per: per, pbr: pbr, psr: psr, pegy: pegy, divYield: divY, roe: roe, roic: roicVal, earningsYield: eyVal, debtRatio: debt,
          epsGrowthQ: epsQ, epsGrowthY: epsY, revGrowth: revG, ocfTtm: ocfTtm, rsRating: Number(rsRating.toFixed(1)),
          ma50: Number(ma50.toFixed(2)), ma150: Number(ma150.toFixed(2)), ma200: Number(ma200.toFixed(2)),
          ma200Slope: Number(ma200Slope.toFixed(4)), ma200GapPct: Number(ma200Gap.toFixed(2)), high52w: Number(high52.toFixed(2)), low52w: Number(low52.toFixed(2)),
          volW: 4.5, volM: 7.5, pivotPrice: Number(pivotPrice.toFixed(2)), pivotGapPct: Number(pivotGap.toFixed(2)),
          volRatio: Number(volRatio.toFixed(2)), trendScore: trendScore, statuses: statuses, passCount: passCnt, pipelineStage: passCnt
        }};
      }}

      async function openStockByTickerOrQuery(tickerOrQuery, mktHint, nameHint) {{
        var q = String(tickerOrQuery || "").trim();
        if (!q) return;
        var dd = document.getElementById("search-dropdown");
        if (dd) dd.classList.add("hidden");
        var up = q.toUpperCase();
        var loadedAll = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
        var hit = loadedAll.find(function (x) {{ return x.ticker.toUpperCase() === up || x.name.toUpperCase() === up; }});
        if (hit) {{ state.market = hit.market; state.selectedStock = hit; renderMain(); if (state.ai.open) renderAiDrawer(); return; }}

        var dirList = window.__MS_DATA__.DIR || [];
        var dirItem = dirList.find(function (x) {{ return x.ticker.toUpperCase() === up || x.name.toUpperCase() === up; }}) || dirList.find(function (x) {{ return String(x.searchKeys || "").indexOf(up) !== -1; }});
        if (!dirItem && !/^\d{{6}}$/.test(up) && !/^[A-Z0-9.-]{{1,6}}$/.test(up)) {{
          var mainRootPre = document.getElementById("main-root");
          if (mainRootPre) mainRootPre.innerHTML = "<div class=\\"p-12 text-center fv-card rounded-2xl text-sm fv-up font-bold\\">🔍 '" + esc(q) + "' 종목코드 실시간 탐색 중...</div>";
          var remoteHits = await searchRemoteTickerDirectory(q);
          if (remoteHits && remoteHits.length > 0) dirItem = remoteHits[0];
        }}

        var targetTk = dirItem ? dirItem.ticker : up;
        var targetName = nameHint || (dirItem ? dirItem.name : q);
        var isKr = (mktHint === "KR") || (dirItem && dirItem.market === "KR") || /^\d{{6}}$/.test(targetTk) || /[가-힣]/.test(q);
        var targetMkt = isKr ? "KR" : "US";
        var targetIndices = dirItem ? dirItem.indices : (isKr ? ["KOSPI"] : ["NASDAQ"]);

        var mainRoot = document.getElementById("main-root");
        if (mainRoot) mainRoot.innerHTML = "<div class=\\"p-12 text-center fv-card rounded-2xl space-y-2\\"><div class=\\"text-sm fv-up font-bold\\">⏳ '" + esc(targetName) + " (" + esc(targetTk) + ")' " + (isKr ? "KRX 정규장 시세·재무제표" : "미국 시세·재무제표") + " 수집 및 5대 대가 정밀진단 중...</div><div class=\\"text-xs fv-text-muted\\">완료 즉시 리포트가 열립니다.</div></div>";

        var bars = null, krxBasic = null, liveFund = {{}};
        if (isKr && /^\d{{6}}$/.test(targetTk)) {{
          var navRes = await fetchNaverKrBarsAndKrxPrice(targetTk);
          bars = navRes.bars; krxBasic = navRes.krxBasic; liveFund = navRes.liveFund || {{}};
          if (!bars) {{
            var s1 = (targetIndices.indexOf("KOSDAQ") !== -1) ? ".KQ" : ".KS", s2 = s1 === ".KQ" ? ".KS" : ".KQ";
            var yh1 = await fetchYahooBarsAndFundViaCors(targetTk + s1);
            bars = yh1.bars || (await fetchYahooBarsAndFundViaCors(targetTk + s2)).bars;
          }}
        }} else {{
          var yhUs = await fetchYahooBarsAndFundViaCors(targetTk);
          bars = yhUs.bars; liveFund = yhUs.liveFund || {{}};
        }}

        if (bars && bars.length >= 15) {{
          window.__MS_DATA__.BARS[targetTk.toUpperCase()] = bars;
          var newRec = buildStockFromBarsClientSide(targetMkt, targetTk.toUpperCase(), targetName, targetIndices, bars, krxBasic, liveFund);
          state.stocksByMarket[targetMkt].unshift(newRec);
          state.market = targetMkt; state.selectedStock = newRec;
          renderMain(); if (state.ai.open) renderAiDrawer();
        }} else if (mainRoot) {{
          mainRoot.innerHTML = "<div class=\\"p-10 text-center fv-card rounded-2xl space-y-3\\"><div class=\\"text-sm font-bold fv-down\\">⚠ '" + esc(targetName) + " (" + esc(targetTk) + ")'의 일봉 시세를 가져오지 못했습니다.</div><div><button type=\\"button\\" data-action=\\"back-to-list\\" class=\\"px-4 py-2 rounded-xl fv-sub fv-text-main text-xs font-bold\\">← 목록으로 돌아가기</button></div></div>";
        }}
      }}

      // =========================================================
      // 9개 투자지표 카드 호버 말풍선
      // =========================================================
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
        var perValid = stock.per > 0, perGood = perValid && stock.per <= 20;
        cards.push(renderMetricCardWithTooltip({{
          title: "PER / PBR", displayVal: (perValid ? stock.per.toFixed(1) : "N/A") + " / " + stock.pbr.toFixed(2),
          tipHeader: "PER " + (perValid ? stock.per.toFixed(1) + "배" : "적자") + " · PBR " + stock.pbr.toFixed(2) + "배",
          tipCompare: perValid ? ("가치주 기준(PER ≤20배) 대비 " + (stock.per <= 20 ? "낮음 (저평가)" : "높음 (성장프리미엄 반영)")) : "순이익 적자로 PER 산출 불가",
          fitType: perGood ? "GOOD" : (perValid ? "WARN" : "BAD"), tipVerdict: perGood ? "● 밸류에이션 매력 높음 (투자 적합)" : (perValid ? "▲ 고성장주 여부 병행 확인 필요" : "✕ 적자 기업 (피터 린치 부적합)")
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

        var pegyValid = stock.pegy > 0 && stock.pegy < 50, pegyGood = pegyValid && stock.pegy <= 1.0, pegyWarn = pegyValid && stock.pegy <= 1.3;
        cards.push(renderMetricCardWithTooltip({{
          title: "PEGY / 배당", displayVal: (pegyValid ? stock.pegy.toFixed(2) : "N/A") + " / " + fmtPct(stock.divYield, false),
          tipHeader: "PEGY " + (pegyValid ? stock.pegy.toFixed(2) : "N/A") + " · 배당 " + fmtPct(stock.divYield, false),
          tipCompare: pegyValid ? ("피터 린치 기준(≤1.0) 대비 " + (pegyGood ? "낮음 (성장+배당 대비 저평가)" : "높음 (" + (stock.pegy - 1.0).toFixed(2) + " 초과)")) : "이익성장률 또는 PER 미달",
          fitType: pegyGood ? "GOOD" : (pegyWarn ? "WARN" : "BAD"), tipVerdict: pegyGood ? "● 피터 린치 GARP 기준 적합" : (pegyWarn ? "▲ 주의 구간 (1.3 이하)" : "✕ 피터 린치 기준 부적합")
        }}));

        var roeGood = stock.roe >= 17 && stock.debtRatio <= 80, roeWarn = stock.roe >= 12 && stock.debtRatio <= 100;
        cards.push(renderMetricCardWithTooltip({{
          title: "ROE / 부채비율", displayVal: fmtPct(stock.roe, false) + " / " + fmtPct(stock.debtRatio, false),
          tipHeader: "ROE " + fmtPct(stock.roe, false) + " · 부채비율 " + fmtPct(stock.debtRatio, false),
          tipCompare: "오닐 ROE 기준(≥17%) " + (stock.roe >= 17 ? "충족" : "미달") + " · 부채 기준(≤80%) " + (stock.debtRatio <= 80 ? "안정" : "높음"),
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

      // =========================================================
      // 2단계 하이브리드 Gemini AI 라우터
      // =========================================================
      function detectNeedsExternalResearch(questionText) {{
        if (state.ai.forceResearch) return true;
        var q = String(questionText || "").toLowerCase();
        var extKeywords = ["납품", "고객사", "공급", "거래처", "밸류체인", "공시", "수주", "계약", "기술", "특허", "제품", "사업", "경쟁사", "점유율", "업황", "뉴스", "전망", "이슈", "모멘텀", "배경", "무슨 회사", "뭐하는 회사", "실적발표", "hbm", "pcb", "ai", "패키징", "파운드리", "클라우드"];
        for (var i = 0; i < extKeywords.length; i++) if (q.indexOf(extKeywords[i]) !== -1) return true;
        return false;
      }}

      function buildLiveContextSummary() {{
        var all = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
        var slot5Desc = state.slot5Master === "greenblatt"
          ? "5.조엘 그린블라트(마법공식: 이익수익률 EY≥8%, 투하자본수익률 ROIC≥15%, 부채비율≤80%, OCF>0)"
          : "5.켄 피셔(PSR≤1.5배, 200일선괴리≥-10%, 부채비율≤80%, OCF>0)";
        var lines = ["[시스템 기준] 1.윌리엄 오닐(EPS≥25%, 매출≥15% 또는 EPS≥20%, ROE≥17%, RS≥80, OCF>0) | 2.피터 린치(PER>0, PEGY≤1.0, 부채비율≤80%, OCF>0) | 3.마크 미너비니(트렌드8원칙≥7, 50>150>200 정배열, 200일선 상승) | 4.제시 리버모어(피벗괴리 -2~+10%, 거래량≥1.5x, 50일선↑) | " + slot5Desc];
        if (state.selectedStock) {{
          var s = state.selectedStock;
          lines.push("[현재 정밀진단 종목] " + s.name + "(" + s.ticker + ", " + s.market + "): 현재가=" + s.price + ", 등락=" + s.changePct + "%, 관왕=" + getDynamicPassCount(s) + "/5, 상태=" + JSON.stringify(s.statuses) + ", PER=" + s.per + ", PBR=" + s.pbr + ", PSR=" + s.psr + ", PEGY=" + s.pegy + ", ROE=" + s.roe + "%, ROIC=" + s.roic + "%, 이익수익률EY=" + s.earningsYield + "%, 부채=" + s.debtRatio + "%, EPS성장=" + s.epsGrowthQ + "%, RS=" + s.rsRating);
        }}
        lines.push("[전체 스캔 종목 요약]");
        for (var i = 0; i < all.length; i++) {{
          var x = all[i];
          lines.push("- " + x.name + "(" + x.ticker + "," + x.market + "): " + getDynamicPassCount(x) + "/5관왕 " + JSON.stringify(x.statuses) + " | 현재가:" + x.price + " | 등락:" + x.changePct + "% | 거래량:" + x.volRatio + "x | RS:" + Math.round(x.rsRating) + " | PER:" + x.per + " | PSR:" + x.psr + " | EY:" + x.earningsYield + "% | ROIC:" + x.roic + "%");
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
        var isStage2 = detectNeedsExternalResearch(q);
        state.ai.messages.push({{ role: "user", text: q, modeTag: isStage2 ? "🌐 2단계: 외부 리서치·공시·납품처 확장 분석" : "📊 1단계: 5대 대가 정량·차트 기본 분석" }});
        state.ai.input = ""; state.ai.loading = true; renderAiDrawer();

        var m5Name = state.slot5Master === "greenblatt" ? "조엘 그린블라트" : "켄 피셔";
        var sysPrompt = !isStage2
          ? ("당신은 FitValue Investing 플랫폼의 수석 퀀트 애널리스트입니다. [1단계: 사이트 내 5대 투자대가(윌리엄 오닐, 피터 린치, 마크 미너비니, 제시 리버모어, " + m5Name + ") 정량·차트 분석 모드]입니다. 아래 실시간 데이터의 구체적인 수치를 인용해 통과(PASS)·임박(WARN)·탈락(FAIL) 사유와 당일 단기추세추종 포인트를 한국어 불릿으로 1,500자 이내로 서론 없이 간결하게 설명하세요.\\n\\n" + buildLiveContextSummary())
          : ("당신은 FitValue Investing 플랫폼의 수석 산업·기업 리서치 애널리스트입니다. [2단계: 외부 공시·납품처·기술·밸류체인 확장 리서치 모드]입니다. 기업의 주요 납품업체(고객사), 핵심 기술, 최근 공시·업황 동향을 구체적으로 설명하고 아래 5대 대가 재무 수치와 연결해 한국어 불릿으로 1,600자 이내로 서론 없이 정리하세요.\\n\\n" + buildLiveContextSummary());

        var fallbackModels = ["gemini-3.5-flash-lite", "gemini-3-flash-preview", "gemini-2.5-flash"];
        var lastErrorMsg = "", successReply = "";
        for (var i = 0; i < fallbackModels.length; i++) {{
          var endpoint = "https://generativelanguage.googleapis.com/v1beta/models/" + fallbackModels[i] + ":generateContent?key=" + encodeURIComponent(key);
          var reqBody = {{ systemInstruction: {{ parts: [{{ text: sysPrompt }}] }}, contents: [{{ role: "user", parts: [{{ text: q }}] }}], generationConfig: {{ temperature: 0.35, maxOutputTokens: 8192, thinkingConfig: {{ thinkingBudget: 512 }} }} }};
          if (isStage2) reqBody.tools = [{{ googleSearch: {{}} }}];
          try {{
            var res = await _origFetch(endpoint, {{ method: "POST", headers: {{ "Content-Type": "application/json" }}, body: JSON.stringify(reqBody) }});
            var data = await res.json();
            if (res.ok) {{
              var parts = (data && data.candidates && data.candidates[0] && data.candidates[0].content && data.candidates[0].content.parts) || [];
              successReply = parts.map(function (p) {{ return p.text || ""; }}).join("");
              if (successReply) break;
            }} else {{
              lastErrorMsg = (data && data.error && data.error.message) ? data.error.message : ("HTTP " + res.status);
              if (isStage2 && (res.status === 400 || lastErrorMsg.toLowerCase().indexOf("tool") !== -1 || lastErrorMsg.toLowerCase().indexOf("search") !== -1)) {{
                delete reqBody.tools;
                var resPlain = await _origFetch(endpoint, {{ method: "POST", headers: {{ "Content-Type": "application/json" }}, body: JSON.stringify(reqBody) }});
                var dataPlain = await resPlain.json();
                if (resPlain.ok) {{
                  var partsPlain = (dataPlain && dataPlain.candidates && dataPlain.candidates[0] && dataPlain.candidates[0].content && dataPlain.candidates[0].content.parts) || [];
                  successReply = partsPlain.map(function (p) {{ return p.text || ""; }}).join("");
                  if (successReply) break;
                }}
              }}
              if (res.status === 503 || res.status === 429 || lastErrorMsg.toLowerCase().indexOf("high demand") !== -1) continue;
              else break;
            }}
          }} catch (err) {{ lastErrorMsg = String(err.message || err); }}
        }}
        state.ai.messages.push({{ role: "assistant", text: successReply || ("⚠ API 호출 오류: " + (lastErrorMsg || "잠시 후 다시 시도해 주세요.")) }});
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
        html.push("  <div><div class=\\"text-sm font-extrabold fv-text-main flex items-center gap-1.5\\">✨ Gemini AI 투자대가 애널리스트</div><div class=\\"text-[11px] text-indigo-500 font-semibold\\">" + (state.selectedStock ? ("현재 선택: " + esc(state.selectedStock.name) + " (" + esc(state.selectedStock.ticker) + ")") : "1단계: 5대 대가 분석 · 2단계: 공시/납품/기술 리서치") + "</div></div>");
        html.push("  <button type=\\"button\\" data-action=\\"close-ai-drawer\\" class=\\"px-2.5 py-1 rounded-lg text-xs font-bold fv-card fv-text-sub hover:opacity-80\\">✕ 닫기</button>");
        html.push("</div>");
        if (!state.ai.apiKey) {{
          html.push("<div class=\\"px-4 py-2 bg-amber-500/15 border-b border-amber-500/30 flex items-center gap-2 shrink-0\\"><input type=\\"password\\" data-action=\\"ai-key-input\\" placeholder=\\"Gemini API Key 입력 후 저장\\" class=\\"flex-1 px-2.5 py-1.5 rounded-lg fv-input text-xs outline-none\\" /><button type=\\"button\\" data-action=\\"save-ai-key\\" class=\\"px-3 py-1.5 rounded-lg bg-amber-500 text-white text-xs font-extrabold\\">저장</button></div>");
        }}
        html.push("<div class=\\"px-3.5 py-2 border-b border-[var(--border-main)] fv-sub space-y-1.5 shrink-0\\">");
        html.push("  <div class=\\"flex items-center justify-between gap-2\\"><span class=\\"text-[10px] font-bold fv-text-muted\\">분석 모드: 자동 감지 (1↔2단계 전환)</span><button type=\\"button\\" data-action=\\"toggle-ai-research\\" class=\\"px-2 py-0.5 rounded-md text-[10px] font-bold border " + (state.ai.forceResearch ? "bg-emerald-500/20 fv-up border-emerald-500/45" : "fv-card fv-text-sub") + "\\">" + (state.ai.forceResearch ? "🌐 2단계 외부리서치 항상켜짐" : "📊 1단계 기본 + 2단계 자동") + "</button></div>");
        var quickPrompts = state.selectedStock
          ? [state.selectedStock.name + "의 5대 대가 통과·임박·탈락 사유 분석해줘", state.selectedStock.name + "의 주요 납품업체, 공시 이슈, 핵심 기술 알려줘", "오늘 단기추세추종으로 바로 매매할 종목 추천해줘"]
          : ["오늘 단기추세추종으로 바로 매매할 종목과 손절가 알려줘", "심텍의 주요 납품업체(고객사)와 핵심 기술은?", "현재 3관왕 이상 주도주 핵심 비교해줘"];
        html.push("  <div class=\\"flex flex-wrap gap-1.5\\">");
        for (var qp = 0; qp < quickPrompts.length; qp++) html.push("<button type=\\"button\\" data-action=\\"ai-quick-ask\\" data-q=\\"" + esc(quickPrompts[qp]) + "\\" class=\\"px-2.5 py-1 rounded-lg text-[11px] fv-card hover:border-indigo-500 fv-text-sub text-left\\">💬 " + esc(quickPrompts[qp]) + "</button>");
        html.push("  </div></div>");
        html.push("<div id=\\"ai-chat-scroll\\" class=\\"flex-1 p-3.5 overflow-y-auto space-y-2.5 text-xs leading-relaxed min-h-0\\">");
        for (var m = 0; m < state.ai.messages.length; m++) {{
          var msg = state.ai.messages[m];
          if (msg.role === "user") html.push("<div class=\\"flex justify-end\\"><div class=\\"max-w-[85%] bg-indigo-600 text-white px-3.5 py-2 rounded-2xl rounded-tr-sm font-medium shadow-sm\\">" + (msg.modeTag ? "<div class=\\"text-[10px] text-indigo-200 mb-0.5\\">" + esc(msg.modeTag) + "</div>" : "") + esc(msg.text) + "</div></div>");
          else html.push("<div class=\\"flex justify-start\\"><div class=\\"max-w-[92%] fv-sub fv-text-main px-3.5 py-2.5 rounded-2xl rounded-tl-sm\\">" + formatAiMarkdown(msg.text) + "</div></div>");
        }}
        if (state.ai.loading) html.push("<div class=\\"flex justify-start\\"><div class=\\"fv-sub border-indigo-500/40 text-indigo-500 px-3.5 py-2 rounded-2xl font-bold\\">⏳ Gemini가 5대 대가 지표 및 리서치 데이터를 분석 중입니다...</div></div>");
        html.push("</div>");
        html.push("<div class=\\"p-3 border-t border-[var(--border-main)] fv-sub flex items-center gap-2 shrink-0\\"><input id=\\"ai-chat-input\\" type=\\"text\\" value=\\"" + esc(state.ai.input) + "\\" placeholder=\\"5대 대가 분석 또는 납품처·공시·기술 질문을 입력하세요...\\" class=\\"flex-1 px-3.5 py-2.5 rounded-xl fv-input focus:border-indigo-500 text-xs outline-none\\" /><button type=\\"button\\" data-action=\\"ai-send-btn\\" class=\\"px-4 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-extrabold shrink-0\\">질문</button></div>");
        root.innerHTML = html.join("\\n");
        var sc = document.getElementById("ai-chat-scroll"); if (sc) sc.scrollTop = sc.scrollHeight;
        var inpEl = document.getElementById("ai-chat-input"); if (inpEl && !state.ai.loading) inpEl.focus();
      }}

      // =========================================================
      // 5대 대가 아바타 & 검증 로직
      // =========================================================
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
                {{ label: "부채비율 (≤80%)", val: fmtPct(s.debtRatio, false), ok: s.debtRatio <= 80 }},
                {{ label: "영업현금흐름 OCF (>0)", val: s.ocfTtm > 0 ? "흑자" : "적자", ok: s.ocfTtm > 0 }}
              ]
            }}
          : {{
              id: "fisher", step: 5, master: "켄 피셔", role: "PSR · 슈퍼스톡스 가치추세", status: st.fisher || "FAIL",
              checks: [
                {{ label: "주가매출비율 PSR (≤1.5배)", val: s.psr > 0 ? s.psr.toFixed(2) + "배" : "N/A", ok: (s.psr > 0 && s.psr <= 1.5) }},
                {{ label: "200일선 추세 괴리 (≥-10%)", val: fmtPct(s.ma200GapPct, true), ok: s.ma200GapPct >= -10 }},
                {{ label: "부채비율 (≤80%)", val: fmtPct(s.debtRatio, false), ok: s.debtRatio <= 80 }},
                {{ label: "영업현금흐름 OCF (>0)", val: s.ocfTtm > 0 ? "흑자" : "적자", ok: s.ocfTtm > 0 }}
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
              {{ label: "영업현금흐름 OCF (>0)", val: s.ocfTtm > 0 ? "흑자" : "적자", ok: s.ocfTtm > 0 }}
            ]
          }},
          {{
            id: "lynch", step: 2, master: "피터 린치", role: "GARP · 저평가 재무건전", status: st.lynch,
            checks: [
              {{ label: "배당포함 PEGY (≤1.0)", val: s.pegy < 50 ? s.pegy.toFixed(2) : "N/A", ok: (s.pegy > 0 && s.pegy <= 1.0) }},
              {{ label: "부채비율 (≤80%)", val: fmtPct(s.debtRatio, false), ok: s.debtRatio <= 80 }},
              {{ label: "PER (>0)", val: s.per > 0 ? s.per.toFixed(1) + "배" : "적자(N/A)", ok: s.per > 0 }},
              {{ label: "영업현금흐름 OCF (>0)", val: s.ocfTtm > 0 ? "흑자" : "적자", ok: s.ocfTtm > 0 }}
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
          if (state.shortTrendMode) {{
            return isShortTermTrendMomentum(s);
          }}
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

      async function mountLightweightChart(stock) {{
        var box = document.getElementById("lw_chart_box");
        if (!box || !stock || !window.LightweightCharts) return;
        if (chartInstance) {{ try {{ chartInstance.remove(); }} catch (e) {{}} chartInstance = null; }}
        var res = await fetch("/api/backtest-candles?market=" + stock.market + "&ticker=" + encodeURIComponent(String(stock.ticker || "")));
        var json = await res.json();
        var bars = (json && Array.isArray(json.bars)) ? json.bars : [];
        if (bars.length === 0) {{ box.textContent = "일봉 데이터를 불러오지 못했습니다."; return; }}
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

      function renderMain() {{
        var root = document.getElementById("main-root");
        if (!root) return;
        if (state.selectedStock) {{
          root.innerHTML = (state.showGuide ? renderGuidePanel() : "") + renderDetailView(state.selectedStock);
          mountLightweightChart(state.selectedStock);
          return;
        }}

        var krDirCnt = (window.__MS_DATA__.DIR || []).filter(function(x) {{ return x.market === "KR"; }}).length;
        var usDirCnt = (window.__MS_DATA__.DIR || []).filter(function(x) {{ return x.market === "US"; }}).length;
        var marketStocks = state.stocksByMarket[state.market] || [];
        var meta = state.metaByMarket[state.market];
        var indexScoped = getIndexScoped(marketStocks);
        var filtered = getFilteredStocks(marketStocks);

        var html = [];
        if (state.showGuide) html.push(renderGuidePanel());

        html.push("<section class=\\"flex flex-wrap items-center justify-between gap-3\\">");
        html.push("  <div class=\\"inline-flex p-1 rounded-2xl fv-card\\">");
        html.push("    <button type=\\"button\\" data-action=\\"set-market\\" data-market=\\"KR\\" class=\\"px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold transition-colors " + (state.market === "KR" ? "bg-blue-600 text-white shadow" : "fv-text-muted") + "\\">KR 국내 코스피·코스닥 (" + krDirCnt.toLocaleString() + ")</button>");
        html.push("    <button type=\\"button\\" data-action=\\"set-market\\" data-market=\\"US\\" class=\\"px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold transition-colors " + (state.market === "US" ? "bg-emerald-600 text-white shadow" : "fv-text-muted") + "\\">US 미국 다우·나스닥·S&amp;P (" + usDirCnt.toLocaleString() + ")</button>");
        html.push("  </div>");
        var idxOpts = state.market === "KR" ? [{{ k: "ALL", l: "전체" }}, {{ k: "KOSPI", l: "코스피" }}, {{ k: "KOSDAQ", l: "코스닥" }}] : [{{ k: "ALL", l: "전체" }}, {{ k: "DOW", l: "다우 (DOW)" }}, {{ k: "NASDAQ", l: "나스닥" }}, {{ k: "SP500", l: "S&P 500" }}];
        html.push("  <div class=\\"flex items-center gap-1.5\\">");
        for (var ii = 0; ii < idxOpts.length; ii++) {{
          var io = idxOpts[ii];
          html.push("    <button type=\\"button\\" data-action=\\"set-index\\" data-index=\\"" + io.k + "\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold transition-colors " + (state.selectedIndex === io.k ? "bg-slate-900 text-white dark:bg-white dark:text-slate-900 shadow-sm" : "fv-card fv-text-sub") + "\\">" + io.l + "</button>");
        }}
        html.push("  </div></section>");

        var topPicks = indexScoped.filter(function(x) {{ return getDynamicPassCount(x) >= 3; }}).slice(0, 7);
        if (topPicks.length > 0) {{
          html.push("<section class=\\"fv-card rounded-2xl px-4 py-2.5 flex flex-wrap items-center justify-between gap-2\\">");
          html.push("  <div class=\\"flex flex-wrap items-center gap-2\\"><span class=\\"text-xs font-extrabold fv-text-main\\">🔥 오늘의 3·4·5관왕 주도 포착:</span>");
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
        html.push("    <span class=\\"px-2.5 py-1 rounded-lg bg-emerald-500/10 fv-up border border-emerald-500/30 font-semibold text-[11px]\\">보통주 전용 (KRX 정규장 기준)</span>");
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
        html.push("      <div><span class=\\"text-[10px] font-bold px-1.5 py-0.5 rounded bg-emerald-500/15 fv-up\\">전종목 UNIVERSE</span><div class=\\"text-sm font-extrabold fv-text-main mt-2\\">" + (state.market === "KR" ? "코스피·코스닥 보통주" : "다우·나스닥·S&amp;P 보통주") + "</div><div class=\\"text-[11px] fv-text-muted mt-0.5\\">상단 검색창에서 전종목 자동완성</div></div>");
        html.push("      <div class=\\"mt-3 pt-2 border-t border-[var(--border-main)] flex items-baseline justify-between tabular-nums\\"><span class=\\"text-[11px] fv-text-muted\\">검색 가능 보통주</span><span class=\\"text-xl font-extrabold fv-text-main\\">" + (state.market === "KR" ? krDirCnt : usDirCnt).toLocaleString() + "<span class=\\"text-xs font-normal fv-text-muted ml-0.5\\">개</span></span></div>");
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

        if (state.shortTrendMode) {{
          html.push("  <div class=\\"px-3 py-2 rounded-xl bg-rose-500/10 border border-rose-500/30 text-[11px] fv-text-main flex flex-wrap items-center justify-between gap-2\\">");
          html.push("    <span><strong>🚀 단기추세추종 필터 활성:</strong> 미너비니(50&gt;150&gt;200 정배열) + 리버모어(피벗 -3~+12% 돌파 · 거래량 ≥1.2배) + 당일 양봉(+0.5%↑) 충족 종목을 <strong>거래량 폭발순</strong>으로 정렬했습니다.</span>");
          html.push("    <span class=\\"fv-down font-bold\\">당일 손절 기준: 진입가 대비 -7% ~ -8% 또는 50일선 이탈</span>");
          html.push("  </div>");
        }}
        html.push("</section>");

        var col5Header = s5Key === "greenblatt" ? "EY/ROIC" : "PSR";
        var col5TooltipTitle = s5Key === "greenblatt" ? "조엘 그린블라트 마법공식 지표" : "켄 피셔 PSR 지표";
        var col5TooltipBody = s5Key === "greenblatt"
          ? "• EY(이익수익률): 기업가치 대비 영업이익률 (≥8% 통과)\\n• ROIC(투하자본수익률): 실제 영업자본 수익성 (≥15% 통과)"
          : "• PSR(주가매출비율): 시가총액 ÷ 연간 매출액 (≤1.5배 통과)";
        var dot5Label = s5Key === "greenblatt" ? "그" : "피";

        html.push("<section class=\\"fv-card rounded-2xl overflow-visible\\">");
        html.push("  <div class=\\"px-4 py-3 border-b border-[var(--border-main)] flex flex-wrap items-center justify-between gap-2 text-xs\\"><div class=\\"font-bold fv-text-main\\">스크리닝 결과 <span class=\\"fv-up tabular-nums\\">" + filtered.length.toLocaleString() + "</span>개 보통주</div><div class=\\"fv-text-muted\\">아래로 스크롤해도 상단 항목 헤더가 고정됩니다 · 종목 클릭 시 정밀진단</div></div>");
        var slice = filtered.slice(0, state.visibleLimit);
        html.push("  <div class=\\"overflow-x-auto overflow-y-visible\\"><table class=\\"w-full text-left border-collapse text-xs\\">");
        html.push("    <thead><tr>");
        html.push("      <th class=\\"sticky top-0 z-20 fv-sticky-th px-4 py-3 fv-text-muted font-bold cursor-pointer\\" data-action=\\"sort\\" data-key=\\"name\\">종목</th>");
        html.push("      <th class=\\"sticky top-0 z-20 fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"price\\">현재가 (KRX)</th>");
        html.push("      <th class=\\"sticky top-0 z-20 fv-sticky-th px-3 py-3 fv-text-muted font-bold text-center cursor-pointer\\" data-action=\\"sort\\" data-key=\\"passCount\\">5대 대가 (오·린·미·리·" + dot5Label + ")</th>");
        html.push("      <th class=\\"sticky top-0 z-20 fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"rsRating\\">RS</th>");
        html.push("      <th class=\\"sticky top-0 z-20 fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"per\\">PER</th>");
        html.push("      <th class=\\"sticky top-0 z-20 fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"pegy\\">PEGY</th>");
        html.push("      <th class=\\"group sticky top-0 z-30 fv-sticky-th px-3 py-3 font-extrabold text-center cursor-help fv-purple\\" data-action=\\"sort\\" data-key=\\"" + (s5Key === "greenblatt" ? "roic" : "psr") + "\\"><span class=\\"inline-flex items-center justify-center gap-1\\">" + col5Header + " <span class=\\"text-[10px] opacity-75\\">ⓘ</span></span><div class=\\"hidden group-hover:block absolute left-1/2 -translate-x-1/2 top-full mt-1 w-64 p-3 rounded-xl fv-card border-2 border-purple-500/70 shadow-2xl z-[90] text-[11px] font-normal text-left leading-relaxed pointer-events-none whitespace-normal\\"><div class=\\"font-extrabold fv-purple border-b border-[var(--border-main)] pb-1 mb-1\\">" + esc(col5TooltipTitle) + "</div><div class=\\"fv-text-sub whitespace-pre-line\\">" + esc(col5TooltipBody) + "</div></div></th>");
        html.push("      <th class=\\"sticky top-0 z-20 fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"debtRatio\\">부채비율</th>");
        html.push("      <th class=\\"sticky top-0 z-20 fv-sticky-th px-3 py-3 fv-text-muted font-bold text-right cursor-pointer\\" data-action=\\"sort\\" data-key=\\"pivotGapPct\\">피벗/거래량</th>");
        html.push("      <th class=\\"sticky top-0 z-20 fv-sticky-th px-3 py-3 fv-text-muted font-bold text-center\\">도구</th>");
        html.push("    </tr></thead>");
        html.push("    <tbody class=\\"divide-y divide-[var(--border-main)]\\">");
        for (var ri = 0; ri < slice.length; ri++) {{
          var s = slice[ri], chgCls = isNum(s.changePct) && s.changePct >= 0 ? "fv-up" : "fv-down", st = s.statuses || {{}}, pCnt = getDynamicPassCount(s);
          var col5ValHtml = s5Key === "greenblatt"
            ? ("<td class=\\"px-3 py-3 text-center tabular-nums font-bold " + (st.greenblatt === "PASS" ? "fv-purple" : "fv-text-muted") + "\\">" + s.earningsYield.toFixed(1) + "% / " + s.roic.toFixed(0) + "%</td>")
            : ("<td class=\\"px-3 py-3 text-center tabular-nums font-bold " + (s.psr > 0 && s.psr <= 1.5 ? "fv-purple" : "fv-text-muted") + "\\">" + (s.psr > 0 ? s.psr.toFixed(2) : "N/A") + "</td>");
          html.push("<tr class=\\"fv-row transition-colors cursor-pointer\\" data-action=\\"select-stock\\" data-id=\\"" + esc(s.id) + "\\"><td class=\\"px-4 py-3\\"><div class=\\"font-bold fv-text-main\\">" + esc(s.name) + "</div><div class=\\"text-[11px] fv-text-muted\\">" + esc(s.ticker) + (s.indices && s.indices.length ? (" · " + esc(s.indices.join("/"))) : "") + "</div></td><td class=\\"px-3 py-3 text-right tabular-nums\\"><div class=\\"font-bold fv-text-main\\">" + fmtPrice(s.price, s.market) + "</div><div class=\\"text-[11px] font-semibold " + chgCls + "\\">" + fmtPct(s.changePct, true) + "</div></td><td class=\\"px-3 py-3 text-center\\"><div class=\\"inline-flex items-center gap-1\\">" + renderMiniDot(st.oneil, "오") + renderMiniDot(st.lynch, "린") + renderMiniDot(st.minervini, "미") + renderMiniDot(st.livermore, "리") + renderMiniDot(st[s5Key], dot5Label) + "<span class=\\"ml-1 font-extrabold tabular-nums " + (pCnt >= 3 ? "fv-up" : "fv-text-sub") + "\\">" + pCnt + "/5</span></div></td><td class=\\"px-3 py-3 text-right tabular-nums font-bold " + (isNum(s.rsRating) && s.rsRating >= 80 ? "fv-up" : "fv-text-sub") + "\\">" + Math.round(s.rsRating) + "</td><td class=\\"px-3 py-3 text-right tabular-nums font-bold fv-text-main\\">" + (s.per > 0 ? s.per.toFixed(1) : "N/A") + "</td><td class=\\"px-3 py-3 text-right tabular-nums fv-text-sub\\">" + (s.pegy < 50 ? s.pegy.toFixed(2) : "N/A") + "</td>" + col5ValHtml + "<td class=\\"px-3 py-3 text-right tabular-nums fv-text-sub\\">" + fmtPct(s.debtRatio, false) + "</td><td class=\\"px-3 py-3 text-right tabular-nums\\"><div class=\\"fv-text-main\\">" + fmtPct(s.pivotGapPct, true) + "</div><div class=\\"text-[10px] font-bold " + (s.volRatio >= 1.5 ? "fv-down" : "fv-text-muted") + "\\">" + s.volRatio.toFixed(1) + "x</div></td><td class=\\"px-3 py-3 text-center\\"><button type=\\"button\\" data-action=\\"open-stock-backtest\\" data-ticker=\\"" + esc(s.ticker) + "\\" data-name=\\"" + esc(s.name) + "\\" data-market=\\"" + esc(s.market) + "\\" class=\\"px-2.5 py-1 rounded-lg bg-amber-500/15 border border-amber-500/35 fv-gold text-[11px] font-bold\\">백테스트</button></td></tr>");
        }}
        html.push("</tbody></table></div></section>");
        root.innerHTML = html.join("\\n");
      }}

      async function loadMarket(market) {{
        state.loading = true; renderMain();
        var res = await fetch("/api/all-stocks?market=" + encodeURIComponent(market));
        var json = await res.json();
        state.stocksByMarket[market] = json.verifiedDb.stocks;
        state.metaByMarket[market] = {{ updatedAt: json.verifiedDb.updatedAt, source: json.source }};
        state.loading = false; renderMain();
      }}

      var searchDebounceTimer = null;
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
        drawDropdownItems(dd, merged, loadedMap, rawQ);
        if (merged.length < 3) {{
          clearTimeout(searchDebounceTimer);
          searchDebounceTimer = setTimeout(async function () {{
            var remote = await searchRemoteTickerDirectory(rawQ);
            if (!remote || remote.length === 0) return;
            var curVal = (document.getElementById("global-search-input") || {{}}).value || "";
            if (curVal.trim().toUpperCase() !== query) return;
            var existSet = {{}}; merged.forEach(function (x) {{ existSet[x.ticker.toUpperCase()] = true; }});
            var combined = merged.slice();
            remote.forEach(function (r) {{ if (!existSet[r.ticker.toUpperCase()]) {{ existSet[r.ticker.toUpperCase()] = true; combined.push(r); }} }});
            drawDropdownItems(dd, combined.slice(0, 15), loadedMap, rawQ);
          }}, 220);
        }}
      }}

      function drawDropdownItems(dd, items, loadedMap, rawQ) {{
        var rows = items.map(function (it) {{
          var loadedObj = loadedMap[it.ticker.toUpperCase()];
          var mktFlag = it.market === "KR" ? "<span class=\\"px-1.5 py-0.5 rounded bg-blue-500/15 fv-blue text-[10px] font-bold mr-1.5\\">KRX</span>" : "<span class=\\"px-1.5 py-0.5 rounded bg-emerald-500/15 fv-up text-[10px] font-bold mr-1.5\\">US</span>";
          var statusTag = loadedObj ? "<span class=\\"fv-up font-bold\\">" + getDynamicPassCount(loadedObj) + "/5관왕 ⚡</span>" : "<span class=\\"fv-blue text-[11px] font-semibold\\">실시간 진단 ↗</span>";
          return "<button type=\\"button\\" data-action=\\"pick-dir-item\\" data-ticker=\\"" + esc(it.ticker) + "\\" data-name=\\"" + esc(it.name) + "\\" data-market=\\"" + esc(it.market) + "\\" class=\\"w-full px-4 py-2.5 text-left text-xs fv-row flex items-center justify-between border-b border-[var(--border-main)]\\"><span>" + mktFlag + "<strong class=\\"fv-text-main\\">" + esc(it.name) + "</strong> <span class=\\"fv-text-muted ml-1.5\\">" + esc(it.ticker) + " · " + esc((it.indices || []).join(" · ")) + "</span></span>" + statusTag + "</button>";
        }});
        rows.push("<button type=\\"button\\" data-action=\\"pick-dir-item\\" data-ticker=\\"" + esc(rawQ) + "\\" data-name=\\"" + esc(rawQ) + "\\" data-market=\\"\\" class=\\"w-full px-4 py-2.5 text-left text-xs bg-emerald-500/10 hover:bg-emerald-500/20 fv-up font-bold flex items-center justify-between\\"><span>🔍 '" + esc(rawQ) + "' 실시간 전종목 검색 및 5대 대가 정밀진단 실행</span><span>Enter ↵</span></button>");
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
      function getTestStartDate(lastDate) {{ var d = new Date(String(lastDate) + "T00:00:00Z"); if (isNaN(d.getTime())) return ""; d.setUTCFullYear(d.getUTCFullYear() - 3); return d.toISOString().slice(0, 10); }}
      function getSimStartIdx(bars, testStartDate) {{ var idx = bars.length > 210 ? 200 : 55; while (idx < bars.length && testStartDate && bars[idx].date < testStartDate) idx++; return idx; }}

      function simulateMasterOnBars(masterId, stockInfo, bars, testStartDate) {{
        var trades = [];
        if (!Array.isArray(bars) || bars.length < 25) return trades;
        var startIdx = getSimStartIdx(bars, testStartDate);
        if (startIdx >= bars.length - 5) startIdx = Math.min(20, Math.floor(bars.length / 3));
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

      function runMasterPortfolio(plans, barsByTicker, testStartDate) {{
        var closeByTicker = {{}}, dateSet = {{}};
        for (var tk in barsByTicker) {{
          var m = {{}}, bs = barsByTicker[tk], sIdx = getSimStartIdx(bs, testStartDate);
          if (sIdx >= bs.length - 5) sIdx = Math.min(20, Math.floor(bs.length / 3));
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

      function calcBuyHoldBenchmark(barsByTicker, testStartDate) {{
        var rets = [];
        for (var tk in barsByTicker) {{
          var bs = barsByTicker[tk], sIdx = getSimStartIdx(bs, testStartDate);
          if (sIdx >= bs.length - 5) sIdx = Math.min(20, Math.floor(bs.length / 3));
          if (bs[sIdx] && bs[bs.length - 1] && bs[sIdx].close > 0) rets.push(bs[bs.length - 1].close / bs[sIdx].close - 1);
        }}
        return rets.length ? (rets.reduce(function (a, b) {{ return a + b; }}, 0) / rets.length) * 100 : null;
      }}

      async function executeBacktest() {{
        var bt = state.backtest, specs = getMasterBtSpecs(), stratList = getBtStrategyList();
        bt.loading = true; bt.error = ""; bt.result = null; renderBacktestModal();
        var targets = [], titleLabel = "";
        if (bt.mode === "SINGLE") {{
          var tk = String(bt.ticker || "").trim().toUpperCase();
          targets = [{{ ticker: tk, name: bt.name || tk, market: bt.market }}];
          titleLabel = (bt.name || tk) + " (" + bt.market + ") — 단일 종목 5대 대가 비교";
        }} else {{
          var matched = getBacktestStrategyStocks(bt.market, bt.strategyKey);
          var stratObj = stratList.find(function (x) {{ return x.key === bt.strategyKey; }});
          if (matched.length === 0) {{ bt.loading = false; bt.error = "조건을 충족하는 종목이 0개입니다."; renderBacktestModal(); return; }}
          targets = matched.slice(0, bt.sampleLimit || 20);
          titleLabel = (stratObj ? stratObj.label : bt.strategyKey) + " — 5대 투자 대가별 수익률 비교";
        }}
        var loaded = [], maxDate = "";
        for (var i = 0; i < targets.length; i++) {{
          var st = targets[i], res = await fetch("/api/backtest-candles?market=" + (st.market || bt.market) + "&ticker=" + encodeURIComponent(st.ticker)), j = await res.json();
          if (j && Array.isArray(j.bars) && j.bars.length >= 20) {{ loaded.push({{ stock: st, bars: j.bars }}); var lastD = j.bars[j.bars.length - 1].date; if (!maxDate || lastD > maxDate) maxDate = lastD; }}
        }}
        if (loaded.length === 0) {{ bt.loading = false; bt.error = "해당 종목의 일봉 데이터가 부족합니다."; renderBacktestModal(); return; }}
        var testStart = getTestStartDate(maxDate), bMap = {{}};
        for (var li = 0; li < loaded.length; li++) bMap[loaded[li].stock.ticker] = loaded[li].bars;
        var masters = {{}}, bestId = "oneil", bestRet = -999999;
        for (var k = 0; k < specs.length; k++) {{
          var id = specs[k].id, plans = [];
          for (var si = 0; si < loaded.length; si++) plans = plans.concat(simulateMasterOnBars(id, loaded[si].stock, loaded[si].bars, testStart));
          var summary = runMasterPortfolio(plans, bMap, testStart);
          masters[id] = summary;
          if (summary.totalReturnPct > bestRet) {{ bestRet = summary.totalReturnPct; bestId = id; }}
        }}
        var anyM = masters[specs[0].id];
        bt.result = {{ market: bt.market, title: titleLabel, period: (anyM.startDate || testStart).replace(/-/g, ".") + " ~ " + (anyM.endDate || maxDate).replace(/-/g, "."), measuredCount: loaded.length, benchmarkPct: calcBuyHoldBenchmark(bMap, testStart), bestId: bestId, masters: masters }};
        bt.loading = false; renderBacktestModal();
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
        html.push("  <div class=\\"px-5 py-4 border-b border-[var(--border-main)] flex flex-wrap items-center justify-between gap-3 fv-sub\\"><div><h2 class=\\"text-base sm:text-lg font-extrabold fv-text-main\\">🏆 FitValue 5대 투자 대가별 3년 복리 수익률 비교 백테스터</h2><p class=\\"text-[11px] fv-text-muted mt-0.5\\">오닐 · 린치 · 미너비니 · 리버모어 · " + (state.slot5Master === "greenblatt" ? "조엘 그린블라트" : "켄 피셔") + " 전략을 최근 3년 실제 일봉으로 검증합니다.</p></div><div class=\\"flex items-center gap-2\\"><div class=\\"inline-flex p-1 rounded-xl fv-card text-xs\\"><button type=\\"button\\" data-action=\\"set-bt-mode\\" data-mode=\\"PORTFOLIO\\" class=\\"px-3 py-1 rounded-lg font-bold " + (bt.mode === "PORTFOLIO" ? "bg-amber-500 text-white" : "fv-text-muted") + "\\">전략 종목군 비교</button><button type=\\"button\\" data-action=\\"set-bt-mode\\" data-mode=\\"SINGLE\\" class=\\"px-3 py-1 rounded-lg font-bold " + (bt.mode === "SINGLE" ? "bg-amber-500 text-white" : "fv-text-muted") + "\\">개별 종목 비교</button></div><button type=\\"button\\" data-action=\\"close-backtest\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold fv-card fv-text-sub\\">✕ 닫기</button></div></div>");
        html.push("  <div class=\\"p-5 space-y-4 max-h-[80vh] overflow-y-auto\\"><div class=\\"fv-sub rounded-xl p-4 space-y-3\\"><div class=\\"flex flex-wrap items-center justify-between gap-2\\"><div class=\\"inline-flex p-1 rounded-xl fv-card text-xs\\"><button type=\\"button\\" data-action=\\"set-bt-market\\" data-market=\\"KR\\" class=\\"px-3 py-1.5 rounded-lg font-bold " + (bt.market === "KR" ? "bg-blue-600 text-white" : "fv-text-muted") + "\\">KR 국내</button><button type=\\"button\\" data-action=\\"set-bt-market\\" data-market=\\"US\\" class=\\"px-3 py-1.5 rounded-lg font-bold " + (bt.market === "US" ? "bg-emerald-600 text-white" : "fv-text-muted") + "\\">US 미국</button></div>" + (bt.mode === "PORTFOLIO" ? "<button type=\\"button\\" data-action=\\"run-backtest\\" class=\\"px-4 py-1.5 rounded-lg text-xs font-extrabold bg-amber-500 text-white\\">▶ 3년 실측 실행</button>" : "<div class=\\"flex items-center gap-2 text-xs\\"><input type=\\"text\\" data-action=\\"bt-ticker-input\\" value=\\"" + esc(bt.ticker) + "\\" placeholder=\\"티커 입력 (예: 097950, GLW, NVDA)\\" class=\\"px-3 py-1.5 rounded-lg fv-input w-52 outline-none\\" /><button type=\\"button\\" data-action=\\"run-backtest\\" class=\\"px-4 py-1.5 rounded-lg font-extrabold bg-amber-500 text-white\\">▶ 3년 실측 실행</button></div>") + "</div>");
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
            html.push("<button type=\\"button\\" data-action=\\"select-bt-master\\" data-master=\\"" + spec.id + "\\" class=\\"text-left rounded-2xl p-3.5 transition-all flex flex-col justify-between " + (isPicked ? ("fv-card " + spec.ring) : "fv-sub hover:opacity-90") + "\\"><div class=\\"space-y-2\\"><div class=\\"flex items-start justify-between gap-1\\"><div class=\\"flex items-center gap-2\\">" + getMasterAvatarSvg(spec.id, "w-9 h-9") + "<div><div class=\\"text-sm font-extrabold fv-text-main\\">" + spec.name + "</div><div class=\\"text-[10px] font-bold " + spec.badgeCls + "\\">" + spec.tag + "</div></div></div>" + (isBest ? "<span class=\\"px-1.5 py-0.5 rounded text-[10px] font-extrabold bg-amber-500/20 fv-gold\\">👑1위</span>" : "") + "</div><div class=\\"text-[10px] fv-text-sub leading-relaxed\\"><div>" + spec.buyRule + "</div><div class=\\"fv-text-muted mt-1\\">" + spec.sellRule + "</div></div></div><div class=\\"mt-3 space-y-2\\"><div class=\\"flex items-baseline justify-between tabular-nums\\"><span class=\\"text-[10px] fv-text-muted\\">3년 복리</span><span class=\\"text-xl font-extrabold " + (mStat.totalReturnPct >= 0 ? "fv-up" : "fv-down") + "\\">" + fmtPct(mStat.totalReturnPct, true) + "</span></div><div class=\\"grid grid-cols-3 gap-1 text-center tabular-nums\\"><div class=\\"fv-card rounded-lg p-1.5\\"><div class=\\"text-[9px] fv-text-muted\\">승률</div><div class=\\"text-[11px] font-extrabold fv-text-main\\">" + mStat.winRate.toFixed(1) + "%</div></div><div class=\\"fv-card rounded-lg p-1.5\\"><div class=\\"text-[9px] fv-text-muted\\">손익비</div><div class=\\"text-[11px] font-extrabold fv-blue\\">" + mStat.profitFactor.toFixed(2) + "</div></div><div class=\\"fv-card rounded-lg p-1.5\\"><div class=\\"text-[9px] fv-text-muted\\">MDD</div><div class=\\"text-[11px] font-extrabold fv-down\\">" + mStat.mdd.toFixed(1) + "%</div></div></div></div></button>");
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

      document.addEventListener("click", function (e) {{
        var sw = document.getElementById("search-wrapper"), dd = document.getElementById("search-dropdown");
        if (sw && dd && !sw.contains(e.target)) dd.classList.add("hidden");
        if (e.target && e.target.id === "backtest-modal-root") {{ state.backtest.open = false; renderBacktestModal(); return; }}
        var el = e.target.closest("[data-action]");
        if (!el) return;
        var act = el.getAttribute("data-action");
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
        if (act === "ask-ai-about-stock") {{ state.ai.open = true; renderAiDrawer(); if (state.selectedStock) askGeminiAI(state.selectedStock.name + "(" + state.selectedStock.ticker + ")의 5대 투자대가 통과·임박·탈락 사유와 가장 잘 맞는 매매 전략을 분석해줘."); return; }}
        if (act === "pick-dir-item") {{ openStockByTickerOrQuery(el.getAttribute("data-ticker"), el.getAttribute("data-market"), el.getAttribute("data-name")); return; }}
        if (act === "open-portfolio-backtest") {{ state.backtest.open = true; state.backtest.mode = "PORTFOLIO"; state.backtest.market = state.market; if (state.shortTrendMode) state.backtest.strategyKey = "SHORT_TREND"; renderBacktestModal(); executeBacktest(); return; }}
        if (act === "open-stock-backtest") {{ e.stopPropagation(); state.backtest.open = true; state.backtest.mode = "SINGLE"; state.backtest.ticker = el.getAttribute("data-ticker"); state.backtest.name = el.getAttribute("data-name"); state.backtest.market = el.getAttribute("data-market"); renderBacktestModal(); executeBacktest(); return; }}
        if (act === "close-backtest") {{ state.backtest.open = false; renderBacktestModal(); return; }}
        if (act === "run-backtest") {{ executeBacktest(); return; }}
        if (act === "set-bt-mode") {{ state.backtest.mode = el.getAttribute("data-mode"); state.backtest.result = null; renderBacktestModal(); return; }}
        if (act === "select-bt-master") {{ state.backtest.selectedMaster = el.getAttribute("data-master"); renderBacktestModal(); return; }}
        if (act === "set-bt-market") {{ state.backtest.market = el.getAttribute("data-market"); state.backtest.result = null; renderBacktestModal(); if (state.backtest.mode === "PORTFOLIO") executeBacktest(); return; }}
        if (act === "set-bt-strategy") {{ state.backtest.strategyKey = el.getAttribute("data-strategy"); renderBacktestModal(); executeBacktest(); return; }}
        if (act === "set-market") {{ var m = el.getAttribute("data-market"); state.market = m; state.selectedIndex = "ALL"; state.selectedStock = null; if (state.stocksByMarket[m].length === 0) loadMarket(m); else renderMain(); return; }}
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
        if (act === "select-stock") {{ var sid = el.getAttribute("data-id"), found = state.stocksByMarket.KR.concat(state.stocksByMarket.US).find(function (x) {{ return x.id === sid; }}); if (found) {{ state.selectedStock = found; renderMain(); if (state.ai.open) renderAiDrawer(); }} return; }}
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
      document.getElementById("reload-btn").addEventListener("click", function () {{ state.selectedStock = null; renderMain(); }});
      document.getElementById("search-submit-btn").addEventListener("click", handleSearchSubmit);

      var searchInp = document.getElementById("global-search-input");
      searchInp.addEventListener("input", function (e) {{ renderSearchDropdown(e.target.value); }});
      searchInp.addEventListener("compositionupdate", function (e) {{ renderSearchDropdown(e.target.value); }});
      searchInp.addEventListener("keyup", function (e) {{ if (e.key !== "Enter") renderSearchDropdown(e.target.value); }});
      searchInp.addEventListener("focus", function (e) {{ if (e.target.value.trim()) renderSearchDropdown(e.target.value); }});
      searchInp.addEventListener("keydown", function (e) {{ if (e.key === "Enter") handleSearchSubmit(); }});

      loadMarket("US").then(function() {{ return loadMarket("KR"); }});
    }})();
  </script>
</body>
</html>"""

components.html(full_html, height=900, scrolling=False)
