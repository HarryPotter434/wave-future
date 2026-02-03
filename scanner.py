import subprocess
import re
import threading
import os
import platform

# --- CONFIGURATION ---
SUBNET = "192.168.1"  # UPDATE THIS TO MATCH YOUR ROUTER (e.g., 192.168.0 or 192.168.1)
RANGE_START = 1
RANGE_END = 100       # Range to scan

def get_startup_info():
    """Returns Windows startup info to hide console windows."""
    if platform.system() == "Windows":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        return startupinfo
    return None

def verify_online(ip):
    """Pings a specific IP to verify it is currently online."""
    try:
        param = '-n' if platform.system().lower() == 'windows' else '-c'
        timeout_flag = '-w' if platform.system().lower() == 'windows' else '-W'
        timeout_val = '200' if platform.system().lower() == 'windows' else '1' # ms for Win, sec for Linux
        
        command = ['ping', param, '1', timeout_flag, timeout_val, ip]
        
        response = subprocess.call(
            command,
            startupinfo=get_startup_info(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT
        )
        return response == 0
    except Exception:
        return False

def ping_thread_task(ip):
    """Task for threading: Pings an IP to wake ARP table."""
    try:
        param = '-n' if platform.system().lower() == 'windows' else '-c'
        timeout_flag = '-w' if platform.system().lower() == 'windows' else '-W'
        timeout_val = '100' if platform.system().lower() == 'windows' else '1'
        
        subprocess.call(
            ['ping', param, '1', timeout_flag, timeout_val, ip],
            startupinfo=get_startup_info(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT
        )
    except Exception:
        pass

def ping_sweep():
    """Multithreaded ping sweep to populate ARP table."""
    threads = []
    for i in range(RANGE_START, RANGE_END):
        ip = f"{SUBNET}.{i}"
        t = threading.Thread(target=ping_thread_task, args=(ip,))
        t.start()
        threads.append(t)
    
    for t in threads:
        t.join()

def get_active_devices():
    """
    Performs ping sweep and parses ARP table.
    Returns list of dicts: [{'ip': '...', 'mac': '...'}]
    """
    ping_sweep()
    
    active_list = []
    try:
        if platform.system() == "Windows":
            output = subprocess.check_output("arp -a", startupinfo=get_startup_info(), shell=True).decode("latin-1")
        else:
            output = subprocess.check_output("arp -n", shell=True).decode("utf-8")
            
        lines = output.split('\n')
        
        for line in lines:
            line = line.strip()
            # Regex to find IP and MAC
            matcher = re.search(r'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\s+([0-9a-fA-F-]{17}|[0-9a-fA-F:]{17})', line)
            
            if matcher:
                ip = matcher.group(1)
                mac = matcher.group(2).replace("-", ":").upper()
                
                # Filter for our specific subnet
                if ip.startswith(SUBNET):
                    if verify_online(ip):
                        active_list.append({'ip': ip, 'mac': mac})
                        
    except Exception as e:
        print(f"Scanner Error: {e}")
        return []

    return active_list