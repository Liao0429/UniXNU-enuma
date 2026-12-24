// SPDX-License-Identifier: BSD-2-Clause-Patent
// SM8250-AC (kona) Venus 5.x kernel driver entrypoints & telemetry.
// Strictly gated behind boot-arg enuma-venus=1 (default 0 / disabled).
#ifndef ENUMA_VENUS_H
#define ENUMA_VENUS_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Exported diagnostics (read by COM4 "venus" command):
 *   [0] state: 0=off, 1=clk_on, 2=fw_loaded, 3=hfi_ready, 4=pas_done, 0xffffffff=err
 *   [1] last_err (signed int32 cast to uint32)
 *   [2] fw_rc (firmware load rc / bytes indicator)
 *   [3] irq_count (GIC SPI 206 interrupts observed)
 *   [4] hfi_ok (1 if SYS_INIT_DONE received with err_type=0)
 *   [5] smmu_faults (SMMU fault count, 0 if clean)
 *   [6] ctrl_status (last VIDC_CPU_CS_SCIACMDARG0 read)
 *   [7] pas_rc (last PAS SMC rc)
 */
extern volatile uint32_t enuma_venus_diag[8];
extern char enuma_venus_fw_ver[64];

void enuma_venus_start(void);
int enuma_venus_run_self_test(char *out_buf, int out_cap);

#ifdef __cplusplus
}
#endif

#endif /* ENUMA_VENUS_H */
