import sqlite3
import datetime
import pandas as pd
import os

MASTER_DB = "students.db"

# --- MASTER DB FUNCTIONS ---
def init_master_db():
    conn = sqlite3.connect(MASTER_DB, check_same_thread=False)
    conn.execute('''CREATE TABLE IF NOT EXISTS students 
                    (mac TEXT PRIMARY KEY, name TEXT, roll_no TEXT, seq_no INTEGER)''')
    conn.close()

def is_roll_no_unique(roll_no):
    conn = sqlite3.connect(MASTER_DB)
    cursor = conn.cursor()
    cursor.execute("SELECT count(*) FROM students WHERE roll_no = ?", (roll_no,))
    count = cursor.fetchone()[0]
    conn.close()
    return count == 0

def register_student(mac, name, roll_no):
    conn = sqlite3.connect(MASTER_DB)
    try:
        # Get next seq_no
        cursor = conn.cursor()
        cursor.execute("SELECT MAX(seq_no) FROM students")
        res = cursor.fetchone()[0]
        seq_no = 1 if res is None else res + 1
        
        conn.execute("INSERT OR REPLACE INTO students VALUES (?, ?, ?, ?)", 
                     (mac, name, roll_no, seq_no))
        conn.commit()
        return True, "Success"
    except Exception as e:
        return False, str(e)
    finally:
        conn.close()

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
    # Log Table: Tracks active duration
    conn.execute('''CREATE TABLE IF NOT EXISTS session_logs 
                    (mac TEXT PRIMARY KEY, name TEXT, roll_no TEXT, 
                     first_seen TEXT, last_seen TEXT, count INTEGER, is_unknown INTEGER)''')
    conn.close()

def update_session_log(db_path, active_devices):
    """
    Updates the count for devices found in the current scan.
    """
    conn = sqlite3.connect(db_path)
    registered_df = get_all_registered()
    known_macs = registered_df.set_index('mac').to_dict('index') # {mac: {name:.., roll:..}}
    
    timestamp = datetime.datetime.now().strftime("%H:%M:%S")
    
    for device in active_devices:
        mac = device['mac']
        
        # Check if MAC exists in current session logs
        cursor = conn.cursor()
        cursor.execute("SELECT count, name, roll_no FROM session_logs WHERE mac = ?", (mac,))
        row = cursor.fetchone()
        
        if row:
            # Update existing entry
            new_count = row[0] + 1
            # If it was unknown but now we know them (registered mid-session), update details
            if mac in known_macs:
                name = known_macs[mac]['name']
                roll = known_macs[mac]['roll_no']
                is_unk = 0
            else:
                name = row[1]
                roll = row[2]
                is_unk = 1
                
            conn.execute("""UPDATE session_logs 
                            SET count = ?, last_seen = ?, name = ?, roll_no = ?, is_unknown = ? 
                            WHERE mac = ?""", 
                         (new_count, timestamp, name, roll, is_unk, mac))
        else:
            # Insert new entry
            if mac in known_macs:
                name = known_macs[mac]['name']
                roll = known_macs[mac]['roll_no']
                is_unk = 0
            else:
                name = "Unknown"
                roll = "N/A"
                is_unk = 1
            
            conn.execute("INSERT INTO session_logs VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (mac, name, roll, timestamp, timestamp, 1, is_unk))
    
    conn.commit()
    conn.close()

def get_session_data(db_path):
    conn = sqlite3.connect(db_path)
    df = pd.read_sql("SELECT * FROM session_logs", conn)
    conn.close()
    return df

# --- FINAL ATTENDANCE DB ---
def save_final_attendance(subject, attendance_df):
    date_str = datetime.date.today().strftime("%Y_%m_%d")
    sanitized_sub = "".join(x for x in subject if x.isalnum())
    db_name = f"{sanitized_sub}_{date_str}_attendance.db"
    
    conn = sqlite3.connect(db_name)
    attendance_df.to_sql("final_attendance", conn, if_exists="replace", index=False)
    conn.close()
    return db_name