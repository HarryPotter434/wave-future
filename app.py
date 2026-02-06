import streamlit as st
import pandas as pd
import time
import datetime
import re
import os
import db_manager as db
import scanner
from streamlit_autorefresh import st_autorefresh 

import calendar
import plotly.express as px # Requires: pip install plotly

# --- SETUP & STATE ---
st.set_page_config(page_title="AirMark Attendance", layout="wide", page_icon="📡")

# --- CUSTOM CSS ---
st.markdown("""
    <style>
    .wave-title {
        font-family: 'Helvetica Neue', sans-serif; font-size: 3rem; font-weight: 800;
        text-align: center;
        background: -webkit-linear-gradient(45deg, #00d2ff, #3a7bd5, #ffffff);
        -webkit-background-clip: text; -webkit-text-fill-color: transparent;
        margin-bottom: 0px; margin-top: -20px;
    }
    .wave-subtitle { text-align: center; color: #b0c4de; font-size: 1.2rem; margin-top: -10px; margin-bottom: 30px; }
    .sync-icon { font-size: 2.5rem; text-align: center; margin-top: 15px; }
    @keyframes spin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }
    .sync-spinner {
        font-size: 2.5rem; display: inline-block;
        animation: spin 1.5s linear infinite; margin-top: 15px; text-align: center;
    }
    </style>
""", unsafe_allow_html=True)

# --- SESSION STATE ---
if 'start_time' not in st.session_state: st.session_state.start_time = None
if 'running' not in st.session_state: st.session_state.running = False
if 'scan_cycles' not in st.session_state: st.session_state.scan_cycles = 0
if 'review_mode' not in st.session_state: st.session_state.review_mode = False
if 'finalized_mode' not in st.session_state: st.session_state.finalized_mode = False
if 'manual_overrides' not in st.session_state: st.session_state.manual_overrides = {}
if 'final_report_data' not in st.session_state: st.session_state.final_report_data = None

db.init_master_db()

# --- UTILS ---
def validate_mac(mac):
    # Strict Format: XX:XX:XX:XX:XX:XX
    return re.match(r"^([0-9A-Fa-f]{2}[:]){5}([0-9A-Fa-f]{2})$", mac)

def validate_roll(roll):
    # Range 0-100
    try:
        r = int(roll)
        return 0 <= r <= 100
    except:
        return False

def categorize_status(count, max_cycles):
    if max_cycles == 0: return "Absent", "grey"
    ratio = count / max_cycles
    if ratio >= 0.75: return "Present", "green"
    elif ratio >= 0.25: return "Action Required", "orange"
    elif count > 0: return "Suspicious", "red"
    else: return "Absent", "grey"

# --- HEADER ---
head_c1, head_c2, head_c3 = st.columns([1, 8, 1])
with head_c1:
    status_placeholder = st.empty()
    if not st.session_state.running:
        status_placeholder.markdown('<div class="sync-icon">📡</div>', unsafe_allow_html=True)
with head_c2:
    st.markdown('<h1 class="wave-title">WAVE</h1>', unsafe_allow_html=True)
    st.markdown('<div class="wave-subtitle">Wi-Fi Attendance Verification Engine</div>', unsafe_allow_html=True)

# --- TABS ---
if st.session_state.finalized_mode:
    # Special View for Final Report
    tabs = ["✅ Final Report"]
    tab_final = st.tabs(tabs)[0]
else:
    tab1, tab2, tab5, tab3, tab4, tab6 = st.tabs(["📡 Live Session", "🛠️ Manage Students", "🏫 Manage Subjects", "📊 View Registry", "🚫 Blocklist", "📈 Analytics" ])

# ==========================================
# FINAL REPORT VIEW (Post-Submission)
# ==========================================
if st.session_state.finalized_mode:
    with tab_final:
        st.header("Final Attendance Report")
        
        if st.session_state.final_report_data is not None:
            df = st.session_state.final_report_data
            
            # 1. Show Present
            present_df = df[df['Status'] == 'Present']
            st.success(f"### 🟢 Present ({len(present_df)})")
            st.dataframe(present_df[['Name', 'Roll', 'MAC']], use_container_width=True, hide_index=True)
            
            st.divider()
            
            # 2. Dropdown for Absent
            absent_df = df[df['Status'] != 'Present']
            with st.expander(f"🔴 View Absent / Others ({len(absent_df)})"):
                st.dataframe(absent_df[['Name', 'Roll', 'MAC', 'Status']], use_container_width=True, hide_index=True)
                
            # 3. Back Button (Refresh)
            st.divider()
            if st.button("⬅️ Back to Home / Start New Session"):
                # Reset Everything
                st.session_state.running = False
                st.session_state.review_mode = False
                st.session_state.finalized_mode = False
                st.session_state.scan_cycles = 0
                st.session_state.manual_overrides = {}
                st.session_state.final_report_data = None
                st.rerun()

# ==========================================
# TAB 5: MANAGE SUBJECTS
# ==========================================
if not st.session_state.finalized_mode:
    with tab5:
        st.header("🏫 Faculty & Subject Database")
        c_add, c_view = st.columns(2)
        with c_add:
            st.subheader("Add New Subject")
            with st.form("sub_form", clear_on_submit=True):
                sub_name = st.text_input("Subject Name")
                fac_name = st.text_input("Faculty Name")
                if st.form_submit_button("Add"):
                    if sub_name and fac_name:
                        safe_sub = "".join(x for x in sub_name if x.isalnum())
                        success, msg = db.add_faculty_subject(safe_sub, fac_name)
                        if success: st.success(f"✅ Added {safe_sub}")
                        else: st.error(msg)
                    else: st.warning("Fill all fields.")
        with c_view:
            st.subheader("Current Subjects")
            fac_df = db.get_all_faculty()
            if not fac_df.empty:
                st.dataframe(fac_df[['subject', 'faculty_name']], hide_index=True, use_container_width=True)
                opts = fac_df['subject'].tolist()
                del_sub = st.selectbox("Remove Subject", opts)
                if st.button("❌ Remove"):
                    db.remove_faculty_subject(del_sub)
                    st.rerun()

# ==========================================
# TAB 1: LIVE SESSION
# ==========================================
if not st.session_state.finalized_mode:
    with tab1:
        # Subject Selection
        db_subjects = db.get_faculty_subjects_list()
        subject_options = db_subjects if db_subjects else ["General - Default"]
        selected_full = st.sidebar.selectbox("Select Class", subject_options)
        
        if " - " in selected_full:
            selected_subject = selected_full.split(" - ")[0]
            current_faculty = selected_full.split(" - ")[1]
            st.sidebar.caption(f"Faculty: {current_faculty}")
        else:
            selected_subject = selected_full

        session_db_path = db.get_session_db_name(selected_subject)

        # Sidebar Controls
        with st.sidebar:
            st.divider()
            if not st.session_state.running and not st.session_state.review_mode:
                if st.button("▶️ START SESSION", type="primary", use_container_width=True):
                    st.session_state.running = True
                    st.session_state.start_time = time.time()
                    st.session_state.scan_cycles = 0
                    st.session_state.manual_overrides = {}
                    db.init_session_db(session_db_path)
                    db.reset_session_table(session_db_path)
                    st.rerun()
            
            elif st.session_state.running:
                # REFRESH TIME: 15 Seconds
                st_autorefresh(interval=15000, key="attendance_ping")
                elapsed = time.time() - st.session_state.start_time
                st.metric("Session Duration", str(datetime.timedelta(seconds=int(elapsed))))
                
                # TOTAL ONLINE vs TOTAL REGISTERED
                reg_count = len(db.get_all_registered())
                
                # Get current active count (Active devices minus blocked)
                # We need to fetch this from the last scan result or DB
                # Just using log DB for stats
                log_df_stat = db.get_session_data(session_db_path)
                # Estimate online now? 
                # Better: calculate from the scan we are about to do.
                
                if st.button("🛑 STOP & REVIEW", type="secondary", use_container_width=True):
                    st.session_state.running = False
                    st.session_state.review_mode = True
                    st.rerun()

        # PHASE 1: LIVE MONITORING
        if st.session_state.running:
            st.subheader(f"🔴 Live Monitoring: {selected_subject}")
            
            # Animation
            status_placeholder.markdown('<div class="sync-spinner">🔄</div>', unsafe_allow_html=True)
            
            # SCANNING (15s cycle handled by autorefresh)
            with st.spinner("Scanning Network..."):
                active_devs = scanner.get_active_devices() # 15s timeout inside scanner
                blocklist = db.get_blocklist()
                allowed_devs = [d for d in active_devs if d['mac'] not in blocklist]
                
                st.session_state.scan_cycles += 1
                db.update_session_log(session_db_path, allowed_devs)
            
            status_placeholder.markdown('<div class="sync-icon">✅</div>', unsafe_allow_html=True)
            
            # FETCH DATA
            log_df = db.get_session_data(session_db_path)
            reg_df = db.get_all_registered()
            
            current_active_macs = [d['mac'] for d in allowed_devs]
            
            # Show Total Online / Total Registered
            tot_reg = len(reg_df)
            tot_online_known = len(reg_df[reg_df['mac'].isin(current_active_macs)])
            st.metric("Total Online (Registered)", f"{tot_online_known} / {tot_reg}")
            
            # TABLES
            known_online = reg_df[reg_df['mac'].isin(current_active_macs)]
            known_offline = reg_df[~reg_df['mac'].isin(current_active_macs)]
            unknowns = log_df[(log_df['is_unknown'] == 1) & (log_df['mac'].isin(current_active_macs))]
            
            # FIXED HEIGHT CONTAINER (To prevent jumping)
            with st.container(height=500):
                c1, c2, c3 = st.columns(3)
                with c1:
                    st.markdown(f"### 🟢 Online ({len(known_online)})")
                    if not known_online.empty:
                        # Merge to get last_seen
                        disp = pd.merge(known_online, log_df[['mac', 'last_seen']], on='mac', how='left')
                        st.dataframe(disp[['name', 'last_seen']], hide_index=True, use_container_width=True)
                    else: st.caption("None")
                
                with c2:
                    st.markdown(f"### 🔴 Offline ({len(known_offline)})")
                    if not known_offline.empty:
                        st.dataframe(known_offline[['name', 'roll_no']], hide_index=True, use_container_width=True)
                    else: st.caption("None")
                
                with c3:
                    st.markdown(f"### ⚠️ Unknown ({len(unknowns)})")
                    if not unknowns.empty:
                        st.dataframe(unknowns[['mac', 'last_seen']], hide_index=True, use_container_width=True)
                    else: st.caption("None")

        # PHASE 2: REVIEW MODE
        elif st.session_state.review_mode:
            st.subheader("🧐 Session Review")
            
            log_df = db.get_session_data(session_db_path)
            reg_df = db.get_all_registered()
            
            # Data Prep
            full_df = pd.merge(reg_df, log_df[['mac', 'count']], on='mac', how='left').fillna({'count': 0})
            
            # Calculate Categories
            full_df['Calculated_Status'] = full_df.apply(lambda r: categorize_status(r['count'], st.session_state.scan_cycles)[0], axis=1)
            
            # Apply Overrides
            def get_final_status(row):
                return st.session_state.manual_overrides.get(row['mac'], row['Calculated_Status'])
            
            full_df['Final_Status'] = full_df.apply(get_final_status, axis=1)
            
            # SORTING: Present -> Action Req -> Suspicious -> Unknown (handled later)
            # Custom Sort Order
            status_order = {"Present": 0, "Action Required": 1, "Suspicious": 2, "Absent": 3}
            full_df['Sort_Rank'] = full_df['Final_Status'].map(status_order)
            full_df = full_df.sort_values(by='Sort_Rank')
            
            # 1. DISPLAY KNOWN (Excluding Absent for now)
            active_view_df = full_df[full_df['Final_Status'] != 'Absent']
            
            st.write("### 1. Attendance Review")
            for idx, row in active_view_df.iterrows():
                mac = row['mac']
                status = row['Final_Status']
                
                with st.container():
                    c1, c2, c3, c4 = st.columns([2, 1, 2, 2])
                    c1.write(f"**{row['name']}** ({row['roll_no']})")
                    c2.write(f"{int(row['count'])} / {st.session_state.scan_cycles}")
                    
                    if status == "Present": c3.success(status)
                    elif status == "Action Required": c3.warning(status)
                    elif status == "Suspicious": c3.error(status)
                    
                    # Buttons
                    if c4.button("✅", key=f"p_{mac}"):
                        st.session_state.manual_overrides[mac] = "Present"
                        st.rerun()
                    if c4.button("❌", key=f"a_{mac}"):
                        st.session_state.manual_overrides[mac] = "Absent"
                        st.rerun()
                    st.divider()

            # 2. UNKNOWN DEVICES (With Inline Add)
            unknown_df = log_df[log_df['is_unknown'] == 1].copy()
            if not unknown_df.empty:
                st.write("### 2. Unknown Devices")
                for idx, row in unknown_df.iterrows():
                    mac = row['mac']
                    cnt = int(row['count'])
                    
                    # Container for Unknown Row
                    with st.container():
                        uc1, uc2, uc3 = st.columns([2, 3, 1])
                        uc1.write(f"**{mac}**")
                        uc1.caption(f"Seen: {cnt} times")
                        
                        # Inline Add Form
                        with uc2:
                            with st.expander("➕ Add Student", expanded=False):
                                with st.form(key=f"add_unk_{mac}"):
                                    n_in = st.text_input("Name")
                                    r_in = st.text_input("Roll (0-100)")
                                    if st.form_submit_button("Save"):
                                        if validate_roll(r_in) and n_in:
                                            suc, msg = db.register_student(mac, n_in, r_in)
                                            if suc:
                                                db.update_log_after_registration(session_db_path, mac, n_in, r_in)
                                                st.success("Added!")
                                                time.sleep(1)
                                                st.rerun()
                                            else: st.error(msg)
                                        else: st.error("Invalid Input")
                        
                        # Block Action
                        if uc3.button("🚫", key=f"blk_unk_{mac}", help="Block Device"):
                            db.block_mac(mac)
                            st.rerun()
                        st.divider()

            # 3. DROPDOWN FOR ABSENTIES
            absent_df = full_df[full_df['Final_Status'] == 'Absent']
            with st.expander(f"📉 View Absent ({len(absent_df)})"):
                for idx, row in absent_df.iterrows():
                    mac = row['mac']
                    ac1, ac2, ac3 = st.columns([3, 2, 1])
                    ac1.write(f"{row['name']} ({row['roll_no']})")
                    if ac3.button("Mark Present", key=f"mp_{mac}"):
                        st.session_state.manual_overrides[mac] = "Present"
                        st.rerun()

            # FINAL SUBMIT
            st.divider()
            if st.button("💾 Finalize & Save Report", type="primary"):
                # Compile Final Data
                final_data = []
                
                # Registered
                for _, r in full_df.iterrows():
                    final_data.append({
                        'Name': r['name'], 'Roll': r['roll_no'], 'MAC': r['mac'],
                        'Status': r['Final_Status']
                    })
                
                # Create DF
                final_df = pd.DataFrame(final_data)
                
                # Save
                db.save_final_attendance(selected_subject, final_df)
                
                # Cleanup Log
                try: 
                    if os.path.exists(session_db_path): os.remove(session_db_path)
                except: pass
                
                # Store in Session for Final View
                st.session_state.final_report_data = final_df
                st.session_state.finalized_mode = True
                st.rerun()

# ==========================================
# TAB 2: MANAGE STUDENTS (Strict Validation)
# ==========================================
if not st.session_state.finalized_mode:
    with tab2:
        st.header("Manage Students")
        
        # ADD SECTION
        with st.expander("Add New Student", expanded=True):
            with st.form("add_std"):
                c1, c2, c3 = st.columns(3)
                mac_in = c1.text_input("MAC (XX:XX:XX:XX:XX:XX)").upper().strip()
                name_in = c2.text_input("Name")
                roll_in = c3.text_input("Roll No (0-100)")
                
                if st.form_submit_button("Register"):
                    if not validate_mac(mac_in):
                        st.error("Invalid MAC Format!")
                    elif not validate_roll(roll_in):
                        st.error("Roll No must be 0-100.")
                    elif not name_in:
                        st.error("Name required.")
                    else:
                        suc, msg = db.register_student(mac_in, name_in, roll_in)
                        if suc: st.success(f"Registered {name_in}")
                        else: st.error(msg)
        
        # EDIT SECTION (Removed Seq No, added Actions)
        st.subheader("Registered List")
        if st.button("Refresh List"): st.rerun()
        
        all_students = db.get_all_registered()
        
        for idx, row in all_students.iterrows():
            mac = row['mac']
            
            with st.container():
                c1, c2, c3, c4 = st.columns([2, 1, 2, 1])
                c1.write(f"**{row['name']}**")
                c2.write(f"Roll: {row['roll_no']}")
                c3.write(f"MAC: {mac}")
                
                # Actions: Edit | Delete | Block
                with c4:
                    with st.popover("⚙️"):
                        st.write("Actions")
                        
                        # EDIT
                        with st.expander("Edit"):
                            with st.form(key=f"ed_{mac}"):
                                new_name = st.text_input("Name", row['name'])
                                new_roll = st.text_input("Roll", row['roll_no'])
                                if st.form_submit_button("Update"):
                                    if validate_roll(new_roll):
                                        db.update_student(mac, new_name, new_roll)
                                        st.rerun()
                                    else: st.error("Invalid Roll")
                        
                        # DELETE
                        if st.button("🗑️ Delete", key=f"del_{mac}"):
                            # Use session state to show confirmation below? 
                            # Streamlit popover closes on interaction. 
                            # Simulating confirmation via a secondary check inside is hard.
                            # We will rely on immediate action or a "Confirm Delete" checkbox pattern.
                            db.delete_student(mac)
                            st.rerun()

                        # BLOCK
                        if st.button("🚫 Block", key=f"bl_{mac}"):
                            db.block_mac(mac) # Moves to blocklist, removes from students
                            st.rerun()
            st.divider()

# ==========================================
# TAB 3: VIEW REGISTRY (Simple View)
# ==========================================
if not st.session_state.finalized_mode:
    with tab3:
        # User requested specific "Three vertical dots" here? 
        # I implemented the detailed list in Tab 2. 
        # This tab can just be a clean dataframe view without seq_no.
        st.header("Registry View")
        reg_df = db.get_all_registered()
        if not reg_df.empty:
            st.dataframe(reg_df[['name', 'roll_no', 'mac']], hide_index=True, use_container_width=True)
        else:
            st.info("Empty Registry")

# ==========================================
# TAB 4: BLOCKLIST (Persistent)
# ==========================================
if not st.session_state.finalized_mode:
    with tab4:
        st.header("Blocklist Management")
        
        blocked_macs = db.get_blocklist()
        
        if not blocked_macs:
            st.success("Blocklist is empty.")
        else:
            for b_mac in blocked_macs:
                c1, c2 = st.columns([4, 2])
                c1.write(f"🔒 {b_mac}")
                
                # CONFIRMATION LOGIC
                # Using session state key for specific mac confirmation
                confirm_key = f"confirm_unblock_{b_mac}"
                
                if st.session_state.get(confirm_key, False):
                    c2.warning("Are you sure?")
                    col_y, col_n = c2.columns(2)
                    if col_y.button("Yes", key=f"y_{b_mac}"):
                        db.unblock_mac(b_mac)
                        st.session_state[confirm_key] = False
                        st.rerun()
                    if col_n.button("No", key=f"n_{b_mac}"):
                        st.session_state[confirm_key] = False
                        st.rerun()
                else:
                    if c2.button("Remove", key=f"rm_{b_mac}"):
                        st.session_state[confirm_key] = True
                        st.rerun()
                st.divider()



# ==========================================
# TAB 6: ANALYTICS & REPORTS
# ==========================================
if not st.session_state.finalized_mode:
    
    with tab6:
        st.header("📊 Attendance Analytics")
        
        # 1. Load Data with Debugging
        CSV_FILE = "attendance_master.csv"
        
        # Check if file exists
        if not os.path.exists(CSV_FILE):
            st.warning(f"⚠️ Data file '{CSV_FILE}' not found. Please run a session and save attendance first.")
            st.stop() # Stop here if no file
            
        try:
            df_master = pd.read_csv(CSV_FILE)
            # Check if file is actually empty (has headers but no rows)
            if df_master.empty:
                st.info("ℹ️ The attendance file exists but contains no records yet.")
                st.stop()
                
            # Convert Date
            df_master['Date_Obj'] = pd.to_datetime(df_master['Date'])
            
        except Exception as e:
            st.error(f"❌ Error reading data file: {e}")
            st.stop()

        # If we reached here, we have data!
        # Sub-Tabs for Teacher vs Student View
        sub_t1, sub_t2 = st.tabs(["👨‍🏫 Teacher Dashboard", "🎓 Student Portal"])

        # --- TEACHER VIEW ---
        with sub_t1:
            c_filt1, c_filt2 = st.columns(2)
            
            # Subject Filter
            # Handle case where Subject column might be missing or empty
            if 'Subject' in df_master.columns:
                sub_list = ["All"] + list(df_master['Subject'].unique())
                sel_sub = c_filt1.selectbox("Filter by Subject", sub_list)
            else:
                sel_sub = "All"
                c_filt1.warning("Subject column missing in CSV.")
            
            # Date Range Filter
            try:
                d_min = df_master['Date_Obj'].min().date()
                d_max = df_master['Date_Obj'].max().date()
                sel_dates = c_filt2.date_input("Date Range", [d_min, d_max])
            except:
                sel_dates = []
                c_filt2.info("Date data invalid.")
            
            # Apply Filters
            df_filt = df_master.copy()
            if sel_sub != "All":
                df_filt = df_filt[df_filt['Subject'] == sel_sub]
            
            if isinstance(sel_dates, list) and len(sel_dates) == 2:
                df_filt = df_filt[
                    (df_filt['Date_Obj'].dt.date >= sel_dates[0]) & 
                    (df_filt['Date_Obj'].dt.date <= sel_dates[1])
                ]

            st.divider()

            # Search Specific Student
            search_q = st.text_input("🔍 Search Student (Name or Roll No)")
            
            if search_q:
                # INDIVIDUAL STATS
                res = df_filt[
                    df_filt['Name'].str.contains(search_q, case=False, na=False) | 
                    df_filt['Roll'].astype(str).str.contains(search_q, na=False)
                ]
                
                if not res.empty:
                    tot = len(res)
                    pres = len(res[res['Status'] == 'Present'])
                    pct = int((pres/tot)*100) if tot > 0 else 0
                    
                    k1, k2, k3 = st.columns(3)
                    k1.metric("Total Sessions", tot)
                    k2.metric("Present", pres)
                    k3.metric("Attendance %", f"{pct}%", delta_color="normal" if pct > 75 else "inverse")
                    
                    st.dataframe(res[['Date', 'Time', 'Subject', 'Status']].sort_values('Date', ascending=False), use_container_width=True)
                else:
                    st.info("No records found for that search.")
            
            else:
                # CLASS OVERVIEW
                if not df_filt.empty:
                    # 1. Overall Stats
                    total_recs = len(df_filt)
                    total_pres = len(df_filt[df_filt['Status'] == 'Present'])
                    avg_att = int((total_pres/total_recs)*100) if total_recs > 0 else 0
                    st.metric("Class Average Attendance", f"{avg_att}%")

                    # 2. Chart: Attendance per Day
                    # Check for Plotly
                    try:
                        daily = df_filt.groupby('Date')['Status'].apply(lambda x: (x == 'Present').sum()).reset_index(name='Present Count')
                        daily['Total'] = df_filt.groupby('Date')['Status'].count().values
                        
                        fig = px.bar(daily, x='Date', y=['Present Count', 'Total'], barmode='group', title="Attendance Trends")
                        st.plotly_chart(fig, use_container_width=True)
                    except Exception as e:
                        st.warning(f"Could not load chart: {e}")

                    # 3. Detailed List
                    st.subheader("📝 Session Details")
                    days = sorted(df_filt['Date'].unique(), reverse=True)
                    for d in days:
                        d_data = df_filt[df_filt['Date'] == d]
                        p_count = len(d_data[d_data['Status'] == 'Present'])
                        
                        with st.expander(f"{d} - Present: {p_count} / {len(d_data)}"):
                            st.dataframe(d_data[['Name', 'Roll', 'Status', 'Time']], hide_index=True)
                else:
                    st.info("No data available for the selected filters.")

        # --- STUDENT VIEW (Calendar) ---
        with sub_t2:
            st.info("Enter your details to see your visual attendance calendar.")
            
            col_s1, col_s2 = st.columns(2)
            s_roll = col_s1.text_input("Enter Roll No")
            s_sub = col_s2.selectbox("Select Subject", df_master['Subject'].unique(), key="s_cal_sub")

            if s_roll:
                my_recs = df_master[
                    (df_master['Roll'].astype(str) == s_roll) & 
                    (df_master['Subject'] == s_sub)
                ]
                
                if not my_recs.empty:
                    # Summary
                    p = len(my_recs[my_recs['Status'] == 'Present'])
                    t = len(my_recs)
                    pc = int((p/t)*100)
                    
                    st.markdown(f"### Overall: **{pc}%** ({p}/{t})")
                    if pc < 75: st.error("⚠️ Short Attendance (<75%)")
                    else: st.success("✅ Good Standing")
                    
                    st.divider()
                    
                    # CALENDAR RENDERER
                    st.write("### 📅 Attendance Calendar")
                    
                    # Selector for Month/Year
                    now = datetime.date.today()
                    c_m, c_y = st.columns(2)
                    sel_m = c_m.selectbox("Month", range(1, 13), index=now.month-1)
                    sel_y = c_y.number_input("Year", value=now.year)
                    
                    # Get Month Matrix
                    cal = calendar.monthcalendar(sel_y, sel_m)
                    
                    # Custom Grid CSS
                    st.markdown("""
                    <style>
                    .day-box { border: 1px solid #444; height: 80px; padding: 5px; border-radius: 5px; text-align: center; }
                    .day-pres { background-color: rgba(0,255,0,0.2); border: 2px solid green; }
                    .day-abs { background-color: rgba(255,0,0,0.2); border: 2px solid red; }
                    .day-num { font-weight: bold; font-size: 1.1em; margin-bottom: 5px; }
                    </style>
                    """, unsafe_allow_html=True)
                    
                    # Render Grid
                    cols = st.columns(7)
                    days_header = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]