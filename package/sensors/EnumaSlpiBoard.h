/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * Copyright (c) 2026, UniXNU contributors. All rights reserved.
 *
 * Adapted from:
 *   - Denis0x00-UniXNU-j716f @ bb3e147
 *   - shinyquagsire23-UniXNU-pdx203 @ 3983e71
 *
 * Hardware and protocol constants for Xiaomi Pad 5 Pro 5G (enuma, SM8250-AC)
 * SLPI (SSC / DSPS) sensor subsystem.
 *
 * Verified against enuma stock fdt-live.dts, uefipil.cfg, MemoryMapLib.c,
 * NON-HLOS.bin (slpi.mdt / slpir.jsn / slpius.jsn), and vendor_a (/etc/sensors/):
 *   - /reserved-memory/pil_slpi_region@88c00000 (0x88C00000, size 0x02F00000 = 47 MiB)
 *   - /soc/qcom,ssc@5c00000 (qcom,pas-id = <0x0c>, qcom,smem-id = <0x1a8>,
 *     qcom,sysmon-id = <0x03>, qcom,firmware-name = "slpi",
 *     vdd_cx/vdd_mx corner 0x180, slpi.mdt ELF32 phnum=22 span=0x2f00000 reloc=1)
 *   - /soc/qcom,smp2p-dsps (qcom,smem = <0x1e1 0x1ae> = <481 430>,
 *     interrupts/mboxes = <ipcc 4 2>, qcom,local-pid = <0>, qcom,remote-pid = <3>)
 *   - /soc/qcom,glink/dsps (qcom,remote-pid = <3>, mboxes/interrupts = <ipcc 4 0>,
 *     qcom,glink-label = "dsps", channels "IPCRTR" & "fastrpcglink-apps-dsp")
 *   - /soc/qcom,msm-fast-rpc/qcom,msm_fastrpc_compute_cb13..15 (label = "sdsprpc-smd",
 *     apps_smmu@15000000 SIDs 0x541, 0x542, 0x543)
 *   - Sensors on SSC: ST LSM6DSO (accel+gyro), AMS TCS3701 (front ALS/prox),
 *     AKM AK991x (mag), Semtech SX932x (SAR).
 */
#ifndef ENUMA_SLPI_BOARD_H
#define ENUMA_SLPI_BOARD_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ---- SLPI (SSC / DSPS) PIL / SMEM / SMP2P / IPCC / GLINK ---- */
#define ENUMA_SLPI_PIL_PHYS              0x88C00000ULL
#define ENUMA_SLPI_PIL_SIZE              0x02F00000ULL /* 47 MiB (inside UEFI PIL Reserved 0x86000000..0x93200000) */
#define ENUMA_SLPI_PAS_ID                12u           /* 0x0c */
#define ENUMA_SLPI_SYSMON_ID             3u
#define ENUMA_SLPI_REMOTE_PID            3u            /* SMEM / SMP2P / GLINK DSPS pid */

#define ENUMA_SLPI_SMEM_PHYS             0x80900000ULL
#define ENUMA_SLPI_SMEM_SIZE             0x00200000ULL
#define ENUMA_SLPI_SMEM_ITEM_CRASH       424u          /* 0x1a8 */
#define ENUMA_SLPI_SMEM_ITEM_SMP2P_OUT   430u          /* 0x1ae */
#define ENUMA_SLPI_SMEM_ITEM_SMP2P_IN    481u          /* 0x1e1 */
#define ENUMA_SLPI_SMEM_ITEM_GLINK_DESC  478u
#define ENUMA_SLPI_SMEM_ITEM_GLINK_TX    479u
#define ENUMA_SLPI_SMEM_ITEM_GLINK_RX    480u
#define ENUMA_SLPI_GLINK_FIFO_BYTES      0x4000u

/* IPCC client & signals for SLPI/SSC on SM8250 (qcom,ipcc@408000) */
#define ENUMA_SLPI_IPCC_PHYS             0x00408000ULL
#define ENUMA_SLPI_IPCC_SIZE             0x00001000ULL
#define ENUMA_SLPI_IPCC_CLIENT_SLPI      4u
#define ENUMA_SLPI_IPCC_SIGNAL_GLINK     0u            /* mboxes = <ipcc 4 0> */
#define ENUMA_SLPI_IPCC_SIGNAL_SMP2P     2u            /* mboxes = <ipcc 4 2> */

/* GLINK edge/channels & AOSS QMP load_state JSON */
#define ENUMA_SLPI_GLINK_LABEL           "dsps"
#define ENUMA_SLPI_QRTR_CHANNEL          "IPCRTR"
#define ENUMA_SLPI_FASTRPC_CHANNEL       "fastrpcglink-apps-dsp"
#define ENUMA_SLPI_AOSS_LOAD_STATE_ON    "{class: image, res: load_state, name: slpi, val: on}"
#define ENUMA_SLPI_AOSS_LOAD_STATE_OFF   "{class: image, res: load_state, name: slpi, val: off}"

/* SDSP/SLPI FastRPC apps_smmu (0x15000000) SIDs from fdt-live.dts sdsprpc-smd cb13..15 */
#define ENUMA_SLPI_SMMU_PHYS             0x15000000ULL
#define ENUMA_SLPI_SMMU_SIZE             0x00100000ULL
#define ENUMA_SLPI_SMMU_SID_CB13         0x0541u
#define ENUMA_SLPI_SMMU_SID_CB14         0x0542u
#define ENUMA_SLPI_SMMU_SID_CB15         0x0543u
#define ENUMA_SLPI_SMMU_SID              ENUMA_SLPI_SMMU_SID_CB13
#define ENUMA_SLPI_SMMU_SID_IDX          1u            /* sid_pos = 32 -> (1ULL << 32) | phys32 */

/* Verified SoC / Servreg metadata (fdt-live.dts + slpir.jsn / slpius.jsn) */
#define ENUMA_SLPI_SOC_ID                356u          /* qcom,msm-id 0x164 */
#define ENUMA_SLPI_SOC_REV               0x00020001u   /* 2.1 */
#define ENUMA_SLPI_BOARD_ID              0x2Eu
#define ENUMA_SLPI_DOMAIN_ROOT           "msm/slpi/root_pd"
#define ENUMA_SLPI_DOMAIN_SENSOR         "msm/slpi/sensor_pd"
#define ENUMA_SLPI_QMI_INSTANCE_ID       90u

/* Well-known Qualcomm QMI service IDs on SM8250 SLPI */
#define ENUMA_QMI_SVC_SERVREG_LOCATOR    66u           /* 0x0042 */
#define ENUMA_QMI_SVC_SERVREG_NOTIF      67u           /* 0x0043 */
#define ENUMA_QMI_SVC_SNS_CLIENT         400u          /* 0x0190 */
#define ENUMA_QMI_SVC_TFTP_RFS           4096u         /* 0x1000 */

/* Shared sensor telemetry snapshot (exported by EnumaSlpiProbe.cpp for EnumaUsbCdc) */
struct enuma_sensor_telemetry {
    int32_t  state;          /* bring-up stage (negative on failure) */
    uint8_t  slpi_ready;     /* 1 once SMP2P slave-kernel READY seen */
    uint8_t  fastrpc_open;   /* 1 once GLINK fastrpcglink-apps-dsp is up */
    uint8_t  qrtr_open;      /* 1 once GLINK IPCRTR is up */
    uint8_t  reserved;
    uint32_t fastrpc_reqs;   /* reverse-RPC calls served */
    uint32_t qrtr_rx;        /* QRTR packets received */
    int32_t  accel_mg[3];    /* latest Apple-frame accel in milli-g */
    int32_t  gyro_mdps[3];   /* latest Apple-frame gyro in milli-deg/s */
    int32_t  als_mlux;       /* latest ambient light in milli-lux */
    uint32_t orient;         /* committed ENUMA_ORIENT_* (0..6) */
    uint32_t hid_accel_cnt;  /* HID accel reports pushed */
    uint32_t hid_orient_cnt; /* HID orientation reports pushed */
    uint32_t hid_als_cnt;    /* HID ambient-light reports pushed */
    int32_t  err;            /* last error code (0 = ok) */
    int32_t  frpc_last_err;  /* dedicated FastRPC error (not masked by lastErr) */
    int32_t  attach_rc;      /* INIT_ATTACH(PD=2) transport rc */
    int32_t  attach_dsp_ret; /* INIT_ATTACH(PD=2) DSP return code */
    uint32_t smmu_gfsr;      /* apps_smmu GFSR snapshot */
    uint32_t smmu_gfsynr0;   /* apps_smmu GFSYNR0 snapshot */
    uint32_t smmu_gfsynr1;   /* apps_smmu GFSYNR1 snapshot */
    int8_t   persist_mounted;/* 0=uninit, 1=mounted RO, -1=unavailable */
    uint8_t  pad_tail[3];
};

#ifdef __cplusplus
}
#endif

#endif /* ENUMA_SLPI_BOARD_H */
