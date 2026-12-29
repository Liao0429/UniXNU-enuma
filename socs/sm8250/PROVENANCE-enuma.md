# socs/sm8250 provenance (enuma work copy, 2026-12-29 stage1)

Copied verbatim from 7HE-W0R1D/UniXNU-pipa-macos27 `socs/sm8250/`
at commit de805df2780dd0924fc9b055582ff31e22623b6a (de805df), because the FFT-infra
UniXNU-sm8250-common pin previously in feeds.toml
(166235ec2480ff0992627b7aafa15c65ce6b4efa) ships only
patches/xnu (iPadOS17/xnu-10063) and no patches/xnu-12377 series,
which macOS 27.3 (xnu-12377.121.6) requires. Same SM8250-AC silicon.

Enuma-local deltas on top of the pipa copy (only file: dts/sm8250.dtsi):
- `ufs:` label alias added to the ufshc node (enuma.dts uses &ufs).
- Inert gpu/gmu/gpu_smmu nodes added (enuma.dts uses &gpu/&gmu/&gpu_smmu;
  addresses from pipa GpuPowerBoard.h, sizes from enuma EnumaGpuStage1.cpp;
  no unixnu,adt-name, so ADT output is unchanged). Verify vs enuma dtbo in stage2.

Reproducibility: local sources are not recorded in unixnu.lock (status
reports this). This file + feeds.toml comment are the pin record until
FFT sm8250-common gains xnu-12377 or this soc is published as its own repo.
License: keep pipa soc file headers (BSD-2-Clause-Patent) intact.
