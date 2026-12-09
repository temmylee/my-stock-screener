import streamlit as st
import pandas as pd
import requests
from datetime import datetime, timedelta
import FinanceDataReader as fdr
from google import genai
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
st.caption("통합 파이프라인(오닐→린치→미너비니→리버모어) 및 5대 투자 대가(오닐 · 린치 · 버핏 · 리버모어 · 와인스타인) 개별 종목 추출")

# 사이드바 기본 유동성 필터
with st.sidebar:
    st.header("⚙️ 기본 시장 필터")
    min_cap = st.number_input("최소 시가총액 (억원)", value=1500, step=500, help="초소형 잡주 제외 기준")
    min_amount = st.number_input("최소 거래대금 (억원)", value=30, step=10, help="유동성 확보 기준")
    top_n = st.slider("탭별 추출 종목 수", 3, 15, 7)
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

# 1. 개별 종목 차트 + 재무 데이터 수집 함수
def fetch_stock_profile(row_dict, one_year_ago):
    ticker = str(row_dict['Code']).zfill(6)
    name = row_dict['Name']
    sector = row_dict.get('Dept') or row_dict.get('Sector') or '기타'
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
        ma150 = close.rolling(150).mean().iloc[-1]          # 스탠 와인스타인 30주선(약 150일선)
        ma150_1m_ago = close.rolling(150).mean().iloc[-21]  # 1개월 전 150일선
        ma200 = close.rolling(200).mean().iloc[-1]
        ma200_1m_ago = close.rolling(200).mean().iloc[-21]

        is_uptrend = (curr_price > ma50) and (ma50 >= ma150)

        # 마크 미너비니 2단계 상승추세 검증
        pass_minervini = (
            (curr_price > ma150) and (curr_price > ma200) and
            (ma150 > ma200) and (ma200 > ma200_1m_ago) and
            (curr_price >= low_52w * 1.30) and (curr_price >= high_52w * 0.75)
        )

        # 스탠 와인스타인 2단계 진입(Stage 2 Breakout) 검증
        # 1) 현재가가 30주선(150일선) 위에서 0% ~ +12% 이내 안착/돌파 중 (초기 돌파 구간)
        # 2) 30주선(150일선)이 1개월 전보다 상승 전환 중
        # 3) 전일 대비 주가 상승 및 거래량 150% 이상 동반
        diff_ma150 = ((curr_price - ma150) / ma150) * 100
        pass_weinstein = (
            (0.0 <= diff_ma150 <= 12.0) and
            (ma150 > ma150_1m_ago) and
            (curr_price > prev_price) and
            (vol_ratio >= 150)
        )

        # 네이버 금융 재무제표 수집
        headers = {'User-Agent': 'Mozilla/5.0'}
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

# 2. Gemini AI 코멘트 생성 함수
def generate_master_comment(mode_name, row):
    prompt = f"""
    당신은 한국 주식시장 애널리스트입니다. '{mode_name}' 관점에서 아래 종목을 평가해 표의 '핵심 포인트 및 유의사항' 칸에 들어갈 한 줄 요약을 작성하세요.
    - 종목: {row['종목명']} ({row['종목코드']}, 업종: {row['업종']})
    - 시가총액: {row['시가총액_억']:,}억 / 종가: {row['종가']:,}원 / 거래대금: {row['거래대금_억']:,}억
    - 6개월 최고가 대비: {row['6개월최고가대비']}% / 30주(150일)선 이격: +{row['150일선이격']}% / 거래량(20일 평균 대비): {row['거래량비율']}%
    - 영업이익 성장률: {row['이익성장률']}% / 영업이익률: {row['영업이익률']}% / ROE: {row['ROE']}% / 부채비율: {row['부채비율']}% / PER: {row['PER']} / PEG: {row['PEG']}

    [작성 규칙]
    반드시 '핵심 강점 / 리스크 유의사항' 형태로 공백 포함 65자 이내의 한국어 한 줄로만 출력하세요.
    """
    try:
        res = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        return res.text.strip().replace('\n', ' ')
    except Exception:
        return f"이익성장 {row['이익성장률']}%, 거래량 {row['거래량비율']}% / 업종 수급 및 실적 지속성 점검 필요"

# 3. 시가총액 포맷팅 함수
def format_marcap(uk):
    if uk >= 10000:
        return f"{uk / 10000:.1f}조원"
    return f"{uk:,}억원"

# 4. 결과 테이블 출력 함수 (순위 셀 중앙 정렬 적용)
def render_master_table(title_text, subtitle, df_sub, sort_col, high_col_name, status_tag=False):
    st.subheader(f"{title_text} ({len(df_sub)}개)")
    st.caption(subtitle)

    if df_sub.empty:
        st.info("현재 시장 기준 해당 조건을 모두 충족한 종목이 없습니다.")
        return

    df_top = df_sub.sort_values(by=sort_col, ascending=False).head(top_n).reset_index(drop=True)

    table_rows = []
    with st.spinner("🤖 AI 분석 코멘트 생성 중..."):
        for idx, row in df_top.iterrows():
            comment = generate_master_comment(title_text, row)
            diff_val = row[high_col_name]
            diff_str = f"+{diff_val}%" if diff_val > 0 else f"{diff_val}%"
            
            name_display = f"{row['종목명']} ({row['업종']})"
            if status_tag and '통과상태' in row:
                name_display = f"{row['통과상태']} {name_display}"

            table_rows.append({
                "순위": idx + 1,
                "종목명 (업종)": name_display,
                "시가총액": format_marcap(row['시가총액_억']),
                "종가": f"{row['종가']:,}원",
                "이전 최고가 대비": diff_str,
                "거래대금": f"{row['거래대금_억']:,}억원",
                "핵심 포인트 및 유의사항": comment
            })

    result_table = pd.DataFrame(table_rows)

    # HTML 테이블로 변환하여 '순위' 열을 완벽하게 중앙 정렬(text-align: center) 처리
    html_table = """
    <style>
        .charles-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 14px;
            margin-top: 8px;
            margin-bottom: 16px;
        }
        .charles-table th {
            background-color: rgba(128, 128, 128, 0.15);
            padding: 10px 8px;
            border-bottom: 2px solid rgba(128, 128, 128, 0.3);
            font-weight: 700;
            text-align: left;
            white-space: nowrap;
        }
        .charles-table th.center-col, .charles-table td.center-col {
            text-align: center !important;
        }
        .charles-table td {
            padding: 10px 8px;
            border-bottom: 1px solid rgba(128, 128, 128, 0.2);
            vertical-align: middle;
        }
        .charles-table tr:hover {
            background-color: rgba(128, 128, 128, 0.08);
        }
    </style>
    <table class="charles-table">
        <thead>
            <tr>
                <th class="center-col" style="width: 55px;">순위</th>
                <th style="width: 200px;">종목명 (업종)</th>
                <th style="width: 105px;">시가총액</th>
                <th style="width: 105px;">종가</th>
                <th style="width: 115px;">이전 최고가 대비</th>
                <th style="width: 105px;">거래대금</th>
                <th>핵심 포인트 및 유의사항</th>
            </tr>
        </thead>
        <tbody>
    """

    for r in table_rows:
        html_table += f"""
            <tr>
                <td class="center-col"><b>{r['순위']}</b></td>
                <td><b>{r['종목명 (업종)']}</b></td>
                <td>{r['시가총액']}</td>
                <td>{r['종가']}</td>
                <td>{r['이전 최고가 대비']}</td>
                <td>{r['거래대금']}</td>
                <td>{r['핵심 포인트 및 유의사항']}</td>
            </tr>
        """

    html_table += "</tbody></table>"
    st.markdown(html_table, unsafe_allow_html=True)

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
        st.write(f"2️⃣ 유동성 통과 {len(df_pool)}개 종목 차트·재무 동시 수집 중 (약 30~40초 소요)...")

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

    # 6개 탭 구성: [4단계 통합] + [5대 투자 대가 개별]
    tab_all, tab_oneil, tab_lynch, tab_buffett, tab_livermore, tab_weinstein = st.tabs([
        "🏆 4단계 통합 (오닐→린치→미너비니→리버모어)",
        "🚀 윌리엄 오닐",
        "💎 피터 린치",
        "🏰 워렌 버핏",
        "⚡ 제시 리버모어",
        "📊 스탠 와인스타인 (차티스트)"
    ])

    # [탭 1] 4단계 통합 스크리닝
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

    # [탭 2] 윌리엄 오닐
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

    # [탭 3] 피터 린치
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

    # [탭 4] 워렌 버핏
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

    # [탭 5] 제시 리버모어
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

    # [탭 6] 스탠 와인스타인 (전설적인 차티스트)
    with tab_weinstein:
        df_weinstein = df_master[df_master['와인스타인통과'] == True]
        render_master_table(
            "📊 스탠 와인스타인 기준 포착 종목 (Stage 2 상승 초입 돌파)",
            "차트 스테이지 분석: 장기 횡보(1단계)를 끝내고 우상향 전환한 30주(150일) 이동평균선을 거래량 150% 이상 동반 돌파하는 2단계 상승 초입 종목",
            df_weinstein, "거래대금_억", "6개월최고가대비"
        )
