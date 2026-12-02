import os
from datetime import datetime, timedelta
from collections import defaultdict
import pandas as pd
import streamlit as st
import matplotlib.pyplot as plt

# --- Page Config (Mobile-Friendly) ---
st.set_page_config(page_title="Expense Tracker", page_icon="💰", layout="wide")

EXPENSES_FILE = "expenses.csv"
BUDGETS_FILE = "budgets.csv"
DEFAULT_CATEGORIES = ["Food", "Transport", "Rent", "Shopping", "Utilities", "Entertainment", "Medical"]


# --- Data Helpers ---
def init_files():
    if not os.path.exists(EXPENSES_FILE):
        pd.DataFrame(columns=["Date", "Category", "Amount", "Note"]).to_csv(EXPENSES_FILE, index=False)
    if not os.path.exists(BUDGETS_FILE):
        pd.DataFrame(columns=["Category", "Monthly_Budget"]).to_csv(BUDGETS_FILE, index=False)


def load_expenses():
    df = pd.read_csv(EXPENSES_FILE)
    if df.empty:
        return pd.DataFrame(columns=["Date", "Category", "Amount", "Note"])
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df["Amount"] = df["Amount"].astype(float)
    df["Note"] = df["Note"].fillna("")
    return df


def load_budgets():
    df = pd.read_csv(BUDGETS_FILE)
    budgets = {}
    for _, row in df.iterrows():
        cat = str(row["Category"]).strip()
        budgets[cat.lower()] = (cat, float(row["Monthly_Budget"]))
    return budgets


def get_all_categories(exp_df, budgets):
    cat_map = {c.lower(): c for c in DEFAULT_CATEGORIES}
    for cat in exp_df["Category"].dropna().unique():
        cat_map.setdefault(str(cat).lower(), str(cat))
    for k, (disp, _) in budgets.items():
        cat_map[k] = disp
    return sorted(cat_map.values(), key=lambda x: x.lower())


init_files()
expenses_df = load_expenses()
budgets = load_budgets()
all_categories = get_all_categories(expenses_df, budgets)

# --- Sidebar: Log Expense & Set Limits ---
with st.sidebar:
    st.header("1. Log Expense")
    cat_choice = st.selectbox("Select Category", options=["+ Add New Category"] + all_categories, index=1)
    if cat_choice == "+ Add New Category":
        category = st.text_input("New Category Name", placeholder="e.g., Gym, Books").strip()
    else:
        category = cat_choice

    amount = st.number_input("Amount (₹)", min_value=0.01, step=50.0, format="%.2f")
    exp_date = st.date_input("Date", value=datetime.today().date())
    note = st.text_input("Note (optional)", placeholder="Lunch, cab, etc.")

    if st.button("➕ Add Expense", use_container_width=True, type="primary"):
        if not category:
            st.error("Please enter a category name.")
        else:
            new_row = pd.DataFrame([{
                "Date": exp_date.strftime("%Y-%m-%d"),
                "Category": category,
                "Amount": amount,
                "Note": note.strip()
            }])
            updated = pd.concat([expenses_df, new_row], ignore_index=True)
            updated.to_csv(EXPENSES_FILE, index=False)

            # Check if over limit
            if category.lower() in budgets:
                _, lim = budgets[category.lower()]
                month_spent = updated[
                    (updated["Category"].str.lower() == category.lower()) &
                    (pd.to_datetime(updated["Date"]).dt.year == exp_date.year) &
                    (pd.to_datetime(updated["Date"]).dt.month == exp_date.month)
                ]["Amount"].sum()
                if month_spent > lim:
                    st.toast(f"🚨 RED SIGNAL: '{category}' exceeded ₹{lim:,.2f} limit!", icon="🚨")
            st.rerun()

    st.divider()
    st.header("2. Set / Adjust Limit")
    limit_cat = st.selectbox("Category for Limit", options=all_categories, key="limit_cat")
    existing_lim = budgets.get(limit_cat.lower(), (limit_cat, 1000.0))[1]
    new_limit = st.number_input("Monthly Limit (₹)", min_value=1.0, value=float(existing_lim), step=100.0)

    col_save, col_rem = st.columns(2)
    with col_save:
        if st.button("Save Limit", use_container_width=True):
            budgets[limit_cat.lower()] = (limit_cat, new_limit)
            pd.DataFrame(
                [{"Category": disp, "Monthly_Budget": amt} for disp, amt in budgets.values()]
            ).to_csv(BUDGETS_FILE, index=False)
            st.rerun()
    with col_rem:
        if st.button("Remove", use_container_width=True):
            if limit_cat.lower() in budgets:
                del budgets[limit_cat.lower()]
                pd.DataFrame(
                    [{"Category": disp, "Monthly_Budget": amt} for disp, amt in budgets.values()],
                    columns=["Category", "Monthly_Budget"]
                ).to_csv(BUDGETS_FILE, index=False)
                st.rerun()

# --- Main Page: Date Range Filter ---
st.title("💰 Expense Tracker & Balance Sheet")

today = datetime.today().date()
preset = st.radio("Quick Date Filter:", ["This Month", "Last 7 Days", "All Time", "Custom"], horizontal=True)

if preset == "This Month":
    start_date, end_date = today.replace(day=1), today
elif preset == "Last 7 Days":
    start_date, end_date = today - timedelta(days=6), today
elif preset == "All Time":
    start_date, end_date = datetime(2000, 1, 1).date(), datetime(2099, 12, 31).date()
else:
    c1, c2 = st.columns(2)
    start_date = c1.date_input("Start Date", value=today.replace(day=1))
    end_date = c2.date_input("End Date", value=today)

# --- Calculate Running Monthly Spend & Red Signals ---
breached_categories = set()
enriched_records = []

if not expenses_df.empty:
    expenses_df = expenses_df.reset_index().rename(columns={"index": "RowID"})
    expenses_df = expenses_df.sort_values(by=["Date", "RowID"])
    running_monthly = defaultdict(float)

    for _, row in expenses_df.iterrows():
        cat_key = str(row["Category"]).lower()
        ym_key = (cat_key, row["Date"].year, row["Date"].month)
        running_monthly[ym_key] += row["Amount"]
        cum_spent = running_monthly[ym_key]

        if cat_key in budgets:
            _, lim = budgets[cat_key]
            remaining = lim - cum_spent
            is_over = cum_spent > lim
        else:
            lim, remaining, is_over = None, None, False

        if start_date <= row["Date"] <= end_date:
            enriched_records.append({
                "RowID": row["RowID"],
                "Date": row["Date"],
                "Category": row["Category"],
                "Note": row["Note"] if row["Note"] else "—",
                "Expense": row["Amount"],
                "Monthly Limit": f"₹{lim:,.2f}" if lim is not None else "No Limit",
                "Month Spent": cum_spent,
                "Remaining": f"-₹{abs(remaining):,.2f}" if is_over else (f"₹{remaining:,.2f}" if remaining is not None else "—"),
                "Signal": "🔴 OVER LIMIT" if is_over else ("🟢 WITHIN LIMIT" if lim is not None else "⚪ UNLIMITED"),
                "_is_over": is_over
            })
            if is_over:
                breached_categories.add(row["Category"])

# --- Persistent Red Signal Banner ---
if breached_categories:
    st.error(
        f"🚨 **RED SIGNAL ACTIVE:** Limit exceeded in **{', '.join(sorted(breached_categories))}**! "
        "Open the sidebar menu (`>`) to increase the limit or edit/delete entries below to rectify."
    )

# --- KPI Strip ---
total_spent = sum(r["Expense"] for r in enriched_records)
total_limits = sum(amt for _, amt in budgets.values())

k1, k2, k3 = st.columns(3)
k1.metric("Total Spent (Range)", f"₹{total_spent:,.2f}")
k2.metric("Active Monthly Limits", f"₹{total_limits:,.2f}")
k3.metric("Limit Status", f"🔴 {len(breached_categories)} Breached" if breached_categories else "🟢 All Clear")

# --- Split View: Balance Sheet + Donut Chart ---
col_sheet, col_chart = st.columns([3, 2])

with col_sheet:
    st.subheader("Expense Balance Sheet")
    if not enriched_records:
        st.info("No expenses found in this date range.")
    else:
        display_df = pd.DataFrame(reversed(enriched_records))

        def highlight_over_limit(row):
            if row["Signal"] == "🔴 OVER LIMIT":
                return ["background-color: #7F1D1D; color: white"] * len(row)
            return [""] * len(row)

        styled_df = display_df[["Date", "Category", "Note", "Expense", "Monthly Limit", "Month Spent", "Remaining", "Signal"]].style.apply(
            highlight_over_limit, axis=1
        ).format({"Expense": "₹{:,.2f}", "Month Spent": "₹{:,.2f}"})

        st.dataframe(styled_df, use_container_width=True, hide_index=True)

        # --- Edit / Delete Section ---
        with st.expander("✏️ Edit or Delete an Expense"):
            options = {
                f"#{r['RowID']} | {r['Date']} | {r['Category']} | ₹{r['Expense']:,.2f} ({r['Note']})": r["RowID"]
                for r in reversed(enriched_records)
            }
            selected_label = st.selectbox("Choose Transaction:", list(options.keys()))
            target_id = options[selected_label]
            raw_df = load_expenses()
            target_row = raw_df.loc[target_id]

            e_cat = st.text_input("Edit Category", value=target_row["Category"])
            e_amt = st.number_input("Edit Amount (₹)", min_value=0.01, value=float(target_row["Amount"]), step=10.0)
            e_date = st.date_input("Edit Date", value=target_row["Date"])
            e_note = st.text_input("Edit Note", value=target_row["Note"])

            b1, b2 = st.columns(2)
            with b1:
                if st.button("💾 Save Changes", use_container_width=True):
                    raw_df.loc[target_id] = [e_date.strftime("%Y-%m-%d"), e_cat.strip(), e_amt, e_note.strip()]
                    raw_df.to_csv(EXPENSES_FILE, index=False)
                    st.rerun()
            with b2:
                if st.button("🗑️ Delete Entry", use_container_width=True):
                    raw_df = raw_df.drop(index=target_id)
                    raw_df.to_csv(EXPENSES_FILE, index=False)
                    st.rerun()

with col_chart:
    st.subheader("Category Breakdown")
    if not enriched_records:
        st.caption("Add expenses to see the chart.")
    else:
        cat_sums = defaultdict(float)
        for r in enriched_records:
            cat_sums[r["Category"]] += r["Expense"]

        fig, ax = plt.subplots(figsize=(4.5, 4.5))
        fig.patch.set_facecolor("#0E1117")
        palette = ["#42A5F5", "#66BB6A", "#FFA726", "#AB47BC", "#EF5350", "#26C6DA", "#EC407A"]
        ax.pie(
            list(cat_sums.values()),
            labels=list(cat_sums.keys()),
            autopct="%1.1f%%",
            startangle=140,
            colors=[palette[i % len(palette)] for i in range(len(cat_sums))],
            wedgeprops=dict(width=0.45, edgecolor="#0E1117", linewidth=2),
            textprops=dict(color="white", fontsize=9)
        )
        ax.axis("equal")
        st.pyplot(fig)
        plt.close(fig)