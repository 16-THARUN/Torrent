def peer_has_piece(bitfield: bytes, index: int) -> bool:
    byte_index = index // 8
    bit_offset = 7 - (index % 8)
    if byte_index >= len(bitfield):
        return False
    return (bitfield[byte_index] >> bit_offset) & 1 == 1

def is_seeder(bitfield: bytes, total_pieces: int) -> bool:
    """Checks if the peer has 100% of the pieces."""
    full_bytes = total_pieces // 8
    remaining_bits = total_pieces % 8
    
    for i in range(full_bytes):
        if bitfield[i] != 0xFF:
            return False
            
    if remaining_bits > 0:
        expected_mask = (0xFF << (8 - remaining_bits)) & 0xFF
        if (bitfield[full_bytes] & expected_mask) != expected_mask:
            return False
    return True