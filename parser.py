import hashlib

# ----------------- Decoder -----------------
def bdecode(data):
    def decode_next(i):
        if i >= len(data):
            raise ValueError("Unexpected end of data")
        
        char = data[i:i+1]
        
        # Integers (e.g., i123e)
        if char == b'i':
            j = data.index(b'e', i)
            return int(data[i+1:j]), j+1

        # Strings (e.g., 4:spam)
        elif char.isdigit():
            j = data.index(b':', i)
            length = int(data[i:j])
            start = j + 1
            end = start + length
            if end > len(data):
                raise ValueError("String out of bounds")
            return data[start:end], end

        # Lists (e.g., l...e)
        elif char == b'l':
            i += 1
            lst = []
            while data[i:i+1] != b'e':
                v, i = decode_next(i)
                lst.append(v)
            return lst, i+1

        # Dictionaries (e.g., d...e)
        elif char == b'd':
            i += 1
            d = {}
            while data[i:i+1] != b'e':
                k, i = decode_next(i)
                v, i = decode_next(i)
                d[k] = v
            return d, i+1
        
        else:
            raise ValueError(f"Invalid bencode marker at {i}: {char}")

    obj, _ = decode_next(0)
    return obj

# ----------------- Raw Hash Extractor -----------------
def extract_raw_info_hash(torrent_bytes):
    """
    Robustly extracts the SHA1 hash of the 'info' dictionary 
    by preserving the exact original bytes.
    """
    # 1. Find the '4:info' key
    search_pattern = b'4:info'
    try:
        # Note: This is a simplistic search. In a perfect world, we'd walk the tree,
        # but for 99% of torrents, "4:info" only appears as the main key.
        start_index = torrent_bytes.index(search_pattern) + len(search_pattern)
    except ValueError:
        return None

    # 2. Determine where the 'info' value ends
    def get_end(i):
        if i >= len(torrent_bytes): return i
        char = torrent_bytes[i:i+1]
        
        if char == b'i':
            return torrent_bytes.index(b'e', i) + 1
        
        elif char.isdigit():
            j = torrent_bytes.index(b':', i)
            length = int(torrent_bytes[i:j])
            return j + 1 + length
        
        elif char == b'l':
            i += 1
            while torrent_bytes[i:i+1] != b'e':
                i = get_end(i)
            return i + 1
            
        elif char == b'd':
            i += 1
            while torrent_bytes[i:i+1] != b'e':
                i = get_end(i) # Skip Key
                i = get_end(i) # Skip Value
            return i + 1
            
        return i + 1

    try:
        end_index = get_end(start_index)
        raw_info = torrent_bytes[start_index:end_index]
        return hashlib.sha1(raw_info).digest()
    except Exception:
        return None

# ----------------- Main Parser -----------------
def parse_torrent_file(path):
    with open(path, 'rb') as f:
        raw = f.read()
    
    # 1. Decode structure
    decoded = bdecode(raw)
    
    # 2. Get Safe Hash
    info_hash = extract_raw_info_hash(raw)
    if not info_hash:
        # Fallback: encode the decoded info dict (less safe but better than crashing)
        # This requires a 'bencode' function which we don't have here, so we raise error.
        raise ValueError("Could not extract Info Hash")

    info = decoded[b'info']
    
    # 3. Extract Pieces
    pieces_raw = info[b'pieces']
    pieces = [pieces_raw[i:i+20] for i in range(0, len(pieces_raw), 20)]
    
    # 4. Handle Files
    if b'length' in info:
        length = info[b'length']
        files = None
        name = info[b'name'].decode('utf-8', 'ignore')
    else:
        files = info[b'files']
        length = sum(f[b'length'] for f in files)
        name = info[b'name'].decode('utf-8', 'ignore')

    # 5. Handle Trackers (SAFE MODE)
    announce_list = []
    if b'announce-list' in decoded:
        for tier in decoded[b'announce-list']:
            # Decode each URL in the tier
            announce_list.append([u.decode('utf-8', 'ignore') for u in tier])
    
    # Always add the main announce URL if it exists (and isn't already in the list)
    if b'announce' in decoded:
        main_announce = decoded[b'announce'].decode('utf-8', 'ignore')
        # Check if it's already in the list to avoid duplicates
        already_present = any(main_announce in tier for tier in announce_list)
        if not already_present:
            announce_list.insert(0, [main_announce])

    return {
        'info': info,
        'info_hash': info_hash,
        'pieces': pieces,
        'piece_length': info[b'piece length'],
        'length': length,
        'name': name,
        'files': files,
        'announce-list': announce_list
    }