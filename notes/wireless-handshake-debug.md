# Working notes — wireless handshake reset loop (PR #427)

Debugging notes for the "Android Auto resets ~every 30 s / phone screen goes black and
restarts" problem on a wireless (Wi-Fi Direct) setup. Head unit: NBT Evo ID6, QNX 6.5.

## Problem
Android Auto connects, then the session is torn down and the phone restarts roughly
every ~30 s. In the daemon log the Bluetooth service is re-registered every ~1.5 s.

## Root cause (two layers)
1. A bad in-car "update" had actually **downgraded** the daemon + plugin to an old build
   whose Bluetooth DSI library failed to load → no SDP registration → constant SPP churn.
   Reinstalling the genuine current release fixed this layer.
2. On the current release, the wireless Bluetooth/SPP handshake itself: in **legacy mode 0**
   the phone accepts the Wi-Fi start (`WifiStartResponse` status 0), connects over TCP, then
   closes Bluetooth as it moves to Wi-Fi. Because the AP info was not sent proactively
   (`sentInfo == false` in mode 0), that close was treated as a **failed handshake**, which
   re-registered the AA Bluetooth service ("what Restart does") and tore the new session down.
   Fast-joining phones loop on this. → **PR #427.**

## The code fix (PR #427)
`milestone-7/src/wireless_setup.cpp`, `runWirelessHandshake()` — on the link-close branch,
return success whenever the phone accepted the start (`startAcked`), not only when we also
sent AP info (`startAcked && sentInfo`). Covers mode 0.

## Runtime workaround (no rebuild)
In `nbt-aad.env` (persists across reboot; applied by the car when it launches the daemon):
```
NBT_SPP_PEEK_MS=0     # don't wait 300 ms at handshake start (fast phones drop the link during the peek)
NBT_WPP_MODE=2        # pin proactive handshake (mode 2 already treats the post-accept close as "joining")
NBT_KEEP_PF=1         # (pre-existing)
```

## Log signatures
- **Bad:** `handshake FAILED (mode 0)` + `re-registering the Android Auto Bluetooth service
  (what Restart does)` repeating every ~1.5 s.
- **Good:** `phone closed Bluetooth after accepting the Wi-Fi start (joining)` → `handshake done`
  → one `Initializing aasdk session`, audio frames climbing, **0** re-registers after connect.

## Handshake internals (for future reference)
- Modes: `0` = legacy, `1` = version-first, `2` = proactive-info. Rotation `kOrder = {2,0,1}`,
  pinnable via `NBT_WPP_MODE`.
- `startAcked` ← set when `WifiStartResponse` arrives with status 0.
- `sentInfo` ← set when the daemon sends a `WifiInfoResponse` (proactively in mode 2, or in
  reply to a `WifiInfoRequest` in mode 0).
- After `runWirelessHandshake()` returns `true`, the caller waits `joinWait` s for the phone's
  TCP connect; if none, it calls `recoverWifiPath()` (gentle). The destructive
  `requestSppBounce()` runs only on the **return-false** (no-accept) path — so the PR's change
  cannot cause a tight re-register loop even on a false "success".
- The `NBT_SPP_PEEK_MS` peek defaults to 300 ms on BMW (`cc.bmw ? 300 : 0`) to avoid writing
  into a foreign BMW-app/BCL link. It also makes mode 2 fail (`link closed before we wrote
  anything`) on phones that close during the peek → falls through to mode 0. Possible follow-up:
  lower the default peek on Wi-Fi Direct, or retry mode 2 with peek off before mode 0.

## Cluster / HUD navigation
- Profile `6wa` is correct for F30. Arrows are sent **only during active guidance**.
- The MOST client must attach (`[MOST] ... link up, comm 1`). This only happens when the
  **car launches the daemon** (the iDrive app sets the library path for the DSI/MOST libs); a
  daemon hand-launched over SSH shows `[MOST] ... link detached` and cannot drive the cluster.
  After a proper reboot the arrows appear: `[KombiNav] SHOW type 1 -> arrow ... road '...'`.

## Build / environment limits
- The daemon needs the QNX SDP 6.5 `qcc` toolchain (ARMv7LE) — **cannot be rebuilt locally**.
  Source-only changes here; they must be built on the proper toolchain and installed on-device.
- Head-unit filesystem is read-only; remount rw with `mount -uw /fs/sda0`, back to ro when done.
- Daemon logs to RAM `/dev/shmem/nbt-aad.log` (+ `-app.log`) when "Save logs to USB" is off;
  `NBT_LOG_FILE` forces a path.
- SSH to the head unit is temporary (re-enabled per boot via the external unlock tool, legacy
  ssh algorithms required). **Access credentials are intentionally kept out of this repo.**

## Pending / follow-ups
- **Controller "double-action"** (iDrive knob press acting in two places — e.g. selecting on the
  map also skips a track / hangs up a call): tied to the screen-exclusivity "state 13" hold;
  may improve now the session is stable, not yet verified in use.
- **Peek follow-up** (see PR #427 notes): default peek vs. fast phones on Wi-Fi Direct.
