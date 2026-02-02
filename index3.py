import subprocess
import re
import threading
import json
import os

# --- CONFIGURATION ---
SUBNET = "192.168.137" 
RANGE_START = 2
RANGE_END = 20
DB_FILE = "known_devices.json"

# --- DATABASE FUNCTIONS ---
def load_database():
    if not os.path.exists(DB_FILE):
        return {} 
    try:
        with open(DB_FILE, 'r') as f:
            return json.load(f)
    except Exception:
        return {}

def save_database(data):
    try:
        with open(DB_FILE, 'w') as f:
            json.dump(data, f, indent=4)
    except Exception as e:
        print(f"[!] Error saving database: {e}")

# --- NETWORK FUNCTIONS ---

def ping_thread_task(ip):
    """
    Used for the initial 'Sweep' to wake up devices.
    """
    try:
        subprocess.call(['ping', '-n', '1', '-w', '200', ip], stdout=subprocess.DEVNULL)
    except Exception:
        pass

def verify_online(ip):
    """
    The 'Double Check'. Pings a specific IP to see if it's REALLY there.
    Returns True if online, False if offline.
    """
    try:
        # -n 1: Send 1 packet
        # -w 300: Wait 300ms max (fast check)
        response = subprocess.call(['ping', '-n', '1', '-w', '300', ip], stdout=subprocess.DEVNULL)
        return response == 0 # 0 means success (Online)
    except Exception:
        return False

def ping_sweep():
    print(f"[*] Sweeping network ({SUBNET}.{RANGE_START}-{RANGE_END}) to populate ARP...")
    threads = []
    for i in range(RANGE_START, RANGE_END):
        ip = f"{SUBNET}.{i}"
        t = threading.Thread(target=ping_thread_task, args=(ip,))
        t.start()
        threads.append(t)
    for t in threads:
        t.join()

def get_active_devices():
    # 1. Sweep to find new devices
    ping_sweep()
    
    # 2. Read ARP table
    try:
        output = subprocess.check_output(("arp", "-a"), shell=True)
        output_str = output.decode("latin-1")
    except Exception:
        return []

    active_list = []
    lines = output_str.split('\n')
    
    print("[*] verifying connected candidates...")
    
    for line in lines:
        line = line.strip()
        matcher = re.search(r'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\s+([0-9a-fA-F-]{17}|[0-9a-fA-F:]{17})', line)
        
        if matcher:
            ip = matcher.group(1)
            mac = matcher.group(2).replace("-", ":")
            
            # Filter by Subnet AND Verify Connection
            if ip.startswith(SUBNET):
                # THE FIX: Only add if verify_online returns True
                if verify_online(ip):
                     active_list.append({'ip': ip, 'mac': mac})
    
    return active_list

# --- MAIN LOGIC ---
def main():
    known_devices = load_database()
    
    print("\n--- Starting Scan (Only Active Devices) ---")
    devices = get_active_devices()
    
    print(f"\n{'IP Address':<18} {'MAC Address':<20} {'Identification'}")
    print("-" * 60)

    if not devices:
        print("No active devices connected.")
    
    for device in devices:
        mac = device['mac']
        ip = device['ip']
        
        if mac in known_devices:
            info = known_devices[mac]
            name = info['name']
            roll = info['roll_no']
            print(f"{ip:<18} {mac:<20} [FOUND] {name} ({roll})")
        else:
            print(f"{ip:<18} {mac:<20} [NEW DEVICE]")
            # Ask user for input
            print(f"   >>> New device detected! Who is {mac}?")
            name_input = input("       Enter Name: ")
            roll_input = input("       Enter Roll No: ")
            
            known_devices[mac] = {
                "name": name_input,
                "roll_no": roll_input,
                "added_on": "2026-02-02"
            }
            save_database(known_devices) # Save immediately
            print("   >>> Saved!")

if __name__ == "__main__":
    main()