/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * enuma_cam_hook.m — C7 lightweight mediaserverd hook (DYLD_INSERT_LIBRARIES).
 * Remaps the enuma-camerad CMIOExtension device (E0A10001-...-8856) to appear
 * as a built-in front wide camera to Camera.app / AVFCapture on iPadOS 17.7.11 (21H461):
 *   - FigCaptureSourceBackings:
 *       -initWithSourceInfoDictionaries:commonSettings:hevcSettings:h264Settings:
 *       -addSourceInfoDictionaries:
 *       -sourceInfoDictionaries
 *     (remaps DeviceType=@2 Wide & Position=@2 Front, preserving CaptureDeviceID & UniqueID)
 *   - BWFigVideoCaptureDevice:
 *       -isExternalVariant  (returns YES for our deviceID so CMCapture skips missing H9ISP calibration)
 *   - BWFigCaptureDeviceVendor:
 *       -_handleCMIOExtensionDevicesChangedNotification:  (diagnostic hit counter)
 *
 * Note: -_updateCMIOExtensionDevices is objc_direct in 21H461 and not in the ObjC method list.
 * Diagnostic slots reported to EnumaCameraReport (COM4 `cam` r4..r7):
 *   r4: bitmask (0x01=init, 0x02=vendor, 0x04=remap hit, 0x08=changed hit,
 *                0x10=backings hooked, 0x20=changed hooked, 0x40=isExternalVariant hooked)
 *   r5: remap rewrite hit count
 *   r6: IOServiceOpen("EnumaCamera") return code
 *   r7: vendor class loaded (0/1)
 */
#import <Foundation/Foundation.h>
#import <IOKit/IOKitLib.h>
#import <mach-o/dyld.h>
#import <objc/message.h>
#import <objc/runtime.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include "EnumaCameraAbi.h"

static NSString *const kEnumaCamDeviceID = @"E0A10001-5A20-4C45-9D11-000000008856";

static _Atomic uint32_t gHookStage = 0u;
static _Atomic uint32_t gRemapHits = 0u;
static _Atomic uint32_t gLastOpenRc = 0xFFFFFFFFu;
static _Atomic uint32_t gClassLoaded = 0u;

static _Atomic uint32_t gVendorHooked = 0u;
static _Atomic uint32_t gBackingsHooked = 0u;
static _Atomic uint32_t gVideoDevHooked = 0u;

static void (*gOrigHandleChanged)(id, SEL, id) = NULL;
static id (*gOrigBackingsInit)(id, SEL, NSArray *, NSDictionary *, NSDictionary *, NSDictionary *) = NULL;
static void (*gOrigBackingsAdd)(id, SEL, NSArray *) = NULL;
static NSArray *(*gOrigBackingsInfos)(id, SEL) = NULL;
static BOOL (*gOrigIsExternalVariant)(id, SEL) = NULL;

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
        c7_report_conn(conn, 5u, atomic_load(&gRemapHits));
        c7_report_conn(conn, 6u, (uint32_t)kr);
        c7_report_conn(conn, 7u, atomic_load(&gClassLoaded));
        IOServiceClose(conn);
    }
    IOObjectRelease(svc);
}

static NSArray *enuma_remap_source_infos(NSArray *infos, BOOL *outChanged)
{
    if (outChanged) *outChanged = NO;
    if (![infos isKindOfClass:[NSArray class]] || infos.count == 0) {
        return infos;
    }

    NSMutableArray *result = nil;
    for (NSUInteger i = 0; i < infos.count; ++i) {
        id entry = infos[i];
        if (![entry isKindOfClass:[NSDictionary class]]) {
            if (result) [result addObject:entry];
            continue;
        }
        NSDictionary *dict = (NSDictionary *)entry;
        id mediaType = dict[@"MediaType"];
        id attrsObj = dict[@"Attributes"];
        if (![mediaType isKindOfClass:[NSString class]] ||
            ![(NSString *)mediaType isEqualToString:@"vide"] ||
            ![attrsObj isKindOfClass:[NSDictionary class]]) {
            if (result) [result addObject:entry];
            continue;
        }
        NSDictionary *attrs = (NSDictionary *)attrsObj;
        id devId = attrs[@"CaptureDeviceID"];
        if (![devId isKindOfClass:[NSString class]] ||
            [(NSString *)devId caseInsensitiveCompare:kEnumaCamDeviceID] != NSOrderedSame) {
            if (result) [result addObject:entry];
            continue;
        }
        NSNumber *curType = attrs[@"DeviceType"];
        NSNumber *curPos = attrs[@"Position"];
        if ([curType isKindOfClass:[NSNumber class]] && curType.intValue == 2 &&
            [curPos isKindOfClass:[NSNumber class]] && curPos.intValue == 2) {
            if (result) [result addObject:entry];
            continue;
        }

        if (!result) {
            result = [NSMutableArray arrayWithCapacity:infos.count];
            for (NSUInteger j = 0; j < i; ++j) {
                [result addObject:infos[j]];
            }
        }
        NSMutableDictionary *newAttrs = [attrs mutableCopy];
        newAttrs[@"DeviceType"] = @2; /* BuiltInWideAngleCamera */
        newAttrs[@"Position"] = @2;   /* Front */
        NSMutableDictionary *newDict = [dict mutableCopy];
        newDict[@"Attributes"] = newAttrs;
        [result addObject:newDict];

        atomic_fetch_or(&gHookStage, 0x04u);
        atomic_fetch_add(&gRemapHits, 1u);
        if (outChanged) *outChanged = YES;
    }
    return result ? result : infos;
}

static void hook_handleCMIOChanged(id self, SEL _cmd, id note)
{
    atomic_fetch_or(&gHookStage, 0x08u);
    if (gOrigHandleChanged) {
        gOrigHandleChanged(self, _cmd, note);
    }
    c7_report_all();
}

static id hook_backingsInit(id self, SEL _cmd,
                            NSArray *infos,
                            NSDictionary *commonSettings,
                            NSDictionary *hevcSettings,
                            NSDictionary *h264Settings)
{
    BOOL changed = NO;
    NSArray *mapped = enuma_remap_source_infos(infos, &changed);
    id ret = gOrigBackingsInit ? gOrigBackingsInit(self, _cmd, mapped, commonSettings, hevcSettings, h264Settings) : nil;
    if (changed) {
        c7_report_all();
    }
    return ret;
}

static void hook_backingsAdd(id self, SEL _cmd, NSArray *infos)
{
    BOOL changed = NO;
    NSArray *mapped = enuma_remap_source_infos(infos, &changed);
    if (gOrigBackingsAdd) {
        gOrigBackingsAdd(self, _cmd, mapped);
    }
    if (changed) {
        c7_report_all();
    }
}

static NSArray *hook_backingsInfos(id self, SEL _cmd)
{
    NSArray *orig = gOrigBackingsInfos ? gOrigBackingsInfos(self, _cmd) : nil;
    BOOL changed = NO;
    NSArray *mapped = enuma_remap_source_infos(orig, &changed);
    if (changed) {
        c7_report_all();
    }
    return mapped;
}

static BOOL hook_isExternalVariant(id self, SEL _cmd)
{
    if (gOrigIsExternalVariant && gOrigIsExternalVariant(self, _cmd)) {
        return YES;
    }
    Ivar iv = class_getInstanceVariable(object_getClass(self), "_device");
    if (iv) {
        id figDev = object_getIvar(self, iv);
        if (figDev) {
            SEL idSel = sel_registerName("deviceID");
            if ([figDev respondsToSelector:idSel]) {
                id devId = ((id (*)(id, SEL))objc_msgSend)(figDev, idSel);
                if ([devId isKindOfClass:[NSString class]] &&
                    [(NSString *)devId caseInsensitiveCompare:kEnumaCamDeviceID] == NSOrderedSame) {
                    return YES;
                }
            }
        }
    }
    return NO;
}

static void try_install_hooks(void)
{
    if (!atomic_load(&gVendorHooked)) {
        Class cls = objc_getClass("BWFigCaptureDeviceVendor");
        if (cls) {
            uint32_t exp = 0u;
            if (atomic_compare_exchange_strong(&gVendorHooked, &exp, 1u)) {
                atomic_store(&gClassLoaded, 1u);
                atomic_fetch_or(&gHookStage, 0x02u);
                Method m = class_getInstanceMethod(cls, sel_registerName("_handleCMIOExtensionDevicesChangedNotification:"));
                if (m) {
                    gOrigHandleChanged = (void (*)(id, SEL, id))method_setImplementation(m, (IMP)hook_handleCMIOChanged);
                    atomic_fetch_or(&gHookStage, 0x20u);
                }
            }
        }
    }

    if (!atomic_load(&gBackingsHooked)) {
        Class cls = objc_getClass("FigCaptureSourceBackings");
        if (cls) {
            uint32_t exp = 0u;
            if (atomic_compare_exchange_strong(&gBackingsHooked, &exp, 1u)) {
                int ok = 0;
                Method mInit = class_getInstanceMethod(cls, sel_registerName("initWithSourceInfoDictionaries:commonSettings:hevcSettings:h264Settings:"));
                if (mInit) {
                    gOrigBackingsInit = (id (*)(id, SEL, NSArray *, NSDictionary *, NSDictionary *, NSDictionary *))method_setImplementation(mInit, (IMP)hook_backingsInit);
                    ++ok;
                }
                Method mAdd = class_getInstanceMethod(cls, sel_registerName("addSourceInfoDictionaries:"));
                if (mAdd) {
                    gOrigBackingsAdd = (void (*)(id, SEL, NSArray *))method_setImplementation(mAdd, (IMP)hook_backingsAdd);
                    ++ok;
                }
                Method mInfos = class_getInstanceMethod(cls, sel_registerName("sourceInfoDictionaries"));
                if (mInfos) {
                    gOrigBackingsInfos = (NSArray *(*)(id, SEL))method_setImplementation(mInfos, (IMP)hook_backingsInfos);
                    ++ok;
                }
                if (ok == 3) {
                    atomic_fetch_or(&gHookStage, 0x10u);
                }
            }
        }
    }

    if (!atomic_load(&gVideoDevHooked)) {
        Class cls = objc_getClass("BWFigVideoCaptureDevice");
        if (cls) {
            uint32_t exp = 0u;
            if (atomic_compare_exchange_strong(&gVideoDevHooked, &exp, 1u)) {
                Method mExt = class_getInstanceMethod(cls, sel_registerName("isExternalVariant"));
                if (mExt) {
                    gOrigIsExternalVariant = (BOOL (*)(id, SEL))method_setImplementation(mExt, (IMP)hook_isExternalVariant);
                    atomic_fetch_or(&gHookStage, 0x40u);
                }
            }
        }
    }
}

static BOOL all_hooks_installed(void)
{
    return atomic_load(&gVendorHooked) &&
           atomic_load(&gBackingsHooked) &&
           atomic_load(&gVideoDevHooked);
}

static void on_dyld_image_added(const struct mach_header *mh, intptr_t slide)
{
    (void)mh;
    (void)slide;
    if (!all_hooks_installed()) {
        try_install_hooks();
    }
}

__attribute__((constructor))
static void enuma_cam_hook_init(void)
{
    atomic_fetch_or(&gHookStage, 0x01u);
    try_install_hooks();
    if (!all_hooks_installed()) {
        _dyld_register_func_for_add_image(on_dyld_image_added);
    }

    /* Bounded background retry: waits up to 120s for EnumaCamera IOService publication, then exits. */
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
        for (int i = 0; i < 60; ++i) {
            if (!all_hooks_installed()) {
                try_install_hooks();
            }
            io_service_t svc = IOServiceGetMatchingService(kIOMainPortDefault, IOServiceMatching("EnumaCamera"));
            if (svc) {
                io_connect_t conn = 0;
                const kern_return_t kr = IOServiceOpen(svc, mach_task_self(), 0, &conn);
                atomic_store(&gLastOpenRc, (uint32_t)kr);
                if (kr == KERN_SUCCESS) {
                    c7_report_conn(conn, 4u, atomic_load(&gHookStage));
                    c7_report_conn(conn, 5u, atomic_load(&gRemapHits));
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
