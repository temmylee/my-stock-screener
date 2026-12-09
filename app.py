import streamlit as st
import pandas as pd
import requests
from datetime import datetime, timedelta
import FinanceDataReader as fdr
from google import genai
from concurrent.futures import ThreadPoolExecutor

# 페이지 기본 설정
st.set_page_config(page_title="4대 투자 대가 통합 스크리닝", page_icon="📈", layout="wide")

# API 키 로드
try:
    GEMINI_API_KEY = st.secrets["GEMINI_API_KEY"]
    client = genai.Client(api_key=GEMINI_API_KEY)
except Exception:
    st.error("⚠️ Streamlit Secrets에 GEMINI_API_KEY가 설정되지 않았습니다.")
    st.stop()

st.title("📈 4대 투자 대가 통합 스크리닝")
st.caption("윌리엄 오닐 · 피터 린치 · 워렌 버핏 · 제시 리버모어의 실제 투자 기준으로 한국 시장을 스캔합니다.")

# 사이드바 기본 유동성 필터
with st.sidebar:
    st.header("⚙️ 기본 시장 필터")
    min_cap = st.number_input("최소 시가총액 (억원)", value=1500, step=500, help="초소형 잡주 제외 기준")
    min_amount = st.number_input("최소 거래대금 (억원)", value=30, step=10, help="유동성 확보 기준")
    top_n = st.slider("대가별 추출 종목 수", 3, 10, 5)
    scan_btn = st.button("🚀 4대 대가 전 종목 스캔 실행", type="primary", use_container_width=True)
    st.markdown("---")
    st.markdown("""
    **📌 대가별 핵심 스크리닝 기준**
    * **윌리엄 오닐:** 영업이익 성장률 +25%↑, 52주 신고가 근접(-15% 이내), 거래량 급증
    * **피터 린치:** 저PEG(PEG ≤ 1.0), 이익 성장률 +15%↑, 부채비율 100%↓
    * **워렌 버핏:** 고ROE(12%↑), 영업이익률 10%↑, 부채비율 80%↓, PBR ≤ 2.5
    * **제시 리버모어:** 6개월 최고가(피벗) 돌파(-2%↑), 20일 평균 대비 거래량 150%↑
    """)

# 1. 개별 종목의 차트 + 재무 데이터를 한 번에 수집하는 함수
def fetch_stock_profile(row_dict, one_year_ago):
    ticker = str(row_dict['Code']).zfill(6)
    name = row_dict['Name']
    sector = row_dict.get('Dept') or row_dict.get('Sector') or '기타'
    marcap_uk = int(row_dict['Marcap'] // 100_000_000)
    amount_uk = int(row_dict['Amount'] // 100_000_000)

    try:
        # 일봉 차트 수집 (약 1년)
        ohlcv = fdr.DataReader(ticker, one_year_ago)
        if len(ohlcv) < 130:
            return None

        close = ohlcv['Close']
        high = ohlcv['High']
        volume = ohlcv['Volume']

        curr_price = int(close.iloc[-1])
        high_6m = high.iloc[-121:-1].max()  # 오늘 제외 최근 6개월 최고가
        high_52w = high.iloc[:-1].max()     # 오늘 제외 52주 최고가

        diff_6m = ((curr_price - high_6m) / high_6m) * 100
        diff_52w = ((curr_price - high_52w) / high_52w) * 100

        avg_vol_20 = volume.iloc[-21:-1].mean()
        vol_ratio = (volume.iloc[-1] / avg_vol_20) * 100 if avg_vol_20 > 0 else 0

        # 정배열 여부 (현재가 > 50일선 > 150일선)
        ma50 = close.rolling(50).mean().iloc[-1]
        ma150 = close.rolling(150).mean().iloc[-1] if len(close) >= 150 else ma50
        is_uptrend = (curr_price > ma50) and (ma50 >= ma150)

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
            '거래대금_억': amount_uk,
            '거래량비율': int(vol_ratio),
            '정배열': is_uptrend,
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

# 2. Gemini AI를 통해 각 대가 관점의 '핵심 포인트 및 유의사항' 한 줄 생성
def generate_master_comment(master_name, row):
    prompt = f"""
    당신은 한국 주식시장 애널리스트입니다. 투자 대가 '{master_name}'의 관점에서 아래 종목을 평가해 표의 '핵심 포인트 및 유의사항' 칸에 들어갈 텍스트를 작성하세요.
    - 종목: {row['종목명']} ({row['종목코드']}, 업종: {row['업종']})
    - 시가총액: {row['시가총액_억']:,}억 / 종가: {row['종가']:,}원 / 거래대금: {row['거래대금_억']:,}억
    - 6개월 최고가 대비: {row['6개월최고가대비']}% / 거래량(20일 평균 대비): {row['거래량비율']}%
    - 영업이익 성장률: {row['이익성장률']}% / 영업이익률: {row['영업이익률']}% / ROE: {row['ROE']}% / 부채비율: {row['부채비율']}% / PER: {row['PER']} / PEG: {row['PEG']}

    [작성 규칙]
    반드시 '핵심 강점 / 리스크 유의사항' 형태로 공백 포함 65자 이내의 한국어 한 줄로만 출력하세요. (예: 거래대금 동반 최고가 돌파 / 자회사 합산 실적 제외 본업 이익 확인 필요)
    """
    try:
        res = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        return res.text.strip().replace('\n', ' ')
    except Exception:
        return f"성장률 {row['이익성장률']}%, 거래량 {row['거래량비율']}% / 업종 수급 및 실적 지속성 점검 필요"

# 3. 시가총액 포맷팅 함수
def format_marcap(uk):
    if uk >= 10000:
        return f"{uk / 10000:.1f}조원"
    return f"{uk:,}억원"

# 4. 대가별 결과 테이블 생성 및 출력 함수
def render_master_table(master_name, subtitle, df_sub, sort_col, high_col_name):
    st.subheader(f"🏆 {master_name} 기준 포착 종목 ({len(df_sub)}개)")
    st.caption(subtitle)

    if df_sub.empty:
        st.warning(f"오늘 시장 데이터 기준으로 {master_name}의 엄격한 조건을 통과한 종목이 없습니다.")
        return

    df_top = df_sub.sort_values(by=sort_col, ascending=False).head(top_n).reset_index(drop=True)

    table_rows = []
    with st.spinner(f"🤖 {master_name} 관점 AI 코멘트 생성 중..."):
        for idx, row in df_top.iterrows():
            comment = generate_master_comment(master_name, row)
            diff_val = row[high_col_name]
            diff_str = f"+{diff_val}%" if diff_val > 0 else f"{diff_val}%"

            table_rows.append({
                "순위": idx + 1,
                "종목명 (업종)": f"{row['종목명']} ({row['업종']})",
                "시가총액": format_marcap(row['시가총액_억']),
                "종가": f"{row['종가']:,}원",
                "이전 최고가 대비": diff_str,
                "거래대금": f"{row['거래대금_억']:,}억원",
                "핵심 포인트 및 유의사항": comment
            })

    result_table = pd.DataFrame(table_rows)
    st.dataframe(
        result_table,
        use_container_width=True,
        hide_index=True,
        column_config={
            "순위": st.column_config.NumberColumn(width="small"),
            "종목명 (업종)": st.column_config.TextColumn(width="medium"),
            "시가총액": st.column_config.TextColumn(width="small"),
            "종가": st.column_config.TextColumn(width="small"),
            "이전 최고가 대비": st.column_config.TextColumn(width="small"),
            "거래대금": st.column_config.TextColumn(width="small"),
            "핵심 포인트 및 유의사항": st.column_config.TextColumn(width="large"),
        }
    )

# 메인 실행 로직
if scan_btn or "scanned_df" not in st.session_state:
    with st.status("코스피·코스닥 전 종목 데이터 수집 및 4대 대가 기준 분석 중...", expanded=True) as status:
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
        status.update(label="✅ 4대 투자 대가 스크리닝 완료!", state="complete", expanded=False)

df_master = st.session_state.get("scanned_df", pd.DataFrame())

if not df_master.empty:
    st.markdown(f"**기준 일시:** {st.session_state.get('scan_time')} | **분석 대상(유동성 통과):** {len(df_master)}개 종목")

    # 4명의 대가 선택 탭
    tab_oneil, tab_lynch, tab_buffett, tab_livermore = st.tabs([
        "🚀 윌리엄 오닐 (성장주 돌파)",
        "💎 피터 린치 (저평가 성장)",
        "🏰 워렌 버핏 (우량 가치주)",
        "⚡ 제시 리버모어 (피벗 추세돌파)"
    ])

    with tab_oneil:
        # 오닐: 영업이익 성장 +25% 이상, 정배열, 52주 최고가 대비 -15% 이내, 거래량 120% 이상
        df_oneil = df_master[
            (df_master['이익성장률'] >= 25.0) &
            (df_master['정배열'] == True) &
            (df_master['52주최고가대비'] >= -15.0) &
            (df_master['거래량비율'] >= 120)
        ]
        render_master_table(
            "윌리엄 오닐",
            "CAN SLIM 기준: 영업이익 +25% 이상 고성장 + 52주 신고가 근접 + 기관 수급(거래량) 유입 종목",
            df_oneil, "거래대금_억", "52주최고가대비"
        )

    with tab_lynch:
        # 피터 린치: PEG 1.0 이하, 이익성장률 +15% 이상, 부채비율 100% 미만
        df_lynch = df_master[
            (df_master['PEG'] > 0) &
            (df_master['PEG'] <= 1.0) &
            (df_master['이익성장률'] >= 15.0) &
            (df_master['부채비율'] < 100.0)
        ]
        render_master_table(
            "피터 린치",
            "GARP(합리적 가격의 성장주) 기준: PEG 1.0 이하 + 부채비율 100% 미만 재무 건전 성장주",
            df_lynch, "거래대금_억", "6개월최고가대비"
        )

    with tab_buffett:
        # 워렌 버핏: ROE 12% 이상, 영업이익률 10% 이상, 부채비율 80% 미만, PBR 2.5 이하
        df_buffett = df_master[
            (df_master['ROE'] >= 12.0) &
            (df_master['영업이익률'] >= 10.0) &
            (df_master['부채비율'] < 80.0) &
            (df_master['PBR'] <= 2.5)
        ]
        render_master_table(
            "워렌 버핏",
            "경제적 해자 기준: ROE 12% 이상 + 높은 영업이익률(10%↑) + 낮은 부채비율 + 합리적 PBR",
            df_buffett, "시가총액_억", "52주최고가대비"
        )

    with tab_livermore:
        # 제시 리버모어: 6개월 최고가(피벗) 돌파 또는 -2% 이내 근접 + 거래량 20일 평균 대비 150% 이상
        df_livermore = df_master[
            (df_master['6개월최고가대비'] >= -2.0) &
            (df_master['거래량비율'] >= 150) &
            (df_master['정배열'] == True)
        ]
        render_master_table(
            "제시 리버모어",
            "피벗 포인트 돌파 기준: 6개월 최고가 돌파 + 20일 평균 대비 거래량 150% 이상 폭발 종목",
            df_livermore, "거래대금_억", "6개월최고가대비"
        )
