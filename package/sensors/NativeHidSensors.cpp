// SPDX-License-Identifier: BSD-2-Clause-Patent
// Standalone SLPI 4-sensor IOHIDDevice publisher for enuma (Accelerometer, Gyroscope,
// Orientation, Ambient Light) kept strictly separate from the v129 NativeHidInput touch driver.
#include "OriginalHidDeviceABI.h"
#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IOWorkLoop.h>
#include <IOKit/IOTimerEventSource.h>
#include <libkern/c++/OSArray.h>
#include <libkern/c++/OSIterator.h>
#include <libkern/c++/OSString.h>
#include <mach/mach_time.h>
#include <pexpert/pexpert.h>
#include <string.h>

extern "C" {
extern void native_sensor_set_sink(void (*)(void *, int32_t, int32_t, int32_t, uint32_t), void *) __attribute__((weak_import));
extern volatile uint32_t native_sensor_hid_reports[4];
extern void native_gyro_set_sink(void (*)(void *, int32_t, int32_t, int32_t), void *) __attribute__((weak_import));
extern volatile uint32_t native_gyro_hid_reports[4];
extern void native_orient_set_sink(void (*)(void *, uint32_t), void *) __attribute__((weak_import));
extern volatile uint32_t native_orient_hid_reports[4];
extern void native_als_set_sink(void (*)(void *, int32_t), void *) __attribute__((weak_import));
extern volatile uint32_t native_als_hid_reports[4];
extern volatile uint32_t native_sensor_dispatch_stats[4];
}

volatile uint32_t native_sensor_hid_reports[4] = {};
volatile uint32_t native_gyro_hid_reports[4] = {};
volatile uint32_t native_orient_hid_reports[4] = {};
volatile uint32_t native_als_hid_reports[4] = {};
volatile uint32_t native_sensor_dispatch_stats[4] = {};

static const unsigned char kSensorDescriptor[] = {
    0x06,0x00,0xff, 0x09,0x03, 0xa1,0x01,
    0x85,0x07, 0x09,0x03, 0x15,0x00, 0x26,0xff,0x00, 0x75,0x08, 0x95,0x01, 0x81,0x02,
    0xc0,
    0x06,0x0c,0xff, 0x09,0x03, 0xa1,0x01,
    0x05,0x20, 0x09,0x73, 0xa1,0x00,
    0x85,0x04, 0x16,0x80,0xc1, 0x26,0x80,0x3e, 0x55,0x0d, 0x75,0x10, 0x95,0x03,
    0x0a,0x53,0x04, 0x0a,0x54,0x04, 0x0a,0x55,0x04, 0x81,0x02,
    0xc0,
    0xc0
};

static const unsigned char kGyroDescriptor[] = {
    0x06,0x00,0xff, 0x09,0x09, 0xa1,0x01,
    0x85,0x08, 0x09,0x09, 0x15,0x00, 0x26,0xff,0x00, 0x75,0x08, 0x95,0x01, 0x81,0x02,
    0xc0,
    0x06,0x0c,0xff, 0x09,0x03, 0xa1,0x01,
    0x05,0x20, 0x09,0x76, 0xa1,0x00,
    0x85,0x06, 0x16,0x00,0x83, 0x26,0x00,0x7d, 0x55,0x0d, 0x75,0x10, 0x95,0x03,
    0x0a,0x57,0x04, 0x0a,0x58,0x04, 0x0a,0x59,0x04, 0x81,0x02,
    0xc0,
    0xc0
};

static const unsigned char kOrientDescriptor[] = {
    0x05,0x20, 0x09,0x8a, 0xa1,0x01,
    0x06,0x0c,0xff, 0x85,0x05,
    0x15,0x00, 0x25,0x01, 0x55,0x00, 0x75,0x01, 0x95,0x07,
    0x19,0x64, 0x29,0x6a, 0x81,0x02,
    0x95,0x01, 0x81,0x03,
    0xc0
};

static const unsigned char kAlsDescriptor[] = {
    0x06,0x00,0xff, 0x09,0x04, 0xa1,0x01,
    0x85,0x0a, 0x09,0x04, 0x15,0x00, 0x26,0xff,0x00, 0x75,0x08, 0x95,0x01, 0x81,0x02,
    0xc0
};

namespace sensor_edge {
enum { kSlots = 256, kDispatch = 198, kAppendChild = 15, kGetType = 18 };
static uintptr_t originalDispatch = 0;
static uintptr_t *wrappedTable = nullptr;

template<class R, class... A>
static R vcall(OSObject *obj, unsigned slot, A... args) {
    using Fn = R(*)(OSObject *, A...);
    return reinterpret_cast<Fn>((*reinterpret_cast<uintptr_t **>(obj))[slot])(obj, args...);
}

struct VendorTsEventData {
    uint32_t size;
    uint32_t type;
    uint32_t options;
    uint8_t  depth;
    uint8_t  reserved[3];
    uint16_t usagePage;
    uint16_t usage;
    uint32_t version;
    uint32_t length;
    uint32_t tsLo;
    uint32_t tsHi;
};
static_assert(sizeof(VendorTsEventData) == 36, "IOHIDVendorDefinedEventData size");
static VendorTsEventData gOrientTsRing[16];
static uint32_t gOrientTsRingIdx = 0;
static uint64_t gLastOrientTs = 0;

static void attachOrientTimestampChild(OSObject *event) {
    if (!event) return;
    OSArray *existing = *reinterpret_cast<OSArray **>(reinterpret_cast<uint8_t *>(event) + 24);
    if (existing) return;
    OSObject *child = OSMetaClass::allocClassWithName("IOHIDEvent");
    if (!child) return;
    uint64_t ts = *reinterpret_cast<const uint64_t *>(reinterpret_cast<const uint8_t *>(event) + 48);
    if (ts <= gLastOrientTs) ts = gLastOrientTs + 1;
    gLastOrientTs = ts;
    VendorTsEventData *slot = &gOrientTsRing[(gOrientTsRingIdx++) & 15u];
    slot->size = sizeof(VendorTsEventData);
    slot->type = 1u;
    slot->options = 0u;
    slot->depth = 0u;
    slot->reserved[0] = slot->reserved[1] = slot->reserved[2] = 0u;
    slot->usagePage = 0xFF15u;
    slot->usage = 2u;
    slot->version = 0u;
    slot->length = 8u;
    slot->tsLo = static_cast<uint32_t>(ts & 0xFFFFFFFFULL);
    slot->tsHi = static_cast<uint32_t>(ts >> 32);
    uint8_t *raw = reinterpret_cast<uint8_t *>(child);
    *reinterpret_cast<void **>(raw + 16) = slot;
    *reinterpret_cast<uint64_t *>(raw + 40) = 0xFFFFFFFFULL;
    *reinterpret_cast<uint64_t *>(raw + 48) = ts;
    *reinterpret_cast<uint64_t *>(raw + 64) = (1ULL << 1);
    vcall<void, void *>(event, kAppendChild, child);
    child->release();
}

static void dispatch(IOService *self, OSObject *event, IOOptionBits options) {
    if (event) {
        const uint32_t et = vcall<uint32_t, IOOptionBits>(event, kGetType, 0);
        if (et != 11u) { // never touch digitizer events
            native_sensor_dispatch_stats[0] = native_sensor_dispatch_stats[0] + 1;
            if (et == 13u) native_sensor_dispatch_stats[1] = native_sensor_dispatch_stats[1] + 1;
            else if (et == 20u) native_sensor_dispatch_stats[2] = native_sensor_dispatch_stats[2] + 1;
            else if (et == 10u) {
                native_sensor_dispatch_stats[3] = native_sensor_dispatch_stats[3] + 1;
                attachOrientTimestampChild(event);
            }
        }
    }
    reinterpret_cast<void(*)(IOService *, OSObject *, IOOptionBits)>(originalDispatch)(self, event, options);
}

static void installOrientOnly(IORegistryEntry *driver) {
    if (!driver) return;
    const OSMetaClass *meta = driver->getMetaClass();
    const char *name = meta ? meta->getClassName() : nullptr;
    if (!name || strcmp(name, "IOHIDEventDriver") != 0) return;
    uintptr_t *table = *reinterpret_cast<uintptr_t **>(driver);
    if (table == wrappedTable) return;
    if (!wrappedTable) {
        uintptr_t *copy = static_cast<uintptr_t *>(IOMalloc(kSlots * sizeof(uintptr_t)));
        if (!copy) return;
        memcpy(copy, table, kSlots * sizeof(uintptr_t));
        originalDispatch = copy[kDispatch];
        copy[kDispatch] = reinterpret_cast<uintptr_t>(&dispatch);
        __asm__ volatile("dmb ish" ::: "memory");
        wrappedTable = copy;
    }
    *reinterpret_cast<uintptr_t **>(driver) = wrappedTable;
}

// Separate ALS IOHIDEventDriver wrapper so 21H461 CoreBrightness receives real type=12
// ambient light events (21H461 IOHIDFamily discards Report 9 Illuminance descriptors).
enum { kAlsCopyEvent = 201, kAlsEventType = 12 };
struct AlsEventData {
    uint32_t size;
    uint32_t type;
    uint32_t options;
    uint8_t  depth;
    uint8_t  reserved[3];
    uint32_t level;
    uint32_t ch0;
    uint32_t rest[14];
};
static_assert(sizeof(AlsEventData) == 80, "IOHIDAmbientLightSensorEventData size");

static uintptr_t originalAlsDispatch = 0;
static uintptr_t originalAlsCopyEvent = 0;
static uintptr_t *alsWrappedTable = nullptr;
static volatile uint32_t gLatestAlsValid = 0;
static volatile uint32_t gLatestAlsMlux = 0;
static volatile uint32_t gLatestAlsLux = 0;
static AlsEventData gAlsDataRing[16];
static uint32_t gAlsDataRingIdx = 0;
static uint64_t gLastAlsTs = 0;

static OSObject *makeAlsEvent(uint32_t lux, uint32_t mlux) {
    OSObject *evt = OSMetaClass::allocClassWithName("IOHIDEvent");
    if (!evt) return nullptr;
    uint64_t ts = mach_absolute_time();
    if (ts <= gLastAlsTs) ts = gLastAlsTs + 1;
    gLastAlsTs = ts;
    AlsEventData *slot = &gAlsDataRing[(gAlsDataRingIdx++) & 15u];
    memset(slot, 0, sizeof(*slot));
    slot->size = sizeof(AlsEventData);
    slot->type = kAlsEventType;
    slot->level = lux;
    slot->ch0 = mlux;
    uint8_t *raw = reinterpret_cast<uint8_t *>(evt);
    *reinterpret_cast<void **>(raw + 16) = slot;
    *reinterpret_cast<uint64_t *>(raw + 40) = 0xFFFFFFFFULL;
    *reinterpret_cast<uint64_t *>(raw + 48) = ts;
    *reinterpret_cast<uint64_t *>(raw + 64) = (1ULL << kAlsEventType);
    *reinterpret_cast<uint32_t *>(raw + 72) = 0u;
    return evt;
}

static OSObject *alsCopyEvent(IOService *self, uint32_t type, OSObject *matching, IOOptionBits options) {
    if (type == kAlsEventType && __atomic_load_n(&gLatestAlsValid, __ATOMIC_ACQUIRE) != 0u) {
        return makeAlsEvent(__atomic_load_n(&gLatestAlsLux, __ATOMIC_RELAXED),
                            __atomic_load_n(&gLatestAlsMlux, __ATOMIC_RELAXED));
    }
    if (!originalAlsCopyEvent) return nullptr;
    return reinterpret_cast<OSObject *(*)(IOService *, uint32_t, OSObject *, IOOptionBits)>(
        originalAlsCopyEvent)(self, type, matching, options);
}

static void installAlsOnly(IORegistryEntry *driver) {
    if (!driver) return;
    const OSMetaClass *meta = driver->getMetaClass();
    const char *name = meta ? meta->getClassName() : nullptr;
    if (!name || strcmp(name, "IOHIDEventDriver") != 0) return;
    uintptr_t *table = *reinterpret_cast<uintptr_t **>(driver);
    if (table == alsWrappedTable) return;
    if (!alsWrappedTable) {
        uintptr_t *copy = static_cast<uintptr_t *>(IOMalloc(kSlots * sizeof(uintptr_t)));
        if (!copy) return;
        memcpy(copy, table, kSlots * sizeof(uintptr_t));
        originalAlsDispatch = copy[kDispatch];
        originalAlsCopyEvent = copy[kAlsCopyEvent];
        copy[kAlsCopyEvent] = reinterpret_cast<uintptr_t>(&alsCopyEvent);
        __asm__ volatile("dmb ish" ::: "memory");
        alsWrappedTable = copy;
    }
    *reinterpret_cast<uintptr_t **>(driver) = alsWrappedTable;
}

static IOReturn alsDispatchAction(OSObject *owner, void *p0, void *, void *, void *) {
    if (!owner || !p0 || !originalAlsDispatch) return kIOReturnSuccess;
    reinterpret_cast<void(*)(IOService *, OSObject *, IOOptionBits)>(originalAlsDispatch)(
        static_cast<IOService *>(owner), static_cast<OSObject *>(p0), 0);
    return kIOReturnSuccess;
}

static void dispatchAlsEvent(IORegistryEntry *driver, uint32_t lux, uint32_t mlux) {
    if (!driver || !originalAlsDispatch) return;
    OSObject *evt = makeAlsEvent(lux, mlux);
    if (!evt) return;
    IOWorkLoop *dl = static_cast<IOService *>(driver)->getWorkLoop();
    if (dl && !dl->inGate()) {
        dl->runAction(&alsDispatchAction, driver, evt);
    } else {
        reinterpret_cast<void(*)(IOService *, OSObject *, IOOptionBits)>(originalAlsDispatch)(
            static_cast<IOService *>(driver), evt, 0);
    }
    evt->release();
}
} // namespace sensor_edge

class NativeHidSensor : public IOHIDDevice {
    OSDeclareDefaultStructors(NativeHidSensor)
    IOWorkLoop *inputLoop = nullptr;
    IOTimerEventSource *timer = nullptr;
    IOService *alsProvider = nullptr;
    IORegistryEntry *alsDriver = nullptr;
    uint8_t sensorMode = 0; // 1=accel, 2=gyro, 3=orient, 4=als
    uint8_t lastOrientMask = 0;
    bool eventDriverFound = false;
    bool hidStarted = false;

    IOReturn submitReport(IOMemoryDescriptor *report) {
        return handleReport(report, 0, 0);
    }

    static IORegistryEntry *eventDriver(IORegistryEntry *parent, unsigned depth) {
        if (!depth) return nullptr;
        OSIterator *it = parent->getChildIterator(gIOServicePlane);
        if (!it) return nullptr;
        IORegistryEntry *found = nullptr;
        while (OSObject *child = it->getNextObject()) {
            IORegistryEntry *entry = OSDynamicCast(IORegistryEntry, child);
            if (!entry) continue;
            found = entry->metaCast("IOHIDEventDriver") ? entry : eventDriver(entry, depth - 1);
            if (found) break;
        }
        it->release();
        return found;
    }

    bool hasEventDriverCached() {
        if (!eventDriverFound) {
            IORegistryEntry *driver = eventDriver(this, 4);
            eventDriverFound = driver != nullptr;
            if (driver) {
                if (sensorMode == 1) native_sensor_hid_reports[0] = 1;
                else if (sensorMode == 2) native_gyro_hid_reports[0] = 1;
                else if (sensorMode == 3) {
                    native_orient_hid_reports[0] = 1;
                    sensor_edge::installOrientOnly(driver);
                } else if (sensorMode == 4) {
                    native_als_hid_reports[0] = 1;
                    alsDriver = driver;
                    sensor_edge::installAlsOnly(driver);
                }
            }
        }
        return eventDriverFound;
    }

    static void sensorNotify(void *ctx, int32_t ax, int32_t ay, int32_t az, uint32_t ocmd) {
        auto *self = static_cast<NativeHidSensor *>(ctx);
        if (self && self->inputLoop) {
            self->inputLoop->runAction(&NativeHidSensor::sensorAction, self,
                reinterpret_cast<void *>(intptr_t(ax)),
                reinterpret_cast<void *>(intptr_t(ay)),
                reinterpret_cast<void *>(intptr_t(az)),
                reinterpret_cast<void *>(uintptr_t(ocmd)));
        }
    }
    static IOReturn sensorAction(OSObject *owner, void *p0, void *p1, void *p2, void *p3) {
        auto *self = OSDynamicCast(NativeHidSensor, owner);
        if (!self || self->sensorMode != 1 || !self->hasEventDriverCached()) return kIOReturnSuccess;
        const int32_t ax = static_cast<int32_t>(intptr_t(p0));
        const int32_t ay = static_cast<int32_t>(intptr_t(p1));
        const int32_t az = static_cast<int32_t>(intptr_t(p2));
        const uint32_t ocmd = static_cast<uint32_t>(uintptr_t(p3));
        if (ax != 0x7fffffff) {
            const int16_t x = static_cast<int16_t>(ax < -16000 ? -16000 : (ax > 16000 ? 16000 : ax));
            const int16_t y = static_cast<int16_t>(ay < -16000 ? -16000 : (ay > 16000 ? 16000 : ay));
            const int16_t z = static_cast<int16_t>(az < -16000 ? -16000 : (az > 16000 ? 16000 : az));
            unsigned char r4[7] = {
                4,
                static_cast<unsigned char>(x & 0xff), static_cast<unsigned char>((x >> 8) & 0xff),
                static_cast<unsigned char>(y & 0xff), static_cast<unsigned char>((y >> 8) & 0xff),
                static_cast<unsigned char>(z & 0xff), static_cast<unsigned char>((z >> 8) & 0xff)
            };
            IOBufferMemoryDescriptor *buf = IOBufferMemoryDescriptor::withBytes(r4, sizeof(r4), kIODirectionNone);
            IOReturn rc = buf ? self->submitReport(buf) : kIOReturnNoMemory;
            OSSafeReleaseNULL(buf);
            native_sensor_hid_reports[1] = native_sensor_hid_reports[1] + 1;
            native_sensor_hid_reports[3] = static_cast<uint32_t>(rc);
        }
        const bool forceOrient = (ocmd & 0x100u) != 0u;
        const uint32_t oidx = ocmd & 0xffu;
        if (oidx <= 6u) {
            const uint8_t mask = static_cast<uint8_t>(1u << oidx);
            if (forceOrient && self->lastOrientMask == mask) {
                unsigned char clr[2] = {5, 0};
                IOBufferMemoryDescriptor *cb = IOBufferMemoryDescriptor::withBytes(clr, sizeof(clr), kIODirectionNone);
                if (cb) { (void)self->submitReport(cb); OSSafeReleaseNULL(cb); }
                self->lastOrientMask = 0;
            }
            if (forceOrient || mask != self->lastOrientMask) {
                unsigned char r5[2] = {5, mask};
                IOBufferMemoryDescriptor *ob = IOBufferMemoryDescriptor::withBytes(r5, sizeof(r5), kIODirectionNone);
                IOReturn rc = ob ? self->submitReport(ob) : kIOReturnNoMemory;
                OSSafeReleaseNULL(ob);
                self->lastOrientMask = mask;
                native_sensor_hid_reports[2] = native_sensor_hid_reports[2] + 1;
                native_sensor_hid_reports[3] = static_cast<uint32_t>(rc);
            }
        }
        return kIOReturnSuccess;
    }

    static void gyroNotify(void *ctx, int32_t gx, int32_t gy, int32_t gz) {
        auto *self = static_cast<NativeHidSensor *>(ctx);
        if (self && self->inputLoop) {
            self->inputLoop->runAction(&NativeHidSensor::gyroAction, self,
                reinterpret_cast<void *>(intptr_t(gx)),
                reinterpret_cast<void *>(intptr_t(gy)),
                reinterpret_cast<void *>(intptr_t(gz)));
        }
    }
    static IOReturn gyroAction(OSObject *owner, void *p0, void *p1, void *p2, void *) {
        auto *self = OSDynamicCast(NativeHidSensor, owner);
        if (!self || self->sensorMode != 2 || !self->hasEventDriverCached()) return kIOReturnSuccess;
        const int32_t gx = static_cast<int32_t>(intptr_t(p0));
        const int32_t gy = static_cast<int32_t>(intptr_t(p1));
        const int32_t gz = static_cast<int32_t>(intptr_t(p2));
        const int16_t x = static_cast<int16_t>(gx < -32000 ? -32000 : (gx > 32000 ? 32000 : gx));
        const int16_t y = static_cast<int16_t>(gy < -32000 ? -32000 : (gy > 32000 ? 32000 : gy));
        const int16_t z = static_cast<int16_t>(gz < -32000 ? -32000 : (gz > 32000 ? 32000 : gz));
        unsigned char r6[7] = {
            6,
            static_cast<unsigned char>(x & 0xff), static_cast<unsigned char>((x >> 8) & 0xff),
            static_cast<unsigned char>(y & 0xff), static_cast<unsigned char>((y >> 8) & 0xff),
            static_cast<unsigned char>(z & 0xff), static_cast<unsigned char>((z >> 8) & 0xff)
        };
        IOBufferMemoryDescriptor *buf = IOBufferMemoryDescriptor::withBytes(r6, sizeof(r6), kIODirectionNone);
        IOReturn rc = buf ? self->submitReport(buf) : kIOReturnNoMemory;
        OSSafeReleaseNULL(buf);
        native_gyro_hid_reports[1] = native_gyro_hid_reports[1] + 1;
        native_gyro_hid_reports[3] = static_cast<uint32_t>(rc);
        return kIOReturnSuccess;
    }

    static void orientNotify(void *ctx, uint32_t ocmd) {
        auto *self = static_cast<NativeHidSensor *>(ctx);
        if (self && self->inputLoop) {
            self->inputLoop->runAction(&NativeHidSensor::orientAction, self,
                reinterpret_cast<void *>(uintptr_t(ocmd)));
        }
    }
    static IOReturn orientAction(OSObject *owner, void *p0, void *, void *, void *) {
        auto *self = OSDynamicCast(NativeHidSensor, owner);
        if (!self || self->sensorMode != 3 || !self->hasEventDriverCached()) return kIOReturnSuccess;
        const uint32_t ocmd = static_cast<uint32_t>(uintptr_t(p0));
        const bool forceOrient = (ocmd & 0x100u) != 0u;
        const uint32_t oidx = ocmd & 0xffu;
        if (oidx <= 6u) {
            const uint8_t mask = static_cast<uint8_t>(1u << oidx);
            if (forceOrient && self->lastOrientMask == mask) {
                unsigned char clr[2] = {5, 0};
                IOBufferMemoryDescriptor *cb = IOBufferMemoryDescriptor::withBytes(clr, sizeof(clr), kIODirectionNone);
                if (cb) { (void)self->submitReport(cb); OSSafeReleaseNULL(cb); }
                self->lastOrientMask = 0;
            }
            if (forceOrient || mask != self->lastOrientMask) {
                unsigned char r5[2] = {5, mask};
                IOBufferMemoryDescriptor *ob = IOBufferMemoryDescriptor::withBytes(r5, sizeof(r5), kIODirectionNone);
                IOReturn rc = ob ? self->submitReport(ob) : kIOReturnNoMemory;
                OSSafeReleaseNULL(ob);
                self->lastOrientMask = mask;
                native_orient_hid_reports[1] = native_orient_hid_reports[1] + 1;
                native_orient_hid_reports[2] = oidx;
                native_orient_hid_reports[3] = static_cast<uint32_t>(rc);
            }
        }
        return kIOReturnSuccess;
    }

    static void alsNotify(void *ctx, int32_t alsMlux) {
        auto *self = static_cast<NativeHidSensor *>(ctx);
        if (self && self->inputLoop) {
            self->inputLoop->runAction(&NativeHidSensor::alsAction, self,
                reinterpret_cast<void *>(uintptr_t(static_cast<uint32_t>(alsMlux))));
        }
    }
    static IOReturn alsAction(OSObject *owner, void *p0, void *, void *, void *) {
        auto *self = OSDynamicCast(NativeHidSensor, owner);
        if (!self || self->sensorMode != 4) return kIOReturnSuccess;
        const int32_t raw = static_cast<int32_t>(static_cast<uint32_t>(uintptr_t(p0)));
        const bool hadValid = (__atomic_load_n(&sensor_edge::gLatestAlsValid, __ATOMIC_ACQUIRE) != 0u);
        if (raw < 0 || (!hadValid && raw == 0)) return kIOReturnSuccess;
        const uint32_t mlux = static_cast<uint32_t>(raw);
        uint32_t lux = (mlux == 0u) ? 0u : ((mlux + 500u) / 1000u);
        if (mlux > 0u && lux == 0u) lux = 1u;
        __atomic_store_n(&sensor_edge::gLatestAlsMlux, mlux, __ATOMIC_RELAXED);
        __atomic_store_n(&sensor_edge::gLatestAlsLux, lux, __ATOMIC_RELAXED);
        __atomic_store_n(&sensor_edge::gLatestAlsValid, 1u, __ATOMIC_RELEASE);
        if (!self->hidStarted && self->alsProvider) {
            if (self->IOHIDDevice::start(self->alsProvider)) {
                self->hidStarted = true;
            }
        }
        if (self->hidStarted && self->hasEventDriverCached() && self->alsDriver) {
            sensor_edge::dispatchAlsEvent(self->alsDriver, lux, mlux);
            native_als_hid_reports[1] = native_als_hid_reports[1] + 1;
            native_als_hid_reports[2] = mlux;
            native_als_hid_reports[3] = 0u;
        }
        return kIOReturnSuccess;
    }

    static void tick(OSObject *owner, IOTimerEventSource *source) {
        auto *self = OSDynamicCast(NativeHidSensor, owner);
        if (!self) return;
        const bool bound = self->hidStarted && self->hasEventDriverCached();
        if (self->sensorMode == 4 && bound && self->alsDriver &&
            __atomic_load_n(&sensor_edge::gLatestAlsValid, __ATOMIC_ACQUIRE) != 0u) {
            sensor_edge::dispatchAlsEvent(
                self->alsDriver,
                __atomic_load_n(&sensor_edge::gLatestAlsLux, __ATOMIC_RELAXED),
                __atomic_load_n(&sensor_edge::gLatestAlsMlux, __ATOMIC_RELAXED));
            native_als_hid_reports[1] = native_als_hid_reports[1] + 1;
        }
        source->setTimeoutMS(bound ? 1000 : 100);
    }

public:
    void setSensorMode(uint8_t m) { sensorMode = m; }
    OSString *newTransportString() const override { return OSString::withCString("SLPI"); }
    OSString *newProductString() const override {
        return OSString::withCString(
            sensorMode == 1 ? "enuma SLPI Accelerometer" :
            sensorMode == 2 ? "enuma SLPI Gyroscope" :
            sensorMode == 3 ? "enuma SLPI Orientation" :
                              "enuma SLPI Ambient Light");
    }
    IOReturn newReportDescriptor(IOMemoryDescriptor **out) const override {
        if (!out) return kIOReturnBadArgument;
        const void *src = kSensorDescriptor;
        size_t len = sizeof(kSensorDescriptor);
        if (sensorMode == 2) { src = kGyroDescriptor; len = sizeof(kGyroDescriptor); }
        else if (sensorMode == 3) { src = kOrientDescriptor; len = sizeof(kOrientDescriptor); }
        else if (sensorMode == 4) { src = kAlsDescriptor; len = sizeof(kAlsDescriptor); }
        IOBufferMemoryDescriptor *buf = IOBufferMemoryDescriptor::withBytes(src, len, kIODirectionNone);
        if (!buf) return kIOReturnNoMemory;
        *out = buf;
        return kIOReturnSuccess;
    }
    bool start(IOService *provider) override {
        if (sensorMode == 1) { setProperty("Built-In", true); setProperty("SlpiMotionSensor", true); }
        else if (sensorMode == 2) { setProperty("Built-In", true); setProperty("SlpiGyroSensor", true); }
        else if (sensorMode == 3) { setProperty("Built-In", true); setProperty("SlpiOrientSensor", true); }
        else if (sensorMode == 4) {
            setProperty("Built-In", true);
            setProperty("SlpiAlsSensor", true);
            if (provider) {
                provider->retain();
                alsProvider = provider;
            }
        }
        if (sensorMode != 4) {
            if (!IOHIDDevice::start(provider)) return false;
            hidStarted = true;
        }
        timer = IOTimerEventSource::timerEventSource(this, tick);
        inputLoop = (sensorMode == 4) ? IOWorkLoop::workLoop() : getWorkLoop();
        if (!timer || !inputLoop || inputLoop->addEventSource(timer) != kIOReturnSuccess) {
            OSSafeReleaseNULL(timer);
            if (hidStarted) {
                hidStarted = false;
                IOHIDDevice::stop(provider);
            }
            OSSafeReleaseNULL(alsProvider);
            return false;
        }
        if (sensorMode == 1 && &native_sensor_set_sink) native_sensor_set_sink(&NativeHidSensor::sensorNotify, this);
        else if (sensorMode == 2 && &native_gyro_set_sink) native_gyro_set_sink(&NativeHidSensor::gyroNotify, this);
        else if (sensorMode == 3 && &native_orient_set_sink) native_orient_set_sink(&NativeHidSensor::orientNotify, this);
        else if (sensorMode == 4 && &native_als_set_sink) native_als_set_sink(&NativeHidSensor::alsNotify, this);
        timer->setTimeoutMS(100);
        return true;
    }
    void stop(IOService *provider) override {
        if (sensorMode == 1 && &native_sensor_set_sink) native_sensor_set_sink(nullptr, nullptr);
        else if (sensorMode == 2 && &native_gyro_set_sink) native_gyro_set_sink(nullptr, nullptr);
        else if (sensorMode == 3 && &native_orient_set_sink) native_orient_set_sink(nullptr, nullptr);
        else if (sensorMode == 4 && &native_als_set_sink) native_als_set_sink(nullptr, nullptr);
        if (timer) { timer->cancelTimeout(); inputLoop->removeEventSource(timer); OSSafeReleaseNULL(timer); }
        if (hidStarted) {
            hidStarted = false;
            IOHIDDevice::stop(provider);
        }
        alsDriver = nullptr;
        OSSafeReleaseNULL(alsProvider);
    }
    IOWorkLoop *getWorkLoop() const override {
        return inputLoop ? inputLoop : IOService::getWorkLoop();
    }
    void free() override {
        OSSafeReleaseNULL(inputLoop);
        IOService::free();
    }
};

OSDefineMetaClassAndStructors(NativeHidSensor, IOHIDDevice)

extern "C" IOService *native_hid_sensor_allocate(void) {
    auto *d = new NativeHidSensor; if (d) d->setSensorMode(1); return d;
}
extern "C" IOService *native_hid_gyro_allocate(void) {
    auto *d = new NativeHidSensor; if (d) d->setSensorMode(2); return d;
}
extern "C" IOService *native_hid_orient_allocate(void) {
    auto *d = new NativeHidSensor; if (d) d->setSensorMode(3); return d;
}
extern "C" IOService *native_hid_als_allocate(void) {
    auto *d = new NativeHidSensor; if (d) d->setSensorMode(4); return d;
}
