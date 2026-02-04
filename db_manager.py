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

def get_faculty_subjects():
    conn = sqlite3.connect(MASTER_DB)
    try:
        df = pd.read_sql("SELECT subject FROM faculty_info", conn)
        return df['subject'].tolist() if not df.empty else ["NetworkSecurity", "CompilerDesign"]
    except: return ["NetworkSecurity"]

def register_student(mac, name, roll_no):
    conn = sqlite3.connect(MASTER_DB)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT MAX(seq_no) FROM students")
        res = cursor.fetchone()[0]
        seq_no = 1 if res is None else res + 1
        conn.execute("INSERT OR REPLACE INTO students VALUES (?, ?, ?, ?)", (mac, name, roll_no, seq_no))
        conn.commit()
        return True, "Success"
    except Exception as e: return False, str(e)
    finally: conn.close()

def delete_student(mac):
    conn = sqlite3.connect(MASTER_DB)
    try:
        conn.execute("DELETE FROM students WHERE mac = ?", (mac,))
        conn.commit()
        return True, "Removed"
    except Exception as e: return False, str(e)
    finally: conn.close()

def get_all_registered():
    conn = sqlite3.connect(MASTER_DB)
    df = pd.read_sql("SELECT * FROM students ORDER BY seq_no", conn)
    conn.close()
    return df

# --- SESSION LOG DB FUNCTIONS ---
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

# NEW: Clears logs for a fresh start when "Start Session" is clicked
def reset_session_table(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("DELETE FROM session_logs")
    conn.commit()
    conn.close()

# NEW: Updates the active log immediately after a student is registered
def update_log_after_registration(db_path, mac, name, roll_no):
    conn = sqlite3.connect(db_path)
    # Set is_unknown = 0 and update name/roll for this MAC
    conn.execute("""UPDATE session_logs 
                    SET name = ?, roll_no = ?, is_unknown = 0 
                    WHERE mac = ?""", (name, roll_no, mac))
    conn.commit()
    conn.close()

def update_session_log(db_path, active_devices):
    conn = sqlite3.connect(db_path)
    # Get known students to check against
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
            # Auto-correct name if it was previously unknown but is now in master DB
            if mac in known_macs:
                name, roll, is_unk = known_macs[mac]['name'], known_macs[mac]['roll_no'], 0
            else:
                name, roll, is_unk = row[1], row[2], 1
                
            conn.execute("""UPDATE session_logs 
                            SET count = ?, last_seen = ?, name = ?, roll_no = ?, is_unknown = ? 
                            WHERE mac = ?""", (new_count, timestamp, name, roll, is_unk, mac))
        else:
            if mac in known_macs:
                name, roll, is_unk = known_macs[mac]['name'], known_macs[mac]['roll_no'], 0
            else:
                name, roll, is_unk = "Unknown", "N/A", 1
            
            conn.execute("INSERT INTO session_logs VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (mac, name, roll, timestamp, timestamp, 1, is_unk))
    conn.commit()
    conn.close()

# --- IN db_manager.py ---

def get_session_data(db_path):
    conn = sqlite3.connect(db_path)
    try:
        # 1. Check if table exists before reading
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='session_logs'")
        if cursor.fetchone() is None:
            # Table doesn't exist? Return empty DataFrame structure
            return pd.DataFrame(columns=['mac', 'name', 'roll_no', 'first_seen', 'last_seen', 'count', 'is_unknown'])
            
        # 2. Read data safely
        df = pd.read_sql("SELECT * FROM session_logs", conn)
        return df
    except Exception as e:
        # If any DB error occurs, return empty DF to prevent App Crash
        return pd.DataFrame()
    finally:
        conn.close()

def save_final_attendance(subject, attendance_df):
    master_csv = "attendance_master.csv"
    # Add Context Columns
    attendance_df['Subject'] = subject
    attendance_df['Date'] = datetime.date.today().strftime("%Y-%m-%d")
    # CHANGE HERE: Added Time column
    attendance_df['Time'] = datetime.datetime.now().strftime("%H:%M:%S")
    
    # Reorder columns for neatness (Optional, but good for CSV readability)
    # We ensure Name, Roll, MAC come first, then Status, then Context
    cols = ['Date', 'Time', 'Subject', 'Name', 'Roll', 'MAC', 'Status']
    # Filter to ensure we only select columns that actually exist (avoids errors if one is missing)
    existing_cols = [c for c in cols if c in attendance_df.columns]
    attendance_df = attendance_df[existing_cols]
    
    file_exists = os.path.isfile(master_csv)
    attendance_df.to_csv(master_csv, mode='a', index=False, header=not file_exists)
    return "Saved"

# --- ADD THESE FUNCTIONS TO db_manager.py ---

# 1. Fetch all details (ID, Subject, Faculty) for the management table
def get_all_faculty():
    conn = sqlite3.connect(MASTER_DB)
    df = pd.read_sql("SELECT * FROM faculty_info", conn)
    conn.close()
    return df

# 2. Add new Subject/Faculty pair
def add_faculty_subject(subject, faculty):
    conn = sqlite3.connect(MASTER_DB)
    try:
        # Check if subject already exists to prevent duplicates
        cursor = conn.cursor()
        cursor.execute("SELECT count(*) FROM faculty_info WHERE subject = ?", (subject,))
        if cursor.fetchone()[0] > 0:
            return False, "Subject already exists!"
            
        conn.execute("INSERT INTO faculty_info (subject, faculty_name) VALUES (?, ?)", (subject, faculty))
        conn.commit()
        return True, "Added successfully"
    except Exception as e:
        return False, str(e)
    finally:
        conn.close()

# 3. Remove a Subject
def remove_faculty_subject(subject):
    conn = sqlite3.connect(MASTER_DB)
    try:
        conn.execute("DELETE FROM faculty_info WHERE subject = ?", (subject,))
        conn.commit()
        return True, "Removed successfully"
    except Exception as e:
        return False, str(e)
    finally:
        conn.close()

# 4. UPDATED: Get list for Dropdown
def get_faculty_subjects_list():
    conn = sqlite3.connect(MASTER_DB)
    df = pd.read_sql("SELECT subject, faculty_name FROM faculty_info", conn)
    conn.close()
    
    # Returns a list of strings: "SubjectName"
    # You can change this to f"{row['subject']} ({row['faculty_name']})" if you want both visible
    if not df.empty:
        return [f"{row['subject']} - {row['faculty_name']}" for index, row in df.iterrows()]
    else:
        return []