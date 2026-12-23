# Built-in Microphone TX Capture Progress (`enuma`, 2026-12-24)

## Summary
- **Volume Curve (`package/audio/hal/EnumaAudioVolume.h`)**: Updated 17-step `enuma_volume_db_steps` to uniform `+2.5 dB/step` across 50%→100% (`-20.0 -> 0.0 dB`), preserving `-72.0 dB` min, `0.0 dB` max, and `-4.0 dBFS` (`20675`) soft limiter ceiling.
- **Bolero TX / VA Macro (`package/audio/BoleroTxMacro.{h,c}`)**: Fixed `CDC_TX_VOL_CTL` (`0x040C`), `CDC_TX_PATH_SEC7` (`0x042C`), added `CDC_TX_PATH_SEC2` (`0x0418`) HPF zero-gate sequence, fixed `PGA_MUTE` (bit 4) / `CLK_EN` (bit 5) swap, fixed `ADC_MUX_CFG0` (`(d + 1) << 4`), enabled `DMIC2_CTL` bit 0 (`FREQ_MCLK = 9.6 MHz`), and wired optional `VA_MACRO` (`0x03370000`) fs-gen + DMIC clocks. Wired into `profiles/enuma/binding_board.py` and `profiles/enuma/profile.json`.
- **Q6AFE/Q6ADM/Q6ASM TX (`package/audio/Sm8250LpassAudio.{h,c}`)**: Fixed `OPEN_READ_V3` topology (`ASM_NULL_POPP_TOPOLOGY = 0x00010C68`), added `q6asm_build_enc_cfg_pcm_v2` (40B exact layout), `q6afe_build_hw_vote`, `q6adm_build_device_close_v5`, `q6asm_build_pause`, `tx_in_flight` RX/TX APR response demux, `READ_DONE_V2` 36B parser, `map_tx_buffer`/`unmap_tx_buffer`, and `enable_bolero_clocks()`.
- **Host Unit Tests (`package/audio/test_audio.c`)**: **16/16 PASS** under `clang -O2 -g -Wall -Wextra -Werror -fsanitize=undefined`.

## Live Hardware Verification
- **`v141`**: Booted cleanly on retry (`AUDIO st=5 amps=8/8 lpass=5 AUDIO_OTP ok=8/8`). Running `COM4 audio-mic 0 400` triggered immediate reset because `testMicCapture()` touched Bolero MMIO before enabling Q6AFE HW votes & core clocks.
- **`v142` (Clock ordering fixed)**: Booted cleanly on first try (`AUDIO st=5 amps=8/8 lpass=5 AUDIO_OTP ok=8/8`). `COM4 audio-mic 0 400` ran **zero crash / zero reboot**:
  - `enable_bolero_clocks()` + Bolero TX/VA/LPI init + separate 64 KiB TX DMA buffer mapping **PASSED** (`map=0xb0fd51d8`, RX speaker `map=0xb0fc5ab8` untouched).
  - Returned: `AUDIO_MIC rc=-5 st=6 dmic=0 sub=0 done=0 bytes=0 fr=0 peak=0 nz=0 mean=0 map=0xb0fd51d8 copp=0 s01=0x00000000 op=0x110e8 ast=0x1`.
- **`v143` / `v144` (Live-verified on `<enuma-serial>`, `out/boot-v144.img`, 175 MiB)**:
  - Booted cleanly on first try (`GPU st=10 pub=1 ok=26 err=0`, `AUDIO st=5 amps=8/8 lpass=5 AUDIO_OTP ok=8/8`, `CRASH total=2`, `UFS s35=326/0 sense=0x0`).
  - `COM4 audio-mic 0 400` returned: `AUDIO_MIC rc=-5 st=6 tsub=5 dmic=0 sub=0 done=0 bytes=0 fr=0 peak=0 nz=0 mean=0 map=0xb0fd51d8 copp=0 s01=0x00000000 op=0x110e8 ast=0x1`.
  - **Steps 1–4 (`enable_bolero_clocks`, `CDC_DMA_CONFIG`, `AFE_PORT_CMD_DEVICE_START`, `OPEN_READ_V3`) ALL PASSED on real SM8250 hardware.**
  - Exact single remaining blocker: **`tsub=5` (`q6asm_build_enc_cfg_pcm_v2` / `ASM_STREAM_CMD_SET_ENCDEC_PARAM = 0x00010C10`)** returned `ast=0x1` (`ADSP_EFAILED`). Next step: verify exact `struct asm_enc_cfg_blk_param_v2` field order (`frames_per_buf` vs `enc_cfg_blk_size` vs `enc_cfg_id`) in Linux `q6asm.c` (`apr_audio-v2.h`), fix those 8 bytes, retest `audio-mic 0..3 400`, and wire `EnumaAudio.driver` HAL input.
