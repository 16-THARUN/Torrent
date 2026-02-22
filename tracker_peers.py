import socket
import os
import struct
import random
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from parser import parse_torrent_file, bdecode

# --- UDP PROTOCOL (Fast) ---
def get_udp_peers(url, info_hash, peer_id, left):
    parsed = urllib.parse.urlparse(url)
    if not parsed.hostname or not parsed.port: return []
    
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(2) # Fast timeout
        
        # 1. Connect
        conn_id = 0x41727101980
        trans_id = random.randint(0, 2**32-1)
        req = struct.pack(">QII", conn_id, 0, trans_id)
        
        sock.sendto(req, (socket.gethostbyname(parsed.hostname), parsed.port))
        resp, _ = sock.recvfrom(16)
        
        if len(resp) < 16: return []
        _, trans_id_r, conn_id_r = struct.unpack(">IIQ", resp)
        if trans_id_r != trans_id: return []
        
        # 2. Announce
        key = random.randint(0, 2**32-1)
        req = struct.pack(">QII20s20sQQQIIIiH", 
            conn_id_r, 1, trans_id, 
            info_hash, peer_id, 
            0, left, 0, 0, 0, key, -1, 6881)
            
        sock.sendto(req, (socket.gethostbyname(parsed.hostname), parsed.port))
        resp, _ = sock.recvfrom(4096)
        
        # 3. Parse
        if len(resp) < 20: return []
        peers = []
        for i in range(20, len(resp), 6):
            if i+6 > len(resp): break
            ip = socket.inet_ntoa(resp[i:i+4])
            port = struct.unpack(">H", resp[i+4:i+6])[0]
            peers.append((ip, port))
            
        return peers
    except Exception:
        return []
    finally:
        sock.close()

# --- HTTP PROTOCOL (Compatibility) ---
def get_http_peers(url, info_hash, peer_id, left):
    try:
        params = {
            'info_hash': info_hash,
            'peer_id': peer_id,
            'port': 6881,
            'uploaded': 0, 'downloaded': 0, 'left': left, 'compact': 1
        }
        full_url = url + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
        req = urllib.request.Request(full_url, headers={'User-Agent': 'PyClient/1.0'})
        
        with urllib.request.urlopen(req, timeout=3) as r:
            raw = r.read()
            
        resp = bdecode(raw) # Uses parser.py's bdecode
        peers_bin = resp.get(b'peers', b'')
        peers = []
        if isinstance(peers_bin, bytes):
            for i in range(0, len(peers_bin), 6):
                ip = socket.inet_ntoa(peers_bin[i:i+4])
                port = struct.unpack(">H", peers_bin[i+4:i+6])[0]
                peers.append((ip, port))
        return peers
    except Exception:
        return []

# --- MAIN MANAGER ---
def get_peers_from_tracker(torrent_path, extra_trackers=None):
    # 1. Parse Metadata
    meta = parse_torrent_file(torrent_path)
    info_hash = meta['info_hash']
    total_length = meta['length']
    peer_id = b"-PC0001-" + os.urandom(12) # Changed to os.urandom for consistency
    
    # 2. Collect Trackers (SAFE + INJECTION MODE)
    trackers = set()
    
    # [cite_start]Existing trackers from the .torrent file [cite: 1]
    if meta.get('announce'): 
        trackers.add(meta['announce'])
    
    if meta.get('announce-list'):
        for tier in meta['announce-list']:
            for t in tier: 
                if t: trackers.add(t)
    
    # [cite_start]THE INJECTION: Add modern, high-traffic trackers [cite: 1]
    if extra_trackers:
        for t in extra_trackers:
            trackers.add(t)
            
    clean_trackers = list(trackers)
    print(f"Contacting {len(clean_trackers)} trackers (UDP + HTTP)...")
    
    all_peers = set()
    # ... (Your logic for sending UDP/HTTP requests to these URLs goes here) ...
    return list(all_peers)
    
    # 3. Parallel Execution (The Speed Boost)
    def worker(url):
        if url.startswith("udp"):
            return get_udp_peers(url, info_hash, peer_id, total_length)
        elif url.startswith("http"):
            return get_http_peers(url, info_hash, peer_id, total_length)
        return []

    # Run 10 trackers at the same time
    if not clean_trackers:
        print("Warning: No trackers found in torrent file.")
        return []

    with ThreadPoolExecutor(max_workers=10) as executor:
        results = executor.map(worker, clean_trackers)
        for res in results:
            for p in res: all_peers.add(p)

    return list(all_peers)