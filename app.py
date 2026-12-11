import re
import time
from concurrent.futures import ThreadPoolExecutor
import requests
from bs4 import BeautifulSoup
import numpy as np
import pandas as pd
import yfinance as yf
import FinanceDataReader as fdr
import streamlit as st
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# =========================================================
# 1. 페이지 설정 및 다크 프로페셔널 UI 스타일
# =========================================================
st.set_page_config(
    page_title="Charles_투자대가 스크리닝 PRO",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="collapsed"
)

st.markdown("""
<style>
    .block-container { padding-top: 1.5rem; padding-bottom: 2rem; }
    .pro-header {
        font-size: 2.1rem;
        font-weight: 800;
        letter-spacing: -0.5px;
        margin-bottom: 0.2rem;
    }
    .pro-sub {
        color: #9ca3af;
        font-size: 0.92rem;
        margin-bottom: 1rem;
    }
    .signal-box {
        padding: 14px 18px;
        border-radius: 10px;
        margin: 12px 0 18px 0;
        font-weight: 600;
        font-size: 0.95rem;
    }
    .signal-bear {
        background-color: rgba(239, 68, 68, 0.14);
        border: 1px solid rgba(239, 68, 68, 0.55);
        color: #fca5a5;
    }
    .signal-bull {
        background-color: rgba(34, 197, 94, 0.14);
        border: 1px solid rgba(34, 197, 94, 0.55);
        color: #86efac;
    }
    .master-card {
        background-color: rgba(255, 255, 255, 0.03);
        border: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 10px;
        padding: 14px 16px;
        margin-bottom: 10px;
    }
</style>
""", unsafe_allow_html=True)

# =========================================================
# 2. 5대 투자대가 그룹 정의
# =========================================================
MASTER_GROUPS = {
    "ALL": {
        "title": "🏆 5대 대가 통합 종합 (Total Score)",
        "desc": "성장·해자·가치·주도주·차트 점수를 종합한 최정예 밸런스 상위 종목"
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
        "desc": "단기 박스권 돌파, 거래량 급증(20일 평균 대비 1.5배 이상), 강한 종가 탄력 종목"
    }
}

# =========================================================
# 3. 시장 신호등 (200일 이동평균선 기준)
# =========================================================
@st.cache_data(ttl=1800)
def get_market_signal(market="KR"):
    try:
        ticker = "^KS11" if market == "KR" else "^GSPC"
        name = "KOSPI 지수" if market == "KR" else "S&P500 지수"
        df = yf.download(ticker, period="1y", progress=False)
        if df is None or df.empty or len(df) < 200:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        close = df["Close"].dropna()
        curr = float(close.iloc[-1])
        ma200 = float(close.rolling(200).mean().iloc[-1])
        return {
            "name": name,
            "curr": curr,
            "ma200": ma200,
            "is_bull": curr >= ma200
        }
    except Exception:
        return None

# =========================================================
# 4. 한국 전 종목 데이터 수집 (네이버 금융 직접 파싱 - KRX 차단 원천 우회)
# =========================================================
def _fetch_naver_market_page(args):
    sosok, market, page = args
    url = f"https://finance.naver.com/sise/sise_market_sum.nhn?sosok={sosok}&page={page}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    rows_out = []
    try:
        res = requests.get(url, headers=headers, timeout=6)
        res.encoding = "euc-kr"
        soup = BeautifulSoup(res.text, "html.parser")
        for tr in soup.select("table.type_2 tbody tr"):
            a_tag = tr.select_one("a.tltle")
            if not a_tag:
                continue
            m = re.search(r"code=(\d{6})", a_tag.get("href", ""))
            if not m:
                continue
            code = m.group(1)
            name = a_tag.text.strip()
            tds = [td.text.strip().replace(",", "").replace("%", "") for td in tr.select("td")]
            # 네이버 시가총액 테이블 컬럼:
            # 0:N, 1:종목명, 2:현재가, 3:전일비, 4:등락률, 5:액면가, 6:시가총액(억), 7:상장주식수, 8:외국인비율, 9:거래량, 10:PER, 11:ROE
            def to_num(idx):
                if idx >= len(tds):
                    return np.nan
                val = tds[idx]
                if val in ("", "N/A", "-"):
                    return np.nan
                try:
                    return float(val)
                except ValueError:
                    return np.nan

            close_p = to_num(2)
            chg_pct = to_num(4)
            marcap_eok = to_num(6)
            frgn_pct = to_num(8)
            volume = to_num(9)
            per = to_num(10)
            roe = to_num(11)

            if pd.isna(close_p) or close_p <= 0:
                continue

            rows_out.append({
                "Code": code,
                "Name": name,
                "Market": market,
                "Close": close_p,
                "ChgPct": chg_pct if pd.notna(chg_pct) else 0.0,
                "Marcap_Eok": marcap_eok if pd.notna(marcap_eok) else 0.0,
                "FrgnPct": frgn_pct if pd.notna(frgn_pct) else 0.0,
                "Volume": volume if pd.notna(volume) else 0.0,
                "PER": per,
                "ROE": roe
            })
    except Exception:
        pass
    return rows_out

@st.cache_data(ttl=3600 * 3)
def get_kr_stock_list():
    # 병렬로 코스피 1~12페이지(600개), 코스닥 1~12페이지(600개) 수집 -> 약 2초 소요
    tasks = [(0, "KOSPI", p) for p in range(1, 13)] + [(1, "KOSDAQ", p) for p in range(1, 13)]
    all_rows = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for res in ex.map(_fetch_naver_market_page, tasks):
            all_rows.extend(res)

    if all_rows:
        df = pd.DataFrame(all_rows).drop_duplicates(subset=["Code"]).reset_index(drop=True)
        return df

    # 백업: FinanceDataReader 시도
    try:
        df_fdr = pd.concat([fdr.StockListing("KOSPI"), fdr.StockListing("KOSDAQ")], ignore_index=True)
        df_fdr["Marcap_Eok"] = df_fdr["Marcap"] / 100_000_000
        df_fdr["ChgPct"] = df_fdr["ChagesRatio"]
        df_fdr["PER"] = np.nan
        df_fdr["ROE"] = np.nan
        df_fdr["FrgnPct"] = 0.0
        return df_fdr[["Code", "Name", "Market", "Close", "ChgPct", "Marcap_Eok", "FrgnPct", "Volume", "PER", "ROE"]]
    except Exception:
        return pd.DataFrame()

# =========================================================
# 5. 미국 S&P500 + 핵심 주도주 리스트 수집
# =========================================================
@st.cache_data(ttl=3600 * 12)
def get_us_stock_list():
    try:
        df_sp = fdr.StockListing("S&P500")
        df_sp = df_sp.rename(columns={"Symbol": "Code"})
        df_sp["Market"] = "S&P500"
        base = df_sp[["Code", "Name", "Market", "Sector"]].copy()
    except Exception:
        base = pd.DataFrame(columns=["Code", "Name", "Market", "Sector"])

    extra_leaders = [
        ("NVDA", "NVIDIA", "NASDAQ", "Semiconductors"),
        ("AVGO", "Broadcom", "NASDAQ", "Semiconductors"),
        ("MU", "Micron Technology", "NASDAQ", "Semiconductors"),
        ("PLTR", "Palantir Technologies", "NASDAQ", "AI Software"),
        ("APP", "AppLovin", "NASDAQ", "AI Software"),
        ("PANW", "Palo Alto Networks", "NASDAQ", "Cybersecurity"),
        ("CRWD", "CrowdStrike", "NASDAQ", "Cybersecurity"),
        ("NET", "Cloudflare", "NYSE", "Cybersecurity"),
        ("RKLB", "Rocket Lab", "NASDAQ", "Space & Defense"),
        ("BE", "Bloom Energy", "NYSE", "Clean Energy"),
        ("IONQ", "IonQ", "NYSE", "Quantum Computing"),
        ("HOOD", "Robinhood Markets", "NASDAQ", "Fintech"),
        ("PYPL", "PayPal Holdings", "NASDAQ", "Fintech"),
        ("LLY", "Eli Lilly", "NYSE", "Healthcare"),
        ("WMT", "Walmart", "NYSE", "Consumer Defensive"),
        ("COST", "Costco Wholesale", "NASDAQ", "Consumer Defensive")
    ]
    df_extra = pd.DataFrame(extra_leaders, columns=["Code", "Name", "Market", "Sector"])
    df_us = pd.concat([df_extra, base], ignore_index=True).drop_duplicates(subset=["Code"]).reset_index(drop=True)
    return df_us

# =========================================================
# 6. 개별 종목 심층 분석 엔진 (차트 + 재무 + 5대 대가 점수)
# =========================================================
@st.cache_data(ttl=900)
def analyze_stock_detail(symbol, market="KR", kr_row=None):
    yf_ticker = symbol
    if market == "KR":
        suffix = ".KQ" if (kr_row is not None and kr_row.get("Market") == "KOSDAQ") else ".KS"
        yf_ticker = f"{symbol}{suffix}"

    hist = yf.download(yf_ticker, period="1y", progress=False)
    if (hist is None or hist.empty) and market == "KR":
        alt_suffix = ".KS" if yf_ticker.endswith(".KQ") else ".KQ"
        yf_ticker = f"{symbol}{alt_suffix}"
        hist = yf.download(yf_ticker, period="1y", progress=False)

    if hist is None or hist.empty or len(hist) < 40:
        return None

    if isinstance(hist.columns, pd.MultiIndex):
        hist.columns = hist.columns.get_level_values(0)

    hist = hist.dropna(subset=["Close"]).copy()
    close = hist["Close"]
    volume = hist["Volume"]

    curr_price = float(close.iloc[-1])
    prev_price = float(close.iloc[-2]) if len(close) >= 2 else curr_price
    chg_pct = (curr_price - prev_price) / prev_price * 100

    hist["MA20"] = close.rolling(20).mean()
    hist["MA60"] = close.rolling(60).mean()
    hist["MA120"] = close.rolling(120).mean()
    hist["MA200"] = close.rolling(200).mean()

    ma20 = float(hist["MA20"].iloc[-1]) if pd.notna(hist["MA20"].iloc[-1]) else curr_price
    ma60 = float(hist["MA60"].iloc[-1]) if pd.notna(hist["MA60"].iloc[-1]) else ma20
    ma120 = float(hist["MA120"].iloc[-1]) if pd.notna(hist["MA120"].iloc[-1]) else ma60
    ma200 = float(hist["MA200"].iloc[-1]) if pd.notna(hist["MA200"].iloc[-1]) else ma120

    high_52w = float(close.max())
    low_52w = float(close.min())
    from_high_pct = (curr_price - high_52w) / high_52w * 100

    vol_avg20 = float(volume.rolling(20).mean().iloc[-1])
    vol_ratio = float(volume.iloc[-1]) / vol_avg20 if vol_avg20 > 0 else 1.0

    # 박스권 돌파 여부 (최근 20일 고점 대비)
    box_high20 = float(close.iloc[-21:-1].max()) if len(close) >= 21 else high_52w
    is_breakout = curr_price >= box_high20

    # 펀더멘털 정보 수집
    info = {}
    try:
        info = yf.Ticker(yf_ticker).info or {}
    except Exception:
        info = {}

    per = (kr_row.get("PER") if kr_row is not None and pd.notna(kr_row.get("PER")) else None) or info.get("trailingPE") or info.get("forwardPE")
    pbr = info.get("priceToBook")
    roe = (kr_row.get("ROE") / 100.0 if kr_row is not None and pd.notna(kr_row.get("ROE")) else None) or info.get("returnOnEquity")
    rev_growth = info.get("revenueGrowth")
    op_margin = info.get("operatingMargins")
    div_yield = info.get("dividendYield")
    display_name = (kr_row.get("Name") if kr_row is not None else None) or info.get("shortName") or symbol

    # --- 5대 대가 그룹 스코어링 (각 100점 만점) ---
    # 그룹 A: 가성비 성장 (린치 × 오닐)
    s_a = 40
    if roe and roe > 0.12:
        s_a += 20
    if rev_growth and rev_growth > 0.12:
        s_a += 20
    if per and 0 < per <= 22:
        s_a += 20
    elif per and 22 < per <= 35:
        s_a += 10

    # 그룹 B: 경제적 해자 · 현금창출 (버핏 × 멍거 × 테리 스미스)
    s_b = 40
    if roe and roe >= 0.15:
        s_b += 30
    elif roe and roe >= 0.10:
        s_b += 15
    if op_margin and op_margin >= 0.15:
        s_b += 30
    elif op_margin and op_margin >= 0.08:
        s_b += 15

    # 그룹 C: 역발상 저평가 · 주주환원 (막스 × 그린블라트 × 클라만)
    s_c = 35
    if per and 0 < per <= 12:
        s_c += 25
    elif per and 12 < per <= 18:
        s_c += 12
    if pbr and 0 < pbr <= 1.2:
        s_c += 20
    if div_yield and div_yield >= 0.025:
        s_c += 20

    # 그룹 D: 주도주 · 자금 쏠림 (미너비니 × 쟁거 × 와인스타인)
    s_d = 25
    if curr_price > ma60 > ma120:
        s_d += 30
    if curr_price > ma200:
        s_d += 15
    if from_high_pct >= -15:
        s_d += 30
    elif from_high_pct >= -25:
        s_d += 15

    # 그룹 E: 순수 차티스트 · 프라이스 액션 (리버모어 × 다비스 × 브룩스)
    s_e = 25
    if is_breakout:
        s_e += 30
    if curr_price > ma20 and chg_pct > 0:
        s_e += 20
    if vol_ratio >= 1.5:
        s_e += 25
    elif vol_ratio >= 1.1:
        s_e += 10

    total_score = round((s_a + s_b + s_c + s_d + s_e) / 5, 1)

    return {
        "code": symbol,
        "ticker": yf_ticker,
        "name": display_name,
        "curr": curr_price,
        "chg_pct": chg_pct,
        "ma20": ma20,
        "ma60": ma60,
        "ma120": ma120,
        "ma200": ma200,
        "high_52w": high_52w,
        "low_52w": low_52w,
        "from_high_pct": from_high_pct,
        "vol_ratio": vol_ratio,
        "is_breakout": is_breakout,
        "per": per,
        "pbr": pbr,
        "roe": roe * 100 if roe else None,
        "rev_growth": rev_growth * 100 if rev_growth else None,
        "op_margin": op_margin * 100 if op_margin else None,
        "div_yield": div_yield * 100 if div_yield else None,
        "scores": {
            "A": min(s_a, 100),
            "B": min(s_b, 100),
            "C": min(s_c, 100),
            "D": min(s_d, 100),
            "E": min(s_e, 100),
            "ALL": total_score
        },
        "hist": hist
    }

# =========================================================
# 7. 다중 종목 일괄 스크리너 (상위 후보군 고속 스캔)
# =========================================================
@st.cache_data(ttl=900)
def run_batch_screener(tickers_tuple, market="KR", kr_map_dict=None):
    results = []
    def worker(sym):
        row = kr_map_dict.get(sym) if kr_map_dict else None
        return analyze_stock_detail(sym, market=market, kr_row=row)

    with ThreadPoolExecutor(max_workers=10) as ex:
        for item in ex.map(worker, tickers_tuple):
            if item is not None:
                results.append(item)
    return results

# =========================================================
# 8. 메인 UI 렌더링
# =========================================================
top_left, top_right = st.columns([3.2, 1])
with top_left:
    st.markdown('<div class="pro-header">📈 Charles_투자대가 스크리닝 PRO</div>', unsafe_allow_html=True)
    st.markdown('<div class="pro-sub">5대 투자대가 프레임(성장·해자·가치·주도주·프라이스 액션) 실시간 통합 분석 엔진</div>', unsafe_allow_html=True)
with top_right:
    market_radio = st.radio(
        "시장 선택",
        ["🇰🇷 한국 주식 (KRX)", "🇺🇸 미국 주식 (S&P·나스닥·다우)"],
        label_visibility="collapsed"
    )

is_kr = "한국" in market_radio
market_code = "KR" if is_kr else "US"

with st.spinner(f"{'🇰🇷 한국 주식(코스피·코스닥)' if is_kr else '🇺🇸 미국 주식(S&P500·주도주)'} 데이터 로드 중..."):
    df_stocks = get_kr_stock_list() if is_kr else get_us_stock_list()

# 잡주/동전주 기본 필터 적용 (한국 주식)
if is_kr and not df_stocks.empty:
    df_filtered = df_stocks[(df_stocks["Marcap_Eok"] >= 1000) & (df_stocks["Close"] >= 1000)].reset_index(drop=True)
else:
    df_filtered = df_stocks.copy()

# 검색 셀렉트박스
search_options = ["전체 시장 스크리너 보기 (대시보드)"] + [
    f"{row['Name']} ({row['Code']})" for _, row in df_filtered.iterrows()
]
selected_option = st.selectbox(
    "🔍 종목명 또는 티커를 입력하거나 선택하세요 (예: 삼성전자, 파마리서치, KT&G, NVDA, PANW)",
    options=search_options,
    index=0
)

# 시장 신호등 출력
sig = get_market_signal(market_code)
if sig:
    if sig["is_bull"]:
        st.markdown(
            f'<div class="signal-box signal-bull">🚦 시장 신호등: 🟢 강세·상승 구간 — {sig["name"]}({sig["curr"]:,.1f})가 장기 200일선({sig["ma200"]:,.1f}) 위에 위치합니다. 주도주 돌파 및 비중 확대 전략이 유효합니다.</div>',
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            f'<div class="signal-box signal-bear">🚦 시장 신호등: 🔴 약세·하락 구간 (현금 비중 확대 및 방어 구간) — {sig["name"]}({sig["curr"]:,.1f})가 장기 200일선({sig["ma200"]:,.1f}) 아래에 위치합니다. 무리한 추격 돌파를 자제하고 손절가를 엄격히 준수하세요.</div>',
            unsafe_allow_html=True
        )

# =========================================================
# 모드 1: 개별 종목 정밀 분석 뷰
# =========================================================
if selected_option != "전체 시장 스크리너 보기 (대시보드)":
    target_code = selected_option.split("(")[-1].replace(")", "").strip()
    kr_row_data = None
    if is_kr and not df_filtered.empty:
        matched = df_filtered[df_filtered["Code"] == target_code]
        if not matched.empty:
            kr_row_data = matched.iloc[0].to_dict()

    with st.spinner(f"{selected_option} 5대 투자대가 정밀 분석 중..."):
        detail = analyze_stock_detail(target_code, market=market_code, kr_row=kr_row_data)

    if not detail:
        st.error("해당 종목의 시세 데이터를 불러오지 못했습니다. 다른 종목을 선택해 주세요.")
    else:
        unit = "원" if is_kr else "$"
        p_fmt = ",.0f" if is_kr else ",.2f"

        st.subheader(f"📊 {detail['name']} ({detail['ticker']}) — 5대 대가 통합 스코어카드")
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("현재가", f"{detail['curr']:{p_fmt}}{unit}", f"{detail['chg_pct']:+.2f}%")
        c2.metric("종합 점수", f"{detail['scores']['ALL']} / 100점", "5대 대가 평균")
        c3.metric("52주 고점 대비", f"{detail['from_high_pct']:+.1f}%", f"고점 {detail['high_52w']:{p_fmt}}")
        c4.metric("PER / PBR", f"{detail['per']:.1f}배" if detail['per'] else "N/A", f"PBR {detail['pbr']:.2f}배" if detail['pbr'] else "-")
        c5.metric("ROE / 거래량비", f"{detail['roe']:.1f}%" if detail['roe'] else "N/A", f"평균 대비 {detail['vol_ratio']:.1f}배")

        st.markdown("---")
        col_chart, col_scores = st.columns([1.6, 1])

        with col_chart:
            st.markdown("#### 🕯️ 최근 6개월 캔들차트 & 이동평균선 (20·60·120·200일)")
            plot_df = detail["hist"].tail(130)
            fig = make_subplots(
                rows=2, cols=1, shared_xaxes=True,
                vertical_spacing=0.04, row_heights=[0.75, 0.25]
            )
            fig.add_trace(go.Candlestick(
                x=plot_df.index,
                open=plot_df["Open"], high=plot_df["High"],
                low=plot_df["Low"], close=plot_df["Close"],
                name="주가"
            ), row=1, col=1)
            for ma_col, color in [("MA20", "#38bdf8"), ("MA60", "#facc15"), ("MA120", "#a855f7"), ("MA200", "#ef4444")]:
                fig.add_trace(go.Scatter(
                    x=plot_df.index, y=plot_df[ma_col],
                    mode="lines", name=ma_col, line=dict(width=1.4, color=color)
                ), row=1, col=1)
            fig.add_trace(go.Bar(
                x=plot_df.index, y=plot_df["Volume"],
                name="거래량", marker_color="rgba(148, 163, 184, 0.45)"
            ), row=2, col=1)
            fig.update_layout(
                height=460,
                margin=dict(l=10, r=10, t=10, b=10),
                xaxis_rangeslider_visible=False,
                template="plotly_dark",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
            )
            st.plotly_chart(fig, use_container_width=True)

        with col_scores:
            st.markdown("#### 🏆 5대 대가 그룹별 적합도")
            for grp_key in ["A", "B", "C", "D", "E"]:
                sc = detail["scores"][grp_key]
                info_grp = MASTER_GROUPS[grp_key]
                st.markdown(f"**{info_grp['title']}** — `{sc}점`")
                st.progress(int(sc))
                st.caption(info_grp["desc"])

# =========================================================
# 모드 2: 전체 시장 5대 대가 자동 스크리닝 대시보드
# =========================================================
else:
    if df_filtered.empty:
        st.error("시장 데이터를 불러오는 데 실패했습니다. 잠시 후 새로고침해 주세요.")
        st.stop()

    col_ctrl1, col_ctrl2, col_ctrl3 = st.columns([2, 1, 1])
    with col_ctrl1:
        selected_group = st.selectbox(
            "🎯 투자대가 전략 필터 선택",
            options=list(MASTER_GROUPS.keys()),
            format_func=lambda k: MASTER_GROUPS[k]["title"]
        )
    with col_ctrl2:
        scan_count = st.selectbox(
            "스캔 대상 종목 수 (시총 상위순)",
            options=[40, 80, 120],
            index=0
        )
    with col_ctrl3:
        st.metric("유효 필터 통과 종목", f"{len(df_filtered):,}개", "시총 1,000억↑ · 동전주 제외" if is_kr else "S&P500 + 핵심주")

    st.info(f"**전략 기준:** {MASTER_GROUPS[selected_group]['desc']}")

    # 상위 N개 종목 스캔 실행
    target_df = df_filtered.head(scan_count)
    tickers_to_scan = tuple(target_df["Code"].tolist())
    kr_dict = target_df.set_index("Code").to_dict(orient="index") if is_kr else None

    with st.spinner(f"시총 상위 {scan_count}개 종목의 5대 대가 지표·이동평균선·거래량 실시간 계산 중..."):
        scanned = run_batch_screener(tickers_to_scan, market=market_code, kr_map_dict=kr_dict)

    if scanned:
        rows_table = []
        for s in scanned:
            rows_table.append({
                "티커": s["code"],
                "종목명": s["name"],
                "현재가": round(s["curr"], 0 if is_kr else 2),
                "등락률(%)": round(s["chg_pct"], 2),
                "종합점수": s["scores"]["ALL"],
                "A(성장)": s["scores"]["A"],
                "B(해자)": s["scores"]["B"],
                "C(가치)": s["scores"]["C"],
                "D(주도)": s["scores"]["D"],
                "E(차트)": s["scores"]["E"],
                "PER": round(s["per"], 1) if s["per"] else None,
                "ROE(%)": round(s["roe"], 1) if s["roe"] else None,
                "고점대비(%)": round(s["from_high_pct"], 1),
                "거래량비(배)": round(s["vol_ratio"], 2),
                "20일돌파": "✅" if s["is_breakout"] else "-"
            })

        df_res = pd.DataFrame(rows_table)
        sort_col_map = {
            "ALL": "종합점수",
            "A": "A(성장)",
            "B": "B(해자)",
            "C": "C(가치)",
            "D": "D(주도)",
            "E": "E(차트)"
        }
        sort_target = sort_col_map[selected_group]
        df_res = df_res.sort_values(by=[sort_target, "종합점수"], ascending=False).reset_index(drop=True)
        df_res.index = df_res.index + 1

        st.subheader(f"🥇 {MASTER_GROUPS[selected_group]['title']} — TOP 스크리닝 결과")
        st.dataframe(
            df_res,
            use_container_width=True,
            height=560
        )
        st.caption("※ 상단 검색창에서 위 표의 종목명(또는 티커)을 선택하시면 6개월 캔들차트·이동평균선·5대 대가 상세 스코어카드를 바로 확인하실 수 있습니다.")
