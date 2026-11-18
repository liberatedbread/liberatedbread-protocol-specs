# Nura Nuraphone — Research Notes

Date researched: 2026-08-03. Researcher: BT-Classic audio swarm.
Updated 2026-11-18 with the original-Nuraphone firmware-606 findings and the
graduated [`nura-nuraphone` spec](../device-specs/devices/nura-nuraphone.yaml).

## Verdict
**Viable locally with an existing key; fresh recovery has a cloud caveat.**
The original over-ear Nuraphone uses GAIA-derived framing over Bluetooth Classic
RFCOMM (standard SPP UUID, normally channel 1), encrypted with a per-device
16-byte AES key. Three independent open-source clients exist. Ongoing local
control is offline **once the device key is known**; fresh recovery uses Nura's
owner-authenticated backend relay. No public offline enrollment flow or
replacement backend was established. The graduated spec is source-derived and
untested here, not a live confirmation by this project.

This note no longer generalizes the original model's commands to NuraLoop,
NuraTrue, NuraBuds or Denon PerL. Firmware-606 evidence excludes audiometer/tone,
capsense/fit, destructive, other-model and unconfirmed commands.

## Cloud / company status
- Nura (Melbourne) **acquired by Denon (Masimo) April 2023; Nura-branded
  products discontinued shortly after** ([Wikipedia: Nura (company)](https://en.wikipedia.org/wiki/Nura_(company))).
  NuraNow subscription program ended. Company defunct 2023.
- Official app `com.nuraphone.android` still listed on Play (v4.5.4 observed
  2026), but is a dead product's app — expect delisting. Nura backend
  (key provisioning, account, hearing-profile sync) is at-risk; opennura and
  jura docs both warn "back up your key; if the backend dies an existing key
  still works but no new key can be recovered".
- Existing hearing-profile slots are stored on the headphone and can be
  read/selected locally within the firmware-606 confirmed subset. That does
  **not** establish offline profile creation: the official manual excludes
  server-dependent personalisation and profile changes from offline mode, and
  Jura found the firmware-606 audiometer result poll absent. The spec therefore
  includes no audiometer, tone or fit commands and no portable-preference claim.

## Companion app / APK provenance
- **Package**: `com.nuraphone.android` ("nura")
- **Version**: 4.5.4 (versionCode 1410), XAPK splits
- **Source**: apkeep, apk-pure
- **arm64 split SHA-256**: `cb520a2bfa6262f2c55565f294ce74ef2ca13037540e9d11a5b8d01cc1d33975`.
  The older retained armv7 artifact is a different architecture variant, not a
  byte-identical XAPK with a conflicting hash.
- Static analysis covered the Kotlin transport and Flutter/native layers; no
  vendor source tree or internal symbol names are reproduced here.

## Transport (from static analysis + community)
- Bluetooth Classic **SPP/RFCOMM, standard SPP UUID `00001101-0000-1000-8000-00805f9b34fb`**,
  insecure control socket. Community reports GAIA service on **RFCOMM channel 1**
  (opennura); resolve SDP rather than treating that as universal. The vendor iOS
  path uses BLE GATT instead and is outside the graduated Classic spec.
- Quirk (both opennura + jura document this): the headphone "serves the wrong
  Bluetooth channel while streaming audio" — drop the A2DP link first, open the
  control channel, then resume audio. This was not reproduced in the November pack.
- Other Nura product families exist in the app, but their command maps are not
  interchangeable with the original Nuraphone's.

## Protocol
- **GAIA-derived framing**: normal eight-byte and extended nine-byte headers,
  vendor 0x6872 and big-endian commands/lengths, with **no trailing CRC**. Do not
  append a generic GAIA checksum.
- **Crypto layer**: AES-128-GCM with the persistent device key, fresh 12-byte
  nonce, direct 16-byte counter blocks, direction bit and tag before ciphertext.
  It is not safe to feed the direct counter block to a generic API as a non-96-bit
  nonce. Challenge-response authentication repeats for each new session.
- Controls bounded by firmware-606 CONFIRMED evidence: battery, ANC/Social/off,
  immersion, existing profile/name reads and selection, personalised vs neutral
  sound, sleep timeout, button-map read, and hearing-signature read. Raw cable
  and EU-attenuation reads are retained without inferred semantics. No profile
  rename/delete, button remap, tone, fit or reset operation is exposed.
- A response timeout drops the entire session. Rebuild with a fresh nonce rather
  than letting a late response shift the AES counters.

## Prior community reverse engineering (strong)
- [CallumCarmicheal/Nura-Windows](https://github.com/CallumCarmicheal/Nura-Windows) —
  full NuraLib SDK (auth, RFCOMM encrypted session, key provisioning), Apache-2.0.
- [jamesy0ung/opennura](https://github.com/jamesy0ung/opennura) — macOS/iOS client;
  Nuraphone primary, other model support partial. GPLv3. Older opcode/storage
  claims require the corrections in the November findings and are not inherited.
- [RohitJacob/jura_ai](https://github.com/RohitJacob/jura_ai) — macOS fork adding
  on-Mac key recovery via Nura backend relay and firmware-606 command status. GPLv3.

## One-time cloud dependency (explicit)
Fresh recovery needs the device key from Nura's owner-authenticated backend relay
or an owner-authorized export from a previously paired phone. Current backend
success is not independently confirmed. **After a valid key is saved, ongoing
local control is offline.** A second-hand unit without a usable key or backend
access has no established fresh offline enrollment path.

Key storage is not a portable plaintext promise:

- Official Android 4.5.4 stores the key as hex text in encrypted preferences;
  AES-256-SIV preference names and AES-256-GCM values are protected by an
  Android Keystore master key. A raw SharedPreferences file is therefore not a
  usable export, and no offline extraction was performed.
- Current OpenNura can write keys and auth tokens into a mode-0600 JSON config
  instead of keeping them only in Keychain. Nura-Windows also uses JSON and can
  log secrets at Debug/Trace levels; Jura uses one Keychain item. Treat every
  config, export and debug log as sensitive and keep normal logs at Information
  or higher.

## Safety
- Both community projects warn about possible sudden loud output while
  experimenting. Test sound-changing commands attended, off-head with in-ear tips
  out, and stop after any loud or unusual noise. The graduated spec exposes no
  audiometer/tone operations.

## Remaining work
1. Confirm key/bond behavior across factory reset and whether the backend still
   issues a key for the owner's unit; do not invent an offline re-keying route.
2. Revalidate each command on firmware other than 606 and resolve the disputed
   immersion triplets without probing other-model opcodes.
3. Capture the original model's SDP/A2DP behavior and document the separate iOS
   BLE transport before claiming it as an independent-client alternative.
