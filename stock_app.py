"""
A股个股深度分析仪表盘（修复版）
数据来源：akshare（东方财富等）
运行方式：streamlit run stock_app.py
"""

import streamlit as st
import akshare as ak
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import datetime
import time

st.set_page_config(page_title="A股深度分析", layout="wide")
st.title("📊 A股个股深度分析仪表盘")

# ---------- 带重试的数据获取函数 ----------
def safe_fetch(func, name, max_retries=3, sleep_sec=2):
    """安全获取数据，失败时重试"""
    for attempt in range(max_retries):
        try:
            result = func()
            if result is not None and not (isinstance(result, pd.DataFrame) and result.empty):
                return result
        except Exception as e:
            st.warning(f"⏳ {name} 第{attempt+1}次获取失败，重试中... ({str(e)[:50]})")
            time.sleep(sleep_sec)
    return None

@st.cache_data(ttl=3600)
def get_stock_info(symbol: str):
    """获取股票基本信息"""
    if symbol.startswith("6"):
        code = f"{symbol}.SH"
    else:
        code = f"{symbol}.SZ"
    info = ak.stock_individual_info_em(symbol=symbol)
    info_dict = dict(zip(info["item"], info["value"]))
    return info_dict, code

@st.cache_data(ttl=3600)
def get_financial_abstract(symbol: str):
    """获取主要财务摘要"""
    df = ak.stock_financial_abstract_ths(symbol=symbol, indicator="按年度")
    if df.empty:
        return None
    df = df.set_index("报告期").T
    df.index = pd.to_datetime(df.index, format="%Y")
    return df

@st.cache_data(ttl=3600)
def get_hist_data(symbol: str, period: str = "monthly"):
    """获取历史行情数据"""
    start_date = "20100101"
    end_date = datetime.date.today().strftime("%Y%m%d")
    if period == "daily":
        df = ak.stock_zh_a_hist(symbol=symbol, period="daily",
                                start_date=start_date, end_date=end_date, adjust="qfq")
    else:
        df = ak.stock_zh_a_hist(symbol=symbol, period="monthly",
                                start_date=start_date, end_date=end_date, adjust="qfq")
    if df.empty:
        return None
    df["日期"] = pd.to_datetime(df["日期"])
    df = df.sort_values("日期").reset_index(drop=True)
    return df

# ---------- 侧边栏输入 ----------
st.sidebar.header("📌 输入股票代码")
code_input = st.sidebar.text_input("6位数字代码（如 600519）", value="600519")

if not code_input.isdigit() or len(code_input) != 6:
    st.warning("请输入正确的6位数字股票代码")
    st.stop()

st.sidebar.info("⏳ 正在获取数据，请稍候...")

# 获取数据
info = safe_fetch(lambda: get_stock_info(code_input), "基本信息")
if info is None:
    st.error("❌ 获取股票信息失败，请检查代码是否正确，或稍后重试")
    st.stop()

info_dict, full_code = info
stock_name = info_dict.get("股票简称", code_input)
st.sidebar.success(f"当前分析：{stock_name} ({code_input})")

fin_df = safe_fetch(lambda: get_financial_abstract(code_input), "财务摘要")
if fin_df is None:
    st.error("❌ 未获取到财务数据，可能数据源暂时不可用，请稍后重试")
    st.stop()

daily_df = safe_fetch(lambda: get_hist_data(code_input, "daily"), "日线行情")
monthly_df = safe_fetch(lambda: get_hist_data(code_input, "monthly"), "月线行情")

if monthly_df is None or monthly_df.empty:
    st.error("❌ 未获取到行情数据")
    st.stop()

# ---------- 处理财务指标 ----------
indicator_map = {
    "净资产收益率(ROE)": "ROE(%)",
    "毛利率": "毛利率(%)",
    "净利率": "净利率(%)",
    "营业收入同比增长率": "营收增速(%)",
    "归属母公司净利润同比增长率": "净利润增速(%)",
    "经营活动现金流量净额/营业收入": "经营现金流/营收",
}

fin_data = {}
for cn_name, key in indicator_map.items():
    if cn_name in fin_df.columns:
        vals = fin_df[cn_name].dropna()
        fin_data[key] = vals
    else:
        fin_data[key] = pd.Series(dtype=float)

fin_summary = pd.DataFrame(fin_data)
fin_summary.index.name = "年份"

# ---------- 估值历史分位 ----------
if daily_df is not None and not daily_df.empty:
    pe_col = None
    for col in ["市盈率-动态", "市盈率"]:
        if col in daily_df.columns:
            pe_col = col
            break
    pb_col = "市净率" if "市净率" in daily_df.columns else None

    def compute_percentile(series):
        valid = series.dropna()
        if len(valid) < 12:
            return None
        current = valid.iloc[-1]
        percentile = (valid < current).sum() / len(valid) * 100
        return current, percentile

    pe_info = compute_percentile(daily_df[pe_col]) if pe_col else None
    pb_info = compute_percentile(daily_df[pb_col]) if pb_col else None
else:
    pe_info = None
    pb_info = None

# 经营现金流
ocf_ratio = fin_summary["经营现金流/营收"].dropna() if "经营现金流/营收" in fin_summary.columns else pd.Series()
latest_ocf = ocf_ratio.iloc[-1] if len(ocf_ratio) > 0 else None

# ========== 可视化 ==========
st.success("✅ 数据加载完成！")
tab1, tab2, tab3 = st.tabs(["📈 长期业绩与回报", "💰 估值与盈利质量", "📊 行情走势"])

with tab1:
    st.subheader("核心财务指标趋势")
    cols_to_plot = [c for c in ["ROE(%)", "毛利率(%)", "净利率(%)", "营收增速(%)", "净利润增速(%)"] if c in fin_summary.columns]
    if not cols_to_plot:
        st.warning("未找到财务指标")
    else:
        fig = make_subplots(rows=len(cols_to_plot), cols=1, shared_xaxes=True,
                            vertical_spacing=0.05, subplot_titles=cols_to_plot)
        for i, col in enumerate(cols_to_plot):
            y = fin_summary[col].astype(float)
            x = fin_summary.index
            fig.add_trace(
                go.Bar(x=x, y=y, name=col, marker_color='steelblue'),
                row=i+1, col=1
            )
            if col == "ROE(%)":
                fig.add_hline(y=15, line_dash="dash", line_color="red", row=i+1, col=1,
                              annotation_text="15%")
        fig.update_layout(height=300 * len(cols_to_plot), showlegend=False,
                          title_text="财务指标年度变化")
        st.plotly_chart(fig, use_container_width=True)
    st.caption("ROE > 15% 是优质公司的常用筛选标准。毛利率、净利率稳定或提升为佳。")

with tab2:
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("估值温度计 (历史分位)")
        if pe_info:
            pe_val, pe_pct = pe_info
            st.metric("当前市盈率", f"{pe_val:.2f}", f"{pe_pct:.0f}%分位")
            st.progress(min(pe_pct / 100, 1.0))
            st.caption("分位数越低，估值越低于历史水平。")
        else:
            st.write("暂无PE数据")
        if pb_info:
            pb_val, pb_pct = pb_info
            st.metric("当前市净率", f"{pb_val:.2f}", f"{pb_pct:.0f}%分位")
            st.progress(min(pb_pct / 100, 1.0))
    with col2:
        st.subheader("盈利质量")
        if latest_ocf is not None:
            st.metric("经营现金流 / 营业收入", f"{latest_ocf:.2f}")
            if latest_ocf > 0.1:
                st.success("现金流充裕，利润含金量高")
            elif latest_ocf > 0:
                st.info("现金流为正，但占比偏低")
            else:
                st.error("现金流为负，警惕利润虚增")
        else:
            st.write("暂无经营现金流数据")

with tab3:
    st.subheader("历史行情（前复权）")
    if daily_df is not None and not daily_df.empty:
        plot_df = daily_df.tail(250)
        fig = make_subplots(rows=2, cols=1, shared_xaxes=True,
                            vertical_spacing=0.02, row_heights=[0.7, 0.3])
        candlestick = go.Candlestick(
            x=plot_df["日期"], open=plot_df["开盘"],
            high=plot_df["最高"], low=plot_df["最低"],
            close=plot_df["收盘"], name="日K线"
        )
        fig.add_trace(candlestick, row=1, col=1)
        colors = ['red' if row['收盘'] >= row['开盘'] else 'green' for _, row in plot_df.iterrows()]
        fig.add_trace(
            go.Bar(x=plot_df["日期"], y=plot_df["成交量"], marker_color=colors, name="成交量"),
            row=2, col=1
        )
        fig.update_layout(title=f"{stock_name} 近一年日K线", xaxis_rangeslider_visible=False, height=600)
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.warning("暂无日线数据")

    st.subheader("均线位置（月线）")
    if monthly_df is not None and not monthly_df.empty:
        month_df = monthly_df.copy()
        month_df.set_index("日期", inplace=True)
        month_df["MA20"] = month_df["收盘"].rolling(window=20).mean()
        latest = month_df.iloc[-1]
        if not pd.isna(latest["MA20"]):
            pos = "上方" if latest["收盘"] > latest["MA20"] else "下方"
            st.write(f"当前月线收盘处于 **20月均线{pos}** 。20月均线常被用作长期牛熊分界线。")
        else:
            st.write("数据不足，无法计算20月均线")
    else:
        st.warning("暂无月线数据")

st.markdown("---")
st.caption("本工具仅作教学演示，数据来自公开接口，不构成投资建议。请在投资前独立判断。")
