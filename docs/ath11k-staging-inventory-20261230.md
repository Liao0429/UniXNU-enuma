# ath11k (QCA6390) staging inventory — 2026-12-30

Device: enuma (SM8250 / Snapdragon 870, QCA6390 hw2.0, PCI 17cb:1101).
Baseline: F stubs 84, kernel 145,784,832 B, link+prelink RC=0, undefined=0
(Gestures+FlipProbe batch). This batch did NOT land ath11k and did NOT
rebuild: the NAS inventory output failed an execution-risk check, so
running/cloning/building that external source tree needs the owner's
explicit go-ahead first. No tablet touched, no partition change.

## Stub symbols at stake: 27 F stubs

Gate in scripts/build-gop-legacy-display.py:
`_use_pipa_ath11k = build/pipa-ath11k-wifi/libPipaAth11kWifi.a exists and > 65,536 B`.
On NAS that archive directory is absent, so the gate is false.

Group A — emitted only when gate is false (17):
nw_wifi_start, nw_wifi_set_platform, nw_wifi_step, nw_wifi_irq_mode,
nw_wifi_irq_pending, nw_wifi_poll, nw_wifi_wait_ms, nw_wifi_stop,
nw_wifi_set_events, nw_wifi_status_get, nw_wifi_bss_count,
nw_wifi_tx_packet, nw_wifi_control_transport_set, nw_wifi_control_attach,
nw_wifi_control_detach, nw_wifi_control_receive, nw_wifi_control_writable.
Plus weak firmware placeholders pipa_wifi_fw_{amss,m3,board2,board,mac}
(+ *_size), which a real archive replaces.

Group B — emitted UNCONDITIONALLY today (10):
nw_board_mac, nw_wifi_bss_get, nw_wifi_scan, nw_wifi_scan_frequencies,
nw_wifi_connect, nw_wifi_disconnect, nw_wifi_power,
nw_wifi_teardown_pending, nw_wifi_m3_request, nw_wifi_m3_state.

Landing requirement: when the real archive is staged, Group B must also be
gated on `not _use_pipa_ath11k` (or deleted), otherwise the strong F
definitions duplicate the real nw_mainline.c symbols at link time.
Expected result if both groups go: F stubs 84 -> 57.

Consumer already staged in mac list: PipaWifiPcie.cpp (1,981 lines,
kits/enuma copy) referencing the nw_wifi_* ABI; board.toml already lists
build-pipa-ath11k.py in kernel archives and enuma-wifi=5 in kernel_args.

## Present locally on NAS (read-only inventory)

- work-enuma/drivers/PipaAth11kWifi/ (112 KiB): src/nw_qca6390_{mhi,pci,
  wifi,m3,rate,debug}.c, include/pipa_ath11k_{abi,compat}.h,
  tools/build-pipa-ath11k.py, tools/sources.txt, component.toml, README.md.
- work-enuma/package/wifi/: EnumaWifiDriver.cpp (2,115 L),
  EnumaAth11kStack.cpp (1,139 L), EnumaAth11kNet.cpp (1,774 L),
  EnumaWifiNet.cpp (1,531 L), Qca6390Wifi.c (4,500 L), Sm8250Pcie.c (856 L),
  ath11k/nw_wifi_ath11k.c (215 L), ath11k/nw_debug_ath11k.c (63 L),
  ath11k/lx_ath11k_shims.h (95 L), ath11k/sources-ath11k.txt (114 L).
- work-enuma/scripts/build-enuma-ath11k-wifi.py (501 L): overlays the
  enuma adapters onto an Ath12kWifi workspace, expects Linux v7.0.14
  ath11k + mac80211/cfg80211, 110 objects, arm64; requires
  `--workspace <Ath12kWifi with fetched deps/>`.
- work-enuma/profiles/enuma/binding_board.py (353 L): expects
  .cache/firmware/ath11k/QCA6390/hw2.0/{amss20.bin,bd_k81.elf,m3.bin}
  and >=100 ath11k objects extracted from the archive.
- Firmware blobs exist read-only under firmware/non-hlos/image/qca6390/
  (amss20.bin, bd_k81.elf, bd_k81a.elf, bdwlan.elf, bdwlan.e01..e25) and
  firmware/vendor/firmware/wlan/qca_cld/qca6390/. They are NOT staged into
  work-enuma/.cache/firmware/ath11k/QCA6390/hw2.0/ (absent), and must
  never enter git.
- repos/UniXNU-pipa-macos27/patches/submodules/Ath12kWifi.patch (146 L)
  patches an Ath12kWifi tree (shim/include/lx.h, src/nw_cfg80211_control.c,
  src/nw_mainline.c, tools/build-supplicant.py) — proof the upstream tree
  exists in the pipa lineage, but no .gitmodules entry for Ath12kWifi was
  found in repos/{UniXNU,UniXNU-pipa-macos27,UniXNU-enuma,UniXNU-elish},
  so its exact URL/commit is NOT pinned anywhere locally.

## Missing (precise list)

The entire Ath12kWifi workspace — none of it is on the NAS
(no unixnu-deps/ directory, no drivers/Ath12kWifi, no nw_mainline.c /
nw_abi.h anywhere under ~/unixnu-enuma-macos):

1. Upper stack src/ (22 files per drivers/PipaAth11kWifi/tools/sources.txt):
   nw_crypto_mac80211.c, nw_control_wire.c, nw_control.c,
   nw_cfg80211_os.c, nw_cfg80211_native.c, nw_cfg80211_control.c,
   nw_cfg80211_encoding.c, nw_crc32.c, nw_device.c, nw_drop_reasons.c,
   nw_events.c, nw_mainline.c, nw_fils.c, nw_net.c, nw_netdev.c,
   nw_qrtr.c, nw_qrtr_mhi.c, nw_rfkill.c (+ headers incl. include/nw_abi.h,
   src/nw_cfg80211_control.h).
2. Shim: shim/src/lx_rt.c, shim/src/mhi_hook.c, shim/include/lx.h and the
   rest of shim/include/ (lx_pci.h, lx_ath.h, ...), shim/libc/, shim/crypto/,
   shim/mhi/trace.h.
3. deps/linux/ pinned tree (Linux v7.0.14 per build-enuma-ath11k-wifi.py):
   - drivers/net/wireless/ath/ath11k/: core, hal, hal_tx, hal_rx, wmi, mac,
     reg, htc, qmi, dp, dp_tx, dp_rx, ce, peer, dbring, fw, p2p, hw, pcic,
     mhi, pci (.c + headers) — 21 objects.
   - net/mac80211/: 33 files (main..uhr per sources.txt).
   - net/wireless/ (cfg80211): 13 files (core..ocb).
   - drivers/bus/mhi/host/: init, main, pm, boot (+ internal.h, common.h).
   - QMI: qmi_interface.c, qmi_encdec.c.
   - lib/rbtree.c, lib/crypto/arc4.c, drivers/net/wireless/ath/spectral_common.h.
4. Generated trees + tooling: out/{pinned,mac80211,cfg80211,mhi-src,os-src,
   crypto}, generated cfg80211-native-{protocol,events}.c,
   tools/prepare.sh, tools/pin-headers.sh, tools/fetch-sources.py,
   tools/build-supplicant.py, pinned wpa_supplicant 2.12 crypto
   (aes-internal{,-enc}, aes-ccm, aes-gcm, aes-omac1, aes-ctr, aes-siv).
5. Firmware staging (NAS-only, never git): amss/m3/board files into
   .cache/firmware/ath11k/QCA6390/hw2.0/ — note the two naming schemes to
   reconcile: binding_board.py wants amss20.bin/bd_k81.elf/m3.bin, while
   PipaAth11kWifi README wants amss.bin/m3.bin/board-2.bin (QCA-ATH11K-BOARD
   TLV via scripts/extract-wifi-firmware.py, also not present locally).

## Next step (needs owner decision)

Approve fetching the Ath12kWifi workspace from its official UniXNU-lineage
source (exact URL/commit still to be pinned — do not guess), stage it at
~/unixnu-enuma-macos/unixnu-deps/Ath12kWifi (a path build-pipa-ath11k.py
already searches), apply patches/submodules/Ath12kWifi.patch, fetch its
pinned deps, stage firmware into .cache, gate Group B stubs, then rebuild
with run-kernel.sh (nice/ionice/j3) and verify: archive > 65,536 B,
F stubs 84 -> 57, link+prelink RC=0, undefined=0.

## Landed 2026-12-30 (owner go-ahead, NAS nice/ionice, TV unaffected)

- Cloned official UniXNU/Ath12kWifi @ 7a7ea62 to unixnu-deps/Ath12kWifi;
  fetch-sources verified locked Linux v7.0.14 / FreeBSD / wpa_supplicant
  2.12 (FreeBSD checkout pinned to locked commit, supplicant sha256 ok).
- prepare.sh: regenerated awdl-mgmt-rx hook patch context (upstream drift),
  PREPARE_RC=0.
- sources.txt += nw_awdl_bridge.c, nw_awdl_proto.c, nw_p2p_awdl.c
  (newer nw_mainline references 16 AWDL/ROC symbols).
- libPipaAth11kWifi.a built: 116 arm64e objects, 1,928,360 B, ABI parity PASS.
- Group B 10 stubs gated on not _use_pipa_ath11k (F stubs 84 -> 57).
- Firmware staged NAS-only .cache/firmware/ath11k/QCA6390/hw2.0/
  {amss20.bin,bd_k81.elf,m3.bin}; never in git.
- Kernel rebuild: link+prelink RC=0, undefined=0, kernel.macho
  146,014,208 B sha256 512913f7c2031c18298bddc949dd40af0a1d7c5c8473c84122764c6a34a934b7.
- No flash, no partition change, LineageOS data untouched. STOP before flashing.
