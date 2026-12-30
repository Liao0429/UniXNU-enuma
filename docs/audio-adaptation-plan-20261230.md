# enuma audio on macOS: inventory + adaptation plan (2026-12-30)

Measured on NAS `~/unixnu-enuma-macos/work-enuma` (read-only) +
`out-stage1/enuma/macos-27.3-26C5035r/enuma_macos/kernel/kernel.macho`
(145,784,832 B, sha256 55a001ec...e65b7, F stubs 84).
No kernel build, no staging change in this batch: audio has **no F stub**
to delete, and the real enuma driver is not in the mac kernel at all.
Blind-staging it would collide with the pipa DSP stack that *is* in.

## 1. What is actually in the mac kernel today (strings, measured)

Present: `pipa_audio_probe`, `pipa_audio_amps{,_probed,_active}`,
`pipa_audio_acf_fw/size`, `pipa_adsp_{probe,send,channel,fw_*}`,
`ShengAudio` / `ShengAudioUserClient`, `sheng_audio_{memory,request,
service_start}`, `native_audio_service`, PipaSound/PipaSoundService
objects. Absent: every `enuma_audio_*` and `cs35l41` string (count 0/0).

So the staged stack is pipa's: PipaAudio.cpp (984L, 4x AW88261,
boot arg `pipa-audio=<0..5>`, default 0 = off), PipaWcd9380.cpp (432L),
PipaSound.cpp (532L, ring -> Q6ASM -> ADM -> AFE 0x9020 tertiary TDM,
4 channels / 4 amps), PipaSoundService.cpp (97L, ShengAudio ABI service;
macOS sandbox grant for `coreaudiod,com.apple.audio.Core-Audio-Driver-
Service.helper` already coded), PipaAdsp/PipaAprSysctl (BSD list in
build-gop-legacy-display.py, "audio DSP protocol code staged").
LegacyDisplayProbe.cpp:722-723 calls `pipa_audio_probe()` +
`pipa_wcd9380_probe()`; both default-off.

Correction to stub-inventory-20261230.md: "do not stage pipa audio" is
already false — pipa audio *is* staged (first-pass source list compiles
PipaAudio/PipaAdsp/PipaSound/PipaWcd9380 unconditionally), it is just
never enabled, and its amp layer addresses AW88261 at 0x34-0x37 which
do not exist on enuma. Enabling `pipa-audio>=3` on enuma would pulse
reset GPIOs and probe absent chips on the shared buses: do not.

Dead boot arg: board.toml sets `enuma-audio=1`, but nothing in the mac
kernel parses `enuma-audio` (only `pipa-audio`, plus `enuma-audio-hpf/
-spin` inside the unstaged EnumaAudioDriver). It currently does nothing.

## 2. enuma sources that exist but are not staged (package/audio/)

| File | Lines | Role |
|---|---|---|
| EnumaAudioDriver.cpp | 3051 | IOService+IOUserClient, 8xCS35L41 + SMEM/GLINK/IPCC + Q6AFE/Q6ASM, test tone, pacing thread |
| Sm8250LpassAudio.c/.h | 2994/662 | SMEM/GLINK/APR, PIL planning, AFE/ASM, 8ch tone gen |
| Cs35l41Amp.c/.h | 758/237 | amp init: PLL 12.288MHz BCLK, boost, GPIO2, thermal, TDM slot/right-channel, volume/mute |
| Cs35l41Halo.c/.h | 287/97 | Halo DSP firmware load (wmfw/bin) |
| BoleroTxMacro.c/.h | 323/154 | WCD9380 TX macro / DMIC path |
| EnumaAudioHal.cpp | 459 | IOAudio2Device HAL subclass (kernel side) |
| hal/EnumaAudioPlugIn.c | 2523 | AudioServerPlugIn (user side), EnumaAudioAbi.h ring/control |
| hal/build_enuma_audio_hal.py | 462 | builds EnumaAudio.driver — **iPadOS only**: `-target arm64-apple-ios17.0`, arm64-ios TBDs, 4KiB-page ad-hoc codesig |
| test_audio.c | 2735 | host tests (README: gcc/clang ASan+UBSan pass) |

Deps: package/power/EnumaGeniI2c.c (GENI I2C), package/AppsSmmuLock.h,
weak `native_ufs_part_*` (firmware read), weak `enuma_slpi_audio_orient`,
vnode/fcntl file IO, kern/thread pacing. Firmware on NAS (read-only,
not in git): `.cache/firmware/audio/` 22 CS35L41 files, 272K total
(8x {cali,prot}.bin + diag/spk wmfw set); `.cache/firmware/adsp/`
adsp.b00.. segments present.

Board wiring gaps: board.toml has `audio_target =
"arm64e-apple-macos27.0"` but **no `audio_tool`/`audio_driver` key**
(checked board.toml + profiles/ + configs/), so the audio branch in
scripts/build-boot-runtime.py (~line 575, prefix
`Library/Audio/Plug-Ins/HAL` on macos27) never runs and no
EnumaAudio.driver is packed. assemble_rootfs_overlay.py lists
`audio/EnumaAudio.driver` as mandatory core for the iPadOS overlay only.

## 3. Hardware facts (package/audio/README.md, from fdt-live.dts)

8x CS35L41, same two QUPv3 buses pipa uses for AW88261:
`i2c@984000` (SE1): 0x40 BRH (rst GPIO6, irq7, slot0),
0x41 BLH (rst62, irq67, slot1, right-channel),
0x42 BRL (rst69, irq100, slot2), 0x43 BLL (rst49, irq126, slot3).
`i2c@98c000` (SE3): 0x40 TRH (rst50, irq27, slot4),
0x41 TLH (rst78, irq92, slot5), 0x42 TLL (rst30, irq112, slot6,
right-channel), 0x43 TRL (rst144, irq129, slot7).
Tertiary TDM: LPI TLMM GPIO133/134/135/137, Q6AFE port 0x9020,
48kHz 8-slot, BCLK 12.288MHz. WCD9380 codec (headset/mic) on
SoundWire + Bolero macros — separate from speaker path, keep staged
default-off until speakers work.

Verify before coding the channel map: BLH/TLL carry `right-channel`
while their names say L — in CS35L41 DTS terms that property selects
which TDM slot pair half the amp plays, not acoustic side. Do not
derive L/R grouping from names; take it from the DTS slot+right-channel
pairs and confirm with a one-amp-at-a-time test tone at low volume.

## 4. Route decision

Route A (recommended, medium): keep the staged pipa DSP/service stack,
replace only the amp backend + channel map, add a mac HAL plug-in.
- PipaSound already owns ring->ASM->ADM->AFE and calls
  `pipa_audio_amps("setup"/"check"/"on", ...)` (PipaSound.cpp:478).
  Implement that contract for CS35L41 (reuse Cs35l41Amp.c register
  sequences via EnumaGeniI2c or PipaAudio's GENI code; buses/clock
  votes are the same QUP wrap0 SE1/SE3).
- Widen PipaSound 4ch -> 8ch: stereo L/R duplicated to 4 amps per side
  (grouping per section 3 verification), AFE TDM config 8 slots.
- Gate everything behind a redefined `enuma-audio=<stage>` (1=read-only
  probe of 8 amps CHIP_ID, 2=configure muted, 3=test tone low volume,
  4=service+HAL), default 0; remove the dead `enuma-audio=1` from
  board.toml or set it only when stage 1 is proven. Keep pipa-audio
  path compiled but never enabled on enuma (or #ifdef it out for enuma
  once CS35 backend lands, to stop AW88261 probing entirely).

Route B (larger): stage EnumaAudioDriver.cpp + Sm8250LpassAudio +
EnumaAudioHal (IOAudio2) and adapt hal/EnumaAudioPlugIn.c to mac.
Blockers: IOService/IOUserClient/IOAudio2Device vtable ABI staging
against 26C5035r kernelcache (same work as PipaKeyboard/PipaMacHidInput,
per-family), duplicate ADSP ownership vs staged PipaAdsp (GLINK
"lpass"/apr_audio_svc, PIL pas-id 1 — only one owner can boot ADSP),
firmware file-IO path on mac Data volume, pacing thread. Only choose B
if Route A's 4ch-era PipaSound proves too limited (e.g. capture/DMIC).

Either route, HAL plug-in work is the same shape:
- build_enuma_audio_hal.py: arm64-ios -> arm64e-apple-macos27.0,
  TBD targets arm64-macos, codesig page size for mac (verify 16KiB),
  Info.plist bundle for CoreAudio HAL, CDHash into owner-trust bundle.
- board.toml: add `audio_tool` + `audio_driver = "EnumaAudio.driver"`
  so build-boot-runtime packs it under `Library/Audio/Plug-Ins/HAL`.
- Plug-in <-> kernel ABI: ShengAudioAbi.h (Route A, already mac-granted)
  vs EnumaAudioAbi.h (Route B): control page + S16LE ring, selectors
  start/stop/write/set-host-clock; volume/mute via control page diag
  fields or scalar methods — pick one, document in the ABI header.
- Slot budget: HAL bundle + any embedded Halo firmware (272K set) must
  fit boot slot margin (950,272 B at last pack; see RAM checklist
  version note). Halo prot/cali is stage-2: speakers first at capped
  volume (-12dB-style cap like PipaAudio), Halo only after basic path
  is measured, and prefer loading wmfw from Data volume over embedding.

## 5. Ordered landing steps (each default-off, measured before next)

1. CS35 amp backend behind `enuma-audio=1`: probe-only, bounded polls,
   diag counters (probed 0..8, last rc) like enuma_audio_diag layout.
2. Configure muted + volume cap; test tone one slot at a time to fix
   the L/R map empirically.
3. PipaSound 8ch widening + AFE config; adsp stage integration.
4. Mac HAL plug-in build + board audio_tool wiring + trust bundle.
5. Halo firmware (optional), WCD9380 headset/mic (separate stage).
6. Only then consider removing pipa AW88261 code from enuma build.

Not done in this batch, deliberately: no source staged, no kernel
build, F stubs unchanged at 84 (audio never had one). Next batch
should start at step 1 with a compile-only staging + probe-default-off
kernel build (nice/ionice, TV-safe) and report size/stub deltas.
