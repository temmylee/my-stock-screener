import streamlit as st
import pandas as pd
import numpy as np
import requests
import xml.etree.ElementTree as ET
from io import StringIO
from datetime import datetime, timedelta
import FinanceDataReader as fdr
from google import genai
from google.genai import types
from concurrent.futures import ThreadPoolExecutor

# 페이지 기본 설정
st.set_page_config(page_title="Charles_투자대가 스크리닝 PRO", page_icon="📈", layout="wide")

# 전역 스타일: STEP별 큰 테두리 박스, 탭 버튼 대형화, 소제목 축소
st.markdown("""
<style>
/* 개별 진단 metric 크기 */
[data-testid="stMetricValue"] {
    font-size: 1.4rem !important;
    line-height: 1.2 !important;
}
[data-testid="stMetricLabel"] {
    font-size: 0.85rem !important;
}
[data-testid="stMetricDelta"] {
    font-size: 0.78rem !important;
}

/* STEP 1, 2, 3 큰 테두리 컨테이너 강조 */
[data-testid="stVerticalBlockBorderWrapper"] {
    border: 2px solid rgba(150, 150, 150, 0.38) !important;
    border-radius: 14px !important;
    padding: 18px 22px !important;
    margin-bottom: 18px !important;
    background-color: rgba(128, 128, 128, 0.04) !important;
}

/* [첫 번째 사진 영역] 대가별 탭 메뉴 글자 크기 대폭 확대 */
.stTabs [data-baseweb="tab-list"] {
    gap: 10px !important;
    background-color: rgba(128, 128, 128, 0.14) !important;
    padding: 12px 14px !important;
    border-radius: 12px !important;
    border: 1px solid rgba(128, 128, 128, 0.28) !important;
    margin-bottom: 16px !important;
    flex-wrap: wrap !important;
}
.stTabs [data-baseweb="tab"] {
    height: auto !important;
    padding: 13px 20px !important;
    border-radius: 9px !important;
    background-color: rgba(128, 128, 128, 0.16) !important;
    border: 1px solid rgba(128, 128, 128, 0.28) !important;
    transition: all 0.2s ease !important;
}
.stTabs [data-baseweb="tab"] p {
    font-size: 20.5px !important;
    font-weight: 800 !important;
    margin: 0 !important;
    letter-spacing: -0.3px !important;
}
.stTabs [aria-selected="true"] {
    background-color: rgba(255, 75, 75, 0.20) !important;
    border: 2px solid #ff4b4b !important;
}
.stTabs [aria-selected="true"] p {
    color: #ff4b4b !important;
    font-weight: 900 !important;
}
.stTabs [data-baseweb="tab-highlight"],
.stTabs [data-baseweb="tab-border"] {
    display: none !important;
}

/* STEP 헤더 스타일 */
.step-header {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 12px;
    padding-bottom: 8px;
    border-bottom: 1px solid rgba(128, 128, 128, 0.25);
}
.step-badge {
    font-size: 13px;
    font-weight: 800;
    padding: 3px 10px;
    border-radius: 6px;
    color: #fff;
}
.step-title {
    font-size: 19px;
    font-weight: 800;
}
.step-desc {
    font-size: 13.5px;
    color: #999;
    margin-left: auto;
}
</style>
""", unsafe_allow_html=True)

# API 키 로드
try:
    GEMINI_API_KEY = st.secrets["GEMINI_API_KEY"]
    client = genai.Client(api_key=GEMINI_API_KEY)
except Exception:
    st.error("⚠️ Streamlit Secrets에 GEMINI_API_KEY가 설정되지 않았습니다.")
    st.stop()

# 색상 헬퍼 (한국 기준: 상승/강세=붉은색, 보통/중립=초록색, 하락/약세=파란색)
COLOR_RED = "#ff4b4b"
COLOR_GREEN = "#22c55e"
COLOR_BLUE = "#3b82f6"

def get_rs_color_and_label(rs_score):
    if rs_score >= 80:
        return COLOR_RED, "강세 (주도주)"
    elif rs_score >= 50:
        return COLOR_GREEN, "보통 (중립)"
    else:
        return COLOR_BLUE, "약세 (부진)"

# 상단 타이틀 및 시장 전환 스위치
col_title, col_market = st.columns([3, 1.4])
with col_title:
    st.title("📈 Charles_투자대가 스크리닝 PRO")
with col_market:
    st.write("")
    market_mode = st.radio(
        "시장 선택",
        ["🇰🇷 한국 주식 (KRX)", "🇺🇸 미국 주식 (S&P·나스닥·다우)"],
        horizontal=True,
        label_visibility="collapsed"
    )

is_korea = market_mode.startswith("🇰🇷")

# 사이드바 필터
with st.sidebar:
    st.header("⚙️ 시장별 필터 설정")
    if is_korea:
        min_cap_kr = st.number_input("최소 시가총액 (억원)", value=1500, step=500)
        min_amt_kr = st.number_input("최소 거래대금 (억원)", value=30, step=10)
    else:
        min_cap_us = st.number_input("최소 시가총액 (Billion $, 십억달러)", value=10.0, step=2.0, help="10B = 약 14조원 이상 대형주")
        min_amt_us = st.number_input("최소 20일 평균 거래대금 (Million $)", value=50.0, step=10.0, help="50M = 약 700억원 이상 유동성")

    top_n = st.slider("탭별 추출 종목 수", 3, 10, 5)
    scan_btn = st.button(
        f"🚀 {'한국' if is_korea else '미국(S&P·나스닥·다우)'} 실시간 스캔",
        type="primary",
        use_container_width=True
    )
    st.markdown("---")
    st.markdown("""
    **📌 4대 퀀트 엔진 및 색상 기준**
    * **🧭 시장 나침반:** <span style='color:#ff4b4b;font-weight:bold;'>상승장</span> / <span style='color:#22c55e;font-weight:bold;'>중립장</span> / <span style='color:#3b82f6;font-weight:bold;'>하락장</span>
    * **💪 상대강도(RS):** <span style='color:#ff4b4b;font-weight:bold;'>80↑ 강세</span> / <span style='color:#22c55e;font-weight:bold;'>50~79 보통</span> / <span style='color:#3b82f6;font-weight:bold;'>50↓ 약세</span>
    * **🔥 VCP 패턴:** <span style='color:#ff4b4b;font-weight:bold;'>포착 완료</span> / <span style='color:#3b82f6;font-weight:bold;'>미포착</span>
    * **🛡️ 권장 손절가:** 피벗 -7% / 20일선 기준 손절가
    """, unsafe_allow_html=True)

# =====================================================================
# 1. [시장 나침반] 지수 추세 분석 함수 (상승=붉은색, 중립=초록색, 하락=파란색)
# =====================================================================
@st.cache_data(ttl=3600, show_spinner=False)
def get_market_compass(is_kr):
    try:
        if is_kr:
            df_idx = fdr.DataReader('KS11', (datetime.now() - timedelta(days=320)).strftime("%Y-%m-%d"))
            idx_name = "KOSPI 지수"
            close = df_idx['Close'].dropna()
        else:
            headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
            r = requests.get("https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC?range=1y&interval=1d", headers=headers, timeout=6).json()
            closes = r['chart']['result'][0]['indicators']['quote'][0]['close']
            close = pd.Series([c for c in closes if c is not None])
            idx_name = "S&P 500 지수"

        curr = float(close.iloc[-1])
        ma50 = float(close.rolling(50).mean().iloc[-1])
        ma200 = float(close.rolling(200).mean().iloc[-1])
        ret_3m = ((curr - float(close.iloc[-63])) / float(close.iloc[-63])) * 100
        ret_6m = ((curr - float(close.iloc[-126])) / float(close.iloc[-126])) * 100
        ret_12m = ((curr - float(close.iloc[0])) / float(close.iloc[0])) * 100

        if curr > ma50 and ma50 > ma200:
            title = "🔺 상승장 (적극 돌파매수 구간)"
            desc = f"{idx_name} {curr:,.1f} — 50일선({ma50:,.1f})·200일선({ma200:,.1f}) 정배열 상승 중. 신고가 돌파 매매 유리."
            color = COLOR_RED
            bg = "rgba(255, 75, 75, 0.14)"
        elif curr > ma200:
            title = "🟢 중립·혼조장 (선별적 분할매수 구간)"
            desc = f"{idx_name} {curr:,.1f} — 200일선({ma200:,.1f}) 지지, 50일선({ma50:,.1f}) 부근 매물 소화 중. VCP·RS 80↑ 주도주 압축 접근."
            color = COLOR_GREEN
            bg = "rgba(34, 197, 94, 0.14)"
        else:
            title = "🔻 하락·약세장 (현금 비중 확대 및 방어 구간)"
            desc = f"{idx_name} {curr:,.1f} — 장기 200일선({ma200:,.1f}) 하회 중. 무리한 추격 매수 자제 및 손절가 엄수."
            color = COLOR_BLUE
            bg = "rgba(59, 130, 246, 0.14)"

        return title, desc, color, bg, (ret_3m, ret_6m, ret_12m)
    except Exception:
        return "🟢 시장 데이터 확인 중", "지수 추세 계산 중", COLOR_GREEN, "rgba(34, 197, 94, 0.12)", (0.0, 0.0, 0.0)

# =====================================================================
# 2. 공통 기술적 지표(미너비니·리버모어·와인스타인·VCP·손절가·RS) 계산
# =====================================================================
def calc_technical_metrics(close, high, low, volume, idx_returns):
    if len(close) < 200:
        return None

    curr_price = float(close.iloc[-1])
    prev_price = float(close.iloc[-2])
    high_6m = float(high.iloc[-121:-1].max())
    high_52w = float(high.iloc[:-1].max())
    low_52w = float(low.iloc[:-1].min())

    diff_6m = ((curr_price - high_6m) / high_6m) * 100
    diff_52w = ((curr_price - high_52w) / high_52w) * 100

    avg_vol_20 = float(volume.iloc[-21:-1].mean())
    last_vol = float(volume.iloc[-1])
    vol_ratio = (last_vol / avg_vol_20) * 100 if avg_vol_20 > 0 else 0
    avg_amt_m = (curr_price * avg_vol_20) / 1_000_000

    ma20 = float(close.rolling(20).mean().iloc[-1])
    ma50 = float(close.rolling(50).mean().iloc[-1])
    ma150 = float(close.rolling(150).mean().iloc[-1])
    ma150_1m_ago = float(close.rolling(150).mean().iloc[-21])
    ma200 = float(close.rolling(200).mean().iloc[-1])
    ma200_1m_ago = float(close.rolling(200).mean().iloc[-21])

    is_uptrend = (curr_price > ma50) and (ma50 >= ma150)
    is_above_200 = (curr_price > ma200)

    pass_minervini = (
        (curr_price > ma150) and (curr_price > ma200) and
        (ma150 > ma200) and (ma200 > ma200_1m_ago) and
        (curr_price >= low_52w * 1.30) and (curr_price >= high_52w * 0.75)
    )

    diff_ma150 = ((curr_price - ma150) / ma150) * 100
    pass_weinstein = (
        (0.0 <= diff_ma150 <= 12.0) and
        (ma150 > ma150_1m_ago) and
        (curr_price > prev_price) and
        (vol_ratio >= 130)
    )

    daily_range_pct = ((high - low) / close) * 100
    recent_10d_vol = float(daily_range_pct.iloc[-11:-1].mean())
    prev_30d_vol = float(daily_range_pct.iloc[-41:-11].mean())
    is_vcp = (prev_30d_vol > 0) and (recent_10d_vol <= prev_30d_vol * 0.75)

    r3 = ((curr_price - float(close.iloc[-63])) / float(close.iloc[-63])) * 100 - idx_returns[0]
    r6 = ((curr_price - float(close.iloc[-126])) / float(close.iloc[-126])) * 100 - idx_returns[1]
    r12 = ((curr_price - float(close.iloc[0])) / float(close.iloc[0])) * 100 - idx_returns[2]
    rs_raw = (r3 * 0.4) + (r6 * 0.3) + (r12 * 0.3)
    rs_est_score = int(np.clip(50 + rs_raw * 0.8, 1, 99))

    stop_7pct = curr_price * 0.93
    stop_loss = max(stop_7pct, ma20) if ma20 < curr_price else stop_7pct
    stop_pct = ((stop_loss - curr_price) / curr_price) * 100

    return {
        'curr_price': curr_price,
        'avg_amt_m': round(avg_amt_m, 1),
        'diff_6m': round(diff_6m, 1),
        'diff_52w': round(diff_52w, 1),
        'vol_ratio': int(vol_ratio),
        'is_uptrend': is_uptrend,
        'is_above_200': is_above_200,
        'pass_minervini': pass_minervini,
        'pass_weinstein': pass_weinstein,
        'is_vcp': is_vcp,
        'rs_raw': rs_raw,
        'rs_est': rs_est_score,
        'stop_loss': stop_loss,
        'stop_pct': round(stop_pct, 1)
    }

# =====================================================================
# 3. [한국·미국 통합] 종목 목록 수집
# =====================================================================
@st.cache_data(ttl=21600, show_spinner=False)
def get_kr_stock_list():
    try:
        df_all = fdr.StockListing('KRX')
        if df_all is not None and not df_all.empty:
            df_all['Marcap'] = pd.to_numeric(df_all['Marcap'], errors='coerce').fillna(0)
            df_all['Amount'] = pd.to_numeric(df_all['Amount'], errors='coerce').fillna(0)
            return df_all
    except Exception:
        pass

    headers = {'User-Agent': 'Mozilla/5.0'}
    records = []
    for market in ['KOSPI', 'KOSDAQ']:
        for page in range(1, 25):
            try:
                url = f"https://m.stock.naver.com/api/stocks/marketValue/{market}?page={page}&pageSize=100"
                res = requests.get(url, headers=headers, timeout=5).json()
                stocks = res.get('stocks', [])
                if not stocks:
                    break
                for s in stocks:
                    code = str(s.get('itemCode', '')).strip()
                    if not code.isdigit() or len(code) != 6:
                        continue
                    name = str(s.get('stockName', '')).strip()
                    mcap_uk = float(str(s.get('marketValue', '0')).replace(',', '').strip() or 0)
                    amt_mil = float(str(s.get('accumulatedTradingValue', '0')).replace(',', '').strip() or 0)
                    records.append({
                        'Code': code,
                        'Name': name,
                        'Market': market,
                        'Marcap': mcap_uk * 100_000_000,
                        'Amount': amt_mil * 1_000_000
                    })
            except Exception:
                break

    if records:
        return pd.DataFrame(records)

    return pd.DataFrame(columns=['Code', 'Name', 'Market', 'Marcap', 'Amount'])

@st.cache_data(ttl=43200, show_spinner=False)
def get_us_universe_all():
    candidates = []
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Accept': 'application/json, text/plain, */*',
        'Origin': 'https://www.nasdaq.com',
        'Referer': 'https://www.nasdaq.com/'
    }
    for exchange in ['nasdaq', 'nyse']:
        try:
            url = f"https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=3500&exchange={exchange}"
            res = requests.get(url, headers=headers, timeout=10).json()
            rows = res.get('data', {}).get('table', {}).get('rows', [])
            for r in rows:
                sym = str(r.get('symbol', '')).strip()
                if not sym or '^' in sym or '/' in sym or '.' in sym:
                    continue
                try:
                    mcap = float(str(r.get('marketCap', '0')).replace(',', '').strip())
                except ValueError:
                    continue
                mcap_b = mcap / 1_000_000_000
                if mcap_b >= 2.0:
                    candidates.append({
                        'ticker': sym,
                        'name': str(r.get('name', sym)).split(' Common Stock')[0].split(' Inc')[0][:30],
                        'sector': str(r.get('sector') or r.get('industry') or exchange.upper()),
                        'exchange': exchange.upper(),
                        'marcap_b': round(mcap_b, 1)
                    })
        except Exception:
            continue

    if not candidates:
        try:
            sp = fdr.StockListing('S&P500')
            for _, r in sp.iterrows():
                sym = str(r['Symbol']).replace('.', '-').strip()
                candidates.append({
                    'ticker': sym,
                    'name': str(r['Name'])[:30],
                    'sector': str(r.get('Sector', 'US Equity')),
                    'exchange': 'S&P500',
                    'marcap_b': 25.0
                })
        except Exception:
            pass

    seen = set()
    unique_list = []
    candidates.sort(key=lambda x: x['marcap_b'], reverse=True)
    for c in candidates:
        if c['ticker'] not in seen:
            seen.add(c['ticker'])
            unique_list.append(c)
    return unique_list

@st.cache_data(ttl=21600, show_spinner=False)
def get_autocomplete_options():
    options = ["🔍 클릭 후 종목명 또는 티커를 입력하세요 (예: 삼성전자, 레인보우로보틱스, NVDA, AAPL)"]
    try:
        df_kr = get_kr_stock_list()
        for _, r in df_kr.iterrows():
            code = str(r['Code']).zfill(6)
            name = str(r['Name']).strip()
            mkt = str(r.get('Market', 'KRX'))
            options.append(f"🇰🇷 {name} ({code}) | {mkt}")
    except Exception:
        pass

    try:
        us_list = get_us_universe_all()
        for u in us_list:
            options.append(f"🇺🇸 {u['ticker']} - {u['name']} | {u['exchange']}")
    except Exception:
        pass

    return options

# =====================================================================
# 4. [한국 주식] 데이터 수집 함수
# =====================================================================
def fetch_kr_stock_profile(row_dict, one_year_ago, idx_returns):
    ticker = str(row_dict['Code']).zfill(6)
    name = row_dict['Name']
    marcap_uk = int(row_dict['Marcap'] // 100_000_000)
    amount_uk = int(row_dict['Amount'] // 100_000_000)

    try:
        ohlcv = fdr.DataReader(ticker, one_year_ago)
        tech = calc_technical_metrics(ohlcv['Close'], ohlcv['High'], ohlcv['Low'], ohlcv['Volume'], idx_returns)
        if not tech:
            return None

        headers = {'User-Agent': 'Mozilla/5.0'}
        sector = "일반"
        try:
            basic_res = requests.get(f"https://m.stock.naver.com/api/stock/{ticker}/basic", headers=headers, timeout=3).json()
            sector = basic_res.get('industryCodeName') or basic_res.get('stockExchangeType', {}).get('name') or "일반"
        except Exception:
            pass

        res = requests.get(f"https://m.stock.naver.com/api/stock/{ticker}/finance/annual", headers=headers, timeout=4).json()
        rows = res['financeInfo']['rowList']

        def extract_vals(keyword):
            target = next((r for r in rows if keyword in r['title']), None)
            if not target or 'columns' not in target:
                return []
            vals = []
            for v in target['columns'].values():
                s = str(v.get('value', '')).replace(',', '').strip()
                try:
                    vals.append(float(s))
                except ValueError:
                    pass
            return vals

        op_vals = extract_vals('영업이익')
        opm_vals = extract_vals('영업이익률')
        roe_vals = extract_vals('ROE')
        debt_vals = extract_vals('부채비율')
        per_vals = extract_vals('PER')
        pbr_vals = extract_vals('PBR')

        growth_rate = ((op_vals[-1] - op_vals[-2]) / op_vals[-2] * 100) if (len(op_vals) >= 2 and op_vals[-2] > 0) else 0.0
        opm = opm_vals[-1] if opm_vals else 0.0
        roe = roe_vals[-1] if roe_vals else 0.0
        debt = debt_vals[-1] if debt_vals else 999.0
        per = per_vals[-1] if (per_vals and per_vals[-1] > 0) else 0.0
        pbr = pbr_vals[-1] if (pbr_vals and pbr_vals[-1] > 0) else 99.0
        peg = (per / growth_rate) if (per > 0 and growth_rate > 0) else 99.0

        curr_p = int(tech['curr_price'])
        stop_p = int(tech['stop_loss'])
        if amount_uk == 0:
            amount_uk = int((curr_p * float(ohlcv['Volume'].iloc[-1])) // 100_000_000)
        marcap_str = f"{marcap_uk / 10000:.1f}조원" if marcap_uk >= 10000 else f"{marcap_uk:,}억원"

        return {
            '시장': 'KR',
            '종목코드': ticker,
            '종목명': name,
            '업종': sector,
            '시가총액_정렬': marcap_uk,
            '시가총액_표시': marcap_str,
            '종가_표시': f"{curr_p:,}원",
            '손절가_표시': f"{stop_p:,}원<br><span style='font-size:13px; color:{COLOR_BLUE};'>({tech['stop_pct']}%)</span>",
            '6개월최고가대비': tech['diff_6m'],
            '52주최고가대비': tech['diff_52w'],
            '거래대금_정렬': amount_uk,
            '거래대금_표시': f"{amount_uk:,}억원",
            '거래량비율': tech['vol_ratio'],
            '정배열': tech['is_uptrend'],
            '미너비니통과': tech['pass_minervini'],
            '와인스타인통과': tech['pass_weinstein'],
            'VCP포착': tech['is_vcp'],
            'RS_RAW': tech['rs_raw'],
            'RS_SCORE': tech['rs_est'],
            '이익성장률': round(growth_rate, 1),
            '영업이익률': round(opm, 1),
            'ROE': round(roe, 1),
            '부채비율': round(debt, 1),
            'PER': round(per, 1),
            'PBR': round(pbr, 2),
            'PEG': round(peg, 2)
        }
    except Exception:
        return None

def fetch_kr_news_and_supply(ticker):
    headers = {'User-Agent': 'Mozilla/5.0'}
    news_titles = []
    supply_info = "수급 데이터 없음"
    try:
        news_res = requests.get(f"https://m.stock.naver.com/api/news/stock/{ticker}?pageSize=5&page=1", headers=headers, timeout=4).json()
        if isinstance(news_res, list):
            for group in news_res:
                for item in group.get('items', []):
                    title = item.get('title', '').replace('&quot;', '"').replace('&amp;', '&')
                    if title:
                        news_titles.append(title)
    except Exception:
        pass
    try:
        trend_res = requests.get(f"https://m.stock.naver.com/api/stock/{ticker}/trend", headers=headers, timeout=4).json()
        if isinstance(trend_res, list) and len(trend_res) > 0:
            latest = trend_res[0]
            supply_info = f"최근일 외국인 {latest.get('foreignPureBuyQuant', '0')}주, 기관 {latest.get('organPureBuyQuant', '0')}주 순매수"
    except Exception:
        pass
    return (" / ".join(news_titles[:4]) if news_titles else "최근 특이 뉴스 없음"), supply_info

# =====================================================================
# 5. [미국 주식] 차트 + 실제 재무(시가총액 포함)/뉴스 수집 엔진
# =====================================================================
def get_us_1y_ohlcv(ticker):
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'}
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=1y&interval=1d"
        r = requests.get(url, headers=headers, timeout=5)
        if r.status_code == 200:
            data = r.json()['chart']['result'][0]
            q = data['indicators']['quote'][0]
            df = pd.DataFrame({
                'Close': q['close'],
                'High': q['high'],
                'Low': q['low'],
                'Volume': q['volume']
            }).dropna()
            if len(df) >= 200:
                return df
    except Exception:
        pass

    try:
        stooq_url = f"https://stooq.com/q/d/l/?s={ticker.lower()}.us&i=d"
        r = requests.get(stooq_url, timeout=6)
        if r.status_code == 200 and "Date,Open,High,Low,Close,Volume" in r.text:
            df = pd.read_csv(StringIO(r.text)).tail(260)
            if len(df) >= 200:
                return df[['Close', 'High', 'Low', 'Volume']].dropna()
    except Exception:
        pass

    return None

def fetch_us_real_fundamentals(ticker, tech, fallback_marcap_b=0.0):
    est_growth = round(max(5.0, min(65.0, 12.0 + tech['rs_raw'] * 0.4)), 1)
    est_per = round(max(10.0, min(45.0, 18.0 + (tech['diff_52w'] + 20) * 0.4)), 1)
    result = {
        'growth': est_growth,
        'opm': 14.0,
        'roe': 16.0,
        'debt': 65.0,
        'per': est_per,
        'pbr': 3.2,
        'peg': round(est_per / est_growth, 2),
        'marcap_b': fallback_marcap_b if fallback_marcap_b > 0 else None,
        'name': ticker,
        'sector': 'US Equity'
    }

    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        q7_url = f"https://query1.finance.yahoo.com/v7/finance/quote?symbols={ticker}"
        r7 = requests.get(q7_url, headers=headers, timeout=4)
        if r7.status_code == 200:
            q_list = r7.json().get('quoteResponse', {}).get('result', [])
            if q_list:
                q_item = q_list[0]
                if q_item.get('marketCap'):
                    result['marcap_b'] = round(float(q_item['marketCap']) / 1_000_000_000, 1)
                if q_item.get('shortName'):
                    result['name'] = q_item['shortName']
                if q_item.get('forwardPE') and float(q_item['forwardPE']) > 0:
                    result['per'] = round(float(q_item['forwardPE']), 1)
                elif q_item.get('trailingPE') and float(q_item['trailingPE']) > 0:
                    result['per'] = round(float(q_item['trailingPE']), 1)
                if q_item.get('priceToBook') and float(q_item['priceToBook']) > 0:
                    result['pbr'] = round(float(q_item['priceToBook']), 2)
    except Exception:
        pass

    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        url = f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/{ticker}?modules=financialData,defaultKeyStatistics,price,summaryProfile"
        r = requests.get(url, headers=headers, timeout=4)
        if r.status_code == 200:
            res = r.json()['quoteSummary']['result'][0]
            fin = res.get('financialData', {})
            ks = res.get('defaultKeyStatistics', {})
            pr = res.get('price', {})
            sp = res.get('summaryProfile', {})

            if pr.get('shortName'):
                result['name'] = pr['shortName']
            if sp.get('sector'):
                result['sector'] = sp['sector']
            mcap_raw = pr.get('marketCap', {}).get('raw')
            if mcap_raw:
                result['marcap_b'] = round(mcap_raw / 1_000_000_000, 1)

            eg = fin.get('earningsGrowth', {}).get('raw') or fin.get('revenueGrowth', {}).get('raw')
            if eg is not None:
                result['growth'] = round(eg * 100, 1)

            opm = fin.get('operatingMargins', {}).get('raw')
            if opm is not None:
                result['opm'] = round(opm * 100, 1)

            roe = fin.get('returnOnEquity', {}).get('raw')
            if roe is not None:
                result['roe'] = round(roe * 100, 1)

            dte = fin.get('debtToEquity', {}).get('raw')
            if dte is not None:
                result['debt'] = round(dte, 1)

            fpe = ks.get('forwardPE', {}).get('raw')
            if fpe is not None and fpe > 0:
                result['per'] = round(fpe, 1)

            pb = ks.get('priceToBook', {}).get('raw')
            if pb is not None and pb > 0:
                result['pbr'] = round(pb, 2)

            peg = ks.get('pegRatio', {}).get('raw')
            if peg is not None and peg > 0:
                result['peg'] = round(peg, 2)
            elif result['per'] > 0 and result['growth'] > 0:
                result['peg'] = round(result['per'] / result['growth'], 2)
    except Exception:
        pass

    return result

def fetch_us_yahoo_news(ticker):
    titles = []
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        rss_url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US"
        r = requests.get(rss_url, headers=headers, timeout=4)
        if r.status_code == 200:
            root = ET.fromstring(r.text)
            for item in root.findall('.//item')[:4]:
                t = item.find('title')
                if t is not None and t.text:
                    titles.append(t.text.strip())
    except Exception:
        pass
    return " / ".join(titles) if titles else ""

def process_single_us_stock(item, min_amt_m, idx_returns, bypass_filter=False):
    ticker = item['ticker']
    df_ohlcv = get_us_1y_ohlcv(ticker)
    if df_ohlcv is None:
        return None

    tech = calc_technical_metrics(df_ohlcv['Close'], df_ohlcv['High'], df_ohlcv['Low'], df_ohlcv['Volume'], idx_returns)
    if not tech:
        return None

    if not bypass_filter:
        if tech['avg_amt_m'] < min_amt_m:
            return None
        if not (tech['is_above_200'] or tech['is_uptrend'] or tech['pass_weinstein']):
            return None

    fallback_mcap = item.get('marcap_b', 0.0)
    fund = fetch_us_real_fundamentals(ticker, tech, fallback_marcap_b=fallback_mcap)
    mcap_b = fund['marcap_b'] if fund['marcap_b'] else fallback_mcap
    disp_name = item.get('name') if item.get('name') != ticker else fund['name']
    disp_sector = item.get('sector') if item.get('sector') != 'US Equity' else fund['sector']

    if mcap_b >= 1000:
        mcap_str = f"${mcap_b / 1000:.2f}T"
    elif mcap_b > 0:
        mcap_str = f"${mcap_b:,.1f}B"
    else:
        mcap_str = "집계중"

    return {
        '시장': 'US',
        '종목코드': ticker,
        '종목명': disp_name,
        '업종': f"{disp_sector} · {item.get('exchange', 'US')}",
        '시가총액_정렬': mcap_b,
        '시가총액_표시': mcap_str,
        '종가_표시': f"${tech['curr_price']:,.2f}",
        '손절가_표시': f"${tech['stop_loss']:,.2f}<br><span style='font-size:13px; color:{COLOR_BLUE};'>({tech['stop_pct']}%)</span>",
        '6개월최고가대비': tech['diff_6m'],
        '52주최고가대비': tech['diff_52w'],
        '거래대금_정렬': tech['avg_amt_m'],
        '거래대금_표시': f"${tech['avg_amt_m']:,.0f}M",
        '거래량비율': tech['vol_ratio'],
        '정배열': tech['is_uptrend'],
        '미너비니통과': tech['pass_minervini'],
        '와인스타인통과': tech['pass_weinstein'],
        'VCP포착': tech['is_vcp'],
        'RS_RAW': tech['rs_raw'],
        'RS_SCORE': tech['rs_est'],
        '이익성장률': fund['growth'],
        '영업이익률': fund['opm'],
        'ROE': fund['roe'],
        '부채비율': fund['debt'],
        'PER': fund['per'],
        'PBR': fund['pbr'],
        'PEG': fund['peg']
    }

# =====================================================================
# 6. [공통] 짧고 명료한 명사형 종결 한줄평 + 리스크 요약 생성
# =====================================================================
@st.cache_data(ttl=3600, show_spinner=False)
def generate_unified_comment(market, mode_name, ticker, name, sector, marcap_str, price_str, diff_6m, diff_52w, amt_str, vol_ratio, rs_score, is_vcp, growth_rate, opm, roe, per, peg):
    if market == 'KR':
        news_summary, supply_info = fetch_kr_news_and_supply(ticker)
        extra_context = f"- 수급 동향: {supply_info}\n- 최신 뉴스: {news_summary}"
    else:
        us_news = fetch_us_yahoo_news(ticker)
        extra_context = f"- 최신 뉴스: {us_news}" if us_news else "- 최신 뉴스: 별도 특이 헤드라인 없음"

    vcp_str = "VCP 변동성 축소 포착" if is_vcp else "VCP 미포착"

    prompt = f"""
    당신은 여의도와 월스트리트를 커버하는 수석 주식 애널리스트입니다.
    '{mode_name}' 관점에서 아래 종목의 핵심 포인트를 **'~습니다/~입니다' 같은 서술형 어미 없이, 짧고 명료한 증권가 시황 브리핑 어조(명사형 종결)**로 작성하세요.

    [종목 데이터]
    - 종목: {name} ({ticker}) / 업종: {sector} / 시총: {marcap_str}
    - 현재가: {price_str} / 일평균 거래대금: {amt_str} (최근 거래량 {vol_ratio}%)
    - 차트 위치: 6개월 최고가 대비 {diff_6m}%, 52주 최고가 대비 {diff_52w}% / 상대강도 RS {rs_score}점 / 패턴: {vcp_str}
    - 실적/밸류: 이익성장률 {growth_rate}%, 영업이익률 {opm}%, ROE {roe}%, PER {per}배, PEG {peg}
    {extra_context}

    [엄격한 작성 규칙]
    1. 절대 '~습니다', '~입니다', '~됩니다'로 끝내지 마세요. (예: "RS 92점 주도력 및 실적 성장 기반 강한 돌파 흐름", "고점 대비 -35% 하락 추세 지속, 반등 모멘텀 부재", "PER 45배 고밸류 부담 및 단기 차익 매물 주의")
    2. 각 줄은 공백 포함 45자 이내로 핵심 수치와 방향성(상승·돌파·조정·주의·경계)만 압축해서 적으세요.
    3. 반드시 아래 2줄 형식으로만 출력하세요:
       • 핵심 요약: (주가 추세·실적·업황 강점을 압축한 1줄)
       • 체크 포인트: (밸류 부담·하락 추세·수급 리스크를 짚은 1줄)
    """
    try:
        res = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.3)
        )
        lines = [line.strip() for line in res.text.strip().split('\n') if line.strip()]
        if len(lines) >= 2:
            return "<br>".join(lines[:2])
    except Exception:
        pass

    # 백업 문구 역시 짧고 명료한 명사형 종결로 구성
    if diff_6m >= -5.0 and rs_score >= 80:
        one_liner = f"RS {rs_score}점 주도력 및 이익성장 {growth_rate}% 기반 신고가 돌파 흐름"
    elif diff_6m <= -20.0:
        one_liner = f"6개월 고점 대비 {abs(diff_6m)}% 하락 조정 구간, 단기 추세 약화"
    else:
        one_liner = f"ROE {roe}%·이익성장 {growth_rate}% 양호, 전고점({diff_6m}%) 돌파 수급 대기"

    risk_liner = f"PER {per}배(PEG {peg}) 밸류 부담 및 거래량({vol_ratio}%) 동반 여부 주의"
    return f"• 핵심 요약: {one_liner}<br>• 체크 포인트: {risk_liner}"

# =====================================================================
# 7. [자동완성 지원] 개별 종목 정밀 진단 엔진
# =====================================================================
def diagnose_from_selection(selected_label):
    if not selected_label or selected_label.startswith("🔍"):
        return None, None

    if selected_label.startswith("🇰🇷"):
        code_part = selected_label.split("(")[1].split(")")[0].strip()
        df_kr_all = get_kr_stock_list()
        matched = df_kr_all[df_kr_all['Code'].astype(str).str.zfill(6) == code_part]
        if matched.empty:
            return None, f"'{selected_label}' 데이터를 찾지 못했습니다."

        row_dict = matched.iloc[0].to_dict()
        _, _, _, _, kr_idx_ret = get_market_compass(True)
        one_year_ago = (datetime.now() - timedelta(days=370)).strftime("%Y-%m-%d")
        profile = fetch_kr_stock_profile(row_dict, one_year_ago, kr_idx_ret)
        if not profile:
            return None, f"'{row_dict['Name']}'의 차트 데이터(최소 200거래일)가 부족합니다."
        return profile, None
    else:
        ticker = selected_label.replace("🇺🇸", "").split(" - ")[0].strip()
        _, _, _, _, us_idx_ret = get_market_compass(False)

        us_list = get_us_universe_all()
        matched_u = next((u for u in us_list if u['ticker'] == ticker), None)
        item = matched_u if matched_u else {'ticker': ticker, 'name': ticker, 'sector': 'US Equity', 'exchange': 'US', 'marcap_b': 0.0}

        profile = process_single_us_stock(item, 0, us_idx_ret, bypass_filter=True)
        if not profile:
            return None, f"티커 '{ticker}'의 데이터를 불러오지 못했습니다."
        return profile, None

# =====================================================================
# 8. [공통] 테이블 렌더링 (소제목 크기 축소 + 한국 기준 색상 + 가운데 정렬)
# =====================================================================
def render_unified_table(title_text, subtitle, df_sub, sort_col, high_col_name, status_tag=False):
    # [두 번째 사진 영역] 제목 크기를 부자연스럽게 크지 않은 20px로 자연스럽게 조정
    st.markdown(
        f"<div style='font-size:20px; font-weight:800; margin: 6px 0 2px 0;'>{title_text} ({len(df_sub)}개)</div>"
        f"<div style='font-size:13.5px; color:#999; margin-bottom:10px;'>{subtitle}</div>",
        unsafe_allow_html=True
    )

    if df_sub.empty:
        st.info("현재 시장 기준 해당 조건을 모두 충족한 종목이 없습니다.")
        return

    df_sub = df_sub.copy()
    df_sub['우선순위점수'] = df_sub['RS_SCORE'] + (df_sub['VCP포착'].astype(int) * 15)
    df_top = df_sub.sort_values(by=['우선순위점수', sort_col], ascending=[False, False]).head(top_n).reset_index(drop=True)

    table_rows = []
    with st.spinner("🤖 종목별 실시간 데이터 수집 및 핵심 요약 생성 중..."):
        for idx, row in df_top.iterrows():
            comment_html = generate_unified_comment(
                row['시장'], title_text,
                row['종목코드'], row['종목명'], row['업종'],
                row['시가총액_표시'], row['종가_표시'],
                row['6개월최고가대비'], row['52주최고가대비'],
                row['거래대금_표시'], row['거래량비율'],
                row['RS_SCORE'], row['VCP포착'],
                row['이익성장률'], row['영업이익률'], row['ROE'],
                row['PER'], row['PEG']
            )
            diff_val = row[high_col_name]
            if diff_val > 0:
                diff_html = f"<span style='color:{COLOR_RED}; font-weight:bold;'>+{diff_val}%</span>"
            elif diff_val < 0:
                diff_html = f"<span style='color:{COLOR_BLUE}; font-weight:bold;'>{diff_val}%</span>"
            else:
                diff_html = f"<span style='color:{COLOR_GREEN}; font-weight:bold;'>0.0%</span>"

            rs_color, _ = get_rs_color_and_label(row['RS_SCORE'])
            rs_badge = f"<span style='color:{rs_color}; font-weight:700;'>💪RS {row['RS_SCORE']}</span>"
            vcp_badge = (
                f"<span style='color:{COLOR_RED}; font-weight:700;'>🔥VCP 포착</span>"
                if row['VCP포착']
                else f"<span style='color:{COLOR_BLUE}; font-weight:600;'>VCP 미포착</span>"
            )
            badge_html = f"<span style='font-size:13.5px;'>{rs_badge} · {vcp_badge}</span>"

            if row['시장'] == 'US':
                name_display = f"<span style='font-size:16.5px;'>{row['종목코드']} ({row['종목명']})</span><br><span style='font-size:13px; color:#999;'>{row['업종']}</span><br>{badge_html}"
            else:
                name_display = f"<span style='font-size:17px;'>{row['종목명']}</span><br><span style='font-size:13px; color:#999;'>({row['업종']})</span><br>{badge_html}"

            if status_tag and '통과상태' in row:
                tag_color = COLOR_RED if "올패스" in row['통과상태'] else COLOR_GREEN
                name_display = f"<span style='font-size:13px; color:{tag_color}; font-weight:bold;'>{row['통과상태']}</span><br>{name_display}"

            table_rows.append({
                "순위": idx + 1,
                "종목명 (업종)": name_display,
                "시가총액": row['시가총액_표시'],
                "종가": row['종가_표시'],
                "권장 손절가": row['손절가_표시'],
                "이전 최고가 대비": diff_html,
                "거래대금": row['거래대금_표시'],
                "핵심 포인트 및 유의사항": comment_html
            })

    html_parts = [
        '<style>',
        'table.charles-pro { width: 100%; border-collapse: collapse; font-size: 16px; margin: 8px 0 22px 0; }',
        'table.charles-pro thead tr th { background-color: rgba(128,128,128,0.2) !important; padding: 13px 8px !important; border-bottom: 2px solid rgba(128,128,128,0.4) !important; font-size: 15.5px !important; font-weight: 700 !important; text-align: center !important; vertical-align: middle !important; white-space: nowrap; }',
        'table.charles-pro tbody tr td { padding: 13px 10px !important; border-bottom: 1px solid rgba(128,128,128,0.22) !important; vertical-align: middle !important; line-height: 1.5; }',
        'table.charles-pro tbody tr td.c-center { text-align: center !important; white-space: nowrap; font-size: 16px !important; }',
        'table.charles-pro tbody tr td.c-left { text-align: left !important; font-size: 15px !important; }',
        'table.charles-pro tbody tr:hover { background-color: rgba(128,128,128,0.08); }',
        '</style>',
        '<table class="charles-pro"><thead><tr>',
        '<th style="width:60px;">순위</th>',
        '<th style="width:225px;">종목명 (업종)</th>',
        '<th style="width:110px;">시가총액</th>',
        '<th style="width:110px;">종가</th>',
        '<th style="width:110px;">권장 손절가</th>',
        '<th style="width:125px;">이전 최고가 대비</th>',
        '<th style="width:110px;">거래대금</th>',
        '<th>핵심 요약 및 체크 포인트</th>',
        '</tr></thead><tbody>'
    ]

    for r in table_rows:
        html_parts.append(
            f'<tr>'
            f'<td class="c-center"><b style="font-size:17px;">{r["순위"]}</b></td>'
            f'<td class="c-center"><b>{r["종목명 (업종)"]}</b></td>'
            f'<td class="c-center">{r["시가총액"]}</td>'
            f'<td class="c-center"><b>{r["종가"]}</b></td>'
            f'<td class="c-center">{r["권장 손절가"]}</td>'
            f'<td class="c-center">{r["이전 최고가 대비"]}</td>'
            f'<td class="c-center">{r["거래대금"]}</td>'
            f'<td class="c-left">{r["핵심 포인트 및 유의사항"]}</td>'
            f'</tr>'
        )

    html_parts.append('</tbody></table>')
    st.markdown("".join(html_parts), unsafe_allow_html=True)

# =====================================================================
# 9. 메인 실행부 — STEP 1, STEP 2, STEP 3 각각 독립 큰 테두리 박스 구성
# =====================================================================

# ---------------------------------------------------------------------
# [STEP 1] 오늘의 시장 나침반 (상승=붉은색, 중립=초록색, 하락=파란색)
# ---------------------------------------------------------------------
compass_title, compass_desc, compass_color, compass_bg, idx_returns = get_market_compass(is_korea)

with st.container(border=True):
    st.markdown(f"""
    <div class="step-header">
        <span class="step-badge" style="background-color:{compass_color};">STEP 1</span>
        <span class="step-title">🧭 오늘의 시장 나침반</span>
        <span class="step-desc">지수 이동평균선 위치 기반 시장 방향성 판별 (상승=붉은색 · 중립=초록색 · 하락=파란색)</span>
    </div>
    <div style="background:{compass_bg}; border-left: 5px solid {compass_color}; padding: 14px 18px; border-radius: 8px; font-size: 16px;">
        <b style="color:{compass_color}; font-size:17.5px;">{compass_title}</b> &nbsp;—&nbsp; {compass_desc}
    </div>
    """, unsafe_allow_html=True)

# ---------------------------------------------------------------------
# [STEP 2] 개별 종목 정밀 진단 (큰 테두리 박스)
# ---------------------------------------------------------------------
with st.container(border=True):
    st.markdown("""
    <div class="step-header">
        <span class="step-badge" style="background-color:#3b82f6;">STEP 2</span>
        <span class="step-title">🔍 개별 종목 정밀 진단 (한국 · 미국 통합 검색)</span>
        <span class="step-desc">종목명 또는 티커 입력 시 RS · VCP · 5대 대가 통과 여부 즉시 진단</span>
    </div>
    """, unsafe_allow_html=True)

    autocomplete_list = get_autocomplete_options()
    selected_stock = st.selectbox(
        "🔍 개별 종목 정밀 진단",
        options=autocomplete_list,
        index=0,
        label_visibility="collapsed"
    )

    if selected_stock and not selected_stock.startswith("🔍"):
        with st.spinner(f"🔎 '{selected_stock}' 실시간 차트·재무·RS·VCP 및 5대 대가 기준 정밀 분석 중..."):
            prof, err_msg = diagnose_from_selection(selected_stock)

        if err_msg:
            st.error(err_msg)
        elif prof:
            is_kr_p = (prof['시장'] == 'KR')
            g_cut = 25.0 if is_kr_p else 15.0
            peg_cut = 1.0 if is_kr_p else 1.5
            roe_cut = 12.0 if is_kr_p else 15.0
            opm_cut = 10.0 if is_kr_p else 12.0
            debt_cut = 80.0 if is_kr_p else 120.0

            pass_oneil = (prof['이익성장률'] >= g_cut) and prof['정배열'] and (prof['52주최고가대비'] >= -15.0)
            pass_lynch = (0 < prof['PEG'] <= peg_cut) and (prof['이익성장률'] >= 15.0)
            pass_buffett = (prof['ROE'] >= roe_cut) and (prof['영업이익률'] >= opm_cut) and (prof['부채비율'] < debt_cut)
            pass_livermore = (prof['6개월최고가대비'] >= -2.5) and (prof['거래량비율'] >= 130) and prof['정배열']
            pass_weinstein = prof['와인스타인통과']

            st.markdown(f"<div style='font-size:18px; font-weight:800; margin: 10px 0 8px 0;'>📋 [{prof['종목명']} (<code>{prof['종목코드']}</code>)] 정밀 진단 리포트 — <code>{prof['업종']}</code></div>", unsafe_allow_html=True)

            diff_6m = prof['6개월최고가대비']
            diff_color = COLOR_RED if diff_6m > 0 else (COLOR_BLUE if diff_6m < 0 else COLOR_GREEN)
            diff_sign = "+" if diff_6m > 0 else ""

            stop_price_only = prof['손절가_표시'].split('<br>')[0]
            stop_pct_only = prof['손절가_표시'].split('(')[1].replace(')</span>', '')

            rs_color, rs_text = get_rs_color_and_label(prof['RS_SCORE'])
            vcp_color = COLOR_RED if prof['VCP포착'] else COLOR_BLUE
            vcp_main = "포착 완료" if prof['VCP포착'] else "미포착"
            vcp_sub = "매물 소화 완료" if prof['VCP포착'] else "변동성 일반"

            peg_disp = f"{prof['PEG']}" if prof['PEG'] < 50 else "N/A"
            growth_color = COLOR_RED if prof['이익성장률'] >= 15.0 else (COLOR_GREEN if prof['이익성장률'] > 0 else COLOR_BLUE)

            cards_html = f"""
            <div style="display:grid; grid-template-columns: repeat(6, 1fr); gap:10px; margin: 8px 0 12px 0;">
                <div style="background:rgba(128,128,128,0.12); padding:12px; border-radius:8px; text-align:center;">
                    <div style="font-size:13px; color:#aaa;">현재가</div>
                    <div style="font-size:21px; font-weight:700; margin:4px 0;">{prof['종가_표시']}</div>
                    <div style="font-size:12.5px; color:{diff_color}; font-weight:600;">6개월고점 {diff_sign}{diff_6m}%</div>
                </div>
                <div style="background:rgba(128,128,128,0.12); padding:12px; border-radius:8px; text-align:center;">
                    <div style="font-size:13px; color:#aaa;">권장 손절가</div>
                    <div style="font-size:21px; font-weight:700; margin:4px 0;">{stop_price_only}</div>
                    <div style="font-size:12.5px; color:{COLOR_BLUE}; font-weight:600;">{stop_pct_only}</div>
                </div>
                <div style="background:rgba(128,128,128,0.12); padding:12px; border-radius:8px; text-align:center;">
                    <div style="font-size:13px; color:#aaa;">💪 상대강도 (RS)</div>
                    <div style="font-size:21px; font-weight:700; color:{rs_color}; margin:4px 0;">{prof['RS_SCORE']}점</div>
                    <div style="font-size:12.5px; color:{rs_color}; font-weight:600;">{rs_text}</div>
                </div>
                <div style="background:rgba(128,128,128,0.12); padding:12px; border-radius:8px; text-align:center;">
                    <div style="font-size:13px; color:#aaa;">🔥 VCP 패턴</div>
                    <div style="font-size:21px; font-weight:700; color:{vcp_color}; margin:4px 0;">{vcp_main}</div>
                    <div style="font-size:12.5px; color:{vcp_color}; font-weight:600;">{vcp_sub}</div>
                </div>
                <div style="background:rgba(128,128,128,0.12); padding:12px; border-radius:8px; text-align:center;">
                    <div style="font-size:13px; color:#aaa;">시가총액 / 거래대금</div>
                    <div style="font-size:21px; font-weight:700; margin:4px 0;">{prof['시가총액_표시']}</div>
                    <div style="font-size:12.5px; color:#ccc; font-weight:600;">일평균 {prof['거래대금_표시']}</div>
                </div>
                <div style="background:rgba(128,128,128,0.12); padding:12px; border-radius:8px; text-align:center;">
                    <div style="font-size:13px; color:#aaa;">이익성장 / PEG</div>
                    <div style="font-size:21px; font-weight:700; color:{growth_color}; margin:4px 0;">{prof['이익성장률']}%</div>
                    <div style="font-size:12.5px; color:#ccc; font-weight:600;">PER {prof['PER']} / PEG {peg_disp}</div>
                </div>
            </div>
            """
            st.markdown(cards_html, unsafe_allow_html=True)

            def badge_pass(flag):
                if flag:
                    return f"<span style='color:{COLOR_RED}; font-weight:700;'>✅통과</span>"
                return f"<span style='color:{COLOR_BLUE}; font-weight:700;'>❌미달</span>"

            st.markdown(
                f"<div style='font-size:15px; padding:6px 0 10px 0; white-space:nowrap; overflow-x:auto;'>"
                f"<b>🏆 5대 대가 성적표:</b> &nbsp;"
                f"🚀 오닐 {badge_pass(pass_oneil)} &nbsp;│&nbsp; "
                f"💎 린치 {badge_pass(pass_lynch)} &nbsp;│&nbsp; "
                f"🏰 버핏 {badge_pass(pass_buffett)} &nbsp;│&nbsp; "
                f"⚡ 리버모어 {badge_pass(pass_livermore)} &nbsp;│&nbsp; "
                f"📊 와인스타인 {badge_pass(pass_weinstein)}"
                f"</div>",
                unsafe_allow_html=True
            )

            ai_diag = generate_unified_comment(
                prof['시장'], "개별 종목 정밀 종합 진단",
                prof['종목코드'], prof['종목명'], prof['업종'],
                prof['시가총액_표시'], prof['종가_표시'],
                prof['6개월최고가대비'], prof['52주최고가대비'],
                prof['거래대금_표시'], prof['거래량비율'],
                prof['RS_SCORE'], prof['VCP포착'],
                prof['이익성장률'], prof['영업이익률'], prof['ROE'],
                prof['PER'], prof['PEG']
            )
            st.info(ai_diag.replace("<br>", "\n\n"))

# ---------------------------------------------------------------------
# [STEP 3] 5대 투자 대가별 종목 스크리닝 (큰 테두리 박스 + 대형 탭)
# ---------------------------------------------------------------------
market_label = "🇰🇷 한국 시장 (KOSPI·KOSDAQ)" if is_korea else "🇺🇸 미국 시장 (S&P 500·NASDAQ·DOW)"

with st.container(border=True):
    st.markdown(f"""
    <div class="step-header">
        <span class="step-badge" style="background-color:#ff4b4b;">STEP 3</span>
        <span class="step-title">🏆 투자 대가별 추천 종목 스크리닝 — {market_label}</span>
        <span class="step-desc">아래 6개 대가별 전략 버튼을 눌러 포착된 주도주를 확인하세요</span>
    </div>
    """, unsafe_allow_html=True)

    state_key = "pro7_df_kr" if is_korea else "pro7_df_us"
    time_key = "pro7_time_kr" if is_korea else "pro7_time_us"

    if scan_btn or state_key not in st.session_state:
        if is_korea:
            with st.status("🇰🇷 한국 주식(코스피·코스닥) 전 종목 데이터 수집 및 분석 중...", expanded=True) as status:
                df_all = get_kr_stock_list()
                df_pool = df_all[
                    (df_all['Marcap'] >= min_cap_kr * 100_000_000) &
                    (df_all['Amount'] >= min_amt_kr * 100_000_000)
                ]
                st.write(f"유동성 통과 {len(df_pool)}개 종목 차트·재무·RS·VCP 정밀 계산 중 (약 35초 소요)...")

                one_year_ago = (datetime.now() - timedelta(days=370)).strftime("%Y-%m-%d")
                records = df_pool.to_dict('records')
                profiles = []
                with ThreadPoolExecutor(max_workers=12) as executor:
                    futures = [executor.submit(fetch_kr_stock_profile, r, one_year_ago, idx_returns) for r in records]
                    for f in futures:
                        res = f.result()
                        if res:
                            profiles.append(res)

                df_res = pd.DataFrame(profiles)
                if not df_res.empty:
                    df_res['RS_SCORE'] = (df_res['RS_RAW'].rank(pct=True) * 99).astype(int)
                st.session_state[state_key] = df_res
                st.session_state[time_key] = datetime.now().strftime("%Y-%m-%d %H:%M")
                status.update(label="✅ 한국 시장 PRO 스캔 완료!", state="complete", expanded=False)
        else:
            with st.status("🇺🇸 미국 주식(S&P 500 · 나스닥 · 다우존스) 전 종목 스캔 중...", expanded=True) as status:
                st.write("1️⃣ 미국 상장 시총 상위 핵심 유니버스 로드 중...")
                raw_list = get_us_universe_all()[:250]
                candidates = [c for c in raw_list if c['marcap_b'] >= min_cap_us]
                st.write(f"2️⃣ 시총 ${min_cap_us}B 이상 {len(candidates)}개 미국 대표주 1년 차트·실적 분석 중 (약 25~35초 소요)...")

                profiles = []
                with ThreadPoolExecutor(max_workers=12) as executor:
                    futures = [executor.submit(process_single_us_stock, c, min_amt_us, idx_returns) for c in candidates]
                    for f in futures:
                        res = f.result()
                        if res:
                            profiles.append(res)

                df_res = pd.DataFrame(profiles)
                if not df_res.empty:
                    df_res['RS_SCORE'] = (df_res['RS_RAW'].rank(pct=True) * 99).astype(int)
                st.session_state[state_key] = df_res
                st.session_state[time_key] = datetime.now().strftime("%Y-%m-%d %H:%M")
                status.update(label="✅ 미국(S&P·나스닥·다우) 스캔 완료!", state="complete", expanded=False)

    df_active = st.session_state.get(state_key, pd.DataFrame())

    vcp_cnt = int(df_active['VCP포착'].sum()) if (not df_active.empty and 'VCP포착' in df_active.columns) else 0
    st.markdown(
        f"<div style='font-size:15px; margin-bottom:12px;'>"
        f"<b>기준 일시:</b> {st.session_state.get(time_key, '-')} &nbsp;|&nbsp; "
        f"<b>1차 상승추세 통과:</b> {len(df_active)}개 &nbsp;|&nbsp; "
        f"<b>🔥 VCP 변동성 축소 포착:</b> <span style='color:{COLOR_RED};font-weight:bold;'>{vcp_cnt}개</span>"
        f"</div>",
        unsafe_allow_html=True
    )

    tab_all, tab_oneil, tab_lynch, tab_buffett, tab_livermore, tab_weinstein = st.tabs([
        "🏆 4단계 통합 (오닐→린치→미너비니→리버모어)",
        "🚀 윌리엄 오닐",
        "💎 피터 린치",
        "🏰 워렌 버핏",
        "⚡ 제시 리버모어",
        "📊 스탠 와인스타인 (차티스트)"
    ])

    if df_active.empty:
        for tab in [tab_all, tab_oneil, tab_lynch, tab_buffett, tab_livermore, tab_weinstein]:
            with tab:
                st.info("현재 필터 조건에 부합하는 종목이 없습니다. 왼쪽 사이드바에서 시가총액·거래대금 기준을 낮춘 뒤 스캔 버튼을 눌러주세요.")
    else:
        growth_cut = 25.0 if is_korea else 15.0
        peg_cut_all = 1.2 if is_korea else 1.8
        peg_cut_lynch = 1.0 if is_korea else 1.5
        debt_cut_lynch = 100.0 if is_korea else 150.0
        roe_cut_buffett = 12.0 if is_korea else 15.0
        opm_cut_buffett = 10.0 if is_korea else 12.0
        debt_cut_buffett = 80.0 if is_korea else 120.0

        with tab_all:
            cond_123 = (
                (df_active['이익성장률'] >= growth_cut) &
                (df_active['PEG'] > 0) & (df_active['PEG'] <= peg_cut_all) &
                (df_active['미너비니통과'] == True)
            )
            cond_4 = (df_active['6개월최고가대비'] >= -3.0) & (df_active['거래량비율'] >= 130)

            df_4pass = df_active[cond_123 & cond_4].copy()
            df_4pass['통과상태'] = "★[4단계올패스]"

            df_3pass = df_active[cond_123 & (~cond_4)].copy()
            df_3pass['통과상태'] = "⏳[돌파대기]"

            render_unified_table(
                "🏆 4단계 올패스 (즉시 매수 타점 포착)",
                "오닐(고성장) → 린치(저PEG) → 미너비니(2단계 상승추세) → 리버모어(6개월 피벗 돌파 & 거래량 급증) 모두 통과 (RS·VCP 우선 정렬)",
                df_4pass, "거래대금_정렬", "6개월최고가대비", status_tag=True
            )
            st.markdown("---")
            render_unified_table(
                "⏳ 1~3단계 통과 · 리버모어 돌파 대기 관심주",
                "오닐·린치·미너비니 기준을 이미 충족했으며 피벗 돌파만 앞둔 후보군 (🔥VCP 포착 종목 우선 주목)",
                df_3pass, "거래대금_정렬", "6개월최고가대비", status_tag=True
            )

        with tab_oneil:
            df_oneil = df_active[
                (df_active['이익성장률'] >= growth_cut) &
                (df_active['정배열'] == True) &
                (df_active['52주최고가대비'] >= -15.0) &
                (df_active['RS_SCORE'] >= 70)
            ]
            render_unified_table(
                "🚀 윌리엄 오닐 기준 포착 종목",
                f"CAN SLIM 기준: 이익성장 +{growth_cut}%↑ + RS 상대강도 70점 이상 주도주 + 52주 신고가 근접",
                df_oneil, "거래대금_정렬", "52주최고가대비"
            )

        with tab_lynch:
            df_lynch = df_active[
                (df_active['PEG'] > 0) &
                (df_active['PEG'] <= peg_cut_lynch) &
                (df_active['이익성장률'] >= 15.0) &
                (df_active['부채비율'] < debt_cut_lynch)
            ]
            render_unified_table(
                "💎 피터 린치 기준 포착 종목",
                f"GARP 기준: PEG {peg_cut_lynch} 이하 + 이익성장 +15%↑ + 부채비율 {debt_cut_lynch}% 미만",
                df_lynch, "거래대금_정렬", "6개월최고가대비"
            )

        with tab_buffett:
            if is_korea:
                df_buffett = df_active[
                    (df_active['ROE'] >= roe_cut_buffett) &
                    (df_active['영업이익률'] >= opm_cut_buffett) &
                    (df_active['부채비율'] < debt_cut_buffett) &
                    (df_active['PBR'] <= 2.5)
                ]
            else:
                df_buffett = df_active[
                    (df_active['ROE'] >= roe_cut_buffett) &
                    (df_active['영업이익률'] >= opm_cut_buffett) &
                    (df_active['부채비율'] < debt_cut_buffett)
                ]
            render_unified_table(
                "🏰 워렌 버핏 기준 포착 종목",
                f"경제적 해자 기준: ROE {roe_cut_buffett}%↑ + 영업이익률 {opm_cut_buffett}%↑ + 부채비율 {debt_cut_buffett}% 미만",
                df_buffett, "시가총액_정렬", "52주최고가대비"
            )

        with tab_livermore:
            df_livermore = df_active[
                (df_active['6개월최고가대비'] >= -2.5) &
                (df_active['거래량비율'] >= 130) &
                (df_active['정배열'] == True)
            ]
            render_unified_table(
                "⚡ 제시 리버모어 기준 포착 종목",
                "피벗 포인트 돌파 기준: 6개월 최고가 돌파(-2.5% 이상) + 거래량 130%↑ 폭발 (VCP 수축 후 돌파 우선 정렬)",
                df_livermore, "거래대금_정렬", "6개월최고가대비"
            )

        with tab_weinstein:
            df_weinstein = df_active[df_active['와인스타인통과'] == True]
            render_unified_table(
                "📊 스탠 와인스타인 기준 포착 종목 (Stage 2 상승 초입)",
                "차트 스테이지 분석: 우상향 전환한 30주(150일) 이동평균선을 거래량 130%↑ 동반 돌파하는 상승 초입 종목",
                df_weinstein, "거래대금_정렬", "6개월최고가대비"
            )
