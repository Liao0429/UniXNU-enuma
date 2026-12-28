// SPDX-License-Identifier: BSD-2-Clause-Patent
// Adapted from Orange Pi 5's Evb10HidProbe.cpp and LegacyDisplayProbe.cpp:
// Copyright (c) 2026, UniXNU contributors; see the r23 host record.
#include <IOKit/IOCatalogue.h>
#include <IOKit/IOLib.h>
#include <IOKit/IOService.h>
#include <libkern/c++/OSArray.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSIterator.h>
#include <libkern/c++/OSKext.h>
#include <libkern/c++/OSMetaClass.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSString.h>
#include <libkern/c++/OSSymbol.h>
#include <mach/kmod.h>
#include <pexpert/pexpert.h>

extern kmod_info_t g_kernel_kmod_info;
extern "C" kern_return_t OSKextLoadKextWithIdentifier(const char *);
extern "C" void enuma_hid_static_init(void) __asm__("__GLOBAL__sub_I_NativeHidInput.cpp");
extern "C" void enuma_hid_sensors_static_init(void) __asm__("__GLOBAL__sub_I_NativeHidSensors.cpp");
extern "C" IOService *native_hid_input_allocate(void);
extern "C" IOService *native_hid_sensor_allocate(void);
extern "C" IOService *native_hid_gyro_allocate(void);
extern "C" IOService *native_hid_orient_allocate(void);
extern "C" IOService *native_hid_als_allocate(void);
extern "C" IOService *native_hid_prox_allocate(void);
extern "C" void enuma_touch_start(void);
extern "C" void enuma_buttons_start(void);
extern "C" void enuma_gpu_start(void) __attribute__((weak_import));
extern "C" void enuma_backlight_start(void) __attribute__((weak_import));
extern "C" void enuma_battery_start(void) __attribute__((weak_import));
extern "C" void enuma_rtc_start(void) __attribute__((weak_import));
extern "C" void enuma_cpufreq_start(void) __attribute__((weak_import));
extern "C" void enuma_usb_cdc_start(void) __attribute__((weak_import));
extern "C" void enuma_wifi_start(void) __attribute__((weak_import));
extern "C" void enuma_bt_start(void) __attribute__((weak_import));
extern "C" void enuma_audio_start(void) __attribute__((weak_import));
extern "C" void enuma_baseband_start(void) __attribute__((weak_import));
extern "C" void enuma_camera_start(void) __attribute__((weak_import));
extern "C" void enuma_sensors_start(void) __attribute__((weak_import));

extern "C" {
void native_hid_input_observed(unsigned, int) {}
bool native_hid_input_requested(void) { return false; }
}

// One independent observation, not a readiness or input-delivery signal.
static unsigned enuma_hid_digitizer_seen;
static_assert(sizeof(unsigned) == 4 && alignof(unsigned) == 4 &&
    __atomic_always_lock_free(sizeof(unsigned), &enuma_hid_digitizer_seen));

extern "C" unsigned enuma_hid_digitizer_sample(void)
{
    return __atomic_load_n(&enuma_hid_digitizer_seen, __ATOMIC_RELAXED);
}

static IORegistryEntry *findEventDriver(IORegistryEntry *parent, unsigned depth)
{
    if (!depth) return nullptr;
    OSIterator *children = parent->getChildIterator(gIOServicePlane);
    if (!children) return nullptr;
    IORegistryEntry *driver = nullptr;
    while (OSObject *child = children->getNextObject()) {
        IORegistryEntry *entry = OSDynamicCast(IORegistryEntry, child);
        if (!entry) continue;
        if (entry->metaCast("IOHIDEventDriver")) {
            driver = entry;
            driver->retain();
            break;
        }
        driver = findEventDriver(entry, depth - 1);
        if (driver) break;
    }
    children->release();
    return driver;
}

static bool publishDigitizerProperties(IORegistryEntry *entry)
{
    return entry->setProperty("Built-In", true) &&
           entry->setProperty("DisplayIntegrated", true) &&
           entry->setProperty("PrimaryUsagePage", 0x0dULL, 32) &&
           entry->setProperty("PrimaryUsage", 4ULL, 32);
}

extern "C" void native_hid_live_checkpoint(IOService *device)
{
    // The one combined device's timer calls this after normal matching. Its
    // keyboard-first descriptor otherwise makes the event service look like (1,6).
    static bool published;
    if (published) return;
    IORegistryEntry *driver = findEventDriver(device, 4);
    if (!driver) return;
    IORegistryEntry *interface = driver->getParentEntry(gIOServicePlane);
    published = true; // Do not repeatedly notify attached user clients.
    const bool ok = interface && publishDigitizerProperties(interface) &&
                    publishDigitizerProperties(driver);
    if (ok)
        __atomic_store_n(&enuma_hid_digitizer_seen, 1, __ATOMIC_RELAXED);
    printf("enuma HID stand-in: digitizer properties=%d\n", ok);
    driver->release();
}

static void startStandin(IOService *resource)
{
    const OSSymbol *name = OSSymbol::withCString("IOHIDDevice");
    const OSMetaClass *meta = name ? OSMetaClass::getMetaClassWithName(name) : nullptr;
    const unsigned size = meta ? meta->getClassSize() : 0;
    OSSafeReleaseNULL(name);
    if (size != 208) {
        printf("enuma HID stand-in: IOHIDDevice size=%u, expected 208\n", size);
        return;
    }
    void *handle = OSMetaClass::preModLoad(g_kernel_kmod_info.name);
    if (!handle) {
        printf("enuma HID stand-in: preModLoad failed\n");
        return;
    }
    enuma_hid_static_init();
    enuma_hid_sensors_static_init();
    const auto status = OSMetaClass::postModLoad(handle);
    if (status) {
        printf("enuma HID stand-in: postModLoad=%d\n", status);
        return;
    }
    IOService *device = native_hid_input_allocate();
    const bool valid = device && device->metaCast("IOHIDDevice") && device->init();
    const bool attached = valid && device->attach(resource);
    const bool started = attached && device->start(resource);
    printf("enuma HID stand-in: init=%d attach=%d start=%d\n", valid, attached, started);
    if (!started) {
        if (attached) device->detach(resource);
        OSSafeReleaseNULL(device);
    } else {
        /* Register dedicated Built-In SLPI Accelerometer (0xFF00/3) and Gyroscope (0xFF00/9) HID devices. */
        IOService *sensorDev = native_hid_sensor_allocate();
        const bool sValid = sensorDev && sensorDev->metaCast("IOHIDDevice") && sensorDev->init();
        const bool sAtt = sValid && sensorDev->attach(resource);
        const bool sStarted = sAtt && sensorDev->start(resource);
        if (!sStarted) {
            if (sAtt) sensorDev->detach(resource);
            OSSafeReleaseNULL(sensorDev);
            printf("enuma HID stand-in: SLPI Accelerometer start failed (v=%u a=%u)\n",
                   unsigned(sValid), unsigned(sAtt));
        } else {
            printf("enuma HID stand-in: SLPI Accelerometer HID published\n");
        }
        IOService *gyroDev = native_hid_gyro_allocate();
        const bool gValid = gyroDev && gyroDev->metaCast("IOHIDDevice") && gyroDev->init();
        const bool gAtt = gValid && gyroDev->attach(resource);
        const bool gStarted = gAtt && gyroDev->start(resource);
        if (!gStarted) {
            if (gAtt) gyroDev->detach(resource);
            OSSafeReleaseNULL(gyroDev);
            printf("enuma HID stand-in: SLPI Gyroscope start failed (v=%u a=%u)\n",
                   unsigned(gValid), unsigned(gAtt));
        } else {
            printf("enuma HID stand-in: SLPI Gyroscope HID published\n");
        }
        /* Ensure kernel IOHIDEventDriver binds to Built-In 0x20/0x8A Orientation HID interface. */
        if (gIOCatalogue) {
            OSDictionary *pers = OSDictionary::withCapacity(6);
            OSDictionary *pm = OSDictionary::withCapacity(1);
            OSString *bid = OSString::withCString("com.apple.iokit.IOHIDFamily");
            OSString *cls = OSString::withCString("IOHIDEventDriver");
            OSString *prov = OSString::withCString("IOHIDInterface");
            OSString *prod = OSString::withCString("enuma SLPI Orientation");
            OSNumber *score = OSNumber::withNumber(1000000ULL, 32);
            OSArray *arr = OSArray::withCapacity(1);
            if (pers && pm && bid && cls && prov && prod && score && arr) {
                pm->setObject("Product", prod);
                pers->setObject("CFBundleIdentifier", bid);
                pers->setObject("IOClass", cls);
                pers->setObject("IOProviderClass", prov);
                pers->setObject("IOProbeScore", score);
                pers->setObject("IOMatchDefer", kOSBooleanTrue);
                pers->setObject("IOPropertyMatch", pm);
                arr->setObject(pers);
                const bool added = gIOCatalogue->addDrivers(arr, false);
                printf("enuma HID stand-in: Orientation IOHIDEventDriver personality added=%u\n",
                       unsigned(added));
            }
            OSSafeReleaseNULL(arr);
            OSSafeReleaseNULL(score);
            OSSafeReleaseNULL(prod);
            OSSafeReleaseNULL(prov);
            OSSafeReleaseNULL(cls);
            OSSafeReleaseNULL(bid);
            OSSafeReleaseNULL(pm);
            OSSafeReleaseNULL(pers);
        }
        IOService *orientDev = native_hid_orient_allocate();
        const bool oValid = orientDev && orientDev->metaCast("IOHIDDevice") && orientDev->init();
        const bool oAtt = oValid && orientDev->attach(resource);
        const bool oStarted = oAtt && orientDev->start(resource);
        if (!oStarted) {
            if (oAtt) orientDev->detach(resource);
            OSSafeReleaseNULL(orientDev);
            printf("enuma HID stand-in: SLPI Orientation start failed (v=%u a=%u)\n",
                   unsigned(oValid), unsigned(oAtt));
        } else {
            printf("enuma HID stand-in: SLPI Orientation HID published\n");
        }
        /* Ensure kernel IOHIDEventDriver binds to Built-In 0x20/0x41 Ambient Light HID interface. */
        if (gIOCatalogue) {
            OSDictionary *pers = OSDictionary::withCapacity(6);
            OSDictionary *pm = OSDictionary::withCapacity(1);
            OSString *bid = OSString::withCString("com.apple.iokit.IOHIDFamily");
            OSString *cls = OSString::withCString("IOHIDEventDriver");
            OSString *prov = OSString::withCString("IOHIDInterface");
            OSString *prod = OSString::withCString("enuma SLPI Ambient Light");
            OSNumber *score = OSNumber::withNumber(1000000ULL, 32);
            OSArray *arr = OSArray::withCapacity(1);
            if (pers && pm && bid && cls && prov && prod && score && arr) {
                pm->setObject("Product", prod);
                pers->setObject("CFBundleIdentifier", bid);
                pers->setObject("IOClass", cls);
                pers->setObject("IOProviderClass", prov);
                pers->setObject("IOProbeScore", score);
                pers->setObject("IOMatchDefer", kOSBooleanTrue);
                pers->setObject("IOPropertyMatch", pm);
                arr->setObject(pers);
                const bool added = gIOCatalogue->addDrivers(arr, false);
                printf("enuma HID stand-in: ALS IOHIDEventDriver personality added=%u\n",
                       unsigned(added));
            }
            OSSafeReleaseNULL(arr);
            OSSafeReleaseNULL(score);
            OSSafeReleaseNULL(prod);
            OSSafeReleaseNULL(prov);
            OSSafeReleaseNULL(cls);
            OSSafeReleaseNULL(bid);
            OSSafeReleaseNULL(pm);
            OSSafeReleaseNULL(pers);
        }
        IOService *alsDev = native_hid_als_allocate();
        const bool aValid = alsDev && alsDev->metaCast("IOHIDDevice") && alsDev->init();
        const bool aAtt = aValid && alsDev->attach(resource);
        const bool aStarted = aAtt && alsDev->start(resource);
        if (!aStarted) {
            if (aAtt) alsDev->detach(resource);
            OSSafeReleaseNULL(alsDev);
            printf("enuma HID stand-in: SLPI ALS start failed (v=%u a=%u)\n",
                   unsigned(aValid), unsigned(aAtt));
        } else {
            printf("enuma HID stand-in: SLPI Ambient Light HID published\n");
        }
        /* Register IOHIDEventDriver personality for Built-In 0xFF00/0x0008 Proximity HID interface. */
        if (gIOCatalogue) {
            OSDictionary *pers = OSDictionary::withCapacity(6);
            OSDictionary *pm = OSDictionary::withCapacity(1);
            OSString *bid = OSString::withCString("com.apple.iokit.IOHIDFamily");
            OSString *cls = OSString::withCString("IOHIDEventDriver");
            OSString *prov = OSString::withCString("IOHIDInterface");
            OSString *prod = OSString::withCString("enuma SLPI Proximity");
            OSNumber *score = OSNumber::withNumber(1000000ULL, 32);
            OSArray *arr = OSArray::withCapacity(1);
            if (pers && pm && bid && cls && prov && prod && score && arr) {
                pm->setObject("Product", prod);
                pers->setObject("CFBundleIdentifier", bid);
                pers->setObject("IOClass", cls);
                pers->setObject("IOProviderClass", prov);
                pers->setObject("IOPropertyMatch", pm);
                pers->setObject("IOProbeScore", score);
                pers->setObject("IOMatchDefer", kOSBooleanTrue);
                arr->setObject(pers);
                (void)gIOCatalogue->addDrivers(arr, true);
            }
            OSSafeReleaseNULL(arr); OSSafeReleaseNULL(score); OSSafeReleaseNULL(prod);
            OSSafeReleaseNULL(prov); OSSafeReleaseNULL(cls); OSSafeReleaseNULL(bid);
            OSSafeReleaseNULL(pm); OSSafeReleaseNULL(pers);
        }
        IOService *proxDev = native_hid_prox_allocate();
        const bool pValid = proxDev && proxDev->metaCast("IOHIDDevice") && proxDev->init();
        const bool pAtt = pValid && proxDev->attach(resource);
        const bool pStarted = pAtt && proxDev->start(resource);
        if (!pStarted) {
            if (pAtt) proxDev->detach(resource);
            OSSafeReleaseNULL(proxDev);
            printf("enuma HID stand-in: SLPI Proximity failed valid=%u att=%u\n",
                   unsigned(pValid), unsigned(pAtt));
        } else {
            printf("enuma HID stand-in: SLPI Proximity HID published\n");
        }
    }
    // On success retain the allocation for this boot, as on Orange Pi 5.
}

// Called once from load_init_program(), after Data and before exec of launchd.
extern "C" void enuma_hid_standin_start(void)
{
    unsigned enabled = 0;
    if (!PE_parse_boot_argn("sheng-touch-hid", &enabled, sizeof(enabled)) || enabled != 1)
        return;
    // Start A650 GPU bring-up immediately in parallel with IOHIDFamily loading.
    if (&enuma_gpu_start) enuma_gpu_start();
    const int family = OSKextLoadKextWithIdentifier("com.apple.iokit.IOHIDFamily");
    const int driver = family ? -1 : OSKext::loadKextWithIdentifier(
        "com.apple.iokit.IOHIDEventDriver", true, false,
        kOSKextExcludeNone, kOSKextExcludeNone, nullptr);
    printf("enuma HID stand-in: IOHIDFamily=%d IOHIDEventDriver=%d\n", family, driver);
    if (family || driver) return;
    OSDictionary *match = IOService::serviceMatching("IOHIDResource");
    IOService *resource = match ? IOService::waitForMatchingService(match, 5000000000ULL) : nullptr;
    printf("enuma HID stand-in: IOHIDResource=%s\n", resource ? "found" : "missing");
    if (resource) {
        startStandin(resource);
        enuma_touch_start();
        enuma_buttons_start();
        if (&enuma_backlight_start) enuma_backlight_start();
        if (&enuma_battery_start) enuma_battery_start();
        if (&enuma_rtc_start) enuma_rtc_start();
        if (&enuma_cpufreq_start) enuma_cpufreq_start();
        if (&enuma_usb_cdc_start) enuma_usb_cdc_start();
        if (&enuma_wifi_start) enuma_wifi_start();
        if (&enuma_bt_start) enuma_bt_start();
        if (&enuma_audio_start) enuma_audio_start();
        if (&enuma_baseband_start) enuma_baseband_start();
        if (&enuma_camera_start) enuma_camera_start();
        if (&enuma_sensors_start) enuma_sensors_start();
    }
    OSSafeReleaseNULL(resource);
    OSSafeReleaseNULL(match);
}
