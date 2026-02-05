import sqlite3
import datetime
import pandas as pd
import os

MASTER_DB = "students.db"

# --- MASTER DB FUNCTIONS ---
def init_master_db():
    conn = sqlite3.connect(MASTER_DB, check_same_thread=False)
    conn.execute('''CREATE TABLE IF NOT EXISTS faculty_info (id INTEGER PRIMARY KEY, subject TEXT, faculty_name TEXT)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS blocklist (mac TEXT PRIMARY KEY)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS students (mac TEXT PRIMARY KEY, name TEXT, roll_no TEXT, seq_no INTEGER)''')
    conn.close()

# --- STUDENT MANAGEMENT ---
def register_student(mac, name, roll_no):
    conn = sqlite3.connect(MASTER_DB)
    try:
        # Check Mac Duplication
        cursor = conn.cursor()
        cursor.execute("SELECT count(*) FROM students WHERE mac = ?", (mac,))
        if cursor.fetchone()[0] > 0:
            return False, "MAC already registered!"

        # Check Roll Duplication
        cursor.execute("SELECT count(*) FROM students WHERE roll_no = ?", (roll_no,))
        if cursor.fetchone()[0] > 0:
            return False, "Roll No already assigned!"

        # Insert (seq_no default 0 as we removed it from UI)
        conn.execute("INSERT INTO students VALUES (?, ?, ?, ?)", (mac, name, roll_no, 0))
        conn.commit()
        return True, "Success"
    except Exception as e: return False, str(e)
    finally: conn.close()

def update_student(mac, name, roll_no):
    conn = sqlite3.connect(MASTER_DB)
    conn.execute("UPDATE students SET name = ?, roll_no = ? WHERE mac = ?", (name, roll_no, mac))
    conn.commit()
    conn.close()

def delete_student(mac):
    conn = sqlite3.connect(MASTER_DB)
    conn.execute("DELETE FROM students WHERE mac = ?", (mac,))
    conn.commit()
    conn.close()

def get_all_registered():
    conn = sqlite3.connect(MASTER_DB)
    # Order by Roll No numerically if possible, else text
    df = pd.read_sql("SELECT * FROM students", conn)
    conn.close()
    if not df.empty:
        # Attempt to sort by numeric roll
        try:
            df['roll_int'] = pd.to_numeric(df['roll_no'])
            df = df.sort_values('roll_int').drop('roll_int', axis=1)
        except:
            df = df.sort_values('roll_no')
    return df

# --- BLOCKLIST FUNCTIONS (The missing part) ---
def get_blocklist():
    conn = sqlite3.connect(MASTER_DB)
    # Ensure table exists just in case
    conn.execute('''CREATE TABLE IF NOT EXISTS blocklist (mac TEXT PRIMARY KEY)''')
    try:
        df = pd.read_sql("SELECT mac FROM blocklist", conn)
        return df['mac'].tolist() if not df.empty else []
    except:
        return []
    finally:
        conn.close()

def block_mac(mac):
    conn = sqlite3.connect(MASTER_DB)
    try:
        conn.execute("INSERT OR IGNORE INTO blocklist (mac) VALUES (?)", (mac,))
        # Also remove from students if they are there
        conn.execute("DELETE FROM students WHERE mac = ?", (mac,))
        conn.commit()
    finally: conn.close()

def unblock_mac(mac):
    conn = sqlite3.connect(MASTER_DB)
    conn.execute("DELETE FROM blocklist WHERE mac = ?", (mac,))
    conn.commit()
    conn.close()

# --- SESSION LOGIC ---
def get_session_db_name(subject):
    date_str = datetime.date.today().strftime("%Y_%m_%d")
    sanitized_sub = "".join(x for x in subject if x.isalnum())
    return f"{sanitized_sub}_{date_str}_log.db"

def init_session_db(db_path):
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.execute('''CREATE TABLE IF NOT EXISTS session_logs 
                    (mac TEXT PRIMARY KEY, name TEXT, roll_no TEXT, 
                     first_seen TEXT, last_seen TEXT, count INTEGER, is_unknown INTEGER)''')
    conn.close()

def reset_session_table(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("DELETE FROM session_logs")
    conn.commit()
    conn.close()

def update_log_after_registration(db_path, mac, name, roll_no):
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("UPDATE session_logs SET name=?, roll_no=?, is_unknown=0 WHERE mac=?", (name, roll_no, mac))
        conn.commit()
    except: pass
    finally: conn.close()

def update_session_log(db_path, active_devices):
    conn = sqlite3.connect(db_path)
    registered_df = get_all_registered()
    known_macs = registered_df.set_index('mac').to_dict('index')
    
    timestamp = datetime.datetime.now().strftime("%H:%M:%S")
    
    for device in active_devices:
        mac = device['mac']
        cursor = conn.cursor()
        cursor.execute("SELECT count, name, roll_no FROM session_logs WHERE mac = ?", (mac,))
        row = cursor.fetchone()
        
        if row:
            new_count = row[0] + 1
            if mac in known_macs:
                name, roll, is_unk = known_macs[mac]['name'], known_macs[mac]['roll_no'], 0
            else:
                name, roll, is_unk = row[1], row[2], 1
            conn.execute("UPDATE session_logs SET count=?, last_seen=?, name=?, roll_no=?, is_unknown=? WHERE mac=?", 
                         (new_count, timestamp, name, roll, is_unk, mac))
        else:
            if mac in known_macs:
                name, roll, is_unk = known_macs[mac]['name'], known_macs[mac]['roll_no'], 0
            else:
                name, roll, is_unk = "Unknown", "N/A", 1
            conn.execute("INSERT INTO session_logs VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (mac, name, roll, timestamp, timestamp, 1, is_unk))
    conn.commit()
    conn.close()

def get_session_data(db_path):
    conn = sqlite3.connect(db_path)
    try:
        # Check if table exists
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='session_logs'")
        if cursor.fetchone() is None:
            return pd.DataFrame(columns=['mac', 'name', 'roll_no', 'count', 'is_unknown'])
            
        df = pd.read_sql("SELECT * FROM session_logs", conn)
        return df
    except: return pd.DataFrame(columns=['mac', 'name', 'roll_no', 'count', 'is_unknown'])
    finally: conn.close()

# --- FINAL SAVE ---
def save_final_attendance(subject, attendance_df):
    master_csv = "attendance_master.csv"
    attendance_df['Subject'] = subject
    attendance_df['Date'] = datetime.date.today().strftime("%Y-%m-%d")
    attendance_df['Time'] = datetime.datetime.now().strftime("%H:%M:%S")
    
    cols = ['Date', 'Time', 'Subject', 'Name', 'Roll', 'MAC', 'Status']
    existing_cols = [c for c in cols if c in attendance_df.columns]
    attendance_df = attendance_df[existing_cols]
    
    file_exists = os.path.isfile(master_csv)
    attendance_df.to_csv(master_csv, mode='a', index=False, header=not file_exists)

# --- FACULTY MANAGEMENT ---
def get_all_faculty():
    conn = sqlite3.connect(MASTER_DB)
    df = pd.read_sql("SELECT * FROM faculty_info", conn)
    conn.close()
    return df

def add_faculty_subject(subject, faculty):
    conn = sqlite3.connect(MASTER_DB)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT count(*) FROM faculty_info WHERE subject = ?", (subject,))
        if cursor.fetchone()[0] > 0: return False, "Subject exists!"
        conn.execute("INSERT INTO faculty_info (subject, faculty_name) VALUES (?, ?)", (subject, faculty))
        conn.commit()
        return True, "Added"
    except Exception as e: return False, str(e)
    finally: conn.close()

def remove_faculty_subject(subject):
    conn = sqlite3.connect(MASTER_DB)
    conn.execute("DELETE FROM faculty_info WHERE subject = ?", (subject,))
    conn.commit()
    conn.close()

def get_faculty_subjects_list():
    conn = sqlite3.connect(MASTER_DB)
    try:
        df = pd.read_sql("SELECT subject, faculty_name FROM faculty_info", conn)
        if not df.empty:
            return [f"{row['subject']} - {row['faculty_name']}" for _, row in df.iterrows()]
    except: pass
    return []