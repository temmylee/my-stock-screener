import streamlit as st
import pandas as pd
import requests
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

st.title("📈 Charles_투자대가 스크리닝")
st.caption("통합 파이프라인(오닐→린치→미너비니→리버모어) 및 5대 투자 대가(오닐 · 린치 · 버핏 · 리버모어 · 와인스타인) 실시간 뉴스·수급·재무 분석")

# 사이드바 기본 유동성 필터
with st.sidebar:
    st.header("⚙️ 기본 시장 필터")
    min_cap = st.number_input("최소 시가총액 (억원)", value=1500, step=500, help="초소형 잡주 제외 기준")
    min_amount = st.number_input("최소 거래대금 (억원)", value=30, step=10, help="유동성 확보 기준")
    top_n = st.slider("탭별 추출 종목 수", 3, 10, 5)
    scan_btn = st.button("🚀 전 종목 실시간 스캔 실행", type="primary", use_container_width=True)
    st.markdown("---")
    st.markdown("""
    **📌 대가별 핵심 스크리닝 기준**
    * **🏆 4단계 통합:** 오닐(성장 +25%↑) → 린치(PEG ≤ 1.2) → 미너비니(2단계 정배열) → 리버모어(6개월 피벗 돌파 & 거래량 150%↑)
    * **🚀 윌리엄 오닐:** 영업이익 +25%↑, 52주 신고가 근접(-15% 이내), 거래량 120%↑
    * **💎 피터 린치:** PEG ≤ 1.0, 이익성장 +15%↑, 부채비율 100%↓
    * **🏰 워렌 버핏:** ROE 12%↑, 영업이익률 10%↑, 부채비율 80%↓, PBR ≤ 2.5
    * **⚡ 제시 리버모어:** 6개월 피벗 돌파(-2%↑), 거래량 150%↑
    * **📊 스탠 와인스타인:** 30주(150일) 이동평균선 우상향 전환 및 돌파(2단계 상승 초입), 거래량 150%↑
    """)

# 1. 개별 종목 차트 + 재무 + 업종 데이터 수집 함수
def fetch_stock_profile(row_dict, one_year_ago):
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

        # 이동평균선 계산
        ma50 = close.rolling(50).mean().iloc[-1]
        ma150 = close.rolling(150).mean().iloc[-1]
        ma150_1m_ago = close.rolling(150).mean().iloc[-21]
        ma200 = close.rolling(200).mean().iloc[-1]
        ma200_1m_ago = close.rolling(200).mean().iloc[-21]

        is_uptrend = (curr_price > ma50) and (ma50 >= ma150)

        # 마크 미너비니 2단계 상승추세 검증
        pass_minervini = (
            (curr_price > ma150) and (curr_price > ma200) and
            (ma150 > ma200) and (ma200 > ma200_1m_ago) and
            (curr_price >= low_52w * 1.30) and (curr_price >= high_52w * 0.75)
        )

        # 스탠 와인스타인 2단계 진입 검증
        diff_ma150 = ((curr_price - ma150) / ma150) * 100
        pass_weinstein = (
            (0.0 <= diff_ma150 <= 12.0) and
            (ma150 > ma150_1m_ago) and
            (curr_price > prev_price) and
            (vol_ratio >= 150)
        )

        headers = {'User-Agent': 'Mozilla/5.0'}
        
        # 업종명 추출
        sector = "일반"
        try:
            basic_url = f"https://m.stock.naver.com/api/stock/{ticker}/basic"
            basic_res = requests.get(basic_url, headers=headers, timeout=3).json()
            if basic_res.get('industryCodeName'):
                sector = basic_res['industryCodeName']
            elif basic_res.get('stockExchangeType', {}).get('name'):
                sector = basic_res['stockExchangeType']['name']
        except Exception:
            pass

        # 재무제표 추출
        url = f"https://m.stock.naver.com/api/stock/{ticker}/finance/annual"
        res = requests.get(url, headers=headers, timeout=4).json()
        rows = res['financeInfo']['rowList']

        def extract_latest_vals(keyword):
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

        op_vals = extract_latest_vals('영업이익')
        opm_vals = extract_latest_vals('영업이익률')
        roe_vals = extract_latest_vals('ROE')
        debt_vals = extract_latest_vals('부채비율')
        per_vals = extract_latest_vals('PER')
        pbr_vals = extract_latest_vals('PBR')

        growth_rate = ((op_vals[-1] - op_vals[-2]) / op_vals[-2] * 100) if (len(op_vals) >= 2 and op_vals[-2] > 0) else 0.0
        opm = opm_vals[-1] if opm_vals else 0.0
        roe = roe_vals[-1] if roe_vals else 0.0
        debt = debt_vals[-1] if debt_vals else 999.0
        per = per_vals[-1] if (per_vals and per_vals[-1] > 0) else 0.0
        pbr = pbr_vals[-1] if (pbr_vals and pbr_vals[-1] > 0) else 99.0
        peg = (per / growth_rate) if (per > 0 and growth_rate > 0) else 99.0

        return {
            '종목코드': ticker,
            '종목명': name,
            '업종': sector,
            '시가총액_억': marcap_uk,
            '종가': curr_price,
            '6개월최고가대비': round(diff_6m, 1),
            '52주최고가대비': round(diff_52w, 1),
            '150일선이격': round(diff_ma150, 1),
            '거래대금_억': amount_uk,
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

# 2. 네이버 금융 실시간 뉴스 + 외국인/기관 수급 데이터 수집 함수
def fetch_realtime_news_and_supply(ticker):
    headers = {'User-Agent': 'Mozilla/5.0'}
    news_titles = []
    supply_info = "수급 데이터 없음"

    # 2-1. 네이버 금융 최신 종목 뉴스 5개 수집
    try:
        news_url = f"https://m.stock.naver.com/api/news/stock/{ticker}?pageSize=5&page=1"
        news_res = requests.get(news_url, headers=headers, timeout=4).json()
        if isinstance(news_res, list):
            for group in news_res:
                for item in group.get('items', []):
                    title = item.get('title', '').replace('&quot;', '"').replace('&amp;', '&')
                    if title:
                        news_titles.append(title)
    except Exception:
        pass

    # 2-2. 네이버 금융 최근 외국인/기관 순매수 동향 수집
    try:
        trend_url = f"https://m.stock.naver.com/api/stock/{ticker}/trend"
        trend_res = requests.get(trend_url, headers=headers, timeout=4).json()
        if isinstance(trend_res, list) and len(trend_res) > 0:
            latest = trend_res[0]
            frgn = latest.get('foreignPureBuyQuant', '0')
            orgn = latest.get('organPureBuyQuant', '0')
            supply_info = f"최근일 외국인 {frgn}주, 기관 {orgn}주 순매수"
    except Exception:
        pass

    news_summary = " / ".join(news_titles[:4]) if news_titles else "최근 특이 공시·뉴스 없음"
    return news_summary, supply_info

# 3. 실시간 뉴스 + 수급 + 구글 검색을 결합한 팩트 기반 AI 코멘트 생성
@st.cache_data(ttl=3600, show_spinner=False)
def generate_deep_comment(mode_name, ticker, name, sector, marcap_uk, curr_price, diff_6m, diff_52w, amount_uk, vol_ratio, growth_rate, opm, roe, debt, per, pbr, peg):
    news_summary, supply_info = fetch_realtime_news_and_supply(ticker)

    prompt = f"""
    당신은 여의도 증권사 리서치센터의 수석 퀀트·기업분석 애널리스트입니다.
    '{mode_name}' 관점에서 아래 종목의 **실제 재무 수치, 외국인/기관 수급, 최신 뉴스 헤드라인 및 Google 검색 결과**를 종합하여, 투자자가 즉시 매매 판단에 활용할 수 있는 구체적인 분석을 작성하세요.

    [기업 및 시세·재무 팩트]
    - 종목명: {name} ({ticker}) / 업종: {sector} / 시가총액: {marcap_uk:,}억원
    - 현재가: {curr_price:,}원 / 거래대금: {amount_uk:,}억원 (20일 평균 대비 거래량 {vol_ratio}%)
    - 고점 대비: 6개월 최고가 대비 {diff_6m}%, 52주 최고가 대비 {diff_52w}%
    - 실적/밸류: 영업이익 성장률 {growth_rate}%, 영업이익률 {opm}%, ROE {roe}%, 부채비율 {debt}%, PER {per}배, PBR {pbr}배, PEG {peg}
    - 수급 동향: {supply_info}
    - 네이버 금융 최신 뉴스: {news_summary}

    [엄격한 작성 규칙]
    1. "실적 지속성 점검 필요", "수급 변화 주의" 같은 뻔하고 추상적인 교과서 멘트는 절대 쓰지 마세요.
    2. 반드시 **구체적인 수치(성장률·PER·ROE·수급량 등)와 실제 뉴스/업황 팩트(수주, 수출, 자회사 구조, 일회성 이익, 원재료 변수 등)**를 근거로 적으세요.
    3. 아래 2줄 형식으로만 깔끔하게 출력하세요 (불필요한 인사말이나 마크다운 기호 제외):
       • 핵심 포인트: (주가 돌파의 실질적 촉매제, 실적·수급 강점을 구체적 수치와 함께 1문장으로 요약)
       • 확인할 점: (재무·밸류·지배구조·업황상 실제 리스크 요인 1가지를 구체적으로 지적)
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
        text = res.text.strip()
        # 줄바꿈을 HTML <br> 태그로 변환하여 표 안에서 2줄로 깔끔하게 표시
        lines = [line.strip() for line in text.split('\n') if line.strip()]
        return "<br>".join(lines[:2])
    except Exception:
        return (
            f"• 핵심 포인트: 영업이익 성장률 {growth_rate}%·ROE {roe}% 기반 거래량 {vol_ratio}% 동반 돌파 ({supply_info})<br>"
            f"• 확인할 점: PER {per}배(PBR {pbr}배) 밸류에이션 부담 및 최근 뉴스({news_summary[:35]}...) 모멘텀 지속 여부 확인"
        )

# 4. 시가총액 포맷팅 함수
def format_marcap(uk):
    if uk >= 10000:
        return f"{uk / 10000:.1f}조원"
    return f"{uk:,}억원"

# 5. 결과 테이블 출력 함수 (모든 항목 헤더 및 데이터 셀 완벽 가운데 정렬)
def render_master_table(title_text, subtitle, df_sub, sort_col, high_col_name, status_tag=False):
    st.subheader(f"{title_text} ({len(df_sub)}개)")
    st.caption(subtitle)

    if df_sub.empty:
        st.info("현재 시장 기준 해당 조건을 모두 충족한 종목이 없습니다.")
        return

    df_top = df_sub.sort_values(by=sort_col, ascending=False).head(top_n).reset_index(drop=True)

    table_rows = []
    with st.spinner("🤖 실시간 뉴스·수급 데이터 수집 및 AI 정밀 분석 중..."):
        for idx, row in df_top.iterrows():
            comment_html = generate_deep_comment(
                title_text,
                row['종목코드'], row['종목명'], row['업종'],
                row['시가총액_억'], row['종가'],
                row['6개월최고가대비'], row['52주최고가대비'],
                row['거래대금_억'], row['거래량비율'],
                row['이익성장률'], row['영업이익률'], row['ROE'],
                row['부채비율'], row['PER'], row['PBR'], row['PEG']
            )
            diff_val = row[high_col_name]
            diff_str = f"+{diff_val}%" if diff_val > 0 else f"{diff_val}%"
            
            name_display = f"{row['종목명']}<br><span style='font-size:12px; color:#888;'>({row['업종']})</span>"
            if status_tag and '통과상태' in row:
                name_display = f"<span style='font-size:12px; color:#ff4b4b;'>{row['통과상태']}</span><br>{name_display}"

            table_rows.append({
                "순위": idx + 1,
                "종목명 (업종)": name_display,
                "시가총액": format_marcap(row['시가총액_억']),
                "종가": f"{row['종가']:,}원",
                "이전 최고가 대비": diff_str,
                "거래대금": f"{row['거래대금_억']:,}억원",
                "핵심 포인트 및 유의사항": comment_html
            })

    # Streamlit 기본 CSS 덮어쓰기 방지용 강력한 테이블 스타일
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
        '<th style="width:170px;">종목명 (업종)</th>',
        '<th style="width:100px;">시가총액</th>',
        '<th style="width:100px;">종가</th>',
        '<th style="width:115px;">이전 최고가 대비</th>',
        '<th style="width:100px;">거래대금</th>',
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

# 메인 실행 로직
if scan_btn or "scanned_df" not in st.session_state:
    with st.status("코스피·코스닥 전 종목 데이터 수집 및 투자 대가 기준 분석 중...", expanded=True) as status:
        st.write("1️⃣ 전 종목 시세 및 거래대금 로드 중...")
        df_all = pd.concat([fdr.StockListing('KOSPI'), fdr.StockListing('KOSDAQ')], ignore_index=True)
        df_all['Marcap'] = pd.to_numeric(df_all['Marcap'], errors='coerce')
        df_all['Amount'] = pd.to_numeric(df_all['Amount'], errors='coerce')

        df_pool = df_all[
            (df_all['Marcap'] >= min_cap * 100_000_000) &
            (df_all['Amount'] >= min_amount * 100_000_000)
        ]
        st.write(f"2️⃣ 유동성 통과 {len(df_pool)}개 종목 차트·재무·업종 동시 수집 중 (약 30~40초 소요)...")

        one_year_ago = (datetime.now() - timedelta(days=370)).strftime("%Y-%m-%d")
        records = df_pool.to_dict('records')

        profiles = []
        with ThreadPoolExecutor(max_workers=12) as executor:
            futures = [executor.submit(fetch_stock_profile, r, one_year_ago) for r in records]
            for f in futures:
                res = f.result()
                if res:
                    profiles.append(res)

        st.session_state["scanned_df"] = pd.DataFrame(profiles)
        st.session_state["scan_time"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        status.update(label="✅ Charles_투자대가 스크리닝 완료!", state="complete", expanded=False)

df_master = st.session_state.get("scanned_df", pd.DataFrame())

if not df_master.empty:
    st.markdown(f"**기준 일시:** {st.session_state.get('scan_time')} | **분석 대상(유동성 통과):** {len(df_master)}개 종목")

    tab_all, tab_oneil, tab_lynch, tab_buffett, tab_livermore, tab_weinstein = st.tabs([
        "🏆 4단계 통합 (오닐→린치→미너비니→리버모어)",
        "🚀 윌리엄 오닐",
        "💎 피터 린치",
        "🏰 워렌 버핏",
        "⚡ 제시 리버모어",
        "📊 스탠 와인스타인 (차티스트)"
    ])

    with tab_all:
        cond_stage123 = (
            (df_master['이익성장률'] >= 25.0) &
            (df_master['PEG'] > 0) & (df_master['PEG'] <= 1.2) &
            (df_master['미너비니통과'] == True)
        )
        cond_stage4 = (df_master['6개월최고가대비'] >= -3.0) & (df_master['거래량비율'] >= 150)

        df_4pass = df_master[cond_stage123 & cond_stage4].copy()
        df_4pass['통과상태'] = "★[4단계올패스]"

        df_3pass = df_master[cond_stage123 & (~cond_stage4)].copy()
        df_3pass['통과상태'] = "⏳[돌파대기]"

        render_master_table(
            "🏆 4단계 올패스 (즉시 매수 타점 포착)",
            "1.오닐(이익성장 +25%↑) → 2.린치(PEG ≤ 1.2) → 3.미너비니(2단계 상승추세) → 4.리버모어(6개월 피벗 돌파 & 거래량 150%↑) 모두 통과",
            df_4pass, "거래대금_억", "6개월최고가대비", status_tag=True
        )

        st.markdown("---")
        render_master_table(
            "⏳ 1~3단계 통과 · 리버모어 돌파 대기 관심주",
            "오닐·린치·미너비니 기준은 이미 완벽히 충족했으며, 6개월 최고가(피벗) 돌파 및 거래량 폭발만 앞둔 후보군",
            df_3pass, "거래대금_억", "6개월최고가대비", status_tag=True
        )

    with tab_oneil:
        df_oneil = df_master[
            (df_master['이익성장률'] >= 25.0) &
            (df_master['정배열'] == True) &
            (df_master['52주최고가대비'] >= -15.0) &
            (df_master['거래량비율'] >= 120)
        ]
        render_master_table(
            "🚀 윌리엄 오닐 기준 포착 종목",
            "CAN SLIM 기준: 영업이익 +25% 이상 고성장 + 52주 신고가 근접(-15% 이내) + 거래량 120% 이상 유입",
            df_oneil, "거래대금_억", "52주최고가대비"
        )

    with tab_lynch:
        df_lynch = df_master[
            (df_master['PEG'] > 0) &
            (df_master['PEG'] <= 1.0) &
            (df_master['이익성장률'] >= 15.0) &
            (df_master['부채비율'] < 100.0)
        ]
        render_master_table(
            "💎 피터 린치 기준 포착 종목",
            "GARP(합리적 가격의 성장주) 기준: PEG 1.0 이하 + 이익성장 +15% 이상 + 부채비율 100% 미만",
            df_lynch, "거래대금_억", "6개월최고가대비"
        )

    with tab_buffett:
        df_buffett = df_master[
            (df_master['ROE'] >= 12.0) &
            (df_master['영업이익률'] >= 10.0) &
            (df_master['부채비율'] < 80.0) &
            (df_master['PBR'] <= 2.5)
        ]
        render_master_table(
            "🏰 워렌 버핏 기준 포착 종목",
            "경제적 해자 기준: ROE 12% 이상 + 영업이익률 10% 이상 + 부채비율 80% 미만 + PBR 2.5 이하",
            df_buffett, "시가총액_억", "52주최고가대비"
        )

    with tab_livermore:
        df_livermore = df_master[
            (df_master['6개월최고가대비'] >= -2.0) &
            (df_master['거래량비율'] >= 150) &
            (df_master['정배열'] == True)
        ]
        render_master_table(
            "⚡ 제시 리버모어 기준 포착 종목",
            "피벗 포인트 돌파 기준: 6개월 최고가 돌파(-2% 이상) + 20일 평균 대비 거래량 150% 이상 폭발",
            df_livermore, "거래대금_억", "6개월최고가대비"
        )

    with tab_weinstein:
        df_weinstein = df_master[df_master['와인스타인통과'] == True]
        render_master_table(
            "📊 스탠 와인스타인 기준 포착 종목 (Stage 2 상승 초입 돌파)",
            "차트 스테이지 분석: 장기 횡보(1단계)를 끝내고 우상향 전환한 30주(150일) 이동평균선을 거래량 150% 이상 동반 돌파하는 2단계 상승 초입 종목",
            df_weinstein, "거래대금_억", "6개월최고가대비"
        )
