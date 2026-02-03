import streamlit as st
import pandas as pd
import time
import re
import os
import db_manager as db
import scanner

# --- SETUP & STATE ---
st.set_page_config(page_title="AirMark Attendance", layout="wide", page_icon="📡")

if 'running' not in st.session_state:
    st.session_state.running = False
if 'scan_cycles' not in st.session_state:
    st.session_state.scan_cycles = 0
if 'review_mode' not in st.session_state:
    st.session_state.review_mode = False
if 'subject' not in st.session_state:
    st.session_state.subject = "NetworkSecurity"
if 'manual_overrides' not in st.session_state:
    st.session_state.manual_overrides = {} # Stores {mac: 'Present'/'Absent'}

# Initialize Master DB
db.init_master_db()

# --- UTILS ---
def validate_mac(mac):
    # Regex for standard MAC address (XX:XX:XX:XX:XX:XX)
    return re.match(r"^([0-9A-Fa-f]{2}[:]){5}([0-9A-Fa-f]{2})$", mac)

def categorize_status(count, max_cycles):
    if max_cycles == 0: return "Absent", "grey"
    ratio = count / max_cycles
    
    if ratio > (2/3):
        return "Present", "green"
    elif ratio >= (1/3):
        return "Action Required", "orange"
    elif ratio > 0:
        return "Suspicious", "red"
    else:
        return "Absent", "grey"

# --- TABS ---
tab1, tab2, tab3 = st.tabs(["📡 Live Session", "📝 Register Student", "📊 View Registry"])

# ==========================================
# TAB 2: REGISTER STUDENT
# ==========================================
with tab2:
    st.header("Register New Student")
    with st.form("reg_form", clear_on_submit=False):
        c1, c2 = st.columns(2)
        mac_in = c1.text_input("MAC Address (Format XX:XX:XX:XX:XX:XX)").upper().strip()
        name_in = c2.text_input("Student Name")
        roll_in = st.text_input("Roll No / Enrollment No")
        
        submit_reg = st.form_submit_button("Register")
        
        if submit_reg:
            if not validate_mac(mac_in):
                st.error("❌ Invalid MAC Address format.")
            elif not name_in or not roll_in:
                st.warning("⚠️ Please fill all fields.")
            elif not db.is_roll_no_unique(roll_in):
                st.error(f"❌ Roll No {roll_in} already exists!")
            else:
                success, msg = db.register_student(mac_in, name_in, roll_in)
                if success:
                    st.success(f"✅ Registered {name_in} successfully!")
                else:
                    st.error(f"Database Error: {msg}")

# ==========================================
# TAB 3: VIEW REGISTRY
# ==========================================
with tab3:
    st.header("Registered Students Database")
    if st.button("Refresh List"):
        st.rerun()
    
    reg_df = db.get_all_registered()
    if not reg_df.empty:
        st.dataframe(reg_df, use_container_width=True)
    else:
        st.info("No students registered yet.")

# ==========================================
# TAB 1: LIVE SESSION (MAIN)
# ==========================================
with tab1:
    st.session_state.subject = st.sidebar.text_input("Subject Name", st.session_state.subject)
    session_db_path = db.get_session_db_name(st.session_state.subject)

    # --- SIDEBAR CONTROLS ---
    with st.sidebar:
        st.divider()
        if not st.session_state.running and not st.session_state.review_mode:
            if st.button("▶️ START SESSION", type="primary", use_container_width=True):
                st.session_state.running = True
                st.session_state.scan_cycles = 0
                st.session_state.manual_overrides = {}
                db.init_session_db(session_db_path)
                st.rerun()
        
        elif st.session_state.running:
            st.info(f"Cycles Run: {st.session_state.scan_cycles}")
            if st.button("🛑 STOP & REVIEW", type="secondary", use_container_width=True):
                st.session_state.running = False
                st.session_state.review_mode = True
                st.rerun()
                
        # Export Logs Button
        if os.path.exists(session_db_path):
            st.divider()
            with open(session_db_path, "rb") as f:
                st.download_button("📥 Share Logs (Raw DB)", f, file_name=session_db_path)

    # --- PHASE 1: LIVE MONITORING ---
    if st.session_state.running:
        st.subheader(f"🔴 Live Monitoring: {st.session_state.subject}")
        
        # 1. SCAN
        with st.spinner("Scanning network..."):
            active_devs = scanner.get_active_devices()
            st.session_state.scan_cycles += 1
            db.update_session_log(session_db_path, active_devs)
        
        # 2. FETCH DATA
        reg_df = db.get_all_registered()
        log_df = db.get_session_data(session_db_path)
        
        # 3. PROCESS LISTS
        active_macs = [d['mac'] for d in active_devs]
        
        # Known Online
        known_online = log_df[(log_df['mac'].isin(active_macs)) & (log_df['is_unknown'] == 0)]
        # Unknown Online
        unknown_online = log_df[(log_df['mac'].isin(active_macs)) & (log_df['is_unknown'] == 1)]
        # Known Offline (Registered but not in active_macs)
        if not reg_df.empty:
            offline_df = reg_df[~reg_df['mac'].isin(active_macs)]
        else:
            offline_df = pd.DataFrame()

        # 4. STATS METRICS
        m1, m2, m3 = st.columns(3)
        total_known = len(reg_df)
        m1.metric("Known Online", f"{len(known_online)} / {total_known}")
        m2.metric("Unknown Online", len(unknown_online))
        m3.metric("Offline", len(offline_df))
        
        # 5. DISPLAY TABLES
        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown("### ✅ Known Online")
            if not known_online.empty:
                st.dataframe(known_online[['name', 'roll_no', 'mac']], hide_index=True)
            else:
                st.write("None")
                
        with c2:
            st.markdown("### ⚠️ Unknown Online")
            if not unknown_online.empty:
                st.dataframe(unknown_online[['mac', 'first_seen']], hide_index=True)
            else:
                st.write("None")
                
        with c3:
            st.markdown("### ❌ Offline")
            if not offline_df.empty:
                st.dataframe(offline_df[['name', 'roll_no']], hide_index=True)
            else:
                st.write("None")
        
        # Auto Refresh Loop
        time.sleep(2)
        st.rerun()

    # --- PHASE 2: POST-SESSION REVIEW ---
    elif st.session_state.review_mode:
        st.subheader("🧐 Session Review & Finalization")
        
        max_cycles = st.session_state.scan_cycles
        st.caption(f"Total Scan Cycles: {max_cycles}")
        
        # Load Data
        log_df = db.get_session_data(session_db_path)
        reg_df = db.get_all_registered()
        
        # Merge logs with master to ensure everyone is listed (even those with 0 count)
        full_df = pd.merge(reg_df, log_df[['mac', 'count']], on='mac', how='left').fillna({'count': 0})
        
        # Also get unknown devices from logs
        unknown_df = log_df[log_df['is_unknown'] == 1].copy()
        
        # --- SECTION A: REGISTERED STUDENTS ---
        st.markdown("### 1. Registered Students Verification")
        
        # Container for iterating students
        for index, row in full_df.iterrows():
            mac = row['mac']
            count = row['count']
            
            # Determine System Status
            sys_status, color = categorize_status(count, max_cycles)
            
            # Check Manual Override
            final_status = st.session_state.manual_overrides.get(mac, sys_status)
            
            # Only show Action Required, Suspicious, or if manually toggled, or list all?
            # User wants to list all Categorically.
            
            # UI Row
            with st.container():
                c1, c2, c3, c4 = st.columns([2, 1, 2, 2])
                c1.write(f"**{row['name']}** ({row['roll_no']})")
                c1.caption(mac)
                
                c2.write(f"Cycles: {int(count)}/{max_cycles}")
                
                # Status Indicator
                if final_status == "Present":
                    c3.success("Present")
                elif final_status == "Absent":
                    c3.error("Absent")
                elif final_status == "Suspicious":
                    c3.warning("Suspicious (Low Count)")
                else:
                    c3.info("Action Required")
                
                # Action Buttons
                if c4.button("✅", key=f"p_{mac}"):
                    st.session_state.manual_overrides[mac] = "Present"
                    st.rerun()
                if c4.button("❌", key=f"a_{mac}"):
                    st.session_state.manual_overrides[mac] = "Absent"
                    st.rerun()
                st.divider()

        # --- SECTION B: UNKNOWN DEVICES ---
        st.markdown("### 2. Unknown Devices")
        if not unknown_df.empty:
            for index, row in unknown_df.iterrows():
                mac = row['mac']
                count = row['count']
                sys_status, color = categorize_status(count, max_cycles)
                final_status = st.session_state.manual_overrides.get(mac, sys_status)
                
                with st.expander(f"Unknown: {mac} (Status: {final_status})"):
                    col_a, col_b = st.columns(2)
                    
                    # Quick Register
                    with col_a:
                        st.write("Add to Database:")
                        u_name = st.text_input("Name", key=f"nm_{mac}")
                        u_roll = st.text_input("Roll No", key=f"rl_{mac}")
                        if st.button("Save & Link", key=f"sv_{mac}"):
                            if u_name and u_roll:
                                suc, msg = db.register_student(mac, u_name, u_roll)
                                if suc:
                                    st.success("Registered!")
                                    # Update log to known
                                    conn = sqlite3.connect(session_db_path)
                                    conn.execute("UPDATE session_logs SET name=?, roll_no=?, is_unknown=0 WHERE mac=?", 
                                                 (u_name, u_roll, mac))
                                    conn.commit()
                                    conn.close()
                                    st.rerun()
                                else:
                                    st.error(msg)
                    
                    # Manual Attendance
                    with col_b:
                        st.write("Manual Action:")
                        if st.button("Mark Present", key=f"ump_{mac}"):
                            st.session_state.manual_overrides[mac] = "Present"
                            st.rerun()
                        if st.button("Mark Absent", key=f"uma_{mac}"):
                            st.session_state.manual_overrides[mac] = "Absent"
                            st.rerun()

        # --- SECTION C: FINAL SUBMISSION ---
        st.markdown("### 3. Finalize Attendance")
        
        if st.button("💾 Submit & Generate Report", type="primary"):
            # Prepare Final Data
            final_data = []
            
            # Process Registered
            for index, row in full_df.iterrows():
                status = st.session_state.manual_overrides.get(row['mac'], categorize_status(row['count'], max_cycles)[0])
                # Map Suspicious/Action Required to Absent if not manually fixed? 
                # Usually: Suspicious -> Absent unless fixed. Action Req -> Absent unless fixed.
                # Logic: If status is NOT Present, it is Absent.
                is_present = "Present" if status == "Present" else "Absent"
                
                final_data.append({
                    'Name': row['name'],
                    'Roll No': row['roll_no'],
                    'MAC': row['mac'],
                    'Status': is_present
                })
            
            # Process Unknowns who were marked Present manually
            for index, row in unknown_df.iterrows():
                if st.session_state.manual_overrides.get(row['mac']) == "Present":
                     final_data.append({
                        'Name': row['name'] if row['name'] != "Unknown" else f"Unknown ({row['mac']})",
                        'Roll No': row['roll_no'],
                        'MAC': row['mac'],
                        'Status': "Present"
                    })
            
            final_df = pd.DataFrame(final_data)
            
            # 1. Visualization
            st.subheader("Attendance Overview")
            status_counts = final_df['Status'].value_counts()
            st.bar_chart(status_counts)
            
            # 2. Save Final DB
            att_db_name = db.save_final_attendance(st.session_state.subject, final_df)
            
            # 3. Export CSV
            present_only = final_df[final_df['Status'] == 'Present'][['Name', 'Roll No']]
            csv = present_only.to_csv(index=False).encode('utf-8')
            
            st.download_button(
                "📥 Download Final Attendance List (CSV)",
                csv,
                f"{st.session_state.subject}_Attendance.csv",
                "text/csv",
                key='download-csv'
            )
            
            st.success(f"Attendance saved to {att_db_name}")
            
            # Close Session Button
            if st.button("❌ Close Session & Clear Logs"):
                st.session_state.running = False
                st.session_state.review_mode = False
                st.session_state.scan_cycles = 0
                st.session_state.manual_overrides = {}
                st.rerun()

    else:
        st.info("👈 Select a Subject in the sidebar and click Start Session.")