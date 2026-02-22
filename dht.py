import socket
import struct
import os
import random
import time

# Import your own decoder
try:
    from parser import bdecode
except ImportError:
    # Fallback if parser isn't found (for testing)
    def bdecode(x): raise ImportError("parser.py not found")

DHT_BOOTSTRAP_NODES = [
    ("router.bittorrent.com", 6881),
    ("dht.transmissionbt.com", 6881),
    ("router.utorrent.com", 6881),
    ("dht.libtorrent.org", 25401),
    ("router.bitcomet.com", 6881),
    ("dht.aelitis.com", 6881), # Aelitis/Vuze
]

# --- Mini-Bencoder (To avoid external library) ---
def bencode(data):
    if isinstance(data, int):
        return b'i' + str(data).encode() + b'e'
    elif isinstance(data, bytes):
        return str(len(data)).encode() + b':' + data
    elif isinstance(data, str):
        data_bytes = data.encode('utf-8')
        return str(len(data_bytes)).encode() + b':' + data_bytes
    elif isinstance(data, list):
        return b'l' + b''.join(bencode(x) for x in data) + b'e'
    elif isinstance(data, dict):
        # Keys must be sorted bytes for BitTorrent
        sorted_items = sorted(data.items())
        return b'd' + b''.join(bencode(k) + bencode(v) for k, v in sorted_items) + b'e'
    raise TypeError(f"Cannot bencode type: {type(data)}")

# --- Helpers ---
def random_node_id():
    return b"-TR3000-" + os.urandom(12)

def decode_compact_peers(data):
    """
    Decodes a 6-byte compact peer string (4 bytes IP + 2 bytes Port).
    """
    peers = []
    if len(data) % 6 != 0: return peers
    
    for i in range(0, len(data), 6):
        ip_bytes = data[i:i+4]
        port_bytes = data[i+4:i+6]
        ip = socket.inet_ntoa(ip_bytes)
        port = struct.unpack(">H", port_bytes)[0]
        peers.append((ip, port))
    return peers

def get_peers_from_dht(info_hash):
    print(f"🚀 Advanced Recursive DHT Search...")
    peers = set()
    queried_nodes = set()
    nodes_to_query = []
    
    # 1. Expand the Bootstrap List (Use more resilient nodes)
    DHT_BOOTSTRAP_NODES = [
        ("router.bittorrent.com", 6881),
        ("dht.transmissionbt.com", 6881),
        ("router.utorrent.com", 6881),
        ("dht.libtorrent.org", 25401),
        ("router.bitcomet.com", 6881),
        ("dht.aelitis.com", 6881)
    ]

    for host, port in DHT_BOOTSTRAP_NODES:
        try:
            nodes_to_query.append((socket.gethostbyname(host), port))
        except: continue

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    
    # FIX 1: Allow immediate port reuse (Prevents 'Port Busy' errors)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    
    try:
        sock.bind(('0.0.0.0', 6881))
    except:
        new_port = random.randint(49152, 65535)
        sock.bind(('0.0.0.0', new_port))
        print(f"📡 Using Stealth Port: {new_port}")
        
    sock.settimeout(0.5) # Lower timeout for faster rotation

    # 2. Recursive Crawl with 'Burst Listening'
    for _ in range(1000): # Increased range to dig deeper
        if not nodes_to_query: break
        
        target_ip, target_port = nodes_to_query.pop(0) # Pop from front (BFS)
        if (target_ip, target_port) in queried_nodes: continue
        queried_nodes.add((target_ip, target_port))
        if len(queried_nodes) % 50 == 0:
            current_id=random_node_id() # Rotate ID every 50 queries to avoid blacklisting

        # FIX 2: Generate a fresh ID for every 10 queries to avoid being blacklisted
        current_id = random_node_id() 

        query = bencode({
            b"t": os.urandom(2),
            b"y": b"q",
            b"q": b"get_peers",
            b"a": {b"id": current_id, b"info_hash": info_hash}
        })

        try:
            sock.sendto(query, (target_ip, target_port))
            
            # FIX 3: Burst Listener. Listen for multiple responses 
            # (Peers often send delayed or multiple node lists)
            for _ in range(3): 
                try:
                    data, addr = sock.recvfrom(4096)
                    resp = bdecode(data)
                    r = resp.get(b"r", {})

                    if b"values" in r:
                        for p_str in r[b"values"]:
                            ip = socket.inet_ntoa(p_str[:4])
                            port = struct.unpack(">H", p_str[4:6])[0]
                            peers.add((ip, port))

                    if b"nodes" in r:
                        nodes_data = r[b"nodes"]
                        for i in range(0, len(nodes_data), 26):
                            n_ip = socket.inet_ntoa(nodes_data[i+20:i+24])
                            n_port = struct.unpack(">H", nodes_data[i+24:i+26])[0]
                            nodes_to_query.append((n_ip, n_port))
                            
                    if len(peers) > 0:
                        print(f"\r| DHT Crawling... Found {len(peers)} potential peers", end="")
                except socket.timeout:
                    break # No more responses from this node burst

        except Exception:
            continue

    sock.close()
    print(f"\n✅ DHT Crawl Finished. Found {len(peers)} unique peers.")
    return list(peers)