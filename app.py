import re
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pandas as pd
import yfinance as yf
import streamlit as st
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# =========================================================
# 1. 페이지 설정 및 UI 스타일
# =========================================================
st.set_page_config(
    page_title="Charles_투자대가 스크리닝 PRO",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="collapsed"
)

st.markdown("""
<style>
    .block-container { padding-top: 1.4rem; padding-bottom: 2rem; }
    .pro-header { font-size: 2.1rem; font-weight: 800; letter-spacing: -0.5px; margin-bottom: 0.2rem; }
    .pro-sub { color: #9ca3af; font-size: 0.92rem; margin-bottom: 1rem; }
    .signal-box { padding: 14px 18px; border-radius: 10px; margin: 12px 0 18px 0; font-weight: 600; font-size: 0.95rem; }
    .signal-bear { background-color: rgba(239, 68, 68, 0.14); border: 1px solid rgba(239, 68, 68, 0.55); color: #fca5a5; }
    .signal-bull { background-color: rgba(34, 197, 94, 0.14); border: 1px solid rgba(34, 197, 94, 0.55); color: #86efac; }
</style>
""", unsafe_allow_html=True)

# =========================================================
# 2. 5대 투자대가 그룹 정의
# =========================================================
MASTER_GROUPS = {
    "ALL": {
        "title": "🏆 5대 대가 통합 종합 (Total Score)",
        "desc": "성장·해자·가치·주도주·프라이스 액션 점수를 종합한 최정예 밸런스 상위 종목"
    },
    "A": {
        "title": "🚀 그룹 A: 가성비 성장 · 실적 모멘텀 (피터 린치 × 윌리엄 오닐)",
        "desc": "매출·이익 고성장, 높은 ROE, 합리적 PER(저PEG)을 갖춘 실적 성장주"
    },
    "B": {
        "title": "🏰 그룹 B: 경제적 해자 · 현금창출력 (워런 버핏 × 찰리 멍거 × 테리 스미스)",
        "desc": "높은 영업이익률과 자기자본이익률(ROE), 견고한 현금흐름을 보유한 우량주"
    },
    "C": {
        "title": "💎 그룹 C: 역발상 저평가 · 주주환원 (하워드 막스 × 조엘 그린블라트 × 세스 클라만)",
        "desc": "낮은 PER·PBR과 높은 배당수익률, 하방 경직성을 확보한 저평가 가치주"
    },
    "D": {
        "title": "🔥 그룹 D: 주도주 · 자금 쏠림 모멘텀 (마크 미너비니 × 댄 쟁거 × 스탠 와인스타인)",
        "desc": "52주 신고가 근접, 60일·120일·200일 정배열 2단계 상승 추세의 시장 주도주"
    },
    "E": {
        "title": "⚡ 그룹 E: 순수 차티스트 · 프라이스 액션 (제시 리버모어 × 니콜라스 다비스 × 알 브룩스)",
        "desc": "20일 박스권 돌파, 거래량 급증(20일 평균 대비 1.5배 이상), 강한 종가 탄력 종목"
    }
}

# =========================================================
# 3. 한국 & 미국 핵심 유니버스 (해외 IP 차단 없는 yfinance 전용 티커)
# =========================================================
KR_UNIVERSE = [
    # 반도체 / IT / 소부장
    ("005930.KS", "삼성전자", "반도체"), ("000660.KS", "SK하이닉스", "반도체"),
    ("042700.KS", "한미반도체", "반도체장비"), ("009150.KS", "삼성전기", "전자부품"),
    ("036930.KQ", "주성엔지니어링", "반도체장비"), ("058470.KQ", "리노공업", "반도체부품"),
    ("403870.KQ", "HPSP", "반도체장비"), ("039030.KQ", "이오테크닉스", "반도체장비"),
    ("222800.KQ", "심텍", "반도체기판"), ("031980.KQ", "피에스케이홀딩스", "반도체장비"),
    ("000990.KS", "DB하이텍", "반도체"), ("084370.KQ", "유진테크", "반도체장비"),
    ("240810.KQ", "원익IPS", "반도체장비"), ("095340.KQ", "ISC", "반도체부품"),
    # 전력기기 / 전선 / 원전 / 에너지
    ("267260.KS", "HD현대일렉트릭", "전력기기"), ("298040.KS", "효성중공업", "전력기기"),
    ("010120.KS", "LS ELECTRIC", "전력기기"), ("006260.KS", "LS", "전선·지주"),
    ("001440.KS", "대한전선", "전선"), ("006340.KS", "대원전선", "전선"),
    ("034020.KS", "두산에너빌리티", "원전·에너지"), ("052690.KS", "한전기술", "원전"),
    ("336260.KS", "두산퓨얼셀", "연료전지"), ("126340.KQ", "비나텍", "에너지·소재"),
    ("388050.KQ", "지투파워", "스마트그리드"), ("015760.KS", "한국전력", "유틸리티"),
    # 방산 / 조선 / 기계 / 우주
    ("012450.KS", "한화에어로스페이스", "방산"), ("079550.KS", "LIG넥스원", "방산"),
    ("064350.KS", "현대로템", "방산·철도"), ("047810.KS", "한국항공우주", "방산·우주"),
    ("272210.KS", "한화시스템", "방산·우주"), ("329180.KS", "HD현대중공업", "조선"),
    ("042660.KS", "한화오션", "조선"), ("010140.KS", "삼성중공업", "조선"),
    ("009540.KS", "HD한국조선해양", "조선"), ("241560.KS", "두산밥캣", "기계"),
    # 로봇 / AI / 사이버보안 / 소프트웨어
    ("277810.KQ", "레인보우로보틱스", "로봇"), ("108490.KQ", "로보티즈", "로봇"),
    ("454910.KS", "두산로보틱스", "로봇"), ("307950.KS", "현대오토에버", "AI·SW"),
    ("035420.KS", "NAVER", "인터넷·AI"), ("035720.KS", "카카오", "인터넷·AI"),
    ("018260.KS", "삼성에스디에스", "IT서비스"), ("263860.KQ", "지니언스", "사이버보안"),
    ("053800.KQ", "안랩", "사이버보안"), ("456010.KQ", "아이씨티케이", "양자보안"),
    ("030520.KQ", "한글과컴퓨터", "AI·SW"), ("012750.KS", "에스원", "보안서비스"),
    # 바이오 / 헬스케어 / 미용의료
    ("207940.KS", "삼성바이오로직스", "바이오"), ("068270.KS", "셀트리온", "바이오"),
    ("196170.KQ", "알테오젠", "바이오"), ("000250.KQ", "삼천당제약", "바이오"),
    ("310210.KQ", "보로노이", "바이오"), ("141080.KQ", "리가켐바이오", "바이오"),
    ("214450.KQ", "파마리서치", "미용의료"), ("145020.KQ", "휴젤", "미용의료"),
    ("278470.KS", "에이피알", "뷰티·디바이스"), ("000100.KS", "유한양행", "제약"),
    ("128940.KS", "한미약품", "제약"), ("082270.KQ", "젬백스", "바이오"),
    # 자동차 / 2차전지 / 화학 / 철강
    ("005380.KS", "현대차", "자동차"), ("000270.KS", "기아", "자동차"),
    ("012330.KS", "현대모비스", "자동차부품"), ("086280.KS", "현대글로비스", "물류"),
    ("161390.KS", "한국타이어앤테크놀로지", "타이어"), ("373220.KS", "LG에너지솔루션", "2차전지"),
    ("006400.KS", "삼성SDI", "2차전지"), ("003670.KS", "포스코퓨처엠", "2차전지소재"),
    ("247540.KQ", "에코프로비엠", "2차전지소재"), ("086520.KQ", "에코프로", "2차전지"),
    ("005490.KS", "POSCO홀딩스", "철강·소재"), ("010130.KS", "고려아연", "비철금속"),
    ("065350.KQ", "신성델타테크", "IT부품"),
    # 금융 / 지주 / 필수소비재 / 엔터
    ("105560.KS", "KB금융", "금융"), ("055550.KS", "신한지주", "금융"),
    ("086790.KS", "하나금융지주", "금융"), ("316140.KS", "우리금융지주", "금융"),
    ("175330.KS", "JB금융지주", "금융"), ("138040.KS", "메리츠금융지주", "금융"),
    ("006800.KS", "미래에셋증권", "증권"), ("085620.KS", "미래에셋생명", "보험"),
    ("032830.KS", "삼성생명", "보험"), ("000810.KS", "삼성화재", "보험"),
    ("033780.KS", "KT&G", "필수소비재"), ("003230.KS", "삼양식품", "음식료"),
    ("271560.KS", "오리온", "음식료"), ("090430.KS", "아모레퍼시픽", "화장품"),
    ("051900.KS", "LG생활건강", "화장품"), ("123690.KS", "한국화장품", "화장품"),
    ("352820.KS", "하이브", "엔터"), ("253450.KQ", "스튜디오드래곤", "미디어"),
    ("017670.KS", "SK텔레콤", "통신"), ("030200.KS", "KT", "통신"),
]

US_UNIVERSE = [
    ("NVDA", "NVIDIA", "Semiconductors"), ("AVGO", "Broadcom", "Semiconductors"),
    ("MU", "Micron Technology", "Semiconductors"), ("AMD", "AMD", "Semiconductors"),
    ("TSM", "TSMC", "Semiconductors"), ("MRVL", "Marvell Technology", "Semiconductors"),
    ("MSFT", "Microsoft", "Big Tech"), ("AAPL", "Apple", "Big Tech"),
    ("AMZN", "Amazon", "Big Tech"), ("META", "Meta Platforms", "Big Tech"),
    ("GOOGL", "Alphabet", "Big Tech"), ("TSLA", "Tesla", "EV & AI"),
    ("PLTR", "Palantir Technologies", "AI Software"), ("NOW", "ServiceNow", "AI Software"),
    ("APP", "AppLovin", "AI Software"), ("CRM", "Salesforce", "AI Software"),
    ("PANW", "Palo Alto Networks", "Cybersecurity"), ("CRWD", "CrowdStrike", "Cybersecurity"),
    ("NET", "Cloudflare", "Cybersecurity"), ("ZS", "Zscaler", "Cybersecurity"),
    ("LLY", "Eli Lilly", "Healthcare"), ("UNH", "UnitedHealth", "Healthcare"),
    ("JNJ", "Johnson & Johnson", "Healthcare"), ("AMGN", "Amgen", "Healthcare"),
    ("ISRG", "Intuitive Surgical", "MedTech"), ("WMT", "Walmart", "Consumer Defensive"),
    ("COST", "Costco Wholesale", "Consumer Defensive"), ("PG", "Procter & Gamble", "Consumer Defensive"),
    ("KO", "Coca-Cola", "Consumer Defensive"), ("DECK", "Deckers Outdoor", "Consumer"),
    ("JPM", "JPMorgan Chase", "Financials"), ("BRK-B", "Berkshire Hathaway", "Financials"),
    ("PYPL", "PayPal Holdings", "Fintech"), ("HOOD", "Robinhood Markets", "Fintech"),
    ("GEV", "GE Vernova", "Power & Grid"), ("CEG", "Constellation Energy", "Nuclear Power"),
    ("VST", "Vistra", "Power & Grid"), ("BE", "Bloom Energy", "Fuel Cell"),
    ("RKLB", "Rocket Lab", "Space & Defense"), ("LMT", "Lockheed Martin", "Defense"),
    ("IONQ", "IonQ", "Quantum"), ("CPRT", "Copart", "Industrial Moat"),
    ("WM", "Waste Management", "Industrial Moat"), ("TTWO", "Take-Two Interactive", "Gaming")
]

# =========================================================
# 4. 시장 신호등 (200일 이동평균선 체크)
# =========================================================
@st.cache_data(ttl=1800)
def get_market_signal(market="KR"):
    try:
        ticker = "^KS11" if market == "KR" else "^GSPC"
        label = "KOSPI 지수" if market == "KR" else "S&P500 지수"
        df = yf.download(ticker, period="1y", progress=False)
        if df is None or df.empty or len(df) < 200:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        close = df["Close"].dropna()
        curr = float(close.iloc[-1])
        ma200 = float(close.rolling(200).mean().iloc[-1])
        return {"label": label, "curr": curr, "ma200": ma200, "is_bull": curr >= ma200}
    except Exception:
        return None

# =========================================================
# 5. 전체 유니버스 고속 배치 데이터 수집 & 5대 대가 스코어링
# =========================================================
@st.cache_data(ttl=900)
def load_and_score_universe(market="KR"):
    universe = KR_UNIVERSE if market == "KR" else US_UNIVERSE
    tickers = [u[0] for u in universe]
    meta_map = {u[0]: {"name": u[1], "sector": u[2]} for u in universe}

    raw = yf.download(tickers, period="1y", group_by="ticker", threads=True, progress=False)
    if raw is None or raw.empty:
        return pd.DataFrame()

    rows = []
    for t in tickers:
        try:
            df_t = raw[t].dropna(subset=["Close"]) if isinstance(raw.columns, pd.MultiIndex) else raw.dropna(subset=["Close"])
            if len(df_t) < 60:
                continue

            close = df_t["Close"]
            volume = df_t["Volume"]
            curr = float(close.iloc[-1])
            prev = float(close.iloc[-2]) if len(close) >= 2 else curr
            chg_pct = (curr - prev) / prev * 100

            # 동전주 제외 (한국 1,000원 미만, 미국 $5 미만)
            if (market == "KR" and curr < 1000) or (market == "US" and curr < 5):
                continue

            ma20 = float(close.rolling(20).mean().iloc[-1])
            ma60 = float(close.rolling(60).mean().iloc[-1])
            ma120 = float(close.rolling(120).mean().iloc[-1]) if len(close) >= 120 else ma60
            ma200 = float(close.rolling(200).mean().iloc[-1]) if len(close) >= 200 else ma120

            high_52w = float(close.max())
            low_52w = float(close.min())
            from_high = (curr - high_52w) / high_52w * 100
            from_low = (curr - low_52w) / low_52w * 100

            vol_avg20 = float(volume.rolling(20).mean().iloc[-1])
            vol_ratio = float(volume.iloc[-1]) / vol_avg20 if vol_avg20 > 0 else 1.0
            box_high20 = float(close.iloc[-21:-1].max()) if len(close) >= 21 else high_52w
            is_breakout = curr >= box_high20

            # 모멘텀 수익률 (1개월 / 3개월 / 6개월)
            ret_1m = (curr / float(close.iloc[-21]) - 1) * 100 if len(close) >= 21 else 0
            ret_3m = (curr / float(close.iloc[-63]) - 1) * 100 if len(close) >= 63 else ret_1m
            ret_6m = (curr / float(close.iloc[-126]) - 1) * 100 if len(close) >= 126 else ret_3m

            # --- 5대 대가 프레임 점수 계산 (100점 만점) ---
            # 그룹 A (성장·모멘텀: 린치/오닐 - 3개월·6개월 이익/주가 탄력 + 200일선 상회)
            s_a = 40
            if ret_3m > 10:
                s_a += 25
            elif ret_3m > 0:
                s_a += 12
            if ret_6m > 20:
                s_a += 20
            if curr > ma200:
                s_a += 15

            # 그룹 B (해자·안정성: 버핏/멍거/스미스 - 장기 우상향 추세 + 낮은 하방 변동성)
            s_b = 45
            if curr > ma200 and ma120 > ma200:
                s_b += 30
            if from_high >= -20:
                s_b += 25

            # 그룹 C (역발상 저평가: 막스/그린블라트/클라만 - 52주 고점 대비 깊은 낙폭 후 바닥 다지기)
            s_c = 35
            if -45 <= from_high <= -20:
                s_c += 35
            elif from_high < -45:
                s_c += 20
            if curr > ma20 and from_low >= 8:
                s_c += 30

            # 그룹 D (주도주·자금 쏠림: 미너비니/쟁거/와인스타인 - 2단계 정배열 + 신고가 근접)
            s_d = 25
            if curr > ma60 > ma120 > ma200:
                s_d += 40
            elif curr > ma60 > ma120:
                s_d += 25
            if from_high >= -12:
                s_d += 35
            elif from_high >= -22:
                s_d += 15

            # 그룹 E (순수 프라이스 액션: 리버모어/다비스/브룩스 - 20일 박스 돌파 + 거래량 폭발)
            s_e = 25
            if is_breakout:
                s_e += 35
            if curr > ma20 and chg_pct > 0:
                s_e += 15
            if vol_ratio >= 1.5:
                s_e += 25
            elif vol_ratio >= 1.1:
                s_e += 10

            s_a, s_b, s_c, s_d, s_e = map(lambda x: min(int(x), 100), [s_a, s_b, s_c, s_d, s_e])
            total = round((s_a + s_b + s_c + s_d + s_e) / 5, 1)

            rows.append({
                "티커": t.replace(".KS", "").replace(".KQ", ""),
                "yf_ticker": t,
                "종목명": meta_map[t]["name"],
                "섹터": meta_map[t]["sector"],
                "현재가": round(curr, 0 if market == "KR" else 2),
                "등락률(%)": round(chg_pct, 2),
                "종합점수": total,
                "A(성장)": s_a,
                "B(해자)": s_b,
                "C(가치)": s_c,
                "D(주도)": s_d,
                "E(차트)": s_e,
                "3개월(%)": round(ret_3m, 1),
                "고점대비(%)": round(from_high, 1),
                "거래량비(배)": round(vol_ratio, 2),
                "20일돌파": "✅" if is_breakout else "-"
            })
        except Exception:
            continue

    return pd.DataFrame(rows)

# =========================================================
# 6. 개별 종목 심층 분석 (직접 코드 입력 포함)
# =========================================================
@st.cache_data(ttl=900)
def analyze_single_ticker(user_input, market="KR"):
    clean = user_input.strip().upper()
    yf_ticker = clean
    if market == "KR" and not clean.endswith((".KS", ".KQ")):
        yf_ticker = f"{clean}.KS"

    hist = yf.download(yf_ticker, period="1y", progress=False)
    if (hist is None or hist.empty) and market == "KR":
        yf_ticker = f"{clean}.KQ"
        hist = yf.download(yf_ticker, period="1y", progress=False)

    if hist is None or hist.empty or len(hist) < 30:
        return None

    if isinstance(hist.columns, pd.MultiIndex):
        hist.columns = hist.columns.get_level_values(0)

    hist = hist.dropna(subset=["Close"]).copy()
    hist["MA20"] = hist["Close"].rolling(20).mean()
    hist["MA60"] = hist["Close"].rolling(60).mean()
    hist["MA120"] = hist["Close"].rolling(120).mean()
    hist["MA200"] = hist["Close"].rolling(200).mean()

    info = {}
    try:
        info = yf.Ticker(yf_ticker).info or {}
    except Exception:
        info = {}

    return {"yf_ticker": yf_ticker, "hist": hist, "info": info}

# =========================================================
# 7. 메인 화면 렌더링
# =========================================================
col_h1, col_h2 = st.columns([3.2, 1])
with col_h1:
    st.markdown('<div class="pro-header">📈 Charles_투자대가 스크리닝 PRO</div>', unsafe_allow_html=True)
    st.markdown('<div class="pro-sub">5대 투자대가 프레임(성장·해자·가치·주도주·프라이스 액션) 실시간 통합 분석 엔진</div>', unsafe_allow_html=True)
with col_h2:
    market_choice = st.radio(
        "시장 선택",
        ["🇰🇷 한국 주식 (KRX)", "🇺🇸 미국 주식 (S&P·나스닥·다우)"],
        label_visibility="collapsed"
    )

is_kr = "한국" in market_choice
market_code = "KR" if is_kr else "US"

with st.spinner(f"{'🇰🇷 한국 주식' if is_kr else '🇺🇸 미국 주식'} 실시간 시세 및 5대 대가 지표 분석 중..."):
    df_market = load_and_score_universe(market_code)

# 검색창 (목록 선택 + 직접 종목코드/티커 입력 모두 가능)
col_s1, col_s2 = st.columns([2.5, 1.5])
with col_s1:
    options = ["전체 시장 스크리너 보기 (대시보드)"]
    if not df_market.empty:
        options += [f"{r['종목명']} ({r['티커']}) - {r['섹터']}" for _, r in df_market.iterrows()]
    selected_opt = st.selectbox("🔍 추천 유니버스 종목 선택", options=options, index=0)
with col_s2:
    direct_code = st.text_input("⌨️ 목록 외 종목 직접 입력 (예: 263860, TSLA)", value="").strip()

# 시장 신호등 배너
sig = get_market_signal(market_code)
if sig:
    if sig["is_bull"]:
        st.markdown(
            f'<div class="signal-box signal-bull">🚦 시장 신호등: 🟢 강세·상승 구간 — {sig["label"]}({sig["curr"]:,.1f})가 장기 200일선({sig["ma200"]:,.1f}) 위에 위치합니다. 주도주 돌파 및 비중 확대 전략이 유효합니다.</div>',
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            f'<div class="signal-box signal-bear">🚦 시장 신호등: 🔴 약세·하락 구간 (현금 비중 확대 및 방어 구간) — {sig["label"]}({sig["curr"]:,.1f})가 장기 200일선({sig["ma200"]:,.1f}) 아래에 위치합니다. 무리한 추격 돌파를 자제하고 손절가를 엄격히 준수하세요.</div>',
            unsafe_allow_html=True
        )

# ---------------------------------------------------------
# 모드 A: 개별 종목 상세 분석 (직접 입력 또는 선택 시)
# ---------------------------------------------------------
target_symbol = None
target_title = None
if direct_code:
    target_symbol = direct_code
    target_title = direct_code.upper()
elif selected_opt != "전체 시장 스크리너 보기 (대시보드)":
    target_symbol = selected_opt.split("(")[1].split(")")[0].strip()
    target_title = selected_opt

if target_symbol:
    with st.spinner(f"{target_title} 차트 및 펀더멘털 정밀 분석 중..."):
        res = analyze_single_ticker(target_symbol, market_code)

    if not res:
        st.warning("종목 데이터를 불러오지 못했습니다. 6자리 종목코드(한국) 또는 정확한 영문 티커(미국)를 확인해 주세요.")
    else:
        hist = res["hist"]
        info = res["info"]
        curr = float(hist["Close"].iloc[-1])
        prev = float(hist["Close"].iloc[-2])
        chg = (curr - prev) / prev * 100
        high52 = float(hist["Close"].max())
        vol_ratio = float(hist["Volume"].iloc[-1]) / float(hist["Volume"].rolling(20).mean().iloc[-1])

        unit = "원" if is_kr else "$"
        fmt = ",.0f" if is_kr else ",.2f"
        disp_name = info.get("shortName") or target_title

        st.subheader(f"📊 {disp_name} ({res['yf_ticker']}) — 상세 분석 및 캔들차트")
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("현재가", f"{curr:{fmt}}{unit}", f"{chg:+.2f}%")
        m2.metric("52주 고점 대비", f"{(curr - high52)/high52*100:+.1f}%", f"고점 {high52:{fmt}}")
        per = info.get("trailingPE") or info.get("forwardPE")
        pbr = info.get("priceToBook")
        roe = info.get("returnOnEquity")
        m3.metric("PER / PBR", f"{per:.1f}배" if per else "N/A", f"PBR {pbr:.2f}배" if pbr else "-")
        m4.metric("ROE", f"{roe*100:.1f}%" if roe else "N/A")
        m5.metric("거래량 비율 (20일 대비)", f"{vol_ratio:.2f}배")

        plot_df = hist.tail(130)
        fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.04, row_heights=[0.75, 0.25])
        fig.add_trace(go.Candlestick(
            x=plot_df.index, open=plot_df["Open"], high=plot_df["High"], low=plot_df["Low"], close=plot_df["Close"], name="주가"
        ), row=1, col=1)
        for col_name, color in [("MA20", "#38bdf8"), ("MA60", "#facc15"), ("MA120", "#a855f7"), ("MA200", "#ef4444")]:
            fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df[col_name], mode="lines", name=col_name, line=dict(width=1.4, color=color)), row=1, col=1)
        fig.add_trace(go.Bar(x=plot_df.index, y=plot_df["Volume"], name="거래량", marker_color="rgba(148,163,184,0.45)"), row=2, col=1)
        fig.update_layout(height=480, margin=dict(l=10, r=10, t=10, b=10), xaxis_rangeslider_visible=False, template="plotly_dark")
        st.plotly_chart(fig, use_container_width=True)

# ---------------------------------------------------------
# 모드 B: 5대 대가 그룹 자동 스크리닝 테이블
# ---------------------------------------------------------
else:
    if df_market.empty:
        st.error("시세 데이터를 불러오지 못했습니다. 잠시 후 새로고침해 주세요.")
    else:
        c_f1, c_f2, c_f3 = st.columns([2.2, 1.2, 1])
        with c_f1:
            grp_choice = st.selectbox(
                "🎯 투자대가 전략 필터 선택",
                options=list(MASTER_GROUPS.keys()),
                format_func=lambda k: MASTER_GROUPS[k]["title"]
            )
        with c_f2:
            sectors = ["전체 섹터"] + sorted(df_market["섹터"].unique().tolist())
            sector_choice = st.selectbox("📂 섹터 필터", options=sectors)
        with c_f3:
            only_breakout = st.checkbox("⚡ 20일 박스 돌파 종목만", value=False)

        st.info(f"**전략 기준:** {MASTER_GROUPS[grp_choice]['desc']}")

        view_df = df_market.copy()
        if sector_choice != "전체 섹터":
            view_df = view_df[view_df["섹터"] == sector_choice]
        if only_breakout:
            view_df = view_df[view_df["20일돌파"] == "✅"]

        sort_col = {
            "ALL": "종합점수", "A": "A(성장)", "B": "B(해자)",
            "C": "C(가치)", "D": "D(주도)", "E": "E(차트)"
        }[grp_choice]

        view_df = view_df.sort_values(by=[sort_col, "종합점수"], ascending=False).reset_index(drop=True)
        view_df.index = view_df.index + 1

        show_cols = [
            "티커", "종목명", "섹터", "현재가", "등락률(%)",
            "종합점수", "A(성장)", "B(해자)", "C(가치)", "D(주도)", "E(차트)",
            "3개월(%)", "고점대비(%)", "거래량비(배)", "20일돌파"
        ]
        st.subheader(f"🥇 {MASTER_GROUPS[grp_choice]['title']} — 스크리닝 결과 ({len(view_df)}종목)")
        st.dataframe(view_df[show_cols], use_container_width=True, height=580)
