/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * enuma_cam_hook.m — C7 lightweight mediaserverd hook (DYLD_INSERT_LIBRARIES).
 * Hooks verified iPadOS 17.7.11 (21H461) BWFigCaptureDeviceVendor selectors:
 *   - _updateCMIOExtensionDevices
 *   - _handleCMIOExtensionDevicesChangedNotification:
 * Uses bounded background retry (60 x 2s) to wait for EnumaCamera IOService publication,
 * registers _dyld_register_func_for_add_image if CMCapture loads after constructor, and
 * reports diagnostics to EnumaCameraReport slots 4..7 (COM4 `cam`).
 */
#import <Foundation/Foundation.h>
#import <IOKit/IOKitLib.h>
#import <mach-o/dyld.h>
#import <objc/runtime.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include "EnumaCameraAbi.h"

static _Atomic uint32_t gHookStage = 0u;
static _Atomic uint32_t gChangedHits = 0u;
static _Atomic uint32_t gLastOpenRc = 0xFFFFFFFFu;
static _Atomic uint32_t gClassLoaded = 0u;
static _Atomic uint32_t gHooksInstalled = 0u;

static void (*gOrigUpdateCMIO)(id, SEL) = NULL;
static void (*gOrigHandleChanged)(id, SEL, id) = NULL;

static void c7_report_conn(io_connect_t conn, uint32_t slot, uint32_t val)
{
    if (!conn) return;
    const uint64_t in[2] = { slot, val };
    (void)IOConnectCallScalarMethod(conn, EnumaCameraReport, in, 2, NULL, NULL);
}

static void c7_report_all(void)
{
    io_service_t svc = IOServiceGetMatchingService(kIOMainPortDefault, IOServiceMatching("EnumaCamera"));
    if (!svc) return;
    io_connect_t conn = 0;
    const kern_return_t kr = IOServiceOpen(svc, mach_task_self(), 0, &conn);
    atomic_store(&gLastOpenRc, (uint32_t)kr);
    if (kr == KERN_SUCCESS) {
        c7_report_conn(conn, 4u, atomic_load(&gHookStage));
        c7_report_conn(conn, 5u, atomic_load(&gChangedHits));
        c7_report_conn(conn, 6u, (uint32_t)kr);
        c7_report_conn(conn, 7u, atomic_load(&gClassLoaded));
        IOServiceClose(conn);
    }
    IOObjectRelease(svc);
}

static void hook_updateCMIOExtensionDevices(id self, SEL _cmd)
{
    atomic_fetch_or(&gHookStage, 0x04u);
    if (gOrigUpdateCMIO) {
        gOrigUpdateCMIO(self, _cmd);
    }
    c7_report_all();
}

static void hook_handleCMIOChanged(id self, SEL _cmd, id note)
{
    atomic_fetch_or(&gHookStage, 0x08u);
    atomic_fetch_add(&gChangedHits, 1u);
    if (gOrigHandleChanged) {
        gOrigHandleChanged(self, _cmd, note);
    }
    c7_report_all();
}

static void try_install_hooks(void)
{
    if (atomic_load(&gHooksInstalled)) return;
    Class cls = objc_getClass("BWFigCaptureDeviceVendor");
    if (!cls) return;
    uint32_t expected = 0u;
    if (!atomic_compare_exchange_strong(&gHooksInstalled, &expected, 1u)) return;

    atomic_store(&gClassLoaded, 1u);
    atomic_fetch_or(&gHookStage, 0x02u);

    SEL s1 = sel_registerName("_updateCMIOExtensionDevices");
    Method m1 = class_getInstanceMethod(cls, s1);
    if (m1) {
        gOrigUpdateCMIO = (void (*)(id, SEL))method_setImplementation(m1, (IMP)hook_updateCMIOExtensionDevices);
        atomic_fetch_or(&gHookStage, 0x10u);
    }
    SEL s2 = sel_registerName("_handleCMIOExtensionDevicesChangedNotification:");
    Method m2 = class_getInstanceMethod(cls, s2);
    if (m2) {
        gOrigHandleChanged = (void (*)(id, SEL, id))method_setImplementation(m2, (IMP)hook_handleCMIOChanged);
        atomic_fetch_or(&gHookStage, 0x20u);
    }
}

static void on_dyld_image_added(const struct mach_header *mh, intptr_t slide)
{
    (void)mh;
    (void)slide;
    if (!atomic_load(&gHooksInstalled)) {
        try_install_hooks();
    }
}

__attribute__((constructor))
static void enuma_cam_hook_init(void)
{
    atomic_fetch_or(&gHookStage, 0x01u);
    try_install_hooks();
    if (!atomic_load(&gHooksInstalled)) {
        _dyld_register_func_for_add_image(on_dyld_image_added);
    }

    // Bounded background retry: waits up to 120s for EnumaCamera IOService publication, then exits.
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
        for (int i = 0; i < 60; ++i) {
            if (!atomic_load(&gHooksInstalled)) {
                try_install_hooks();
            }
            io_service_t svc = IOServiceGetMatchingService(kIOMainPortDefault, IOServiceMatching("EnumaCamera"));
            if (svc) {
                io_connect_t conn = 0;
                const kern_return_t kr = IOServiceOpen(svc, mach_task_self(), 0, &conn);
                atomic_store(&gLastOpenRc, (uint32_t)kr);
                if (kr == KERN_SUCCESS) {
                    c7_report_conn(conn, 4u, atomic_load(&gHookStage));
                    c7_report_conn(conn, 5u, atomic_load(&gChangedHits));
                    c7_report_conn(conn, 6u, (uint32_t)kr);
                    c7_report_conn(conn, 7u, atomic_load(&gClassLoaded));
                    IOServiceClose(conn);
                    IOObjectRelease(svc);
                    break;
                }
                IOObjectRelease(svc);
            }
            sleep(2);
        }
    });
}
