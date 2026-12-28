# Wave 2 Observation — `#39` UFS 3.0 跨线程异步多槽并发与 GICv3 SPI 297 中断完成（2026-12-28）

## 硬件边界
- SM8250-AC UFSHCI 3.0（`hci=0x300`, `hw=0x40020000`），传统单 Doorbell `UTRLDBR (0x58)` 32 槽、**无 MCQ**。
- `hostWarmSetup()` 零改动（不写 SMMU、不做 HCE 复位、不做 UIC/Hibern8 探测）。
- 槽 `0` 保留给 admin / bounce / panic；槽 `1..31` 为跨线程并发池（`write_cap=15`，保留 `>=16` 读槽防饥饿）；4K 内核最坏碎片上限 `768 KiB` / `192 PRDs` + `kIOReturnNotAligned` bounce 回退。
- 非一致性 DMA 严格保序：读前 `dc civac` + 仅成功读后 `dc ivac`；写前 `dc cvac` + 严禁写后 `dc ivac`。

## 改造内容
- `package/storage/EnumaUfsQueueCore.h`：新增 `quarantined_mask` / `enuma_ufs_slot_quarantine()` / `enuma_ufs_slot_busy_count()`、自适应 `CompletionWait`（`QD>=6` 立即睡眠，`<6` 短 WFE 自旋）、`enuma_ufs_irq_done_mask()` 与统一响应校验 `enuma_ufs_validate_response()`。
- `package/storage/test_ufs_queue.c`：扩展为 7 组 ASan+UBSan `-Wall -Wextra -Werror` 主机 C 单测（PRDT/4K 边界、31 槽公平性、超时槽隔离、自适应等待决策、乱序完成/早到 ISR、响应/sense/residual 校验、SCSI 重试）。
- `profiles/enuma/store-ufs.py`：
  - `enumaUfsInitConcurrentLocked()` 初始化独立 `gSlotLock`（绝不与 `gHost.lock` 嵌套）并绑定 GICv3 SPI `297`（电平高有效 `edge=false`），`UTRIACR=0`，`IE=UTRCE`（boot-arg `enuma-ufs-irq`，默认 `1`）。
  - 无锁 `enumaUfsIsr()`：Fatal `IS` (`0x71880`) 立即关 `IE` 止风暴并置 `poisoned` 唤醒全部槽；正常 `IS.UTRCS` 先 W1C `IS=1; dsb sy` 再读 `UTRLDBR (0x58)` 按槽唤醒 `gUfsSlotGen[s]`。
  - `native_ufs_store_read` / `readv`（首槽阻塞、次槽非阻塞防 AB-BA 死锁）/ `write` (`fua=1`) / `write_cached` (`fua=0`) / `writev`（移除 `StoreTransportGuard` 消除自死锁）/ `sync` 全部切至跨线程并发 `enumaUfsExecIo` / `enumaUfsExecSync`。
  - `RootCommands.h` 槽 `0` 仅检查 `UTRLDBR & 1u`，IRQ 模式下由 ISR 统一 W1C `IS=1`。
- `package/usb/EnumaUsbCdc.cpp`：`UFS` 遥测行追加 `irq=<mode>/<cnt> slp=<sleeps> pkb=<peak_busy> wzc=<write_zc_ops> bnc=<bounce_ops>`。

## 实机验收
- 主机 C 单测：`scripts/run_host_c_tests.sh` **22/22 PASS**（含 7 组 `test_ufs_queue`）。
- 镜像：`out/current/bootimg-0.bin` `182,546,432 B`（`174.09 MiB <= 176 MiB`），`xnu-objects` 全命中缓存。
- `fastboot getvar product` 确认唯一 `enuma`，`fastboot boot` 首启成功（`COM4` `19.5s` 枚举，电池 `100%` / `0 mA`）：
  - `78.8s`：`UFS hci=0x300 hw=0x40020000 fua=0 s35=2/0 sense=0x0 rv=320/139 zc=1385/31 pk=4 irq=1/1199 slp=347 pkb=4 wzc=11 bnc=1`
  - `145.6s`：`UFS hci=0x300 hw=0x40020000 fua=0 s35=88/0 sense=0x0 rv=552/255 zc=28068/31 pk=4 irq=1/26926 slp=2707 pkb=6 wzc=3265 bnc=1`
  - `214.3s`：`UFS hci=0x300 hw=0x40020000 fua=0 s35=389/0 sense=0x0 rv=1180/550 zc=54172/31 pk=4 irq=1/51845 slp=5820 pkb=7 wzc=13783 bnc=1`
- 并发峰值 `pkb=7`、零拷贝 I/O `54,172` 次、零拷贝并发写 `13,783` 次、SPI 297 完成中断 `51,845` 次、自适应睡眠 `5,820` 次、bounce 回退仅 `1` 次，`sense=0x0`，零超时、零挂死、零数据损坏。
- 顺带验证 `COM4 key home`：`KEY_OK key=home ms=100`, `BTN ev=2 mask=0x0 err=0`, `flips=143`。
