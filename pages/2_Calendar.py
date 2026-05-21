import streamlit as st
import pandas as pd
from streamlit_calendar import calendar
from utils import render_sidebar, fetch_df

st.set_page_config(page_title="Calendar", layout="wide")

sidebar_data = render_sidebar()

df_trades = sidebar_data["df_trades"]
weekly_goal_fixed = sidebar_data["weekly_goal_fixed"]
monthly_goal_fixed = sidebar_data["monthly_goal_fixed"]

# Calculate Actuals
now = pd.Timestamp.now()
if not df_trades.empty:
    df_t = df_trades.copy()
    df_t['date'] = pd.to_datetime(df_t['date'])
    cur_w = df_t[df_t['date'].dt.isocalendar().week == now.week]['pnl'].sum()
    cur_m = df_t[df_t['date'].dt.month == now.month]['pnl'].sum()
else:
    cur_w, cur_m = 0, 0

# METRICS: Use Fixed Goals
c1, c2 = st.columns(2)
c1.metric("🗓️ Weekly P/L", f"₹{cur_w:,.2f}", f"Target: ₹{weekly_goal_fixed}")
c2.metric("📅 Monthly P/L", f"₹{cur_m:,.2f}", f"Target: ₹{monthly_goal_fixed}")

st.markdown("---")

# CALENDAR WIDGET
df_cal = fetch_df("SELECT date, sum(pnl) as daily_pnl FROM trades GROUP BY date")
events = []

if not df_cal.empty:
    mx = df_cal['daily_pnl'].max()
    mn = df_cal['daily_pnl'].min()
    
    def get_color(v, mx, mn):
        if v == 0: return "#333"
        if v > 0: return f"#00{int(50+(205*(min(v/mx,1)))):02x}00"
        return f"#{int(50+(205*(min(abs(v)/abs(mn),1)))):02x}0000"
    for _, row in df_cal.iterrows():
        p = row['daily_pnl']
        evt_color = get_color(p, mx, mn)
        events.append({"start": row['date'], "display": "background", "backgroundColor": evt_color})
        events.append({"title": f"₹{int(p)}", "start": row['date'], "allDay": True, "backgroundColor": "transparent", "borderColor": "transparent", "textColor": "#fff"})

calendar(events=events, options={
    "initialView": "dayGridMonth",
    "headerToolbar": {"left": "prev,next today", "center": "title", "right": "dayGridMonth,dayGridWeek"},
    "height": 650, "weekends": False
})
