import streamlit as st
import pandas as pd
import requests
import yfinance as yf
from datetime import datetime, timedelta
import FinanceDataReader as fdr
from google import genai
from google.genai import types
from concurrent.futures import ThreadPoolExecutor

# 페이지 기본 설정
st.set_page_config(page_title="Charles_투자대가 스크리닝", page_icon="📈", layout="wide")

# API 키 로드
try:
    GEMINI_API_KEY = st.secrets["GEMINI_API_KEY"]
    client = genai.Client(api_key=GEMINI_API_KEY)
except Exception:
    st.error("⚠️ Streamlit Secrets에 GEMINI_API_KEY가 설정되지 않았습니다.")
    st.stop()

# 상단 타이틀 및 시장 전환 스위치
col_title, col_market = st.columns([3, 1.3])
with col_title:
    st.title("📈 Charles_투자대가 스크리닝")
with col_market:
    st.write("")
    market_mode = st.radio(
        "시장 선택",
        ["🇰🇷 한국 주식 (KRX)", "🇺🇸 미국 주식 (S&P 500)"],
        horizontal=True,
        label_visibility="collapsed"
    )

is_korea = market_mode.startswith("🇰🇷")

if is_korea:
    st.caption("🇰🇷 코스피·코스닥 전 종목 대상 | 4단계 통합 파이프라인 및 5대 투자 대가(오닐·린치·버핏·리버모어·와인스타인) 실시간 분석")
else:
    st.caption("🇺🇸 미국 S&P 500 핵심 종목 대상 | 4단계 통합 파이프라인 및 5대 투자 대가(오닐·린치·버핏·리버모어·와인스타인) 실시간 분석")

# 사이드바 필터 (선택한 시장에 맞춰 단위·기본값 자동 전환)
with st.sidebar:
    st.header("⚙️ 시장별 필터 설정")
    if is_korea:
        min_cap_kr = st.number_input("최소 시가총액 (억원)", value=1500, step=500)
        min_amt_kr = st.number_input("최소 거래대금 (억원)", value=30, step=10)
    else:
        min_cap_us = st.number_input("최소 시가총액 (Billion $, 십억달러)", value=5.0, step=1.0)
        min_amt_us = st.number_input("최소 거래대금 (Million $, 백만달러)", value=50.0, step=10.0)

    top_n = st.slider("탭별 추출 종목 수", 3, 10, 5)
    scan_btn = st.button(
        f"🚀 {'한국' if is_korea else '미국'} 시장 실시간 스캔 실행",
        type="primary",
        use_container_width=True
    )
    st.markdown("---")
    st.markdown("""
    **📌 대가별 핵심 스크리닝 기준**
    * **🏆 4단계 통합:** 오닐(고성장) → 린치(저PEG) → 미너비니(2단계 정배열) → 리버모어(6개월 피벗 돌파 & 거래량 150%↑)
    * **🚀 윌리엄 오닐:** 이익 고성장 + 52주 신고가 근접 + 거래량 유입
    * **💎 피터 린치:** 저PEG + 이익 성장 + 재무 건전성
    * **🏰 워렌 버핏:** 고ROE + 높은 영업이익률 + 낮은 부채비율
    * **⚡ 제시 리버모어:** 6개월 피벗 돌파(-2%↑) + 거래량 150%↑
    * **📊 스탠 와인스타인:** 30주(150일)선 우상향 전환 및 돌파(2단계 상승 초입)
    """)

# =====================================================================
# [한국 주식] 데이터 수집 함수
# =====================================================================
def fetch_kr_stock_profile(row_dict, one_year_ago):
    ticker = str(row_dict['Code']).zfill(6)
    name = row_dict['Name']
    marcap_uk = int(row_dict['Marcap'] // 100_000_000)
    amount_uk = int(row_dict['Amount'] // 100_000_000)

    try:
        ohlcv = fdr.DataReader(ticker, one_year_ago)
        if len(ohlcv) < 200:
            return None

        close = ohlcv['Close']
        high = ohlcv['High']
        low = ohlcv['Low']
        volume = ohlcv['Volume']

        curr_price = int(close.iloc[-1])
        prev_price = int(close.iloc[-2])
        high_6m = high.iloc[-121:-1].max()
        high_52w = high.iloc[:-1].max()
        low_52w = low.iloc[:-1].min()

        diff_6m = ((curr_price - high_6m) / high_6m) * 100
        diff_52w = ((curr_price - high_52w) / high_52w) * 100

        avg_vol_20 = volume.iloc[-21:-1].mean()
        vol_ratio = (volume.iloc[-1] / avg_vol_20) * 100 if avg_vol_20 > 0 else 0

        ma50 = close.rolling(50).mean().iloc[-1]
        ma150 = close.rolling(150).mean().iloc[-1]
        ma150_1m_ago = close.rolling(150).mean().iloc[-21]
        ma200 = close.rolling(200).mean().iloc[-1]
        ma200_1m_ago = close.rolling(200).mean().iloc[-21]

        is_uptrend = (curr_price > ma50) and (ma50 >= ma150)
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
            (vol_ratio >= 150)
        )

        headers = {'User-Agent': 'Mozilla/5.0'}
        sector = "일반"
        try:
            basic_res = requests.get(f"https://m.stock.naver.com/api/stock/{ticker}/basic", headers=headers, timeout=3).json()
            if basic_res.get('industryCodeName'):
                sector = basic_res['industryCodeName']
            elif basic_res.get('stockExchangeType', {}).get('name'):
                sector = basic_res['stockExchangeType']['name']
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

        marcap_str = f"{marcap_uk / 10000:.1f}조원" if marcap_uk >= 10000 else f"{marcap_uk:,}억원"

        return {
            '시장': 'KR',
            '종목코드': ticker,
            '종목명': name,
            '업종': sector,
            '시가총액_정렬': marcap_uk,
            '시가총액_표시': marcap_str,
            '종가_표시': f"{curr_price:,}원",
            '6개월최고가대비': round(diff_6m, 1),
            '52주최고가대비': round(diff_52w, 1),
            '거래대금_정렬': amount_uk,
            '거래대금_표시': f"{amount_uk:,}억원",
            '거래량비율': int(vol_ratio),
            '정배열': is_uptrend,
            '미너비니통과': pass_minervini,
            '와인스타인통과': pass_weinstein,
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
# [미국 주식] 데이터 수집 함수
# =====================================================================
@st.cache_data(ttl=86400)
def get_us_universe():
    sp500 = fdr.StockListing('S&P500')
    symbols = sp500['Symbol'].str.replace('.', '-', regex=False).tolist()
    sector_map = dict(zip(sp500['Symbol'].str.replace('.', '-', regex=False), sp500['Sector']))
    name_map = dict(zip(sp500['Symbol'].str.replace('.', '-', regex=False), sp500['Name']))
    return list(set(symbols)), sector_map, name_map

def fetch_us_stock_profile(ticker, sector_map, name_map):
    try:
        stock = yf.Ticker(ticker)
        hist = stock.history(period="1y")
        if len(hist) < 200:
            return None

        close = hist['Close']
        high = hist['High']
        low = hist['Low']
        volume = hist['Volume']

        curr_price = float(close.iloc[-1])
        prev_price = float(close.iloc[-2])
        avg_vol_20 = float(volume.iloc[-21:-1].mean())
        curr_vol = float(volume.iloc[-1])
        vol_ratio = (curr_vol / avg_vol_20) * 100 if avg_vol_20 > 0 else 0
        amount_m = (curr_price * curr_vol) / 1_000_000

        high_6m = float(high.iloc[-121:-1].max())
        high_52w = float(high.iloc[:-1].max())
        low_52w = float(low.iloc[:-1].min())

        diff_6m = ((curr_price - high_6m) / high_6m) * 100
        diff_52w = ((curr_price - high_52w) / high_52w) * 100

        ma50 = close.rolling(50).mean().iloc[-1]
        ma150 = close.rolling(150).mean().iloc[-1]
        ma150_1m_ago = close.rolling(150).mean().iloc[-21]
        ma200 = close.rolling(200).mean().iloc[-1]
        ma200_1m_ago = close.rolling(200).mean().iloc[-21]

        is_uptrend = (curr_price > ma50) and (ma50 >= ma150)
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
            (vol_ratio >= 150)
        )

        # 상승 추세 또는 와인스타인 돌파 종목만 재무 상세 조회 (속도 최적화)
        if not (is_uptrend or pass_weinstein):
            return None

        info = stock.info
        marcap_b = (info.get('marketCap', 0) or 0) / 1_000_000_000
        if marcap_b == 0:
            return None

        earnings_growth = (info.get('earningsGrowth') or info.get('revenueGrowth') or 0) * 100
        opm = (info.get('operatingMargins') or 0) * 100
        roe = (info.get('returnOnEquity') or 0) * 100
        debt = info.get('debtToEquity') or 999.0
        per = info.get('trailingPE') or info.get('forwardPE') or 0.0
        pbr = info.get('priceToBook') or 99.0
        peg = info.get('pegRatio') or ((per / earnings_growth) if (per > 0 and earnings_growth > 0) else 99.0)

        return {
            '시장': 'US',
            '종목코드': ticker,
            '종목명': name_map.get(ticker, info.get('shortName', ticker)),
            '업종': sector_map.get(ticker, info.get('sector', 'US Equity')),
            '시가총액_정렬': round(marcap_b, 1),
            '시가총액_표시': f"${marcap_b:.1f}B",
            '종가_표시': f"${curr_price:,.2f}",
            '6개월최고가대비': round(diff_6m, 1),
            '52주최고가대비': round(diff_52w, 1),
            '거래대금_정렬': round(amount_m, 1),
            '거래대금_표시': f"${amount_m:,.0f}M",
            '거래량비율': int(vol_ratio),
            '정배열': is_uptrend,
            '미너비니통과': pass_minervini,
            '와인스타인통과': pass_weinstein,
            '이익성장률': round(earnings_growth, 1),
            '영업이익률': round(opm, 1),
            'ROE': round(roe, 1),
            '부채비율': round(debt, 1),
            'PER': round(per, 1),
            'PBR': round(pbr, 2),
            'PEG': round(peg, 2)
        }
    except Exception:
        return None

# =====================================================================
# [공통] Gemini AI 실시간 팩트 분석 코멘트 생성
# =====================================================================
@st.cache_data(ttl=3600, show_spinner=False)
def generate_unified_comment(market, mode_name, ticker, name, sector, marcap_str, price_str, diff_6m, diff_52w, amt_str, vol_ratio, growth_rate, opm, roe, debt, per, pbr, peg):
    if market == 'KR':
        news_summary, supply_info = fetch_kr_news_and_supply(ticker)
        extra_context = f"- 수급 동향: {supply_info}\n- 네이버 금융 최신 뉴스: {news_summary}"
    else:
        extra_context = "- 시장: 미국 증시 (S&P 500 구성종목, 최근 분기 어닝 및 월가 가이던스 기준)"

    prompt = f"""
    당신은 여의도와 월스트리트를 커버하는 수석 퀀트·기업분석 애널리스트입니다.
    '{mode_name}' 관점에서 아래 종목의 **실제 재무 수치, 수급, 최신 뉴스 및 Google 검색 팩트**를 종합하여 한국어로 핵심 분석을 작성하세요.

    [기업 및 시세·재무 팩트]
    - 종목: {name} ({ticker}) / 업종: {sector} / 시가총액: {marcap_str}
    - 현재가: {price_str} / 거래대금: {amt_str} (20일 평균 대비 거래량 {vol_ratio}%)
    - 고점 대비: 6개월 최고가 대비 {diff_6m}%, 52주 최고가 대비 {diff_52w}%
    - 실적/밸류: 이익성장률 {growth_rate}%, 영업이익률 {opm}%, ROE {roe}%, 부채비율 {debt}%, PER {per}배, PBR {pbr}배, PEG {peg}
    {extra_context}

    [엄격한 작성 규칙]
    1. 추상적인 일반론은 절대 쓰지 말고, 구체적 수치(성장률·PER·ROE·수급 등)와 실제 촉매제(수주, 어닝 서프라이즈, 가이던스, 업황, 지배구조/밸류 리스크 등)를 근거로 적으세요.
    2. 반드시 아래 2줄 형식으로만 한국어로 출력하세요:
       • 핵심 포인트: (주가 강세·돌파의 실질적 촉매제와 실적/수급 강점 1문장)
       • 확인할 점: (재무·밸류·업황상 주의해야 할 구체적 리스크 1문장)
    """
    try:
        res = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                tools=[{"google_search": {}}],
                temperature=0.2
            )
        )
        lines = [line.strip() for line in res.text.strip().split('\n') if line.strip()]
        return "<br>".join(lines[:2])
    except Exception:
        return (
            f"• 핵심 포인트: 이익성장률 {growth_rate}%·ROE {roe}% 기반 거래량 {vol_ratio}% 동반 상승<br>"
            f"• 확인할 점: PER {per}배(PBR {pbr}배) 밸류에이션 수준 및 실적 모멘텀 지속 여부 점검 필요"
        )

# =====================================================================
# [공통] 테이블 렌더링 함수 (모든 항목 헤더/셀 가운데 정렬)
# =====================================================================
def render_unified_table(title_text, subtitle, df_sub, sort_col, high_col_name, status_tag=False):
    st.subheader(f"{title_text} ({len(df_sub)}개)")
    st.caption(subtitle)

    if df_sub.empty:
        st.info("현재 시장 기준 해당 조건을 모두 충족한 종목이 없습니다.")
        return

    df_top = df_sub.sort_values(by=sort_col, ascending=False).head(top_n).reset_index(drop=True)

    table_rows = []
    with st.spinner("🤖 실시간 뉴스·수급 데이터 수집 및 AI 정밀 분석 중..."):
        for idx, row in df_top.iterrows():
            comment_html = generate_unified_comment(
                row['시장'], title_text,
                row['종목코드'], row['종목명'], row['업종'],
                row['시가총액_표시'], row['종가_표시'],
                row['6개월최고가대비'], row['52주최고가대비'],
                row['거래대금_표시'], row['거래량비율'],
                row['이익성장률'], row['영업이익률'], row['ROE'],
                row['부채비율'], row['PER'], row['PBR'], row['PEG']
            )
            diff_val = row[high_col_name]
            diff_str = f"+{diff_val}%" if diff_val > 0 else f"{diff_val}%"

            if row['시장'] == 'US':
                name_display = f"{row['종목코드']} ({row['종목명']})<br><span style='font-size:12px; color:#888;'>{row['업종']}</span>"
            else:
                name_display = f"{row['종목명']}<br><span style='font-size:12px; color:#888;'>({row['업종']})</span>"

            if status_tag and '통과상태' in row:
                name_display = f"<span style='font-size:12px; color:#ff4b4b;'>{row['통과상태']}</span><br>{name_display}"

            table_rows.append({
                "순위": idx + 1,
                "종목명 (업종)": name_display,
                "시가총액": row['시가총액_표시'],
                "종가": row['종가_표시'],
                "이전 최고가 대비": diff_str,
                "거래대금": row['거래대금_표시'],
                "핵심 포인트 및 유의사항": comment_html
            })

    html_parts = [
        '<style>',
        'table.charles-grid { width: 100%; border-collapse: collapse; font-size: 14px; margin: 12px 0 24px 0; }',
        'table.charles-grid thead tr th { background-color: rgba(128,128,128,0.18) !important; padding: 12px 8px !important; border-bottom: 2px solid rgba(128,128,128,0.35) !important; font-weight: 700 !important; text-align: center !important; vertical-align: middle !important; white-space: nowrap; }',
        'table.charles-grid tbody tr td { padding: 12px 10px !important; border-bottom: 1px solid rgba(128,128,128,0.2) !important; vertical-align: middle !important; line-height: 1.5; }',
        'table.charles-grid tbody tr td.c-center { text-align: center !important; white-space: nowrap; }',
        'table.charles-grid tbody tr td.c-left { text-align: left !important; }',
        'table.charles-grid tbody tr:hover { background-color: rgba(128,128,128,0.08); }',
        '</style>',
        '<table class="charles-grid"><thead><tr>',
        '<th style="width:60px;">순위</th>',
        '<th style="width:190px;">종목명 (업종)</th>',
        '<th style="width:100px;">시가총액</th>',
        '<th style="width:100px;">종가</th>',
        '<th style="width:115px;">이전 최고가 대비</th>',
        '<th style="width:105px;">거래대금</th>',
        '<th>핵심 포인트 및 유의사항 (실시간 뉴스 · 수급 · 재무 팩트)</th>',
        '</tr></thead><tbody>'
    ]

    for r in table_rows:
        html_parts.append(
            f'<tr>'
            f'<td class="c-center"><b>{r["순위"]}</b></td>'
            f'<td class="c-center"><b>{r["종목명 (업종)"]}</b></td>'
            f'<td class="c-center">{r["시가총액"]}</td>'
            f'<td class="c-center">{r["종가"]}</td>'
            f'<td class="c-center"><b>{r["이전 최고가 대비"]}</b></td>'
            f'<td class="c-center">{r["거래대금"]}</td>'
            f'<td class="c-left">{r["핵심 포인트 및 유의사항"]}</td>'
            f'</tr>'
        )

    html_parts.append('</tbody></table>')
    st.markdown("".join(html_parts), unsafe_allow_html=True)

# =====================================================================
# 메인 스캔 실행 및 상태 관리 (한국 / 미국 각각 별도 메모리 저장)
# =====================================================================
state_key = "df_kr" if is_korea else "df_us"
time_key = "time_kr" if is_korea else "time_us"

if scan_btn or state_key not in st.session_state:
    if is_korea:
        with st.status("🇰🇷 한국 주식(코스피·코스닥) 전 종목 데이터 수집 및 분석 중...", expanded=True) as status:
            st.write("1️⃣ 전 종목 시세 및 거래대금 로드 중...")
            df_all = pd.concat([fdr.StockListing('KOSPI'), fdr.StockListing('KOSDAQ')], ignore_index=True)
            df_all['Marcap'] = pd.to_numeric(df_all['Marcap'], errors='coerce')
            df_all['Amount'] = pd.to_numeric(df_all['Amount'], errors='coerce')

            df_pool = df_all[
                (df_all['Marcap'] >= min_cap_kr * 100_000_000) &
                (df_all['Amount'] >= min_amt_kr * 100_000_000)
            ]
            st.write(f"2️⃣ 유동성 통과 {len(df_pool)}개 종목 차트·재무·업종 동시 수집 중 (약 30~40초 소요)...")

            one_year_ago = (datetime.now() - timedelta(days=370)).strftime("%Y-%m-%d")
            records = df_pool.to_dict('records')
            profiles = []
            with ThreadPoolExecutor(max_workers=12) as executor:
                futures = [executor.submit(fetch_kr_stock_profile, r, one_year_ago) for r in records]
                for f in futures:
                    res = f.result()
                    if res:
                        profiles.append(res)

            st.session_state[state_key] = pd.DataFrame(profiles)
            st.session_state[time_key] = datetime.now().strftime("%Y-%m-%d %H:%M")
            status.update(label="✅ 한국 주식 투자대가 스크리닝 완료!", state="complete", expanded=False)
    else:
        with st.status("🇺🇸 미국 주식(S&P 500) 전 종목 차트·펀더멘털 분석 중...", expanded=True) as status:
            tickers, sector_map, name_map = get_us_universe()
            st.write(f"1️⃣ S&P 500 {len(tickers)}개 핵심 종목 차트 및 실적 데이터 수집 중 (약 30~40초 소요)...")

            profiles = []
            with ThreadPoolExecutor(max_workers=15) as executor:
                futures = [executor.submit(fetch_us_stock_profile, t, sector_map, name_map) for t in tickers]
                for f in futures:
                    res = f.result()
                    if res and res['시가총액_정렬'] >= min_cap_us and res['거래대금_정렬'] >= min_amt_us:
                        profiles.append(res)

            st.session_state[state_key] = pd.DataFrame(profiles)
            st.session_state[time_key] = datetime.now().strftime("%Y-%m-%d %H:%M")
            status.update(label="✅ 미국 주식 투자대가 스크리닝 완료!", state="complete", expanded=False)

df_active = st.session_state.get(state_key, pd.DataFrame())

if not df_active.empty:
    market_label = "🇰🇷 한국 시장" if is_korea else "🇺🇸 미국 시장"
    st.markdown(f"**선택 시장:** {market_label} | **기준 일시:** {st.session_state.get(time_key)} | **분석 대상(1차 필터 통과):** {len(df_active)}개 종목")

    tab_all, tab_oneil, tab_lynch, tab_buffett, tab_livermore, tab_weinstein = st.tabs([
        "🏆 4단계 통합 (오닐→린치→미너비니→리버모어)",
        "🚀 윌리엄 오닐",
        "💎 피터 린치",
        "🏰 워렌 버핏",
        "⚡ 제시 리버모어",
        "📊 스탠 와인스타인 (차티스트)"
    ])

    # 시장별 기준치 미세 조정 (미국 우량주는 성장률 20%, PEG 1.5 기준 적용)
    growth_cut = 25.0 if is_korea else 20.0
    peg_cut_all = 1.2 if is_korea else 1.5
    peg_cut_lynch = 1.0 if is_korea else 1.2
    debt_cut_lynch = 100.0 if is_korea else 120.0
    roe_cut_buffett = 12.0 if is_korea else 15.0
    opm_cut_buffett = 10.0 if is_korea else 12.0
    debt_cut_buffett = 80.0 if is_korea else 100.0

    # [탭 1] 4단계 통합
    with tab_all:
        cond_123 = (
            (df_active['이익성장률'] >= growth_cut) &
            (df_active['PEG'] > 0) & (df_active['PEG'] <= peg_cut_all) &
            (df_active['미너비니통과'] == True)
        )
        cond_4 = (df_active['6개월최고가대비'] >= -3.0) & (df_active['거래량비율'] >= 150)

        df_4pass = df_active[cond_123 & cond_4].copy()
        df_4pass['통과상태'] = "★[4단계올패스]"

        df_3pass = df_active[cond_123 & (~cond_4)].copy()
        df_3pass['통과상태'] = "⏳[돌파대기]"

        render_unified_table(
            "🏆 4단계 올패스 (즉시 매수 타점 포착)",
            f"1.오닐(성장 +{growth_cut}%↑) → 2.린치(PEG ≤ {peg_cut_all}) → 3.미너비니(2단계 상승추세) → 4.리버모어(6개월 피벗 돌파 & 거래량 150%↑) 모두 통과",
            df_4pass, "거래대금_정렬", "6개월최고가대비", status_tag=True
        )
        st.markdown("---")
        render_unified_table(
            "⏳ 1~3단계 통과 · 리버모어 돌파 대기 관심주",
            "오닐·린치·미너비니 기준은 이미 충족했으며 6개월 최고가(피벗) 돌파만 앞둔 후보군",
            df_3pass, "거래대금_정렬", "6개월최고가대비", status_tag=True
        )

    # [탭 2] 윌리엄 오닐
    with tab_oneil:
        df_oneil = df_active[
            (df_active['이익성장률'] >= growth_cut) &
            (df_active['정배열'] == True) &
            (df_active['52주최고가대비'] >= -15.0) &
            (df_active['거래량비율'] >= 120)
        ]
        render_unified_table(
            "🚀 윌리엄 오닐 기준 포착 종목",
            f"CAN SLIM 기준: 이익성장 +{growth_cut}%↑ + 52주 신고가 근접(-15% 이내) + 거래량 120%↑ 유입",
            df_oneil, "거래대금_정렬", "52주최고가대비"
        )

    # [탭 3] 피터 린치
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

    # [탭 4] 워렌 버핏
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

    # [탭 5] 제시 리버모어
    with tab_livermore:
        df_livermore = df_active[
            (df_active['6개월최고가대비'] >= -2.0) &
            (df_active['거래량비율'] >= 150) &
            (df_active['정배열'] == True)
        ]
        render_unified_table(
            "⚡ 제시 리버모어 기준 포착 종목",
            "피벗 포인트 돌파 기준: 6개월 최고가 돌파(-2% 이상) + 20일 평균 대비 거래량 150%↑ 폭발",
            df_livermore, "거래대금_정렬", "6개월최고가대비"
        )

    # [탭 6] 스탠 와인스타인
    with tab_weinstein:
        df_weinstein = df_active[df_active['와인스타인통과'] == True]
        render_unified_table(
            "📊 스탠 와인스타인 기준 포착 종목 (Stage 2 상승 초입)",
            "차트 스테이지 분석: 우상향 전환한 30주(150일) 이동평균선을 거래량 150%↑ 동반 돌파하는 상승 초입 종목",
            df_weinstein, "거래대금_정렬", "6개월최고가대비"
        )
