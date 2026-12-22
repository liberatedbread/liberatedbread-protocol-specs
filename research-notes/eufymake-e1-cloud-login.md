# eufyMake / AnkerMake — cloud account login and device-key provisioning

Clean-room research note. Derived facts only. The mechanism was recovered from
**public** sources, and the one crypto claim that mattered was then checked
against the live API with a throwaway address (no real account, no device).

Sources:

- Two publicly distributed vendor builds, inspected **statically**: the Android
  app **eufyMake** (`com.oceanwing.FDMPrint`, a Flutter app whose Dart AOT image
  and resources carry the endpoint, crypto and model strings), and the macOS
  desktop slicer **Anker Make Studio / "eufyStudio"** (`com.anker.pceufyMake`
  `5.2.1`, whose `libAnkerNet.dylib` carries the matching endpoint set, the
  MQTT AES constant and the P2P-login code path).
- Two public reference clients for the sibling AnkerMake **M5**: the MIT
  **anchormake** project and the **ankermake-m5-protocol** project (`ankerctl`).
  Both carry the login crypto, the fixed server key, and the MQTT key/IV
  verbatim — the shared backend means the M5's published facts apply to the UV
  E1's login and transport.
- The vendor's own published sign-in web bundle (passport / "Make It Real").

No vendor class or method names from the closed builds are recorded here; roles
are paraphrased. Third-party SDK symbols (ThroughTek PPPP/CS2) are kept because
they identify the protocol stack, which is the fact. This covers **local
discovery, the account-login + device-key provisioning, and the transport
shape** — not the full print-control command set.

## The shape in one paragraph

The printers are **cloud-account gated**. A client signs in to an Anker/eufy
"passport" account with **email + password** — the password **sealed** before
it leaves the client (ECDH P-256 against a fixed, app-embedded server key, then
AES) — lists the owner's printers, and fetches each printer's keys. Two
different per-device keys come back: the **`secret_key`** (the MQTT
control-channel key) in the device list, and the **`dsk_key`** (the ThroughTek
P2P **login** key) from a separate `get_dsk_keys` call. The client stores both,
plus the printer's `p2p_did`, and from then on reaches the printer locally over
a ThroughTek P2P tunnel (MQTT with AES-CBC payloads), with the cloud out of the
command path. This is the same "one-time cloud login → fetch per-device keys →
store → control locally" pattern as `roborock-local`.

> **Correction to the earlier revision of this note and the E1 spec.** The DSK
> is **not** the MQTT key. The MQTT payload key is the per-device `secret_key`;
> the DSK authenticates the P2P session. They are two different keys fetched by
> two different calls.

## What was confirmed live

One placeholder sign-in was run per host, with a throwaway
`nobody-<hex>@example.com` address and a password sealed exactly as below:

- **The password seal is correct.** `POST /v2/passport/login` answered
  `code: 26006` ("account incorrect") — the server **decrypted** the sealed
  password and rejected the account, rather than failing on the ciphertext.
  A crypto mistake would not reach an account-lookup error.
- **The token-grab calls need only the auth token.** `query_fdm_list` and
  `get_dsk_keys`, called without a token, answered **HTTP 401** — not the
  **HTTP 463** that the separate transport-encryption layer (below) uses to
  demand a key exchange. So that layer is **not** part of the token grab.

Nothing else was exercised: no `code: 0` sign-in, no device, no P2P.

## Hosts (by region)

Account login and the app API share a host, picked by account region:

| Region group | Host |
|---|---|
| US group (US, CA, MX, BR, AR, CU, BS, AU, NZ) | `make-app.ankermake.com` |
| Everything else | `make-app-eu.ankermake.com` |
| China | `make-app.eufymake.com.cn` |

The regional web sign-in surface exposes the same login at
`{host}/passport/login`. MQTT brokers follow the same split:
`ssl://make-mqtt.ankermake.com` (US), `ssl://make-mqtt-eu.ankermake.com` (EU),
`ssl://make-mqtt.eufymake.com.cn` (CN); the desktop build ships a pinned
`ankermake-mqtt.crt`. Non-production `*-qa`/`*-ci`/`*-beta` hosts under
`eufylife.com` / `eufymake.com` are noted only so a reader does not mistake one
for a control endpoint.

## Account login

**`POST /v2/passport/login`** on the regional host (JSON body):

| Field | Value |
|---|---|
| `email` | account email |
| `password` | **sealed** (see below), base64 |
| `client_secret_info.public_key` | the client's ephemeral P-256 public key, uncompressed, hex |
| `ab` | region code |
| `verify_code`, `captcha_id`, `answer` | only on a retry (2FA / captcha) |

**The password seal** (confirmed live, and published verbatim by both reference
clients):

1. Generate an ephemeral P-256 keypair.
2. ECDH against a **fixed server public key** baked into every client. The
   32-byte shared-secret **X coordinate** is the AES key; the **IV** is its
   first 16 bytes.
3. AES-CBC/PKCS7-encrypt the UTF-8 password; base64 the result into `password`.
4. Send the ephemeral public key (uncompressed `04||X||Y`, hex) as
   `client_secret_info.public_key`.

The fixed server key is a protocol constant, not a per-user secret — it is
published identically in anchormake, ankerctl and the vendor web bundle, so it
is recorded here (the shining-mask precedent for keys published verbatim across
independent projects):

```
04c5c00c4f8d1197cc7c3167c52bf7acb054d722f0ef08dcd7e0883236e0d72a3868d9750cb47fa4619248f3d83f0f662671dadc6e2d31c2f41db0161651c7c076
```

**Reply** `data` carries `auth_token` (~30 days, `token_expires_at`), `user_id`,
`domain` (the API host for later calls), `nick_name`, `email`, `geo_key`,
`server_secret_info.public_key`, and `fa_info.step` when a second factor is
required.

**Return codes:** `0` ok; `26006`/`26108` wrong email or password; `100032`
captcha required (with `captcha_id` and a base64 PNG from
`/passport/generate/captcha`); `100033` captcha wrong; `26050`/`26052` a second
factor; `26105` inactive; `26084` banned; HTTP `401` unauthenticated.

**Second factor** (conditional, not passwordless): when `fa_info.step` is set,
the server issues a temporary token and emails a code; the client resends the
login with `verify_code`. A trusted device skips it. Lockout after 5 failures;
a 24-hour lock after excessive attempts. A resend path exists under
`/app/sendmsg/verify_code`.

## Device list and keys

**`POST /v1/app/query_fdm_list`** (a `/v3/app/...` path also answers), header
`X-Auth-Token`. Reply `data[]` carries, per printer: `station_sn`, `station_id`,
`station_name`, `station_model`, `sku_number`, **`secret_key`** (the MQTT key),
`mqtt_status`, `p2p_status`, **`p2p_did`**, `push_did`, `p2p_license`,
`push_license`, `p2p_conn` / `app_conn` (PPPP init strings), `wifi_mac`,
`bt_mac`, `eth_mac`, `ip_addr`, `wifi_ssid`, `product_region`,
`wipn_enc_dec_key`, `wipn_ndt_aes128key`, `main_sw_version`.

**`POST /v1/app/equipment/get_dsk_keys`** (a `/v3/app/...` path also answers),
header `X-Auth-Token`, body `{station_sns: [...], invalid_dsks: {}}`. Reply
`data.dsk_keys[]` is one element per `station_sn`:
`{station_sn, dsk_key, expiration, about_to_be_replaced}`. `invalid_dsks` lets a
client report DSKs it found invalid, to force a reissue.

## The two per-device keys and the control channel

- **MQTT key = `secret_key`.** Hex; decoded to bytes it is the AES key for the
  MQTT payloads, which are **AES-CBC under a FIXED IV**, the ASCII bytes
  `3DPrintAnkerMake`. Confirmed on the M5 by both reference clients (ankerctl
  decodes `secret_key` to the MQTT key and uses exactly that IV) and matched by
  the desktop build's MQTT constant; the decrypt-failure tell is
  `"Mqtt Aes Cbc Decrypt Error!"`. MQTT **username** is `eufy_` + `user_id`;
  MQTT **password** is the account **email**. Broker port reported as `8789`.
  Topics on the M5 are `/phone/maker/<sn>/{notice,command/reply,query/reply}`;
  the UV line inserts a `field` segment
  (`/phone/maker/field/...`, `/device/maker/field/...`). Payloads are JSON
  carrying an integer command type.
- **P2P login key = `dsk_key`.** Per device, with an `expiration`. It
  authenticates the ThroughTek P2P session (the SDK's device-login-with-DSK
  exchange); it is **not** the MQTT key. Its exact length/encoding, and whether
  it is the raw key or a KDF seed, were not recovered.
- Reachability is local over the older ThroughTek **PPPP / CS2** stack
  (`PPPP_*`, `cs2p2p_*`, `ProbeDID`, relay port, `did:`). A LAN-search entry
  point broadcasts a connect-by-id probe (UDP, to `255.255.255.255`) that a
  printer on the same segment answers, bringing the session up in LAN mode
  rather than over relay. The LAN-search **UDP port was not recovered**;
  `32108` is the CS2/PPPP stack default and is used as a hypothesis, not a fact.
  The ThroughTek SDK credential and the encoded server list baked into the app
  are **not** recorded (a licensed-SDK secret and app internals). File /
  thumbnail / preview transfer has a separate LAN-direct TLS WebSocket path.

## The transport-encryption key exchange (separate from the token grab)

`/v3/pc/oauth/key_exchange` and `/openapi/oauth/key/exchange` set up a per-app
ECDH **session that AES-encrypts and HMAC-signs request bodies** on the
`makeitreal` `/v3/pc` and `/openapi` surface — headers like `X-Key-Ident`,
`X-Request-Ts`, `X-Request-Once`, `X-Signature`, `X-Encryption-Info: algo_ecdh`.
Its signals: HTTP `463` re-run the exchange, `461` timestamp skew, `462` retry.
Curve is P-256. **The `make-app` `/v1`,`/v2` surface — the whole token grab —
does not use it** (confirmed live: 401, not 463). It is recorded only so a
reader does not wire it into the login path, where it does not belong.

## Models

The backend is shared across the printer line. The **eufyMake E1** is the UV
printer; the **AnkerMake M5 / M5C** are the FDM 3D printers. The login + key
flow is common to them; model-specific print commands are out of scope here.

## Confidence

- **Confirmed:** the login endpoint and the password seal (live, to the point
  of server-side decryption); that the token-grab calls need only `X-Auth-Token`
  (live 401, not 463); the fixed server key and the MQTT key/IV (published
  verbatim across independent clients).
- **Reported** (recovered by static inspection / shared-backend reference
  clients, not driven on an E1): the device-list and DSK reply field names, the
  P2P stack, the MQTT topics and broker.

## Open questions

- `dsk_key` exact length / encoding, whether it is the raw P2P key or a KDF
  seed, and its `expiration` / `about_to_be_replaced` semantics.
- Whether a cached `secret_key` + `dsk_key` + `p2p_did` set survives the cloud
  being shut down, and what rotation/unbind does to each.
- The ThroughTek LAN-search probe/reply byte formats and the confirmed UDP port.
- The full command-type vocabulary and MQTT payload formats (out of scope:
  `identify_only`).
