import streamlit as st
import pandas as pd
import sqlite3
import datetime

DB_NAME = 'trading_journal.db'

def init_db():
    run_query('''CREATE TABLE IF NOT EXISTS trades 
                 (date TEXT, symbol TEXT, pnl REAL, notes TEXT)''')
    run_query('''CREATE TABLE IF NOT EXISTS balance_history 
                 (date TEXT, type TEXT, amount REAL)''')
    run_query('''CREATE TABLE IF NOT EXISTS goals 
                 (period_start TEXT, period_type TEXT, target_amount REAL, 
                  PRIMARY KEY (period_start, period_type))''')
    run_query('''CREATE TABLE IF NOT EXISTS custom_goals 
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, 
                  date_created TEXT, 
                  reason TEXT, 
                  target_amount REAL,
                  start_amount REAL, 
                  status TEXT)''')


def run_query(query, params=()):
    with sqlite3.connect(DB_NAME, check_same_thread=False) as conn:
        conn.execute(query, params)
        conn.commit()

    fetch_df.clear()

@st.cache_data
def fetch_df(query, params=None):
    with sqlite3.connect(DB_NAME, check_same_thread=False) as conn:
        safe_params = params if params is not None else ()
        return pd.read_sql(query, conn, params=safe_params)

def fetch_data(query, params=()):
    with sqlite3.connect(DB_NAME, check_same_thread=False) as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        return cursor.fetchall()

def calculate_positive_streak(df_trades):
    if df_trades.empty: return 0
    daily = df_trades.groupby('date')['pnl'].sum().sort_index(ascending=False)
    streak = 0
    for pnl in daily:
        if pnl > 0: 
            streak += 1
        else: 
            break
    return streak

def get_current_balance():
    dep_result = fetch_data("SELECT SUM(amount) FROM balance_history")
    deposits = dep_result[0][0] if dep_result[0][0] else 0.0
    pnl_result = fetch_data("SELECT SUM(pnl) FROM trades")
    pnl = pnl_result[0][0] if pnl_result[0][0] else 0.0
    return deposits + pnl

def get_smart_daily_goal(balance, df_trades):
    base = balance * 0.01
    multiplier = 1.5
    if not df_trades.empty:
        last_day_pnl = df_trades.groupby('date')['pnl'].sum().sort_index(ascending=False).iloc[0]
        if last_day_pnl > 0:
            multiplier = 2
    return round(base * multiplier, -1)
    
def manage_goals(balance, df_trades):
    today = datetime.date.today()
    start_week = (today - datetime.timedelta(days=today.weekday())).strftime("%Y-%m-%d")
    start_month = today.replace(day=1).strftime("%Y-%m-%d")
    current_daily = get_smart_daily_goal(balance, df_trades)
    
    res_w = fetch_data("SELECT target_amount FROM goals WHERE period_start = ? AND period_type = 'WEEKLY'", (start_week,))
    if res_w:
        weekly_goal = res_w[0][0]
    else:
        weekly_goal = round(current_daily * 4, -1)
        run_query("INSERT INTO goals VALUES (?, ?, ?)", (start_week, 'WEEKLY', weekly_goal))

    res_m = fetch_data("SELECT target_amount FROM goals WHERE period_start = ? AND period_type = 'MONTHLY'", (start_month,))
    if res_m:
        monthly_goal = res_m[0][0]
    else:
        monthly_goal = round(current_daily * 16, -1)
        run_query("INSERT INTO goals VALUES (?, ?, ?)", (start_month, 'MONTHLY', monthly_goal))
        
    return int(current_daily), int(weekly_goal), int(monthly_goal)

def get_equity_curve_data():
    df_bal = fetch_df("SELECT date, amount FROM balance_history")
    df_trades = fetch_df("SELECT date, pnl as amount FROM trades")
    if df_bal.empty and df_trades.empty: return pd.DataFrame()

    df_merged = pd.concat([df_bal, df_trades])
    df_merged['date'] = pd.to_datetime(df_merged['date'])
    
    df_daily = df_merged.groupby('date')['amount'].sum().reset_index()
    df_daily = df_daily.sort_values('date')
    df_daily['equity'] = df_daily['amount'].cumsum()
    
    df_daily = df_daily.set_index('date').resample('D').last().ffill().reset_index()
    df_daily = df_daily[df_daily['date'].dt.dayofweek < 5] 
    return df_daily

def get_rank_data(total_pnl):
    # The new funny and joyful rank system
    ranks = [
        ("🕳️ Financial Black Hole", -100000), ("🤡 Certified Clown", -50000), ("🍜 Ramen Connoisseur", -10000),
        ("📉 Professional Bagholder", -2500), ("💸 Oopsie Daisy", -500), ("🐣 Fresh out the Egg", 0),
        ("🍼 Baby Steps", 100), ("🐒 Accidental Genius", 500), ("🐢 Slow but Steady", 1000),
        ("🦊 Clever Fox", 2000), ("🏴‍☠️ Market Pirate", 3500), ("🧙‍♂️ Profit Wizard", 5000),
        ("🥷 Chart Ninja", 7500), ("🦄 Mythical Beast", 10000), ("🐉 Hoarder of Wealth", 20000),
        ("👑 King of Tendies", 35000), ("🦸‍♂️ Market Superhero", 50000), ("🌌 Galactic Emperor", 100000),
        ("✨ Master of the Universe", 250000), ("♾️ Infinite Money Glitch", 1000000)
    ]

    curr, nxt, thresh, progress = ranks[0][0], "Max", 0, 1.0
    for i, (r, t) in enumerate(ranks):
        if total_pnl >= t:
            curr = r
            if i+1 < len(ranks): 
                nxt, thresh = ranks[i+1]
                prev_t = t
                denom = thresh - prev_t if thresh > prev_t else 1 
                progress = (total_pnl - prev_t) / denom
            else: 
                nxt = "None"
        else: 
            break
    return curr, nxt, thresh, progress

def check_and_promote_goal():
    res = fetch_data("SELECT COUNT(*) FROM custom_goals WHERE status = 'ACTIVE'")
    active_count = res[0][0]
    if active_count < 3:
        next_goal = fetch_data("SELECT id FROM custom_goals WHERE status = 'QUEUED' ORDER BY id ASC LIMIT 1")
        if next_goal:
            goal_id = next_goal[0][0]
            run_query("UPDATE custom_goals SET status = 'ACTIVE' WHERE id = ?", (goal_id,))
            return True
    return False

@st.dialog("📝 Log Trade")
def log_trade_dialog():
    prev_symbols_data = fetch_data("SELECT DISTINCT symbol FROM trades")
    prev_symbols = [r[0] for r in prev_symbols_data]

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
                run_query("INSERT INTO trades VALUES (?,?,?,?)", (str(date), sym, pnl, notes))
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
                run_query("INSERT INTO balance_history VALUES (?,?,?)", (str(d), t, v))
                run_query("""
                    UPDATE custom_goals 
                    SET target_amount = target_amount + ?, 
                        start_amount = start_amount + ? 
                    WHERE status IN ('ACTIVE', 'QUEUED')
                """, (v, v))
                st.rerun()
            except Exception as e:
                st.error(f"Error processing wallet: {e}")

@st.dialog("🎯 Set Custom Goal")
def goal_dialog():
    current_equity = get_current_balance()
    res = fetch_data("SELECT COUNT(*) FROM custom_goals WHERE status = 'ACTIVE'")
    active_count = res[0][0]
    
    with st.form("goal_form"):
        st.write(f"Current Account Value: **₹{current_equity:,.2f}**")
        if active_count >= 3:
            st.warning(f"⚠️ You have {active_count} active goals. This new goal will be added to your **Queue**.")
        
        reason = st.text_input("Goal Name (e.g., 'Daily Target', 'Dinner Money')")
        profit_target = st.number_input("How much do you want to make? (₹)", min_value=1.0, step=50.0)
        
        final_target = current_equity + profit_target
        st.caption(f"🏁 Target: **₹{final_target:,.2f}**")
        
        if st.form_submit_button("Set Goal"):
            try:
                new_status = 'ACTIVE' if active_count < 3 else 'QUEUED'
                run_query("""INSERT INTO custom_goals 
                             (date_created, reason, target_amount, start_amount, status) 
                             VALUES (?, ?, ?, ?, ?)""", 
                          (datetime.date.today(), reason, final_target, current_equity, new_status))
                st.rerun()
            except Exception as e:
                st.error(f"Error: {e}")

def render_sidebar():
    """Renders the simplified sidebar and returns the core data."""
    st.sidebar.title("📈 TradeMaster")
    balance = get_current_balance()

    pnl_res = fetch_data("SELECT SUM(pnl) FROM trades")
    total_pnl = pnl_res[0][0] if pnl_res[0][0] else 0.0

    df_trades = fetch_df("SELECT * FROM trades ORDER BY date DESC")

    # Metrics that stay in the sidebar
    st.sidebar.metric("Account Value", f"₹{balance:,.2f}")
    st.sidebar.metric("Net Profit", f"₹{total_pnl:,.2f}")
    
    st.sidebar.markdown("---")
    
    # Action buttons
    if st.sidebar.button("📝 Log Trade", use_container_width=True): log_trade_dialog()
    if st.sidebar.button("💰 Wallet", use_container_width=True): wallet_dialog()
    
    # Calculate goals and rank to pass down to pages
    daily_goal_dynamic, weekly_goal_fixed, monthly_goal_fixed = manage_goals(balance, df_trades)
    rank, next_rank, next_thresh, progress = get_rank_data(total_pnl)
    
    return {
        "balance": balance,
        "total_pnl": total_pnl,
        "df_trades": df_trades,
        "rank": rank,
        "next_rank": next_rank,
        "next_thresh": next_thresh,
        "progress": progress,
        "daily_goal_dynamic": daily_goal_dynamic,
        "weekly_goal_fixed": weekly_goal_fixed,
        "monthly_goal_fixed": monthly_goal_fixed
    }

# Initialize the database
init_db()