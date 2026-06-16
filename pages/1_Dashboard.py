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
# Safe summation in case the dataframe is empty
today_pnl = df_trades[df_trades['date'] == today_str]['pnl'].sum() if not df_trades.empty else 0.0

c1, c2, c3 = st.columns(3)
c1.metric("🎯 Today's Goal", f"₹{daily_goal_dynamic}")
c2.metric("💰 Today's P/L", f"₹{today_pnl:,.2f}", delta=today_pnl)

if today_pnl >= daily_goal_dynamic: c3.success("GOAL HIT! 🚀")
elif today_pnl > 0: c3.warning("In Profit 🐢")
else: c3.info("Stay Disciplined 🛡️")

st.markdown("---")

# GRAPH
st.subheader("Performance Graph")
# Changed the radio button label to reflect the new logic
view_mode = st.radio("View", ["Last 30 Days", "All Time"], horizontal=True)
df_equity = get_equity_curve_data()

if not df_equity.empty:
    # Create base figure
    fig = px.line(df_equity, x='date', y='equity', markers=True)
    fig.update_traces(line_color='#00f2ff', line_width=3, name="Actual Equity")

# --- MODIFIED CODE: ROLLING 30-DAY GOAL LINES & VIEWPORT ---
    if view_mode == "Last 30 Days":
        today = datetime.date.today()
        
        # 1. Calculate 30-Day Target (Dynamic Rolling Anchor)
        # Using timedelta to shift the vector exactly 30 days backward
        start_30_days_ago = pd.Timestamp(today - datetime.timedelta(days=30))
        
        mask_m = df_equity['date'] <= start_30_days_ago
        if mask_m.any():
            start_month_equity = df_equity.loc[mask_m.index[-1], 'equity']
        else:
            # Fallback if less than 30 days of trading history exists
            start_month_equity = df_equity.iloc[0]['equity']
        
        m_target_level = start_month_equity + monthly_goal_fixed
        
        fig.add_hline(y=m_target_level, line_dash="dash", line_color="#ab47bc", 
                      annotation_text=f"30-Day Target (₹{int(m_target_level)})", 
                      annotation_position="top left")

        # 2. Calculate Weekly Target (Remains static from Monday)
        start_week_date = pd.Timestamp(today - datetime.timedelta(days=today.weekday()))
        mask_w = df_equity['date'] <= start_week_date
        if mask_w.any():
            start_week_equity = df_equity.loc[mask_w.index[-1], 'equity']
        else:
            start_week_equity = df_equity.iloc[0]['equity']

        w_target_level = start_week_equity + weekly_goal_fixed

        fig.add_hline(y=w_target_level, line_dash="dash", line_color="#ffa726", 
                      annotation_text=f"Weekly Goal Target (₹{int(w_target_level)})", 
                      annotation_position="bottom left")

        # 3. PROJECTION LINE LOGIC (Refactored for Rolling View)
        last_actual_date = df_equity.iloc[-1]['date']
        last_actual_equity = df_equity.iloc[-1]['equity']
        
        # Start projection from the day AFTER the last trade
        start_proj = last_actual_date + datetime.timedelta(days=1)
        # Shift the end vector 10 calendar days forward (approx 7 business days)
        end_proj = start_proj + datetime.timedelta(days=10) 
        
        # Generate strict business day frequencies (bdate_range)
        future_dates = pd.bdate_range(start=start_proj, end=end_proj)
        
        if not future_dates.empty:
            # Compute expected equity array sequentially
            projected_values = [last_actual_equity + (daily_goal_dynamic * (i+1)) for i in range(len(future_dates))]
            
            # Anchor the arrays to the last known coordinate point to ensure trace continuity
            proj_dates = [last_actual_date] + future_dates.tolist()
            proj_vals = [last_actual_equity] + projected_values
            
            fig.add_trace(go.Scatter(
                x=proj_dates, 
                y=proj_vals, 
                mode='lines', 
                name='Expected Trajectory',
                line=dict(color='gray', width=2, dash='dash')
            ))

        # 4. Set X-Axis Range
        # Clips the render window to [T-30, Last Trade + 10 Days]
        fig.update_xaxes(range=[start_30_days_ago, end_proj])
        
    fig.update_layout(
        height=500,
        plot_bgcolor='rgba(0,0,0,0)',
        paper_bgcolor='rgba(0,0,0,0)',
        xaxis=dict(
            showgrid=False, 
            title=None,
            # THIS COMMAND HIDES WEEKENDS (Filters out Saturday/Sunday gaps in the sequence)
            rangebreaks=[dict(bounds=["sat", "mon"])] 
        ),
        yaxis=dict(showgrid=True, gridcolor='#333'),
        font=dict(color="#eee"),
        legend=dict(orientation="h", y=1.1)
    )
    st.plotly_chart(fig, use_container_width=True)
else:
    st.info("No data yet.")
