import streamlit as st
import pandas as pd
import datetime
import plotly.express as px
import plotly.graph_objects as go
from utils import render_sidebar, get_equity_curve_data

st.set_page_config(page_title="Dashboard", layout="wide")

sidebar_data = render_sidebar()

df_trades = sidebar_data["df_trades"]
rank = sidebar_data["rank"]
daily_goal_dynamic = sidebar_data["daily_goal_dynamic"]
monthly_goal_fixed = sidebar_data["monthly_goal_fixed"]
weekly_goal_fixed = sidebar_data["weekly_goal_fixed"]


st.title(f"Dashboard ({rank})")

today_str = datetime.date.today().strftime("%Y-%m-%d")
today_pnl = df_trades[df_trades['date'] == today_str]['pnl'].sum()

c1, c2, c3 = st.columns(3)
c1.metric("🎯 Today's Goal", f"₹{daily_goal_dynamic}")
c2.metric("💰 Today's P/L", f"₹{today_pnl:,.2f}", delta=today_pnl)

if today_pnl >= daily_goal_dynamic: c3.success("GOAL HIT! 🚀")
elif today_pnl > 0: c3.warning("In Profit 🐢")
else: c3.info("Stay Disciplined 🛡️")

st.markdown("---")

# GRAPH
st.subheader("Performance Graph")
view_mode = st.radio("View", ["Current Month", "All Time"], horizontal=True)
df_equity = get_equity_curve_data()

if not df_equity.empty:
    # Create base figure
    fig = px.line(df_equity, x='date', y='equity', markers=True)
    fig.update_traces(line_color='#00f2ff', line_width=3, name="Actual Equity")
# --- NEW CODE: STATIC GOAL LINES ---
    if view_mode == "Current Month":
        today = datetime.date.today()
        
        # 1. Calculate Monthly Target (Static from 1st of Month)
        start_month_date = pd.Timestamp(today.replace(day=1))
        # Find equity on or before the 1st
        mask_m = df_equity['date'] <= start_month_date
        if mask_m.any():
            start_month_equity = df_equity.loc[mask_m.index[-1], 'equity']
        else:
            # If you started trading mid-month, use first available data
            start_month_equity = df_equity.iloc[0]['equity']
        
        m_target_level = start_month_equity + monthly_goal_fixed
        
        fig.add_hline(y=m_target_level, line_dash="dash", line_color="#ab47bc", # Purple
                      annotation_text=f"Monthly Goal Target (₹{int(m_target_level)})", 
                      annotation_position="top left")

        # 2. Calculate Weekly Target (Static from Monday)
        start_week_date = pd.Timestamp(today - datetime.timedelta(days=today.weekday()))
        mask_w = df_equity['date'] <= start_week_date
        if mask_w.any():
            start_week_equity = df_equity.loc[mask_w.index[-1], 'equity']
        else:
            start_week_equity = df_equity.iloc[0]['equity']

        w_target_level = start_week_equity + weekly_goal_fixed

        fig.add_hline(y=w_target_level, line_dash="dash", line_color="#ffa726", # Orange
                      annotation_text=f"Weekly Goal Target (₹{int(w_target_level)})", 
                      annotation_position="bottom left")
    # PROJECTION LINE LOGIC
    if view_mode == "Current Month":
        today = datetime.date.today()
        last_actual_date = df_equity.iloc[-1]['date']
        last_actual_equity = df_equity.iloc[-1]['equity']
        
        # Find end of month
        next_month = today.replace(day=28) + datetime.timedelta(days=4)
        end_of_month = next_month - datetime.timedelta(days=next_month.day)
        
        # 2. Start projection from the day AFTER the last trade
        start_proj = last_actual_date + datetime.timedelta(days=1)
        future_dates = pd.bdate_range(start=start_proj, end=end_of_month)
        
        if not future_dates.empty:
            # Calculate projected growth
            projected_values = [last_actual_equity + (daily_goal_dynamic * (i+1)) for i in range(len(future_dates))]
            
            # 3. Anchor the line exactly at the last actual point
            proj_dates = [last_actual_date] + future_dates.tolist()
            proj_vals = [last_actual_equity] + projected_values
            
            fig.add_trace(go.Scatter(
                x=proj_dates, 
                y=proj_vals, 
                mode='lines', 
                name='Expected (If Goal Hit)',
                line=dict(color='gray', width=2, dash='dash')
            ))

        # Set X-Axis Range
        start_view = today.replace(day=1)
        fig.update_xaxes(range=[start_view, end_of_month])
        
    fig.update_layout(
        height=500,
        plot_bgcolor='rgba(0,0,0,0)',
        paper_bgcolor='rgba(0,0,0,0)',
        xaxis=dict(
            showgrid=False, 
            title=None,
            # THIS COMMAND HIDES WEEKENDS
            rangebreaks=[dict(bounds=["sat", "mon"])] 
        ),
        yaxis=dict(showgrid=True, gridcolor='#333'),
        font=dict(color="#eee"),
        legend=dict(orientation="h", y=1.1)
    )
    st.plotly_chart(fig, use_container_width=True)
else:
    st.info("No data yet.")