/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * enuma_cam_hook.m — C7 lightweight mediaserverd hook (DYLD_INSERT_LIBRARIES).
 * Bridges CMIOExtension discovery in BWFigCaptureDeviceVendor and reports C7 diagnostics
 * to EnumaCameraReport slots 4..7 so COM4 `cam` proves live mediaserverd integration.
 */
#import <Foundation/Foundation.h>
#import <IOKit/IOKitLib.h>
#import <objc/runtime.h>
#include <stdint.h>
#include <stdio.h>
#include "EnumaCameraAbi.h"

static uint32_t gHookStage = 0u;
static void (*gOrigUpdateCMIO)(id, SEL) = NULL;
static void (*gOrigRegisterCMIO)(id, SEL, id) = NULL;

static void c7_report(uint32_t slot, uint32_t val)
{
    io_service_t svc = IOServiceGetMatchingService(kIOMainPortDefault, IOServiceMatching("EnumaCamera"));
    if (!svc) return;
    io_connect_t conn = 0;
    if (IOServiceOpen(svc, mach_task_self(), 0, &conn) == KERN_SUCCESS) {
        const uint64_t in[2] = { slot, val };
        (void)IOConnectCallScalarMethod(conn, EnumaCameraReport, in, 2, NULL, NULL);
        IOServiceClose(conn);
    }
    IOObjectRelease(svc);
}

static void hook_updateCMIOExtensionDevices(id self, SEL _cmd)
{
    gHookStage |= 0x04u;
    if (gOrigUpdateCMIO) {
        gOrigUpdateCMIO(self, _cmd);
    }
    c7_report(4u, gHookStage);
}

static void hook_registerCMIOExtensionDevice(id self, SEL _cmd, id dev)
{
    gHookStage |= 0x08u;
    if (gOrigRegisterCMIO) {
        gOrigRegisterCMIO(self, _cmd, dev);
    }
    c7_report(4u, gHookStage);
    c7_report(5u, dev ? 1u : 0u);
}

__attribute__((constructor))
static void enuma_cam_hook_init(void)
{
    gHookStage |= 0x01u;
    Class cls = objc_getClass("BWFigCaptureDeviceVendor");
    if (cls) {
        gHookStage |= 0x02u;
        SEL s1 = sel_registerName("_updateCMIOExtensionDevices");
        Method m1 = class_getInstanceMethod(cls, s1);
        if (m1) {
            gOrigUpdateCMIO = (void (*)(id, SEL))method_setImplementation(m1, (IMP)hook_updateCMIOExtensionDevices);
            gHookStage |= 0x10u;
        }
        SEL s2 = sel_registerName("_registerCMIOExtensionDevice:");
        Method m2 = class_getInstanceMethod(cls, s2);
        if (m2) {
            gOrigRegisterCMIO = (void (*)(id, SEL, id))method_setImplementation(m2, (IMP)hook_registerCMIOExtensionDevice);
            gHookStage |= 0x20u;
        }
    }
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
        sleep(10);
        c7_report(4u, gHookStage);
    });
}
