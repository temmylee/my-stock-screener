import streamlit as st
import pandas as pd
import requests
from datetime import datetime, timedelta
import FinanceDataReader as fdr
from google import genai
from concurrent.futures import ThreadPoolExecutor

# 페이지 기본 설정 (후배 화면처럼 와이드 레이아웃)
st.set_page_config(page_title="대가 스크리닝 시스템", page_icon="📈", layout="wide")

# API 키 불러오기 (Streamlit Secrets에서 안전하게 로드)
try:
    GEMINI_API_KEY = st.secrets["GEMINI_API_KEY"]
    client = genai.Client(api_key=GEMINI_API_KEY)
except Exception:
    st.error("⚠️ Streamlit Secrets에 GEMINI_API_KEY가 설정되지 않았습니다.")
    st.stop()

st.title("📈 4대 투자 대가 통합 스크리닝")
st.caption("윌리엄 오닐(성장성) → 피터 린치(PEG) → 마크 미너비니(추세) → 제시 리버모어(돌파 타점)")

# 사이드바: 필터 조건 실시간 조절 기능
with st.sidebar:
    st.header("⚙️ 스크리닝 기준 설정")
    min_cap = st.number_input("최소 시가총액 (억원)", value=1000, step=500)
    min_amount = st.number_input("최소 거래대금 (억원)", value=30, step=10)
    min_vol_ratio = st.slider("리버모어 거래량 비율 (20일 평균 대비 %)", 100, 300, 150, 10)
    pivot_range = st.slider("6개월 피벗(최고가) 대비 허용 이격 (%)", -10.0, 5.0, -3.0, 0.5)
    run_btn = st.button("🚀 전 종목 실시간 스캔 시작", type="primary", use_container_width=True)

# 개별 종목 차트 분석 함수 (병렬 고속 처리용)
def analyze_chart(row_dict, one_year_ago, pivot_range, min_vol_ratio):
    ticker = str(row_dict['Code']).zfill(6)
    name = row_dict['Name']
    try:
        ohlcv = fdr.DataReader(ticker, one_year_ago)
        if len(ohlcv) < 200:
            return None

        close = ohlcv['Close']
        high = ohlcv['High']
        low = ohlcv['Low']
        volume = ohlcv['Volume']

        curr_price = close.iloc[-1]
        ma150 = close.rolling(150).mean().iloc[-1]
        ma200 = close.rolling(200).mean().iloc[-1]
        ma200_1m_ago = close.rolling(200).mean().iloc[-21]

        high_52w = high.max()
        low_52w = low.min()

        # 마크 미너비니 2단계 상승추세 검증
        cond_minervini = (
            (curr_price > ma150) and (curr_price > ma200) and
            (ma150 > ma200) and (ma200 > ma200_1m_ago) and
            (curr_price >= low_52w * 1.30) and (curr_price >= high_52w * 0.75)
        )
        if not cond_minervini:
            return None

        # 제시 리버모어 6개월 피벗 돌파 및 거래량 급증
        high_6m = high.iloc[-121:-1].max()
        diff_pivot = ((curr_price - high_6m) / high_6m) * 100
        avg_vol_20 = volume.iloc[-21:-1].mean()
        vol_ratio = (volume.iloc[-1] / avg_vol_20) * 100 if avg_vol_20 > 0 else 0

        if (diff_pivot >= pivot_range) and (vol_ratio >= min_vol_ratio):
            return {
                '종목코드': ticker,
                '종목명': name,
                '업종': row_dict.get('Dept', '-'),
                '현재가': int(curr_price),
                '시가총액(억)': int(row_dict['Marcap'] // 100_000_000),
                '거래대금(억)': int(row_dict['Amount'] // 100_000_000),
                '이전최고가대비(%)': round(diff_pivot, 1),
                '거래량비율(%)': int(vol_ratio)
            }
    except Exception:
        return None
    return None

# 재무(오닐·린치) 조회 함수
def check_fundamentals(item):
    ticker = item['종목코드']
    headers = {'User-Agent': 'Mozilla/5.0'}
    growth_rate, per, peg = 0.0, 0.0, 99.0
    try:
        url = f"https://m.stock.naver.com/api/stock/{ticker}/finance/annual"
        res = requests.get(url, headers=headers, timeout=5).json()
        rows = res['financeInfo']['rowList']
        
        op_row = next((r for r in rows if '영업이익' in r['title']), None)
        per_row = next((r for r in rows if r['title'] == 'PER'), None)
        
        if op_row and 'columns' in op_row:
            vals = [float(str(v.get('value', '')).replace(',', '')) for v in op_row['columns'].values() 
                    if str(v.get('value', '')).replace(',', '').replace('-', '').replace('.', '').isdigit()]
            if len(vals) >= 2 and vals[-2] > 0:
                growth_rate = ((vals[-1] - vals[-2]) / vals[-2]) * 100
                
        if per_row and 'columns' in per_row:
            p_vals = [float(str(v.get('value', '')).replace(',', '')) for v in per_row['columns'].values() 
                      if str(v.get('value', '')).replace(',', '').replace('.', '').isdigit() and float(str(v.get('value', '')).replace(',', '')) > 0]
            if p_vals:
                per = p_vals[-1]
                
        if per > 0 and growth_rate > 0:
            peg = per / growth_rate
    except Exception:
        pass

    item['영업이익성장률(%)'] = round(growth_rate, 1)
    item['PER'] = round(per, 1)
    item['PEG'] = round(peg, 2) if peg != 99.0 else None
    item['4단계올패스'] = (growth_rate >= 25.0) and (peg <= 1.2)
    return item

# Gemini AI 코멘트 생성 함수
def get_ai_comment(row):
    prompt = f"""
    한국 주식 스크리닝 통과 종목입니다.
    - 종목: {row['종목명']} ({row['종목코드']}) | 시총: {row['시가총액(억)']:,}억 | 현재가: {row['현재가']:,}원
    - 6개월 피벗(최고가) 대비: {row['이전최고가대비(%)']}% | 거래대금: {row['거래대금(억)']:,}억 (거래량 {row['거래량비율(%)']}%)
    - 영업이익 성장률: {row['영업이익성장률(%)']}% | PER: {row['PER']}배 | PEG: {row['PEG']}

    아래 형식으로 정확히 2줄만 작성하세요.
    1줄째: 제시 리버모어 관점의 피벗 돌파 강도와 수급 유입 평가 (1문장)
    2줄째: 확인할 점: 오닐(이익성장)·린치(밸류) 관점의 부족한 점 또는 업종·수급 리스크 지적 (1문장)
    """
    try:
        res = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        return res.text.strip()
    except Exception as e:
        return f"AI 분석 대기 중 ({e})"

# 스캔 실행
if run_btn:
    with st.status("전 종목 데이터 수집 및 4단계 필터링 진행 중...", expanded=True) as status:
        st.write("1️⃣ 코스피/코스닥 전 종목 시세 로드 중...")
        df_all = pd.concat([fdr.StockListing('KOSPI'), fdr.StockListing('KOSDAQ')], ignore_index=True)
        df_all['Marcap'] = pd.to_numeric(df_all['Marcap'], errors='coerce')
        df_all['Amount'] = pd.to_numeric(df_all['Amount'], errors='coerce')
        
        df_filtered = df_all[
            (df_all['Marcap'] >= min_cap * 100_000_000) & 
            (df_all['Amount'] >= min_amount * 100_000_000)
        ]
        st.write(f"2️⃣ 유동성 기준 통과 {len(df_filtered)}개 종목 차트 병렬 분석 중 (약 30초 소요)...")

        one_year_ago = (datetime.now() - timedelta(days=370)).strftime("%Y-%m-%d")
        records = df_filtered.to_dict('records')
        
        chart_passed = []
        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(analyze_chart, r, one_year_ago, pivot_range, min_vol_ratio) for r in records]
            for f in futures:
                res = f.result()
                if res:
                    chart_passed.append(res)

        st.write(f"3️⃣ 차트 돌파 {len(chart_passed)}개 종목 재무(오닐·린치) 및 AI 브리핑 생성 중...")
        final_list = [check_fundamentals(item) for item in chart_passed]
        status.update(label="✅ 스크리닝 완료!", state="complete", expanded=False)

    if not final_list:
        st.warning("현재 조건에 부합하는 종목이 없습니다. 왼쪽 사이드바에서 거래량 비율이나 피벗 허용 범위를 완화해 보세요.")
    else:
        df_res = pd.DataFrame(final_list).sort_values(by=['4단계올패스', '거래대금(억)'], ascending=[False, False])
        
        st.subheader(f"📊 포착 종목 총 {len(df_res)}개 (기준일: {datetime.now().strftime('%Y-%m-%d')})")
        
        for idx, row in df_res.iterrows():
            badge = "🏆 [4단계 올패스]" if row['4단계올패스'] else "⚡ [차트 돌파 관심주]"
            with st.container(border=True):
                col1, col2, col3, col4, col5 = st.columns([2.2, 1.2, 1.2, 1.2, 1.2])
                col1.markdown(f"### {idx+1}. {row['종목명']} `{row['종목코드']}`\n{badge}")
                col2.metric("시가총액", f"{row['시가총액(억)']:,}억원")
                col3.metric("현재가", f"{row['현재가']:,}원", f"피벗 {row['이전최고가대비(%)']}%")
                col4.metric("거래대금", f"{row['거래대금(억)']:,}억원", f"거래량 {row['거래량비율(%)']}%")
                col5.metric("이익성장 / PEG", f"{row['영업이익성장률(%)']}%", f"PEG {row['PEG'] if row['PEG'] else 'N/A'}")
                
                ai_text = get_ai_comment(row)
                st.info(f"✨ **Gemini AI 분석**\n\n{ai_text}")
else:
    st.info("👈 왼쪽 사이드바에서 조건을 확인한 뒤 **[전 종목 실시간 스캔 시작]** 버튼을 눌러주세요.")
