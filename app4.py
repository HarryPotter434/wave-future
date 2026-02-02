import streamlit as st
import pandas as pd
import sqlite3
import time
from index4 import get_active_devices

# --- 1. INITIALIZATION ---
if 'running' not in st.session_state:
    st.session_state.running = False
if 'start_time' not in st.session_state:
    st.session_state.start_time = None
if 'register_mac' not in st.session_state:
    st.session_state.register_mac = ""

# --- 2. DATABASE SETUP ---


def init_db():
    
    conn = sqlite3.connect('students.db', check_same_thread=False)
    # Ensure timestamp column exists
    conn.execute('''CREATE TABLE IF NOT EXISTS students 
                 (mac TEXT PRIMARY KEY, name TEXT, roll_no TEXT, timestamp TEXT)''')
    return conn
    
    conn = sqlite3.connect('students.db', check_same_thread=False)
    conn.execute('CREATE TABLE IF NOT EXISTS students (mac TEXT PRIMARY KEY, name TEXT, roll_no TEXT)')
    return conn
db = init_db()

# --- 3. SIDEBAR CONTROLS ---
with st.sidebar:
    import datetime

# --- SIDEBAR EXPORT SECTION ---
with st.sidebar:
    st.divider()
    st.subheader("📊 Export for Analysis")
    import datetime

# --- SIDEBAR EXPORT SECTION ---
with st.sidebar:
    st.divider()
    st.subheader("📊 Export for Analysis")
    
    # # Fetch data exactly as you requested: name, roll_no, mac, timestamp
    # try:
    #     df_export = pd.read_sql("SELECT name, roll_no, mac, timestamp FROM students", db)
        
    #     if not df_export.empty:
    #         # Convert to CSV format
    #         csv_data = df_export.to_csv(index=False).encode('utf-8')
            
    #         st.download_button(
    #             label="📥 Download CSV Report",
    #             data=csv_data,
    #             file_name=f"AirMark_Report_{datetime.date.today()}.csv",
    #             mime="text/csv",
    #             use_container_width=True
    #         )
    #         st.caption("Format: Name, RollNo, MAC, Timestamp")
    #     else:
    #         st.info("No records found in database to export.")
    # except Exception as e:
    #     st.error("Wait for first registration to enable export.")
    
    # Fetch data exactly as you requested: name, roll_no, mac, timestamp
    try:
        df_export = pd.read_sql("SELECT name, roll_no, mac, timestamp FROM students", db)
        
        if not df_export.empty:
            # Convert to CSV format
            csv_data = df_export.to_csv(index=False).encode('utf-8')
            
            st.download_button(
                label="📥 Download CSV Report",
                data=csv_data,
                file_name=f"AirMark_Report_{datetime.date.today()}.csv",
                mime="text/csv",
                use_container_width=True
            )
            st.caption("Format: Name, RollNo, MAC, Timestamp")
        else:
            st.info("No records found in database to export.")
    except Exception as e:
        st.error("Wait for first registration to enable export.")
    st.header("🏫 Session Control")
    subject = st.text_input("Subject", "Computer Networks")
    
    if not st.session_state.running:
        if st.button("▶️ Start Session", use_container_width=True):
            st.session_state.running = True
            st.session_state.start_time = time.time()
            st.rerun()
    else:
        if st.button("🛑 Stop Session", use_container_width=True):
            st.session_state.running = False
            st.session_state.start_time = None
            st.rerun()

# --- 4. MAIN TABS ---
tab1, tab2, tab3 = st.tabs(["📊 Attendance", "🆕 Register Student", "⚠️ Unknown Devices"])

# --- TAB 3: DISCOVERY (The "Unknown" Section) ---
with tab3:
    st.subheader("Devices Currently Connected (Unregistered)")
    if st.session_state.running:
        with st.spinner("Scanning for devices..."):
            active_devices = get_active_devices()
            
            # Fetch already registered MACs
            known_df = pd.read_sql("SELECT mac FROM students", db)
            known_list = known_df['mac'].tolist() if not known_df.empty else []
            
            # Filter for Unknown
            unknown = [d for d in active_devices if d['mac'].upper() not in known_list]
            
            if unknown:
                for dev in unknown:
                    col1, col2, col3 = st.columns([2, 1, 1])
                    
                    # Logic to identify Randomized MACs
                    is_rand = dev['mac'][1].upper() in ['2', '6', 'A', 'E']
                    mac_display = f"{dev['mac']} {'⚠️ (Randomized)' if is_rand else ''}"
                    
                    col1.write(f"**MAC:** {mac_display}")
                    col2.write(f"**IP:** {dev['ip']}")
                    
                    # When clicked, save the MAC to session_state and switch view
                    if col3.button("Link Student", key=dev['mac']):
                        st.session_state.register_mac = dev['mac']
                        st.toast(f"MAC {dev['mac']} ready for registration!")
                        # No rerun needed yet, the user will click the Register tab
            else:
                st.success("No unknown devices found.")
    else:
        st.info("Start the session to discover devices.")

# --- TAB 2: ENROLLMENT (The "Registration" Section) ---
with tab2:
    st.subheader("Register New Student")
    
    # Pre-fill the MAC address if it was clicked in the Unknown tab
    current_mac = st.session_state.get('register_mac', "")
    
    with st.form("registration_form", clear_on_submit=True):
        m_in = st.text_input("MAC Address (Selected)", value=current_mac)
        n_in = st.text_input("Full Name")
        r_in = st.text_input("Enrollment No / Roll No")
        
        submit = st.form_submit_button("Save Student to Database")
        
        if submit:
            if m_in and n_in and r_in:
                try:
                    db.execute("INSERT OR REPLACE INTO students VALUES (?, ?, ?)", 
                               (m_in.upper(), n_in, r_in))
                    db.commit()
                    st.success(f"Registered {n_in} successfully!")
                    # Clear the temporary register_mac after saving
                    st.session_state.register_mac = ""
                except Exception as e:
                    st.error(f"Error: {e}")
            else:
                st.warning("Please fill in all fields.")

# --- TAB 1: ATTENDANCE (Live View) ---
with tab1:
    if st.session_state.running:
        st.subheader(f"Attendance for {subject}")
        # Show registered students and their status
        active_now = [d['mac'] for d in get_active_devices()]
        df_students = pd.read_sql("SELECT * FROM students", db)
        
        if not df_students.empty:
            df_students['Status'] = df_students['mac'].apply(
                lambda x: "✅ Online" if x.upper() in active_now else "❌ Offline"
            )
            st.dataframe(df_students, use_container_width=True)
            
            # Simple Auto-refresh for demo
            time.sleep(10)
            st.rerun()
        else:
            st.warning("Database is empty. Register students in the tabs above.")