/**
 * Pure TypeScript FIPS-197 AES-256 + NIST SP 800-38D GCM implementation.
 * Zero-dependency fallback for browsers over plain HTTP LAN IPs where
 * `window.crypto.subtle` is unavailable.
 */

const SBOX = new Uint8Array([
  0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
  0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
  0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
  0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
  0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
  0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
  0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
  0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
  0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
  0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
  0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
  0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
  0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
  0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
  0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
  0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16
])

const RCON = new Uint8Array([0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80])

function xtime(a: number): number {
  return ((a << 1) ^ (a & 0x80 ? 0x1b : 0x00)) & 0xff
}

function expandKey256(key: Uint8Array): Uint8Array {
  if (key.length !== 32) {
    throw new Error(`AES-256 requires a 32-byte key, got ${key.length}`)
  }
  const w = new Uint8Array(240) // 15 round keys * 16 bytes
  w.set(key, 0)
  let bytesGenerated = 32
  let rconIdx = 1
  const temp = new Uint8Array(4)

  while (bytesGenerated < 240) {
    temp[0] = w[bytesGenerated - 4]
    temp[1] = w[bytesGenerated - 3]
    temp[2] = w[bytesGenerated - 2]
    temp[3] = w[bytesGenerated - 1]

    if (bytesGenerated % 32 === 0) {
      const t0 = temp[0]
      temp[0] = SBOX[temp[1]] ^ RCON[rconIdx++]
      temp[1] = SBOX[temp[2]]
      temp[2] = SBOX[temp[3]]
      temp[3] = SBOX[t0]
    } else if (bytesGenerated % 32 === 16) {
      temp[0] = SBOX[temp[0]]
      temp[1] = SBOX[temp[1]]
      temp[2] = SBOX[temp[2]]
      temp[3] = SBOX[temp[3]]
    }

    for (let i = 0; i < 4; i++) {
      w[bytesGenerated] = w[bytesGenerated - 32] ^ temp[i]
      bytesGenerated++
    }
  }
  return w
}

function aes256EncryptBlockInto(roundKeys: Uint8Array, input: Uint8Array, s: Uint8Array): void {
  for (let i = 0; i < 16; i++) {
    s[i] = input[i] ^ roundKeys[i]
  }

  for (let round = 1; round <= 14; round++) {
    // SubBytes
    for (let i = 0; i < 16; i++) s[i] = SBOX[s[i]]

    // ShiftRows (column-major state)
    let tmp = s[1]
    s[1] = s[5]
    s[5] = s[9]
    s[9] = s[13]
    s[13] = tmp

    tmp = s[2]
    s[2] = s[10]
    s[10] = tmp
    tmp = s[6]
    s[6] = s[14]
    s[14] = tmp

    tmp = s[15]
    s[15] = s[11]
    s[11] = s[7]
    s[7] = s[3]
    s[3] = tmp

    // MixColumns (omitted on final round 14)
    if (round < 14) {
      for (let c = 0; c < 16; c += 4) {
        const a0 = s[c]
        const a1 = s[c + 1]
        const a2 = s[c + 2]
        const a3 = s[c + 3]
        const t = a0 ^ a1 ^ a2 ^ a3
        s[c] = a0 ^ t ^ xtime(a0 ^ a1)
        s[c + 1] = a1 ^ t ^ xtime(a1 ^ a2)
        s[c + 2] = a2 ^ t ^ xtime(a2 ^ a3)
        s[c + 3] = a3 ^ t ^ xtime(a3 ^ a0)
      }
    }

    // AddRoundKey
    const offset = round * 16
    for (let i = 0; i < 16; i++) {
      s[i] ^= roundKeys[offset + i]
    }
  }
}

function aes256EncryptBlock(roundKeys: Uint8Array, input: Uint8Array): Uint8Array {
  const s = new Uint8Array(16)
  aes256EncryptBlockInto(roundKeys, input, s)
  return s
}

/** 4-bit Shoup reduction table for GF(2^128) polynomial x^128 + x^7 + x^2 + x + 1 */
const SHOUP_REDUCTION_4BIT = new Uint16Array([
  0x0000, 0x1c20, 0x3840, 0x2460,
  0x7080, 0x6ca0, 0x48c0, 0x54e0,
  0xe100, 0xfd20, 0xd940, 0xc560,
  0x9180, 0x8da0, 0xa9c0, 0xb5e0
])

/** Precomputes a flat 16-entry (256-byte) 4-bit Shoup table for hash subkey H */
function buildShoup4Table(h: Uint8Array): Uint8Array {
  const table = new Uint8Array(16 * 16)
  // table[8] = H (nibble 1000_2 = x^0)
  table.set(h, 8 * 16)

  // table[4] = H * x, table[2] = H * x^2, table[1] = H * x^3
  for (const idx of [4, 2, 1]) {
    const srcOff = idx * 2 * 16
    const dstOff = idx * 16
    const lsb = table[srcOff + 15] & 1
    for (let b = 15; b > 0; b--) {
      table[dstOff + b] = (table[srcOff + b] >>> 1) | ((table[srcOff + b - 1] & 1) << 7)
    }
    table[dstOff] = (table[srcOff] >>> 1) ^ (lsb ? 0xe1 : 0x00)
  }

  // Linear combinations for remaining nibbles
  for (let i = 2; i <= 8; i <<= 1) {
    const iOff = i * 16
    for (let j = 1; j < i; j++) {
      const jOff = j * 16
      const dstOff = (i + j) * 16
      for (let b = 0; b < 16; b++) {
        table[dstOff + b] = table[iOff + b] ^ table[jOff + b]
      }
    }
  }
  return table
}

/** In-place GF(2^128) multiplication y = y * H using 4-bit Shoup table and reusable scratch buffer z */
function gf128MulShoup4InPlace(y: Uint8Array, table: Uint8Array, z: Uint8Array): void {
  z.fill(0)
  for (let byteIdx = 15; byteIdx >= 0; byteIdx--) {
    const b = y[byteIdx]

    // Low nibble (bits 4..7)
    const loOff = (b & 0x0f) << 4
    for (let k = 0; k < 16; k++) z[k] ^= table[loOff + k]

    let rem = z[15] & 0x0f
    for (let k = 15; k > 0; k--) {
      z[k] = (z[k] >>> 4) | ((z[k - 1] & 0x0f) << 4)
    }
    z[0] = z[0] >>> 4
    const r1 = SHOUP_REDUCTION_4BIT[rem]
    z[0] ^= r1 >>> 8
    z[1] ^= r1 & 0xff

    // High nibble (bits 0..3)
    const hiOff = (b >>> 4) << 4
    for (let k = 0; k < 16; k++) z[k] ^= table[hiOff + k]

    if (byteIdx > 0) {
      rem = z[15] & 0x0f
      for (let k = 15; k > 0; k--) {
        z[k] = (z[k] >>> 4) | ((z[k - 1] & 0x0f) << 4)
      }
      z[0] = z[0] >>> 4
      const r2 = SHOUP_REDUCTION_4BIT[rem]
      z[0] ^= r2 >>> 8
      z[1] ^= r2 & 0xff
    }
  }
  y.set(z)
}

function ghashUpdate(
  table: Uint8Array,
  y: Uint8Array,
  data: Uint8Array,
  z: Uint8Array,
  block: Uint8Array
): void {
  for (let offset = 0; offset < data.length; offset += 16) {
    const len = Math.min(16, data.length - offset)
    if (len === 16) {
      for (let i = 0; i < 16; i++) y[i] ^= data[offset + i]
    } else {
      block.fill(0)
      for (let i = 0; i < len; i++) block[i] = data[offset + i]
      for (let i = 0; i < 16; i++) y[i] ^= block[i]
    }
    gf128MulShoup4InPlace(y, table, z)
  }
}

function writeUint64BE(buf: Uint8Array, offset: number, bitLength: number): void {
  const hi = Math.floor(bitLength / 0x100000000)
  const lo = bitLength >>> 0
  buf[offset] = (hi >>> 24) & 0xff
  buf[offset + 1] = (hi >>> 16) & 0xff
  buf[offset + 2] = (hi >>> 8) & 0xff
  buf[offset + 3] = hi & 0xff
  buf[offset + 4] = (lo >>> 24) & 0xff
  buf[offset + 5] = (lo >>> 16) & 0xff
  buf[offset + 6] = (lo >>> 8) & 0xff
  buf[offset + 7] = lo & 0xff
}

function computeGhash(h: Uint8Array, aad: Uint8Array, ciphertext: Uint8Array): Uint8Array {
  const table = buildShoup4Table(h)
  const y = new Uint8Array(16)
  const z = new Uint8Array(16)
  const block = new Uint8Array(16)
  if (aad.length > 0) ghashUpdate(table, y, aad, z, block)
  if (ciphertext.length > 0) ghashUpdate(table, y, ciphertext, z, block)
  block.fill(0)
  writeUint64BE(block, 0, aad.length * 8)
  writeUint64BE(block, 8, ciphertext.length * 8)
  for (let i = 0; i < 16; i++) y[i] ^= block[i]
  gf128MulShoup4InPlace(y, table, z)
  return y
}

function inc32(counter: Uint8Array): void {
  let carry = 1
  for (let i = 15; i >= 12 && carry; i--) {
    const sum = counter[i] + carry
    counter[i] = sum & 0xff
    carry = sum >>> 8
  }
}

function gctr(roundKeys: Uint8Array, icb: Uint8Array, input: Uint8Array): Uint8Array {
  const out = new Uint8Array(input.length)
  if (input.length === 0) return out
  const cb = new Uint8Array(icb)
  const keystream = new Uint8Array(16)
  for (let offset = 0; offset < input.length; offset += 16) {
    aes256EncryptBlockInto(roundKeys, cb, keystream)
    const len = Math.min(16, input.length - offset)
    for (let i = 0; i < len; i++) {
      out[offset + i] = input[offset + i] ^ keystream[i]
    }
    inc32(cb)
  }
  return out
}

function buildJ0(iv: Uint8Array): Uint8Array {
  if (iv.length !== 12) {
    throw new Error(`AES-256-GCM requires a 12-byte IV, got ${iv.length}`)
  }
  const j0 = new Uint8Array(16)
  j0.set(iv, 0)
  j0[15] = 1
  return j0
}

function constantTimeEqual(a: Uint8Array, b: Uint8Array): boolean {
  if (a.length !== b.length) return false
  let diff = 0
  for (let i = 0; i < a.length; i++) {
    diff |= a[i] ^ b[i]
  }
  return diff === 0
}

/**
 * Encrypts plaintext with AES-256-GCM and returns `ciphertext || 16-byte tag`.
 */
export function aes256GcmEncrypt(
  key: Uint8Array,
  iv: Uint8Array,
  plaintext: Uint8Array,
  aad: Uint8Array = new Uint8Array(0)
): Uint8Array {
  const roundKeys = expandKey256(key)
  const h = aes256EncryptBlock(roundKeys, new Uint8Array(16))
  const j0 = buildJ0(iv)
  const icb = new Uint8Array(j0)
  inc32(icb)

  const ciphertext = gctr(roundKeys, icb, plaintext)
  const s = computeGhash(h, aad, ciphertext)
  const tagMask = aes256EncryptBlock(roundKeys, j0)

  const result = new Uint8Array(ciphertext.length + 16)
  result.set(ciphertext, 0)
  for (let i = 0; i < 16; i++) {
    result[ciphertext.length + i] = s[i] ^ tagMask[i]
  }
  return result
}

/**
 * Decrypts `ciphertext || 16-byte tag` with AES-256-GCM and verifies the tag in constant time.
 */
export function aes256GcmDecrypt(
  key: Uint8Array,
  iv: Uint8Array,
  ciphertextWithTag: Uint8Array,
  aad: Uint8Array = new Uint8Array(0)
): Uint8Array {
  if (ciphertextWithTag.length < 16) {
    throw new Error('Invalid AES-256-GCM payload: missing authentication tag')
  }
  const roundKeys = expandKey256(key)
  const h = aes256EncryptBlock(roundKeys, new Uint8Array(16))
  const j0 = buildJ0(iv)

  const ctLen = ciphertextWithTag.length - 16
  const ciphertext = ciphertextWithTag.subarray(0, ctLen)
  const receivedTag = ciphertextWithTag.subarray(ctLen)

  const s = computeGhash(h, aad, ciphertext)
  const tagMask = aes256EncryptBlock(roundKeys, j0)
  const expectedTag = new Uint8Array(16)
  for (let i = 0; i < 16; i++) {
    expectedTag[i] = s[i] ^ tagMask[i]
  }

  if (!constantTimeEqual(expectedTag, receivedTag)) {
    throw new Error('AES-256-GCM authentication tag verification failed')
  }

  const icb = new Uint8Array(j0)
  inc32(icb)
  return gctr(roundKeys, icb, ciphertext)
}
