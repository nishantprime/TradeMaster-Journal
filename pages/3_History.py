import streamlit as st
import pandas as pd
from utils import render_sidebar, fetch_df, run_query

st.set_page_config(page_title="History", layout="wide")

render_sidebar()


st.header("📜 Transaction History")
q = """
    SELECT rowid as db_id, date, 'Trade' as source_table, symbol as detail, pnl as amount, notes 
    FROM trades 
    UNION ALL 
    SELECT rowid as db_id, date, type as source_table, 'Wallet Activity' as detail, amount, '' as notes 
    FROM balance_history 
    ORDER BY date DESC
"""

df_hist = fetch_df(q)

if df_hist.empty:
    st.info("No transaction history found.")
else:
    def color_pnl(val): return f'color: {"#0f0" if val > 0 else "#f44"}'
    
    # 1. Show the table (dropping the db_id column so it looks clean)
    st.dataframe(
        df_hist.drop(columns=['db_id']).style.map(color_pnl, subset=['amount']).format({"amount": "₹{:.2f}"}),
        use_container_width=True, height=500
    )

    st.markdown("---")
    st.subheader("🗑️ Delete a Record")
    
    # 2. Build a dropdown menu of all transactions
    options = []
    for _, row in df_hist.iterrows():
        opt_str = f"{row['date']} | {row['source_table']} | {row['detail']} | ₹{row['amount']}"
        options.append((row['db_id'], row['source_table'], row['amount'], opt_str))
        
    selected_record = st.selectbox("Select a transaction to remove:", options, format_func=lambda x: x[3])

    # 3. Handle the deletion
    if st.button("Delete Selected Transaction", type="primary"):
        rec_id, source, amt, _ = selected_record
        
        try:
            if source == "Trade":
                run_query("DELETE FROM trades WHERE rowid = ?", (rec_id,))
            
            elif source in ["Deposit", "Withdrawal"]:
                run_query("DELETE FROM balance_history WHERE rowid = ?", (rec_id,))
                
                # REVERSE THE GOALPOST SHIFT
                # Subtracting 'amt' reverses the original addition (handles both + and - values perfectly)
                run_query("""
                    UPDATE custom_goals 
                    SET target_amount = target_amount - ?, 
                        start_amount = start_amount - ? 
                    WHERE status IN ('ACTIVE', 'QUEUED')
                """, (amt, amt))
                
            st.success("Transaction deleted successfully!")
            st.rerun()
        except Exception as e:
            st.error(f"Failed to delete: {e}")
