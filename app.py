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

# =====================================================================
# 0. 페이지 기본 설정 및 전역 스타일 (ALPHA MATRIX UI)
# =====================================================================
st.set_page_config(page_title="ALPHA MATRIX | Global Quant & Guru Terminal", page_icon="⚡", layout="wide")

COLOR_RED = "#ff4b4b"    # 상승 · 강세 · 포착 · 통과 (국내 HTS 양봉색)
COLOR_GREEN = "#22c55e"  # 보통 · 중립
COLOR_BLUE = "#3b82f6"   # 하락 · 약세 · 미포착 · 미달 (국내 HTS 음봉색)

st.markdown("""
<style>
/* 섹션 카드 테두리 및 여백 최적화 */
[data-testid="stVerticalBlockBorderWrapper"] {
    border: 1.5px solid rgba(150, 150, 150, 0.32) !important;
    border-radius: 12px !important;
    padding: 14px 18px !important;
    margin-bottom: 14px !important;
    background-color: rgba(128, 128, 128, 0.03) !important;
}

/* 헤더 배지 스타일 */
.am-header {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 10px;
    padding-bottom: 6px;
    border-bottom: 1px solid rgba(128, 128, 128, 0.22);
}
.am-badge {
    font-size: 12px;
    font-weight: 800;
    padding: 2px 9px;
    border-radius: 5px;
    color: #fff;
    letter-spacing: 0.4px;
}
.am-title {
    font-size: 17.5px;
    font-weight: 800;
}
.am-sub {
    font-size: 13px;
    color: #999;
    margin-left: auto;
}

/* 대가 매트릭스 카드 디자인 */
.guru-card {
    border-radius: 10px;
    padding: 10px 12px;
    border: 1.5px solid rgba(140, 140, 140, 0.28);
    background: rgba(128, 128, 128, 0.08);
    margin-top: 4px;
    transition: all 0.15s ease;
}
.guru-card-active {
    border: 2px solid #ff4b4b !important;
    background: rgba(255, 75, 75, 0.12) !important;
}
.guru-tag {
    font-size: 11px;
    font-weight: 700;
    color: #aaa;
}
.guru-rule {
    font-size: 11.5px;
    color: #999;
    margin: 3px 0 6px 0;
}
.guru-count {
    font-size: 20px;
    font-weight: 900;
    text-align: right;
}

/* 미니 뱃지 ([오][린][버][미][리][와]) */
.m-badge-on {
    display: inline-block;
    padding: 2px 6px;
    margin: 1px;
    border-radius: 4px;
    font-size: 12px;
    font-weight: 800;
    background-color: rgba(255, 75, 75, 0.22);
    color: #ff4b4b;
    border: 1px solid #ff4b4b;
}
.m-badge-off {
    display: inline-block;
    padding: 2px 6px;
    margin: 1px;
    border-radius: 4px;
    font-size: 12px;
    font-weight: 600;
    background-color: rgba(128, 128, 128, 0.15);
    color: #777;
    border: 1px solid rgba(128, 128, 128, 0.25);
}

/* 기본 버튼 스타일 */
div.stButton > button {
    font-size: 13px !important;
    font-weight: 700 !important;
    padding: 6px 8px !important;
    border-radius: 7px !important;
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

def get_rs_color_and_label(rs_score):
    if rs_score >= 80:
        return COLOR_RED, "강세 · 주도주"
    elif rs_score >= 50:
        return COLOR_GREEN, "보통 · 중립"
    else:
        return COLOR_BLUE, "약세 · 부진"

# =====================================================================
# 상단 타이틀 바 & 시장 전환 스위치
# =====================================================================
top_c1, top_c2 = st.columns([3.2, 1.4])
with top_c1:
    st.markdown(
        "<div style='display:flex; align-items:baseline; gap:12px;'>"
        "<span style='font-size:28px; font-weight:900; letter-spacing:-0.5px;'>⚡ ALPHA MATRIX</span>"
        "<span style='font-size:14px; color:#999; font-weight:600;'>Global Quant & Guru Terminal · Charles Alpha Desk</span>"
        "</div>",
        unsafe_allow_html=True
    )
with top_c2:
    market_mode = st.radio(
        "시장 선택",
        ["🇰🇷 한국 시장 (KRX)", "🇺🇸 미국 시장 (S&P·나스닥·다우)"],
        horizontal=True,
        label_visibility="collapsed"
    )

is_korea = market_mode.startswith("🇰🇷")

# 사이드바 기본 유동성 설정
with st.sidebar:
    st.header("⚙️ 유니버스 유동성 설정")
    if is_korea:
        min_cap_kr = st.number_input("최소 시가총액 (억원)", value=1500, step=500)
        min_amt_kr = st.number_input("최소 거래대금 (억원)", value=30, step=10)
    else:
        min_cap_us = st.number_input("최소 시가총액 (Billion $, 십억달러)", value=10.0, step=2.0)
        min_amt_us = st.number_input("최소 20일 평균 거래대금 (Million $)", value=50.0, step=10.0)

    max_rows = st.slider("테이블 최대 출력 종목 수", 5, 30, 12)
    scan_btn = st.button(
        f"🔄 {'한국' if is_korea else '미국'} 전체 데이터 새로고침",
        type="primary",
        use_container_width=True
    )
    st.markdown("---")
    st.markdown("""
    **📌 국내 티커 색상 & 뱃지 기준**
    * **시장 국면:** <span style='color:#ff4b4b;font-weight:bold;'>▲ 상승</span> / <span style='color:#22c55e;font-weight:bold;'>■ 중립</span> / <span style='color:#3b82f6;font-weight:bold;'>▼ 하락</span>
    * **RS 상대강도:** <span style='color:#ff4b4b;font-weight:bold;'>80↑ 강세</span> / <span style='color:#22c55e;font-weight:bold;'>50~79 보통</span> / <span style='color:#3b82f6;font-weight:bold;'>50↓ 약세</span>
    * **VCP 수축:** <span style='color:#ff4b4b;font-weight:bold;'>포착</span> / <span style='color:#3b82f6;font-weight:bold;'>미포착</span>
    * **매트릭스:** `[오]`오닐 `[린]`린치 `[버]`버핏 `[미]`미너비니 `[리]`리버모어 `[와]`와인스타인
    """, unsafe_allow_html=True)

# =====================================================================
# 1. [MARKET REGIME] 지수 추세 & 권장 주식비중 분석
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
            title = "▲ 상승 국면 (BULL REGIME)"
            alloc = "권장 주식비중 80~100%"
            desc = f"{idx_name} {curr:,.1f} — 50일선({ma50:,.1f})·200일선({ma200:,.1f}) 정배열 상회. 주도주 돌파 매수 적극 유효."
            color = COLOR_RED
            bg = "rgba(255, 75, 75, 0.14)"
        elif curr > ma200:
            title = "■ 중립·혼조 국면 (NEUTRAL REGIME)"
            alloc = "권장 주식비중 50~70%"
            desc = f"{idx_name} {curr:,.1f} — 200일선({ma200:,.1f}) 지지, 50일선({ma50:,.1f}) 매물 소화 구간. VCP 수축 및 RS 80↑ 종목 압축 접근."
            color = COLOR_GREEN
            bg = "rgba(34, 197, 94, 0.14)"
        else:
            title = "▼ 하락·방어 국면 (BEAR REGIME)"
            alloc = "권장 주식비중 20~40% (현금 확보)"
            desc = f"{idx_name} {curr:,.1f} — 장기 200일선({ma200:,.1f}) 하회 중. 무리한 추격 돌파 자제 및 손절가 엄수 필요."
            color = COLOR_BLUE
            bg = "rgba(59, 130, 246, 0.14)"

        return title, alloc, desc, color, bg, (ret_3m, ret_6m, ret_12m)
    except Exception:
        return "■ 시장 국면 확인 중", "비중 중립", "지수 추세 데이터 로드 중", COLOR_GREEN, "rgba(34, 197, 94, 0.12)", (0.0, 0.0, 0.0)

# =====================================================================
# 2. 공통 기술적 지표 & 매매 손익비 계산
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
    stop_loss = max(stop_7pct, ma20) if (ma20 < curr_price and ma20 >= curr_price * 0.91) else stop_7pct
    risk_pct = abs(((stop_loss - curr_price) / curr_price) * 100)

    target_price = max(high_52w, curr_price * 1.15)
    reward_pct = ((target_price - curr_price) / curr_price) * 100
    rr_ratio = round(reward_pct / risk_pct, 1) if risk_pct > 0 else 2.0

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
        'stop_pct': round(-risk_pct, 1),
        'target_price': target_price,
        'reward_pct': round(reward_pct, 1),
        'rr_ratio': rr_ratio
    }

# =====================================================================
# 3. [한국·미국] 종목 목록 및 보통주 판별 로직
# =====================================================================
def is_common_stock_kr(code, name):
    if not str(code).endswith('0'):
        return False
    exclude_keywords = ['스팩', 'SPAC', '리츠', 'REIT', 'ETF', 'ETN', '인버스', '레버리지', '선물', '채권']
    for kw in exclude_keywords:
        if kw in str(name).upper():
            return False
    return True

@st.cache_data(ttl=21600, show_spinner=False)
def get_kr_stock_list():
    try:
        df_all = fdr.StockListing('KRX')
        if df_all is not None and not df_all.empty:
            df_all['Marcap'] = pd.to_numeric(df_all['Marcap'], errors='coerce').fillna(0)
            df_all['Amount'] = pd.to_numeric(df_all['Amount'], errors='coerce').fillna(0)
            df_all['보통주'] = df_all.apply(lambda r: is_common_stock_kr(str(r['Code']).zfill(6), r['Name']), axis=1)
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
                        'Amount': amt_mil * 1_000_000,
                        '보통주': is_common_stock_kr(code, name)
                    })
            except Exception:
                break

    if records:
        return pd.DataFrame(records)
    return pd.DataFrame(columns=['Code', 'Name', 'Market', 'Marcap', 'Amount', '보통주'])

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
                    raw_name = str(r.get('name', sym))
                    is_common = not any(k in raw_name.upper() for k in ['ETF', 'FUND', 'TRUST', 'NOTES', 'WARRANT', 'PREFERRED'])
                    candidates.append({
                        'ticker': sym,
                        'name': raw_name.split(' Common Stock')[0].split(' Inc')[0][:30],
                        'sector': str(r.get('sector') or r.get('industry') or exchange.upper()),
                        'exchange': exchange.upper(),
                        'marcap_b': round(mcap_b, 1),
                        'is_common': is_common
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
                    'marcap_b': 25.0,
                    'is_common': True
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
    options = ["🔍 종목명 또는 티커 입력 (예: 삼성전자, 레인보우로보틱스, NVDA, PLTR)"]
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
# 4. [한국 주식] 차트 · 재무 · 수급 수집 함수
# =====================================================================
def fetch_kr_supply_status(ticker):
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        trend_res = requests.get(f"https://m.stock.naver.com/api/stock/{ticker}/trend", headers=headers, timeout=3).json()
        if isinstance(trend_res, list) and len(trend_res) >= 3:
            f_sum, o_sum = 0, 0
            for d in trend_res[:3]:
                f_q = int(str(d.get('foreignPureBuyQuant', '0')).replace(',', '').replace('+', '') or 0)
                o_q = int(str(d.get('organPureBuyQuant', '0')).replace(',', '').replace('+', '') or 0)
                f_sum += f_q
                o_sum += o_q
            if f_sum > 0 and o_sum > 0:
                return "쌍끌이 순매수", True
            elif f_sum > 0:
                return "외국인 순매수", True
            elif o_sum > 0:
                return "기관 순매수", True
            else:
                return "외인·기관 매도", False
    except Exception:
        pass
    return "수급 중립", False

def fetch_kr_stock_profile(row_dict, one_year_ago, idx_returns):
    ticker = str(row_dict['Code']).zfill(6)
    name = row_dict['Name']
    market_div = str(row_dict.get('Market', 'KOSPI')).strip()
    marcap_uk = int(row_dict['Marcap'] // 100_000_000)
    amount_uk = int(row_dict['Amount'] // 100_000_000)
    is_common = row_dict.get('보통주', is_common_stock_kr(ticker, name))

    try:
        ohlcv = fdr.DataReader(ticker, one_year_ago)
        tech = calc_technical_metrics(ohlcv['Close'], ohlcv['High'], ohlcv['Low'], ohlcv['Volume'], idx_returns)
        if not tech:
            return None

        headers = {'User-Agent': 'Mozilla/5.0'}
        sector = market_div
        try:
            basic_res = requests.get(f"https://m.stock.naver.com/api/stock/{ticker}/basic", headers=headers, timeout=3).json()
            sector = basic_res.get('industryCodeName') or market_div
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

        supply_label, supply_positive = fetch_kr_supply_status(ticker)

        curr_p = int(tech['curr_price'])
        stop_p = int(tech['stop_loss'])
        target_p = int(tech['target_price'])
        if amount_uk == 0:
            amount_uk = int((curr_p * float(ohlcv['Volume'].iloc[-1])) // 100_000_000)
        marcap_str = f"{marcap_uk / 10000:.1f}조원" if marcap_uk >= 10000 else f"{marcap_uk:,}억원"

        return {
            '시장': 'KR',
            '시장구분': market_div,
            '보통주': is_common,
            '종목코드': ticker,
            '종목명': name,
            '업종': sector,
            '수급상태': supply_label,
            '수급유입': supply_positive,
            '시가총액_정렬': marcap_uk,
            '시가총액_표시': marcap_str,
            '종가_정렬': curr_p,
            '종가_표시': f"{curr_p:,}원",
            '손절가_단독': f"{stop_p:,}원",
            '손절폭': tech['stop_pct'],
            '목표가_단독': f"{target_p:,}원",
            '기대수익폭': tech['reward_pct'],
            '손익비': tech['rr_ratio'],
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

def fetch_kr_news_text(ticker):
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        news_res = requests.get(f"https://m.stock.naver.com/api/news/stock/{ticker}?pageSize=4&page=1", headers=headers, timeout=3).json()
        titles = []
        if isinstance(news_res, list):
            for group in news_res:
                for item in group.get('items', []):
                    t = item.get('title', '').replace('&quot;', '"').replace('&amp;', '&')
                    if t:
                        titles.append(t)
        return " / ".join(titles[:3]) if titles else ""
    except Exception:
        return ""

# =====================================================================
# 5. [미국 주식] 차트 · 재무 · 뉴스 수집 함수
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
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        rss_url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US"
        r = requests.get(rss_url, headers=headers, timeout=3)
        if r.status_code == 200:
            root = ET.fromstring(r.text)
            titles = [item.find('title').text.strip() for item in root.findall('.//item')[:3] if item.find('title') is not None]
            return " / ".join(titles)
    except Exception:
        pass
    return ""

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
    exchange_div = item.get('exchange', 'US')

    if mcap_b >= 1000:
        mcap_str = f"${mcap_b / 1000:.2f}T"
    elif mcap_b > 0:
        mcap_str = f"${mcap_b:,.1f}B"
    else:
        mcap_str = "집계중"

    inst_inflow = (tech['vol_ratio'] >= 130 and tech['rs_est'] >= 75)
    supply_label = "기관 거래량 급증" if inst_inflow else "거래량 보통"

    return {
        '시장': 'US',
        '시장구분': exchange_div,
        '보통주': item.get('is_common', True),
        '종목코드': ticker,
        '종목명': disp_name,
        '업종': disp_sector,
        '수급상태': supply_label,
        '수급유입': inst_inflow,
        '시가총액_정렬': mcap_b,
        '시가총액_표시': mcap_str,
        '종가_정렬': round(tech['curr_price'], 2),
        '종가_표시': f"${tech['curr_price']:,.2f}",
        '손절가_단독': f"${tech['stop_loss']:,.2f}",
        '손절폭': tech['stop_pct'],
        '목표가_단독': f"${tech['target_price']:,.2f}",
        '기대수익폭': tech['reward_pct'],
        '손익비': tech['rr_ratio'],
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
# 6. 6대 투자 대가 판정 컬럼 일괄 계산 함수
# =====================================================================
def evaluate_guru_flags(df, is_kr, include_near=False):
    if df.empty:
        return df

    df = df.copy()
    g_cut = 25.0 if is_kr else 15.0
    peg_cut = 1.0 if is_kr else 1.5
    debt_lynch = 100.0 if is_kr else 150.0
    roe_buf = 12.0 if is_kr else 15.0
    opm_buf = 10.0 if is_kr else 12.0
    debt_buf = 80.0 if is_kr else 120.0

    pivot_cut = -5.0 if include_near else -2.5
    vol_cut = 110 if include_near else 130
    rs_cut = 65 if include_near else 75

    df['P_오닐'] = (df['이익성장률'] >= g_cut) & (df['정배열'] == True) & (df['52주최고가대비'] >= -15.0) & (df['RS_SCORE'] >= rs_cut)
    df['P_린치'] = (df['PEG'] > 0) & (df['PEG'] <= peg_cut) & (df['이익성장률'] >= 15.0) & (df['부채비율'] < debt_lynch)
    if is_kr:
        df['P_버핏'] = (df['ROE'] >= roe_buf) & (df['영업이익률'] >= opm_buf) & (df['부채비율'] < debt_buf) & (df['PBR'] <= 2.5)
    else:
        df['P_버핏'] = (df['ROE'] >= roe_buf) & (df['영업이익률'] >= opm_buf) & (df['부채비율'] < debt_buf)
    df['P_미너비니'] = (df['미너비니통과'] == True)
    df['P_리버모어'] = (df['6개월최고가대비'] >= pivot_cut) & (df['거래량비율'] >= vol_cut) & (df['정배열'] == True)
    df['P_와인스타인'] = (df['와인스타인통과'] == True)

    guru_cols = ['P_오닐', 'P_린치', 'P_버핏', 'P_미너비니', 'P_리버모어', 'P_와인스타인']
    df['관왕수'] = df[guru_cols].sum(axis=1)
    return df

# =====================================================================
# 7. [DEEP X-RAY 전용] 명사형 종결 AI 브리핑 생성
# =====================================================================
@st.cache_data(ttl=3600, show_spinner=False)
def generate_briefing(market, ticker, name, sector, supply_str, diff_6m, vol_ratio, rs_score, is_vcp, growth_rate, roe, per, peg):
    news_txt = fetch_kr_news_text(ticker) if market == 'KR' else fetch_us_yahoo_news(ticker)
    vcp_str = "VCP 변동성 축소 포착" if is_vcp else "VCP 미포착"

    prompt = f"""
    당신은 기관투자가 담당 수석 애널리스트입니다. 아래 종목의 핵심 요약과 리스크를 **'~습니다/~입니다' 없는 짧고 명료한 명사형 종결(시황 브리핑 어조)**로 작성하세요.

    [종목 팩트]
    - 종목: {name} ({ticker}) / 업종: {sector} / 수급: {supply_str}
    - 차트: 6개월 고점 대비 {diff_6m}% / 거래량 {vol_ratio}% / RS {rs_score}점 / {vcp_str}
    - 재무: 이익성장 {growth_rate}% / ROE {roe}% / PER {per}배 / PEG {peg}
    - 뉴스: {news_txt if news_txt else '특이 헤드라인 없음'}

    [규칙]
    1. 절대 '~습니다', '~입니다'로 끝내지 말 것.
    2. 공백 포함 45자 이내의 간결한 2줄로만 출력:
       • 핵심 요약: (추세·실적·수급·업황 강점 1줄)
       • 체크 포인트: (밸류 부담·매물 저항·리스크 1줄)
    """
    try:
        res = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.25)
        )
        lines = [line.strip() for line in res.text.strip().split('\n') if line.strip()]
        if len(lines) >= 2:
            return "<br>".join(lines[:2])
    except Exception:
        pass

    if diff_6m >= -5.0 and rs_score >= 80:
        s1 = f"RS {rs_score}점 주도력 및 {supply_str} 기반 신고가 돌파 흐름"
    elif diff_6m <= -20.0:
        s1 = f"6개월 고점 대비 {abs(diff_6m)}% 하락 조정 구간, 단기 추세 약화"
    else:
        s1 = f"ROE {roe}%·이익성장 {growth_rate}% 양호, 전고점({diff_6m}%) 돌파 대기"
    s2 = f"PER {per}배(PEG {peg}) 밸류 부담 및 거래량({vol_ratio}%) 동반 여부 주의"
    return f"• 핵심 요약: {s1}<br>• 체크 포인트: {s2}"

# =====================================================================
# 8. [DEEP X-RAY] 개별 종목 정밀 진단 실행 함수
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
        _, _, _, _, _, kr_idx_ret = get_market_regime(True)
        one_year_ago = (datetime.now() - timedelta(days=370)).strftime("%Y-%m-%d")
        profile = fetch_kr_stock_profile(row_dict, one_year_ago, kr_idx_ret)
        if not profile:
            return None, f"'{row_dict['Name']}'의 차트 데이터(최소 200거래일)가 부족합니다."
        return profile, None
    else:
        ticker = selected_label.replace("🇺🇸", "").split(" - ")[0].strip()
        _, _, _, _, _, us_idx_ret = get_market_regime(False)
        us_list = get_us_universe_all()
        matched_u = next((u for u in us_list if u['ticker'] == ticker), None)
        item = matched_u if matched_u else {'ticker': ticker, 'name': ticker, 'sector': 'US Equity', 'exchange': 'US', 'marcap_b': 0.0, 'is_common': True}
        profile = process_single_us_stock(item, 0, us_idx_ret, bypass_filter=True)
        if not profile:
            return None, f"티커 '{ticker}'의 데이터를 불러오지 못했습니다."
        return profile, None

# =====================================================================
# 9. 메인 화면 렌더링
# =====================================================================

# ---------------------------------------------------------------------
# [STEP 1] MARKET REGIME
# ---------------------------------------------------------------------
reg_title, reg_alloc, reg_desc, reg_color, reg_bg, idx_returns = get_market_regime(is_korea)

with st.container(border=True):
    st.markdown(f"""
    <div class="am-header">
        <span class="am-badge" style="background-color:{reg_color};">MARKET REGIME</span>
        <span class="am-title">🧭 시장 국면 및 권장 자산배분</span>
        <span class="am-sub">국내 티커 색상 기준: 상승=붉은색 · 중립=초록색 · 하락=파란색</span>
    </div>
    <div style="background:{reg_bg}; border-left: 5px solid {reg_color}; padding: 11px 16px; border-radius: 8px; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px;">
        <div style="font-size:15.5px;">
            <b style="color:{reg_color}; font-size:17px;">{reg_title}</b> &nbsp;│&nbsp; {reg_desc}
        </div>
        <div style="background:{reg_color}; color:#fff; font-weight:800; font-size:13.5px; padding:4px 12px; border-radius:6px;">
            {reg_alloc}
        </div>
    </div>
    """, unsafe_allow_html=True)

# ---------------------------------------------------------------------
# [STEP 2] DEEP X-RAY
# ---------------------------------------------------------------------
with st.container(border=True):
    st.markdown("""
    <div class="am-header">
        <span class="am-badge" style="background-color:#3b82f6;">DEEP X-RAY</span>
        <span class="am-title">🔍 개별 종목 정밀 진단 & 매매 손익비 시뮬레이터</span>
        <span class="am-sub">한국·미국 전 종목 자동완성 검색 지원</span>
    </div>
    """, unsafe_allow_html=True)

    autocomplete_list = get_autocomplete_options()
    selected_stock = st.selectbox(
        "🔍 개별 종목 검색",
        options=autocomplete_list,
        index=0,
        label_visibility="collapsed"
    )

    if selected_stock and not selected_stock.startswith("🔍"):
        with st.spinner(f"🔎 '{selected_stock}' 정밀 X-레이 스캔 중..."):
            prof, err_msg = diagnose_from_selection(selected_stock)

        if err_msg:
            st.error(err_msg)
        elif prof:
            df_one = evaluate_guru_flags(pd.DataFrame([prof]), prof['시장'] == 'KR', include_near=False).iloc[0]

            diff_6m = df_one['6개월최고가대비']
            diff_color = COLOR_RED if diff_6m > 0 else (COLOR_BLUE if diff_6m < 0 else COLOR_GREEN)
            diff_sign = "+" if diff_6m > 0 else ""

            rs_color, rs_text = get_rs_color_and_label(df_one['RS_SCORE'])
            vcp_color = COLOR_RED if df_one['VCP포착'] else COLOR_BLUE
            vcp_main = "포착 완료" if df_one['VCP포착'] else "미포착"
            vcp_sub = "매물 소화 완료" if df_one['VCP포착'] else "변동성 일반"

            peg_disp = f"{df_one['PEG']}" if df_one['PEG'] < 50 else "N/A"
            growth_color = COLOR_RED if df_one['이익성장률'] >= 15.0 else (COLOR_GREEN if df_one['이익성장률'] > 0 else COLOR_BLUE)
            rr_color = COLOR_RED if df_one['손익비'] >= 2.0 else (COLOR_GREEN if df_one['손익비'] >= 1.2 else COLOR_BLUE)

            st.markdown(
                f"<div style='font-size:17.5px; font-weight:800; margin: 8px 0;'>"
                f"📋 [{df_one['종목명']} (<code>{df_one['종목코드']}</code>)] X-레이 리포트 — <code>{df_one['업종']}</code> "
                f"<span style='font-size:13px; color:#00b4d8; margin-left:8px;'>[{df_one['수급상태']}]</span>"
                f"</div>",
                unsafe_allow_html=True
            )

            cards_html = f"""
            <div style="display:grid; grid-template-columns: repeat(6, 1fr); gap:10px; margin: 6px 0 10px 0;">
                <div style="background:rgba(128,128,128,0.12); padding:11px; border-radius:8px; text-align:center;">
                    <div style="font-size:12.5px; color:#aaa;">현재가 / 6개월고점</div>
                    <div style="font-size:20px; font-weight:800; margin:3px 0;">{df_one['종가_표시']}</div>
                    <div style="font-size:12.5px; color:{diff_color}; font-weight:700;">전고점 대비 {diff_sign}{diff_6m}%</div>
                </div>
                <div style="background:rgba(128,128,128,0.12); padding:11px; border-radius:8px; text-align:center;">
                    <div style="font-size:12.5px; color:#aaa;">매매 시나리오 (손익비)</div>
                    <div style="font-size:20px; font-weight:800; color:{rr_color}; margin:3px 0;">1 : {df_one['손익비']}</div>
                    <div style="font-size:12px; color:#ccc;">목표 {df_one['목표가_단독']} / 손절 <span style='color:{COLOR_BLUE};'>{df_one['손절가_단독']}</span></div>
                </div>
                <div style="background:rgba(128,128,128,0.12); padding:11px; border-radius:8px; text-align:center;">
                    <div style="font-size:12.5px; color:#aaa;">💪 상대강도 (RS)</div>
                    <div style="font-size:20px; font-weight:800; color:{rs_color}; margin:3px 0;">{df_one['RS_SCORE']}점</div>
                    <div style="font-size:12.5px; color:{rs_color}; font-weight:700;">{rs_text}</div>
                </div>
                <div style="background:rgba(128,128,128,0.12); padding:11px; border-radius:8px; text-align:center;">
                    <div style="font-size:12.5px; color:#aaa;">🔥 VCP 변동성 축소</div>
                    <div style="font-size:20px; font-weight:800; color:{vcp_color}; margin:3px 0;">{vcp_main}</div>
                    <div style="font-size:12.5px; color:{vcp_color}; font-weight:700;">{vcp_sub}</div>
                </div>
                <div style="background:rgba(128,128,128,0.12); padding:11px; border-radius:8px; text-align:center;">
                    <div style="font-size:12.5px; color:#aaa;">시가총액 / 거래대금</div>
                    <div style="font-size:20px; font-weight:800; margin:3px 0;">{df_one['시가총액_표시']}</div>
                    <div style="font-size:12.5px; color:#ccc; font-weight:600;">거래대금 {df_one['거래대금_표시']}</div>
                </div>
                <div style="background:rgba(128,128,128,0.12); padding:11px; border-radius:8px; text-align:center;">
                    <div style="font-size:12.5px; color:#aaa;">이익성장 / 밸류</div>
                    <div style="font-size:20px; font-weight:800; color:{growth_color}; margin:3px 0;">{df_one['이익성장률']}%</div>
                    <div style="font-size:12px; color:#ccc; font-weight:600;">PER {df_one['PER']} / PEG {peg_disp}</div>
                </div>
            </div>
            """
            st.markdown(cards_html, unsafe_allow_html=True)

            def b_str(flag):
                return f"<span style='color:{COLOR_RED};font-weight:800;'>✅통과</span>" if flag else f"<span style='color:{COLOR_BLUE};font-weight:700;'>❌미달</span>"

            st.markdown(
                f"<div style='font-size:14.5px; padding:4px 0 8px 0; white-space:nowrap; overflow-x:auto;'>"
                f"<b>🏆 6대 엔진 판정 ({int(df_one['관왕수'])}/6 통과):</b> &nbsp;"
                f"🚀 오닐 {b_str(df_one['P_오닐'])} &nbsp;│&nbsp; "
                f"💎 린치 {b_str(df_one['P_린치'])} &nbsp;│&nbsp; "
                f"🏰 버핏 {b_str(df_one['P_버핏'])} &nbsp;│&nbsp; "
                f"📈 미너비니 {b_str(df_one['P_미너비니'])} &nbsp;│&nbsp; "
                f"⚡ 리버모어 {b_str(df_one['P_리버모어'])} &nbsp;│&nbsp; "
                f"📊 와인스타인 {b_str(df_one['P_와인스타인'])}"
                f"</div>",
                unsafe_allow_html=True
            )

            brief = generate_briefing(
                df_one['시장'], df_one['종목코드'], df_one['종목명'], df_one['업종'],
                df_one['수급상태'], df_one['6개월최고가대비'], df_one['거래량비율'],
                df_one['RS_SCORE'], df_one['VCP포착'], df_one['이익성장률'],
                df_one['ROE'], df_one['PER'], df_one['PEG']
            )
            st.info(brief.replace("<br>", "\n\n"))

# ---------------------------------------------------------------------
# 데이터 스캔 로드 (한국 / 미국 메모리 분리)
# ---------------------------------------------------------------------
state_key = "am_df_kr" if is_korea else "am_df_us"
time_key = "am_time_kr" if is_korea else "am_time_us"

if scan_btn or state_key not in st.session_state:
    if is_korea:
        with st.status("🇰🇷 한국 시장(KOSPI·KOSDAQ) 전 종목 차트·재무·수급 스캔 중...", expanded=True) as status:
            df_all = get_kr_stock_list()
            df_pool = df_all[
                (df_all['Marcap'] >= min_cap_kr * 100_000_000) &
                (df_all['Amount'] >= min_amt_kr * 100_000_000)
            ]
            st.write(f"유동성 통과 {len(df_pool)}개 종목 퀀트·수급 데이터 수집 중 (약 35초 소요)...")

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
            status.update(label="✅ 한국 시장 ALPHA MATRIX 스캔 완료!", state="complete", expanded=False)
    else:
        with st.status("🇺🇸 미국 시장(S&P 500 · 나스닥 · 다우존스) 스캔 중...", expanded=True) as status:
            raw_list = get_us_universe_all()[:250]
            candidates = [c for c in raw_list if c['marcap_b'] >= min_cap_us]
            st.write(f"시총 ${min_cap_us}B 이상 {len(candidates)}개 미국 대표주 1년 차트·실적 수집 중 (약 25~35초 소요)...")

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
            status.update(label="✅ 미국 시장 ALPHA MATRIX 스캔 완료!", state="complete", expanded=False)

df_raw = st.session_state.get(state_key, pd.DataFrame())

# ---------------------------------------------------------------------
# [STEP 3] GURU MATRIX
# ---------------------------------------------------------------------
market_label = "🇰🇷 한국 (KOSPI·KOSDAQ)" if is_korea else "🇺🇸 미국 (S&P 500·NASDAQ·DOW)"

with st.container(border=True):
    st.markdown(f"""
    <div class="am-header">
        <span class="am-badge" style="background-color:#ff4b4b;">GURU MATRIX</span>
        <span class="am-title">🎯 6대 투자 엔진 교차 검증 & 주도 섹터 스캐너 — {market_label}</span>
        <span class="am-sub">기준 일시: {st.session_state.get(time_key, '-')}</span>
    </div>
    """, unsafe_allow_html=True)

    if df_raw.empty:
        st.warning("스캔된 종목이 없습니다. 사이드바의 최소 시가총액·거래대금 기준을 낮춘 뒤 새로고침을 눌러주세요.")
    else:
        # [1단 정렬 바] '모두충족' / '하나이상' + 체크박스 + 전체업종/코스피/코스닥 순서 박스
        with st.container(border=True):
            c_l1, c_l2, c_l3, c_l4, c_l5 = st.columns([1.45, 0.95, 0.85, 0.85, 0.95])
            with c_l1:
                logic_mode = st.radio(
                    "조합 논리",
                    ["모두충족", "하나이상"],
                    horizontal=True,
                    label_visibility="collapsed"
                )
            with c_l2:
                include_near = st.checkbox("▲ 돌파 임박 포함", value=False, help="피벗 돌파 직전(-5% 이내) 후보군 확장")
            with c_l3:
                only_common = st.checkbox("🛡️ 보통주 전용", value=True, help="스팩·우선주·ETF/ETN·리츠 제외")
            with c_l4:
                only_supply = st.checkbox("💰 수급 유입만", value=False, help="한국: 외인·기관 순매수 / 미국: 기관 거래량 급증")

            df_eval = df_raw[df_raw['보통주'] == True].copy() if only_common else df_raw.copy()
            df_eval = evaluate_guru_flags(df_eval, is_korea, include_near=include_near)

            # [2번 수정] 드롭다운 순서: 전체 업종 -> 코스피 -> 코스닥 -> 세부 업종
            with c_l5:
                if is_korea:
                    detail_sectors = sorted([s for s in df_eval['업종'].unique().tolist() if s not in ('KOSPI', 'KOSDAQ', '일반')])
                    sector_options = ["전체 업종", "코스피", "코스닥"] + detail_sectors
                else:
                    detail_sectors = sorted([s for s in df_eval['업종'].unique().tolist() if s not in ('NASDAQ', 'NYSE')])
                    sector_options = ["전체 업종", "NASDAQ", "NYSE"] + detail_sectors
                sel_sector = st.selectbox("업종 필터", sector_options, index=0, label_visibility="collapsed")

            # 오늘의 주도 섹터 TOP 5 요약 바
            active_any_guru = df_eval[df_eval['관왕수'] >= 1]
            if not active_any_guru.empty:
                top_sectors = active_any_guru['업종'].value_counts().head(5)
                sector_badges = " ".join([f"<span style='background:rgba(255,75,75,0.16); color:#ff4b4b; padding:2px 8px; border-radius:5px; font-weight:700;'>▲ {sec} ({cnt}개)</span>" for sec, cnt in top_sectors.items()])
                st.markdown(
                    f"<div style='font-size:13px; margin-top:4px; display:flex; align-items:center; flex-wrap:wrap; gap:6px;'>"
                    f"<b>📊 오늘의 주도 섹터 TOP 5:</b> {sector_badges}"
                    f"</div>",
                    unsafe_allow_html=True
                )

        # 세션 상태 초기화
        default_checks = {
            "chk_oneil": True, "chk_lynch": False, "chk_buffett": False,
            "chk_minervini": True, "chk_livermore": False, "chk_weinstein": False
        }
        for k, v in default_checks.items():
            if k not in st.session_state:
                st.session_state[k] = v

        # [2단 정렬 바] 원클릭 전략 프리셋 6종 (클릭 시 옅은 골드 강조 + 하단 대가 체크박스 자동 동기화)
        cnt_4plus = int((df_eval['관왕수'] >= 4).sum())
        cnt_3plus = int((df_eval['관왕수'] >= 3).sum())
        cnt_breakout = int((df_eval['P_오닐'] & df_eval['P_리버모어']).sum())
        cnt_vcp = int((df_eval['P_미너비니'] & df_eval['VCP포착']).sum())
        cnt_turn = int((df_eval['P_린치'] & df_eval['P_와인스타인']).sum())
        cnt_moat = int(df_eval['P_버핏'].sum())

        curr_preset = st.session_state.get("preset_mode")

        preset_index_map = {"4PLUS": 1, "3PLUS": 2, "BREAKOUT": 3, "VCP_ONLY": 4, "TURN": 5, "MOAT": 6}
        if curr_preset in preset_index_map:
            active_idx = preset_index_map[curr_preset]
            st.markdown(f"""
            <style>
            div[data-testid="stHorizontalBlock"]:has(button[kind="secondary"]) > div:nth-child({active_idx}) button {{
                background-color: rgba(245, 158, 11, 0.22) !important;
                border: 1.5px solid #f59e0b !important;
                color: #fbbf24 !important;
            }}
            </style>
            """, unsafe_allow_html=True)

        # [3번 수정] 프리셋 클릭 시 포함된 대가 항목의 체크박스 자동 체크 표시
        p1, p2, p3, p4, p5, p6 = st.columns(6)
        if p1.button(f"👑 그랜드슬램 4관왕+ ({cnt_4plus})", key="pbtn_1", use_container_width=True):
            st.session_state["preset_mode"] = "4PLUS"
            st.session_state.update({"chk_oneil": True, "chk_lynch": True, "chk_buffett": True, "chk_minervini": True, "chk_livermore": True, "chk_weinstein": True})
            st.rerun()
        if p2.button(f"🔥 3관왕 이상 ({cnt_3plus})", key="pbtn_2", use_container_width=True):
            st.session_state["preset_mode"] = "3PLUS"
            st.session_state.update({"chk_oneil": True, "chk_lynch": True, "chk_buffett": True, "chk_minervini": True, "chk_livermore": True, "chk_weinstein": True})
            st.rerun()
        if p3.button(f"🚀 주도주 돌파 ({cnt_breakout})", key="pbtn_3", use_container_width=True):
            st.session_state["preset_mode"] = "BREAKOUT"
            st.session_state.update({"chk_oneil": True, "chk_lynch": False, "chk_buffett": False, "chk_minervini": False, "chk_livermore": True, "chk_weinstein": False})
            st.rerun()
        if p4.button(f"⚡ 매물소화 VCP ({cnt_vcp})", key="pbtn_4", use_container_width=True):
            st.session_state["preset_mode"] = "VCP_ONLY"
            st.session_state.update({"chk_oneil": False, "chk_lynch": False, "chk_buffett": False, "chk_minervini": True, "chk_livermore": False, "chk_weinstein": False})
            st.rerun()
        if p5.button(f"💎 바닥 턴어라운드 ({cnt_turn})", key="pbtn_5", use_container_width=True):
            st.session_state["preset_mode"] = "TURN"
            st.session_state.update({"chk_oneil": False, "chk_lynch": True, "chk_buffett": False, "chk_minervini": False, "chk_livermore": False, "chk_weinstein": True})
            st.rerun()
        if p6.button(f"🏰 해자 우량주 ({cnt_moat})", key="pbtn_6", use_container_width=True):
            st.session_state["preset_mode"] = "MOAT"
            st.session_state.update({"chk_oneil": False, "chk_lynch": False, "chk_buffett": True, "chk_minervini": False, "chk_livermore": False, "chk_weinstein": False})
            st.rerun()

        # [3단 정렬 바] 6대 투자 엔진 카드
        g_cols = st.columns(6)
        guru_specs = [
            ("chk_oneil", "1엔진 · CAN SLIM", "🚀 윌리엄 오닐", "이익성장+25% · 신고가 · RS", int(df_eval['P_오닐'].sum())),
            ("chk_lynch", "2엔진 · GARP", "💎 피터 린치", "PEG≤1.0 · 이익성장 · 저부채", int(df_eval['P_린치'].sum())),
            ("chk_buffett", "3엔진 · MOAT", "🏰 워렌 버핏", "ROE 12%↑ · 이익률 10%↑", int(df_eval['P_버핏'].sum())),
            ("chk_minervini", "4엔진 · SEPA", "📈 마크 미너비니", "50>150>200 정배열 · 2단계", int(df_eval['P_미너비니'].sum())),
            ("chk_livermore", "5엔진 · PIVOT", "⚡ 제시 리버모어", "6개월 피벗 돌파 · 거래량↑", int(df_eval['P_리버모어'].sum())),
            ("chk_weinstein", "6엔진 · STAGE 2", "📊 스탠 와인스타인", "30주선 우상향 돌파 초입", int(df_eval['P_와인스타인'].sum())),
        ]

        def on_guru_chk_change():
            st.session_state["preset_mode"] = None

        for col, (key, tag, title, rule, cnt) in zip(g_cols, guru_specs):
            with col:
                is_checked = st.checkbox(title, key=key, on_change=on_guru_chk_change)
                card_cls = "guru-card guru-card-active" if is_checked else "guru-card"
                st.markdown(f"""
                <div class="{card_cls}">
                    <div class="guru-tag">{tag}</div>
                    <div class="guru-rule">{rule}</div>
                    <div class="guru-count">{cnt}<span style="font-size:13px; color:#999;">개</span></div>
                </div>
                """, unsafe_allow_html=True)

        # 선택된 조합에 따른 최종 종목 필터링
        preset = st.session_state.get("preset_mode")
        selected_cols = []
        if st.session_state["chk_oneil"]: selected_cols.append("P_오닐")
        if st.session_state["chk_lynch"]: selected_cols.append("P_린치")
        if st.session_state["chk_buffett"]: selected_cols.append("P_버핏")
        if st.session_state["chk_minervini"]: selected_cols.append("P_미너비니")
        if st.session_state["chk_livermore"]: selected_cols.append("P_리버모어")
        if st.session_state["chk_weinstein"]: selected_cols.append("P_와인스타인")

        if preset == "4PLUS":
            df_filtered = df_eval[df_eval['관왕수'] >= 4].copy()
            filter_desc = "👑 그랜드슬램 프리셋: 6대 엔진 중 4개 이상 동시 충족"
        elif preset == "3PLUS":
            df_filtered = df_eval[df_eval['관왕수'] >= 3].copy()
            filter_desc = "🔥 3관왕 이상 프리셋: 6대 엔진 중 3개 이상 동시 충족"
        elif preset == "VCP_ONLY":
            df_filtered = df_eval[(df_eval['P_미너비니'] == True) & (df_eval['VCP포착'] == True)].copy()
            filter_desc = "⚡ 매물소화 VCP 프리셋: 미너비니 2단계 추세 + VCP 변동성 축소 완료"
        else:
            if not selected_cols:
                df_filtered = df_eval[df_eval['관왕수'] >= 1].copy()
                filter_desc = "전체 1관왕 이상 포착 종목"
            elif logic_mode == "모두충족":
                cond = pd.Series(True, index=df_eval.index)
                for c in selected_cols:
                    cond = cond & (df_eval[c] == True)
                df_filtered = df_eval[cond].copy()
                filter_desc = f"선택한 {len(selected_cols)}개 엔진 모두충족"
            else:
                cond = pd.Series(False, index=df_eval.index)
                for c in selected_cols:
                    cond = cond | (df_eval[c] == True)
                df_filtered = df_eval[cond].copy()
                filter_desc = f"선택한 {len(selected_cols)}개 엔진 중 하나이상 충족"

        if only_supply:
            df_filtered = df_filtered[df_filtered['수급유입'] == True]
            filter_desc += " + 💰 수급 유입"

        # 시장구분(코스피/코스닥/NASDAQ/NYSE) 또는 세부 업종 필터 적용
        if sel_sector != "전체 업종" and not df_filtered.empty:
            if sel_sector == "코스피":
                df_filtered = df_filtered[df_filtered['시장구분'] == 'KOSPI']
            elif sel_sector == "코스닥":
                df_filtered = df_filtered[df_filtered['시장구분'] == 'KOSDAQ']
            elif sel_sector in ("NASDAQ", "NYSE"):
                df_filtered = df_filtered[df_filtered['시장구분'] == sel_sector]
            else:
                df_filtered = df_filtered[df_filtered['업종'] == sel_sector]
            filter_desc += f" + [{sel_sector}]"

        # 결과 카운트 요약 바
        st.markdown(
            f"<div style='font-size:16px; font-weight:800; margin: 12px 0 6px 0;'>"
            f"📊 포착 결과: <span style='color:{COLOR_RED};'>{len(df_filtered)}개</span> 종목 "
            f"<span style='font-size:13px; color:#999; font-weight:500;'>({filter_desc}) &nbsp;|&nbsp; 아래 항목 헤더를 클릭하면 내림차순🔽 / 오름차순🔼 정렬됩니다</span>"
            f"</div>",
            unsafe_allow_html=True
        )

        # -----------------------------------------------------------------
        # [클릭 정렬 바] 항목 헤더 클릭 시 내림차순(좋은 순) <-> 오름차순 전환
        # -----------------------------------------------------------------
        if not df_filtered.empty:
            df_filtered['종합점수'] = (df_filtered['관왕수'] * 25) + df_filtered['RS_SCORE'] + (df_filtered['VCP포착'].astype(int) * 15)
            df_filtered['매트릭스_정렬'] = (df_filtered['관왕수'] * 100) + df_filtered['RS_SCORE']
            df_filtered['RSVCP_정렬'] = df_filtered['RS_SCORE'] + (df_filtered['VCP포착'].astype(int) * 20)

            if "sort_col" not in st.session_state:
                st.session_state["sort_col"] = "종합점수"
            if "sort_asc" not in st.session_state:
                st.session_state["sort_asc"] = False

            def toggle_sort(col_key):
                if st.session_state["sort_col"] == col_key:
                    st.session_state["sort_asc"] = not st.session_state["sort_asc"]
                else:
                    st.session_state["sort_col"] = col_key
                    st.session_state["sort_asc"] = False

            def get_sort_label(base_label, col_key):
                if st.session_state["sort_col"] == col_key:
                    arrow = "🔼" if st.session_state["sort_asc"] else "🔽"
                    return f"{base_label} {arrow}"
                return f"{base_label} ↕"

            h_cols = st.columns([0.55, 1.95, 1.5, 0.9, 1.1, 1.2, 1.0, 1.8])
            sort_buttons = [
                (0, "순위", "종합점수"),
                (1, "종목(수급순)", "수급유입"),
                (2, "6대 매트릭스", "매트릭스_정렬"),
                (3, "RS · VCP", "RSVCP_정렬"),
                (4, "현재가 · 시총", "시가총액_정렬"),
                (5, "손절가 · 손익비", "손익비"),
                (6, "전고점 · 거래량", "6개월최고가대비"),
                (7, "투자지표 (ROE순)", "ROE"),
            ]
            for idx_col, lbl, key_col in sort_buttons:
                with h_cols[idx_col]:
                    if st.button(get_sort_label(lbl, key_col), key=f"sbtn_{key_col}", use_container_width=True):
                        toggle_sort(key_col)
                        st.rerun()

            df_sorted = df_filtered.sort_values(
                by=[st.session_state["sort_col"], "거래대금_정렬"],
                ascending=[st.session_state["sort_asc"], False]
            ).head(max_rows).reset_index(drop=True)

            rows_html = []
            for idx, r in df_sorted.iterrows():
                b_list = [
                    ("오", r['P_오닐']), ("린", r['P_린치']), ("버", r['P_버핏']),
                    ("미", r['P_미너비니']), ("리", r['P_리버모어']), ("와", r['P_와인스타인'])
                ]
                badges_str = "".join([f"<span class='{'m-badge-on' if ok else 'm-badge-off'}'>{lbl}</span>" for lbl, ok in b_list])
                matrix_cell = f"{badges_str}<div style='font-size:12px; color:#aaa; margin-top:3px;'><b>{int(r['관왕수'])}/6 통과</b></div>"

                rs_c, _ = get_rs_color_and_label(r['RS_SCORE'])
                vcp_str = f"<span style='color:{COLOR_RED};font-weight:700;'>🔥VCP</span>" if r['VCP포착'] else f"<span style='color:{COLOR_BLUE};'>VCP미포착</span>"
                rs_vcp_cell = f"<span style='color:{rs_c};font-weight:800;font-size:15.5px;'>RS {r['RS_SCORE']}</span><br><span style='font-size:12.5px;'>{vcp_str}</span>"

                d6 = r['6개월최고가대비']
                d6_c = COLOR_RED if d6 > 0 else (COLOR_BLUE if d6 < 0 else COLOR_GREEN)
                d6_s = f"+{d6}%" if d6 > 0 else f"{d6}%"
                pivot_cell = f"<span style='color:{d6_c};font-weight:700;'>{d6_s}</span><br><span style='font-size:12px;color:#999;'>거래량 {r['거래량비율']}%</span>"

                rr_c = COLOR_RED if r['손익비'] >= 2.0 else (COLOR_GREEN if r['손익비'] >= 1.2 else COLOR_BLUE)
                plan_cell = (
                    f"<span style='font-size:14px;'>손절 <b style='color:{COLOR_BLUE};'>{r['손절가_단독']}</b></span><br>"
                    f"<span style='font-size:12.5px; color:{rr_c}; font-weight:700;'>손익비 1:{r['손익비']}</span>"
                )

                sup_c = COLOR_RED if r['수급유입'] else "#888"
                sup_tag = f"<span style='font-size:11.5px; color:{sup_c}; font-weight:700;'>[{r['수급상태']}]</span>"

                if r['시장'] == 'US':
                    name_cell = f"<b>{r['종목코드']}</b> <span style='font-size:13.5px;'>({r['종목명']})</span><br><span style='font-size:12px;color:#999;'>{r['업종']}</span> · {sup_tag}"
                else:
                    name_cell = f"<b style='font-size:15.5px;'>{r['종목명']}</b> <span style='font-size:12px;color:#888;'>{r['종목코드']}</span><br><span style='font-size:12px;color:#999;'>{r['업종']}</span> · {sup_tag}"

                peg_val = f"{r['PEG']:.2f}" if r['PEG'] < 50 else "N/A"
                peg_c = COLOR_RED if (0 < r['PEG'] <= 1.0) else (COLOR_GREEN if (0 < r['PEG'] <= 2.0) else "#ccc")
                per_val = f"{r['PER']:.1f}배" if r['PER'] > 0 else "N/A"
                roe_val = f"{r['ROE']:.1f}%"
                roe_c = COLOR_RED if r['ROE'] >= 15.0 else (COLOR_GREEN if r['ROE'] >= 8.0 else COLOR_BLUE)

                metrics_cell = (
                    f"<div style='font-size:13.5px; line-height:1.55;'>"
                    f"PEG <b style='color:{peg_c};'>{peg_val}</b> &nbsp;│&nbsp; "
                    f"PER <b>{per_val}</b><br>"
                    f"ROE <b style='color:{roe_c};'>{roe_val}</b>"
                    f"</div>"
                )

                rows_html.append(
                    f"<tr>"
                    f"<td class='c-center' style='width:5.5%;'><b>{idx + 1}</b></td>"
                    f"<td class='c-center' style='width:19.5%;'>{name_cell}</td>"
                    f"<td class='c-center' style='width:15.0%;'>{matrix_cell}</td>"
                    f"<td class='c-center' style='width:9.0%;'>{rs_vcp_cell}</td>"
                    f"<td class='c-center' style='width:11.0%;'><b>{r['종가_표시']}</b><br><span style='font-size:12px;color:#999;'>시총 {r['시가총액_표시']}</span></td>"
                    f"<td class='c-center' style='width:12.0%;'>{plan_cell}</td>"
                    f"<td class='c-center' style='width:10.0%;'>{pivot_cell}</td>"
                    f"<td class='c-center' style='width:18.0%;'>{metrics_cell}</td>"
                    f"</tr>"
                )

            table_html = (
                "<style>"
                "table.am-table { width: 100%; border-collapse: collapse; font-size: 14.5px; margin-top: 2px; table-layout: fixed; }"
                "table.am-table tbody td { padding: 11px 6px !important; border-bottom: 1px solid rgba(128,128,128,0.2) !important; vertical-align: middle !important; line-height: 1.45; word-wrap: break-word; }"
                "table.am-table tbody td.c-center { text-align: center !important; }"
                "table.am-table tbody tr:hover { background: rgba(128,128,128,0.08); }"
                "</style>"
                "<table class='am-table'><tbody>"
                + "".join(rows_html) +
                "</tbody></table>"
            )
            st.markdown(table_html, unsafe_allow_html=True)
        else:
            st.info("현재 조건 조합에 해당하는 종목이 없습니다. 상단에서 '하나이상'으로 바꾸거나 '▲ 돌파 임박 포함'을 체크해 보세요.")
