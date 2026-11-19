# Fossil Hybrid HR and Gen 6 Hybrid

> **Status**: Spec Available (identify-only; untested here)
> **Protocol**: BLE GATT, owner-key verification and continuous AES-CTR file upload
> **Manufacturer**: Fossil Group
> **Manufacturer Status**: Abandoned smartwatch product line

## Overview

The Hybrid HR and Gen 6 Hybrid family can verify an existing 16-byte owner key
and perform an encrypted caller-supplied file upload locally. The bounded spec
is [`fossil-hybrid-hr.yaml`](https://github.com/liberatedbread/liberatedbread-protocol-specs/blob/main/device-specs/devices/fossil-hybrid-hr.yaml).
It covers Hybrid HR 42 mm (`DN1.0`), 38 mm (`IV0.0`), Gen 6 Hybrid 44/45 mm and
Skagen Jorn 42 mm (`VA0.0`), and Jorn 38 mm (`WA0.0`). Gen 6 OLED and older
non-HR families are excluded; no Citizen compatibility is asserted.

The only mutation is an **advanced, attended upload of caller-supplied bytes to a
caller-supplied handle**. This spec does not implement file download, watch-app
installation, firmware update, factory reset, notifications, configuration,
activity, heart rate, SpO2 or other health sync. Handle and file-type semantics
remain unknown, so the generic upload is not an installer recipe.

A dedicated session handler is still required, hence `integration: identify_only`.
No watch, real key, account, personal file or health data was used for the spec
or vectors.

## Initial Setup

| Property | Value |
|----------|-------|
| Setup required | Yes: a currently valid owner-exported 16-byte key |
| Primary method | `ble_direct` with fresh nonce verification |
| Alternative | Server-backed initial pairing challenge, then local ECDH |
| Service | `3dda0001-957f-7d4a-34a6-74696673696d` |
| Passphrase protection | `not_applicable`; protect the watch key in secure storage |
| Confidence | Medium from pinned public source; no project hardware run |

### Existing owner key

1. Obtain only your own valid key through an owner-authorized export. Never put
   it in source, logs, fixtures, clipboard or network traffic. Firmware and
   re-pairing can rotate it; `DN1.0.2.21r.v1` is specifically documented as
   invalidating an existing key, not as the only version that can do so.
2. Match the custom service and exact model, then confirm all required
   characteristics. Model codes are not asserted advertisement-name prefixes.
3. Subscribe to the authentication and file-control responses and request MTU
   512. Use the **actual negotiated MTU**, not the request, in the chunk formula.
4. Generate eight fresh phone-random bytes and complete verification. Do not
   attempt file access until the separate result arrives with code zero.
5. Preserve both session nonces only for the upload IV. On any type, nonce,
   handle, status, packet-order or CRC failure, stop and discard the session.

### New-key provisioning boundary

Official and WatchAuthenticator flows first complete a **server-backed
pre-shared-key challenge**, including any required watch confirmation. Only then
do they exchange public keys locally, derive an ECDH secret and use its first 16
bytes as the working key. That local second phase is not proof of server-free
self-keying after unpair/reset, and direct unsolicited ECDH to a reset watch is
not established. No independent replacement key server is verified here.

Vendor-app unpairing and factory reset are reported to invalidate the working
key. Exact deletion of watch files/settings is outside this spec, which provides
no reset command. With a still-valid key, rejoining only needs a fresh nonce
verification and no backend. After invalidation, the initial server phase is
needed again. Do not copy WatchAuthenticator's trust-all certificate validation
or secret logging.

## Pairing

| Property | Value |
|----------|-------|
| Pairing required | Yes, application-layer owner-key verification |
| Security mode | `app_layer` |
| OS BLE bonding | `none` required by this bounded source path |
| PIN source | Derived per-watch key, not a numeric PIN |
| One bond at a time | False; multi-client behavior is unknown |
| Confidence | Medium; public implementation, not a project hardware run |

A factory reset is not an ordinary rejoin step. If a key fails after update or
re-pairing, stop rather than trying candidate keys or skipping directly to ECDH.

## Protocol Summary

### GATT

| UUID | Role |
|------|------|
| `3dda0001-957f-7d4a-34a6-74696673696d` | Custom service |
| `3dda0002-957f-7d4a-34a6-74696673696d` | Basic requests, outside this spec |
| `3dda0003-957f-7d4a-34a6-74696673696d` | File open/close and responses |
| `3dda0004-957f-7d4a-34a6-74696673696d` | Encrypted bulk-file data |
| `3dda0005-957f-7d4a-34a6-74696673696d` | Owner-key verification |

### Key verification: zero-IV CBC only here

Generate fresh eight-byte phone nonce `P`, then:

1. Send `02 01 01 || P` (11 bytes).
2. Require the 20-byte challenge `02 01 01 00 || ciphertext`. Decrypt its one
   16-byte block with AES-128-CBC, no padding and a 16-byte zero IV.
3. The plaintext must be `W || P`, where `W` is the watch's eight-byte nonce.
   Reject any mismatch with the exact `P` just sent.
4. Half-swap to `P || W`, encrypt with the same key and zero IV, and send
   `02 02 01 || ciphertext` (19 bytes).
5. Wait for the separate three-byte `02 02 <result>`. **Only result zero is
   success.** Nonzero or missing completion stops the session.

This proves key possession and binds both nonces into file IV derivation. The
zero IV is not reused for file content, and the exchange is not a general secure
session protocol. Production must never reuse a fixed phone nonce.

The synthetic vector uses challenge ciphertext
`3729a36cafe984ff46227042ee2483f6` and half-swapped response ciphertext
`0a940bb5416ef045f1c39458c653ea5a`, all from an invented key/nonces.

### Nonce-derived file IV and continuous CTR

Start with 16 zero bytes, then:

```text
iv[2:8]  = P[0:6]
iv[8]    = 00
iv[9:16] = W[0:7]
iv[7]    = (iv[7] + 1) mod 256
```

Equivalently:

```text
00 00 P0 P1 P2 P3 P4 (P5+1 mod 256) 00 W0 W1 W2 W3 W4 W5 W6
```

`P[6:8]` and `W[7]` are unused. For the synthetic nonces the IV is
`00000001020304060008090a0b0c0d0e`.

File content uses AES-128-CTR with no padding and standard big-endian counter
increment from this IV. **Encrypt packet indices and content as one continuous
stream.** A non-block-aligned packet advances the keystream position, so resetting
at the next packet produces different, invalid bytes. The download path has
unresolved second-packet counter probing; do not import or guess it for upload.

### Open upload

Send this 15-byte request on `3dda0003-957f-7d4a-34a6-74696673696d`:

| Offset | Size | Meaning |
|--------|------|---------|
| 0 | 1 | `03` open-upload request |
| 1–2 | 2 | Caller-supplied handle, little-endian |
| 3–6 | 4 | Zero |
| 7–10 | 4 | `file_length + 16`, little-endian |
| 11–14 | 4 | Same declared length repeated |

Require the established five-byte, low-nibble-type-3 open response before bulk
writes. Other open-response forms are not inferred.

### Plaintext stream and two different CRCs

```text
handle_le16 || 02 || 00 || uint32_le(0) || uint32_le(file_length)
|| file_bytes || uint32_le(CRC32C(file_bytes))
```

The 12-byte header plus file plus four-byte trailer totals `file_length + 16`.

- **Inner trailer:** CRC32C (Castagnoli) over file bytes only.
- **Outer completion value:** ordinary CRC32 (zlib/ISO-HDLC) over the entire
  plaintext upload buffer—header, file and CRC32C trailer.

The check strings distinguish them: CRC32C(`123456789`) is `e3069283`, while
CRC32(`123456789`) is `cbf43926`. Both travel as little-endian uint32 values.

### MTU chunks and packet indices

```text
att_write_payload  = min(512, max(23, negotiated_mtu) - 3)
content_per_packet = att_write_payload - 1
packet             = packet_index:u8 || next content_per_packet bytes
```

Indices start at zero and must arrive exactly once, in order. The additional one
byte is the packet index; MTU 23 therefore yields 19 content bytes and 20 bytes
per write including the index. MTU 515 or above reaches the 512-byte cap, or 511
content bytes. Reject a transfer requiring more than 256 packets rather than
silently wrapping the index; this is a client-side ambiguity guard, not a claimed
vendor file-size limit. Also reject `file_length > 0xffffffef`, so the declared
`+16` cannot wrap uint32.

Encrypt each complete indexed packet with the continuous CTR context and write
only ciphertext. Reassembly/decryption must restore indices and plaintext exactly.

### Completion and close

1. Wait for low-nibble type 8 with at least 12 bytes. Require result zero at
   offset 3, the expected little-endian handle at offset 1, and the exact outer
   CRC32 little-endian at offset 8. A short response without the CRC is not success.
2. Send `04 || handle_le16`.
3. Require exactly four close-response bytes with low-nibble type 4, matching
   handle and result zero. Only then report completion.

Do not send close as if a failed completion had succeeded. Discard the session on
any error instead of retrying with the same nonces or stream position.

## Independent vectors

`scripts/test_fossil_hybrid_hr_spec.py` implements AES encryption/decryption,
CBC, CTR, CRC32C and framing with the standard library (plus the normal YAML/test
runner). It checks the NIST CBC vector, nonce freshness/mismatch/result failures,
IV derivation, both CRC algorithms, MTU boundaries, packet-index limits,
continuous non-aligned encryption, and completion/close rejection cases.

The invented 24-byte file produces a 40-byte upload buffer. At MTU 23 the three
encrypted packets are:

```text
853f1c4aa5c14d2302586a5ad595f33ad9778334
f3ffa35ec9a918964f5a49a6847dc860c8141970
646ae0
```

Their lengths are 20, 20 and 3 bytes including indices. The vector is not an app,
firmware image, health record or capture from a watch.

## References

- [Gadgetbridge Fossil device support](https://gadgetbridge.org/gadgets/wearables/fossil/)
- [Gadgetbridge Hybrid HR internals](https://gadgetbridge.org/internals/specifics/fossil-hybrid/)
- [Gadgetbridge source (pinned)](https://codeberg.org/Freeyourgadget/Gadgetbridge/src/commit/d283919316880eb727d3c9e032597635e5c6846d)
- [Fossil server pairing guidance](https://gadgetbridge.org/basics/pairing/fossil-server/)
- [WatchAuthenticator (pinned)](https://github.com/dakhnod/WatchAuthenticator/tree/3126ce12f3d598a128e4f0a87b286f19a369de23)

No manual link is included: the research pass recorded blocked official and
aggregator manual pages rather than a verified manual document.
