import streamlit as st
import pandas as pd
import time
import datetime
import re
import os
import db_manager as db
import scanner
from streamlit_autorefresh import st_autorefresh 

# --- SETUP & STATE ---
st.set_page_config(page_title="AirMark Attendance", layout="wide", page_icon="📡")
# --- 1. CUSTOM CSS FOR "DASHING" TITLE & ANIMATION ---
st.markdown("""
    <style>
    /* Gradient Title */
    .wave-title {
        font-family: 'Helvetica Neue', sans-serif;
        font-size: 3rem;
        font-weight: 800;
        text-align: center;
        background: -webkit-linear-gradient(45deg, #00d2ff, #3a7bd5, #ffffff);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0px;
        margin-top: -20px;
    }
    .wave-subtitle {
        text-align: center;
        color: #b0c4de;
        font-size: 1.2rem;
        margin-top: -10px;
        margin-bottom: 30px;
    }
    
    /* Static Tick/Icon */
    .sync-icon {
        font-size: 2.5rem;
        text-align: center;
        margin-top: 15px;
    }

    /* Rotating Spinner Animation */
    @keyframes spin {
        0% { transform: rotate(0deg); }
        100% { transform: rotate(360deg); }
    }
    .sync-spinner {
        font-size: 2.5rem;
        display: inline-block;
        animation: spin 1.5s linear infinite;
        margin-top: 15px;
        text-align: center;
    }
    </style>
""", unsafe_allow_html=True)

if 'start_time' not in st.session_state: st.session_state.start_time = None
if 'running' not in st.session_state: st.session_state.running = False
if 'scan_cycles' not in st.session_state: st.session_state.scan_cycles = 0
if 'review_mode' not in st.session_state: st.session_state.review_mode = False
if 'manual_overrides' not in st.session_state: st.session_state.manual_overrides = {}
if 'blocklist' not in st.session_state: st.session_state.blocklist = set()
if 'prefill_mac' not in st.session_state: st.session_state.prefill_mac = ""

db.init_master_db()

# --- UTILS ---
def validate_mac(mac):
    return re.match(r"^([0-9A-Fa-f]{2}[:]){5}([0-9A-Fa-f]{2})$", mac)

# FIX: New Strict Status Logic
def categorize_status(count, max_cycles):
    if max_cycles == 0: return "Absent", "grey"
    
    ratio = count / max_cycles
    
    if ratio >= 0.75: # Present > 75%
        return "Present", "green"
    elif ratio >= 0.25: # Between 25% and 75% (Late Join/Early Leave)
        return "Partial Attendance", "orange" # Formerly Action Required
    elif count > 0: # Less than 25% but appeared at least once
        return "Suspicious (Fly-by)", "red"
    else:
        return "Absent", "grey"
    # --- HEADER LAYOUT ---
# Create 3 columns: [Status Icon] [Title] [Empty Spacer]
head_c1, head_c2, head_c3 = st.columns([1, 8, 1])

with head_c1:
    # This placeholder will hold the rotating icon/tick
    status_placeholder = st.empty()
    # Default State (Idle)
    if not st.session_state.running:
        status_placeholder.markdown('<div class="sync-icon">📡</div>', unsafe_allow_html=True)

with head_c2:
    st.markdown('<h1 class="wave-title">WAVE</h1>', unsafe_allow_html=True)
    st.markdown('<div class="wave-subtitle">Wi-Fi Attendance Verification Engine</div>', unsafe_allow_html=True)

# --- TABS ---
# UPDATE: Added "🏫 Manage Subjects" as Tab 5
tab1, tab2, tab5, tab3, tab4 = st.tabs(["📡 Live Session", "🛠️ Manage Students", "🏫 Manage Subjects", "📊 View Registry", "🚫 Blocklist"])

# ==========================================
# TAB 5: MANAGE SUBJECTS (NEW SECTION)
# ==========================================
with tab5:
    st.header("🏫 Faculty & Subject Database")
    
    c_add, c_view = st.columns(2)
    
    # 1. ADD SUBJECT
    with c_add:
        st.subheader("Add New Subject")
        with st.form("sub_form", clear_on_submit=True):
            sub_name = st.text_input("Subject Name (e.g. NetworkSecurity)")
            fac_name = st.text_input("Faculty Name (e.g. Prof. Smith)")
            
            if st.form_submit_button("Add to Database"):
                if sub_name and fac_name:
                    # Sanitize subject name (remove spaces for DB file safety)
                    safe_sub = "".join(x for x in sub_name if x.isalnum())
                    success, msg = db.add_faculty_subject(safe_sub, fac_name)
                    if success: st.success(f"✅ Added {safe_sub}")
                    else: st.error(msg)
                else:
                    st.warning("Enter both Subject and Faculty Name.")

    # 2. REMOVE SUBJECT & VIEW
    with c_view:
        st.subheader("Current Subjects")
        fac_df = db.get_all_faculty()
        
        if not fac_df.empty:
            st.dataframe(fac_df[['subject', 'faculty_name']], hide_index=True, use_container_width=True)
            
            st.divider()
            st.write("**Remove Subject**")
            # Dropdown to select subject to remove
            opts = fac_df['subject'].tolist()
            del_sub = st.selectbox("Select Subject to Remove", opts)
            
            if st.button("❌ Remove Selected"):
                db.remove_faculty_subject(del_sub)
                st.rerun()
        else:
            st.info("No subjects added yet.")
# ==========================================
# TAB 1: LIVE SESSION
# ==========================================
with tab1:
    # 1. FETCH DYNAMIC SUBJECTS
    db_subjects = db.get_faculty_subjects_list()
    
    # Fallback if DB is empty
    if not db_subjects:
        subject_options = ["General - Default"]
    else:
        subject_options = db_subjects

    # 2. SELECTBOX
    # Format is "Subject - Faculty". We split it to get just the Subject for the DB filename.
    selected_full = st.sidebar.selectbox("Select Class", subject_options)
    
    # Extract just the subject part (before the " - ")
    if " - " in selected_full:
        selected_subject = selected_full.split(" - ")[0]
        current_faculty = selected_full.split(" - ")[1]
        st.sidebar.caption(f"Faculty: {current_faculty}")
    else:
        selected_subject = selected_full

    session_db_path = db.get_session_db_name(selected_subject)

    with st.sidebar:
        st.divider()
        if not st.session_state.running and not st.session_state.review_mode:
            if st.button("▶️ START SESSION", type="primary", use_container_width=True):
                st.session_state.running = True
                st.session_state.start_time = time.time()
                st.session_state.scan_cycles = 0
                st.session_state.manual_overrides = {}
                # FIX: Wipe old logs for a fresh start
                db.init_session_db(session_db_path)
                db.reset_session_table(session_db_path) 
                st.rerun()
        
        elif st.session_state.running:
            st_autorefresh(interval=10000, key="attendance_ping")
            elapsed = time.time() - st.session_state.start_time
            st.metric("Session Duration", str(datetime.timedelta(seconds=int(elapsed))))
            st.metric("Total Cycles", st.session_state.scan_cycles)
            
            if st.button("🛑 STOP & REVIEW", type="secondary", use_container_width=True):
                st.session_state.running = False
                st.session_state.review_mode = True
                st.rerun()

    if st.session_state.running:
        st.subheader(f"🔴 Live Monitoring: {selected_subject}")
        
        # --- ANIMATED SCAN LOGIC ---
        
        # 1. Start: Show Rotating Spinner
        # We use a div with class 'sync-spinner' which triggers the CSS animation
        status_placeholder.markdown('<div class="sync-spinner">🔄</div>', unsafe_allow_html=True)
        
        # 2. Perform Blocking Scan
        with st.spinner("Broadcasting Ping..."):
            active_devs = scanner.get_active_devices()
            allowed_devs = [d for d in active_devs if d['mac'] not in st.session_state.blocklist]
            st.session_state.scan_cycles += 1
            db.update_session_log(session_db_path, allowed_devs)
        
        # 3. End: Show Static Green Tick
        status_placeholder.markdown('<div class="sync-icon">✅</div>', unsafe_allow_html=True)
        
        # ... (Rest of your table display code) ...
        
        # 1. SCAN
        with st.spinner("Scanning..."):
            active_devs = scanner.get_active_devices()
            # Filter Blocklist
            allowed_devs = [d for d in active_devs if d['mac'] not in st.session_state.blocklist]
            st.session_state.scan_cycles += 1
            db.update_session_log(session_db_path, allowed_devs)
        
        # 2. PROCESS LISTS
        log_df = db.get_session_data(session_db_path) # History of session
        reg_df = db.get_all_registered() # All students
        
        # Extract MACs currently online (from the immediate scan result)
        current_active_macs = [d['mac'] for d in allowed_devs]
        
        # FIX: Separate Known Online vs Offline based on CURRENT scan
        known_online = reg_df[reg_df['mac'].isin(current_active_macs)]
        known_offline = reg_df[~reg_df['mac'].isin(current_active_macs)]
        
        # Unknowns are in the log but not in registered list
        unknowns = log_df[(log_df['is_unknown'] == 1) & (log_df['mac'].isin(current_active_macs))]

        # 3. DISPLAY
        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown(f"### 🟢 Active Now ({len(known_online)})")
            if not known_online.empty:
                # Merge with log to get 'last_seen'
                disp_df = pd.merge(known_online, log_df[['mac', 'last_seen', 'count']], on='mac', how='left')
                st.dataframe(disp_df[['name', 'last_seen']], hide_index=True)
            else: st.caption("No registered students online.")
            
        with c2:
            st.markdown(f"### 🔴 Offline ({len(known_offline)})")
            if not known_offline.empty:
                st.dataframe(known_offline[['name', 'roll_no']], hide_index=True)
            else: st.caption("All students present.")

        with c3:
            st.markdown(f"### ⚠️ Unknown ({len(unknowns)})")
            for _, row in unknowns.iterrows():
                u_mac = row['mac']
                with st.expander(f"{u_mac}", expanded=True):
                    st.caption(f"Last Seen: {row['last_seen']}")
                    if st.button("➕ Add", key=f"add_{u_mac}"):
                        st.session_state.prefill_mac = u_mac
                        st.info("Copied! Go to 'Manage Students'.")
                    if st.button("🚫 Block", key=f"blk_{u_mac}"):
                        st.session_state.blocklist.add(u_mac)
                        st.rerun()

    # ==========================================
    # PHASE 2: REVIEW (Updated for Unknowns)
    # ==========================================
    elif st.session_state.review_mode:
        st.subheader("🧐 Session Review")
        
        log_df = db.get_session_data(session_db_path)
        reg_df = db.get_all_registered()
        
        # 1. Merge Registered with Logs
        known_df = pd.merge(reg_df, log_df[['mac', 'count']], on='mac', how='left').fillna(0)
        
        # 2. Identify Unknowns
        unknown_mask = ~log_df['mac'].isin(reg_df['mac'])
        unknown_df = log_df[unknown_mask].copy()
        
        final_data_list = []
        
        # --- SECTION A: REGISTERED STUDENTS ---
        st.markdown("### 📋 Registered Students")
        for _, row in known_df.iterrows():
            mac = row['mac']
            count = int(row['count'])
            sys_status, color = categorize_status(count, st.session_state.scan_cycles)
            final_status = st.session_state.manual_overrides.get(mac, sys_status)
            
            with st.container():
                c1, c2, c3, c4 = st.columns([2, 1, 2, 1])
                c1.write(f"**{row['name']}** ({row['roll_no']})")
                c2.write(f"{count} / {st.session_state.scan_cycles}")
                
                if final_status == "Present": c3.success(f"Present")
                elif final_status == "Partial Attendance": c3.warning(f"Partial")
                elif final_status == "Suspicious (Fly-by)": c3.error(f"Suspicious")
                else: c3.info("Absent")
                
                if c4.button("Toggle", key=f"tg_{mac}"):
                    st.session_state.manual_overrides[mac] = "Absent" if final_status == "Present" else "Present"
                    st.rerun()
            st.divider()
            
            final_data_list.append({
                'Name': row['name'], 
                'Roll': row['roll_no'], 
                'MAC': mac, 
                'Status': final_status
            })

        # --- SECTION B: UNKNOWN DEVICES (UPDATED) ---
        if not unknown_df.empty:
            st.markdown("### ⚠️ Unknown Devices Detected")
            for _, row in unknown_df.iterrows():
                mac = row['mac']
                count = int(row['count'])
                
                # Check manual override status (Default: Unknown)
                final_status = st.session_state.manual_overrides.get(mac, "Unknown")

                with st.container():
                    c1, c2, c3, c4 = st.columns([2, 1, 2, 2])
                    
                    c1.write(f"**{mac}**") 
                    c1.caption(f"Last Seen: {row['last_seen']}")
                    c2.write(f"{count} / {st.session_state.scan_cycles}")
                    
                    # Status Display
                    if final_status == "Present": c3.success("Marked Present")
                    elif final_status == "Absent": c3.error("Marked Absent")
                    else: c3.warning("Unknown / Action Needed")

                    # ACTION BUTTONS
                    with c4:
                        # 1. Add (Redirect)
                        if st.button("➕ Add", key=f"add_rev_{mac}"):
                            st.session_state.prefill_mac = mac
                            st.info("Copied! Go to 'Manage Students'.")
                        
                        # 2. Block
                        if st.button("🚫 Block", key=f"blk_rev_{mac}"):
                            st.session_state.blocklist.add(mac)
                            st.rerun()
                            
                        # 3. Toggle Status (Present <-> Absent)
                        # If currently Unknown or Absent -> Toggle to Present
                        # If currently Present -> Toggle to Absent
                        btn_label = "✅ Mark Present" if final_status != "Present" else "❌ Mark Absent"
                        if st.button(btn_label, key=f"t_unk_{mac}"):
                            if final_status == "Present":
                                st.session_state.manual_overrides[mac] = "Absent"
                            else:
                                st.session_state.manual_overrides[mac] = "Present"
                            st.rerun()

                st.divider()
                
                # SAVE LOGIC: Only save Unknowns if explicitly marked Present
                if final_status == "Present":
                    final_data_list.append({
                        'Name': f"Unknown ({mac})", 
                        'Roll': "N/A", 
                        'MAC': mac, 
                        'Status': "Present"
                    })

        # --- FINAL SUBMIT ---
        if st.button("💾 Finalize & Save Report", type="primary"):
            # 1. Save to Master CSV
            db.save_final_attendance(selected_subject, pd.DataFrame(final_data_list))
            
            # 2. AUTO-DELETE LOG FILE
            # Close any existing connections first (handled by db_manager, but good practice to be safe)
            try:
                if os.path.exists(session_db_path):
                    os.remove(session_db_path)
                    st.toast(f"🧹 Temporary log file deleted: {session_db_path}")
            except Exception as e:
                st.warning(f"Could not delete temp file: {e}")

            # 3. Success Message & Reset
            st.success("✅ Attendance Saved to Master CSV!")
            
            # # Optional: Return to main screen after 2 seconds
            # time.sleep(2)
            # st.session_state.review_mode = False
            # st.rerun()

# ==========================================
# TAB 2: MANAGE STUDENTS (Update Log on Save)
# ==========================================
with tab2:
    st.header("Manage Students")
    c_add, c_rem = st.columns(2)
    
    with c_add:
        st.subheader("Add / Edit")
        with st.form("reg"):
            mac = st.text_input("MAC", value=st.session_state.prefill_mac).upper().strip()
            name = st.text_input("Name")
            roll = st.text_input("Roll No")
            if st.form_submit_button("Save"):
                suc, msg = db.register_student(mac, name, roll)
                if suc: 
                    st.success(f"Saved {name}")
                    st.session_state.prefill_mac = ""
                    # FIX: Update the live session log immediately
                    if st.session_state.running or st.session_state.review_mode:
                        db.update_log_after_registration(session_db_path, mac, name, roll)
                else: st.error(msg)
                
    with c_rem:
        st.subheader("Remove")
        r_df = db.get_all_registered()
        if not r_df.empty:
            opts = {f"{r['name']} - {r['mac']}": r['mac'] for _,r in r_df.iterrows()}
            sel = st.selectbox("Select", list(opts.keys()))
            if st.button("Delete"):
                db.delete_student(opts[sel])
                st.rerun()

# ==========================================
# TAB 3: REGISTRY (Live Stats)
# ==========================================
with tab3:
    st.header("Registry Status")
    if st.button("Refresh"): st.rerun()
    
    reg_df = db.get_all_registered()
    
    # FIX: Merge with current session logs to show live stats
    if st.session_state.running or st.session_state.review_mode:
        log_df = db.get_session_data(session_db_path)
        if not log_df.empty and not reg_df.empty:
            # Merge to get count
            reg_df = pd.merge(reg_df, log_df[['mac', 'count']], on='mac', how='left').fillna(0)
            # Create "Participation" column
            total = st.session_state.scan_cycles
            reg_df['Participation'] = reg_df['count'].apply(lambda x: f"{int(x)} / {total}")
        else:
            reg_df['Participation'] = "0 / 0"
    
    st.dataframe(reg_df, use_container_width=True)

# TAB 4: Blocklist (Untouched)
with tab4:
    st.header("Blocklist")
    for b in list(st.session_state.blocklist):
        c1, c2 = st.columns([4,1])
        c1.write(b)
        if c2.button("Unblock", key=f"u_{b}"):
            st.session_state.blocklist.remove(b)
            st.rerun()