#include <cstdint>
#include <cstring>
#include <iostream>

// --- 1. Self-Contained SHA1 Implementation (No OpenSSL needed) ---
#define ROTLEFT(a, b) ((a << b) | (a >> (32 - b)))

void sha1_transform(uint32_t state[5], const uint8_t buffer[64])
{
    uint32_t a, b, c, d, e;
    typedef union
    {
        uint8_t c[64];
        uint32_t l[16];
    } CHAR64LONG16;
    CHAR64LONG16 block[1];
    memcpy(block, buffer, 64);

    // Fix endianness for Windows/Intel
    for (int i = 0; i < 16; i++)
    {
        uint32_t temp = block->l[i];
        block->l[i] = (temp << 24) | ((temp & 0xFF00) << 8) | ((temp & 0xFF0000) >> 8) | (temp >> 24);
    }

    uint32_t *w = block->l;
    uint32_t m[80];
    for (int i = 0; i < 16; ++i)
        m[i] = w[i];
    for (int i = 16; i < 80; ++i)
        m[i] = ROTLEFT(m[i - 3] ^ m[i - 8] ^ m[i - 14] ^ m[i - 16], 1);

    a = state[0];
    b = state[1];
    c = state[2];
    d = state[3];
    e = state[4];

    for (int i = 0; i < 80; ++i)
    {
        uint32_t f, k;
        if (i < 20)
        {
            f = (b & c) | (~b & d);
            k = 0x5A827999;
        }
        else if (i < 40)
        {
            f = b ^ c ^ d;
            k = 0x6ED9EBA1;
        }
        else if (i < 60)
        {
            f = (b & c) | (b & d) | (c & d);
            k = 0x8F1BBCDC;
        }
        else
        {
            f = b ^ c ^ d;
            k = 0xCA62C1D6;
        }
        uint32_t temp = ROTLEFT(a, 5) + f + e + k + m[i];
        e = d;
        d = c;
        c = ROTLEFT(b, 30);
        b = a;
        a = temp;
    }

    state[0] += a;
    state[1] += b;
    state[2] += c;
    state[3] += d;
    state[4] += e;
}

void sha1(const uint8_t *data, size_t length, uint8_t *out_hash)
{
    uint32_t state[5] = {0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0};
    uint64_t total_bits = length * 8;
    uint8_t buffer[64];
    size_t i = 0;
    while (length - i >= 64)
    {
        sha1_transform(state, data + i);
        i += 64;
    }
    memcpy(buffer, data + i, length - i);
    size_t remaining = length - i;
    buffer[remaining++] = 0x80;
    if (remaining > 56)
    {
        memset(buffer + remaining, 0, 64 - remaining);
        sha1_transform(state, buffer);
        remaining = 0;
    }
    memset(buffer + remaining, 0, 56 - remaining);
    for (int j = 0; j < 8; j++)
        buffer[56 + j] = (total_bits >> (56 - 8 * j)) & 0xFF;
    sha1_transform(state, buffer);
    for (int j = 0; j < 5; j++)
    {
        out_hash[j * 4] = (state[j] >> 24) & 0xFF;
        out_hash[j * 4 + 1] = (state[j] >> 16) & 0xFF;
        out_hash[j * 4 + 2] = (state[j] >> 8) & 0xFF;
        out_hash[j * 4 + 3] = state[j] & 0xFF;
    }
}

// --- 2. The Bridge for Python ---
extern "C"
{
    // This is the function Python calls!
    // It returns 1 if the piece is valid, 0 if invalid.
    __declspec(dllexport) int verify_piece(const uint8_t *data, size_t len, const uint8_t *expected_hash)
    {
        uint8_t calculated[20];

        // Use our internal SHA1 (fast!)
        sha1(data, len, calculated);

        // Compare with expected hash
        return memcmp(calculated, expected_hash, 20) == 0 ? 1 : 0;
    }
}