"""
A股个股深度分析仪表盘（稳定版 v4）
绕过实时接口，直接从历史数据提取信息
"""

import streamlit as st
import akshare as ak
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import datetime
import ssl

ssl._create_default_https_context = ssl._create_unverified_context

st.set_page_config(page_title="A股深度分析", layout="wide")
st.title("📊 A股个股深度分析仪表盘")

# ---------- 数据获取函数 ----------
@st.cache_data(ttl=3600)
def get_stock_name(symbol: str):
    """从历史数据获取股票名称"""
    try:
        # 只取最近一条日线数据来获取名称
        end_date = datetime.date.today().strftime("%Y%m%d")
        start_date = (datetime.date.today() - datetime.timedelta(days=10)).strftime("%Y%m%d")
        df = ak.stock_zh_a_hist(symbol=symbol, period="daily",
                                start_date=start_date, end_date=end_date, adjust="qfq")
        if df is not None and not df.empty and "股票名称" in df.columns:
            return df["股票名称"].iloc[-1]
        # 如果历史数据没有名称，尝试从 stock_info 获取
        info = ak.stock_individual_info_em(symbol=symbol)
        if info is not None and not info.empty:
            info_dict = dict(zip(info["item"], info["value"]))
            return info_dict.get("股票简称", symbol)
    except:
        pass
    return None

@st.cache_data(ttl=3600)
def get_financial_data(symbol: str):
    """获取财务数据"""
    try:
        df = ak.stock_financial_abstract_ths(symbol=symbol, indicator="按年度")
        if df is None or df.empty:
            return None
        df = df.set_index("报告期").T
        df.index = pd.to_datetime(df.index, format="%Y")
        return df
    except:
        return None

@st.cache_data(ttl=1800)
def get_hist_data(symbol: str, period: str = "monthly"):
    """获取历史行情"""
    start_date = "20150101"
    end_date = datetime.date.today().strftime("%Y%m%d")
    try:
        df = ak.stock_zh_a_hist(symbol=symbol, period=period,
                                start_date=start_date, end_date=end_date, adjust="qfq")
        if df is None or df.empty:
            return None
        df["日期"] = pd.to_datetime(df["日期"])
        df = df.sort_values("日期").reset_index(drop=True)
        return df
    except:
        return None

# ---------- 侧边栏 ----------
st.sidebar.header("📌 输入股票代码")
code_input = st.sidebar.text_input("6位数字代码（如 600519）", value="600519")

if not code_input.isdigit() or len(code_input) != 6:
    st.warning("请输入正确的6位数字股票代码")
    st.stop()

st.sidebar.info("⏳ 正在获取数据...")

# 获取股票名称
stock_name = get_stock_name(code_input)

# 获取行情数据
daily_df = get_hist_data(code_input, "daily")
monthly_df = get_hist_data(code_input, "monthly")

# 如果连行情数据都获取不到，才报错
if daily_df is None and monthly_df is None:
    st.error("❌ 未找到该股票或数据源暂时不可用。请确认代码正确，或过几分钟再试。")
    st.info("💡 测试用代码：600519（贵州茅台）、000858（五粮液）、300750（宁德时代）")
    st.stop()

# 如果行情有数据但名称获取失败，用代码代替
if stock_name is None:
    stock_name = code_input

st.sidebar.success(f"当前分析：{stock_name} ({code_input})")

# 获取财务数据（不阻塞）
fin_df = get_financial_data(code_input)

# ---------- 处理财务指标 ----------
fin_summary = None
if fin_df is not None:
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

# ---------- 估值分位 ----------
pe_info = None
pb_info = None

if monthly_df is not None and not monthly_df.empty:
    pe_col = None
    for col in ["市盈率-动态", "市盈率"]:
        if col in monthly_df.columns:
            pe_col = col
            break
    pb_col = "市净率" if "市净率" in monthly_df.columns else None

    def compute_percentile(series):
        valid = series.dropna()
        if len(valid) < 12:
            return None
        current = valid.iloc[-1]
        percentile = (valid < current).sum() / len(valid) * 100
        return current, percentile

    if pe_col:
        try:
            pe_info = compute_percentile(monthly_df[pe_col])
        except:
            pass
    if pb_col:
        try:
            pb_info = compute_percentile(monthly_df[pb_col])
        except:
            pass

# 现金流
latest_ocf = None
if fin_summary is not None and "经营现金流/营收" in fin_summary.columns:
    ocf_ratio = fin_summary["经营现金流/营收"].dropna()
    if len(ocf_ratio) > 0:
        latest_ocf = ocf_ratio.iloc[-1]

# ========== 可视化 ==========
st.success("✅ 数据加载完成！")

tab1, tab2, tab3 = st.tabs(["📈 长期业绩", "💰 估值与质量", "📊 行情走势"])

with tab1:
    if fin_summary is not None:
        st.subheader("核心财务指标趋势")
        cols_to_plot = [c for c in ["ROE(%)", "毛利率(%)", "净利率(%)", "营收增速(%)", "净利润增速(%)"]
                       if c in fin_summary.columns]
        if cols_to_plot:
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
        else:
            st.info("暂无财务指标数据")
        st.caption("ROE > 15% 是优质公司的常用筛选标准。")
    else:
        st.info("📊 财务数据暂不可用，请查看行情走势标签页")

with tab2:
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("估值温度计")
        if pe_info:
            pe_val, pe_pct = pe_info
            st.metric("当前市盈率", f"{pe_val:.2f}", f"历史分位 {pe_pct:.0f}%")
            st.progress(min(pe_pct / 100, 1.0))
            st.caption("分位越低，估值越低于历史水平")
        else:
            st.write("暂无PE数据")
        if pb_info:
            pb_val, pb_pct = pb_info
            st.metric("当前市净率", f"{pb_val:.2f}", f"历史分位 {pb_pct:.0f}%")
            st.progress(min(pb_pct / 100, 1.0))
    with col2:
        st.subheader("盈利质量")
        if latest_ocf is not None:
            st.metric("经营现金流/营收", f"{latest_ocf:.2f}")
            if latest_ocf > 0.1:
                st.success("现金流充裕 ✅")
            elif latest_ocf > 0:
                st.info("现金流为正")
            else:
                st.error("现金流为负 ⚠️")
        else:
            st.write("暂无现金流数据")

with tab3:
    st.subheader("历史行情（前复权）")
    if daily_df is not None and not daily_df.empty:
        plot_df = daily_df.tail(250)
        fig = make_subplots(rows=2, cols=1, shared_xaxes=True,
                            vertical_spacing=0.02, row_heights=[0.7, 0.3])
        fig.add_trace(
            go.Candlestick(
                x=plot_df["日期"], open=plot_df["开盘"],
                high=plot_df["最高"], low=plot_df["最低"],
                close=plot_df["收盘"], name="日K线"
            ), row=1, col=1
        )
        colors = ['red' if row['收盘'] >= row['开盘'] else 'green' for _, row in plot_df.iterrows()]
        fig.add_trace(
            go.Bar(x=plot_df["日期"], y=plot_df["成交量"], marker_color=colors, name="成交量"),
            row=2, col=1
        )
        fig.update_layout(title=f"{stock_name} 近一年日K线", xaxis_rangeslider_visible=False, height=600)
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.warning("暂无日线数据")

    if monthly_df is not None and not monthly_df.empty:
        st.subheader("均线位置")
        month_df = monthly_df.copy()
        month_df.set_index("日期", inplace=True)
        month_df["MA20"] = month_df["收盘"].rolling(window=20).mean()
        latest = month_df.iloc[-1]
        if not pd.isna(latest["MA20"]):
            pos = "上方" if latest["收盘"] > latest["MA20"] else "下方"
            st.write(f"当前月线收盘处于 **20月均线{pos}**。20月均线常作为长期牛熊分界线。")

st.markdown("---")
st.caption("本工具仅作教学演示，数据来自公开接口，不构成投资建议。")
