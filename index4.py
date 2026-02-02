import subprocess
import re
import threading
import os

# --- CONFIGURATION ---
# Updated to match your Router's Subnet
SUBNET = "192.168.0" 
RANGE_START = 1
RANGE_END = 100  # Increased for a class of 60-80 students

def verify_online(ip):
    try:
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        
        # Fast verify: 200ms timeout
        response = subprocess.call(
            ['ping', '-n', '1', '-w', '200', ip], 
            startupinfo=startupinfo,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT
        )
        return response == 0 
    except Exception:
        return False

def ping_thread_task(ip, startupinfo):
    try:
        # Initial sweep: very fast 100ms timeout to wake up the ARP table
        subprocess.call(
            ['ping', '-n', '1', '-w', '100', ip], 
            startupinfo=startupinfo,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT
        )
    except Exception:
        pass

def ping_sweep():
    threads = []
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    
    # Member A Note: Multi-threading is essential here to scan 100 IPs quickly
    for i in range(RANGE_START, RANGE_END):
        ip = f"{SUBNET}.{i}"
        t = threading.Thread(target=ping_thread_task, args=(ip, startupinfo))
        t.start()
        threads.append(t)
    
    for t in threads:
        t.join()

def get_active_devices():
    """
    Called by app.py. Returns active devices on 192.168.0.x
    """
    ping_sweep()
    
    try:
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        output = subprocess.check_output(
            ("arp", "-a"), 
            startupinfo=startupinfo, 
            shell=True
        ).decode("latin-1")
    except Exception:
        return []

    active_list = []
    lines = output.split('\n')
    
    for line in lines:
        line = line.strip()
        # Pattern to match IP and MAC
        matcher = re.search(r'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\s+([0-9a-fA-F-]{17}|[0-9a-fA-F:]{17})', line)
        
        if matcher:
            ip = matcher.group(1)
            mac = matcher.group(2).replace("-", ":").upper()
            
            # Filter specifically for your 192.168.0.x subnet
            if ip.startswith(SUBNET):
                if verify_online(ip):
                     active_list.append({'ip': ip, 'mac': mac})
    
    return active_list