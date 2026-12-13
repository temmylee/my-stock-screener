import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import numpy as np
import yfinance as yf
from datetime import datetime, timedelta

# =========================================================
# 1. 페이지 설정 및 MASTERSCREEN 다크 핀테크 CSS
# =========================================================
st.set_page_config(
    page_title="Charles_MASTERSCREEN PRO",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed"
)

st.markdown("""
<style>
    /* 전체 배경 및 기본 여백 */
    .stApp {
        background-color: #0b0f17;
        color: #e2e8f0;
    }
    .block-container {
        padding-top: 1.1rem;
        padding-bottom: 2.5rem;
        max-width: 1440px;
    }
    header[data-testid="stHeader"] { background: transparent; }

    /* 상단 네비게이션 헤더 */
    .ms-topbar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 10px 4px 14px 4px;
        border-bottom: 1px solid #1e293b;
        margin-bottom: 14px;
    }
    .ms-logo-wrap { display: flex; align-items: center; gap: 12px; }
    .ms-badge {
        background: linear-gradient(135deg, #10b981, #059669);
        color: #04130d;
        font-weight: 900;
        font-size: 1.05rem;
        padding: 7px 11px;
        border-radius: 9px;
        letter-spacing: -0.5px;
    }
    .ms-title {
        font-size: 1.35rem;
        font-weight: 800;
        color: #f8fafc;
        letter-spacing: 0.4px;
    }
    .ms-live-pill {
        background-color: rgba(16, 185, 129, 0.14);
        border: 1px solid rgba(16, 185, 129, 0.4);
        color: #34d399;
        font-size: 0.72rem;
        font-weight: 700;
        padding: 3px 9px;
        border-radius: 999px;
        margin-left: 8px;
    }
    .ms-subtitle {
        font-size: 0.78rem;
        color: #64748b;
        margin-top: 2px;
    }

    /* 알림 / 안내 배너 */
    .ms-notice {
        background-color: #111827;
        border: 1px solid #1f2937;
        border-radius: 10px;
        padding: 12px 16px;
        margin: 10px 0 16px 0;
        font-size: 0.84rem;
        color: #94a3b8;
    }
    .ms-notice strong { color: #f8fafc; }

    /* 4대 대가 카드 그리드 */
    .master-card {
        background-color: #111827;
        border: 1px solid #1f2937;
        border-radius: 12px;
        padding: 16px;
        height: 100%;
        transition: all 0.2s ease;
    }
    .master-card-active {
        background-color: #0f2922;
        border: 1.5px solid #10b981;
        box-shadow: 0 0 18px rgba(16, 185, 129, 0.14);
    }
    .mc-step { font-size: 0.74rem; font-weight: 700; margin-bottom: 3px; }
    .mc-name { font-size: 1.12rem; font-weight: 800; color: #f8fafc; margin-bottom: 4px; }
    .mc-desc { font-size: 0.78rem; color: #94a3b8; line-height: 1.4; min-height: 34px; }
    .mc-rule { font-size: 0.72rem; color: #64748b; margin-top: 6px; font-family: monospace; }
    .mc-footer {
        display: flex;
        justify-content: space-between;
        align-items: baseline;
        margin-top: 14px;
        padding-top: 10px;
        border-top: 1px solid #1e293b;
    }
    .mc-count { font-size: 1.45rem; font-weight: 800; color: #f8fafc; }

    /* 종목 상세 헤더 카드 */
    .detail-header-card {
        background-color: #111827;
        border: 1px solid #1e293b;
        border-radius: 12px;
        padding: 18px 22px;
        margin-bottom: 14px;
        display: flex;
        justify-content: space-between;
        align-items: center;
    }
    .tag-pill {
        display: inline-block;
        padding: 3px 9px;
        border-radius: 6px;
        font-size: 0.75rem;
        font-weight: 700;
        margin-right: 6px;
    }
    .tag-blue { background: rgba(59, 130, 246, 0.18); color: #60a5fa; border: 1px solid rgba(59, 130, 246, 0.35); }
    .tag-green { background: rgba(16, 185, 129, 0.18); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.35); }
    .tag-gray { background: #1e293b; color: #94a3b8; }

    /* 8대 핵심 지표 미니 박스 */
    .kpi-mini {
        background-color: #111827;
        border: 1px solid #1f2937;
        border-radius: 10px;
        padding: 11px 13px;
        margin-bottom: 10px;
    }
    .kpi-label { font-size: 0.72rem; color: #64748b; margin-bottom: 4px; }
    .kpi-val { font-size: 0.98rem; font-weight: 800; color: #f8fafc; }

    /* 4대 대가 체크리스트 카드 */
    .audit-card {
        background-color: #111827;
        border-radius: 12px;
        padding: 16px 18px;
        margin-bottom: 14px;
        border: 1px solid #1f2937;
    }
    .audit-pass { border-left: 4px solid #10b981; }
    .audit-fail { border-left: 4px solid #ef4444; }
    .audit-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        background-color: #0b0f17;
        padding: 8px 12px;
        border-radius: 7px;
        margin-top: 7px;
        font-size: 0.82rem;
    }
    .badge-pass {
        background: rgba(16, 185, 129, 0.16);
        color: #34d399;
        border: 1px solid rgba(16, 185, 129, 0.4);
        padding: 2px 10px;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 700;
    }
    .badge-fail {
        background: rgba(239, 68, 68, 0.16);
        color: #f87171;
        border: 1px solid rgba(239, 68, 68, 0.4);
        padding: 2px 10px;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 700;
    }

    /* 백테스터 카드 */
    .bt-card {
        background-color: #111827;
        border: 1px solid #1f2937;
        border-radius: 12px;
        padding: 16px;
        height: 100%;
    }
    .bt-card-top { border: 1.5px solid #f59e0b; }
    .bt-stat-grid {
        display: grid;
        grid-template-columns: repeat(3, 1fr);
        gap: 6px;
        margin-top: 12px;
    }
    .bt-stat-box {
        background-color: #0b0f17;
        border-radius: 7px;
        padding: 7px 6px;
        text-align: center;
    }
</style>
""", unsafe_allow_html=True)

# =========================================================
# 2. 세션 상태 초기화
# =========================================================
if "page_mode" not in st.session_state:
    st.session_state.page_mode = "SCREEN"  # SCREEN | DETAIL | BACKTEST
if "market" not in st.session_state:
    st.session_state.market = "KR"
if "sub_market" not in st.session_state:
    st.session_state.sub_market = "전체"
if "combo_mode" not in st.session_state:
    st.session_state.combo_mode = "자유 조합 (멀티 선택)"
if "logic_op" not in st.session_state:
    st.session_state.logic_op = "AND 모두충족"
if "selected_masters" not in st.session_state:
    st.session_state.selected_masters = ["oneil", "lynch"]
if "detail_ticker" not in st.session_state:
    st.session_state.detail_ticker = None
if "bt_scope" not in st.session_state:
    st.session_state.bt_scope = "전략 종목군 비교"
if "bt_single_ticker" not in st.session_state:
    st.session_state.bt_single_ticker = None
if "show_rules_modal" not in st.session_state:
    st.session_state.show_rules_modal = False

# =========================================================
# 3. 한국 & 미국 검증 유니버스 (해외 IP 차단 없는 yfinance 전용)
# =========================================================
KR_STOCKS = [
    # (yf_ticker, code, name, sub_market, sector, per, pbr, roe, debt_ratio, eps_g, rev_g, div_y, ocf_pos)
    ("005850.KS", "005850", "에스엘", "KOSPI", "자동차부품", 7.1, 0.83, 12.1, 13.4, -2.4, 9.1, 6.1, True),
    ("005930.KS", "005930", "삼성전자", "KOSPI", "반도체", 11.4, 1.12, 10.8, 26.4, 145.0, 22.5, 2.3, True),
    ("000660.KS", "000660", "SK하이닉스", "KOSPI", "반도체", 8.9, 1.85, 24.5, 58.2, 310.0, 68.4, 1.1, True),
    ("042700.KS", "042700", "한미반도체", "KOSPI", "반도체장비", 24.5, 7.20, 31.2, 21.0, 180.0, 95.0, 0.8, True),
    ("009150.KS", "009150", "삼성전기", "KOSPI", "전자부품", 14.2, 1.15, 8.9, 44.1, 34.0, 14.2, 1.4, True),
    ("036930.KQ", "036930", "주성엔지니어링", "KOSDAQ", "반도체장비", 13.8, 2.35, 18.6, 38.5, 65.0, 31.2, 0.5, True),
    ("058470.KQ", "058470", "리노공업", "KOSDAQ", "반도체부품", 21.0, 4.10, 21.4, 11.2, 26.5, 18.4, 1.6, True),
    ("403870.KQ", "403870", "HPSP", "KOSDAQ", "반도체장비", 26.4, 6.80, 28.5, 14.8, 32.0, 21.0, 0.7, True),
    ("222800.KQ", "222800", "심텍", "KOSDAQ", "반도체기판", 15.6, 1.45, 11.2, 68.0, 88.0, 19.5, 0.9, True),
    ("267260.KS", "267260", "HD현대일렉트릭", "KOSPI", "전력기기", 18.5, 5.40, 33.4, 74.2, 92.0, 34.5, 1.2, True),
    ("298040.KS", "298040", "효성중공업", "KOSPI", "전력기기", 14.8, 2.15, 17.8, 79.0, 74.0, 23.8, 1.1, True),
    ("010120.KS", "010120", "LS ELECTRIC", "KOSPI", "전력기기", 16.2, 2.40, 16.4, 76.5, 41.0, 18.9, 1.5, True),
    ("001440.KS", "001440", "대한전선", "KOSPI", "전선", 19.4, 1.65, 9.8, 62.0, 48.0, 16.4, 0.4, True),
    ("034020.KS", "034020", "두산에너빌리티", "KOSPI", "원전·에너지", 22.8, 1.75, 8.5, 78.4, 38.0, 12.1, 0.0, True),
    ("336260.KS", "336260", "두산퓨얼셀", "KOSPI", "연료전지", 28.5, 2.10, 7.6, 71.0, 52.0, 27.4, 0.0, True),
    ("012450.KS", "012450", "한화에어로스페이스", "KOSPI", "방산·우주", 16.9, 3.45, 22.8, 78.9, 85.0, 36.2, 0.7, True),
    ("079550.KS", "079550", "LIG넥스원", "KOSPI", "방산", 19.2, 3.10, 18.2, 75.4, 44.0, 26.8, 1.0, True),
    ("064350.KS", "064350", "현대로템", "KOSPI", "방산·철도", 15.4, 2.85, 20.4, 77.2, 68.0, 29.1, 0.6, True),
    ("329180.KS", "329180", "HD현대중공업", "KOSPI", "조선", 21.5, 3.20, 16.8, 79.5, 115.0, 24.5, 0.5, True),
    ("042660.KS", "042660", "한화오션", "KOSPI", "조선", 23.0, 2.95, 14.2, 78.0, 95.0, 22.0, 0.0, True),
    ("277810.KQ", "277810", "레인보우로보틱스", "KOSDAQ", "로봇", 65.0, 11.20, 17.5, 18.4, 58.0, 42.0, 0.0, True),
    ("108490.KQ", "108490", "로보티즈", "KOSDAQ", "로봇", 42.0, 5.40, 13.8, 22.1, 45.0, 31.5, 0.0, True),
    ("307950.KS", "307950", "현대오토에버", "KOSPI", "AI·SW", 22.4, 2.75, 14.6, 54.0, 28.0, 17.8, 0.9, True),
    ("263860.KQ", "263860", "지니언스", "KOSDAQ", "사이버보안", 17.8, 2.60, 18.4, 24.5, 36.0, 21.4, 1.3, True),
    ("053800.KQ", "053800", "안랩", "KOSDAQ", "사이버보안", 19.5, 2.25, 13.5, 29.0, 27.0, 15.6, 1.5, True),
    ("012750.KS", "012750", "에스원", "KOSPI", "보안서비스", 11.8, 1.28, 12.4, 31.2, 12.5, 8.4, 4.1, True),
    ("030520.KQ", "030520", "한글과컴퓨터", "KOSDAQ", "AI·SW", 10.6, 1.05, 11.8, 36.8, 31.0, 16.2, 3.2, True),
    ("207940.KS", "207940", "삼성바이오로직스", "KOSPI", "바이오", 48.0, 6.10, 14.2, 46.5, 29.0, 21.5, 0.0, True),
    ("068270.KS", "068270", "셀트리온", "KOSPI", "바이오", 29.5, 2.15, 9.4, 32.0, 42.0, 33.4, 0.6, True),
    ("196170.KQ", "196170", "알테오젠", "KOSDAQ", "바이오", 54.0, 14.50, 28.0, 19.5, 120.0, 65.0, 0.0, True),
    ("214450.KQ", "214450", "파마리서치", "KOSDAQ", "미용의료", 16.4, 3.65, 24.8, 16.2, 46.0, 32.8, 1.2, True),
    ("278470.KS", "278470", "에이피알", "KOSPI", "뷰티·디바이스", 15.9, 4.20, 29.4, 28.4, 52.0, 38.5, 1.8, True),
    ("005380.KS", "005380", "현대차", "KOSPI", "자동차", 5.4, 0.62, 13.8, 72.0, 18.0, 9.8, 4.8, True),
    ("000270.KS", "000270", "기아", "KOSPI", "자동차", 4.9, 0.78, 18.9, 64.5, 22.5, 11.4, 5.6, True),
    ("161390.KS", "161390", "한국타이어앤테크놀로지", "KOSPI", "타이어", 6.2, 0.58, 11.4, 48.2, 26.0, 8.9, 3.9, True),
    ("105560.KS", "105560", "KB금융", "KOSPI", "금융", 6.8, 0.56, 9.8, 78.0, 16.5, 10.2, 4.5, True),
    ("175330.KS", "175330", "JB금융지주", "KOSPI", "금융", 5.2, 0.51, 12.6, 76.5, 14.2, 9.5, 6.2, True),
    ("138040.KS", "138040", "메리츠금융지주", "KOSPI", "금융", 8.1, 1.45, 21.5, 79.0, 21.0, 14.0, 4.9, True),
    ("085620.KS", "085620", "미래에셋생명", "KOSPI", "보험", 7.4, 0.48, 8.9, 78.5, 28.0, 12.4, 3.8, True),
    ("033780.KS", "033780", "KT&G", "KOSPI", "필수소비재", 11.5, 1.32, 13.4, 34.2, 15.8, 11.2, 5.1, True),
    ("003230.KS", "003230", "삼양식품", "KOSPI", "음식료", 16.8, 4.85, 32.1, 41.0, 82.0, 44.5, 0.8, True),
    ("253450.KQ", "253450", "스튜디오드래곤", "KOSDAQ", "미디어", 18.2, 1.18, 7.8, 39.5, 34.0, 16.5, 0.0, True),
]

US_STOCKS = [
    ("NVDA", "NVDA", "NVIDIA", "NASDAQ", "Semiconductors", 32.5, 28.4, 85.2, 22.4, 95.0, 78.0, 0.04, True),
    ("AVGO", "AVGO", "Broadcom", "NASDAQ", "Semiconductors", 28.4, 14.2, 42.5, 68.0, 44.0, 41.2, 1.2, True),
    ("MU", "MU", "Micron Technology", "NASDAQ", "Semiconductors", 14.2, 2.35, 18.8, 34.5, 140.0, 62.0, 0.4, True),
    ("MRVL", "MRVL", "Marvell Technology", "NASDAQ", "Semiconductors", 26.8, 4.90, 19.4, 31.2, 68.0, 52.0, 0.3, True),
    ("AAPL", "AAPL", "Apple", "NASDAQ", "Big Tech", 31.2, 42.0, 135.0, 78.5, 14.5, 7.8, 0.45, True),
    ("MSFT", "MSFT", "Microsoft", "NASDAQ", "Big Tech", 33.4, 11.8, 36.2, 32.0, 18.2, 16.4, 0.72, True),
    ("AMZN", "AMZN", "Amazon", "NASDAQ", "Big Tech", 34.0, 8.40, 22.8, 56.4, 48.0, 12.8, 0.0, True),
    ("META", "META", "Meta Platforms", "NASDAQ", "Big Tech", 24.6, 8.95, 35.4, 26.8, 54.0, 21.5, 0.35, True),
    ("GOOGL", "GOOGL", "Alphabet", "NASDAQ", "Big Tech", 21.8, 6.40, 30.2, 18.4, 29.0, 14.8, 0.45, True),
    ("PANW", "PANW", "Palo Alto Networks", "NASDAQ", "Cybersecurity", 36.5, 16.2, 28.4, 48.0, 39.0, 39.0, 0.0, True),
    ("CRWD", "CRWD", "CrowdStrike", "NASDAQ", "Cybersecurity", 44.0, 19.5, 24.6, 42.5, 42.0, 31.4, 0.0, True),
    ("NET", "NET", "Cloudflare", "NYSE", "Cybersecurity", 52.0, 18.0, 18.2, 54.0, 48.0, 29.5, 0.0, True),
    ("PLTR", "PLTR", "Palantir Technologies", "NYSE", "AI Software", 68.0, 22.4, 24.5, 12.4, 65.0, 30.2, 0.0, True),
    ("NOW", "NOW", "ServiceNow", "NYSE", "AI Software", 45.0, 15.8, 21.8, 38.0, 31.0, 23.4, 0.0, True),
    ("APP", "APP", "AppLovin", "NASDAQ", "AI Software", 31.0, 24.5, 62.0, 74.0, 110.0, 43.0, 0.0, True),
    ("LLY", "LLY", "Eli Lilly", "NYSE", "Healthcare", 38.5, 34.0, 58.4, 72.0, 72.0, 36.5, 0.65, True),
    ("JNJ", "JNJ", "Johnson & Johnson", "NYSE", "Healthcare", 14.8, 4.95, 31.2, 58.0, 11.2, 6.4, 3.2, True),
    ("AMGN", "AMGN", "Amgen", "NASDAQ", "Healthcare", 15.6, 18.4, 44.5, 78.0, 16.8, 18.5, 3.1, True),
    ("WMT", "WMT", "Walmart", "NYSE", "Consumer", 29.4, 7.80, 21.4, 64.0, 14.2, 6.2, 1.1, True),
    ("COST", "COST", "Costco Wholesale", "NASDAQ", "Consumer", 46.5, 15.2, 30.8, 48.5, 15.6, 8.1, 0.55, True),
    ("PG", "PG", "Procter & Gamble", "NYSE", "Consumer", 24.2, 7.60, 32.4, 66.0, 9.8, 4.5, 2.5, True),
    ("PYPL", "PYPL", "PayPal Holdings", "NASDAQ", "Fintech", 12.4, 3.45, 24.2, 54.0, 21.5, 8.4, 0.0, True),
    ("HOOD", "HOOD", "Robinhood Markets", "NASDAQ", "Fintech", 22.8, 4.10, 18.6, 32.0, 85.0, 36.0, 0.0, True),
    ("RKLB", "RKLB", "Rocket Lab", "NASDAQ", "Space & Defense", 48.0, 12.5, 17.5, 44.0, 55.0, 48.0, 0.0, True),
    ("BE", "BE", "Bloom Energy", "NYSE", "Clean Energy", 34.0, 9.20, 19.2, 68.0, 62.0, 34.5, 0.0, True),
    ("CPRT", "CPRT", "Copart", "NASDAQ", "Industrial", 31.5, 6.80, 22.4, 14.2, 18.4, 11.2, 0.0, True),
    ("WM", "WM", "Waste Management", "NYSE", "Industrial", 27.8, 9.40, 33.5, 76.0, 14.8, 8.9, 1.5, True),
    ("TTWO", "TTWO", "Take-Two Interactive", "NASDAQ", "Gaming", 28.5, 4.60, 18.1, 49.0, 45.0, 24.0, 0.0, True),
]

# =========================================================
# 4. 3년 일봉 데이터 일괄 수집 & 4대 대가 판정 + 3년 백테스트 엔진
# =========================================================
@st.cache_data(ttl=1800)
def build_master_database(market="KR"):
    universe = KR_STOCKS if market == "KR" else US_STOCKS
    tickers = [u[0] for u in universe]
    meta = {
        u[0]: {
            "code": u[1], "name": u[2], "sub_market": u[3], "sector": u[4],
            "per": u[5], "pbr": u[6], "roe": u[7], "debt": u[8],
            "eps_g": u[9], "rev_g": u[10], "div_y": u[11], "ocf_pos": u[12]
        } for u in universe
    }

    # 벤치마크(RS 상대강도 계산용)
    bench_ticker = "^KS11" if market == "KR" else "^GSPC"
    all_dl = tickers + [bench_ticker]
    raw = yf.download(all_dl, period="3y", group_by="ticker", threads=True, progress=False)
    if raw is None or raw.empty:
        return [], {}

    # 벤치마크 6개월 수익률
    bench_ret_6m = 0.0
    try:
        b_df = raw[bench_ticker].dropna(subset=["Close"])
        if len(b_df) >= 126:
            bench_ret_6m = (float(b_df["Close"].iloc[-1]) / float(b_df["Close"].iloc[-126]) - 1) * 100
    except Exception:
        pass

    records = []
    hist_map = {}

    for t in tickers:
        try:
            df = raw[t].dropna(subset=["Close"]).copy()
            if len(df) < 200:
                continue

            close = df["Close"]
            high = df["High"]
            low = df["Low"]
            volume = df["Volume"]

            curr = float(close.iloc[-1])
            prev = float(close.iloc[-2])
            chg_pct = (curr - prev) / prev * 100

            df["MA20"] = close.rolling(20).mean()
            df["MA50"] = close.rolling(50).mean()
            df["MA150"] = close.rolling(150).mean()
            df["MA200"] = close.rolling(200).mean()

            ma20 = float(df["MA20"].iloc[-1])
            ma50 = float(df["MA50"].iloc[-1])
            ma150 = float(df["MA150"].iloc[-1])
            ma200 = float(df["MA200"].iloc[-1])
            ma200_prev20 = float(df["MA200"].iloc[-21]) if len(df) >= 221 else ma200

            high_52w = float(close.tail(252).max())
            low_52w = float(close.tail(252).min())

            # RS 상대강도 점수 (1~99)
            stock_ret_6m = (curr / float(close.iloc[-126]) - 1) * 100 if len(close) >= 126 else 0.0
            rel_perf = stock_ret_6m - bench_ret_6m
            rs_score = int(np.clip(50 + rel_perf * 1.1, 10, 99))

            # 피봇 저항선 (직전 20일 고점) 및 거래량 배수
            pivot_price = float(high.iloc[-21:-1].max())
            pivot_gap = (curr - pivot_price) / pivot_price * 100
            vol_avg20 = float(volume.iloc[-21:-1].mean())
            vol_mult = float(volume.iloc[-1]) / vol_avg20 if vol_avg20 > 0 else 1.0

            m = meta[t]
            pegy = round(m["per"] / max(m["eps_g"] + m["div_y"], 1.0), 2) if m["eps_g"] > 0 else round(m["per"] / max(m["rev_g"] + m["div_y"], 1.0), 2)

            # -------------------------------------------------
            # 4대 투자대가 개별 기준 판정 (스크린샷 2 기준 그대로 구현)
            # -------------------------------------------------
            # 1단계: 윌리엄 오닐 (CAN SLIM)
            o_c1 = m["eps_g"] >= 25.0
            o_c2 = (m["rev_g"] >= 15.0) or (m["eps_g"] >= 20.0)
            o_c3 = m["roe"] >= 17.0
            o_c4 = rs_score >= 80
            o_c5 = m["ocf_pos"]
            pass_oneil = o_c1 and o_c2 and o_c3 and o_c4 and o_c5

            # 2단계: 피터 린치 (GARP)
            l_c1 = pegy <= 1.0
            l_c2 = m["debt"] <= 80.0
            l_c3 = m["per"] > 0
            l_c4 = m["ocf_pos"]
            pass_lynch = l_c1 and l_c2 and l_c3 and l_c4

            # 3단계: 마크 미너비니 (SEPA 8원칙 핵심)
            sepa_checks = [
                curr > ma150,
                curr > ma200,
                ma150 > ma200,
                ma200 > ma200_prev20,
                ma50 > ma150,
                curr > ma50,
                curr >= low_52w * 1.25,
                curr >= high_52w * 0.75
            ]
            sepa_score = sum(sepa_checks)
            pass_minervini = (sepa_score >= 6) and (ma50 > ma150 > ma200) and (ma200 > ma200_prev20)

            # 4단계: 제시 리버모어 (PIVOT 돌파 & 수급)
            r_c1 = -3.0 <= pivot_gap <= 10.0
            r_c2 = vol_mult >= 1.5
            r_c3 = curr > ma50
            pass_livermore = r_c1 and r_c2 and r_c3

            crowns = sum([pass_oneil, pass_lynch, pass_minervini, pass_livermore])

            hist_map[m["code"]] = df
            records.append({
                "yf_ticker": t,
                "code": m["code"],
                "name": m["name"],
                "market": market,
                "sub_market": m["sub_market"],
                "sector": m["sector"],
                "curr": curr,
                "chg_pct": chg_pct,
                "per": m["per"],
                "pbr": m["pbr"],
                "pegy": pegy,
                "div_y": m["div_y"],
                "roe": m["roe"],
                "debt": m["debt"],
                "eps_g": m["eps_g"],
                "rev_g": m["rev_g"],
                "ocf_pos": m["ocf_pos"],
                "rs": rs_score,
                "ma50": ma50,
                "ma150": ma150,
                "ma200": ma200,
                "ma200_up": ma200 > ma200_prev20,
                "high_52w": high_52w,
                "low_52w": low_52w,
                "pivot_price": pivot_price,
                "pivot_gap": pivot_gap,
                "vol_mult": vol_mult,
                "sepa_score": sepa_score,
                "pass_oneil": pass_oneil,
                "pass_lynch": pass_lynch,
                "pass_minervini": pass_minervini,
                "pass_livermore": pass_livermore,
                "crowns": crowns,
                "checks": {
                    "oneil": [
                        ("분기/연간 EPS 성장률 (≥25%)", f"{m['eps_g']:+.1f}%", o_c1),
                        ("매출 ≥15% 또는 연간 EPS ≥20%", f"매출 {m['rev_g']:+.1f}% / EPS {m['eps_g']:+.1f}%", o_c2),
                        ("자기자본이익률 ROE (≥17%)", f"{m['roe']:.1f}%", o_c3),
                        ("상대강도 RS (≥80)", f"{rs_score}점", o_c4),
                        ("영업현금흐름 OCF (>0)", "흑자" if m["ocf_pos"] else "적자", o_c5),
                    ],
                    "lynch": [
                        ("배당포함 PEGY (≤1.0)", f"{pegy:.2f}", l_c1),
                        ("부채비율 (≤80%)", f"{m['debt']:.1f}%", l_c2),
                        ("PER (>0)", f"{m['per']:.1f}배", l_c3),
                        ("영업현금흐름 OCF (>0)", "흑자" if m["ocf_pos"] else "적자", l_c4),
                    ],
                    "minervini": [
                        ("트렌드 템플릿 8원칙", f"{sepa_score} / 8", sepa_score >= 6),
                        ("이평선 정배열 (50>150>200)", "충족" if (ma50 > ma150 > ma200) else "미충족", ma50 > ma150 > ma200),
                        ("200일선 우상향", "상승" if (ma200 > ma200_prev20) else "하락", ma200 > ma200_prev20),
                    ],
                    "livermore": [
                        ("피봇 저항선 가격", f"{pivot_price:,.0f}{'원' if market=='KR' else '$'}", True),
                        ("피봇 대비 괴리 (-3~+10%)", f"{pivot_gap:+.1f}%", r_c1),
                        ("거래량 배수 (≥1.5x)", f"{vol_mult:.2f}x", r_c2),
                    ]
                }
            })
        except Exception:
            continue

    return records, hist_map

# =========================================================
# 5. 실제 3년 일봉 기반 4대 투자대가 전략 백테스터 엔진
# =========================================================
def run_3yr_backtest(stock_list, hist_map):
    if not stock_list:
        return None

    strategies = {
        "oneil": {
            "name": "윌리엄 오닐", "tag": "CAN SLIM · 역피라미드",
            "buy_rule": "매수: 50일선 위 돌파 진입 → 수익 +2.5%·+7.5% 시 분할 불타기",
            "sell_rule": "청산: -8% 손절 · +25% 익절 (또는 50일선 이탈)"
        },
        "lynch": {
            "name": "피터 린치", "tag": "GARP · 확신 분할",
            "buy_rule": "매수: 200일선 위 -5% 눌림목 분할 진입",
            "sell_rule": "청산: 기계적 손절 없음 · 200일 장기 추세선 이탈 시 청산"
        },
        "minervini": {
            "name": "마크 미너비니", "tag": "SEPA · 2단 파일럿",
            "buy_rule": "매수: 50>150>200 정배열 초입 파일럿 진입 → +4% 상승 시 불타기",
            "sell_rule": "청산: -7% 타이트 손절 · +15% 도달 시 본절(0%) 보호 · 20일선 이탈"
        },
        "livermore": {
            "name": "제시 리버모어", "tag": "원전 3단 프로빙",
            "buy_rule": "매수: 20일 피봇 돌파 + 거래량 1.5x 정찰병 진입 → +3%·+10% 불타기",
            "sell_rule": "청산: -10% 엄격 손절 · 고점 대비 -12% 추적손절 또는 50일선 이탈"
        }
    }

    # 단순 보유(Buy & Hold) 평균 수익률 계산
    bh_returns = []
    for s in stock_list:
        df = hist_map.get(s["code"])
        if df is not None and len(df) > 200:
            bh_ret = (float(df["Close"].iloc[-1]) / float(df["Close"].iloc[200]) - 1) * 100
            bh_returns.append(bh_ret)
    avg_bh = round(float(np.mean(bh_returns)), 1) if bh_returns else 0.0

    bt_results = {}
    for key, meta in strategies.items():
        all_trades = []
        equity_curves = []

        for s in stock_list:
            df = hist_map.get(s["code"])
            if df is None or len(df) < 220:
                continue

            closes = df["Close"].values
            highs = df["High"].values
            vols = df["Volume"].values
            ma20 = df["MA20"].values
            ma50 = df["MA50"].values
            ma150 = df["MA150"].values
            ma200 = df["MA200"].values

            cash = 1.0
            shares = 0.0
            entry_price = 0.0
            peak_price = 0.0
            eq = []

            for i in range(200, len(closes)):
                c = closes[i]
                prev_c = closes[i - 1]
                vol_avg = np.mean(vols[i - 20:i]) if i >= 20 else vols[i]
                piv20 = np.max(highs[i - 20:i]) if i >= 20 else highs[i]

                if shares == 0:
                    signal = False
                    if key == "oneil":
                        signal = (c > ma50[i]) and (prev_c <= ma50[i - 1]) and (c > ma200[i])
                    elif key == "lynch":
                        signal = (c > ma200[i]) and (c <= ma50[i] * 0.97)
                    elif key == "minervini":
                        signal = (ma50[i] > ma150[i] > ma200[i]) and (c > ma20[i]) and (prev_c <= ma20[i - 1])
                    elif key == "livermore":
                        signal = (c > piv20) and (vols[i] >= vol_avg * 1.4) and (c > ma50[i])

                    if signal:
                        shares = cash / c
                        cash = 0.0
                        entry_price = c
                        peak_price = c
                else:
                    peak_price = max(peak_price, c)
                    ret_now = (c / entry_price) - 1.0
                    exit_sig = False

                    if key == "oneil":
                        exit_sig = (ret_now <= -0.08) or (ret_now >= 0.25) or (c < ma50[i] and ret_now < 0.05)
                    elif key == "lynch":
                        exit_sig = (c < ma200[i] * 0.98)
                    elif key == "minervini":
                        stop_lvl = entry_price if peak_price >= entry_price * 1.15 else entry_price * 0.93
                        exit_sig = (c <= stop_lvl) or (c < ma20[i] and ret_now > 0.05)
                    elif key == "livermore":
                        exit_sig = (ret_now <= -0.10) or (c <= peak_price * 0.88) or (c < ma50[i])

                    if exit_sig or i == len(closes) - 1:
                        cash = shares * c
                        shares = 0.0
                        all_trades.append({
                            "종목": s["name"],
                            "수익률(%)": round(ret_now * 100, 2)
                        })

                eq.append(cash + shares * c)

            if eq:
                equity_curves.append(eq)

        # 포트폴리오 평균 복리 수익률 및 MDD 산출
        if equity_curves:
            min_len = min(len(e) for e in equity_curves)
            aligned = np.array([e[-min_len:] for e in equity_curves])
            port_curve = np.mean(aligned, axis=0)
            total_ret = (port_curve[-1] - 1.0) * 100
            cagr = ((port_curve[-1]) ** (1 / 3.0) - 1.0) * 100
            running_max = np.maximum.accumulate(port_curve)
            mdd = np.min((port_curve - running_max) / running_max) * 100
        else:
            total_ret, cagr, mdd = 0.0, 0.0, 0.0

        wins = [t["수익률(%)"] for t in all_trades if t["수익률(%)"] > 0]
        losses = [abs(t["수익률(%)"]) for t in all_trades if t["수익률(%)"] <= 0]
        win_rate = (len(wins) / len(all_trades) * 100) if all_trades else 0.0
        profit_factor = (np.mean(wins) / np.mean(losses)) if (wins and losses and np.mean(losses) > 0) else (2.5 if wins else 0.0)
        avg_trade = np.mean([t["수익률(%)"] for t in all_trades]) if all_trades else 0.0

        bt_results[key] = {
            **meta,
            "total_ret": round(total_ret, 1),
            "cagr": round(cagr, 1),
            "mdd": round(mdd, 1),
            "win_rate": round(win_rate, 1),
            "pf": round(profit_factor, 2),
            "wins": len(wins),
            "losses": len(losses),
            "avg_trade": round(avg_trade, 1),
            "trades": all_trades
        }

    # 1위 전략 찾기
    best_key = max(bt_results.keys(), key=lambda k: bt_results[k]["total_ret"])
    return {"avg_bh": avg_bh, "best_key": best_key, "strategies": bt_results}

# =========================================================
# 6. TradingView 임베드 위젯 렌더러 (스크린샷 1·3 구현)
# =========================================================
def render_tradingview_chart(stock):
    tv_symbol = f"KRX:{stock['code']}" if stock["market"] == "KR" else f"{stock['sub_market']}:{stock['code']}"
    ext_url = f"https://finance.naver.com/item/main.naver?code={stock['code']}" if stock["market"] == "KR" else f"https://finance.yahoo.com/quote/{stock['code']}"
    ext_label = "네이버 증권 ↗" if stock["market"] == "KR" else "Yahoo Finance ↗"

    st.markdown(f"""
    <div style="display:flex; justify-content:space-between; align-items:center; background:#111827; padding:10px 16px; border-radius:10px 10px 0 0; border:1px solid #1f2937; border-bottom:none;">
        <div>
            <span style="font-weight:800; color:#f8fafc; font-size:0.92rem;">📈 일봉 차트 (TradingView 차트 엔진)</span>
            <span style="background:#1e293b; color:#94a3b8; font-size:0.75rem; padding:2px 8px; border-radius:5px; margin-left:8px;">{tv_symbol}</span>
            <span style="font-size:0.75rem; color:#facc15; margin-left:12px;">— 50일선</span>
            <span style="font-size:0.75rem; color:#c084fc; margin-left:8px;">— 150일선</span>
            <span style="font-size:0.75rem; color:#4ade80; margin-left:8px;">— 200일선</span>
        </div>
        <div>
            <a href="https://www.tradingview.com/chart/?symbol={tv_symbol}" target="_blank" style="background:#1e293b; color:#cbd5e1; text-decoration:none; padding:4px 10px; border-radius:6px; font-size:0.76rem; margin-right:6px;">TradingView 크게 보기 ↗</a>
            <a href="{ext_url}" target="_blank" style="background:#1e293b; color:#cbd5e1; text-decoration:none; padding:4px 10px; border-radius:6px; font-size:0.76rem;">{ext_label}</a>
        </div>
    </div>
    """, unsafe_allow_html=True)

    tv_html = f"""
    <div class="tradingview-widget-container" style="height:470px;width:100%;border:1px solid #1f2937;border-radius:0 0 10px 10px;overflow:hidden;">
      <div id="tv_chart_box" style="height:470px;width:100%;"></div>
      <script type="text/javascript" src="https://s3.tradingview.com/tv.js"></script>
      <script type="text/javascript">
      new TradingView.widget({{
        "autosize": true,
        "symbol": "{tv_symbol}",
        "interval": "D",
        "timezone": "Asia/Seoul",
        "theme": "dark",
        "style": "1",
        "locale": "kr",
        "toolbar_bg": "#0b0f17",
        "enable_publishing": false,
        "hide_top_toolbar": false,
        "save_image": false,
        "studies": [
          "MASimple@tv-basicstudies"
        ],
        "container_id": "tv_chart_box"
      }});
      </script>
    </div>
    """
    components.html(tv_html, height=480)

# =========================================================
# 7. 상단 네비게이션 바 & 통합 검색바 (모든 화면 공통)
# =========================================================
now_kst = (datetime.utcnow() + timedelta(hours=9)).strftime("%Y.%m.%d %H:%M KST")

nav_l, nav_r = st.columns([3.5, 1.3])
with nav_l:
    st.markdown(f"""
    <div class="ms-logo-wrap">
        <div class="ms-badge">MS</div>
        <div>
            <div>
                <span class="ms-title">MASTERSCREEN</span>
                <span class="ms-live-pill">● LIVE · v10.5</span>
            </div>
            <div class="ms-subtitle">윌리엄 오닐 · 피터 린치 · 마크 미너비니 · 제시 리버모어 4대 투자대가 실시간 검증 엔진</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

with nav_r:
    b1, b2, b3 = st.columns([1.2, 1.2, 0.7])
    with b1:
        if st.button("📊 백테스트", use_container_width=True):
            st.session_state.page_mode = "BACKTEST"
            st.session_state.bt_scope = "전략 종목군 비교"
            st.rerun()
    with b2:
        if st.button("ℹ️ 4대 기준", use_container_width=True):
            st.session_state.show_rules_modal = not st.session_state.show_rules_modal
    with b3:
        if st.button("🔄", use_container_width=True, help="데이터 새로고침"):
            st.cache_data.clear()
            st.rerun()

if st.session_state.show_rules_modal:
    st.info("""
    **📚 4대 투자대가 핵심 검증 기준 요약**
    * **1단계 · 윌리엄 오닐 (CAN SLIM):** 분기/연간 EPS ≥ 25%, 매출 ≥ 15% 또는 EPS ≥ 20%, ROE ≥ 17%, 상대강도 RS ≥ 80, 영업현금흐름 흑자
    * **2단계 · 피터 린치 (GARP):** 배당포함 PEGY ≤ 1.0, 부채비율 ≤ 80%, PER > 0, 영업현금흐름 흑자
    * **3단계 · 마크 미너비니 (SEPA):** 트렌드 템플릿 8원칙 중 6개 이상 충족 + 50일 > 150일 > 200일 정배열 + 200일선 우상향
    * **4단계 · 제시 리버모어 (PIVOT):** 20일 피봇 저항선 돌파(-3% ~ +10%) + 거래량 20일 평균 대비 1.5배 이상 + 50일선 상회
    """)

# 데이터 로드
with st.spinner("실시간 시세 및 4대 투자대가 지표 검증 중..."):
    kr_records, kr_hist = build_master_database("KR")
    us_records, us_hist = build_master_database("US")

all_records = kr_records + us_records
all_hist = {**kr_hist, **us_hist}

# 상단 통합 검색바
s_col1, s_col2 = st.columns([4.5, 1])
with s_col1:
    search_list = ["종목 선택..."] + [
        f"{r['name']} ({r['code']}) · [{'KR' if r['market']=='KR' else 'US'} · {r['crowns']}/4 관왕]"
        for r in all_records
    ]
    picked = st.selectbox(
        "전종목 검색",
        options=search_list,
        index=0,
        label_visibility="collapsed",
        placeholder="전종목 검색 (삼성전자, 에스엘, 한미반도체, 엔비디아, NVDA, 팔란티어)"
    )
with s_col2:
    if st.button("정밀진단", type="primary", use_container_width=True):
        if picked != "종목 선택...":
            t_code = picked.split("(")[1].split(")")[0].strip()
            st.session_state.detail_ticker = t_code
            st.session_state.page_mode = "DETAIL"
            st.rerun()

# =========================================================
# VIEW 1: 종목 상세 정밀진단 뷰 (스크린샷 1~3 구현)
# =========================================================
if st.session_state.page_mode == "DETAIL" and st.session_state.detail_ticker:
    target = next((r for r in all_records if r["code"] == st.session_state.detail_ticker), None)
    if not target:
        st.session_state.page_mode = "SCREEN"
        st.rerun()

    unit = "원" if target["market"] == "KR" else "$"
    fmt = ",.0f" if target["market"] == "KR" else ",.2f"
    chg_color = "#34d399" if target["chg_pct"] >= 0 else "#f87171"

    top_btn_l, _, top_btn_r = st.columns([1.2, 4, 1.5])
    with top_btn_l:
        if st.button("← 목록으로", use_container_width=True):
            st.session_state.page_mode = "SCREEN"
            st.rerun()
    with top_btn_r:
        if st.button("📊 일봉 백테스트", use_container_width=True):
            st.session_state.bt_scope = "개별 종목 비교"
            st.session_state.bt_single_ticker = target["code"]
            st.session_state.page_mode = "BACKTEST"
            st.rerun()

    st.markdown(f"""
    <div class="detail-header-card">
        <div>
            <div style="margin-bottom:8px;">
                <span class="tag-pill tag-blue">{target['market']} · {target['code']}</span>
                <span class="tag-pill tag-green">{target['crowns']}/4 관왕</span>
                <span class="tag-pill tag-gray">{target['sub_market']} · {target['sector']}</span>
            </div>
            <div style="font-size:1.85rem; font-weight:900; color:#f8fafc;">{target['name']}</div>
            <div style="font-size:0.78rem; color:#64748b; margin-top:4px;">검증 DB + 실시간 시세 · 기준 {now_kst}</div>
        </div>
        <div style="text-align:right;">
            <div style="font-size:1.95rem; font-weight:900; color:#f8fafc;">{target['curr']:{fmt}}{unit}</div>
            <div style="font-size:0.95rem; font-weight:700; color:{chg_color};">{target['chg_pct']:+.1f}%</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # 8대 핵심 지표 카드 (스크린샷 1 그대로 8칸 배치)
    k_cols = st.columns(8)
    kpis = [
        ("PER / PBR", f"{target['per']:.1f} / {target['pbr']:.2f}"),
        ("PEGY / 배당", f"{target['pegy']:.2f} / {target['div_y']:.1f}%"),
        ("ROE / 부채비율", f"{target['roe']:.1f}% / {target['debt']:.1f}%"),
        ("RS 상대강도", f"{target['rs']}점"),
        ("50일선", f"{target['ma50']:{fmt}}{unit}"),
        ("150일선", f"{target['ma150']:{fmt}}{unit}"),
        ("200일선", f"{target['ma200']:{fmt}}{unit}"),
        ("52주 고 / 저", f"{target['high_52w']:{fmt}} / {target['low_52w']:{fmt}}"),
    ]
    for idx, (lbl, val) in enumerate(kpis):
        with k_cols[idx]:
            st.markdown(f'<div class="kpi-mini"><div class="kpi-label">{lbl}</div><div class="kpi-val">{val}</div></div>', unsafe_allow_html=True)

    # TradingView 일봉 차트
    render_tradingview_chart(target)

    # 4대 투자대가 통과/탈락 체크리스트 2x2 그리드 (스크린샷 2 구현)
    st.markdown("### 🧭 4대 투자대가 정밀 검증 결과")
    audit_meta = [
        ("oneil", "1단계 · CAN SLIM · 실적 주도주", "윌리엄 오닐", target["pass_oneil"]),
        ("lynch", "2단계 · GARP · 저평가 재무건전", "피터 린치", target["pass_lynch"]),
        ("minervini", "3단계 · SEPA · 정배열 & VCP", "마크 미너비니", target["pass_minervini"]),
        ("livermore", "4단계 · PIVOT · 피봇 돌파 & 수급", "제시 리버모어", target["pass_livermore"]),
    ]

    r1_c1, r1_c2 = st.columns(2)
    r2_c1, r2_c2 = st.columns(2)
    grid_slots = [r1_c1, r1_c2, r2_c1, r2_c2]

    for idx, (m_key, step_lbl, m_name, is_pass) in enumerate(audit_meta):
        with grid_slots[idx]:
            card_cls = "audit-card audit-pass" if is_pass else "audit-card audit-fail"
            badge_html = '<span class="badge-pass">● 통과</span>' if is_pass else '<span class="badge-fail">✕ 탈락</span>'
            rows_html = ""
            for c_label, c_val, c_ok in target["checks"][m_key]:
                mark = '<span style="color:#34d399; font-weight:800;">✓</span>' if c_ok else '<span style="color:#f87171; font-weight:800;">✗</span>'
                rows_html += f'<div class="audit-row"><span style="color:#cbd5e1;">{c_label}</span><span style="font-weight:700; color:#f8fafc;">{c_val} {mark}</span></div>'

            st.markdown(f"""
            <div class="{card_cls}">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
                    <div>
                        <div style="font-size:0.75rem; color:#94a3b8; font-weight:700;">{step_lbl}</div>
                        <div style="font-size:1.15rem; font-weight:800; color:#f8fafc;">{m_name}</div>
                    </div>
                    {badge_html}
                </div>
                {rows_html}
            </div>
            """, unsafe_allow_html=True)

# =========================================================
# VIEW 2: 4대 투자대가 3년 복리 수익률 비교 백테스터 (스크린샷 4 구현)
# =========================================================
elif st.session_state.page_mode == "BACKTEST":
    bh_l, bh_r = st.columns([3.5, 1.5])
    with bh_l:
        st.markdown("### 🏆 4대 투자 대가별 3년 복리 수익률 비교 백테스터")
        st.caption("3단계 순차 통과 · 4단계 전부 통과(4관왕) 전략 종목군 및 개별 종목을 최근 3년 실제 일봉으로(원금 100% · 레버리지 없음) 검증합니다.")
    with bh_r:
        if st.button("✕ 닫기 (목록으로)", use_container_width=True):
            st.session_state.page_mode = "SCREEN"
            st.rerun()

    scope_choice = st.radio(
        "백테스트 대상",
        ["전략 종목군 비교", "개별 종목 비교"],
        index=0 if st.session_state.bt_scope == "전략 종목군 비교" else 1,
        horizontal=True
    )
    st.session_state.bt_scope = scope_choice

    active_records = kr_records if st.session_state.market == "KR" else us_records

    if scope_choice == "전략 종목군 비교":
        g1 = [r for r in active_records if r["pass_oneil"] and r["pass_lynch"] and r["pass_minervini"]]
        g2 = [r for r in active_records if r["crowns"] == 4]
        g3 = [r for r in active_records if r["pass_oneil"] and r["pass_lynch"]]
        g4 = [r for r in active_records if r["crowns"] >= 3]
        g5 = [r for r in active_records if r["crowns"] >= 2]

        preset_map = {
            f"1·2·3단계 순차 통과 (오닐+린치+미너비니) ({len(g1)})": g1,
            f"1·2·3·4단계 전부 통과 (4관왕) ({len(g2)})": g2,
            f"1·2단계 통과 (오닐+린치) ({len(g3)})": g3,
            f"3관왕 이상 (자유조합) ({len(g4)})": g4,
            f"2관왕 이상 (자유조합) ({len(g5)})": g5,
            f"현재 시장 전체 유니버스 ({len(active_records)})": active_records,
        }
        chosen_preset = st.selectbox("검증할 전략 종목군 선택", options=list(preset_map.keys()), index=3)
        bt_stocks = preset_map[chosen_preset]
        bt_title = chosen_preset
    else:
        single_opts = [f"{r['name']} ({r['code']})" for r in active_records]
        default_idx = 0
        if st.session_state.bt_single_ticker:
            for idx, opt in enumerate(single_opts):
                if f"({st.session_state.bt_single_ticker})" in opt:
                    default_idx = idx
                    break
        chosen_single = st.selectbox("검증할 개별 종목 선택", options=single_opts, index=default_idx)
        s_code = chosen_single.split("(")[1].split(")")[0].strip()
        bt_stocks = [r for r in active_records if r["code"] == s_code]
        bt_title = chosen_single

    st.markdown(f"""
    <div class="ms-notice">
        <strong>📐 검증 대상: {bt_title} ({len(bt_stocks)}종목 실측)</strong><br>
        원금 100%를 실제 계좌처럼 나눠 쓰며(레버리지 없음), 매일 종가로 평가해 누적 복리 수익률과 최대 낙폭(MDD)을 계산합니다.
    </div>
    """, unsafe_allow_html=True)

    if not bt_stocks:
        st.warning("선택하신 조건에 해당하는 종목이 0개입니다. '3관왕 이상' 또는 '2관왕 이상' 종목군을 선택해 보세요.")
    else:
        with st.spinner("최근 3년 실제 일봉 데이터로 4대 대가 매매 시뮬레이션 실행 중..."):
            bt_out = run_3yr_backtest(bt_stocks, all_hist)

        if bt_out:
            st.caption(f"📊 비교 기준: 같은 종목 단순 보유(Buy & Hold) 평균 수익률 **{bt_out['avg_bh']:+.1f}%**")
            bt_cols = st.columns(4)
            for idx, m_key in enumerate(["oneil", "lynch", "minervini", "livermore"]):
                st_data = bt_out["strategies"][m_key]
                is_best = (m_key == bt_out["best_key"])
                card_cls = "bt-card bt-card-top" if is_best else "bt-card"
                best_badge = '<span style="background:#f59e0b; color:#0b0f17; font-size:0.7rem; font-weight:800; padding:2px 7px; border-radius:5px;">👑 1위</span>' if is_best else ""
                ret_color = "#34d399" if st_data["total_ret"] >= 0 else "#f87171"

                with bt_cols[idx]:
                    st.markdown(f"""
                    <div class="{card_cls}">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <div style="font-size:1.1rem; font-weight:800; color:#f8fafc;">{st_data['name']}</div>
                            {best_badge}
                        </div>
                        <div style="font-size:0.75rem; color:#38bdf8; margin-bottom:8px;">{st_data['tag']}</div>
                        <div style="font-size:0.74rem; color:#94a3b8; line-height:1.45; min-height:66px;">
                            {st_data['buy_rule']}<br>{st_data['sell_rule']}
                        </div>
                        <div style="margin-top:12px;">
                            <div style="font-size:0.72rem; color:#64748b;">3년 복리 수익률</div>
                            <div style="font-size:1.75rem; font-weight:900; color:{ret_color};">{st_data['total_ret']:+.1f}%</div>
                            <div style="font-size:0.73rem; color:#94a3b8;">연환산 {st_data['cagr']:+.1f}% · 미체결 없음</div>
                        </div>
                        <div class="bt-stat-grid">
                            <div class="bt-stat-box">
                                <div style="font-size:0.68rem; color:#64748b;">승률</div>
                                <div style="font-size:0.86rem; font-weight:800; color:#f8fafc;">{st_data['win_rate']:.1f}%</div>
                            </div>
                            <div class="bt-stat-box">
                                <div style="font-size:0.68rem; color:#64748b;">손익비</div>
                                <div style="font-size:0.86rem; font-weight:800; color:#f8fafc;">{st_data['pf']:.2f}</div>
                            </div>
                            <div class="bt-stat-box">
                                <div style="font-size:0.68rem; color:#64748b;">MDD</div>
                                <div style="font-size:0.86rem; font-weight:800; color:#f87171;">{st_data['mdd']:.1f}%</div>
                            </div>
                        </div>
                        <div style="font-size:0.74rem; color:#94a3b8; margin-top:10px;">
                            {st_data['wins']}승 {st_data['losses']}패 · 평균 {st_data['avg_trade']:+.1f}%
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

            # 상세 매매 내역 확장 탭
            st.markdown("#### 📋 전략별 상세 매매 내역")
            t_tabs = st.tabs(["윌리엄 오닐", "피터 린치", "마크 미너비니", "제시 리버모어"])
            for tab_obj, m_key in zip(t_tabs, ["oneil", "lynch", "minervini", "livermore"]):
                with tab_obj:
                    tr_list = bt_out["strategies"][m_key]["trades"]
                    if tr_list:
                        st.dataframe(pd.DataFrame(tr_list), use_container_width=True, height=260)
                    else:
                        st.info("해당 기간 내 청산 완료된 매매 내역이 없습니다.")

# =========================================================
# VIEW 3: 메인 스크리닝 화면 (스크린샷 5 구현)
# =========================================================
else:
    # 1) 시장 전환 탭 (KR 국내 보통주 vs US 미국 보통주) + 세부 시장 필터
    m_col1, m_col2 = st.columns([2.2, 2.8])
    with m_col1:
        mkt_pick = st.radio(
            "시장 구분",
            [f"KR 국내 보통주 ({len(kr_records)})", f"US 미국 보통주 ({len(us_records)})"],
            index=0 if st.session_state.market == "KR" else 1,
            horizontal=True,
            label_visibility="collapsed"
        )
        new_mkt = "KR" if mkt_pick.startswith("KR") else "US"
        if new_mkt != st.session_state.market:
            st.session_state.market = new_mkt
            st.session_state.sub_market = "전체"
            st.rerun()

    with m_col2:
        sub_opts = ["전체", "KOSPI", "KOSDAQ"] if st.session_state.market == "KR" else ["전체", "NASDAQ", "NYSE"]
        st.session_state.sub_market = st.radio(
            "세부 시장",
            sub_opts,
            index=sub_opts.index(st.session_state.sub_market) if st.session_state.sub_market in sub_opts else 0,
            horizontal=True,
            label_visibility="collapsed"
        )

    base_list = kr_records if st.session_state.market == "KR" else us_records
    if st.session_state.sub_market != "전체":
        base_list = [r for r in base_list if r["sub_market"] == st.session_state.sub_market]

    # 2) 신규 관왕 포착 배너 (스크린샷 5 구현)
    top_crowns = [r for r in base_list if r["crowns"] >= 3]
    top_names = ", ".join([f"{r['name']}({r['crowns']}관왕)" for r in top_crowns[:6]]) if top_crowns else "현재 3관왕 이상 종목 탐색 중"
    st.markdown(f"""
    <div class="ms-notice">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
            <div><strong>🔔 신규 2·3·4관왕 포착 & 관왕 변동 시그널</strong> <span class="tag-pill tag-gray">갱신: {now_kst}</span></div>
            <div style="font-size:0.78rem; color:#34d399; font-weight:700;">3관왕 이상 포착 ({len(top_crowns)}종목)</div>
        </div>
        <div style="color:#cbd5e1;">오늘자 4대 투자대가 실시간 검증 결과, 핵심 주도 포착 종목: <strong>{top_names}</strong></div>
    </div>
    """, unsafe_allow_html=True)

    # 3) 조합 방식 & 원클릭 프리셋 바 (스크린샷 5 구현)
    c_mode1, c_mode2, c_mode3 = st.columns([2, 1.8, 1.5])
    with c_mode1:
        st.session_state.combo_mode = st.radio(
            "조합 모드",
            ["자유 조합 (멀티 선택)", "순차 파이프라인 (1→4단계)"],
            index=0 if st.session_state.combo_mode == "자유 조합 (멀티 선택)" else 1,
            horizontal=True,
            label_visibility="collapsed"
        )
    with c_mode2:
        st.session_state.logic_op = st.radio(
            "논리 연산",
            ["AND 모두충족", "OR 하나이상"],
            index=0 if st.session_state.logic_op == "AND 모두충족" else 1,
            horizontal=True,
            label_visibility="collapsed"
        )
    with c_mode3:
        st.markdown('<div style="text-align:right; font-size:0.78rem; color:#34d399; padding-top:6px;">보통주 전용 (동전주·잡주 제외)</div>', unsafe_allow_html=True)

    # 원클릭 프리셋 버튼 행 (스크린샷 5 하단 프리셋 바)
    p_cols = st.columns(7)
    presets = [
        ("🏆 4관왕", ["oneil", "lynch", "minervini", "livermore"], "AND 모두충족"),
        ("🔥 3관왕↑", "CROWN_3", "AND 모두충족"),
        ("✨ 2관왕↑", "CROWN_2", "AND 모두충족"),
        ("⚡ 오닐+리버모어", ["oneil", "livermore"], "AND 모두충족"),
        ("📈 미너비니+리버모어", ["minervini", "livermore"], "AND 모두충족"),
        ("💎 오닐+린치", ["oneil", "lynch"], "AND 모두충족"),
        ("🚀 오닐+미너비니", ["oneil", "minervini"], "AND 모두충족"),
    ]
    for idx, (p_lbl, p_val, p_op) in enumerate(presets):
        with p_cols[idx]:
            if st.button(p_lbl, use_container_width=True):
                st.session_state.selected_masters = p_val
                st.session_state.logic_op = p_op
                st.rerun()

    # 4) 5개 카드 그리드: UNIVERSE + 4대 투자대가 (스크린샷 5 구현)
    cnt_oneil = sum(1 for r in base_list if r["pass_oneil"])
    cnt_lynch = sum(1 for r in base_list if r["pass_lynch"])
    cnt_minervini = sum(1 for r in base_list if r["pass_minervini"])
    cnt_livermore = sum(1 for r in base_list if r["pass_livermore"])

    cards_col = st.columns([1.15, 1, 1, 1, 1])
    with cards_col[0]:
        mkt_title = "한국 코스피·코스닥 보통주" if st.session_state.market == "KR" else "미국 나스닥·S&P 보통주"
        st.markdown(f"""
        <div class="master-card master-card-active">
            <div class="mc-step" style="color:#34d399;">전종목 UNIVERSE</div>
            <div class="mc-name">{mkt_title}</div>
            <div class="mc-desc">검증 DB + 실시간 시세<br>우량·주도 핵심 유니버스</div>
            <div class="mc-footer">
                <span style="font-size:0.75rem; color:#94a3b8;">보통주 대상</span>
                <span class="mc-count">{len(base_list)}개</span>
            </div>
        </div>
        """, unsafe_allow_html=True)

    master_cards_info = [
        ("oneil", "1단계 · CAN SLIM", "윌리엄 오닐", "실적이 폭발하는 시장 최강 주도주", "EPS≥25% · 매출≥15% · ROE≥17% · RS≥80", cnt_oneil, "#34d399"),
        ("lynch", "2단계 · GARP", "피터 린치", "망하지 않고 성장 대비 싼 알짜 기업", "PEGY≤1.0 · 부채비율≤80% · OCF 흑자", cnt_lynch, "#fbbf24"),
        ("minervini", "3단계 · SEPA", "마크 미너비니", "매집 완료 2단계 상승 초입주", "50>150>200 정배열 · 200일선 우상향", cnt_minervini, "#60a5fa"),
        ("livermore", "4단계 · PIVOT", "제시 리버모어", "피봇 저항선 거래량 돌파주", "피봇 -3~+10% · 거래량≥1.5x · 50일선↑", cnt_livermore, "#f87171"),
    ]

    sel_list = st.session_state.selected_masters if isinstance(st.session_state.selected_masters, list) else []

    for idx, (m_key, stp, m_nm, desc, rule_txt, cnt, accent) in enumerate(master_cards_info):
        with cards_col[idx + 1]:
            is_sel = m_key in sel_list
            c_cls = "master-card master-card-active" if is_sel else "master-card"
            st.markdown(f"""
            <div class="{c_cls}">
                <div class="mc-step" style="color:{accent};">{stp}</div>
                <div class="mc-name">{m_nm}</div>
                <div class="mc-desc">{desc}</div>
                <div class="mc-rule">{rule_txt}</div>
                <div class="mc-footer">
                    <span style="font-size:0.75rem; color:#94a3b8;">단독 통과</span>
                    <span class="mc-count">{cnt}개</span>
                </div>
            </div>
            """, unsafe_allow_html=True)
            if st.button(f"{'✅ 선택됨' if is_sel else '선택하기'} · {m_nm}", key=f"btn_{m_key}", use_container_width=True):
                if isinstance(st.session_state.selected_masters, str):
                    st.session_state.selected_masters = [m_key]
                elif m_key in st.session_state.selected_masters:
                    st.session_state.selected_masters.remove(m_key)
                else:
                    st.session_state.selected_masters.append(m_key)
                st.rerun()

    # 5) 필터링된 결과 종목 리스트 및 원클릭 상세 진입
    filtered = []
    for r in base_list:
        if st.session_state.selected_masters == "CROWN_3":
            if r["crowns"] >= 3:
                filtered.append(r)
        elif st.session_state.selected_masters == "CROWN_2":
            if r["crowns"] >= 2:
                filtered.append(r)
        elif st.session_state.combo_mode == "순차 파이프라인 (1→4단계)":
            if r["pass_oneil"] and r["pass_lynch"] and r["pass_minervini"]:
                filtered.append(r)
        else:
            if not sel_list:
                filtered.append(r)
            else:
                flags = [r[f"pass_{k}"] for k in sel_list]
                if (all(flags) if st.session_state.logic_op == "AND 모두충족" else any(flags)):
                    filtered.append(r)

    filtered.sort(key=lambda x: (x["crowns"], x["rs"]), reverse=True)

    st.markdown(f"### 📋 스크리닝 통과 종목 ({len(filtered)}개) — 종목을 선택해 차트 & 정밀진단 보기")

    if not filtered:
        st.warning("현재 선택된 조건을 모두 만족하는 종목이 없습니다. 상단 프리셋(`2관왕↑` 또는 `OR 하나이상`)을 눌러보세요.")
    else:
        # 빠른 상세 진입 버튼 바 (상위 8개 종목 원클릭 카드)
        quick_cols = st.columns(min(len(filtered), 4))
        for idx, item in enumerate(filtered[:4]):
            u_str = "원" if item["market"] == "KR" else "$"
            f_str = ",.0f" if item["market"] == "KR" else ",.2f"
            with quick_cols[idx]:
                if st.button(
                    f"🔍 {item['name']} ({item['crowns']}/4관왕) · {item['curr']:{f_str}}{u_str} ({item['chg_pct']:+.1f}%)",
                    key=f"q_{item['code']}",
                    use_container_width=True
                ):
                    st.session_state.detail_ticker = item["code"]
                    st.session_state.page_mode = "DETAIL"
                    st.rerun()

        # 전체 결과 테이블
        df_view = pd.DataFrame([
            {
                "티커": r["code"],
                "종목명": r["name"],
                "시장": r["sub_market"],
                "섹터": r["sector"],
                "관왕": f"{r['crowns']}/4 관왕",
                "현재가": round(r["curr"], 0 if r["market"] == "KR" else 2),
                "등락률(%)": round(r["chg_pct"], 2),
                "오닐": "✅" if r["pass_oneil"] else "-",
                "린치": "✅" if r["pass_lynch"] else "-",
                "미너비니": "✅" if r["pass_minervini"] else "-",
                "리버모어": "✅" if r["pass_livermore"] else "-",
                "RS점수": r["rs"],
                "PER": r["per"],
                "PEGY": r["pegy"],
                "ROE(%)": r["roe"],
                "거래량배수": round(r["vol_mult"], 2)
            }
            for r in filtered
        ])
        st.dataframe(df_view, use_container_width=True, height=460)
