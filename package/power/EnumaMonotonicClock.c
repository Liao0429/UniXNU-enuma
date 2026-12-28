/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * Export missing kern.monotonicclock* sysctls required by PerfPowerServices
 * on enuma (xnu-10063, iPadOS 17.7.11 21H461).
 *
 * Adapted from Kerfand-UniXNU-fuxi @ package/BootDiagExport.c (lines 71-165).
 */
#include <kern/clock.h>
#include <mach/mach_time.h>
#include <stdint.h>
#include <sys/sysctl.h>

static uint64_t enuma_mono_usecs(void)
{
    uint64_t ticks = 0ULL, ns = 0ULL;
    clock_get_uptime(&ticks);
    absolutetime_to_nanoseconds(ticks, &ns);
    return ns / 1000ULL;
}

static int sysctl_enuma_monotonicclock(__unused struct sysctl_oid *oidp,
    __unused void *arg1, __unused int arg2, struct sysctl_req *req)
{
    uint64_t val = enuma_mono_usecs();
    return sysctl_io_number(req, (long long)val, sizeof(val), NULL, NULL);
}

static int sysctl_enuma_monotonicclock_rate(__unused struct sysctl_oid *oidp,
    __unused void *arg1, __unused int arg2, struct sysctl_req *req)
{
    uint64_t rate = 1000000ULL;
    return sysctl_io_number(req, (long long)rate, sizeof(rate), NULL, NULL);
}

static int sysctl_enuma_monotonicclock_offset(__unused struct sysctl_oid *oidp,
    __unused void *arg1, __unused int arg2, struct sysctl_req *req)
{
    uint64_t off = 0ULL;
    return sysctl_io_number(req, (long long)off, sizeof(off), NULL, NULL);
}

SYSCTL_PROC(_kern, OID_AUTO, monotonicclock,
    CTLTYPE_QUAD | CTLFLAG_RD | CTLFLAG_LOCKED, 0, 0,
    sysctl_enuma_monotonicclock, "Q", "Monotonic clock in microseconds");
SYSCTL_PROC(_kern, OID_AUTO, monotonicclock_usecs,
    CTLTYPE_QUAD | CTLFLAG_RD | CTLFLAG_LOCKED, 0, 0,
    sysctl_enuma_monotonicclock, "Q", "Monotonic clock in microseconds");
SYSCTL_PROC(_kern, OID_AUTO, monotonicclock_rate_usecs,
    CTLTYPE_QUAD | CTLFLAG_RD | CTLFLAG_LOCKED, 0, 0,
    sysctl_enuma_monotonicclock_rate, "Q", "Monotonic clock rate in usecs/s");
SYSCTL_PROC(_kern, OID_AUTO, monotoniclock_offset_usecs,
    CTLTYPE_QUAD | CTLFLAG_RD | CTLFLAG_LOCKED, 0, 0,
    sysctl_enuma_monotonicclock_offset, "Q", "Monotonic clock offset in usecs");
