import asyncio
import struct
import time
import os
import hashlib
from parser import parse_torrent_file
import random
from bitfield import is_seeder, peer_has_piece

PSTR = b"BitTorrent protocol"
BLOCK_SIZE = 16 * 1024

class PieceManager:
    def __init__(self, pieces, piece_length, total_length):
        self.pieces = pieces
        self.piece_length = piece_length
        self.total_length = total_length
        self.completed = set()
        self.in_progress = set()
        self.blocks = {} # {piece_index: {begin_offset: data}}
        self.num_pieces = len(pieces)
        self._lock = asyncio.Lock()

    def _piece_size(self, idx):
        if idx == self.num_pieces - 1:
            return self.total_length - (idx * self.piece_length)
        return self.piece_length

    async def check_existing_pieces(self, file_path):
        """Scans disk to resume partial downloads."""
        if not os.path.exists(file_path): return
        print(f"Checking existing data on disk...")
        with open(file_path, "rb") as f:
            for i in range(self.num_pieces):
                f.seek(i * self.piece_length)
                chunk = f.read(self._piece_size(i))
                if chunk and hashlib.sha1(chunk).digest() == self.pieces[i]:
                    self.completed.add(i)
        if self.completed:
            print(f"✅ Resuming from {len(self.completed)} verified pieces.")

    async def reserve_next_piece(self, bf):
        async with self._lock:
            for i in range(self.num_pieces-1, -1, -1): # Reverse order to prioritize endgame pieces
                if i not in self.completed and i not in self.in_progress:
                    byte_idx, bit_off = i // 8, 7 - (i % 8)
                    if byte_idx < len(bf) and (bf[byte_idx] >> bit_off) & 1:
                        self.in_progress.add(i)
                        return i
            return None

    def get_block_requests(self, p_idx):
        size = self._piece_size(p_idx)
        return [(b, min(BLOCK_SIZE, size - b)) for b in range(0, size, BLOCK_SIZE)]

    def is_piece_complete(self, p_idx):
        if p_idx not in self.blocks: return False
        size = self._piece_size(p_idx)
        expected_blocks = (size + BLOCK_SIZE - 1) // BLOCK_SIZE
        return len(self.blocks[p_idx]) == expected_blocks

    def verify_piece(self, p_idx):
        """Assembles blocks and checks SHA1 hash."""
        if not self.is_piece_complete(p_idx): return None
        blocks = self.blocks[p_idx]
        data = b''.join(blocks[i] for i in sorted(blocks))
        if hashlib.sha1(data).digest() == self.pieces[p_idx]:
            return data
        return None

    async def mark_complete(self, p_idx):
        async with self._lock:
            self.completed.add(p_idx)
            self.in_progress.discard(p_idx)
            self.blocks.pop(p_idx, None) # Free memory

    async def release_piece(self, p_idx):
        async with self._lock:
            self.in_progress.discard(p_idx)
            self.blocks.pop(p_idx, None)

class AsyncPeerDownloader:
    def __init__(self, torrent_path, peers, output_path, max_peers):
        meta = parse_torrent_file(torrent_path)
        self.info_hash = meta["info_hash"]
        self.pm = PieceManager(meta["pieces"], meta["piece_length"], meta["length"])
        self.peers = peers[:max_peers]
        self.output_path = output_path
        self.peer_id = b"-PY0001-" + os.urandom(12)
        self.downloaded = 0
        self.start_time = time.time()
        self.blacklist = set() # To track bad peers
        self.availability = [0] * self.pm.num_pieces # Global piece availability across peers   

    async def peer_worker(self, ip, port):
        while len(self.pm.completed) < self.pm.num_pieces:
            reader, writer = None, None
            try:
                # 1. Connection & Handshake
                reader, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), 7)
                writer.write(struct.pack(">B", 19) + PSTR + b"\x00"*8 + self.info_hash + self.peer_id)
                await writer.drain()
                
                h = await asyncio.wait_for(reader.readexactly(68), 5)
                if h[28:48] != self.info_hash: raise Exception("Hash mismatch")

                # Signal interest
                writer.write(struct.pack(">IB", 1, 2)) 
                await writer.drain()

                bf = bytearray((self.pm.num_pieces + 7)//8)
                choked = True
                last_active = time.time()

                while True:
                    # Snubbing check: 10s is aggressive for the final 6% sprint
                    if time.time() - last_active > 5:
                        break 

                    l_bytes = await asyncio.wait_for(reader.readexactly(4), 15)
                    length = struct.unpack(">I", l_bytes)[0]
                    if length == 0: continue # Keep-alive

                    m_data = await asyncio.wait_for(reader.readexactly(length), 15)
                    m_id = m_data[0]

                    # --- MESSAGE HANDLING ---
                    if m_id == 1: # Unchoke
                        choked = False
                    elif m_id == 0: # Choke
                        choked = True
                    elif m_id == 5: # BITFIELD
                        bf[:] = m_data[1:]
                        # --- THE SEEDER CHECK (CRITICAL) ---
                        # We use 'bf' here because that's where the data is stored
                        from bitfield import is_seeder
                        if not is_seeder(bf, self.pm.num_pieces):
                            print(f"👋 Peer {ip} is stuck at 94% too. Rotating...")
                            return # Exit this peer worker and try a new DHT peer
                            
                    elif m_id == 4: # HAVE
                        idx = struct.unpack(">I", m_data[1:5])[0]
                        if (idx//8) < len(bf): bf[idx//8] |= (1 << (7-(idx%8)))
                        if idx < self.pm.num_pieces:
                            self.pm.update_availability(bf)
                        if is_seeder(bf,self.pm.num_pieces):
                            print(f"👋 Peer {ip} is a seeder! Prioritizing...")

                    # --- REQUEST LOGIC ---
                    if not choked:
                        remaining = self.pm.num_pieces - len(self.pm.completed)
                        
                        if remaining <= 100: # --- END GAME MODE ---
                            end_game_reqs = self.pm.get_end_game_requests()
                            random.shuffle(end_game_reqs)
                            # Request more blocks to flood the few seeders we find
                            for p_idx, b_begin, b_len in end_game_reqs[:50]:
                                if peer_has_piece(bf, p_idx):
                                    writer.write(struct.pack(">IBIII", 13, 6, p_idx, b_begin, b_len))
                        else: # --- STANDARD MODE ---
                            p_idx = await self.pm.reserve_next_piece(bf)
                            if p_idx is not None:
                                reqs = self.pm.get_block_requests(p_idx)
                                for b, l in reqs:
                                    writer.write(struct.pack(">IBIII", 13, 6, p_idx, b, l))
                        
                        await writer.drain()

                    # --- RECEIVE DATA ---
                    # We expect a PIECE message (ID 7)
                    if m_id == 7:
                        last_active = time.time()
                        p_idx_rec = struct.unpack(">I", m_data[1:5])[0]
                        offset = struct.unpack(">I", m_data[5:9])[0]
                        block = m_data[9:]
                        
                        if p_idx_rec not in self.pm.completed:
                            if p_idx_rec not in self.pm.blocks: self.pm.blocks[p_idx_rec] = {}
                            if offset not in self.pm.blocks[p_idx_rec]:
                                self.pm.blocks[p_idx_rec][offset] = block
                                self.downloaded += len(block)

                            if self.pm.is_piece_complete(p_idx_rec):
                                data = self.pm.verify_piece(p_idx_rec)
                                if data:
                                    # Save to disk
                                    with open(self.output_path, "r+b") as f:
                                        f.seek(p_idx_rec * self.pm.piece_length)
                                        f.write(data)
                                    await self.pm.mark_complete(p_idx_rec)
                                    print(f"✅ Piece {p_idx_rec} verified! Progress: {len(self.pm.completed)/self.pm.num_pieces:.1%}")
                                else:
                                    await self.pm.release_piece(p_idx_rec)

            except Exception as e:
                pass # Silent fail to allow the loop to try the next peer
            finally:
                if writer: writer.close()
            await asyncio.sleep(1) # Breath before next peer attempt

    def update_availability(self, bitfield: bytes):
        """Increments the global count for pieces held by this peer"""
        for i in range(self.num_pieces):
            if peer_has_piece(bitfield, i):
                self.availability[i] += 1

    async def download(self):
        if os.path.exists(self.output_path):
            await self.pm.check_existing_pieces(self.output_path)
        else:
            os.makedirs(os.path.dirname(self.output_path), exist_ok=True)
            with open(self.output_path, "wb") as f: f.truncate(self.pm.total_length)

        self.start_time = time.time()
        print(f"Connecting to {len(self.peers)} peers...")
        tasks = [asyncio.create_task(self.peer_worker(ip, port)) for ip, port in self.peers]
        
        try:
            while len(self.pm.completed) < self.pm.num_pieces:
                perc = (len(self.pm.completed) / self.pm.num_pieces) * 100
                elap = time.time() - self.start_time
                speed = (self.downloaded / elap) / 1024 / 1024 if elap > 0.5 else 0
                bar = "█" * int(perc // 3) + "-" * (30 - int(perc // 3))
                print(f"\r|{bar}| {perc:.1f}% | Speed: {speed:.2f} MB/s", end="")
                await asyncio.sleep(1)
            print("\n✅ Download Complete!")
        finally:
            for t in tasks: t.cancel()

async def download_from_peers_async(torrent_path, peers, output_path, max_peers=40, pipeline=10):
    downloader = AsyncPeerDownloader(torrent_path, peers, output_path, max_peers)
    return await downloader.download()