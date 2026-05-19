import streamlit as st
import pandas as pd
import sqlite3
import datetime
import plotly.express as px
import plotly.graph_objects as go # Added for the secondary line
from streamlit_calendar import calendar

# --- CONFIGURATION ---
st.set_page_config(page_title="Gamified Trading Journal", layout="wide")

# --- DATABASE SETUP ---
conn = sqlite3.connect('trading_journal.db', check_same_thread=False)
c = conn.cursor()

c.execute('''CREATE TABLE IF NOT EXISTS trades 
             (date TEXT, symbol TEXT, pnl REAL, notes TEXT)''')
c.execute('''CREATE TABLE IF NOT EXISTS balance_history 
             (date TEXT, type TEXT, amount REAL)''')
# NEW: Table to store fixed goals
c.execute('''CREATE TABLE IF NOT EXISTS goals 
             (period_start TEXT, period_type TEXT, target_amount REAL, 
              PRIMARY KEY (period_start, period_type))''')

# --- NEW: Custom Rewards Table ---
c.execute('''CREATE TABLE IF NOT EXISTS custom_goals 
             (id INTEGER PRIMARY KEY AUTOINCREMENT, 
              date_created TEXT, 
              reason TEXT, 
              target_amount REAL,
              start_amount REAL, 
              status TEXT)''') # status: 'ACTIVE' or 'COMPLETED'
conn.commit()

# --- HELPER FUNCTIONS ---

def calculate_positive_streak(df_trades):
    if df_trades.empty: return 0
    # Group by date to check daily net outcome
    daily = df_trades.groupby('date')['pnl'].sum().sort_index(ascending=False)
    
    streak = 0
    for pnl in daily:
        if pnl > 0: 
            streak += 1
        else: 
            break
    return streak

def get_current_balance():
    c.execute("SELECT SUM(amount) FROM balance_history")
    deposits = c.fetchone()[0] or 0.0
    c.execute("SELECT SUM(pnl) FROM trades")
    pnl = c.fetchone()[0] or 0.0
    return deposits + pnl

def get_smart_daily_goal(balance, df_trades):
    # Base = 1% of Balance
    base = balance * 0.01
    multiplier = 1.5
    
    # Check if last recorded trading day was Green
    if not df_trades.empty:
        last_day_pnl = df_trades.groupby('date')['pnl'].sum().sort_index(ascending=False).iloc[0]
        if last_day_pnl > 0:
            multiplier = 2 # Boost if yesterday was a win
            
    return round(base * multiplier, -1)
    
def manage_goals(balance, df_trades):
    today = datetime.date.today()
    start_week = (today - datetime.timedelta(days=today.weekday())).strftime("%Y-%m-%d")
    start_month = today.replace(day=1).strftime("%Y-%m-%d")
    
    # Calculate today's dynamic goal
    current_daily = get_smart_daily_goal(balance, df_trades)
    
    # 1. GET/SET WEEKLY GOAL
    c.execute("SELECT target_amount FROM goals WHERE period_start = ? AND period_type = 'WEEKLY'", (start_week,))
    res_w = c.fetchone()
    
    if res_w:
        weekly_goal = res_w[0]
    else:
        weekly_goal = round(current_daily * 4, -1)
        c.execute("INSERT INTO goals VALUES (?, ?, ?)", (start_week, 'WEEKLY', weekly_goal))
        conn.commit()

    # 2. GET/SET MONTHLY GOAL
    c.execute("SELECT target_amount FROM goals WHERE period_start = ? AND period_type = 'MONTHLY'", (start_month,))
    res_m = c.fetchone()
    
    if res_m:
        monthly_goal = res_m[0]
    else:
        monthly_goal = round(current_daily * 16, -1)
        c.execute("INSERT INTO goals VALUES (?, ?, ?)", (start_month, 'MONTHLY', monthly_goal))
        conn.commit()
        
    return int(current_daily), int(weekly_goal), int(monthly_goal)

def get_equity_curve_data():
    df_bal = pd.read_sql("SELECT date, amount FROM balance_history", conn)
    df_trades = pd.read_sql("SELECT date, pnl as amount FROM trades", conn)
    
    if df_bal.empty and df_trades.empty: return pd.DataFrame()

    df_merged = pd.concat([df_bal, df_trades])
    df_merged['date'] = pd.to_datetime(df_merged['date'])
    df_merged = df_merged.sort_values('date')
    
    df_merged['equity'] = df_merged['amount'].cumsum()
    
    # Resample to fill daily gaps, THEN filter out weekends
    df_daily = df_merged.set_index('date').resample('D').last().ffill().reset_index()
    df_daily = df_daily[df_daily['date'].dt.dayofweek < 5] # < 5 means Mon(0) to Fri(4)
    
    return df_daily
def get_rank_data(total_pnl):
    # Extended Rank List with Market Terminology
    ranks = [
        ("🪦 Delisted", -100000),          # Total wipeout
        ("🩸 Margin Called", -50000),      # Owe money to broker
        ("💸 Panic Seller", -10000),       # Sold at the bottom
        ("📉 Bag Holder", -2500),          # Holding losing positions
        ("💧 Exit Liquidity", -500),       # You bought when pros sold
        ("🐣 Market Egg", 0),              # Starting fresh
        ("👀 Watchlist Watcher", 100),     # First tiny gains
        ("🐁 Odd Lot Trader", 500),        # Trading small size
        ("🥉 Retail Rookie", 1000),        # Getting the hang of it
        ("📝 Paper Hand", 2000),           # Taking profits too early
        ("💎 Diamond Hand", 3500),         # Holding winners
        ("🧠 Theta Gang", 5000),           # Advanced strategies
        ("🐂 Bull Market Rider", 7500),    # Trend following
        ("🤖 Algo Master", 10000),         # Consistent execution
        ("🕴️ Accredited Investor", 20000), # Serious capital
        ("🦅 Hedge Fund Manager", 35000),  # Managing big risk
        ("🏦 Market Maker", 50000),        # You provide the liquidity now
        ("🐋 Institutional Whale", 100000),# Moving the candles
        ("🚀 Alpha Generator", 250000),    # Beating the index massively
        ("🪐 Sovereign Wealth Fund", 1000000) # You are the market
    ]

    curr, nxt, thresh, progress = ranks[0][0], "Max", 0, 1.0
    
    for i, (r, t) in enumerate(ranks):
        if total_pnl >= t:
            curr = r
            if i+1 < len(ranks): 
                nxt, thresh = ranks[i+1]
                prev_t = t
                # Avoid division by zero if thresholds are same (unlikely here)
                denom = thresh - prev_t if thresh > prev_t else 1 
                progress = (total_pnl - prev_t) / denom
            else: 
                nxt = "None"
        else: 
            break
            
    return curr, nxt, thresh, progress

def check_and_promote_goal():
    # 1. Check how many are currently active
    with sqlite3.connect('trading_journal.db', check_same_thread=False) as conn_p:
        cursor = conn_p.cursor()
        cursor.execute("SELECT COUNT(*) FROM custom_goals WHERE status = 'ACTIVE'")
        active_count = cursor.fetchone()[0]
        
        # 2. If we have space (less than 3)
        if active_count < 3:
            # Find the oldest goal in the QUEUE
            cursor.execute("SELECT id FROM custom_goals WHERE status = 'QUEUED' ORDER BY id ASC LIMIT 1")
            next_goal = cursor.fetchone()
            
            if next_goal:
                # Promote it to ACTIVE
                goal_id = next_goal[0]
                cursor.execute("UPDATE custom_goals SET status = 'ACTIVE' WHERE id = ?", (goal_id,))
                conn_p.commit()
                return True
    return False

@st.dialog("📝 Log Trade")
def log_trade_dialog():
    # Use a fresh connection for reading symbols to avoid conflicts
    with sqlite3.connect('trading_journal.db', check_same_thread=False) as conn_read:
        cursor = conn_read.cursor()
        cursor.execute("SELECT DISTINCT symbol FROM trades")
        prev_symbols = [r[0] for r in cursor.fetchall()]

    with st.form("trade_form"):
        date = st.date_input("Date", datetime.date.today())
        c1, c2 = st.columns([1,1])
        with c1: sel = st.selectbox("Symbol", ["New"] + prev_symbols)
        with c2: typ = st.text_input("New Symbol", disabled=sel!="New")
        sym = typ if sel=="New" else sel
        pnl = st.number_input("P/L", step=50.0)
        notes = st.text_area("Notes")
        
        if st.form_submit_button("Save"):
            try:
                # SAFE WRITE CONNECTION
                with sqlite3.connect('trading_journal.db', check_same_thread=False) as conn_write:
                    conn_write.execute("INSERT INTO trades VALUES (?,?,?,?)", 
                                     (str(date), sym, pnl, notes))
                    conn_write.commit()
                st.rerun()
            except Exception as e:
                st.error(f"Error saving: {e}")

@st.dialog("💰 Wallet")
def wallet_dialog():
    with st.form("w"):
        d = st.date_input("Date")
        t = st.selectbox("Type", ["Deposit", "Withdrawal"])
        a = st.number_input("Amount", min_value=0.0)
        
        if st.form_submit_button("Process"):
            try:
                v = a if t=="Deposit" else -a
                
                # SAFE WRITE CONNECTION
                with sqlite3.connect('trading_journal.db', check_same_thread=False) as conn_wallet:
                    # 1. Log the deposit/withdrawal
                    conn_wallet.execute("INSERT INTO balance_history VALUES (?,?,?)", 
                                      (str(d), t, v))
                    
                    # 2. FIX: Shift the goalposts for Active and Queued goals
                    # Adding 'v' shifts the amounts up for deposits, and down for withdrawals
                    conn_wallet.execute("""
                        UPDATE custom_goals 
                        SET target_amount = target_amount + ?, 
                            start_amount = start_amount + ? 
                        WHERE status IN ('ACTIVE', 'QUEUED')
                    """, (v, v))
                    
                    conn_wallet.commit()
                st.rerun()
            except Exception as e:
                st.error(f"Error processing wallet: {e}")

@st.dialog("🎯 Set Custom Goal")
def goal_dialog():
    current_equity = get_current_balance()
    
    # Check current active count
    c.execute("SELECT COUNT(*) FROM custom_goals WHERE status = 'ACTIVE'")
    active_count = c.fetchone()[0]
    
    with st.form("goal_form"):
        st.write(f"Current Account Value: **₹{current_equity:,.2f}**")
        if active_count >= 3:
            st.warning(f"⚠️ You have {active_count} active goals. This new goal will be added to your **Queue**.")
        
        reason = st.text_input("Goal Name (e.g., 'Daily Target', 'Dinner Money')")
        profit_target = st.number_input("How much do you want to make? (₹)", min_value=1.0, step=50.0)
        
        # Calculate Final Target
        final_target = current_equity + profit_target
        st.caption(f"🏁 Target: **₹{final_target:,.2f}**")
        
        if st.form_submit_button("Set Goal"):
            try:
                # Determine status based on active count
                new_status = 'ACTIVE' if active_count < 3 else 'QUEUED'
                
                with sqlite3.connect('trading_journal.db', check_same_thread=False) as conn_goal:
                    conn_goal.execute("""INSERT INTO custom_goals 
                                      (date_created, reason, target_amount, start_amount, status) 
                                      VALUES (?, ?, ?, ?, ?)""", 
                                      (datetime.date.today(), reason, final_target, current_equity, new_status))
                    conn_goal.commit()
                st.rerun()
            except Exception as e:
                st.error(f"Error: {e}")

# --- SIDEBAR ---
st.sidebar.title("📈 TradeMaster")
balance = get_current_balance()
c.execute("SELECT SUM(pnl) FROM trades")
total_pnl = c.fetchone()[0] or 0.0

df_trades = pd.read_sql("SELECT * FROM trades ORDER BY date DESC", conn)

# Use new Positive Streak function
pos_streak = calculate_positive_streak(df_trades)
rank, next_rank, next_thresh, progress = get_rank_data(total_pnl)

# Retrieve Goals (pass df_trades instead of streak)
daily_goal_dynamic, weekly_goal_fixed, monthly_goal_fixed = manage_goals(balance, df_trades)

st.sidebar.metric("Account Value", f"₹{balance:,.2f}")
st.sidebar.metric("Net Profit", f"₹{total_pnl:,.2f}")
st.sidebar.metric("🔥 Positive Streak", f"{pos_streak} Days")

st.sidebar.markdown("---")
# --- CUSTOM GOAL WIDGET (Multi-Quest System) ---
st.sidebar.subheader("🎯 Active Quests")

# 1. Fetch ALL Active Goals (Limit 3 just in case)
c.execute("SELECT id, reason, target_amount, start_amount FROM custom_goals WHERE status = 'ACTIVE' LIMIT 3")
active_goals = c.fetchall()

if not active_goals:
    st.sidebar.info("No active quests.")
    if st.sidebar.button("➕ Start a Quest"):
        goal_dialog()
else:
    # Loop through each active goal
    for goal in active_goals:
        g_id, g_reason, g_target, g_start = goal
        if g_start is None: g_start = 0.0

        # Math
        total_needed = g_target - g_start
        made_so_far = balance - g_start
        prog = max(0.0, min(made_so_far / total_needed, 1.0)) if total_needed > 0 else 0

        # --- COMPACT LAYOUT ---
        # Row 1: Name + Stats (Left) | Cancel 'X' (Right)
        c1, c2 = st.sidebar.columns([5, 1])
        
        # Combine Name and Stats into one label to save vertical space
        c1.markdown(f"**{g_reason}** `₹{max(0, made_so_far):.0f}/₹{total_needed:.0f}`")
        
        # The 'X' button sits tightly on the right
        if c2.button("✖", key=f"cancel_{g_id}", help="Cancel Quest"):
            with sqlite3.connect('trading_journal.db', check_same_thread=False) as cg:
                cg.execute("UPDATE custom_goals SET status = 'CANCELLED' WHERE id = ?", (g_id,))
                cg.commit()
                check_and_promote_goal()
            st.rerun()

        # Row 2: Progress Bar (Immediately below)
        st.sidebar.progress(prog)

        # Row 3: Claim Button (Only appears if complete, otherwise hidden)
        if balance >= g_target:
            if st.sidebar.button("🎉 Claim Reward", key=f"claim_{g_id}", use_container_width=True):
                with sqlite3.connect('trading_journal.db', check_same_thread=False) as cg:
                    cg.execute("UPDATE custom_goals SET status = 'COMPLETED' WHERE id = ?", (g_id,))
                    cg.commit()
                    check_and_promote_goal()
                st.rerun()
        
        # Tiny invisible spacer instead of a big line
        st.sidebar.markdown("<div style='margin-bottom: 12px'></div>", unsafe_allow_html=True)
# --- BACKLOG INDICATOR ---
# Show user if they have hidden goals waiting
c.execute("SELECT COUNT(*) FROM custom_goals WHERE status = 'QUEUED'")
queued_count = c.fetchone()[0]

if queued_count > 0:
    st.sidebar.caption(f"🗃️ **Backlog:** {queued_count} quest(s) waiting...")

# Only show "Add" button if we have space OR if user wants to queue more
if st.sidebar.button("➕ Add New Goal"):
    goal_dialog()

st.sidebar.markdown("---")

st.sidebar.markdown(f"### 🔰 Rank: **{rank}**")
if next_rank != "None":
    st.sidebar.progress(progress)
    st.sidebar.caption(f"Next: {next_rank} (Need ₹{next_thresh - total_pnl:,.0f})")

st.sidebar.markdown("---")
if st.sidebar.button("📝 Log Trade", use_container_width=True): log_trade_dialog()
if st.sidebar.button("💰 Wallet", use_container_width=True): wallet_dialog()

page = st.sidebar.radio("Navigate", ["Dashboard", "Calendar", "History"])

# --- DASHBOARD ---
if page == "Dashboard":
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

# --- CALENDAR ---
elif page == "Calendar":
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
    df_cal = pd.read_sql("SELECT date, sum(pnl) as daily_pnl FROM trades GROUP BY date", conn)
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

# --- HISTORY ---
elif page == "History":
    st.header("📜 Transaction History")
    q = """SELECT date, 'Trade' as type, symbol, pnl as amount, notes FROM trades 
           UNION ALL 
           SELECT date, type, 'Adjustment', amount, '' as notes FROM balance_history 
           ORDER BY date DESC"""
    
    df_hist = pd.read_sql(q, conn)
    def color_pnl(val): return f'color: {"#0f0" if val > 0 else "#f44"}'
    
    st.dataframe(
        df_hist.style.map(color_pnl, subset=['amount']).format({"amount": "₹{:.2f}"}),
        use_container_width=True, height=700
    )
