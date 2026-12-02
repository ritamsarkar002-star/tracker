import os
import io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from collections import defaultdict
import pandas as pd
import streamlit as st
import matplotlib.pyplot as plt

# --- Page Config ---
st.set_page_config(page_title="Expense Tracker", page_icon="💰", layout="wide")

IST = ZoneInfo("Asia/Kolkata")
EXPENSES_FILE = "expenses.csv"
BUDGETS_FILE = "budgets.csv"
EXPENSE_COLS = ["Date", "Category", "Amount", "Note"]
BUDGET_COLS = ["Category", "Monthly_Budget"]
DEFAULT_CATEGORIES = ["Food", "Transport", "Rent", "Shopping", "Utilities", "Entertainment", "Medical"]


def get_ist_today():
    return datetime.now(IST).date()


# --- Custom Maroon Theme & Big Button Styling ---
st.markdown("""
<style>
    /* Big Maroon Primary Button */
    div[data-testid="stButton"] > button[kind="primary"] {
        min-height: 3.6rem;
        font-size: 1.15rem;
        font-weight: 700;
        border-radius: 12px;
        letter-spacing: 0.3px;
        background-color: #800000 !important;
        border-color: #800000 !important;
        color: #FFFFFF !important;
    }
    div[data-testid="stButton"] > button[kind="primary"]:hover {
        background-color: #5C0000 !important;
        border-color: #5C0000 !important;
    }
    /* Secondary & Download Buttons Accent */
    div[data-testid="stButton"] > button[kind="secondary"]:hover,
    div[data-testid="stDownloadButton"] > button:hover {
        border-color: #800000 !important;
        color: #800000 !important;
    }
    /* Metric Value Accent */
    div[data-testid="stMetricValue"] {
        color: #800000;
    }
</style>
""", unsafe_allow_html=True)

# --- Show Queued Toast After Rerun ---
if "pending_toast" in st.session_state:
    msg, icon = st.session_state.pop("pending_toast")
    st.toast(msg, icon=icon)


# --- Data Helpers ---
def init_files():
    if not os.path.exists(EXPENSES_FILE):
        pd.DataFrame(columns=EXPENSE_COLS).to_csv(EXPENSES_FILE, index=False)
    if not os.path.exists(BUDGETS_FILE):
        pd.DataFrame(columns=BUDGET_COLS).to_csv(BUDGETS_FILE, index=False)


def load_expenses():
    try:
        df = pd.read_csv(EXPENSES_FILE)
    except Exception:
        return pd.DataFrame(columns=EXPENSE_COLS)

    if df.empty:
        return pd.DataFrame(columns=EXPENSE_COLS)

    # Guard against duplicate or extra columns in CSV
    df = df.loc[:, ~df.columns.duplicated()].copy()
    for col in EXPENSE_COLS:
        if col not in df.columns:
            df[col] = "" if col == "Note" else None

    df = df[EXPENSE_COLS].dropna(subset=["Date", "Category", "Amount"]).copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df["Amount"] = df["Amount"].astype(float)
    df["Note"] = df["Note"].fillna("").astype(str)
    return df.reset_index(drop=True)


def load_budgets():
    try:
        df = pd.read_csv(BUDGETS_FILE)
    except Exception:
        return {}

    df = df.loc[:, ~df.columns.duplicated()].copy()
    budgets = {}
    if "Category" in df.columns and "Monthly_Budget" in df.columns:
        for _, row in df.dropna(subset=["Category", "Monthly_Budget"]).iterrows():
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


def to_excel_bytes(df: pd.DataFrame) -> bytes | None:
    buffer = io.BytesIO()
    try:
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Expenses")
        return buffer.getvalue()
    except ImportError:
        return None


init_files()
expenses_df = load_expenses()
budgets = load_budgets()
all_categories = get_all_categories(expenses_df, budgets)


# --- Modal Dialog: Log Expense (Auto-Closes on Submit) ---
@st.dialog("➕ Log New Expense")
def log_expense_dialog():
    cat_choice = st.selectbox("Category", options=["+ Add New Category"] + all_categories, index=1)
    if cat_choice == "+ Add New Category":
        category = st.text_input("New Category Name", placeholder="e.g., Gym, Books").strip()
    else:
        category = cat_choice

    c1, c2 = st.columns(2)
    with c1:
        amount = st.number_input("Amount (₹)", min_value=0.01, value=100.0, step=50.0, format="%.2f")
    with c2:
        exp_date = st.date_input("Date", value=get_ist_today())

    note = st.text_input("Note (optional)", placeholder="Lunch, cab, groceries...")

    if st.button("✅ Save & Close", use_container_width=True, type="primary"):
        if not category:
            st.error("Please enter a category name.")
            return

        current_df = load_expenses()
        new_row = pd.DataFrame(
            [[exp_date.strftime("%Y-%m-%d"), category, float(amount), note.strip()]],
            columns=EXPENSE_COLS
        )
        updated = pd.concat([current_df[EXPENSE_COLS], new_row], ignore_index=True)
        updated.to_csv(EXPENSES_FILE, index=False)

        toast_msg = f"Added ₹{amount:,.2f} to {category}"
        toast_icon = "✅"
        if category.lower() in budgets:
            _, lim = budgets[category.lower()]
            month_spent = updated[
                (updated["Category"].str.lower() == category.lower()) &
                (pd.to_datetime(updated["Date"]).dt.year == exp_date.year) &
                (pd.to_datetime(updated["Date"]).dt.month == exp_date.month)
            ]["Amount"].sum()
            if month_spent > lim:
                toast_msg = f"RED SIGNAL: '{category}' exceeded ₹{lim:,.2f} limit!"
                toast_icon = "🚨"

        st.session_state["pending_toast"] = (toast_msg, toast_icon)
        st.rerun()


# --- Modal Dialog: Easy Edit Expense ---
@st.dialog("✏️ Edit Expense")
def edit_expense_dialog(row_id: int):
    raw_df = load_expenses()
    if row_id not in raw_df.index:
        st.warning("Transaction no longer exists.")
        return

    target = raw_df.loc[row_id]
    cat_options = all_categories if target["Category"] in all_categories else [target["Category"]] + all_categories
    e_cat = st.selectbox("Category", options=cat_options, index=cat_options.index(target["Category"]))
    e_amt = st.number_input("Amount (₹)", min_value=0.01, value=float(target["Amount"]), step=10.0, format="%.2f")
    e_date = st.date_input("Date", value=target["Date"])
    e_note = st.text_input("Note", value=target["Note"])

    if st.button("💾 Update Expense", use_container_width=True, type="primary"):
        if not e_cat.strip():
            st.error("Category cannot be empty.")
            return
        raw_df.loc[row_id, EXPENSE_COLS] = [e_date.strftime("%Y-%m-%d"), e_cat.strip(), float(e_amt), e_note.strip()]
        raw_df[EXPENSE_COLS].to_csv(EXPENSES_FILE, index=False)
        st.session_state["pending_toast"] = ("Expense updated!", "✅")
        st.rerun()


# --- Sidebar: Monthly Budget Limits ---
with st.sidebar:
    st.header("🎯 Monthly Limits")
    limit_cat = st.selectbox("Category", options=all_categories, key="limit_cat")
    existing_lim = budgets.get(limit_cat.lower(), (limit_cat, 1000.0))[1]
    new_limit = st.number_input("Monthly Limit (₹)", min_value=1.0, value=float(existing_lim), step=100.0)

    col_save, col_rem = st.columns(2)
    with col_save:
        if st.button("Save Limit", use_container_width=True):
            budgets[limit_cat.lower()] = (limit_cat, new_limit)
            pd.DataFrame(
                [{"Category": disp, "Monthly_Budget": amt} for disp, amt in budgets.values()],
                columns=BUDGET_COLS
            ).to_csv(BUDGETS_FILE, index=False)
            st.session_state["pending_toast"] = (f"Limit saved for {limit_cat}", "🎯")
            st.rerun()
    with col_rem:
        if st.button("Remove", use_container_width=True):
            if limit_cat.lower() in budgets:
                del budgets[limit_cat.lower()]
                pd.DataFrame(
                    [{"Category": disp, "Monthly_Budget": amt} for disp, amt in budgets.values()],
                    columns=BUDGET_COLS
                ).to_csv(BUDGETS_FILE, index=False)
                st.session_state["pending_toast"] = (f"Limit removed for {limit_cat}", "🗑️")
                st.rerun()


# --- Main Header + BIG Log Expense Button ---
st.title("💰 Expense Tracker & Balance Sheet")

if st.button("➕ LOG NEW EXPENSE", use_container_width=True, type="primary"):
    log_expense_dialog()

st.write("")

# --- Date Range Filter ---
today = get_ist_today()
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
    calc_df = expenses_df.copy().reset_index().rename(columns={"index": "RowID"})
    calc_df = calc_df.sort_values(by=["Date", "RowID"])
    running_monthly = defaultdict(float)

    for _, row in calc_df.iterrows():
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
                "RowID": int(row["RowID"]),
                "Date": row["Date"],
                "Category": row["Category"],
                "Note": row["Note"] if row["Note"] else "—",
                "Expense": row["Amount"],
                "Monthly Limit": f"₹{lim:,.2f}" if lim is not None else "No Limit",
                "Month Spent": cum_spent,
                "Remaining": f"-₹{abs(remaining):,.2f}" if is_over else (f"₹{remaining:,.2f}" if remaining is not None else "—"),
                "Signal": "🔴 OVER LIMIT" if is_over else ("🟢 WITHIN LIMIT" if lim is not None else "⚪ UNLIMITED"),
            })
            if is_over:
                breached_categories.add(row["Category"])

# --- Persistent Red Signal Banner ---
if breached_categories:
    st.error(
        f"🚨 **RED SIGNAL ACTIVE:** Limit exceeded in **{', '.join(sorted(breached_categories))}**! "
        "Adjust limits in the sidebar or select a row below to edit/delete."
    )

# --- KPI Strip ---
total_spent = sum(r["Expense"] for r in enriched_records)
total_limits = sum(amt for _, amt in budgets.values())

k1, k2, k3 = st.columns(3)
k1.metric("Total Spent (Range)", f"₹{total_spent:,.2f}")
k2.metric("Active Monthly Limits", f"₹{total_limits:,.2f}")
k3.metric("Limit Status", f"🔴 {len(breached_categories)} Breached" if breached_categories else "🟢 All Clear")

# --- Split View: Interactive Balance Sheet + Donut Chart ---
col_sheet, col_chart = st.columns([3, 2])

with col_sheet:
    st.subheader("Expense Balance Sheet")
    if not enriched_records:
        st.info("No expenses found in this date range. Tap **➕ LOG NEW EXPENSE** above to add one.")
    else:
        ordered_records = list(reversed(enriched_records))
        display_df = pd.DataFrame(ordered_records)
        export_cols = ["Date", "Category", "Note", "Expense", "Monthly Limit", "Month Spent", "Remaining", "Signal"]
        export_df = display_df[export_cols]

        def highlight_over_limit(row):
            if row["Signal"] == "🔴 OVER LIMIT":
                return ["background-color: rgba(128, 0, 0, 0.22);"] * len(row)
            return [""] * len(row)

        styled_df = export_df.style.apply(highlight_over_limit, axis=1).format({
            "Expense": "₹{:,.2f}",
            "Month Spent": "₹{:,.2f}"
        })

        # Interactive Row Selection for Easy Edit/Delete
        event = st.dataframe(
            styled_df,
            use_container_width=True,
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            key="expense_table"
        )

        # --- One-Click CSV & Excel Export ---
        file_tag = "all_time" if preset == "All Time" else f"{start_date}_to_{end_date}"
        exp_c1, exp_c2 = st.columns(2)
        with exp_c1:
            st.download_button(
                label="📥 Export CSV",
                data=export_df.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"expenses_{file_tag}.csv",
                mime="text/csv",
                use_container_width=True,
            )
        with exp_c2:
            excel_bytes = to_excel_bytes(export_df)
            if excel_bytes is not None:
                st.download_button(
                    label="📊 Export Excel (.xlsx)",
                    data=excel_bytes,
                    file_name=f"expenses_{file_tag}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                )
            else:
                st.button("📊 Export Excel (install openpyxl)", disabled=True, use_container_width=True)

        # --- Selected Row Actions ---
        selected_rows = event.selection.rows if event and event.selection else []
        if selected_rows:
            chosen = ordered_records[selected_rows[0]]
            st.info(
                f"Selected: **{chosen['Date']}** | **{chosen['Category']}** | "
                f"**₹{chosen['Expense']:,.2f}** ({chosen['Note']})"
            )
            act1, act2 = st.columns(2)
            with act1:
                if st.button("✏️ Edit Selected", use_container_width=True):
                    edit_expense_dialog(chosen["RowID"])
            with act2:
                if st.button("🗑️ Delete Selected", use_container_width=True):
                    raw_df = load_expenses().drop(index=chosen["RowID"])
                    raw_df[EXPENSE_COLS].to_csv(EXPENSES_FILE, index=False)
                    st.session_state["pending_toast"] = ("Expense deleted.", "🗑️")
                    st.rerun()
        else:
            st.caption("💡 Tip: Click any row in the table above to quickly **Edit** or **Delete** it.")

with col_chart:
    st.subheader("Category Breakdown")
    if not enriched_records:
        st.caption("Add expenses to see the chart.")
    else:
        cat_sums = defaultdict(float)
        for r in enriched_records:
            cat_sums[r["Category"]] += r["Expense"]

        fig, ax = plt.subplots(figsize=(4.5, 4.5))
        fig.patch.set_alpha(0.0)
        ax.patch.set_alpha(0.0)
        maroon_palette = [
            "#800000", "#A52A2A", "#B91C1C", "#D97706",
            "#9F1239", "#7F1D1D", "#E11D48"
        ]
        wedges, texts, autotexts = ax.pie(
            list(cat_sums.values()),
            labels=list(cat_sums.keys()),
            autopct="%1.1f%%",
            startangle=140,
            colors=[maroon_palette[i % len(maroon_palette)] for i in range(len(cat_sums))],
            wedgeprops=dict(width=0.45, edgecolor="none"),
            textprops=dict(color="#4A0E0E", fontsize=9, fontweight="bold")
        )
        for autotext in autotexts:
            autotext.set_color("#FFFFFF")
            autotext.set_fontsize(8.5)
        ax.axis("equal")
        st.pyplot(fig)
        plt.close(fig)
