import subprocess
import re
import threading
import socket

# --- CONFIGURATION ---
# Windows Hotspot default gateway is usually 192.168.137.1
# We will scan the first 20 addresses to be quick.
SUBNET = "192.168.137" 
RANGE_START = 2
RANGE_END = 20

def ping_ip(ip):
    """
    Pings a specific IP once with a short timeout to force an ARP entry.
    Windows command: ping -n 1 -w 200 [IP]
    (-n 1 = one packet, -w 200 = wait 200ms)
    """
    try:
        # We suppress output to keep the console clean (stdout=subprocess.DEVNULL)
        subprocess.call(['ping', '-n', '1', '-w', '200', ip], stdout=subprocess.DEVNULL)
    except Exception:
        pass

def ping_sweep():
    """
    Uses multiple threads to ping all IPs in range simultaneously.
    This is much faster than pinging them one by one.
    """
    print(f"[*] Pinging {SUBNET}.{RANGE_START} to {SUBNET}.{RANGE_END} to update ARP table...")
    threads = []
    
    for i in range(RANGE_START, RANGE_END):
        ip = f"{SUBNET}.{i}"
        # specific logic: Create a thread for each ping so it finishes in <1 second total
        t = threading.Thread(target=ping_ip, args=(ip,))
        t.start()
        threads.append(t)
        
    # Wait for all threads to finish
    for t in threads:
        t.join()
    print("[*] Sweep complete. Reading ARP table now...\n")

def get_connected_devices():
    # 1. Run the Ping Sweep First!
    ping_sweep()
    
    # 2. Get ARP table
    try:
        output = subprocess.check_output(("arp", "-a"), shell=True)
        output_str = output.decode("latin-1")
    except Exception as e:
        print(f"Error executing ARP command: {e}")
        return

    print(f"{'IP Address':<20} {'MAC Address':<20} {'Type'}")
    print("-" * 55)

    found_device = False
    lines = output_str.split('\n')
    
    for line in lines:
        line = line.strip()
        # Regex for IP and MAC (supports both - and : separators for MAC)
        # Matches: 192.168.137.3   5a-8b... or 5a:8b...
        matcher = re.search(r'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\s+([0-9a-fA-F-]{17}|[0-9a-fA-F:]{17})', line)
        
        if matcher:
            ip = matcher.group(1)
            mac = matcher.group(2)
            
            # Filter specifically for your Hotspot Subnet
            if ip.startswith(SUBNET): 
                 print(f"{ip:<20} {mac:<20} Dynamic (Hotspot)")
                 found_device = True

    if not found_device:
        print(f"\n[!] Still no devices found in {SUBNET}.x range.")
        print("    Check: Is your Windows Hotspot definitely using 192.168.137.1?")
        print("    (You can check this by running 'ipconfig' in a separate terminal)")

if __name__ == "__main__":
    get_connected_devices()