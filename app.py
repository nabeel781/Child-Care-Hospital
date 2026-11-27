import streamlit as st
import sqlite3
import csv
import io
from datetime import date, datetime, timedelta
from urllib.parse import quote

st.set_page_config(
    page_title="Child Care Hospital",
    page_icon="🏥",
    layout="wide"
)

# Hospital Details
HOSPITAL_NAME = "Child Care Hospital"
HOSPITAL_SUBTITLE = "Mother & Baby Care • Appointment & WhatsApp Management System"
HOSPITAL_WHATSAPP = "923003384888"
DB_PATH = "clinic.db"


# Database Helper
def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token_no INTEGER,
                child_name TEXT NOT NULL,
                age TEXT,
                parent_name TEXT,
                phone TEXT NOT NULL,
                appointment_date TEXT,
                appointment_time TEXT,
                status TEXT DEFAULT 'Pending'
            )
        """)

        # Migrate existing DB seamlessly if token_no column doesn't exist yet
        cols = [row["name"] for row in conn.execute("PRAGMA table_info(appointments)").fetchall()]
        if "token_no" not in cols:
            conn.execute("ALTER TABLE appointments ADD COLUMN token_no INTEGER")

        # Backfill any rows where token_no is NULL, numbered 1..N per date
        missing = conn.execute("""
            SELECT id, appointment_date FROM appointments
            WHERE token_no IS NULL
            ORDER BY appointment_date ASC, id ASC
        """).fetchall()

        if missing:
            date_counters = {}
            for row in missing:
                d = row["appointment_date"] or str(date.today())
                if d not in date_counters:
                    existing_max = conn.execute(
                        "SELECT COALESCE(MAX(token_no), 0) FROM appointments WHERE appointment_date = ?",
                        (d,)
                    ).fetchone()[0]
                    date_counters[d] = existing_max
                date_counters[d] += 1
                conn.execute(
                    "UPDATE appointments SET token_no = ? WHERE id = ?",
                    (date_counters[d], row["id"])
                )

        conn.commit()


def get_next_token_for_date(conn, appt_date_str):
    """Returns 1 if no records exist for that date; otherwise MAX(token_no) + 1 for that date."""
    max_token = conn.execute(
        "SELECT COALESCE(MAX(token_no), 0) FROM appointments WHERE appointment_date = ?",
        (appt_date_str,)
    ).fetchone()[0]
    return max_token + 1


init_db()


# Custom CSS for Clean Clinical Look
st.markdown("""
    <style>
        .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2rem;
        }
        .header-card {
            display: flex;
            align-items: center;
            gap: 16px;
            padding: 14px 18px;
            border-radius: 14px;
            background: linear-gradient(135deg, #fdf2f8 0%, #eff6ff 100%);
            border: 1px solid #fbcfe8;
            margin-bottom: 1rem;
        }
        .header-title {
            margin: 0;
            font-size: 1.85rem;
            font-weight: 700;
            color: #1e293b;
            line-height: 1.2;
        }
        .header-sub {
            margin-top: 2px;
            font-size: 0.92rem;
            color: #475569;
        }
        .date-group-header {
            background-color: #f8fafc;
            border-left: 4px solid #ec4899;
            padding: 8px 14px;
            border-radius: 6px;
            margin-top: 16px;
            margin-bottom: 10px;
            font-weight: 700;
            color: #0f172a;
        }
    </style>
""", unsafe_allow_html=True)

# Professional Mother & Baby SVG Logo Header
st.markdown(f"""
    <div class="header-card">
        <div style="
            width: 58px; height: 58px; border-radius: 14px;
            background: #ffffff; border: 1px solid #f9a8d4;
            display: flex; align-items: center; justify-content: center;
            box-shadow: 0 2px 6px rgba(236, 72, 153, 0.12);
            flex-shrink: 0;
        ">
            <svg width="38" height="38" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
                <circle cx="24" cy="18" r="8" fill="#EC4899"/>
                <path d="M10 46C10 35 16 29 24 29C31 29 36 33 38 41" stroke="#EC4899" stroke-width="5" stroke-linecap="round"/>
                <circle cx="43" cy="28" r="6" fill="#0284C7"/>
                <path d="M32 48C33 41 37 37 43 37C49 37 53 41 54 48" stroke="#0284C7" stroke-width="5" stroke-linecap="round"/>
                <path d="M22 44C27 50 37 50 43 44" stroke="#F43F5E" stroke-width="3.5" stroke-linecap="round"/>
            </svg>
        </div>
        <div>
            <div class="header-title">{HOSPITAL_NAME}</div>
            <div class="header-sub">{HOSPITAL_SUBTITLE}</div>
        </div>
    </div>
""", unsafe_allow_html=True)


# Time Slot Helpers (12:00 PM to 12:00 AM)
def generate_time_slots(interval_minutes=15):
    slots = []
    current = datetime(2000, 1, 1, 12, 0)  # 12:00 PM
    end = datetime(2000, 1, 2, 0, 0)      # 12:00 AM (Midnight)
    while current <= end:
        slots.append(current.strftime("%I:%M %p"))
        current += timedelta(minutes=interval_minutes)
    return slots


def slot_sort_key(time_str):
    """Ensure 12:00 PM -> 11:45 PM -> 12:00 AM sorts in true clinic order."""
    try:
        dt = datetime.strptime(time_str.strip(), "%I:%M %p")
        if dt.hour == 0 and dt.minute == 0:
            return (24, 0)
        return (dt.hour, dt.minute)
    except Exception:
        return (99, 99)


def format_display_date(date_str):
    """Convert YYYY-MM-DD into a readable label like 'Thu, 26 Nov 2026 (Yesterday)'."""
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
        today = date.today()
        label = d.strftime("%a, %d %b %Y")
        if d == today:
            return f"{label} — Today"
        if d == today - timedelta(days=1):
            return f"{label} — Yesterday"
        if d == today + timedelta(days=1):
            return f"{label} — Tomorrow"
        return label
    except Exception:
        return date_str


# WhatsApp Number Formatting
def whatsapp_number(number):
    number = "".join(filter(str.isdigit, str(number)))

    if number.startswith("03") and len(number) == 11:
        return "92" + number[1:]

    if number.startswith("92") and len(number) == 12:
        return number

    if number.startswith("3") and len(number) == 10:
        return "92" + number

    return None


# Status-Aware WhatsApp Message (Uses Daily Token Number)
def create_message(r):
    parent = r["parent_name"] or "Respected Parents"
    child = r["child_name"]
    token_no = r["token_no"]
    appt_date = r["appointment_date"]
    appt_time = r["appointment_time"]
    status = r["status"]

    if status == "Confirmed":
        status_note = "Your appointment is CONFIRMED. Please arrive 10 minutes before your scheduled time."
    elif status == "Cancelled":
        status_note = "Your appointment has been CANCELLED. Please contact reception if you wish to reschedule."
    elif status == "Completed":
        status_note = "Thank you for visiting us today. Wishing your child good health!"
    else:
        status_note = "Your appointment request has been recorded. Please arrive on time."

    return (
        f"Assalam-o-Alaikum {parent}!\n\n"
        f"*{HOSPITAL_NAME}* — Appointment Update\n\n"
        f"• *Child Name:* {child}\n"
        f"• *Token / Appointment No:* #{token_no}\n"
        f"• *Date:* {appt_date}\n"
        f"• *Time:* {appt_time}\n"
        f"• *Status:* {status}\n\n"
        f"{status_note}\n\n"
        f"Thank you!\n"
        f"{HOSPITAL_NAME}"
    )


# Sidebar Navigation
with st.sidebar:
    st.markdown("### 🏥 Clinic Navigation")
    menu = st.radio(
        "Select Section",
        ["Dashboard", "New Appointment", "Appointment Records"],
        label_visibility="collapsed"
    )
    st.divider()
    st.caption(f"📅 Today: **{date.today().strftime('%d %b %Y')}**")
    st.caption("🕒 Clinic Hours: **12:00 PM – 12:00 AM**")


# ==========================================
# 1. DASHBOARD
# ==========================================
if menu == "Dashboard":

    st.subheader("📊 Appointment Dashboard")

    with get_connection() as conn:
        total = conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0]
        today_count = conn.execute(
            "SELECT COUNT(*) FROM appointments WHERE appointment_date = ?",
            (str(date.today()),)
        ).fetchone()[0]
        pending = conn.execute(
            "SELECT COUNT(*) FROM appointments WHERE status = 'Pending'"
        ).fetchone()[0]
        confirmed = conn.execute(
            "SELECT COUNT(*) FROM appointments WHERE status = 'Confirmed'"
        ).fetchone()[0]

        rows = conn.execute("""
            SELECT id, token_no, child_name, age, parent_name, phone,
                   appointment_time, status
            FROM appointments
            WHERE appointment_date = ?
        """, (str(date.today()),)).fetchall()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Appointments", total)
    c2.metric("Today's Schedule", today_count)
    c3.metric("Pending", pending)
    c4.metric("Confirmed", confirmed)

    st.divider()
    st.subheader("📅 Today's Appointments")

    if rows:
        sorted_rows = sorted(
            rows,
            key=lambda r: (slot_sort_key(r["appointment_time"]), r["token_no"] or 0)
        )
        st.dataframe(
            [{
                "Token #": f"#{r['token_no']}",
                "Time": r["appointment_time"],
                "Child Name": r["child_name"],
                "Age": r["age"] or "-",
                "Parent / Guardian": r["parent_name"] or "-",
                "WhatsApp / Phone": r["phone"],
                "Status": r["status"]
            } for r in sorted_rows],
            use_container_width=True,
            hide_index=True
        )
    else:
        st.info("No appointments scheduled for today.")


# ==========================================
# 2. NEW APPOINTMENT
# ==========================================
elif menu == "New Appointment":

    st.subheader("➕ Book New Appointment")

    col_date, col_info = st.columns([1, 2])
    with col_date:
        appointment_date = st.date_input(
            "Appointment Date",
            min_value=date.today()
        )

    # Fetch booking counts per time slot & next daily token number for selected date
    with get_connection() as conn:
        booked_rows = conn.execute("""
            SELECT appointment_time, COUNT(*) as cnt
            FROM appointments
            WHERE appointment_date = ? AND status != 'Cancelled'
            GROUP BY appointment_time
        """, (str(appointment_date),)).fetchall()
        upcoming_token = get_next_token_for_date(conn, str(appointment_date))

    booked_counts = {row["appointment_time"]: row["cnt"] for row in booked_rows}
    all_slots = generate_time_slots(interval_minutes=15)

    def format_slot(slot):
        count = booked_counts.get(slot, 0)
        if count == 0:
            return f"🟢 {slot} — Available"
        elif count == 1:
            return f"🟡 {slot} — Already Booked (1)"
        return f"🔴 {slot} — Already Booked ({count})"

    with col_info:
        total_day_bookings = sum(booked_counts.values())
        st.info(
            f"Selected Date: **{appointment_date.strftime('%d %b %Y')}** • "
            f"Next Token for This Date: **#{upcoming_token}** • "
            f"Active Bookings: **{total_day_bookings}**"
        )

    default_index = all_slots.index("12:00 PM") if "12:00 PM" in all_slots else 0

    with st.form("appointment_form"):
        selected_slot = st.selectbox(
            "Appointment Time (12:00 PM – 12:00 AM)",
            options=all_slots,
            index=default_index,
            format_func=format_slot
        )

        col1, col2 = st.columns(2)
        with col1:
            child = st.text_input("Child's Full Name *", placeholder="e.g., Muhammad Ayaan")
            parent = st.text_input("Parent / Guardian Name", placeholder="e.g., Ahmed Raza")
        with col2:
            age = st.text_input("Child's Age", placeholder="e.g., 2 Years / 6 Months")
            phone = st.text_input("Parent's WhatsApp Number *", placeholder="03001234567")

        save = st.form_submit_button(
            "💾 Save Appointment",
            use_container_width=True
        )

    if save:
        if not child.strip() or not phone.strip():
            st.error("Please enter the child's name and WhatsApp phone number.")
        elif not whatsapp_number(phone):
            st.error("Please enter a valid Pakistani mobile number (e.g., 03001234567).")
        else:
            with get_connection() as conn:
                next_token = get_next_token_for_date(conn, str(appointment_date))
                cur = conn.execute("""
                    INSERT INTO appointments
                    (token_no, child_name, age, parent_name, phone,
                     appointment_date, appointment_time, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'Pending')
                """, (
                    next_token,
                    child.strip(),
                    age.strip(),
                    parent.strip(),
                    phone.strip(),
                    str(appointment_date),
                    selected_slot
                ))
                appointment_id = cur.lastrowid
                conn.commit()

            st.session_state["last_appointment"] = appointment_id
            st.success(
                f"Appointment saved! Date: {appointment_date} • Token No: #{next_token}"
            )
            st.rerun()

    # WhatsApp Confirmation Panel After Saving
    if "last_appointment" in st.session_state:
        last_id = st.session_state["last_appointment"]

        with get_connection() as conn:
            r = conn.execute(
                "SELECT * FROM appointments WHERE id = ?",
                (last_id,)
            ).fetchone()

        if r:
            st.divider()
            st.subheader("📲 Send WhatsApp Confirmation")

            c_det, c_msg = st.columns([1, 1.3])
            with c_det:
                st.write(f"**Token No:** #{r['token_no']}")
                st.write(f"**Child Name:** {r['child_name']}")
                st.write(f"**Date & Time:** {r['appointment_date']} at {r['appointment_time']}")
                st.write(f"**Phone:** {r['phone']}")

                number = whatsapp_number(r["phone"])
                if number:
                    message = create_message(r)
                    url = f"https://wa.me/{number}?text={quote(message)}"
                    st.link_button(
                        "🟢 Send WhatsApp Confirmation",
                        url,
                        use_container_width=True
                    )
                    st.caption("Click above to open WhatsApp and press Send.")

            with c_msg:
                st.text_area(
                    "Message Preview",
                    value=create_message(r),
                    height=210,
                    disabled=True
                )


# ==========================================
# 3. APPOINTMENT RECORDS (DATE-WISE VIEW)
# ==========================================
elif menu == "Appointment Records":

    st.subheader("📋 Appointment Records (Date-Wise)")

    f1, f2, f3 = st.columns([2, 1.1, 1.3])
    with f1:
        search = st.text_input(
            "Search",
            placeholder="Search by child name, parent name, or phone..."
        )
    with f2:
        status_filter = st.selectbox(
            "Status",
            ["All", "Pending", "Confirmed", "Completed", "Cancelled"]
        )
    with f3:
        date_mode = st.selectbox(
            "Date View",
            ["All Dates (Grouped)", "Today", "Yesterday", "Pick Any Date (Past / Future)"]
        )

    picked_date = None
    if date_mode == "Pick Any Date (Past / Future)":
        picked_date = st.date_input(
            "Select Date to View Past or Upcoming Records",
            value=date.today() - timedelta(days=1)
        )

    query = """
        SELECT * FROM appointments
        WHERE (child_name LIKE ? OR parent_name LIKE ? OR phone LIKE ?)
    """
    params = [f"%{search}%", f"%{search}%", f"%{search}%"]

    if status_filter != "All":
        query += " AND status = ?"
        params.append(status_filter)

    if date_mode == "Today":
        query += " AND appointment_date = ?"
        params.append(str(date.today()))
    elif date_mode == "Yesterday":
        query += " AND appointment_date = ?"
        params.append(str(date.today() - timedelta(days=1)))
    elif date_mode == "Pick Any Date (Past / Future)" and picked_date:
        query += " AND appointment_date = ?"
        params.append(str(picked_date))

    query += " ORDER BY appointment_date DESC, token_no ASC"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()

    if rows:
        # CSV Download Button
        csv_buffer = io.StringIO()
        writer = csv.writer(csv_buffer)
        writer.writerow(["Token No", "Child Name", "Age", "Parent Name", "Phone", "Date", "Time", "Status"])
        for r in rows:
            writer.writerow([
                r["token_no"], r["child_name"], r["age"], r["parent_name"],
                r["phone"], r["appointment_date"], r["appointment_time"], r["status"]
            ])

        st.download_button(
            label=f"📥 Export {len(rows)} Record(s) to CSV",
            data=csv_buffer.getvalue(),
            file_name=f"appointments_{date.today()}.csv",
            mime="text/csv"
        )

        # Group records date-wise (newest date first)
        grouped_by_date = {}
        for r in rows:
            d_key = r["appointment_date"] or "Unknown Date"
            grouped_by_date.setdefault(d_key, []).append(r)

        sorted_dates = sorted(grouped_by_date.keys(), reverse=True)
        all_slots = generate_time_slots(interval_minutes=15)
        statuses = ["Pending", "Confirmed", "Completed", "Cancelled"]

        for d_key in sorted_dates:
            day_records = sorted(
                grouped_by_date[d_key],
                key=lambda item: (slot_sort_key(item["appointment_time"]), item["token_no"] or 0)
            )

            st.markdown(
                f'<div class="date-group-header">📅 {format_display_date(d_key)} '
                f'<span style="font-weight:500; color:#64748b;">({len(day_records)} appointment{"s" if len(day_records) != 1 else ""})</span></div>',
                unsafe_allow_html=True
            )

            for r in day_records:
                appointment_id = r["id"]
                token_no = r["token_no"]
                status_badge = {
                    "Pending": "🟡 Pending",
                    "Confirmed": "🟢 Confirmed",
                    "Completed": "🔵 Completed",
                    "Cancelled": "🔴 Cancelled"
                }.get(r["status"], r["status"])

                with st.expander(
                    f"Token #{token_no} • {r['appointment_time']} | {r['child_name']} — {status_badge}"
                ):
                    col_a, col_b, col_c = st.columns([1.2, 1.2, 1])

                    with col_a:
                        st.write("**Token Number:**", f"#{token_no}")
                        st.write("**Child Name:**", r["child_name"])
                        st.write("**Age:**", r["age"] or "-")
                        st.write("**Parent Name:**", r["parent_name"] or "-")
                        st.write("**Phone:**", r["phone"])
                        st.write("**Date:**", r["appointment_date"])

                    with col_b:
                        new_status = st.selectbox(
                            "Status",
                            statuses,
                            index=statuses.index(r["status"]) if r["status"] in statuses else 0,
                            key=f"status_{appointment_id}"
                        )

                        try:
                            current_date_obj = datetime.strptime(r["appointment_date"], "%Y-%m-%d").date()
                        except Exception:
                            current_date_obj = date.today()

                        new_date = st.date_input(
                            "Reschedule Date",
                            value=current_date_obj,
                            key=f"date_{appointment_id}"
                        )

                        time_idx = all_slots.index(r["appointment_time"]) if r["appointment_time"] in all_slots else 0
                        new_time = st.selectbox(
                            "Reschedule Time",
                            all_slots,
                            index=time_idx,
                            key=f"time_{appointment_id}"
                        )

                        if st.button("💾 Save Changes", key=f"update_{appointment_id}", use_container_width=True):
                            with get_connection() as conn:
                                # If rescheduled to a different date, assign next token for the new date
                                if str(new_date) != r["appointment_date"]:
                                    updated_token = get_next_token_for_date(conn, str(new_date))
                                else:
                                    updated_token = token_no

                                conn.execute("""
                                    UPDATE appointments
                                    SET status = ?, appointment_date = ?, appointment_time = ?, token_no = ?
                                    WHERE id = ?
                                """, (new_status, str(new_date), new_time, updated_token, appointment_id))
                                conn.commit()
                            st.success("Appointment updated.")
                            st.rerun()

                    with col_c:
                        number = whatsapp_number(r["phone"])
                        if number:
                            message = create_message(r)
                            url = f"https://wa.me/{number}?text={quote(message)}"
                            st.link_button(
                                "🟢 WhatsApp Update",
                                url,
                                use_container_width=True
                            )
                            st.link_button(
                                "📞 Call Parent",
                                f"tel:+{number}",
                                use_container_width=True
                            )

                        st.divider()
                        if st.button("🗑️ Delete Record", key=f"del_{appointment_id}", use_container_width=True):
                            with get_connection() as conn:
                                conn.execute("DELETE FROM appointments WHERE id = ?", (appointment_id,))
                                conn.commit()
                            st.warning(f"Token #{token_no} deleted.")
                            st.rerun()

    else:
        st.info("No matching appointments found for the selected filter.")


st.divider()
st.caption(f"{HOSPITAL_NAME} • Mother & Baby Appointment Management System")