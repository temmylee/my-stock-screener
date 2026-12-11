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

# 전역 스타일: 개별 진단 metric 숫자 크기 축소(잘림 방지) & 전체 가독성 개선
st.markdown("""
<style>
[data-testid="stMetricValue"] {
    font-size: 1.45rem !important;
    line-height: 1.2 !important;
}
[data-testid="stMetricLabel"] {
    font-size: 0.85rem !important;
}
[data-testid="stMetricDelta"] {
    font-size: 0.78rem !important;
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

# 색상 헬퍼 함수 (한국 기준: 상승/호재=붉은색, 보통=초록색, 하락/악재=파란색)
COLOR_RED = "#ff4b4b"    # 상승 · 강세 · 포착 · 통과
COLOR_GREEN = "#22c55e"  # 보통 · 중립
COLOR_BLUE = "#3b82f6"   # 하락 · 약세 · 미포착 · 미달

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
    * **🚦 시장 신호등:** 지수 50·200일선 기반 장세 진단
    * **💪 상대강도(RS):** <span style='color:#ff4b4b;font-weight:bold;'>80↑ 강세</span> / <span style='color:#22c55e;font-weight:bold;'>50~79 보통</span> / <span style='color:#3b82f6;font-weight:bold;'>50↓ 약세</span>
    * **🔥 VCP 패턴:** <span style='color:#ff4b4b;font-weight:bold;'>포착 완료</span> / <span style='color:#3b82f6;font-weight:bold;'>미포착</span>
    * **🛡️ 권장 손절가:** 피벗 -7% / 20일선 기준 리스크 관리가
    """, unsafe_allow_html=True)

# =====================================================================
# 1. [시장 신호등] 지수 추세 분석 함수
# =====================================================================
@st.cache_data(ttl=3600, show_spinner=False)
def get_market_regime(is_kr):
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
            status = "🟢 강세장 (적극 돌파매수 구간)"
            desc = f"{idx_name}({curr:,.1f})가 50일선({ma50:,.1f})과 200일선({ma200:,.1f}) 위에서 정배열 상승 중입니다. 리버모어·오닐식 신고가 돌파 매매 승률이 가장 높은 장세입니다."
            level = "success"
        elif curr > ma200:
            status = "🟡 혼조·조정장 (선별적 분할매수 구간)"
            desc = f"{idx_name}({curr:,.1f})가 200일선({ma200:,.1f})은 지지 중이나 단기 50일선({ma50:,.1f}) 부근에서 매물 소화 중입니다. VCP(변동성 축소) 및 RS 85 이상 주도주만 압축 진입하세요."
            level = "warning"
        else:
            status = "🔴 약세·하락장 (현금 비중 확대 및 방어 구간)"
            desc = f"{idx_name}({curr:,.1f})가 장기 200일선({ma200:,.1f}) 아래에 위치합니다. 무리한 추격 돌파를 자제하고 손절가를 엄격히 준수하세요."
            level = "error"

        return status, desc, level, (ret_3m, ret_6m, ret_12m)
    except Exception:
        return "🟡 시장 데이터 확인 중", "지수 추세를 불러오는 중입니다.", "info", (0.0, 0.0, 0.0)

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
# 3. [한국·미국 통합] 종목 목록 수집 (KRX 차단 시 네이버 금융 API 자동 백업)
# =====================================================================
@st.cache_data(ttl=21600, show_spinner=False)
def get_kr_stock_list():
    # 1순위: FinanceDataReader KRX 전체 목록
    try:
        df_all = fdr.StockListing('KRX')
        if df_all is not None and not df_all.empty:
            df_all['Marcap'] = pd.to_numeric(df_all['Marcap'], errors='coerce').fillna(0)
            df_all['Amount'] = pd.to_numeric(df_all['Amount'], errors='coerce').fillna(0)
            return df_all
    except Exception:
        pass

    # 2순위 백업: 네이버 금융 모바일 시가총액 순위 API (KOSPI + KOSDAQ 전 종목 수집)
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
                    # 네이버 marketValue는 억원 단위 문자열 (예: "3,450,120") -> 원 단위로 통일
                    mcap_uk = float(str(s.get('marketValue', '0')).replace(',', '').strip() or 0)
                    # 네이버 accumulatedTradingValue는 백만원 단위 문자열 -> 원 단위로 통일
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
    options = ["🔍 종목명 또는 티커를 입력하세요 (예: 삼성전자, 레인보우로보틱스, NVDA, AAPL)"]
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

    tech = calc_technical_metrics(df_ohlcv['Close'], df_ohlcv['High'], df_ohlcv['Low
