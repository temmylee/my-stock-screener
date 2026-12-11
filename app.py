import streamlit as st
import pandas as pd
import numpy as np
import yfinance as yf
import FinanceDataReader as fdr
import requests
from datetime import datetime, timedelta

# ---------------------------------------------------------
# 1. 페이지 기본 설정
# ---------------------------------------------------------
st.set_page_config(
    page_title="Charles_투자대가 스크리닝 PRO",
    page_icon="📈",
    layout="wide"
)

st.markdown("""
<style>
    .main-title { font-size: 2.2rem; font-weight: 800; margin-bottom: 0.5rem; }
    .signal-box { padding: 14px 18px; border-radius: 8px; margin-bottom: 16px; font-weight: 600; }
    .signal-bear { background-color: rgba(239, 68, 68, 0.15); border: 1px solid #ef4444; color: #fca5a5; }
    .signal-bull { background-color: rgba(34, 197, 94, 0.15); border: 1px solid #22c55e; color: #86efac; }
</style>
""", unsafe_allow_html=True)

# ---------------------------------------------------------
# 2. 시장 신호등 (KOSPI / S&P500 장기 200일선 체크)
# ---------------------------------------------------------
@st.cache_data(ttl=1800)
def get_market_signal(market_type="KR"):
    try:
        ticker = "^KS11" if market_type == "KR" else "^GSPC"
        label = "KOSPI 지수" if market_type == "KR" else "S&P500 지수"
        df = yf.download(ticker, period="1y", progress=False)
        if df.empty or len(df) < 200:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        close = df['Close'].dropna()
        curr = float(close.iloc[-1])
        ma200 = float(close.rolling(200).mean().iloc[-1])
        return {"label": label, "curr": curr, "ma200": ma200, "is_bull": curr >= ma200}
    except Exception:
        return None

# ---------------------------------------------------------
# 3. 한국 전 종목 리스트 조회 (KRX 차단 우회 및 다중 백업)
# ---------------------------------------------------------
@st.cache_data(ttl=3600 * 6)
def get_kr_stock_list():
    # 1순위: KRX 전체 상장종목 1회 통합 호출
    try:
        df = fdr.StockListing('KRX')
        if df is not None and not df.empty:
            df = df[df['Market'].isin(['KOSPI', 'KOSDAQ'])].copy()
            return df.reset_index(drop=True)
    except Exception:
        pass

    # 2순위: KOSPI / KOSDAQ 개별 호출
    try:
        df_kospi = fdr.StockListing('KOSPI')
        df_kosdaq = fdr.StockListing('KOSDAQ')
        df_all = pd.concat([df_kospi, df_kosdaq], ignore_index=True)
        if not df_all.empty:
            return df_all
    except Exception:
        pass

    # 3순위: 네이버 금융 시가총액 상위 종목 크롤링 백업 (KRX 해외 IP 차단 시)
    try:
        records = []
        headers = {'User-Agent': 'Mozilla/5.0'}
        for sosok, mkt in [(0, 'KOSPI'), (1, 'KOSDAQ')]:
            for page in range(1, 7):  # 시장별 시총 상위 300개씩 총 600개 확보
                url = f"https://finance.naver.com/sise/sise_market_sum.nhn?sosok={sosok}&page={page}"
                res = requests.get(url, headers=headers, timeout=5)
                res.encoding = 'euc-kr'
                tables = pd.read_html(res.text)
                df_page = tables[1].dropna(subset=['종목명'])
                for _, row in df_page.iterrows():
                    name = str(row['종목명']).strip()
                    if not name or name == 'nan':
                        continue
                    marcap = float(row['시가총액']) * 100_000_000 if pd.notna(row['시가총액']) else 0
                    records.append({
                        'Code': '',
                        'Name': name,
                        'Market': mkt,
                        'Marcap': marcap,
                        'Close': float(row['현재가']) if pd.notna(row['현재가']) else 0,
                        'Volume': float(row['거래량']) if pd.notna(row['거래량']) else 0
                    })
        # 네이버 종목코드 매핑 (KIND 상장법인목록 백업)
        kind_url = "http://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13"
        df_kind = pd.read_html(kind_url, header=0)[0]
        df_kind['Code'] = df_kind['종목코드'].astype(str).str.zfill(6)
        code_map = dict(zip(df_kind['회사명'].str.strip(), df_kind['Code']))

        df_naver = pd.DataFrame(records)
        df_naver['Code'] = df_naver['Name'].map(code_map)
        df_naver = df_naver.dropna(subset=['Code']).reset_index(drop=True)
        if not df_naver.empty:
            return df_naver
    except Exception:
        pass

    return pd.DataFrame()

# ---------------------------------------------------------
# 4. 미국 대표 종목 리스트 조회 (S&P500 / 나스닥100)
# ---------------------------------------------------------
@st.cache_data(ttl=3600 * 12)
def get_us_stock_list():
    try:
        df_sp = fdr.StockListing('S&P500')
        df_sp['Market'] = 'S&P500'
        df_sp = df_sp.rename(columns={'Symbol': 'Code'})
        return df_sp[['Code', 'Name', 'Market', 'Sector']].drop_duplicates(subset=['Code']).reset_index(drop=True)
    except Exception:
        fallback = [
            ("NVDA", "NVIDIA", "NASDAQ"), ("AAPL", "Apple", "NASDAQ"),
            ("MSFT", "Microsoft", "NASDAQ"), ("AVGO", "Broadcom", "NASDAQ"),
            ("AMZN", "Amazon", "NASDAQ"), ("META", "Meta Platforms", "NASDAQ"),
            ("GOOGL", "Alphabet", "NASDAQ"), ("LLY", "Eli Lilly", "NYSE"),
            ("WMT", "Walmart", "NYSE"), ("COST", "Costco", "NASDAQ"),
            ("PANW", "Palo Alto Networks", "NASDAQ"), ("CRWD", "CrowdStrike", "NASDAQ"),
            ("PYPL", "PayPal", "NASDAQ"), ("RKLB", "Rocket Lab", "NASDAQ")
        ]
        return pd.DataFrame(fallback, columns=['Code', 'Name', 'Market'])

# ---------------------------------------------------------
# 5. 개별 종목 5대 대가 프레임 정밀 분석 함수
# ---------------------------------------------------------
@st.cache_data(ttl=900)
def analyze_single_stock(symbol, market="KR"):
    yf_ticker = symbol
    if market == "KR" and not symbol.endswith((".KS", ".KQ")):
        yf_ticker = f"{symbol}.KS"

    hist = yf.download(yf_ticker, period="1y", progress=False)
    if (hist is None or hist.empty) and market == "KR":
        yf_ticker = f"{symbol}.KQ"
        hist = yf.download(yf_ticker, period="1y", progress=False)

    if hist is None or hist.empty or len(hist) < 60:
        return None

    if isinstance(hist.columns, pd.MultiIndex):
        hist.columns = hist.columns.get_level_values(0)

    close = hist['Close'].dropna()
    volume = hist['Volume'].dropna()
    curr_price = float(close.iloc[-1])
    prev_price = float(close.iloc[-2])
    chg_pct = (curr_price - prev_price) / prev_price * 100

    ma20 = float(close.rolling(20).mean().iloc[-1])
    ma60 = float(close.rolling(60).mean().iloc[-1])
    ma120 = float(close.rolling(120).mean().iloc[-1]) if len(close) >= 120 else ma60
    ma200 = float(close.rolling(200).mean().iloc[-1]) if len(close) >= 200 else ma120
    high_52w = float(close.max())
    low_52w = float(close.min())
    vol_avg20 = float(volume.rolling(20).mean().iloc[-1])
    vol_ratio = float(volume.iloc[-1]) / vol_avg20 if vol_avg20 > 0 else 1.0

    # 재무 펀더멘털 (yfinance info)
    info = {}
    try:
        info = yf.Ticker(yf_ticker).info or {}
    except Exception:
        info = {}

    per = info.get('trailingPE') or info.get('forwardPE')
    pbr = info.get('priceToBook')
    roe = info.get('returnOnEquity')
    rev_growth = info.get('revenueGrowth')
    op_margin = info.get('operatingMargins')
    div_yield = info.get('dividendYield')
    name = info.get('shortName') or symbol

    # 5대 대가 그룹별 점수 (100점 만점 환산)
    # A. 가성비 성장 (린치/오닐)
    score_a = 50
    if rev_growth and rev_growth > 0.15:
        score_a += 25
    if per and 0 < per < 20:
        score_a += 25

    # B. 경제적 해자 (버핏/멍거/스미스)
    score_b = 40
    if roe and roe > 0.12:
        score_b += 30
    if op_margin and op_margin > 0.12:
        score_b += 30

    # C. 역발상 저평가 (막스/그린블라트/클라만)
    score_c = 40
    if pbr and pbr < 1.2:
        score_c += 30
    if div_yield and div_yield > 0.025:
        score_c += 30

    # D. 주도주 모멘텀 (미너비니/쟁거/와인스타인)
    score_d = 30
    if curr_price > ma60 > ma120:
        score_d += 35
    if curr_price >= high_52w * 0.85:
        score_d += 35

    # E. 순수 프라이스 액션 (리버모어/다비스/브룩스)
    score_e = 30
    if curr_price > ma20 and chg_pct > 0:
        score_e += 35
    if vol_ratio >= 1.5:
        score_e += 35

    return {
        "ticker": yf_ticker,
        "name": name,
        "curr": curr_price,
        "chg_pct": chg_pct,
        "ma20": ma20,
        "ma60": ma60,
        "ma200": ma200,
        "high_52w": high_52w,
        "low_52w": low_52w,
        "vol_ratio": vol_ratio,
        "per": per,
        "pbr": pbr,
        "roe": roe * 100 if roe else None,
        "rev_growth": rev_growth * 100 if rev_growth else None,
        "op_margin": op_margin * 100 if op_margin else None,
        "div_yield": div_yield * 100 if div_yield else None,
        "scores": {
            "그룹 A (가성비 성장·실적)": min(score_a, 100),
            "그룹 B (경제적 해자·현금흐름)": min(score_b, 100),
            "그룹 C (역발상 저평가·환원)": min(score_c, 100),
            "그룹 D (주도주·수급 모멘텀)": min(score_d, 100),
            "그룹 E (순수 차트·돌파 액션)": min(score_e, 100),
        },
        "hist": hist
    }

# ---------------------------------------------------------
# 6. UI 렌더링
# ---------------------------------------------------------
col_head1, col_head2 = st.columns([3, 1])
with col_head1:
    st.markdown('<div class="main-title">📈 Charles_투자대가 스크리닝 PRO</div>', unsafe_allow_html=True)
with col_head2:
    market_choice = st.radio(
        "시장 선택",
        ["🇰🇷 한국 주식 (KRX)", "🇺🇸 미국 주식 (S&P·나스닥·다우)"],
        label_visibility="collapsed"
    )

is_kr = "한국" in market_choice
market_code = "KR" if is_kr else "US"

# 종목 데이터 로드
with st.spinner(f"{'🇰🇷 한국 주식(코스피·코스닥)' if is_kr else '🇺🇸 미국 주식'} 전 종목 데이터 수집 및 분석 중..."):
    df_all = get_kr_stock_list() if is_kr else get_us_stock_list()

# 상단 검색창
if not df_all.empty:
    options = [""] + [f"{row['Name']} ({row['Code']})" for _, row in df_all.iterrows()]
else:
    options = [""]

selected_item = st.selectbox(
    "🔍 종목명 또는 티커를 입력하세요 (예: 삼성전자, 레인보우로보틱스, NVDA, AAPL)",
    options=options,
    index=0
)

# 시장 신호등 배너
sig = get_market_signal(market_code)
if sig:
    if sig["is_bull"]:
        st.markdown(
            f'<div class="signal-box signal-bull">🚦 시장 신호등: 🟢 강세·상승 구간 — {sig["label"]}({sig["curr"]:,.1f})가 장기 200일선({sig["ma200"]:,.1f}) 위에 위치합니다. 주도주 돌파 및 추세 추종 전략이 유효합니다.</div>',
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            f'<div class="signal-box signal-bear">🚦 시장 신호등: 🔴 약세·하락 구간 (현금 비중 확대 및 방어 구간) — {sig["label"]}({sig["curr"]:,.1f})가 장기 200일선({sig["ma200"]:,.1f}) 아래에 위치합니다. 무리한 추격 돌파를 자제하고 손절가를 엄격히 준수하세요.</div>',
            unsafe_allow_html=True
        )

# ---------------------------------------------------------
# 7. 선택 종목 정밀 분석 결과 vs 전체 시장 스크리닝 테이블
# ---------------------------------------------------------
if selected_item:
    code = selected_item.split("(")[-1].replace(")", "").strip()
    with st.spinner(f"{selected_item} 5대 대가 프레임 정밀 분석 중..."):
        res = analyze_single_stock(code, market_code)

    if res:
        st.subheader(f"📊 {res['name']} ({res['ticker']}) — 5대 대가 통합 스코어카드")
        m1, m2, m3, m4 = st.columns(4)
        unit = "원" if is_kr else "$"
        fmt = ",.0f" if is_kr else ",.2f"
        m1.metric("현재가", f"{res['curr']:{fmt}}{unit}", f"{res['chg_pct']:+.2f}%")
        m2.metric("20일 / 60일 이평선", f"{res['ma20']:{fmt}} / {res['ma60']:{fmt}}")
        m3.metric("PER / PBR", f"{res['per']:.1f}배" if res['per'] else "N/A", f"PBR {res['pbr']:.2f}배" if res['pbr'] else "")
        m4.metric("ROE / 거래량비율", f"{res['roe']:.1f}%" if res['roe'] else "N/A", f"20일 평균 대비 {res['vol_ratio']:.1f}배")

        st.markdown("#### 🏆 5대 대가 그룹별 적합도 점수")
        score_df = pd.DataFrame({
            "대가 프레임": list(res["scores"].keys()),
            "적합도 점수 (100점 만점)": list(res["scores"].values())
        })
        st.bar_chart(score_df.set_index("대가 프레임"))

        st.markdown("#### 📈 최근 1년 주가 및 이동평균선 추이")
        chart_df = res["hist"][['Close']].copy()
        chart_df['MA20'] = chart_df['Close'].rolling(20).mean()
        chart_df['MA60'] = chart_df['Close'].rolling(60).mean()
        chart_df['MA200'] = chart_df['Close'].rolling(200).mean()
        st.line_chart(chart_df)
    else:
        st.warning("해당 종목의 시세 데이터를 불러오지 못했습니다. 다른 종목을 선택해 주세요.")

else:
    if df_all.empty:
        st.warning("현재 KRX 데이터 서버 접속이 지연되고 있습니다. 잠시 후 새로고침하거나 우측 상단에서 '미국 주식'을 선택해 주세요.")
    else:
        st.subheader(f"📋 {'🇰🇷 국내' if is_kr else '🇺🇸 미국'} 상장 종목 스크리닝 리스트 (총 {len(df_all):,}개 로드 완료)")
        display_df = df_all.copy()
        if is_kr and 'Marcap' in display_df.columns:
            # 시총 1,000억 미만 및 동전주(1,000원 미만) 기본 필터 옵션
            col_f1, col_f2 = st.columns(2)
            with col_f1:
                min_cap = st.checkbox("시총 1,000억 원 이상만 보기 (잡주 필터)", value=True)
            with col_f2:
                no_penny = st.checkbox("동전주(1,000원 미만) 제외", value=True)

            if min_cap:
                display_df = display_df[display_df['Marcap'] >= 100_000_000_000]
            if no_penny and 'Close' in display_df.columns:
                display_df = display_df[display_df['Close'] >= 1000]

            display_df['시가총액(억)'] = (display_df['Marcap'] / 100_000_000).round(0)
            show_cols = [c for c in ['Code', 'Name', 'Market', 'Close', '시가총액(억)', 'Volume'] if c in display_df.columns]
            st.dataframe(display_df[show_cols].sort_values(by='시가총액(억)', ascending=False), use_container_width=True, height=500)
        else:
            st.dataframe(display_df, use_container_width=True, height=500)
