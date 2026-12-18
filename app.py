import json
import os
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
import yfinance as yf

from scanner import (
    SCAN_CACHE_FILE,
    fetch_kr_news_and_disclosures,
    fetch_us_news,
    get_all_market_directories,
    global_scanner_store,
    persist_scan_cache,
    scan_one_kr_stock,
    scan_one_us_stock,
    start_full_universe_scanner,
)

# 1. 페이지 설정 및 API 키 로드
st.set_page_config(
    page_title="FitValue Investing — 국내·해외 전종목 5대 투자 대가 스캐너",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed"
)

gemini_api_key = ""
try:
    gemini_api_key = st.secrets.get("GEMINI_API_KEY", "") or os.environ.get("GEMINI_API_KEY", "")
except Exception:
    gemini_api_key = os.environ.get("GEMINI_API_KEY", "")

st.markdown("""
<style>
    header[data-testid="stHeader"] { display: none !important; }
    footer { display: none !important; }
    #MainMenu { display: none !important; }
    html, body, .stApp { background-color: #F6F5F0 !important; margin: 0 !important; padding: 0 !important; height: 100vh !important; overflow: hidden !important; }
    .block-container { padding: 0 !important; margin: 0 !important; max-width: 100% !important; height: 100vh !important; overflow: hidden !important; }
    div[data-testid="stHtml"], iframe { border: none !important; display: block !important; width: 100% !important; height: 100vh !important; min-height: 100vh !important; max-height: 100vh !important; }
</style>
""", unsafe_allow_html=True)

_TEMPLATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "template.html")


def render_screen(payload_json, kr_scanned, kr_total, us_total):
    with open(_TEMPLATE_PATH, encoding="utf-8") as fp:
        html = fp.read()
    html = html.replace("__KR_SCANNED__", f"{kr_scanned:,}")
    html = html.replace("__KR_TOTAL__", f"{kr_total:,}")
    html = html.replace("__US_TOTAL__", f"{us_total:,}")
    return html.replace("__PAYLOAD_JSON__", payload_json)


# 5. 메인 실행부
try:
    kr_dir, us_dir = get_all_market_directories()
    store = global_scanner_store()

    if len(store["KR"]) < 15:
        now_init = (datetime.utcnow() + timedelta(hours=9)).strftime("%Y.%m.%d %H:%M KST")
        with ThreadPoolExecutor(max_workers=4) as ex:
            for r in ex.map(lambda it: scan_one_kr_stock(it, 0.0, now_init), kr_dir[:20]):
                if r: store["KR"][r["ticker"]] = r
        store["updatedAt"] = now_init
        persist_scan_cache(store)

    if len(store["US"]) < 10:
        now_init = store["updatedAt"] or (datetime.utcnow() + timedelta(hours=9)).strftime("%Y.%m.%d %H:%M KST")
        seed_us = us_dir[:15]
        try: raw_s = yf.download([x["ticker"] for x in seed_us], period="2y", group_by="ticker", threads=True, progress=False, auto_adjust=True)
        except Exception: raw_s = None
        with ThreadPoolExecutor(max_workers=4) as ex:
            for r in ex.map(lambda it: scan_one_us_stock(it, raw_s[it["ticker"]].dropna(subset=["Close"]) if raw_s is not None else None, 0.0, now_init), seed_us):
                if r: store["US"][r["ticker"]] = r
        persist_scan_cache(store)

    start_full_universe_scanner(store, kr_dir, us_dir)

    if st.query_params.get("rescan") == "1":
        with store["lock"]:
            store["KR"].clear()
            store["US"].clear()
        try:
            if os.path.exists(SCAN_CACHE_FILE): os.remove(SCAN_CACHE_FILE)
            del st.query_params["rescan"]
        except Exception:
            pass
        st.rerun()

    query_str, open_id, lookup_warn = st.query_params.get("q", "").strip(), st.query_params.get("open", "").strip(), ""
    if query_str:
        up_q = query_str.upper()
        hit_dir = next((x for x in (kr_dir + us_dir) if up_q in (x["ticker"].upper(), x["name"].upper())), None) or next((x for x in (kr_dir + us_dir) if up_q in x["searchKeys"]), None)
        if hit_dir:
            tk, mk = hit_dir["ticker"], hit_dir["market"]
            if mk == "KR" and tk not in store["KR"]:
                rec_new = scan_one_kr_stock(hit_dir, 0.0, store["updatedAt"] or "실시간")
                if rec_new: store["KR"][tk] = rec_new
            elif mk == "US" and tk not in store["US"]:
                df_u = yf.download(tk, period="2y", progress=False, auto_adjust=True)
                if isinstance(df_u.columns, pd.MultiIndex): df_u.columns = df_u.columns.get_level_values(0)
                rec_new = scan_one_us_stock(hit_dir, df_u.dropna(subset=["Close"]), 0.0, store["updatedAt"] or "실시간")
                if rec_new: store["US"][tk] = rec_new
            open_id = f"{mk}:{tk}"
        else:
            lookup_warn = f"'{query_str}' 종목을 전종목 디렉토리에서 찾지 못했습니다."

    detail_news = {}
    if open_id and ":" in open_id:
        d_mkt, d_tk = open_id.split(":", 1)
        detail_news[d_tk] = fetch_kr_news_and_disclosures(d_tk) if d_mkt == "KR" else fetch_us_news(d_tk)

    kr_stocks_list, us_stocks_list = list(store["KR"].values()), list(store["US"].values())
    payload_json = json.dumps({
        "KR": {"ok": True, "source": f"국내 전종목 스캐너 ({len(kr_stocks_list):,} / {len(kr_dir):,}개)", "fetchedAt": store["updatedAt"], "verifiedDb": {"updatedAt": store["updatedAt"], "stocks": kr_stocks_list}},
        "US": {"ok": True, "source": f"미국 전종목 스캐너 ({len(us_stocks_list):,} / {len(us_dir):,}개)", "fetchedAt": store["updatedAt"], "verifiedDb": {"updatedAt": store["updatedAt"], "stocks": us_stocks_list}},
        "DIR": kr_dir + us_dir, "DETAIL_NEWS": detail_news,
        "SCAN_STATUS": {"running": store["running"], "krDone": len(kr_stocks_list), "krTotal": len(kr_dir), "usDone": len(us_stocks_list), "usTotal": len(us_dir)},
        "UPDATED_AT": store["updatedAt"], "OPEN": open_id, "LOOKUP_WARN": lookup_warn, "GEMINI_KEY": gemini_api_key
    }, ensure_ascii=False).replace("</", "<\\/")


    full_html = render_screen(payload_json, len(kr_stocks_list), len(kr_dir), len(us_dir))

    components.html(full_html, height=1000, scrolling=False)

except Exception as e:
    st.error("앱 실행 중 오류가 발생했습니다. 아래 상세 로그를 확인해 주세요.")
    st.code(traceback.format_exc())
