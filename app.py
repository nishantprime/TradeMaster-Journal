import streamlit as st
import pandas as pd
from utils import (
    render_sidebar, fetch_data, run_query, 
    calculate_positive_streak, check_and_promote_goal, goal_dialog
)

st.set_page_config(page_title="Player Profile", layout="wide")

# 1. Render Sidebar & Get Data
sd = render_sidebar()
df_trades = sd["df_trades"]
balance = sd["balance"]
total_pnl = sd["total_pnl"]

# Calculate week/month PnL for progress tracking
now = pd.Timestamp.now()
cur_w = 0.0
cur_m = 0.0
if not df_trades.empty:
    df_t = df_trades.copy()
    df_t['date'] = pd.to_datetime(df_t['date'])
    cur_w = df_t[df_t['date'].dt.isocalendar().week == now.week]['pnl'].sum()
    cur_m = df_t[df_t['date'].dt.month == now.month]['pnl'].sum()

# Clamp progress for the progress bars between 0.0 and 1.0
prog_w = max(0.0, min(cur_w / sd["weekly_goal_fixed"], 1.0)) if sd["weekly_goal_fixed"] > 0 else 0
prog_m = max(0.0, min(cur_m / sd["monthly_goal_fixed"], 1.0)) if sd["monthly_goal_fixed"] > 0 else 0

# --- HERO SECTION: RANK ---
st.title("Player Profile 🎮")
st.markdown(f"## {sd['rank']}")

if sd['next_rank'] != "None":
    st.progress(sd['progress'])
    st.caption(f"**Next Rank:** {sd['next_rank']} (Need ₹{sd['next_thresh'] - total_pnl:,.0f} more profit)")

st.markdown("---")

# --- ROW 1: CORE STATS ---
c1, c2, c3 = st.columns(3)

with c1:
    pos_streak = calculate_positive_streak(df_trades)
    st.metric("🔥 Positive Streak", f"{pos_streak} Days")

with c2:
    st.metric("🗓️ Weekly Target", f"₹{cur_w:,.0f} / ₹{sd['weekly_goal_fixed']}")
    st.progress(prog_w)

with c3:
    st.metric("📅 Monthly Target", f"₹{cur_m:,.0f} / ₹{sd['monthly_goal_fixed']}")
    st.progress(prog_m)

st.markdown("---")

# --- ROW 2: QUESTS & ACTIVITY ---
col_left, col_right = st.columns([1.5, 1])

with col_left:
    st.subheader("🎯 Active Quests")
    active_goals = fetch_data("SELECT id, reason, target_amount, start_amount FROM custom_goals WHERE status = 'ACTIVE' LIMIT 3")

    if not active_goals:
        st.info("No active quests right now.")
    else:
        for goal in active_goals:
            g_id, g_reason, g_target, g_start = goal
            if g_start is None: g_start = 0.0

            total_needed = g_target - g_start
            made_so_far = balance - g_start
            prog = max(0.0, min(made_so_far / total_needed, 1.0)) if total_needed > 0 else 0

            # Quest Card UI
            with st.container(border=True):
                qc1, qc2 = st.columns([5, 1])
                qc1.markdown(f"**{g_reason}**")
                qc1.caption(f"Progress: ₹{max(0, made_so_far):.0f} / ₹{total_needed:.0f}")
                
                if qc2.button("✖ Cancel", key=f"cancel_{g_id}", help="Abandon Quest"):
                    run_query("UPDATE custom_goals SET status = 'CANCELLED' WHERE id = ?", (g_id,))
                    check_and_promote_goal()
                    st.rerun()

                st.progress(prog)

                if balance >= g_target:
                    if st.button("🎉 Claim Reward", key=f"claim_{g_id}", use_container_width=True):
                        run_query("UPDATE custom_goals SET status = 'COMPLETED' WHERE id = ?", (g_id,))
                        check_and_promote_goal()
                        st.rerun()

    # Backlog info below the active quests
    queued_res = fetch_data("SELECT COUNT(*) FROM custom_goals WHERE status = 'QUEUED'")
    queued_count = queued_res[0][0]
    
    col_btn1, col_btn2 = st.columns([1,1])
    with col_btn1:
        if st.button("➕ Add New Quest"):
            goal_dialog()
    with col_btn2:
        if queued_count > 0:
            st.caption(f"🗃️ **Backlog:** {queued_count} quest(s) waiting in queue.")

with col_right:
    st.subheader("⚡ Recent Actions")
    
    # Fetch latest 3 events across both trades and wallet history
    recent_query = """
        SELECT date, 'Trade' as type, symbol as label, pnl as amount FROM trades 
        UNION ALL 
        SELECT date, type, 'Wallet Activity' as label, amount FROM balance_history 
        ORDER BY date DESC LIMIT 4
    """
    recent_events = fetch_data(recent_query)
    
    if not recent_events:
        st.info("No recent activity.")
    else:
        for event in recent_events:
            e_date, e_type, e_label, e_amount = event
            
            # Formatting the visual feed
            if e_type == "Trade":
                color = "🟢" if e_amount > 0 else "🔴"
                st.markdown(f"{color} **{e_label}**  \n`{e_date}` | P/L: ₹{e_amount:,.2f}")
            elif e_type == "Deposit":
                st.markdown(f"🏦 **Deposit**  \n`{e_date}` | +₹{e_amount:,.2f}")
            elif e_type == "Withdrawal":
                st.markdown(f"💳 **Withdrawal**  \n`{e_date}` | -₹{abs(e_amount):,.2f}")
            st.divider()