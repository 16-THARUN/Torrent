import hashlib
import os
import asyncio

# Helper to check bitfield bits
def peer_has_piece(bitfield, index):
    byte_index = index // 8
    bit_offset = 7 - (index % 8)
    if byte_index >= len(bitfield): return False
    return ((bitfield[byte_index] >> bit_offset) & 1) == 1

BLOCK_SIZE = 16384

class PieceManager:
    def __init__(self, pieces, piece_length, total_length, block_size=BLOCK_SIZE):
        self.pieces = pieces
        self.piece_length = piece_length
        self.total_length = total_length
        self.block_size = block_size
        self.availability = [0] * self.num_pieces
        self.blocks = {}       # {piece_index: {begin: data}}
        self.completed = set()
        self.in_progress = set()
        self.num_pieces = len(pieces)
        self._lock = asyncio.Lock()
        
        # Track rarity for the Rarest-First algorithm
        self.availability = [0] * self.num_pieces

    def _piece_size(self, piece_index):
        if piece_index == self.num_pieces - 1:
            return self.total_length - (piece_index * self.piece_length)
        return self.piece_length

    # --- THE MISSING METHOD ---
    async def check_existing_pieces(self, file_path):
        """Scans disk to resume partial downloads."""
        if not os.path.exists(file_path): return
        print(f"Checking existing data...")
        with open(file_path, "rb") as f:
            for i in range(self.num_pieces):
                f.seek(i * self.piece_length)
                chunk = f.read(self._piece_size(i))
                if chunk and hashlib.sha1(chunk).digest() == self.pieces[i]:
                    self.completed.add(i)
        if self.completed:
            print(f"✅ Resuming from {len(self.completed)} verified pieces.")

    def is_piece_complete(self, p_idx):
        """Checks if all blocks for a piece are in memory."""
        if p_idx not in self.blocks: return False
        size = self._piece_size(p_idx)
        expected = (size + BLOCK_SIZE - 1) // BLOCK_SIZE
        return len(self.blocks[p_idx]) == expected

      

# Add this method to PieceManager:
    def update_availability(self, bf: bytes):
        """Increments the global count for pieces held by this peer"""
        for i in range(self.num_pieces):
            if peer_has_piece(bf, i):
                self.availability[i] += 1
    def verify_piece(self, p_idx):
        """Hashes assembled blocks and compares to metadata."""
        if not self.is_piece_complete(p_idx): return None
        data = b''.join(self.blocks[p_idx][i] for i in sorted(self.blocks[p_idx]))
        if hashlib.sha1(data).digest() == self.pieces[p_idx]:
            return data
        return None

    async def mark_complete(self, p_idx):
        """Marks piece as done and clears RAM."""
        async with self._lock:
            self.completed.add(p_idx)
            self.in_progress.discard(p_idx)
            self.blocks.pop(p_idx, None)

    async def release_piece(self, p_idx):
        """Returns piece to pool if download fails."""
        async with self._lock:
            self.in_progress.discard(p_idx)
            self.blocks.pop(p_idx, None)

    async def reserve_next_piece(self, peer_bitfield: bytes):
        async with self._lock:
            candidates = [i for i in range(self.num_pieces) 
                          if i not in self.completed and i not in self.in_progress and peer_has_piece(peer_bitfield, i)]
            
            if not candidates: return None
            candidates.sort(key=lambda idx: self.availability[idx])  # Rarest-First
            
            
            piece = candidates[0]
            self.in_progress.add(piece)
            return piece

    async def mark_complete(self, piece_index):
        async with self._lock:
            self.completed.add(piece_index)
            self.in_progress.discard(piece_index)
            # Free memory immediately after disk write
            self.blocks.pop(piece_index, None)

    async def release_piece(self, piece_index):
        async with self._lock:
            self.in_progress.discard(piece_index)

    def add_block(self, piece_index, begin, data):
        if piece_index not in self.blocks: self.blocks[piece_index] = {}
        self.blocks[piece_index][begin] = data

    def is_piece_complete(self, p_idx):
        if p_idx not in self.blocks: return False
        size = self._piece_size(p_idx)
        expected = (size + self.block_size - 1) // self.block_size
        return len(self.blocks[p_idx]) == expected

    def verify_piece(self, piece_index):
        if not self.is_piece_complete(piece_index): return None
        blocks = self.blocks[piece_index]
        data = b''.join(blocks[i] for i in sorted(blocks))
        if hashlib.sha1(data).digest() == self.pieces[piece_index]:
            return data
        return None

    def get_block_requests(self, piece_index):
        size = self._piece_size(piece_index)
        return [(b, min(self.block_size, size - b)) for b in range(0, size, self.block_size)]