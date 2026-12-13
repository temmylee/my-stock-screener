import json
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
# 1. Streamlit 기본 여백 제거 (풀스크린 핀테크 UI)
# =========================================================
st.set_page_config(
    page_title="FitValue Investing — 5대 투자 대가 전종목 AI 검증 (v12.5)",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed"
)

st.markdown("""
<style>
    header[data-testid="stHeader"] { display: none !important; }
    footer { display: none !important; }
    #MainMenu { display: none !important; }
    .stApp { background-color: #0B0F19; margin: 0; padding: 0; }
    .block-container {
        padding: 0 !important;
        margin: 0 !important;
        max-width: 100% !important;
    }
    iframe {
        border: none !important;
        display: block;
    }
</style>
""", unsafe_allow_html=True)

# =========================================================
# 2. 한국 & 미국 검증 보통주 확장 유니버스 (AMD 등 주요 종목 대거 포함)
# =========================================================
KR_STOCKS = [
    # (yf_ticker, ticker, name, index, sector, per, pbr, psr, roe, debt, eps_q, eps_y, rev_g, div_y, ocf_ttm)
    ("005850.KS", "005850", "에스엘", "KOSPI", "자동차부품", 7.1, 0.83, 0.42, 12.1, 13.4, -108.8, -2.4, 9.1, 6.1, 3200),
    ("005930.KS", "005930", "삼성전자", "KOSPI", "반도체", 11.4, 1.12, 1.35, 10.8, 26.4, 145.0, 120.0, 22.5, 2.3, 450000),
    ("000660.KS", "000660", "SK하이닉스", "KOSPI", "반도체", 8.9, 1.85, 2.15, 24.5, 58.2, 310.0, 280.0, 68.4, 1.1, 180000),
    ("042700.KS", "042700", "한미반도체", "KOSPI", "반도체장비", 24.5, 7.20, 8.40, 31.2, 21.0, 180.0, 150.0, 95.0, 0.8, 2800),
    ("009150.KS", "009150", "삼성전기", "KOSPI", "전자부품", 14.2, 1.15, 0.98, 8.9, 44.1, 34.0, 28.0, 14.2, 1.4, 12000),
    ("036930.KQ", "036930", "주성엔지니어링", "KOSDAQ", "반도체장비", 13.8, 2.35, 2.45, 18.6, 38.5, 65.0, 52.0, 31.2, 0.5, 950),
    ("058470.KQ", "058470", "리노공업", "KOSDAQ", "반도체부품", 21.0, 4.10, 6.80, 21.4, 11.2, 26.5, 24.0, 18.4, 1.6, 1400),
    ("403870.KQ", "403870", "HPSP", "KOSDAQ", "반도체장비", 26.4, 6.80, 7.90, 28.5, 14.8, 32.0, 29.0, 21.0, 0.7, 1100),
    ("222800.KQ", "222800", "심텍", "KOSDAQ", "반도체기판", 15.6, 1.45, 0.68, 11.2, 68.0, 88.0, 62.0, 19.5, 0.9, 1800),
    ("039030.KQ", "039030", "이오테크닉스", "KOSDAQ", "반도체장비", 28.5, 3.80, 5.20, 14.5, 19.2, 42.0, 35.0, 24.0, 0.4, 850),
    ("267260.KS", "267260", "HD현대일렉트릭", "KOSPI", "전력기기", 18.5, 5.40, 2.80, 33.4, 74.2, 92.0, 84.0, 34.5, 1.2, 5400),
    ("298040.KS", "298040", "효성중공업", "KOSPI", "전력기기", 14.8, 2.15, 0.89, 17.8, 79.0, 74.0, 65.0, 23.8, 1.1, 4100),
    ("010120.KS", "010120", "LS ELECTRIC", "KOSPI", "전력기기", 16.2, 2.40, 1.15, 16.4, 76.5, 41.0, 36.0, 18.9, 1.5, 3800),
    ("001440.KS", "001440", "대한전선", "KOSPI", "전선", 19.4, 1.65, 0.74, 9.8, 62.0, 48.0, 39.0, 16.4, 0.4, 1500),
    ("034020.KS", "034020", "두산에너빌리티", "KOSPI", "원전·에너지", 22.8, 1.75, 0.92, 8.5, 78.4, 38.0, 31.0, 12.1, 0.0, 8200),
    ("052690.KS", "052690", "한전기술", "KOSPI", "원전설계", 27.4, 4.10, 3.60, 15.2, 28.5, 35.0, 29.0, 16.8, 0.9, 680),
    ("336260.KS", "336260", "두산퓨얼셀", "KOSPI", "연료전지", 28.5, 2.10, 1.42, 7.6, 71.0, 52.0, 41.0, 27.4, 0.0, 420),
    ("012450.KS", "012450", "한화에어로스페이스", "KOSPI", "방산·우주", 16.9, 3.45, 1.48, 22.8, 78.9, 85.0, 76.0, 36.2, 0.7, 9400),
    ("079550.KS", "079550", "LIG넥스원", "KOSPI", "방산", 19.2, 3.10, 1.38, 18.2, 75.4, 44.0, 38.0, 26.8, 1.0, 2900),
    ("064350.KS", "064350", "현대로템", "KOSPI", "방산·철도", 15.4, 2.85, 1.24, 20.4, 77.2, 68.0, 59.0, 29.1, 0.6, 4600),
    ("047810.KS", "047810", "한국항공우주", "KOSPI", "방산·우주", 21.8, 3.20, 1.65, 14.8, 76.0, 39.0, 33.0, 19.5, 0.8, 3100),
    ("329180.KS", "329180", "HD현대중공업", "KOSPI", "조선", 21.5, 3.20, 1.18, 16.8, 79.5, 115.0, 98.0, 24.5, 0.5, 7500),
    ("042660.KS", "042660", "한화오션", "KOSPI", "조선", 23.0, 2.95, 1.05, 14.2, 78.0, 95.0, 82.0, 22.0, 0.0, 5100),
    ("010140.KS", "010140", "삼성중공업", "KOSPI", "조선", 19.8, 2.10, 0.88, 11.5, 79.0, 84.0, 70.0, 18.2, 0.0, 4200),
    ("277810.KQ", "277810", "레인보우로보틱스", "KOSDAQ", "로봇", 65.0, 11.20, 18.50, 17.5, 18.4, 58.0, 49.0, 42.0, 0.0, 210),
    ("108490.KQ", "108490", "로보티즈", "KOSDAQ", "로봇", 42.0, 5.40, 9.20, 13.8, 22.1, 45.0, 38.0, 31.5, 0.0, 150),
    ("454910.KS", "454910", "두산로보틱스", "KOSPI", "로봇", 58.0, 8.90, 14.50, 8.2, 16.5, 34.0, 28.0, 26.0, 0.0, 110),
    ("307950.KS", "307950", "현대오토에버", "KOSPI", "AI·SW", 22.4, 2.75, 1.12, 14.6, 54.0, 28.0, 24.0, 17.8, 0.9, 2600),
    ("035420.KS", "035420", "NAVER", "KOSPI", "인터넷·AI", 18.4, 1.35, 2.90, 8.9, 42.0, 24.0, 21.0, 11.5, 0.6, 24000),
    ("035720.KS", "035720", "카카오", "KOSPI", "인터넷·AI", 26.5, 1.48, 2.15, 6.4, 48.5, 19.0, 16.0, 9.8, 0.2, 11500),
    ("263860.KQ", "263860", "지니언스", "KOSDAQ", "사이버보안", 17.8, 2.60, 2.85, 18.4, 24.5, 36.0, 31.0, 21.4, 1.3, 180),
    ("053800.KQ", "053800", "안랩", "KOSDAQ", "사이버보안", 19.5, 2.25, 2.40, 13.5, 29.0, 27.0, 22.0, 15.6, 1.5, 340),
    ("012750.KS", "012750", "에스원", "KOSPI", "보안서비스", 11.8, 1.28, 0.85, 12.4, 31.2, 12.5, 11.0, 8.4, 4.1, 3100),
    ("030520.KQ", "030520", "한글과컴퓨터", "KOSDAQ", "AI·SW", 10.6, 1.05, 1.25, 11.8, 36.8, 31.0, 26.0, 16.2, 3.2, 520),
    ("207940.KS", "207940", "삼성바이오로직스", "KOSPI", "바이오", 48.0, 6.10, 14.20, 14.2, 46.5, 29.0, 25.0, 21.5, 0.0, 16000),
    ("068270.KS", "068270", "셀트리온", "KOSPI", "바이오", 29.5, 2.15, 8.60, 9.4, 32.0, 42.0, 35.0, 33.4, 0.6, 9800),
    ("196170.KQ", "196170", "알테오젠", "KOSDAQ", "바이오", 54.0, 14.50, 28.00, 28.0, 19.5, 120.0, 95.0, 65.0, 0.0, 640),
    ("000100.KS", "000100", "유한양행", "KOSPI", "제약", 38.0, 3.90, 4.20, 10.5, 26.0, 48.0, 42.0, 16.4, 0.5, 1400),
    ("214450.KQ", "214450", "파마리서치", "KOSDAQ", "미용의료", 16.4, 3.65, 5.10, 24.8, 16.2, 46.0, 41.0, 32.8, 1.2, 1450),
    ("278470.KS", "278470", "에이피알", "KOSPI", "뷰티·디바이스", 15.9, 4.20, 2.65, 29.4, 28.4, 52.0, 45.0, 38.5, 1.8, 1320),
    ("005380.KS", "005380", "현대차", "KOSPI", "자동차", 5.4, 0.62, 0.34, 13.8, 72.0, 18.0, 16.5, 9.8, 4.8, 145000),
    ("000270.KS", "000270", "기아", "KOSPI", "자동차", 4.9, 0.78, 0.41, 18.9, 64.5, 22.5, 20.0, 11.4, 5.6, 112000),
    ("161390.KS", "161390", "한국타이어앤테크놀로지", "KOSPI", "타이어", 6.2, 0.58, 0.55, 11.4, 48.2, 26.0, 22.0, 8.9, 3.9, 14000),
    ("105560.KS", "105560", "KB금융", "KOSPI", "금융", 6.8, 0.56, 1.40, 9.8, 78.0, 16.5, 15.0, 10.2, 4.5, 52000),
    ("175330.KS", "175330", "JB금융지주", "KOSPI", "금융", 5.2, 0.51, 1.15, 12.6, 76.5, 14.2, 13.0, 9.5, 6.2, 6800),
    ("138040.KS", "138040", "메리츠금융지주", "KOSPI", "금융", 8.1, 1.45, 1.32, 21.5, 79.0, 21.0, 19.5, 14.0, 4.9, 24000),
    ("085620.KS", "085620", "미래에셋생명", "KOSPI", "보험", 7.4, 0.48, 0.38, 8.9, 78.5, 28.0, 24.0, 12.4, 3.8, 3400),
    ("033780.KS", "033780", "KT&G", "KOSPI", "필수소비재", 11.5, 1.32, 1.95, 13.4, 34.2, 15.8, 14.2, 11.2, 5.1, 12500),
    ("003230.KS", "003230", "삼양식품", "KOSPI", "음식료", 16.8, 4.85, 2.95, 32.1, 41.0, 82.0, 74.0, 44.5, 0.8, 3900),
    ("010130.KS", "010130", "고려아연", "KOSPI", "비철금속", 18.2, 1.42, 1.10, 9.2, 32.0, 24.0, 21.0, 14.5, 2.4, 8900),
]

US_STOCKS = [
    # 반도체 & AI 인프라 (AMD, TSM, QCOM, INTC, ARM, ASML, AMAT, LRCX, KLAC, SMCI, VRT 등 완비)
    ("NVDA", "NVDA", "엔비디아 (NVIDIA)", "NASDAQ", "Semiconductors", 13.7, 22.4, 14.20, 85.2, 22.4, 107.7, 98.0, 103.2, 0.61, 64000),
    ("AMD", "AMD", "AMD (Advanced Micro Devices)", "NASDAQ", "Semiconductors", 24.5, 3.85, 7.40, 18.5, 12.4, 48.0, 42.0, 26.5, 0.0, 3400),
    ("TSM", "TSM", "TSMC (Taiwan Semiconductor)", "NYSE", "Semiconductors", 19.8, 6.40, 8.90, 29.5, 28.0, 52.0, 46.0, 36.0, 1.4, 48000),
    ("AVGO", "AVGO", "브로드컴 (Broadcom)", "NASDAQ", "Semiconductors", 28.4, 14.2, 12.40, 42.5, 68.0, 44.0, 41.0, 41.2, 1.2, 21000),
    ("MU", "MU", "마이크론 (Micron)", "NASDAQ", "Semiconductors", 9.4, 2.15, 2.80, 18.8, 34.5, 140.0, 115.0, 62.0, 0.4, 8500),
    ("MRVL", "MRVL", "마벨 테크놀로지 (Marvell)", "NASDAQ", "Semiconductors", 26.8, 4.90, 9.80, 19.4, 31.2, 68.0, 55.0, 52.0, 0.3, 1800),
    ("QCOM", "QCOM", "퀄컴 (Qualcomm)", "NASDAQ", "Semiconductors", 15.2, 6.80, 4.10, 41.0, 58.0, 24.0, 21.0, 16.5, 2.1, 12500),
    ("INTC", "INTC", "인텔 (Intel)", "NASDAQ", "Semiconductors", 28.0, 1.15, 1.95, 4.2, 46.0, 15.0, 12.0, 6.5, 0.0, 11000),
    ("ARM", "ARM", "ARM 홀딩스 (Arm Holdings)", "NASDAQ", "Semiconductors", 58.0, 21.0, 28.50, 22.0, 11.0, 44.0, 38.0, 29.0, 0.0, 1100),
    ("ASML", "ASML", "ASML (ASML Holding)", "NASDAQ", "Semiconductors", 29.5, 16.4, 9.20, 48.0, 44.0, 32.0, 28.0, 22.5, 0.9, 9800),
    ("AMAT", "AMAT", "어플라이드 머티어리얼즈 (Applied Materials)", "NASDAQ", "Semiconductors", 18.6, 7.90, 5.40, 38.5, 36.0, 26.0, 23.0, 15.8, 0.8, 8600),
    ("LRCX", "LRCX", "램리서치 (Lam Research)", "NASDAQ", "Semiconductors", 20.4, 9.80, 5.90, 42.0, 54.0, 31.0, 27.0, 19.4, 0.9, 6400),
    ("KLAC", "KLAC", "KLA (KLA Corp)", "NASDAQ", "Semiconductors", 22.8, 18.5, 8.10, 68.0, 64.0, 29.0, 25.0, 18.2, 0.8, 4100),
    ("ALAB", "ALAB", "아스테라 랩스 (Astera Labs)", "NASDAQ", "Semiconductors", 42.0, 14.5, 16.20, 24.0, 18.0, 85.0, 72.0, 115.0, 0.0, 320),
    ("SMCI", "SMCI", "슈퍼마이크로 (Super Micro)", "NASDAQ", "AI Server", 14.5, 3.80, 1.15, 26.5, 42.0, 58.0, 48.0, 74.0, 0.0, 1200),
    ("VRT", "VRT", "버티브 (Vertiv Holdings)", "NYSE", "AI Infrastructure", 26.2, 12.4, 3.40, 36.0, 74.0, 54.0, 46.0, 24.5, 0.1, 1400),
    ("CRWV", "CRWV", "코어위브 (CoreWeave)", "NASDAQ", "AI Cloud", -8.6, 5.61, 2.30, -25.0, 88.0, 45.0, 60.0, 168.0, 0.0, 2300),
    ("NBIS", "NBIS", "네비우스 (Nebius Group)", "NASDAQ", "AI Cloud", -12.0, 4.80, 4.10, -14.0, 35.0, 50.0, 65.0, 140.0, 0.0, 450),
    # 빅테크 & 소프트웨어
    ("AAPL", "AAPL", "애플 (Apple)", "NASDAQ", "Big Tech", 31.2, 42.0, 7.90, 135.0, 78.5, 14.5, 13.0, 7.8, 0.45, 118000),
    ("MSFT", "MSFT", "마이크로소프트 (Microsoft)", "NASDAQ", "Big Tech", 33.4, 11.8, 11.50, 36.2, 32.0, 18.2, 16.8, 16.4, 0.72, 112000),
    ("AMZN", "AMZN", "아마존 (Amazon)", "NASDAQ", "Big Tech", 34.0, 8.40, 3.20, 22.8, 56.4, 48.0, 42.0, 12.8, 0.0, 108000),
    ("META", "META", "메타 (Meta Platforms)", "NASDAQ", "Big Tech", 24.6, 8.95, 8.40, 35.4, 26.8, 54.0, 49.0, 21.5, 0.35, 86000),
    ("GOOGL", "GOOGL", "알파벳 (Alphabet)", "NASDAQ", "Big Tech", 21.8, 6.40, 6.10, 30.2, 18.4, 29.0, 26.0, 14.8, 0.45, 104000),
    ("ORCL", "ORCL", "오라클 (Oracle)", "NYSE", "Cloud & AI", 24.5, 18.2, 6.80, 54.0, 79.0, 28.0, 24.0, 16.5, 1.1, 18500),
    ("CRM", "CRM", "세일즈포스 (Salesforce)", "NYSE", "Enterprise SW", 28.4, 4.90, 7.20, 16.5, 22.0, 26.0, 22.0, 12.4, 0.5, 11200),
    ("ADBE", "ADBE", "어도비 (Adobe)", "NASDAQ", "Software", 24.8, 12.5, 8.40, 44.0, 38.0, 18.5, 16.5, 11.8, 0.0, 8400),
    ("PLTR", "PLTR", "팔란티어 (Palantir)", "NYSE", "AI Software", 68.0, 22.4, 24.50, 24.5, 12.4, 65.0, 58.0, 30.2, 0.0, 1100),
    ("NOW", "NOW", "서비스나우 (ServiceNow)", "NYSE", "AI Software", 45.0, 15.8, 15.40, 21.8, 38.0, 31.0, 28.0, 23.4, 0.0, 3900),
    ("APP", "APP", "앱러빈 (AppLovin)", "NASDAQ", "AI Software", 31.0, 24.5, 14.20, 62.0, 74.0, 110.0, 92.0, 43.0, 0.0, 2100),
    ("PANW", "PANW", "팔로알토 네트웍스 (Palo Alto)", "NASDAQ", "Cybersecurity", 36.5, 16.2, 13.50, 28.4, 48.0, 39.0, 35.0, 39.0, 0.0, 3200),
    ("CRWD", "CRWD", "크라우드스트라이크 (CrowdStrike)", "NASDAQ", "Cybersecurity", 44.0, 19.5, 16.80, 24.6, 42.5, 42.0, 38.0, 31.4, 0.0, 1400),
    ("NET", "NET", "클라우드플레어 (Cloudflare)", "NYSE", "Cybersecurity", 52.0, 18.0, 19.20, 18.2, 54.0, 48.0, 41.0, 29.5, 0.0, 420),
    # 헬스케어 · 소비재 · 금융 · 전력 · 우주 · 테슬라
    ("LLY", "LLY", "일라이릴리 (Eli Lilly)", "NYSE", "Healthcare", 38.5, 34.0, 17.50, 58.4, 72.0, 72.0, 64.0, 36.5, 0.65, 8900),
    ("UNH", "UNH", "유나이티드헬스 (UnitedHealth)", "NYSE", "Healthcare", 18.4, 5.20, 1.18, 26.4, 68.0, 14.5, 13.0, 9.2, 1.6, 26000),
    ("ISRG", "ISRG", "인튜이티브 서지컬 (Intuitive)", "NASDAQ", "MedTech", 48.0, 11.2, 18.40, 19.5, 8.5, 28.0, 24.0, 17.8, 0.0, 2200),
    ("JNJ", "JNJ", "존슨앤존슨 (J&J)", "NYSE", "Healthcare", 14.8, 4.95, 4.10, 31.2, 58.0, 11.2, 10.5, 6.4, 3.2, 24000),
    ("WMT", "WMT", "월마트 (Walmart)", "NYSE", "Consumer", 29.4, 7.80, 0.95, 21.4, 64.0, 14.2, 13.0, 6.2, 1.1, 35000),
    ("COST", "COST", "코스트코 (Costco)", "NASDAQ", "Consumer", 46.5, 15.2, 1.48, 30.8, 48.5, 15.6, 14.2, 8.1, 0.55, 11200),
    ("NFLX", "NFLX", "넷플릭스 (Netflix)", "NASDAQ", "Media", 34.2, 14.8, 8.60, 36.5, 62.0, 42.0, 36.0, 15.8, 0.0, 7400),
    ("UBER", "UBER", "우버 (Uber Technologies)", "NYSE", "Mobility", 24.5, 8.20, 3.40, 28.0, 64.0, 65.0, 52.0, 18.4, 0.0, 6200),
    ("JPM", "JPM", "JP모건 (JPMorgan Chase)", "NYSE", "Financials", 12.4, 1.95, 3.40, 17.8, 78.0, 16.5, 15.0, 11.2, 2.3, 42000),
    ("V", "V", "비자 (Visa)", "NYSE", "Financials", 27.5, 14.2, 14.80, 48.5, 54.0, 15.8, 14.5, 10.5, 0.75, 19500),
    ("PYPL", "PYPL", "페이팔 (PayPal)", "NASDAQ", "Fintech", 12.4, 3.45, 1.85, 24.2, 54.0, 21.5, 19.0, 8.4, 0.0, 6400),
    ("HOOD", "HOOD", "로빈후드 (Robinhood)", "NASDAQ", "Fintech", 22.8, 4.10, 6.50, 18.6, 32.0, 85.0, 72.0, 36.0, 0.0, 1200),
    ("COIN", "COIN", "코인베이스 (Coinbase)", "NASDAQ", "Crypto & Fintech", 24.0, 5.40, 8.20, 22.0, 38.0, 110.0, 90.0, 65.0, 0.0, 2400),
    ("GEV", "GEV", "GE 버노바 (GE Vernova)", "NYSE", "Power & Grid", 32.0, 8.40, 2.20, 18.5, 42.0, 78.0, 65.0, 18.0, 0.3, 2800),
    ("CEG", "CEG", "컨스텔레이션 에너지 (Constellation)", "NASDAQ", "Nuclear Power", 24.8, 5.80, 2.85, 22.4, 68.0, 46.0, 38.0, 14.2, 0.6, 3600),
    ("RKLB", "RKLB", "로켓랩 (Rocket Lab)", "NASDAQ", "Space & Defense", 48.0, 12.5, 15.40, 17.5, 44.0, 55.0, 48.0, 48.0, 0.0, 120),
    ("BE", "BE", "블룸에너지 (Bloom Energy)", "NYSE", "Clean Energy", 34.0, 9.20, 2.40, 19.2, 68.0, 62.0, 51.0, 34.5, 0.0, 240),
    ("IONQ", "IONQ", "아이온큐 (IonQ)", "NYSE", "Quantum", -15.0, 9.80, 38.0, -28.0, 12.0, 35.0, 40.0, 95.0, 0.0, -80),
    ("TSLA", "TSLA", "테슬라 (Tesla)", "NASDAQ", "EV & AI", 65.0, 12.4, 8.90, 18.4, 24.0, 22.0, 18.0, 14.5, 0.0, 14500),
]

# =========================================================
# 3. 네이버 증권 실시간/NXT 시세 조회 + yfinance 실시간 재무 패치
# =========================================================
def fetch_naver_kr_realtime(code):
    try:
        url = f"https://m.stock.naver.com/api/stock/{code}/basic"
        headers = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}
        r = requests.get(url, headers=headers, timeout=2.5)
        if r.status_code != 200:
            return None
        data = r.json()
        nxt_info = data.get("overMarketPriceInfo") or {}
        if nxt_info and nxt_info.get("overPrice"):
            p_str = str(nxt_info.get("overPrice", "")).replace(",", "")
            c_str = str(nxt_info.get("fluctuationsRatio", "0")).replace(",", "")
            session = nxt_info.get("overMarketStatus") or "NXT"
            if p_str.replace(".", "").isdigit():
                return {
                    "price": float(p_str),
                    "chg_pct": float(c_str) if c_str else 0.0,
                    "session": f"NXT({session})"
                }
        p_str = str(data.get("closePrice", "")).replace(",", "")
        c_str = str(data.get("fluctuationsRatio", "0")).replace(",", "")
        if p_str.replace(".", "").isdigit():
            return {
                "price": float(p_str),
                "chg_pct": float(c_str) if c_str else 0.0,
                "session": "KRX"
            }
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
        dy = info.get("dividendYield")
        ocf = info.get("operatingCashflow")
        name = info.get("shortName") or info.get("longName")
        exch = info.get("exchange")
        sector = info.get("sector")
        return {
            "per": float(per) if per is not None else None,
            "pbr": float(pbr) if pbr is not None else None,
            "psr": float(psr) if psr is not None else None,
            "roe": float(roe) * 100.0 if roe is not None else None,
            "debt": float(dte) if dte is not None else None,
            "eps_g": float(eg) * 100.0 if eg is not None else None,
            "rev_g": float(rg) * 100.0 if rg is not None else None,
            "div_y": float(dy) * 100.0 if dy is not None else None,
            "ocf": float(ocf) if ocf is not None else None,
            "name": name,
            "exchange": exch,
            "sector": sector
        }
    except Exception:
        return {}

def evaluate_stock_record(mkt, tk, name, idx_name, sector, df, bench_ret_6m, live_fund, fallback_vals, naver_rt=None, now_str=""):
    close = df["Close"]
    high = df["High"]
    vol = df["Volume"]

    price = float(close.iloc[-1])
    prev = float(close.iloc[-2]) if len(close) >= 2 else price
    chg_pct = (price - prev) / prev * 100 if prev > 0 else 0.0
    session_tag = "KRX" if mkt == "KR" else "US"

    if naver_rt and naver_rt.get("price", 0) > 0:
        price = naver_rt["price"]
        chg_pct = naver_rt["chg_pct"]
        session_tag = naver_rt["session"]

    bars = []
    for dt_idx, row in df.iterrows():
        bars.append({
            "date": str(dt_idx)[:10],
            "open": round(float(row["Open"]), 2),
            "high": round(float(row["High"]), 2),
            "low": round(float(row["Low"]), 2),
            "close": round(float(row["Close"]), 2),
            "volume": float(row["Volume"]) if pd.notna(row["Volume"]) else 0.0
        })

    ma50 = float(close.rolling(50).mean().iloc[-1]) if len(close) >= 50 else price
    ma150 = float(close.rolling(150).mean().iloc[-1]) if len(close) >= 150 else ma50
    ma200 = float(close.rolling(200).mean().iloc[-1]) if len(close) >= 200 else ma150
    ma200_prev = float(close.rolling(200).mean().iloc[-21]) if len(close) >= 221 else ma200
    ma200_slope = ma200 - ma200_prev
    ma200_gap = (price - ma200) / ma200 * 100 if ma200 > 0 else 0.0

    high52 = float(close.tail(252).max())
    low52 = float(close.tail(252).min())

    ret_6m = (price / float(close.iloc[-126]) - 1) * 100 if len(close) >= 126 else 0.0
    rs_rating = float(np.clip(50 + (ret_6m - bench_ret_6m) * 1.1, 10, 99))

    pct_rets = close.pct_change().dropna()
    vol_w = float(pct_rets.tail(5).std() * np.sqrt(5) * 100) if len(pct_rets) >= 5 else 4.0
    vol_m = float(pct_rets.tail(20).std() * np.sqrt(20) * 100) if len(pct_rets) >= 20 else 7.0

    pivot_price = float(high.iloc[-21:-1].max()) if len(high) >= 21 else high52
    pivot_gap = (price - pivot_price) / pivot_price * 100 if pivot_price > 0 else 0.0
    avg_vol20 = float(vol.iloc[-21:-1].mean()) if len(vol) >= 21 else float(vol.mean())
    vol_ratio = float(vol.iloc[-1]) / avg_vol20 if avg_vol20 > 0 else 1.0

    per = live_fund.get("per") if live_fund.get("per") is not None else fallback_vals["per"]
    pbr = live_fund.get("pbr") if live_fund.get("pbr") is not None else fallback_vals["pbr"]
    psr = live_fund.get("psr") if live_fund.get("psr") is not None else fallback_vals["psr"]
    roe = live_fund.get("roe") if live_fund.get("roe") is not None else fallback_vals["roe"]
    debt = live_fund.get("debt") if live_fund.get("debt") is not None else fallback_vals["debt"]
    eps_q = live_fund.get("eps_g") if live_fund.get("eps_g") is not None else fallback_vals["eps_q"]
    eps_y = live_fund.get("eps_g") if live_fund.get("eps_g") is not None else fallback_vals["eps_y"]
    rev_g = live_fund.get("rev_g") if live_fund.get("rev_g") is not None else fallback_vals["rev_g"]
    div_y = live_fund.get("div_y") if live_fund.get("div_y") is not None else fallback_vals["div_y"]
    ocf_ttm = live_fund.get("ocf") if live_fund.get("ocf") is not None else fallback_vals["ocf"]

    growth_base = max(eps_q, eps_y, rev_g)
    pegy = round(per / max(growth_base + div_y, 1.0), 2) if per > 0 else 99.0

    # 1단계: 윌리엄 오닐
    o_pass = (eps_q >= 25) and ((rev_g >= 15) or (eps_y >= 20)) and (roe >= 17) and (rs_rating >= 80) and (ocf_ttm > 0)
    o_warn = (not o_pass) and (eps_q >= 15) and (roe >= 14) and (rs_rating >= 70)
    st_oneil = "PASS" if o_pass else ("WARN" if o_warn else "FAIL")

    # 2단계: 피터 린치
    l_pass = (per > 0) and (0 < pegy <= 1.0) and (debt <= 80) and (ocf_ttm > 0)
    l_warn = (not l_pass) and (per > 0) and (0 < pegy <= 1.3) and (debt <= 90)
    st_lynch = "PASS" if l_pass else ("WARN" if l_warn else "FAIL")

    # 3단계: 마크 미너비니
    t_checks = [
        price > ma150, price > ma200, ma150 > ma200, ma200_slope > 0,
        ma50 > ma150, price > ma50, price >= low52 * 1.25, price >= high52 * 0.75
    ]
    trend_score = int(sum(t_checks))
    m_pass = (trend_score >= 7) and (ma50 > ma150 > ma200) and (ma200_slope > 0)
    m_warn = (not m_pass) and (trend_score >= 5) and (price > ma50)
    st_miner = "PASS" if m_pass else ("WARN" if m_warn else "FAIL")

    # 4단계: 제시 리버모어
    r_pass = (-2.0 <= pivot_gap <= 10.0) and (vol_ratio >= 1.5) and (price > ma50)
    r_warn = (not r_pass) and (-5.0 <= pivot_gap <= 12.0) and (vol_ratio >= 1.15)
    st_liver = "PASS" if r_pass else ("WARN" if r_warn else "FAIL")

    # 5단계: 켄 피셔
    f_pass = (0 < psr <= 1.5) and (debt <= 80) and (ocf_ttm > 0) and (ma200_gap >= -10.0)
    f_warn = (not f_pass) and (0 < psr <= 2.2) and (debt <= 85) and (ocf_ttm > 0) and (ma200_gap >= -15.0)
    st_fisher = "PASS" if f_pass else ("WARN" if f_warn else "FAIL")

    statuses = {
        "oneil": st_oneil, "lynch": st_lynch, "minervini": st_miner,
        "livermore": st_liver, "fisher": st_fisher
    }
    pass_cnt = sum(1 for v in statuses.values() if v == "PASS")

    pipe_stage = 0
    for idx_s, k_s in enumerate(["oneil", "lynch", "minervini", "livermore", "fisher"], 1):
        if statuses[k_s] == "PASS":
            pipe_stage = idx_s
        else:
            break

    indices = [idx_name]
    if mkt == "US":
        indices.append("SP500")

    rec = {
        "id": f"{mkt}:{tk}",
        "market": mkt,
        "exchange": idx_name,
        "session": session_tag,
        "ticker": tk,
        "name": name,
        "engName": name,
        "sector": sector,
        "indices": indices,
        "fetchedAt": now_str,
        "dataComplete": True,
        "price": round(price, 2),
        "changePct": round(chg_pct, 2),
        "per": round(per, 2),
        "pbr": round(pbr, 2),
        "psr": round(psr, 2),
        "pegy": round(pegy, 2),
        "divYield": round(div_y, 2),
        "roe": round(roe, 2),
        "debtRatio": round(debt, 2),
        "epsGrowthQ": round(eps_q, 2),
        "epsGrowthY": round(eps_y, 2),
        "revGrowth": round(rev_g, 2),
        "ocfTtm": ocf_ttm,
        "rsRating": round(rs_rating, 1),
        "ma50": round(ma50, 2),
        "ma150": round(ma150, 2),
        "ma200": round(ma200, 2),
        "ma200Slope": round(ma200_slope, 4),
        "ma200GapPct": round(ma200_gap, 2),
        "high52w": round(high52, 2),
        "low52w": round(low52, 2),
        "volW": round(vol_w, 2),
        "volM": round(vol_m, 2),
        "pivotPrice": round(pivot_price, 2),
        "pivotGapPct": round(pivot_gap, 2),
        "volRatio": round(vol_ratio, 2),
        "trendScore": trend_score,
        "statuses": statuses,
        "passCount": pass_cnt,
        "pipelineStage": pipe_stage
    }
    return rec, bars

# =========================================================
# 4. 초기 전체 유니버스 로드 (실시간 재무 + 네이버 NXT 병렬 결합)
# =========================================================
@st.cache_data(ttl=900)
def build_all_data():
    now_str = (datetime.utcnow() + timedelta(hours=9)).strftime("%Y.%m.%d %H:%M KST")
    all_items = [("KR", u) for u in KR_STOCKS] + [("US", u) for u in US_STOCKS]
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

    us_yf_list = [u[0] for u in US_STOCKS]
    kr_code_list = [u[1] for u in KR_STOCKS]

    live_funds = {}
    naver_rts = {}
    with ThreadPoolExecutor(max_workers=14) as ex:
        f_us = {ex.submit(fetch_yf_live_fundamentals, t): t for t in us_yf_list}
        f_kr = {ex.submit(fetch_naver_kr_realtime, c): c for c in kr_code_list}
        for fut, t in f_us.items():
            live_funds[t] = fut.result()
        for fut, c in f_kr.items():
            naver_rts[c] = fut.result()

    stocks_by_mkt = {"KR": [], "US": []}
    bars_by_ticker = {}

    for mkt, u in all_items:
        yf_t, tk, name, idx_name, sector, per, pbr, psr, roe, debt, eps_q, eps_y, rev_g, div_y, ocf_ttm = u
        try:
            df = raw[yf_t].dropna(subset=["Close"]).copy()
            if len(df) < 60:
                continue
            fb = {
                "per": per, "pbr": pbr, "psr": psr, "roe": roe, "debt": debt,
                "eps_q": eps_q, "eps_y": eps_y, "rev_g": rev_g, "div_y": div_y, "ocf": ocf_ttm
            }
            rec, bars = evaluate_stock_record(
                mkt, tk, name, idx_name, sector, df, bench_ret[mkt],
                live_funds.get(yf_t, {}), fb, naver_rts.get(tk), now_str
            )
            stocks_by_mkt[mkt].append(rec)
            bars_by_ticker[tk] = bars
        except Exception:
            continue

    return stocks_by_mkt, bars_by_ticker, now_str, bench_ret

stocks_by_mkt, bars_by_ticker, updated_at, bench_ret = build_all_data()

# =========================================================
# 5. 목록 외 미국·한국 전종목 실시간 온디맨드 검색 지원
# =========================================================
KOR_ALIAS_MAP = {
    "에이엠디": "AMD", "코어위브": "CRWV", "네비우스": "NBIS", "아이렌": "IREN",
    "어플라이드디지털": "APLD", "아스테라랩스": "ALAB", "아이온큐": "IONQ",
    "리게티": "RGTI", "디웨이브": "QBTS", "템퍼스ai": "TEM", "사운드하운드": "SOUN",
    "오클로": "OKLO", "뉴스케일파워": "SMR", "버티브": "VRT", "슈퍼마이크로": "SMCI",
    "암": "ARM", "퀄컴": "QCOM", "인텔": "INTC", "오라클": "ORCL",
    "세일즈포스": "CRM", "스노우플레이크": "SNOW", "데이터독": "DDOG", "몽고디비": "MDB",
    "코인베이스": "COIN", "스트래티지": "MSTR", "서클": "CRCL", "소파이": "SOFI",
    "누홀딩스": "NU", "우버": "UBER", "에어비앤비": "ABNB", "스포티파이": "SPOT",
    "넷플릭스": "NFLX", "디즈니": "DIS", "코카콜라": "KO", "펩시코": "PEP",
    "스타벅스": "SBUX", "나이키": "NKE", "보잉": "BA", "록히드마틴": "LMT",
    "제너럴일렉트릭": "GE", "버크셔": "BRK-B", "티에스엠씨": "TSM", "램리서치": "LRCX",
    "어플라이드머티어리얼즈": "AMAT", "비자": "V", "마스터카드": "MA", "유나이티드헬스": "UNH"
}

if "extra_stocks" not in st.session_state:
    st.session_state.extra_stocks = []
if "extra_bars" not in st.session_state:
    st.session_state.extra_bars = {}

lookup_q = st.query_params.get("lookup", "").strip()
auto_select_id = ""
if lookup_q:
    clean_q = lookup_q.replace(" ", "").lower()
    resolved_ticker = KOR_ALIAS_MAP.get(clean_q, lookup_q.upper())
    is_kr_code = bool(re.match(r"^\d{6}$", resolved_ticker))
    mkt_target = "KR" if is_kr_code else "US"

    existing = [s for s in (stocks_by_mkt["KR"] + stocks_by_mkt["US"] + st.session_state.extra_stocks)
                if s["ticker"].upper() == resolved_ticker or resolved_ticker in s["name"].upper()]
    if existing:
        auto_select_id = existing[0]["id"]
    else:
        yf_sym = f"{resolved_ticker}.KS" if is_kr_code else resolved_ticker
        df_on = yf.download(yf_sym, period="4y", progress=False)
        if (df_on is None or df_on.empty) and is_kr_code:
            yf_sym = f"{resolved_ticker}.KQ"
            df_on = yf.download(yf_sym, period="4y", progress=False)
        if df_on is not None and not df_on.empty:
            if isinstance(df_on.columns, pd.MultiIndex):
                df_on.columns = df_on.columns.get_level_values(0)
            df_on = df_on.dropna(subset=["Close"])
            if len(df_on) >= 15:
                live_f = fetch_yf_live_fundamentals(yf_sym)
                n_rt = fetch_naver_kr_realtime(resolved_ticker) if is_kr_code else None
                disp_name = live_f.get("name") or resolved_ticker
                exch_name = "KOSPI" if yf_sym.endswith(".KS") else ("KOSDAQ" if yf_sym.endswith(".KQ") else (live_f.get("exchange") or "NASDAQ"))
                fb_def = {"per": 0.0, "pbr": 1.0, "psr": 2.0, "roe": 0.0, "debt": 50.0, "eps_q": 0.0, "eps_y": 0.0, "rev_g": 0.0, "div_y": 0.0, "ocf": 1.0}
                rec_new, bars_new = evaluate_stock_record(
                    mkt_target, resolved_ticker, disp_name, exch_name,
                    live_f.get("sector") or "Equities", df_on, bench_ret[mkt_target],
                    live_f, fb_def, n_rt, updated_at
                )
                st.session_state.extra_stocks.append(rec_new)
                st.session_state.extra_bars[resolved_ticker] = bars_new
                auto_select_id = rec_new["id"]

all_kr = stocks_by_mkt["KR"] + [s for s in st.session_state.extra_stocks if s["market"] == "KR"]
all_us = stocks_by_mkt["US"] + [s for s in st.session_state.extra_stocks if s["market"] == "US"]
all_bars = {**bars_by_ticker, **st.session_state.extra_bars}

payload_json = json.dumps({
    "KR": {
        "ok": True,
        "source": "네이버 실시간/NXT + 검증 DB",
        "fetchedAt": updated_at,
        "verifiedDb": {"updatedAt": updated_at, "stocks": all_kr}
    },
    "US": {
        "ok": True,
        "source": "yfinance 실시간 재무 + 검증 DB",
        "fetchedAt": updated_at,
        "verifiedDb": {"updatedAt": updated_at, "stocks": all_us}
    },
    "BARS": all_bars,
    "ALIASES": KOR_ALIAS_MAP,
    "AUTO_SELECT_ID": auto_select_id
}, ensure_ascii=False)

# =========================================================
# 6. 프론트엔드 HTML/JS (FitValue Investing 브랜딩 + 5대 대가)
# =========================================================
full_html = f"""<!DOCTYPE html>
<html lang="ko" class="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>FitValue Investing — 5대 투자 대가 전종목 AI 검증</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <script src="https://unpkg.com/lightweight-charts@4.2.3/dist/lightweight-charts.standalone.production.js"></script>
  <style>
    body {{ background-color: #0B0F19; color: #F1F5F9; font-family: Inter, -apple-system, BlinkMacSystemFont, "Noto Sans KR", sans-serif; }}
    .tabular-nums {{ font-variant-numeric: tabular-nums; }}
    ::-webkit-scrollbar {{ width: 8px; height: 8px; }}
    ::-webkit-scrollbar-track {{ background: #0B0F19; }}
    ::-webkit-scrollbar-thumb {{ background: #1E293B; border-radius: 9999px; }}
  </style>
  <script>
    window.__MS_DATA__ = {payload_json};

    const _origFetch = window.fetch.bind(window);
    window.fetch = async function(url, opts) {{
      const u = String(url || "");
      if (u.startsWith("/api/all-stocks")) {{
        const isUS = u.includes("market=US");
        const data = isUS ? window.__MS_DATA__.US : window.__MS_DATA__.KR;
        return new Response(JSON.stringify(data), {{ status: 200, headers: {{ "Content-Type": "application/json" }} }});
      }}
      if (u.startsWith("/api/backtest-candles")) {{
        const m = u.match(/ticker=([^&]+)/);
        const tk = m ? decodeURIComponent(m[1]).toUpperCase() : "";
        const bars = window.__MS_DATA__.BARS[tk] || [];
        return new Response(JSON.stringify({{ bars: bars }}), {{ status: 200, headers: {{ "Content-Type": "application/json" }} }});
      }}
      return _origFetch(url, opts);
    }};
  </script>
</head>
<body class="min-h-screen bg-[#0B0F19] text-slate-100 antialiased">
  <header class="sticky top-0 z-40 bg-[#0B0F19]/95 backdrop-blur-md border-b border-[#1E293B]">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 py-3 space-y-3">
      <div class="flex items-center justify-between gap-3">
        <button id="brand-home-btn" type="button" class="flex items-center gap-3 text-left group">
          <div class="w-10 h-10 rounded-xl bg-emerald-500/15 border border-emerald-500/40 flex items-center justify-center font-extrabold text-emerald-400">FV</div>
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <span class="text-base sm:text-lg font-extrabold tracking-tight text-white">FitValue <span class="text-emerald-400">Investing</span></span>
              <span class="px-2 py-0.5 text-[10px] font-bold rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/35">● 네이버 KRX/NXT + 실시간 재무</span>
            </div>
            <p class="text-[11px] text-slate-400">윌리엄 오닐 · 피터 린치 · 마크 미너비니 · 제시 리버모어 · 켄 피셔 5대 투자대가 전종목 실시간 검증</p>
          </div>
        </button>
        <div class="flex items-center gap-2 shrink-0">
          <button id="open-backtest-btn" type="button" data-action="open-portfolio-backtest" class="px-3 py-2 rounded-xl text-xs font-bold bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-300 transition-colors">📊 백테스트</button>
          <button id="toggle-guide-btn" type="button" class="hidden sm:inline-flex px-3 py-2 rounded-xl text-xs font-semibold bg-[#131A2A] hover:bg-slate-800 border border-[#1E293B] text-slate-300 transition-colors">⚙ 5대 기준</button>
          <button id="reload-btn" type="button" class="p-2 rounded-xl bg-[#131A2A] hover:bg-slate-800 border border-[#1E293B] text-slate-300 hover:text-emerald-300 transition-colors" title="데이터 새로고침">↻</button>
        </div>
      </div>
      <div id="search-wrapper" class="relative">
        <div class="flex items-center gap-2">
          <div class="relative flex-1">
            <input id="global-search-input" type="text" autocomplete="off" placeholder="전종목 실시간 검색 (삼성전자, AMD, 코어위브, CRWV, 엔비디아, NVDA, TSMC, 어떤 티커든 입력)" class="w-full px-4 py-2.5 text-sm rounded-xl bg-[#131A2A] border border-[#1E293B] focus:border-emerald-500 outline-none text-slate-100 placeholder:text-slate-500" />
          </div>
          <button id="search-submit-btn" type="button" class="px-4 py-2.5 rounded-xl text-xs sm:text-sm font-bold bg-emerald-500 hover:bg-emerald-400 text-[#0B0F19] transition-colors shrink-0">정밀진단</button>
        </div>
        <div id="search-dropdown" class="hidden absolute left-0 right-0 mt-1.5 bg-[#131A2A] border border-[#1E293B] rounded-xl shadow-2xl overflow-hidden z-50"></div>
      </div>
    </div>
  </header>
  <main id="main-root" class="max-w-7xl mx-auto px-4 sm:px-6 py-5 space-y-5"></main>
  <div id="backtest-modal-root" style="display:none;" class="hidden fixed inset-0 z-[100] bg-black/75 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5 overflow-y-auto"></div>
  <footer class="max-w-7xl mx-auto px-4 sm:px-6 py-6 mt-4 border-t border-[#1E293B]/70 text-[11px] text-slate-500 flex flex-col sm:flex-row justify-between gap-2">
    <span>FitValue Investing · 5대 투자대가(오닐·린치·미너비니·리버모어·켄 피셔) 전종목 실시간 검증 엔진</span>
    <span>기본 목록 외 미국·한국 전종목 티커도 검색창 입력 시 실시간으로 불러와 검증합니다.</span>
  </footer>
  <script>
    (function () {{
      var MASTER_KEYS = ["oneil", "lynch", "minervini", "livermore", "fisher"];
      var state = {{
        market: "KR",
        selectedIndex: "ALL",
        filterMode: "COMBO",
        comboLogic: "AND",
        stageFilter: "ALL",
        comboSelected: {{ oneil: false, lynch: false, minervini: false, livermore: false, fisher: false }},
        minCrowns: 0,
        includeWarn: false,
        sortKey: "passCount",
        sortDir: "desc",
        visibleLimit: 100,
        selectedStock: null,
        showGuide: false,
        loading: false,
        stocksByMarket: {{ KR: [], US: [] }},
        metaByMarket: {{ KR: null, US: null }},
        backtest: {{
          open: false,
          mode: "PORTFOLIO",
          market: "KR",
          strategyKey: "CROWN3",
          sampleLimit: 20,
          ticker: "",
          name: "",
          selectedMaster: "fisher",
          loading: false,
          error: "",
          result: null
        }}
      }};

      function isNum(v) {{ return typeof v === "number" && isFinite(v); }}
      function esc(v) {{
        return String(v == null ? "" : v)
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;");
      }}
      function fmtPrice(v, market) {{
        if (!isNum(v)) return "N/A";
        if (market === "KR") return Math.round(v).toLocaleString() + "원";
        return "$" + v.toLocaleString(undefined, {{ minimumFractionDigits: 2, maximumFractionDigits: 2 }});
      }}
      function fmtPct(v, showPlus) {{
        if (!isNum(v)) return "N/A";
        return (showPlus && v > 0 ? "+" : "") + v.toFixed(1) + "%";
      }}

      function getMasterAvatarSvg(id, sizeCls) {{
        var cls = sizeCls || "w-11 h-11";
        if (id === "oneil") return "<svg viewBox=\\"0 0 64 64\\" class=\\"" + cls + " rounded-full shrink-0 border-2 border-emerald-500/60 bg-emerald-950/60\\"><circle cx=\\"32\\" cy=\\"32\\" r=\\"31\\" fill=\\"#064E3B\\"/><path d=\\"M14 58c2-11 10-16 18-16s16 5 18 16\\" fill=\\"#1E293B\\"/><path d=\\"M26 42l6 8 6-8\\" fill=\\"#F8FAFC\\"/><path d=\\"M31 44h2l1 12h-4z\\" fill=\\"#10B981\\"/><circle cx=\\"32\\" cy=\\"26\\" r=\\"12\\" fill=\\"#F1C27D\\"/><path d=\\"M20 24c1-9 7-13 12-13 7 0 11 5 12 12-4-3-8-4-12-4s-8 1-12 5z\\" fill=\\"#CBD5E1\\"/><rect x=\\"23\\" y=\\"24\\" width=\\"7\\" height=\\"5\\" rx=\\"2\\" fill=\\"none\\" stroke=\\"#334155\\" stroke-width=\\"1.6\\"/><rect x=\\"34\\" y=\\"24\\" width=\\"7\\" height=\\"5\\" rx=\\"2\\" fill=\\"none\\" stroke=\\"#334155\\" stroke-width=\\"1.6\\"/><line x1=\\"30\\" y1=\\"26\\" x2=\\"34\\" y2=\\"26\\" stroke=\\"#334155\\" stroke-width=\\"1.6\\"/></svg>";
        if (id === "lynch") return "<svg viewBox=\\"0 0 64 64\\" class=\\"" + cls + " rounded-full shrink-0 border-2 border-amber-500/60 bg-amber-950/60\\"><circle cx=\\"32\\" cy=\\"32\\" r=\\"31\\" fill=\\"#451A03\\"/><path d=\\"M14 58c2-11 10-16 18-16s16 5 18 16\\" fill=\\"#334155\\"/><path d=\\"M26 42l6 7 6-7\\" fill=\\"#FEF3C7\\"/><path d=\\"M31 44h2l1 12h-4z\\" fill=\\"#F59E0B\\"/><circle cx=\\"32\\" cy=\\"27\\" r=\\"12\\" fill=\\"#F5CBA7\\"/><path d=\\"M19 25c0-10 6-14 13-14s13 4 13 14c-3-5-8-6-13-6s-10 1-13 6z\\" fill=\\"#F8FAFC\\"/></svg>";
        if (id === "minervini") return "<svg viewBox=\\"0 0 64 64\\" class=\\"" + cls + " rounded-full shrink-0 border-2 border-blue-500/60 bg-blue-950/60\\"><circle cx=\\"32\\" cy=\\"32\\" r=\\"31\\" fill=\\"#172554\\"/><path d=\\"M14 58c2-11 10-16 18-16s16 5 18 16\\" fill=\\"#0F172A\\"/><path d=\\"M27 42l5 8 5-8\\" fill=\\"#E2E8F0\\"/><path d=\\"M31 45h2l1 11h-4z\\" fill=\\"#3B82F6\\"/><circle cx=\\"32\\" cy=\\"26\\" r=\\"12\\" fill=\\"#E0AC69\\"/><path d=\\"M20 24c1-8 6-12 12-12 7 0 11 4 12 12-4-4-8-5-12-5s-8 1-12 5z\\" fill=\\"#1E293B\\"/></svg>";
        if (id === "livermore") return "<svg viewBox=\\"0 0 64 64\\" class=\\"" + cls + " rounded-full shrink-0 border-2 border-rose-500/60 bg-rose-950/60\\"><circle cx=\\"32\\" cy=\\"32\\" r=\\"31\\" fill=\\"#4C0519\\"/><path d=\\"M14 58c2-11 10-16 18-16s16 5 18 16\\" fill=\\"#1E293B\\"/><path d=\\"M26 42l6 8 6-8\\" fill=\\"#F8FAFC\\"/><path d=\\"M29 44l3 3 3-3v5l-3-2-3 2z\\" fill=\\"#F43F5E\\"/><circle cx=\\"32\\" cy=\\"26\\" r=\\"12\\" fill=\\"#F3D2B3\\"/><path d=\\"M20 23c1-8 6-12 12-12 6 0 11 4 12 12-3-4-7-6-12-6s-9 2-12 6z\\" fill=\\"#94A3B8\\"/></svg>";
        return "<svg viewBox=\\"0 0 64 64\\" class=\\"" + cls + " rounded-full shrink-0 border-2 border-purple-500/60 bg-purple-950/60\\"><circle cx=\\"32\\" cy=\\"32\\" r=\\"31\\" fill=\\"#2E1065\\"/><path d=\\"M14 58c2-11 10-16 18-16s16 5 18 16\\" fill=\\"#1E1B4B\\"/><path d=\\"M26 42l6 8 6-8\\" fill=\\"#F8FAFC\\"/><path d=\\"M31 44h2l1 12h-4z\\" fill=\\"#A855F7\\"/><circle cx=\\"32\\" cy=\\"26\\" r=\\"12\\" fill=\\"#F3D2B3\\"/><path d=\\"M20 22c2-7 7-11 12-11 6 0 10 4 12 11-4-3-8-4-12-4s-8 1-12 4z\\" fill=\\"#E2E8F0\\"/></svg>";
      }}

      function buildEvaluations(s) {{
        var st = s.statuses || {{ oneil: "NO_DATA", lynch: "NO_DATA", minervini: "NO_DATA", livermore: "NO_DATA", fisher: "NO_DATA" }};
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
          {{
            id: "fisher", step: 5, master: "켄 피셔", role: "PSR · 슈퍼스톡스 가치추세", status: st.fisher,
            checks: [
              {{ label: "주가매출비율 PSR (≤1.5배)", val: s.psr > 0 ? s.psr.toFixed(2) + "배" : "N/A", ok: (s.psr > 0 && s.psr <= 1.5) }},
              {{ label: "200일선 추세 괴리 (≥-10%)", val: fmtPct(s.ma200GapPct, true), ok: s.ma200GapPct >= -10 }},
              {{ label: "부채비율 (≤80%)", val: fmtPct(s.debtRatio, false), ok: s.debtRatio <= 80 }},
              {{ label: "영업현금흐름 OCF (>0)", val: s.ocfTtm > 0 ? "흑자" : "적자", ok: s.ocfTtm > 0 }}
            ]
          }}
        ];
      }}

      function renderStatusPill(status) {{
        if (status === "PASS") return "<span class=\\"px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-500/40\\">● 통과</span>";
        if (status === "WARN") return "<span class=\\"px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-amber-500/20 text-amber-300 border border-amber-500/40\\">▲ 주의</span>";
        return "<span class=\\"px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-rose-500/15 text-rose-300 border border-rose-500/35\\">✕ 탈락</span>";
      }}

      function renderMiniDot(status, label) {{
        var cls = status === "PASS" ? "bg-emerald-500/25 text-emerald-300 border-emerald-500/45" : status === "WARN" ? "bg-amber-500/20 text-amber-300 border-amber-500/40" : "bg-rose-500/10 text-rose-400/80 border-rose-500/25";
        return "<span class=\\"inline-flex items-center justify-center w-5 h-5 rounded-md text-[10px] font-extrabold border " + cls + "\\">" + label + "</span>";
      }}

      function getIndexScoped(stocks) {{
        if (state.selectedIndex === "ALL") return stocks;
        return stocks.filter(function (s) {{
          return Array.isArray(s.indices) && s.indices.indexOf(state.selectedIndex) !== -1;
        }});
      }}

      function countComboMatches(marketStocks, keys) {{
        var scoped = getIndexScoped(marketStocks);
        return scoped.filter(function (s) {{
          for (var i = 0; i < keys.length; i++) {{
            var st = s.statuses ? s.statuses[keys[i]] : "NO_DATA";
            var ok = st === "PASS" || (state.includeWarn && st === "WARN");
            if (!ok) return false;
          }}
          return true;
        }}).length;
      }}

      function getFilteredStocks(marketStocks) {{
        var list = getIndexScoped(marketStocks).filter(function (s) {{
          if (state.filterMode === "PIPELINE") {{
            var stg = Number(state.stageFilter || 0);
            if (stg > 0) return (s.pipelineStage || 0) >= stg;
            return true;
          }}
          if (state.minCrowns > 0) {{
            if (state.includeWarn) {{
              var stObj = s.statuses || {{}};
              var cntW = 0;
              MASTER_KEYS.forEach(function (k) {{
                if (stObj[k] === "PASS" || stObj[k] === "WARN") cntW++;
              }});
              return cntW >= state.minCrowns;
            }}
            return (s.passCount || 0) >= state.minCrowns;
          }}
          var activeKeys = MASTER_KEYS.filter(function (k) {{ return Boolean(state.comboSelected[k]); }});
          if (activeKeys.length === 0) return true;
          if (state.comboLogic === "OR") {{
            return activeKeys.some(function (k) {{
              var st = s.statuses ? s.statuses[k] : "NO_DATA";
              return st === "PASS" || (state.includeWarn && st === "WARN");
            }});
          }}
          return activeKeys.every(function (k) {{
            var st = s.statuses ? s.statuses[k] : "NO_DATA";
            return st === "PASS" || (state.includeWarn && st === "WARN");
          }});
        }});
        var dir = state.sortDir === "asc" ? 1 : -1;
        var key = state.sortKey || "passCount";
        list.sort(function (a, b) {{
          if (key === "name") return String(a.name || "").localeCompare(String(b.name || "")) * dir;
          var va = isNum(a[key]) ? a[key] : (dir === 1 ? 1e15 : -1e15);
          var vb = isNum(b[key]) ? b[key] : (dir === 1 ? 1e15 : -1e15);
          if (va !== vb) return (va - vb) * dir;
          return ((b.passCount || 0) - (a.passCount || 0)) || ((b.rsRating || 0) - (a.rsRating || 0));
        }});
        return list;
      }}

      function renderGuidePanel() {{
        var html = [];
        html.push("<section class=\\"bg-[#131A2A] border border-emerald-500/35 rounded-2xl p-4 sm:p-5 space-y-3\\">");
        html.push("  <div class=\\"flex items-center justify-between gap-2\\"><h2 class=\\"text-sm sm:text-base font-extrabold text-white\\">⚙ 5대 투자 대가 엄격 검증 기준</h2><button type=\\"button\\" data-action=\\"close-guide\\" class=\\"px-2.5 py-1 rounded-lg text-xs font-bold bg-[#0B0F19] border border-[#1E293B] text-slate-300 hover:text-white\\">✕ 닫기</button></div>");
        html.push("  <div class=\\"grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 text-xs\\">");
        html.push("    <div class=\\"bg-[#0B0F19] border border-[#1E293B] rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold text-emerald-300\\">1. 윌리엄 오닐 (CAN SLIM)</div><div class=\\"text-slate-300\\">EPS ≥ 25% · 매출 ≥ 15% · ROE ≥ 17% · RS ≥ 80 · OCF 흑자</div></div>");
        html.push("    <div class=\\"bg-[#0B0F19] border border-[#1E293B] rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold text-amber-300\\">2. 피터 린치 (GARP)</div><div class=\\"text-slate-300\\">PER &gt; 0 · 배당포함 PEGY ≤ 1.0 · 부채비율 ≤ 80% · OCF 흑자</div></div>");
        html.push("    <div class=\\"bg-[#0B0F19] border border-[#1E293B] rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold text-blue-300\\">3. 마크 미너비니 (SEPA)</div><div class=\\"text-slate-300\\">트렌드 템플릿 8원칙 정배열 · 주간변동성 ≤ 6.5% · 월간 ≤ 9.5%</div></div>");
        html.push("    <div class=\\"bg-[#0B0F19] border border-[#1E293B] rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold text-rose-300\\">4. 제시 리버모어 (PIVOT)</div><div class=\\"text-slate-300\\">피벗 저항선 -2% ~ +10% 돌파 · 거래량 배수 ≥ 1.5x</div></div>");
        html.push("    <div class=\\"bg-[#0B0F19] border border-[#1E293B] rounded-xl p-3 space-y-1\\"><div class=\\"font-extrabold text-purple-300\\">5. 켄 피셔 (PSR)</div><div class=\\"text-slate-300\\">PSR ≤ 1.5배 · 200일선 추세 괴리 ≥ -10% · 부채비율 ≤ 80% · OCF 흑자</div></div>");
        html.push("  </div>");
        html.push("</section>");
        return html.join("\\n");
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
        var tk = String(stock.ticker || "");
        if (chartInstance) {{ try {{ chartInstance.remove(); }} catch (e) {{}} chartInstance = null; }}
        var res = await fetch("/api/backtest-candles?market=" + stock.market + "&ticker=" + encodeURIComponent(tk));
        var json = await res.json();
        var bars = (json && Array.isArray(json.bars)) ? json.bars : [];
        if (bars.length === 0) {{ box.textContent = "일봉 데이터를 불러오지 못했습니다."; return; }}
        box.textContent = "";
        var isKR = stock.market === "KR";
        var chart = window.LightweightCharts.createChart(box, {{
          autoSize: true,
          layout: {{ background: {{ type: "solid", color: "#0B0F19" }}, textColor: "#94A3B8", fontSize: 11 }},
          grid: {{ vertLines: {{ color: "rgba(30,41,59,0.6)" }}, horzLines: {{ color: "rgba(30,41,59,0.6)" }} }},
          rightPriceScale: {{ borderColor: "#1E293B" }},
          timeScale: {{ borderColor: "#1E293B" }},
          crosshair: {{ mode: 0 }},
          localization: {{
            locale: isKR ? "ko-KR" : "en-US",
            priceFormatter: function (p) {{ return isKR ? Math.round(p).toLocaleString("ko-KR") : "$" + p.toFixed(2); }}
          }}
        }});
        chartInstance = chart;
        var candle = chart.addCandlestickSeries({{
          upColor: isKR ? "#EF4444" : "#10B981",
          downColor: isKR ? "#3B82F6" : "#EF4444",
          borderUpColor: isKR ? "#EF4444" : "#10B981",
          borderDownColor: isKR ? "#3B82F6" : "#EF4444",
          wickUpColor: isKR ? "#EF4444" : "#10B981",
          wickDownColor: isKR ? "#3B82F6" : "#EF4444"
        }});
        candle.priceScale().applyOptions({{ scaleMargins: {{ top: 0.08, bottom: 0.22 }} }});
        candle.setData(bars.map(function (b) {{ return {{ time: b.date, open: b.open, high: b.high, low: b.low, close: b.close }}; }}));

        var vol = chart.addHistogramSeries({{ priceFormat: {{ type: "volume" }}, priceScaleId: "vol", lastValueVisible: false, priceLineVisible: false }});
        chart.priceScale("vol").applyOptions({{ scaleMargins: {{ top: 0.82, bottom: 0 }} }});
        vol.setData(bars.map(function (b) {{
          return {{ time: b.date, value: b.volume, color: b.close >= b.open ? "rgba(239,68,68,0.35)" : "rgba(59,130,246,0.35)" }};
        }}));

        var maDefs = [[50, "#FACC15"], [150, "#A855F7"], [200, "#22C55E"]];
        for (var m = 0; m < maDefs.length; m++) {{
          var line = chart.addLineSeries({{ color: maDefs[m][1], lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }});
          line.setData(calcSmaLine(bars, maDefs[m][0]));
        }}
        chart.timeScale().setVisibleLogicalRange({{ from: Math.max(0, bars.length - 220), to: bars.length + 3 }});
      }}

      function renderDetailView(stock) {{
        var evals = buildEvaluations(stock);
        var tvSym = (stock.market === "KR" ? "KRX:" : (stock.exchange + ":")) + stock.ticker;
        var tvExtUrl = "https://kr.tradingview.com/chart/?symbol=" + encodeURIComponent(tvSym);
        var finExtUrl = stock.market === "KR" ? ("https://finance.naver.com/item/main.naver?code=" + encodeURIComponent(stock.ticker)) : ("https://finance.yahoo.com/quote/" + encodeURIComponent(stock.ticker));
        var finExtLabel = stock.market === "KR" ? "네이버 증권 ↗" : "Yahoo Finance ↗";
        var html = [];
        html.push("<div class=\\"space-y-4\\">");
        html.push("  <div class=\\"flex flex-wrap items-center justify-between gap-3 bg-[#131A2A] border border-[#1E293B] rounded-2xl p-4 sm:p-5\\">");
        html.push("    <div class=\\"space-y-1\\">");
        html.push("      <div class=\\"flex flex-wrap items-center gap-2\\">");
        html.push("        <button type=\\"button\\" data-action=\\"back-to-list\\" class=\\"px-3 py-1 rounded-lg text-xs font-bold bg-[#0B0F19] border border-[#1E293B] text-slate-300 hover:text-white\\">← 목록으로</button>");
        html.push("        <span class=\\"px-2 py-0.5 rounded-md text-[11px] font-bold bg-blue-500/20 text-blue-300\\">" + esc(stock.market) + " · " + esc(stock.ticker) + "</span>");
        html.push("        <span class=\\"px-2 py-0.5 rounded-md text-[11px] font-bold bg-emerald-500/20 text-emerald-300\\">" + (stock.passCount || 0) + "/5 관왕</span>");
        html.push("        <span class=\\"px-2 py-0.5 rounded-md text-[10px] font-semibold bg-slate-800 text-amber-300\\">" + esc(stock.session || "LIVE") + "</span>");
        html.push("      </div>");
        html.push("      <h2 class=\\"text-xl sm:text-2xl font-extrabold text-white\\">" + esc(stock.name) + "</h2>");
        html.push("      <p class=\\"text-xs text-slate-400\\">" + esc(stock.sector || "보통주") + " · 실시간 재무 &amp; 시세 기준 " + esc(stock.fetchedAt || "") + "</p>");
        html.push("    </div>");
        html.push("    <div class=\\"flex items-center gap-4\\">");
        html.push("      <div class=\\"text-right tabular-nums\\">");
        html.push("        <div class=\\"text-2xl font-extrabold text-white\\">" + fmtPrice(stock.price, stock.market) + "</div>");
        html.push("        <div class=\\"text-xs font-bold " + (isNum(stock.changePct) && stock.changePct >= 0 ? "text-emerald-400" : "text-rose-400") + "\\">" + fmtPct(stock.changePct, true) + "</div>");
        html.push("      </div>");
        html.push("      <button type=\\"button\\" data-action=\\"open-stock-backtest\\" data-ticker=\\"" + esc(stock.ticker) + "\\" data-name=\\"" + esc(stock.name) + "\\" data-market=\\"" + esc(stock.market) + "\\" class=\\"px-3.5 py-2.5 rounded-xl text-xs font-bold bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-300\\">📊 일봉 백테스트</button>");
        html.push("    </div>");
        html.push("  </div>");

        html.push("  <div class=\\"grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-9 gap-2 text-xs tabular-nums\\">");
        html.push("    <div class=\\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\\"><div class=\\"text-[10px] text-slate-400\\">PER / PBR</div><div class=\\"font-bold text-white mt-0.5\\">" + (stock.per > 0 ? stock.per.toFixed(1) : "적자") + " / " + stock.pbr.toFixed(2) + "</div></div>");
        html.push("    <div class=\\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\\"><div class=\\"text-[10px] text-purple-300 font-bold\\">PSR (피셔)</div><div class=\\"font-bold text-purple-200 mt-0.5\\">" + stock.psr.toFixed(2) + "배</div></div>");
        html.push("    <div class=\\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\\"><div class=\\"text-[10px] text-slate-400\\">PEGY / 배당</div><div class=\\"font-bold text-white mt-0.5\\">" + (stock.pegy < 50 ? stock.pegy.toFixed(2) : "N/A") + " / " + fmtPct(stock.divYield, false) + "</div></div>");
        html.push("    <div class=\\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\\"><div class=\\"text-[10px] text-slate-400\\">ROE / 부채비율</div><div class=\\"font-bold text-white mt-0.5\\">" + fmtPct(stock.roe, false) + " / " + fmtPct(stock.debtRatio, false) + "</div></div>");
        html.push("    <div class=\\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\\"><div class=\\"text-[10px] text-slate-400\\">RS 상대강도</div><div class=\\"font-bold text-emerald-300 mt-0.5\\">" + Math.round(stock.rsRating) + "점</div></div>");
        html.push("    <div class=\\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\\"><div class=\\"text-[10px] text-slate-400\\">50일선</div><div class=\\"font-bold text-white mt-0.5\\">" + fmtPrice(stock.ma50, stock.market) + "</div></div>");
        html.push("    <div class=\\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\\"><div class=\\"text-[10px] text-slate-400\\">150일선</div><div class=\\"font-bold text-white mt-0.5\\">" + fmtPrice(stock.ma150, stock.market) + "</div></div>");
        html.push("    <div class=\\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\\"><div class=\\"text-[10px] text-slate-400\\">200일선</div><div class=\\"font-bold text-white mt-0.5\\">" + fmtPrice(stock.ma200, stock.market) + "</div></div>");
        html.push("    <div class=\\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-3\\"><div class=\\"text-[10px] text-slate-400\\">52주 고 / 저</div><div class=\\"font-bold text-white mt-0.5 truncate\\">" + fmtPrice(stock.high52w, stock.market) + " / " + fmtPrice(stock.low52w, stock.market) + "</div></div>");
        html.push("  </div>");

        html.push("  <section class=\\"bg-[#131A2A] border border-[#1E293B] rounded-2xl overflow-hidden\\">");
        html.push("    <div class=\\"px-4 py-3 border-b border-[#1E293B] flex flex-wrap items-center justify-between gap-2 text-xs\\">");
        html.push("      <div class=\\"flex items-center gap-2\\"><span class=\\"font-extrabold text-white\\">📈 일봉 차트 (FitValue 차트 엔진)</span><span class=\\"px-2 py-0.5 rounded bg-[#0B0F19] border border-[#1E293B] text-[11px] text-slate-300\\">" + esc(tvSym) + "</span></div>");
        html.push("      <div class=\\"flex items-center gap-2\\">");
        html.push("        <a href=\\"" + tvExtUrl + "\\" target=\\"_blank\\" rel=\\"noopener noreferrer\\" class=\\"px-2.5 py-1 rounded-lg bg-blue-500/15 hover:bg-blue-500/25 border border-blue-500/35 text-blue-300 font-bold\\">TradingView 크게 보기 ↗</a>");
        html.push("        <a href=\\"" + finExtUrl + "\\" target=\\"_blank\\" rel=\\"noopener noreferrer\\" class=\\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-300 font-bold\\">" + finExtLabel + "</a>");
        html.push("      </div>");
        html.push("    </div>");
        html.push("    <div class=\\"w-full h-[440px] bg-[#0B0F19] relative\\">");
        html.push("      <div class=\\"absolute top-2 left-3 z-10 flex gap-3 text-[11px] font-bold pointer-events-none\\"><span class=\\"text-yellow-400\\">━ 50일선</span><span class=\\"text-purple-400\\">━ 150일선</span><span class=\\"text-green-500\\">━ 200일선</span></div>");
        html.push("      <div id=\\"lw_chart_box\\" class=\\"w-full h-full flex items-center justify-center text-xs text-slate-400\\">일봉 차트 불러오는 중…</div>");
        html.push("    </div>");
        html.push("  </section>");

        html.push("  <div class=\\"grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4\\">");
        for (var ei = 0; ei < evals.length; ei++) {{
          var ev = evals[ei];
          var bdr = ev.status === "PASS" ? "border-l-emerald-500" : ev.status === "WARN" ? "border-l-amber-500" : "border-l-rose-500";
          html.push("    <article class=\\"bg-[#131A2A] border border-[#1E293B] border-l-4 " + bdr + " rounded-2xl p-5 space-y-3\\">");
          html.push("      <div class=\\"flex items-start justify-between gap-2\\"><div class=\\"flex items-center gap-3\\">" + getMasterAvatarSvg(ev.id, "w-11 h-11") + "<div><span class=\\"text-[11px] font-bold text-blue-300\\">" + ev.step + "단계 · " + esc(ev.role) + "</span><h3 class=\\"text-base font-extrabold text-white mt-0.5\\">" + esc(ev.master) + "</h3></div></div>" + renderStatusPill(ev.status) + "</div>");
          html.push("      <div class=\\"space-y-2 pt-1\\">");
          for (var ci = 0; ci < ev.checks.length; ci++) {{
            var chk = ev.checks[ci];
            var badge = chk.ok === true ? "<span class=\\"text-emerald-400 font-bold\\">✓</span>" : chk.ok === false ? "<span class=\\"text-rose-400 font-bold\\">✕</span>" : "<span class=\\"text-slate-500 font-bold\\">?</span>";
            html.push("        <div class=\\"flex items-center justify-between text-xs bg-[#0B0F19]/80 px-3 py-2 rounded-lg border border-white/5\\"><span class=\\"text-slate-300\\">" + esc(chk.label) + "</span><span class=\\"tabular-nums font-bold text-white flex items-center gap-2\\">" + esc(chk.val) + " " + badge + "</span></div>");
          }}
          html.push("      </div>");
          html.push("    </article>");
        }}
        html.push("  </div>");
        html.push("</div>");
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

        var krCount = state.stocksByMarket.KR.length;
        var usCount = state.stocksByMarket.US.length;
        var marketStocks = state.stocksByMarket[state.market] || [];
        var meta = state.metaByMarket[state.market];
        var indexScoped = getIndexScoped(marketStocks);
        var filtered = getFilteredStocks(marketStocks);

        var html = [];
        if (state.showGuide) html.push(renderGuidePanel());

        html.push("<section class=\\"flex flex-wrap items-center justify-between gap-3\\">");
        html.push("  <div class=\\"inline-flex p-1 rounded-2xl bg-[#131A2A] border border-[#1E293B]\\">");
        html.push("    <button type=\\"button\\" data-action=\\"set-market\\" data-market=\\"KR\\" class=\\"px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold transition-colors " + (state.market === "KR" ? "bg-blue-600 text-white shadow" : "text-slate-400 hover:text-slate-200") + "\\">KR 국내 보통주 (" + krCount.toLocaleString() + ")</button>");
        html.push("    <button type=\\"button\\" data-action=\\"set-market\\" data-market=\\"US\\" class=\\"px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold transition-colors " + (state.market === "US" ? "bg-emerald-500 text-[#0B0F19] shadow" : "text-slate-400 hover:text-slate-200") + "\\">US 미국 보통주 (" + usCount.toLocaleString() + ")</button>");
        html.push("  </div>");
        var idxOpts = state.market === "KR" ? [{{ k: "ALL", l: "전체" }}, {{ k: "KOSPI", l: "코스피" }}, {{ k: "KOSDAQ", l: "코스닥" }}] : [{{ k: "ALL", l: "전체" }}, {{ k: "NASDAQ", l: "나스닥" }}, {{ k: "SP500", l: "S&P 500" }}, {{ k: "NYSE", l: "NYSE" }}];
        html.push("  <div class=\\"flex items-center gap-1.5\\">");
        for (var ii = 0; ii < idxOpts.length; ii++) {{
          var io = idxOpts[ii];
          html.push("    <button type=\\"button\\" data-action=\\"set-index\\" data-index=\\"" + io.k + "\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold border " + (state.selectedIndex === io.k ? "bg-white text-[#0B0F19] border-white" : "bg-[#131A2A] text-slate-300 border-[#1E293B] hover:border-slate-600") + "\\">" + io.l + "</button>");
        }}
        html.push("  </div>");
        html.push("</section>");

        var topPicks = indexScoped.filter(function(x) {{ return (x.passCount || 0) >= 3; }}).slice(0, 7);
        if (topPicks.length > 0) {{
          html.push("<section class=\\"bg-[#131A2A] border border-[#1E293B] rounded-2xl px-4 py-3 flex flex-wrap items-center justify-between gap-2\\">");
          html.push("  <div class=\\"flex flex-wrap items-center gap-2\\"><span class=\\"text-xs font-extrabold text-white\\">🔥 오늘의 3·4·5관왕 주도 포착:</span>");
          for (var tp = 0; tp < topPicks.length; tp++) {{
            html.push("    <button type=\\"button\\" data-action=\\"select-stock\\" data-id=\\"" + esc(topPicks[tp].id) + "\\" class=\\"px-2.5 py-1 rounded-lg text-xs font-bold bg-emerald-500/15 border border-emerald-500/35 text-emerald-200 hover:bg-emerald-500/25\\">" + esc(topPicks[tp].name) + " (" + topPicks[tp].passCount + "/5)</button>");
          }}
          html.push("  </div>");
          html.push("  <div class=\\"text-[11px] text-slate-400\\">" + esc((meta && meta.source) || "") + " · " + esc((meta && meta.updatedAt) || "") + "</div>");
          html.push("</section>");
        }}

        var cOneil = countComboMatches(marketStocks, ["oneil"]);
        var cLynch = countComboMatches(marketStocks, ["lynch"]);
        var cMin = countComboMatches(marketStocks, ["minervini"]);
        var cLiv = countComboMatches(marketStocks, ["livermore"]);
        var cFish = countComboMatches(marketStocks, ["fisher"]);
        var cCrown2 = indexScoped.filter(function (s) {{ return (s.passCount || 0) >= 2; }}).length;
        var cCrown3 = indexScoped.filter(function (s) {{ return (s.passCount || 0) >= 3; }}).length;
        var cCrown4 = indexScoped.filter(function (s) {{ return (s.passCount || 0) >= 4; }}).length;
        var cCrown5 = indexScoped.filter(function (s) {{ return (s.passCount || 0) >= 5; }}).length;

        html.push("<section class=\\"bg-[#131A2A] border border-[#1E293B] rounded-2xl p-4 sm:p-5 space-y-4\\">");
        html.push("  <div class=\\"flex flex-wrap items-center justify-between gap-2\\">");
        html.push("    <div class=\\"flex flex-wrap items-center gap-2\\">");
        html.push("      <div class=\\"inline-flex p-1 rounded-xl bg-[#0B0F19] border border-[#1E293B]\\">");
        html.push("        <button type=\\"button\\" data-action=\\"set-filter-mode\\" data-mode=\\"COMBO\\" class=\\"px-3 py-1.5 rounded-lg text-xs font-bold " + (state.filterMode === "COMBO" ? "bg-emerald-500 text-[#0B0F19]" : "text-slate-400 hover:text-slate-200") + "\\">자유 조합 (멀티 선택)</button>");
        html.push("        <button type=\\"button\\" data-action=\\"set-filter-mode\\" data-mode=\\"PIPELINE\\" class=\\"px-3 py-1.5 rounded-lg text-xs font-bold " + (state.filterMode === "PIPELINE" ? "bg-blue-500 text-white" : "text-slate-400 hover:text-slate-200") + "\\">순차 파이프라인 (1→5단계)</button>");
        html.push("      </div>");
        if (state.filterMode === "COMBO") {{
          html.push("      <div class=\\"inline-flex p-1 rounded-xl bg-[#0B0F19] border border-[#1E293B]\\">");
          html.push("        <button type=\\"button\\" data-action=\\"set-combo-logic\\" data-logic=\\"AND\\" class=\\"px-2.5 py-1 rounded-lg text-[11px] font-bold " + (state.comboLogic === "AND" ? "bg-blue-600 text-white" : "text-slate-400 hover:text-slate-200") + "\\">AND 모두충족</button>");
          html.push("        <button type=\\"button\\" data-action=\\"set-combo-logic\\" data-logic=\\"OR\\" class=\\"px-2.5 py-1 rounded-lg text-[11px] font-bold " + (state.comboLogic === "OR" ? "bg-amber-500 text-[#0B0F19]" : "text-slate-400 hover:text-slate-200") + "\\">OR 하나이상</button>");
          html.push("      </div>");
        }}
        html.push("      <button type=\\"button\\" data-action=\\"toggle-warn-btn\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold border " + (state.includeWarn ? "bg-amber-500/20 text-amber-300 border-amber-500/40" : "bg-[#0B0F19] text-slate-400 border-[#1E293B]") + "\\">▲ 주의(임박) 포함</button>");
        html.push("      <button type=\\"button\\" data-action=\\"reset-universe\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold bg-[#0B0F19] hover:bg-slate-800 text-slate-200 border border-[#1E293B]\\">전체 보기</button>");
        html.push("    </div>");
        html.push("    <span class=\\"px-2.5 py-1 rounded-lg bg-emerald-500/10 text-emerald-300 border border-emerald-500/30 font-semibold text-[11px]\\">보통주 전용 + 전종목 실시간 티커 검색 지원</span>");
        html.push("  </div>");

        var cards = [
          {{ k: "oneil", step: "1단계 · CAN SLIM", name: "윌리엄 오닐", sub: "실적이 폭발하는 시장 최강 주도주", rule: "EPS≥25% · 매출≥15% · ROE≥17% · RS≥80", cnt: cOneil, pipeStage: "1", ring: "ring-emerald-400 border-emerald-500/60 bg-emerald-950/35", badge: "text-emerald-300" }},
          {{ k: "lynch", step: "2단계 · GARP", name: "피터 린치", sub: "망하지 않고 성장 대비 싼 알짜 기업", rule: "PEGY≤1.0 · 부채비율≤80%", cnt: cLynch, pipeStage: "2", ring: "ring-amber-400 border-amber-500/60 bg-amber-950/35", badge: "text-amber-300" }},
          {{ k: "minervini", step: "3단계 · SEPA", name: "마크 미너비니", sub: "매집 완료 2단계 상승 초입주", rule: "50>150>200 정배열 · VCP 수렴", cnt: cMin, pipeStage: "3", ring: "ring-blue-400 border-blue-500/60 bg-blue-950/35", badge: "text-blue-300" }},
          {{ k: "livermore", step: "4단계 · PIVOT", name: "제시 리버모어", sub: "피벗 저항선 거래량 돌파주", rule: "피벗 -2~+10% · 거래량≥1.5x", cnt: cLiv, pipeStage: "4", ring: "ring-rose-400 border-rose-500/60 bg-rose-950/35", badge: "text-rose-300" }},
          {{ k: "fisher", step: "5단계 · PSR", name: "켄 피셔", sub: "매출 대비 저평가 슈퍼스톡 가치추세주", rule: "PSR≤1.5배 · 200일선≥-10% · OCF 흑자", cnt: cFish, pipeStage: "5", ring: "ring-purple-400 border-purple-500/60 bg-purple-950/35", badge: "text-purple-300" }}
        ];
        var isUniActive = state.filterMode === "COMBO"
          ? (!state.comboSelected.oneil && !state.comboSelected.lynch && !state.comboSelected.minervini && !state.comboSelected.livermore && !state.comboSelected.fisher && state.minCrowns === 0)
          : state.stageFilter === "ALL";

        html.push("  <div class=\\"grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5\\">");
        html.push("    <button type=\\"button\\" data-action=\\"reset-universe\\" class=\\"text-left rounded-xl p-3.5 border transition-all flex flex-col justify-between " + (isUniActive ? "ring-2 ring-emerald-400 border-emerald-500/60 bg-emerald-950/25" : "bg-[#0B0F19]/85 border-[#1E293B] hover:border-slate-600") + "\\">");
        html.push("      <div><span class=\\"text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-800 text-emerald-300\\">전종목 UNIVERSE</span><div class=\\"text-sm font-extrabold text-white mt-2\\">" + (state.market === "KR" ? "코스피·코스닥 보통주" : "미국 나스닥·S&amp;P 보통주") + "</div><div class=\\"text-[11px] text-slate-400 mt-0.5\\">실시간 재무 + 시세 연동</div></div>");
        html.push("      <div class=\\"mt-3 pt-2 border-t border-white/5 flex items-baseline justify-between tabular-nums\\"><span class=\\"text-[11px] text-slate-500\\">보통주 대상</span><span class=\\"text-xl font-extrabold text-white\\">" + indexScoped.length.toLocaleString() + "<span class=\\"text-xs font-normal text-slate-400 ml-0.5\\">개</span></span></div>");
        html.push("    </button>");

        for (var ci = 0; ci < cards.length; ci++) {{
          var c = cards[ci];
          var isCardActive = state.filterMode === "COMBO" ? state.comboSelected[c.k] : state.stageFilter === c.pipeStage;
          var pipeCnt = indexScoped.filter(function (s) {{ return (s.pipelineStage || 0) >= Number(c.pipeStage); }}).length;
          var displayCnt = state.filterMode === "COMBO" ? c.cnt : pipeCnt;
          var actionAttr = state.filterMode === "COMBO" ? ("data-action=\\"toggle-combo\\" data-key=\\"" + c.k + "\\"") : ("data-action=\\"set-stage\\" data-stage=\\"" + c.pipeStage + "\\"");
          html.push("    <button type=\\"button\\" " + actionAttr + " class=\\"text-left rounded-xl p-3.5 border transition-all flex flex-col justify-between " + (isCardActive ? ("ring-2 " + c.ring) : "bg-[#0B0F19]/85 border-[#1E293B] hover:border-slate-600") + "\\">");
          html.push("      <div><div class=\\"flex items-center gap-2\\">" + getMasterAvatarSvg(c.k, "w-9 h-9") + "<div class=\\"min-w-0 flex-1\\"><div class=\\"flex items-center justify-between gap-1\\"><span class=\\"text-[10px] font-bold " + c.badge + "\\">" + c.step + "</span><span class=\\"text-[10px] font-bold " + (isCardActive ? "text-emerald-300" : "text-slate-500") + "\\">" + (isCardActive ? "✓" : "□") + "</span></div><div class=\\"text-sm font-extrabold text-white truncate\\">" + c.name + "</div></div></div><div class=\\"text-[11px] text-slate-300 mt-2 leading-snug\\">" + c.sub + "</div><div class=\\"text-[10px] text-slate-500 mt-1\\">" + c.rule + "</div></div>");
          html.push("      <div class=\\"mt-2.5 pt-2 border-t border-white/5 flex items-baseline justify-between tabular-nums\\"><span class=\\"text-[11px] text-slate-500\\">" + (state.filterMode === "COMBO" ? "단독 통과" : "누적 통과") + "</span><span class=\\"text-lg font-extrabold text-white\\">" + displayCnt.toLocaleString() + "<span class=\\"text-xs font-normal text-slate-400 ml-0.5\\">개</span></span></div>");
          html.push("    </button>");
        }}
        html.push("  </div>");

        if (state.filterMode === "COMBO") {{
          var pLF = countComboMatches(marketStocks, ["lynch", "fisher"]);
          var pOF = countComboMatches(marketStocks, ["oneil", "fisher"]);
          var pOR = countComboMatches(marketStocks, ["oneil", "livermore"]);
          var pOL = countComboMatches(marketStocks, ["oneil", "lynch"]);
          html.push("  <div class=\\"flex flex-wrap items-center gap-1.5 pt-1 text-[11px]\\">");
          html.push("    <span class=\\"text-slate-500 font-bold mr-1\\">원클릭 프리셋:</span>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"\\" data-min=\\"5\\" class=\\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-purple-500/40 text-purple-300 font-bold\\">👑 5관왕 (" + cCrown5 + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"\\" data-min=\\"4\\" class=\\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-emerald-500/35 text-emerald-300 font-bold\\">🏆 4관왕↑ (" + cCrown4 + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"\\" data-min=\\"3\\" class=\\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-200 font-bold\\">🔥 3관왕↑ (" + cCrown3 + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"\\" data-min=\\"2\\" class=\\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-200 font-bold\\">✨ 2관왕↑ (" + cCrown2 + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"lynch,fisher\\" data-min=\\"0\\" class=\\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-purple-500/30 text-purple-200\\">🟣 린치+피셔 (" + pLF + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"oneil,fisher\\" data-min=\\"0\\" class=\\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-300\\">⚡ 오닐+피셔 (" + pOF + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"oneil,livermore\\" data-min=\\"0\\" class=\\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-300\\">🔥 오닐+리버모어 (" + pOR + ")</button>");
          html.push("    <button type=\\"button\\" data-action=\\"apply-preset\\" data-keys=\\"oneil,lynch\\" data-min=\\"0\\" class=\\"px-2.5 py-1 rounded-lg bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-300\\">💎 오닐+린치 (" + pOL + ")</button>");
          html.push("  </div>");
        }}
        html.push("</section>");

        html.push("<section class=\\"bg-[#131A2A] border border-[#1E293B] rounded-2xl overflow-hidden\\">");
        html.push("  <div class=\\"px-4 py-3 border-b border-[#1E293B] flex flex-wrap items-center justify-between gap-2 text-xs\\">");
        html.push("    <div class=\\"font-bold text-white\\">검색 결과 <span class=\\"text-emerald-400 tabular-nums\\">" + filtered.length.toLocaleString() + "</span>개 보통주</div>");
        html.push("    <div class=\\"text-slate-400\\">종목을 클릭하면 5대 대가 정밀 진단 리포트와 차트가 열립니다.</div>");
        html.push("  </div>");
        var slice = filtered.slice(0, state.visibleLimit);
        html.push("  <div class=\\"overflow-x-auto\\">");
        html.push("    <table class=\\"w-full text-left border-collapse text-xs\\">");
        html.push("      <thead class=\\"bg-[#0B0F19]/90 text-slate-400 border-b border-[#1E293B]\\">");
        html.push("        <tr>");
        html.push("          <th class=\\"px-4 py-3 cursor-pointer hover:text-white\\" data-action=\\"sort\\" data-key=\\"name\\">종목</th>");
        html.push("          <th class=\\"px-3 py-3 text-right cursor-pointer hover:text-white\\" data-action=\\"sort\\" data-key=\\"price\\">현재가</th>");
        html.push("          <th class=\\"px-3 py-3 text-center cursor-pointer hover:text-white\\" data-action=\\"sort\\" data-key=\\"passCount\\">5대 대가 (오·린·미·리·피)</th>");
        html.push("          <th class=\\"px-3 py-3 text-right cursor-pointer hover:text-white\\" data-action=\\"sort\\" data-key=\\"rsRating\\">RS</th>");
        html.push("          <th class=\\"px-3 py-3 text-right cursor-pointer hover:text-white\\" data-action=\\"sort\\" data-key=\\"per\\">PER</th>");
        html.push("          <th class=\\"px-3 py-3 text-right cursor-pointer hover:text-white\\" data-action=\\"sort\\" data-key=\\"pegy\\">PEGY</th>");
        html.push("          <th class=\\"px-3 py-3 text-right cursor-pointer hover:text-white text-purple-300\\" data-action=\\"sort\\" data-key=\\"psr\\">PSR</th>");
        html.push("          <th class=\\"px-3 py-3 text-right cursor-pointer hover:text-white\\" data-action=\\"sort\\" data-key=\\"debtRatio\\">부채비율</th>");
        html.push("          <th class=\\"px-3 py-3 text-right cursor-pointer hover:text-white\\" data-action=\\"sort\\" data-key=\\"pivotGapPct\\">피벗/거래량</th>");
        html.push("          <th class=\\"px-3 py-3 text-center\\">도구</th>");
        html.push("        </tr>");
        html.push("      </thead>");
        html.push("      <tbody class=\\"divide-y divide-[#1E293B]/70\\">");
        for (var ri = 0; ri < slice.length; ri++) {{
          var s = slice[ri];
          var chgCls = isNum(s.changePct) && s.changePct >= 0 ? "text-emerald-400" : "text-rose-400";
          var st = s.statuses || {{}};
          var nxtTag = (s.session && s.session.indexOf("NXT") !== -1) ? "<span class=\\"ml-1 px-1.5 py-0.2 rounded bg-amber-500/20 text-amber-300 text-[9px] font-bold\\">NXT</span>" : "";
          html.push("        <tr class=\\"hover:bg-slate-800/40 transition-colors cursor-pointer\\" data-action=\\"select-stock\\" data-id=\\"" + esc(s.id) + "\\">");
          html.push("          <td class=\\"px-4 py-3\\"><div class=\\"font-bold text-white\\">" + esc(s.name) + nxtTag + "</div><div class=\\"text-[11px] text-slate-400\\">" + esc(s.ticker) + (s.indices && s.indices.length ? (" · " + esc(s.indices[0])) : "") + "</div></td>");
          html.push("          <td class=\\"px-3 py-3 text-right tabular-nums\\"><div class=\\"font-bold text-white\\">" + fmtPrice(s.price, s.market) + "</div><div class=\\"text-[11px] font-semibold " + chgCls + "\\">" + fmtPct(s.changePct, true) + "</div></td>");
          html.push("          <td class=\\"px-3 py-3 text-center\\"><div class=\\"inline-flex items-center gap-1\\">" + renderMiniDot(st.oneil, "오") + renderMiniDot(st.lynch, "린") + renderMiniDot(st.minervini, "미") + renderMiniDot(st.livermore, "리") + renderMiniDot(st.fisher, "피") + "<span class=\\"ml-1 font-extrabold tabular-nums " + ((s.passCount || 0) >= 3 ? "text-emerald-300" : "text-slate-300") + "\\">" + (s.passCount || 0) + "/5</span></div></td>");
          html.push("          <td class=\\"px-3 py-3 text-right tabular-nums font-bold " + (isNum(s.rsRating) && s.rsRating >= 80 ? "text-emerald-300" : "text-slate-300") + "\\">" + Math.round(s.rsRating) + "</td>");
          html.push("          <td class=\\"px-3 py-3 text-right tabular-nums font-bold text-slate-200\\">" + (s.per > 0 ? s.per.toFixed(1) : "N/A") + "</td>");
          html.push("          <td class=\\"px-3 py-3 text-right tabular-nums\\">" + (s.pegy < 50 ? s.pegy.toFixed(2) : "N/A") + "</td>");
          html.push("          <td class=\\"px-3 py-3 text-right tabular-nums font-bold " + (s.psr > 0 && s.psr <= 1.5 ? "text-purple-300" : "text-slate-400") + "\\">" + (s.psr > 0 ? s.psr.toFixed(2) : "N/A") + "</td>");
          html.push("          <td class=\\"px-3 py-3 text-right tabular-nums\\">" + fmtPct(s.debtRatio, false) + "</td>");
          html.push("          <td class=\\"px-3 py-3 text-right tabular-nums\\"><div>" + fmtPct(s.pivotGapPct, true) + "</div><div class=\\"text-[10px] text-slate-400\\">" + s.volRatio.toFixed(1) + "x</div></td>");
          html.push("          <td class=\\"px-3 py-3 text-center\\"><button type=\\"button\\" data-action=\\"open-stock-backtest\\" data-ticker=\\"" + esc(s.ticker) + "\\" data-name=\\"" + esc(s.name) + "\\" data-market=\\"" + esc(s.market) + "\\" class=\\"px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-300 text-[11px] font-bold\\">백테스트</button></td>");
          html.push("        </tr>");
        }}
        html.push("      </tbody>");
        html.push("    </table>");
        html.push("  </div>");
        html.push("</section>");
        root.innerHTML = html.join("\\n");
      }}

      async function loadMarket(market, fresh) {{
        state.loading = true;
        renderMain();
        var res = await fetch("/api/all-stocks?market=" + encodeURIComponent(market));
        var json = await res.json();
        state.stocksByMarket[market] = json.verifiedDb.stocks;
        state.metaByMarket[market] = {{ updatedAt: json.verifiedDb.updatedAt, source: json.source }};
        state.loading = false;
        renderMain();
      }}

      function renderSearchDropdown(q) {{
        var dd = document.getElementById("search-dropdown");
        if (!dd) return;
        var rawQ = String(q || "").trim();
        var query = rawQ.toUpperCase();
        if (!query) {{ dd.classList.add("hidden"); dd.innerHTML = ""; return; }}
        var aliases = window.__MS_DATA__.ALIASES || {{}};
        var aliasTicker = aliases[rawQ.replace(/\\s+/g, "").toLowerCase()] || "";
        var all = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
        var hits = all.filter(function (s) {{
          return s.ticker.toUpperCase().indexOf(query) !== -1 ||
                 s.name.toUpperCase().indexOf(query) !== -1 ||
                 (aliasTicker && s.ticker.toUpperCase() === aliasTicker);
        }}).slice(0, 8);

        var rowsHtml = hits.map(function (s) {{
          return "<button type=\\"button\\" data-action=\\"pick-search\\" data-id=\\"" + esc(s.id) + "\\" class=\\"w-full px-4 py-2.5 text-left text-xs hover:bg-slate-800 flex items-center justify-between border-b border-[#1E293B]\\"><span><strong class=\\"text-white\\">" + esc(s.name) + "</strong> <span class=\\"text-slate-400 ml-1\\">" + esc(s.ticker) + " · " + esc(s.market) + "</span></span><span class=\\"text-emerald-300 font-bold\\">" + (s.passCount || 0) + "/5관왕</span></button>";
        }});

        rowsHtml.push("<button type=\\"button\\" data-action=\\"live-lookup\\" data-q=\\"" + esc(rawQ) + "\\" class=\\"w-full px-4 py-2.5 text-left text-xs bg-emerald-950/30 hover:bg-emerald-900/40 text-emerald-300 font-bold flex items-center justify-between\\"><span>🌐 '" + esc(rawQ) + "' 미국·한국 전종목 실시간 데이터 조회 및 5대 대가 정밀진단 실행</span><span>Enter ↵</span></button>");

        dd.innerHTML = rowsHtml.join("");
        dd.classList.remove("hidden");
      }}

      function triggerLiveLookup(rawQ) {{
        var q = String(rawQ || "").trim();
        if (!q) return;
        var mainRoot = document.getElementById("main-root");
        if (mainRoot) {{
          mainRoot.innerHTML = "<div class=\\"p-12 text-center bg-[#131A2A] border border-emerald-500/40 rounded-2xl text-sm text-emerald-300 font-bold\\">⏳ '" + esc(q) + "' 실시간 시세 및 재무 데이터를 불러오는 중입니다...</div>";
        }}
        try {{
          var targetWin = window.top || window.parent || window;
          var targetUrl = new URL(targetWin.location.href);
          targetUrl.searchParams.set("lookup", q);
          targetWin.location.href = targetUrl.toString();
        }} catch (e) {{
          window.open("?lookup=" + encodeURIComponent(q), "_top");
        }}
      }}

      function handleSearchSubmit() {{
        var inp = document.getElementById("global-search-input");
        var q = inp ? inp.value.trim() : "";
        if (!q) return;
        var dd = document.getElementById("search-dropdown");
        if (dd) dd.classList.add("hidden");
        var aliases = window.__MS_DATA__.ALIASES || {{}};
        var aliasTicker = aliases[q.replace(/\\s+/g, "").toLowerCase()] || "";
        var all = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
        var up = q.toUpperCase();
        var local = all.find(function (s) {{
          return s.ticker.toUpperCase() === up ||
                 (aliasTicker && s.ticker.toUpperCase() === aliasTicker) ||
                 s.name.toUpperCase().indexOf(up) !== -1;
        }});
        if (local) {{
          state.selectedStock = local;
          renderMain();
        }} else {{
          triggerLiveLookup(q);
        }}
      }}

      // 5대 투자대가 백테스터 엔진
      var MASTER_BT_SPECS = [
        {{ id: "oneil", name: "윌리엄 오닐", tag: "CAN SLIM · 역피라미드", buyRule: "매수: 12.5% 진입 → +2.5%시 +7.5% → +5%시 +5% (최대 25%)", sellRule: "청산: -8% 손절 · +25% 익절 (3주내 +20%시 8주 보유 후 50일선)", ring: "border-emerald-500/80 ring-2 ring-emerald-400/60 bg-emerald-950/20", badgeCls: "text-emerald-300" }},
        {{ id: "lynch", name: "피터 린치", tag: "GARP · 확신 분할", buyRule: "매수: 15% 진입 → 200일선 위 -5% 눌림/또는 +8%시 +10% (최대 25%)", sellRule: "청산: 기계적 % 손절 없음 · 200일 장기 추세선 이탈까지 보유", ring: "border-amber-500/80 ring-2 ring-amber-400/60 bg-amber-950/20", badgeCls: "text-amber-300" }},
        {{ id: "minervini", name: "마크 미너비니", tag: "SEPA · 2단 파일럿", buyRule: "매수: 12.5% 파일럿 진입 → +4% 상승 확인 시 +12.5% 불타기 (최대 25%)", sellRule: "청산: -7% 타이트 손절 · +15%시 본절(0%) 보호 · 20일선 이탈", ring: "border-blue-500/80 ring-2 ring-blue-400/60 bg-blue-950/20", badgeCls: "text-blue-300" }},
        {{ id: "livermore", name: "제시 리버모어", tag: "원전 3단 프로빙", buyRule: "매수: 5% 정찰병 → +3%시 +10% → +7%시 +10% 불타기 (최대 25%)", sellRule: "청산: -10% 엄격 손절 · 고점 원데이 리버설 또는 50일선 이탈", ring: "border-rose-500/80 ring-2 ring-rose-400/60 bg-rose-950/20", badgeCls: "text-rose-300" }},
        {{ id: "fisher", name: "켄 피셔", tag: "PSR · 슈퍼스톡 가치추세", buyRule: "매수: 200일선 위 50일선 돌파 20% 진입 → +10% 상승 시 +10% 추가 (최대 30%)", sellRule: "청산: 200일 장기 추세선 이탈 또는 목표 수익률 +45% 도달 시 청산", ring: "border-purple-500/80 ring-2 ring-purple-400/60 bg-purple-950/20", badgeCls: "text-purple-300" }}
      ];

      var BT_STRATEGY_LIST = [
        {{ key: "CROWN3", label: "3관왕 이상 (자유조합)" }},
        {{ key: "CROWN2", label: "2관왕 이상 (자유조합)" }},
        {{ key: "FISHER_PASS", label: "켄 피셔 PSR 통과 종목군" }},
        {{ key: "LYNCH_FISHER", label: "린치 + 켄 피셔 동시 통과" }},
        {{ key: "PIPE3", label: "1·2·3단계 순차 통과 (오닐+린치+미너비니)" }},
        {{ key: "CURRENT", label: "현재 화면 필터 종목" }}
      ];

      function getBacktestStrategyStocks(market, strategyKey) {{
        var base = state.stocksByMarket[market] || [];
        var list = [];
        if (strategyKey === "PIPE3") list = base.filter(function (s) {{ return (s.pipelineStage || 0) >= 3; }});
        else if (strategyKey === "CROWN3") list = base.filter(function (s) {{ return (s.passCount || 0) >= 3; }});
        else if (strategyKey === "CROWN2") list = base.filter(function (s) {{ return (s.passCount || 0) >= 2; }});
        else if (strategyKey === "FISHER_PASS") list = base.filter(function (s) {{ return s.statuses && s.statuses.fisher === "PASS"; }});
        else if (strategyKey === "LYNCH_FISHER") list = base.filter(function (s) {{ return s.statuses && s.statuses.lynch === "PASS" && s.statuses.fisher === "PASS"; }});
        else list = market === state.market ? getFilteredStocks(base) : base.slice();
        list.sort(function (a, b) {{ return ((b.passCount || 0) - (a.passCount || 0)) || ((b.rsRating || 0) - (a.rsRating || 0)); }});
        return list;
      }}

      function calcSmaAt(bars, idx, period) {{
        if (idx < period - 1) return null;
        var sum = 0;
        for (var i = idx - period + 1; i <= idx; i++) sum += bars[i].close;
        return sum / period;
      }}
      function calcAvgVolAt(bars, idx, period) {{
        if (idx < period) return null;
        var sum = 0;
        for (var i = idx - period; i < idx; i++) sum += (bars[i].volume || 0);
        return sum / period;
      }}
      function calcPrevHighAt(bars, idx, period) {{
        if (idx < period) return null;
        var hi = 0;
        for (var i = idx - period; i < idx; i++) if (bars[i].high > hi) hi = bars[i].high;
        return hi;
      }}
      function getTestStartDate(lastDate) {{
        var d = new Date(String(lastDate) + "T00:00:00Z");
        if (isNaN(d.getTime())) return "";
        d.setUTCFullYear(d.getUTCFullYear() - 3);
        return d.toISOString().slice(0, 10);
      }}
      function getSimStartIdx(bars, testStartDate) {{
        var idx = bars.length > 210 ? 200 : 55;
        while (idx < bars.length && testStartDate && bars[idx].date < testStartDate) idx++;
        return idx;
      }}

      function simulateMasterOnBars(masterId, stockInfo, bars, testStartDate) {{
        var trades = [];
        if (!Array.isArray(bars) || bars.length < 30) return trades;
        var startIdx = getSimStartIdx(bars, testStartDate);
        if (startIdx >= bars.length - 5) startIdx = Math.min(20, Math.floor(bars.length / 3));
        var pos = null, cooldownUntil = -1;
        function addFill(i, w) {{
          var px = bars[i].close;
          pos.avgPrice = (pos.avgPrice * pos.weight + px * w) / (pos.weight + w);
          pos.weight += w;
          pos.fills.push({{ date: bars[i].date, price: px, w: w }});
        }}
        function closePos(i, px, reason) {{
          trades.push({{ ticker: stockInfo.ticker, name: stockInfo.name, entryDate: pos.entryDate, exitDate: bars[i].date, exitPx: px, fills: pos.fills, planWeight: pos.weight, reason: reason, open: false }});
          pos = null; cooldownUntil = i + 5;
        }}
        function stopPx(bar, px) {{ return isNum(bar.open) && bar.open > 0 ? Math.min(px, bar.open) : px; }}
        function targetPx(bar, px) {{ return isNum(bar.open) && bar.open > 0 ? Math.max(px, bar.open) : px; }}

        for (var i = startIdx; i < bars.length; i++) {{
          var bar = bars[i];
          var sma20 = calcSmaAt(bars, i, 20);
          var sma50 = calcSmaAt(bars, i, 50);
          var sma200 = calcSmaAt(bars, i, 200);
          var avgVol20 = calcAvgVolAt(bars, i, 20);
          var prevHigh20 = calcPrevHighAt(bars, i, 20);
          var close = bar.close;

          if (!pos) {{
            if (i < cooldownUntil) continue;
            var aboveTrend = sma50 !== null && close > sma50 && (sma200 === null || close > sma200);
            if (!aboveTrend) continue;
            var isBreakout = prevHigh20 !== null && close >= prevHigh20 * 0.995;
            var volSurge = avgVol20 !== null && avgVol20 > 0 ? (bar.volume >= avgVol20 * 1.25) : true;
            var initW = 0;
            if (masterId === "lynch") {{
              if (close > sma50 && isBreakout) initW = 0.15;
            }} else if (masterId === "fisher") {{
              if (close > sma50) initW = 0.20;
            }} else if (isBreakout && volSurge) {{
              initW = masterId === "livermore" ? 0.05 : 0.125;
            }}
            if (initW > 0) pos = {{ entryIdx: i, entryDate: bar.date, avgPrice: close, weight: initW, stage: 1, peak: close, added: false, hold8w: false, beProtect: false, fills: [{{ date: bar.date, price: close, w: initW }}] }};
            continue;
          }}
          if (bar.high > pos.peak) pos.peak = bar.high;
          var heldDays = i - pos.entryIdx;
          var currRet = (close - pos.avgPrice) / pos.avgPrice;
          var lowRet = (bar.low - pos.avgPrice) / pos.avgPrice;
          var highRet = (bar.high - pos.avgPrice) / pos.avgPrice;

          if (masterId === "oneil") {{
            if (heldDays <= 15 && highRet >= 0.20) pos.hold8w = true;
            if (lowRet <= -0.08) {{ closePos(i, stopPx(bar, pos.avgPrice * 0.92), "-8% 손절"); continue; }}
            if (!pos.hold8w && highRet >= 0.25) {{ closePos(i, targetPx(bar, pos.avgPrice * 1.25), "+25% 목표익절"); continue; }}
            if (pos.hold8w && heldDays >= 40 && sma50 !== null && close < sma50) {{ closePos(i, close, "8주보유 후 50일선 이탈"); continue; }}
            if (pos.stage === 1 && currRet >= 0.025) {{ addFill(i, 0.075); pos.stage = 2; }}
            else if (pos.stage === 2 && currRet >= 0.05) {{ addFill(i, 0.05); pos.stage = 3; }}
          }} else if (masterId === "lynch") {{
            if (sma200 !== null && close < sma200 && heldDays >= 5) {{ closePos(i, close, "200일선 이탈"); continue; }}
            if (!pos.added && (currRet <= -0.05 || currRet >= 0.08)) {{ addFill(i, 0.10); pos.added = true; }}
          }} else if (masterId === "fisher") {{
            if (highRet >= 0.45) {{ closePos(i, targetPx(bar, pos.avgPrice * 1.45), "+45% 슈퍼스톡 익절"); continue; }}
            if (sma200 !== null && close < sma200 * 0.95 && heldDays >= 10) {{ closePos(i, close, "200일 추세선 이탈"); continue; }}
            if (!pos.added && currRet >= 0.10) {{ addFill(i, 0.10); pos.added = true; }}
          }} else if (masterId === "minervini") {{
            if (highRet >= 0.15) pos.beProtect = true;
            if (lowRet <= -0.07) {{ closePos(i, stopPx(bar, pos.avgPrice * 0.93), "-7% 손절"); continue; }}
            if (pos.beProtect && lowRet <= 0) {{ closePos(i, stopPx(bar, pos.avgPrice), "본절(0%) 보호"); continue; }}
            if (heldDays >= 5 && sma20 !== null && close < sma20) {{ closePos(i, close, "20일선 이탈"); continue; }}
            if (pos.stage === 1 && currRet >= 0.04) {{ addFill(i, 0.125); pos.stage = 2; }}
          }} else {{
            var prevBar = bars[i - 1];
            var oneDayRev = heldDays >= 5 && bar.high >= pos.peak * 0.99 && prevBar && close < prevBar.low && avgVol20 !== null && bar.volume >= avgVol20 * 1.6;
            if (lowRet <= -0.10) {{ closePos(i, stopPx(bar, pos.avgPrice * 0.90), "-10% 손절"); continue; }}
            if (oneDayRev) {{ closePos(i, close, "원데이 리버설"); continue; }}
            if (heldDays >= 5 && sma50 !== null && close < sma50) {{ closePos(i, close, "50일선 이탈"); continue; }}
            if (pos.stage === 1 && currRet >= 0.03) {{ addFill(i, 0.10); pos.stage = 2; }}
            else if (pos.stage === 2 && currRet >= 0.07) {{ addFill(i, 0.10); pos.stage = 3; }}
          }}
        }}
        if (pos) {{
          var lastBar = bars[bars.length - 1];
          trades.push({{ ticker: stockInfo.ticker, name: stockInfo.name, entryDate: pos.entryDate, exitDate: lastBar.date, exitPx: lastBar.close, fills: pos.fills, planWeight: pos.weight, reason: "보유중(평가)", open: true }});
        }}
        return trades;
      }}

      function runMasterPortfolio(plans, barsByTicker, testStartDate) {{
        var closeByTicker = {{}}, dateSet = {{}};
        for (var tk in barsByTicker) {{
          var m = {{}}, bs = barsByTicker[tk];
          var sIdx = getSimStartIdx(bs, testStartDate);
          if (sIdx >= bs.length - 5) sIdx = Math.min(20, Math.floor(bs.length / 3));
          var simStart = bs[sIdx];
          for (var b = 0; b < bs.length; b++) {{
            m[bs[b].date] = bs[b].close;
            if (simStart && bs[b].date >= simStart.date) dateSet[bs[b].date] = true;
          }}
          closeByTicker[tk] = m;
        }}
        var dates = Object.keys(dateSet).sort();
        var fillsByDate = {{}}, exitsByDate = {{}};
        for (var p = 0; p < plans.length; p++) {{
          var pl = plans[p]; pl.idx = p;
          for (var f = 0; f < pl.fills.length; f++) {{
            var fd = pl.fills[f].date;
            (fillsByDate[fd] = fillsByDate[fd] || []).push({{ plan: pl, fill: pl.fills[f], first: f === 0 }});
          }}
          if (!pl.open) (exitsByDate[pl.exitDate] = exitsByDate[pl.exitDate] || []).push(pl);
        }}
        var cash = 1, equity = 1, peak = 1, mdd = 0, holdings = {{}}, lastClose = {{}}, executed = [], skipped = 0;
        for (var d = 0; d < dates.length; d++) {{
          var dt = dates[d];
          for (var t2 in closeByTicker) if (closeByTicker[t2][dt] !== undefined) lastClose[t2] = closeByTicker[t2][dt];
          var exits = exitsByDate[dt] || [];
          for (var e = 0; e < exits.length; e++) {{
            var h = holdings[exits[e].idx];
            if (!h) continue;
            h.exitValue = h.shares * exits[e].exitPx;
            cash += h.exitValue;
            executed.push(h);
            delete holdings[exits[e].idx];
          }}
          var fills = fillsByDate[dt] || [];
          for (var q = 0; q < fills.length; q++) {{
            var ev = fills[q];
            var hh = holdings[ev.plan.idx];
            if (!ev.first && !hh) continue;
            var amount = Math.min(ev.fill.w * equity, cash);
            if (amount < equity * 0.005) {{ if (ev.first) skipped++; continue; }}
            if (!hh) {{ hh = {{ plan: ev.plan, shares: 0, cost: 0, entryEquity: equity }}; holdings[ev.plan.idx] = hh; }}
            hh.shares += amount / ev.fill.price;
            hh.cost += amount;
            cash -= amount;
          }}
          var mv = 0;
          for (var hk in holdings) {{
            var hd = holdings[hk];
            var lc = lastClose[hd.plan.ticker];
            mv += isNum(lc) ? hd.shares * lc : hd.cost;
          }}
          equity = cash + mv;
          if (equity > peak) peak = equity;
          var ddv = ((equity - peak) / peak) * 100;
          if (ddv < mdd) mdd = ddv;
        }}
        for (var hk2 in holdings) {{
          var ho = holdings[hk2];
          var lc2 = lastClose[ho.plan.ticker];
          ho.exitValue = ho.shares * (isNum(lc2) ? lc2 : ho.plan.exitPx);
          executed.push(ho);
        }}
        var trades = executed.map(function (x) {{
          return {{ ticker: x.plan.ticker, name: x.plan.name, entryDate: x.plan.entryDate, exitDate: x.plan.exitDate, weight: x.entryEquity > 0 ? x.cost / x.entryEquity : 0, rawRetPct: x.cost > 0 ? (x.exitValue / x.cost - 1) * 100 : 0, reason: x.plan.reason }};
        }});
        trades.sort(function (a, b) {{ return String(b.exitDate).localeCompare(String(a.exitDate)); }});
        var wins = 0, losses = 0, sumWin = 0, sumLoss = 0, sumRaw = 0;
        for (var i = 0; i < trades.length; i++) {{
          var r = trades[i].rawRetPct; sumRaw += r;
          if (r > 0) {{ wins++; sumWin += r; }} else {{ losses++; sumLoss += Math.abs(r); }}
        }}
        var total = trades.length;
        var avgWin = wins > 0 ? sumWin / wins : 0;
        var avgLoss = losses > 0 ? sumLoss / losses : 0;
        var startDate = dates.length ? dates[0] : "";
        var endDate = dates.length ? dates[dates.length - 1] : "";
        return {{
          totalReturnPct: (equity - 1) * 100,
          winRate: total > 0 ? (wins / total) * 100 : 0,
          profitFactor: avgLoss > 0 ? (avgWin / avgLoss) : (wins > 0 ? 9.99 : 0),
          mdd: mdd, wins: wins, losses: losses, avgRet: total > 0 ? (sumRaw / total) : 0,
          startDate: startDate, endDate: endDate, trades: trades
        }};
      }}

      function calcBuyHoldBenchmark(barsByTicker, testStartDate) {{
        var rets = [];
        for (var tk in barsByTicker) {{
          var bs = barsByTicker[tk];
          var sIdx = getSimStartIdx(bs, testStartDate);
          if (sIdx >= bs.length - 5) sIdx = Math.min(20, Math.floor(bs.length / 3));
          var first = bs[sIdx];
          var last = bs[bs.length - 1];
          if (first && last && first.close > 0) rets.push(last.close / first.close - 1);
        }}
        if (rets.length === 0) return null;
        var s = 0;
        for (var k = 0; k < rets.length; k++) s += rets[k];
        return (s / rets.length) * 100;
      }}

      async function executeBacktest() {{
        var bt = state.backtest;
        bt.loading = true; bt.error = ""; bt.result = null;
        renderBacktestModal();
        var targets = [], titleLabel = "";
        if (bt.mode === "SINGLE") {{
          var tk = String(bt.ticker || "").trim().toUpperCase();
          targets = [{{ ticker: tk, name: bt.name || tk, market: bt.market }}];
          titleLabel = (bt.name || tk) + " (" + bt.market + ") — 단일 종목 5대 대가 비교";
        }} else {{
          var matched = getBacktestStrategyStocks(bt.market, bt.strategyKey);
          var stratObj = BT_STRATEGY_LIST.find(function (x) {{ return x.key === bt.strategyKey; }});
          if (matched.length === 0) {{
            bt.loading = false;
            bt.error = "조건을 충족하는 종목이 0개입니다. 다른 전략을 선택해 보세요.";
            renderBacktestModal();
            return;
          }}
          targets = matched.slice(0, bt.sampleLimit || 20);
          titleLabel = (stratObj ? stratObj.label : bt.strategyKey) + " — 5대 투자 대가별 수익률 비교";
        }}

        var loaded = [], maxDate = "";
        for (var i = 0; i < targets.length; i++) {{
          var st = targets[i];
          var res = await fetch("/api/backtest-candles?market=" + (st.market || bt.market) + "&ticker=" + encodeURIComponent(st.ticker));
          var j = await res.json();
          if (j && Array.isArray(j.bars) && j.bars.length >= 20) {{
            loaded.push({{ stock: st, bars: j.bars }});
            var lastD = j.bars[j.bars.length - 1].date;
            if (!maxDate || lastD > maxDate) maxDate = lastD;
          }}
        }}
        if (loaded.length === 0) {{
          bt.loading = false;
          bt.error = "해당 종목의 일봉 데이터가 부족합니다. 상단 검색창에서 먼저 종목을 조회한 뒤 다시 실행해 주세요.";
          renderBacktestModal();
          return;
        }}
        var testStart = getTestStartDate(maxDate);
        var bMap = {{}};
        for (var li = 0; li < loaded.length; li++) bMap[loaded[li].stock.ticker] = loaded[li].bars;

        var masters = {{}}, bestId = "oneil", bestRet = -999999;
        for (var k = 0; k < MASTER_BT_SPECS.length; k++) {{
          var id = MASTER_BT_SPECS[k].id;
          var plans = [];
          for (var si = 0; si < loaded.length; si++) {{
            var trs = simulateMasterOnBars(id, loaded[si].stock, loaded[si].bars, testStart);
            for (var ti = 0; ti < trs.length; ti++) plans.push(trs[ti]);
          }}
          var summary = runMasterPortfolio(plans, bMap, testStart);
          masters[id] = summary;
          if (summary.totalReturnPct > bestRet) {{ bestRet = summary.totalReturnPct; bestId = id; }}
        }}
        var anyM = masters[MASTER_BT_SPECS[0].id];
        bt.result = {{
          market: bt.market, title: titleLabel,
          period: (anyM.startDate || testStart).replace(/-/g, ".") + " ~ " + (anyM.endDate || maxDate).replace(/-/g, "."),
          measuredCount: loaded.length, benchmarkPct: calcBuyHoldBenchmark(bMap, testStart),
          bestId: bestId, masters: masters
        }};
        bt.loading = false;
        renderBacktestModal();
      }}

      function renderBacktestModal() {{
        var root = document.getElementById("backtest-modal-root");
        if (!root) return;
        var bt = state.backtest;
        if (!bt.open) {{ root.classList.add("hidden"); root.style.display = "none"; root.innerHTML = ""; return; }}
        root.classList.remove("hidden"); root.style.display = "flex";
        var html = [];
        html.push("<div class=\\"w-full max-w-6xl bg-[#0F1624] border border-[#1E293B] rounded-2xl shadow-2xl overflow-hidden my-auto\\">");
        html.push("  <div class=\\"px-5 py-4 border-b border-[#1E293B] flex flex-wrap items-center justify-between gap-3 bg-[#131A2A]\\">");
        html.push("    <div><h2 class=\\"text-base sm:text-lg font-extrabold text-white\\">🏆 FitValue 5대 투자 대가별 3년 복리 수익률 비교 백테스터</h2><p class=\\"text-[11px] text-slate-400 mt-0.5\\">오닐 · 린치 · 미너비니 · 리버모어 · 켄 피셔 전략을 최근 3년 실제 일봉으로(원금 100%·레버리지 없음) 검증합니다.</p></div>");
        html.push("    <div class=\\"flex items-center gap-2\\">");
        html.push("      <div class=\\"inline-flex p-1 rounded-xl bg-[#0B0F19] border border-[#1E293B] text-xs\\">");
        html.push("        <button type=\\"button\\" data-action=\\"set-bt-mode\\" data-mode=\\"PORTFOLIO\\" class=\\"px-3 py-1 rounded-lg font-bold " + (bt.mode === "PORTFOLIO" ? "bg-amber-500 text-[#0B0F19]" : "text-slate-400 hover:text-white") + "\\">전략 종목군 비교</button>");
        html.push("        <button type=\\"button\\" data-action=\\"set-bt-mode\\" data-mode=\\"SINGLE\\" class=\\"px-3 py-1 rounded-lg font-bold " + (bt.mode === "SINGLE" ? "bg-amber-500 text-[#0B0F19]" : "text-slate-400 hover:text-white") + "\\">개별 종목 비교</button>");
        html.push("      </div>");
        html.push("      <button type=\\"button\\" data-action=\\"close-backtest\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold bg-[#0B0F19] hover:bg-slate-800 border border-[#1E293B] text-slate-300\\">✕ 닫기</button>");
        html.push("    </div>");
        html.push("  </div>");

        html.push("  <div class=\\"p-5 space-y-4 max-h-[82vh] overflow-y-auto\\">");
        html.push("    <div class=\\"bg-[#131A2A] border border-[#1E293B] rounded-xl p-4 space-y-3\\">");
        html.push("      <div class=\\"flex flex-wrap items-center justify-between gap-2\\">");
        html.push("        <div class=\\"inline-flex p-1 rounded-xl bg-[#0B0F19] border border-[#1E293B] text-xs\\">");
        html.push("          <button type=\\"button\\" data-action=\\"set-bt-market\\" data-market=\\"KR\\" class=\\"px-3 py-1.5 rounded-lg font-bold " + (bt.market === "KR" ? "bg-blue-600 text-white" : "text-slate-400 hover:text-white") + "\\">KR 국내</button>");
        html.push("          <button type=\\"button\\" data-action=\\"set-bt-market\\" data-market=\\"US\\" class=\\"px-3 py-1.5 rounded-lg font-bold " + (bt.market === "US" ? "bg-emerald-500 text-[#0B0F19]" : "text-slate-400 hover:text-white") + "\\">US 미국</button>");
        html.push("        </div>");
        if (bt.mode === "PORTFOLIO") {{
          html.push("        <button type=\\"button\\" data-action=\\"run-backtest\\" class=\\"px-4 py-1.5 rounded-lg text-xs font-extrabold bg-amber-500 hover:bg-amber-400 text-[#0B0F19]\\">▶ 3년 실측 실행</button>");
        }} else {{
          html.push("        <div class=\\"flex items-center gap-2 text-xs\\"><input type=\\"text\\" data-action=\\"bt-ticker-input\\" value=\\"" + esc(bt.ticker) + "\\" placeholder=\\"티커 입력 (예: 005930, AMD, NVDA)\\" class=\\"px-3 py-1.5 rounded-lg bg-[#0B0F19] border border-[#1E293B] text-white w-52 outline-none\\" /><button type=\\"button\\" data-action=\\"run-backtest\\" class=\\"px-4 py-1.5 rounded-lg font-extrabold bg-amber-500 hover:bg-amber-400 text-[#0B0F19]\\">▶ 3년 실측 실행</button></div>");
        }}
        html.push("      </div>");
        if (bt.mode === "PORTFOLIO") {{
          html.push("      <div class=\\"flex flex-wrap items-center gap-1.5\\">");
          for (var si = 0; si < BT_STRATEGY_LIST.length; si++) {{
            var stItem = BT_STRATEGY_LIST[si];
            var cnt = getBacktestStrategyStocks(bt.market, stItem.key).length;
            var isSel = bt.strategyKey === stItem.key;
            var cls = isSel ? "bg-emerald-500 text-[#0B0F19] border-emerald-400" : "bg-[#0B0F19] text-slate-300 border-[#1E293B] hover:bg-slate-800";
            html.push("        <button type=\\"button\\" data-action=\\"set-bt-strategy\\" data-strategy=\\"" + stItem.key + "\\" class=\\"px-3 py-1.5 rounded-xl text-xs font-bold border transition-colors " + cls + "\\">" + esc(stItem.label) + " (" + cnt + ")</button>");
          }}
          html.push("      </div>");
        }}
        html.push("    </div>");

        if (bt.error) {{
          html.push("    <div class=\\"p-5 bg-rose-950/40 border border-rose-500/40 rounded-xl text-xs sm:text-sm text-rose-200\\">⚠ " + esc(bt.error) + "</div>");
        }} else if (bt.result) {{
          var res = bt.result;
          html.push("    <div class=\\"flex flex-wrap items-center justify-between gap-2\\">");
          html.push("      <div class=\\"text-sm font-extrabold text-white\\">🏆 " + esc(res.title) + "</div>");
          html.push("      <div class=\\"flex items-center gap-2 text-xs\\"><span class=\\"px-2.5 py-1 rounded-lg bg-[#131A2A] border border-blue-500/40 text-blue-200 font-semibold\\">📅 " + esc(res.period) + "</span>");
          if (isNum(res.benchmarkPct)) html.push("        <span class=\\"px-2.5 py-1 rounded-lg bg-[#131A2A] border border-[#1E293B] text-slate-200 font-semibold\\">비교: 단순 보유 " + fmtPct(res.benchmarkPct, true) + "</span>");
          html.push("      </div>");
          html.push("    </div>");

          html.push("    <div class=\\"grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5\\">");
          for (var mi = 0; mi < MASTER_BT_SPECS.length; mi++) {{
            var spec = MASTER_BT_SPECS[mi];
            var mStat = res.masters[spec.id];
            var isPicked = bt.selectedMaster === spec.id;
            var isBest = res.bestId === spec.id;
            var retCls = mStat.totalReturnPct >= 0 ? "text-emerald-400" : "text-rose-400";
            html.push("      <button type=\\"button\\" data-action=\\"select-bt-master\\" data-master=\\"" + spec.id + "\\" class=\\"text-left rounded-2xl p-3.5 border transition-all flex flex-col justify-between " + (isPicked ? spec.ring : "bg-[#131A2A] border-[#1E293B] hover:border-slate-600") + "\\">");
            html.push("        <div class=\\"space-y-2\\">");
            html.push("          <div class=\\"flex items-start justify-between gap-1\\"><div class=\\"flex items-center gap-2\\">" + getMasterAvatarSvg(spec.id, "w-9 h-9") + "<div><div class=\\"text-sm font-extrabold text-white\\">" + spec.name + "</div><div class=\\"text-[10px] font-bold " + spec.badgeCls + "\\">" + spec.tag + "</div></div></div>" + (isBest ? "<span class=\\"px-1.5 py-0.5 rounded text-[10px] font-extrabold bg-amber-500/20 text-amber-300 border border-amber-500/40\\">👑1위</span>" : "") + "</div>");
            html.push("          <div class=\\"text-[10px] text-slate-300 leading-relaxed\\"><div>" + spec.buyRule + "</div><div class=\\"text-slate-400 mt-1\\">" + spec.sellRule + "</div></div>");
            html.push("        </div>");
            html.push("        <div class=\\"mt-3 space-y-2\\">");
            html.push("          <div class=\\"flex items-baseline justify-between tabular-nums\\"><span class=\\"text-[10px] text-slate-400\\">3년 복리</span><span class=\\"text-xl font-extrabold " + retCls + "\\">" + fmtPct(mStat.totalReturnPct, true) + "</span></div>");
            html.push("          <div class=\\"grid grid-cols-3 gap-1 text-center tabular-nums\\">");
            html.push("            <div class=\\"bg-[#0B0F19] rounded-lg p-1.5 border border-white/5\\"><div class=\\"text-[9px] text-slate-400\\">승률</div><div class=\\"text-[11px] font-extrabold text-white\\">" + mStat.winRate.toFixed(1) + "%</div></div>");
            html.push("            <div class=\\"bg-[#0B0F19] rounded-lg p-1.5 border border-white/5\\"><div class=\\"text-[9px] text-slate-400\\">손익비</div><div class=\\"text-[11px] font-extrabold text-blue-300\\">" + mStat.profitFactor.toFixed(2) + "</div></div>");
            html.push("            <div class=\\"bg-[#0B0F19] rounded-lg p-1.5 border border-white/5\\"><div class=\\"text-[9px] text-slate-400\\">MDD</div><div class=\\"text-[11px] font-extrabold text-rose-400\\">" + mStat.mdd.toFixed(1) + "%</div></div>");
            html.push("          </div>");
            html.push("          <div class=\\"flex items-center justify-between text-[10px] pt-1 text-slate-400 tabular-nums\\"><span>" + mStat.wins + "승 " + mStat.losses + "패</span><span class=\\"" + (isPicked ? "text-emerald-300 font-bold" : "") + "\\">" + (isPicked ? "● 상세중" : "상세보기") + "</span></div>");
            html.push("        </div>");
            html.push("      </button>");
          }}
          html.push("    </div>");

          var selSpec = MASTER_BT_SPECS.find(function (x) {{ return x.id === bt.selectedMaster; }}) || MASTER_BT_SPECS[0];
          var selStat = res.masters[selSpec.id];
          html.push("    <div class=\\"bg-[#131A2A] border border-[#1E293B] rounded-xl overflow-hidden\\">");
          html.push("      <div class=\\"px-4 py-2.5 border-b border-[#1E293B] flex items-center justify-between text-xs\\"><span class=\\"font-bold text-white\\">" + selSpec.name + " 상세 매매 내역 (총 " + selStat.trades.length + "건)</span><span class=\\"text-slate-400\\">진입 당시 계좌 평가금액 대비 실제 투입액 기준</span></div>");
          html.push("      <div class=\\"overflow-x-auto max-h-60\\"><table class=\\"w-full text-left text-xs border-collapse\\"><thead class=\\"bg-[#0B0F19] text-slate-400 sticky top-0\\"><tr><th class=\\"px-3 py-2\\">종목</th><th class=\\"px-3 py-2\\">진입일</th><th class=\\"px-3 py-2\\">청산일</th><th class=\\"px-3 py-2 text-right\\">수익률</th><th class=\\"px-3 py-2\\">청산 사유</th></tr></thead><tbody class=\\"divide-y divide-[#1E293B]/60\\">");
          for (var ti = 0; ti < Math.min(selStat.trades.length, 40); ti++) {{
            var tr = selStat.trades[ti];
            var tCls = tr.rawRetPct >= 0 ? "text-emerald-400" : "text-rose-400";
            html.push("<tr><td class=\\"px-3 py-2 font-bold text-white\\">" + esc(tr.name) + "</td><td class=\\"px-3 py-2 text-slate-300\\">" + esc(tr.entryDate) + "</td><td class=\\"px-3 py-2 text-slate-300\\">" + esc(tr.exitDate) + "</td><td class=\\"px-3 py-2 text-right font-bold " + tCls + "\\">" + fmtPct(tr.rawRetPct, true) + "</td><td class=\\"px-3 py-2 text-slate-300\\">" + esc(tr.reason) + "</td></tr>");
          }}
          html.push("      </tbody></table></div>");
          html.push("    </div>");
        }}
        html.push("  </div>");
        html.push("</div>");
        root.innerHTML = html.join("\\n");
      }}

      document.addEventListener("click", function (e) {{
        if (e.target && e.target.id === "backtest-modal-root") {{ state.backtest.open = false; renderBacktestModal(); return; }}
        var el = e.target.closest("[data-action]");
        if (el) {{
          var act = el.getAttribute("data-action");
          if (act === "open-portfolio-backtest") {{ state.backtest.open = true; state.backtest.mode = "PORTFOLIO"; state.backtest.market = state.market; renderBacktestModal(); executeBacktest(); return; }}
          if (act === "open-stock-backtest") {{ e.stopPropagation(); state.backtest.open = true; state.backtest.mode = "SINGLE"; state.backtest.ticker = el.getAttribute("data-ticker"); state.backtest.name = el.getAttribute("data-name"); state.backtest.market = el.getAttribute("data-market"); renderBacktestModal(); executeBacktest(); return; }}
          if (act === "close-backtest") {{ state.backtest.open = false; renderBacktestModal(); return; }}
          if (act === "run-backtest") {{ executeBacktest(); return; }}
          if (act === "set-bt-mode") {{ state.backtest.mode = el.getAttribute("data-mode"); state.backtest.result = null; renderBacktestModal(); return; }}
          if (act === "select-bt-master") {{ state.backtest.selectedMaster = el.getAttribute("data-master"); renderBacktestModal(); return; }}
          if (act === "set-bt-market") {{ state.backtest.market = el.getAttribute("data-market"); state.backtest.result = null; renderBacktestModal(); if (state.backtest.mode === "PORTFOLIO") executeBacktest(); return; }}
          if (act === "set-bt-strategy") {{ state.backtest.strategyKey = el.getAttribute("data-strategy"); renderBacktestModal(); executeBacktest(); return; }}
          if (act === "set-market") {{ var m = el.getAttribute("data-market"); state.market = m; state.selectedIndex = "ALL"; state.selectedStock = null; if (state.stocksByMarket[m].length === 0) loadMarket(m, false); else renderMain(); return; }}
          if (act === "set-index") {{ state.selectedIndex = el.getAttribute("data-index"); renderMain(); return; }}
          if (act === "set-filter-mode") {{ state.filterMode = el.getAttribute("data-mode"); renderMain(); return; }}
          if (act === "set-combo-logic") {{ state.comboLogic = el.getAttribute("data-logic"); renderMain(); return; }}
          if (act === "toggle-warn-btn") {{ state.includeWarn = !state.includeWarn; renderMain(); return; }}
          if (act === "reset-universe") {{ state.comboSelected = {{ oneil: false, lynch: false, minervini: false, livermore: false, fisher: false }}; state.minCrowns = 0; state.stageFilter = "ALL"; renderMain(); return; }}
          if (act === "toggle-combo") {{ var k = el.getAttribute("data-key"); state.comboSelected[k] = !state.comboSelected[k]; state.minCrowns = 0; renderMain(); return; }}
          if (act === "set-stage") {{ state.stageFilter = el.getAttribute("data-stage"); renderMain(); return; }}
          if (act === "apply-preset") {{
            var ks = el.getAttribute("data-keys") || "";
            var mc = Number(el.getAttribute("data-min") || 0);
            state.comboSelected = {{ oneil: false, lynch: false, minervini: false, livermore: false, fisher: false }};
            if (ks) ks.split(",").forEach(function (kk) {{ if (kk) state.comboSelected[kk] = true; }});
            state.comboLogic = "AND"; state.minCrowns = mc; renderMain(); return;
          }}
          if (act === "sort") {{
            var sk = el.getAttribute("data-key");
            if (state.sortKey === sk) state.sortDir = state.sortDir === "desc" ? "asc" : "desc";
            else {{ state.sortKey = sk; state.sortDir = "desc"; }}
            renderMain(); return;
          }}
          if (act === "select-stock" || act === "pick-search") {{
            var sid = el.getAttribute("data-id");
            var all = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
            var found = all.find(function (x) {{ return x.id === sid; }});
            if (found) {{ state.selectedStock = found; var dd = document.getElementById("search-dropdown"); if (dd) dd.classList.add("hidden"); renderMain(); }}
            return;
          }}
          if (act === "live-lookup") {{
            triggerLiveLookup(el.getAttribute("data-q") || "");
            return;
          }}
          if (act === "back-to-list") {{ state.selectedStock = null; renderMain(); return; }}
          if (act === "close-guide") {{ state.showGuide = false; renderMain(); return; }}
        }}
      }});

      document.addEventListener("input", function (e) {{
        if (e.target && e.target.getAttribute("data-action") === "bt-ticker-input") state.backtest.ticker = String(e.target.value || "").trim().toUpperCase();
      }});

      document.getElementById("brand-home-btn").addEventListener("click", function () {{ state.selectedStock = null; renderMain(); }});
      document.getElementById("toggle-guide-btn").addEventListener("click", function () {{ state.showGuide = !state.showGuide; renderMain(); }});
      document.getElementById("reload-btn").addEventListener("click", function () {{ loadMarket(state.market, true); }});
      document.getElementById("search-submit-btn").addEventListener("click", handleSearchSubmit);
      document.getElementById("global-search-input").addEventListener("input", function (e) {{ renderSearchDropdown(e.target.value); }});
      document.getElementById("global-search-input").addEventListener("keydown", function (e) {{ if (e.key === "Enter") handleSearchSubmit(); }});

      loadMarket("US", false).then(function() {{
        return loadMarket("KR", false);
      }}).then(function() {{
        var autoId = window.__MS_DATA__.AUTO_SELECT_ID;
        if (autoId) {{
          var all = state.stocksByMarket.KR.concat(state.stocksByMarket.US);
          var hit = all.find(function(x) {{ return x.id === autoId; }});
          if (hit) {{
            state.market = hit.market;
            state.selectedStock = hit;
            renderMain();
          }}
        }}
      }});
    }})();
  </script>
</body>
</html>"""

components.html(full_html, height=1440, scrolling=True)
