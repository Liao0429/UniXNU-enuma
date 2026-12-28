// SPDX-License-Identifier: BSD-2-Clause-Patent
// Standalone SLPI 4-sensor IOHIDDevice publisher for enuma (Accelerometer, Gyroscope,
// Orientation, Ambient Light) kept strictly separate from the v129 NativeHidInput touch driver.
#include "OriginalHidDeviceABI.h"
#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IOUserClient.h>
#include <IOKit/IOWorkLoop.h>
#include <IOKit/IOTimerEventSource.h>
#include <libkern/c++/OSArray.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSIterator.h>
#include <libkern/c++/OSString.h>
#include <mach/mach_time.h>
#include <pexpert/pexpert.h>
#include <string.h>

extern "C" void proc_selfname(char *buf, int size);
extern "C" volatile uint32_t enuma_bl_diag[8] __attribute__((weak_import));

extern "C" {
extern void native_sensor_set_sink(void (*)(void *, int32_t, int32_t, int32_t, uint32_t), void *) __attribute__((weak_import));
extern volatile uint32_t native_sensor_hid_reports[4];
extern void native_gyro_set_sink(void (*)(void *, int32_t, int32_t, int32_t), void *) __attribute__((weak_import));
extern volatile uint32_t native_gyro_hid_reports[4];
extern void native_orient_set_sink(void (*)(void *, uint32_t), void *) __attribute__((weak_import));
extern volatile uint32_t native_orient_hid_reports[4];
extern void native_als_set_sink(void (*)(void *, int32_t), void *) __attribute__((weak_import));
extern void native_prox_set_sink(void (*)(void *, uint32_t, uint32_t), void *) __attribute__((weak_import));
extern void native_prox_set_demand(uint32_t) __attribute__((weak_import));
extern "C" volatile uint32_t native_prox_hid_reports[4] = {0u, 0u, 0u, 0u}; /* [0]bound [1]dispatched [2]mode [3]near */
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

// Shared AppleSPULib ('ashd') orientation cache (even/odd seqlock).
// 21H461 CoreMotion (sub_193e98f60) and attachOrientTimestampChild BOTH expect
// mach_absolute_time() ticks (19.2 MHz) — do NOT convert to microseconds.
constexpr UInt32 kSpuUserClientType = 0x61736864u; /* 'ashd' */
constexpr const char *kSpuPluginType = "7ACF5332-1A35-4893-87CB-BA64E1887FAE";
constexpr const char *kSpuPluginPath = "AppleSPU.kext/PlugIns/AppleSPULib.plugin";

struct OrientCache {
    volatile uint32_t seq;
    uint8_t valid;
    uint8_t orient;
    uint64_t tsTicks;
};
static OrientCache gOrientCache = {};
static volatile uint32_t gSpuLogCount = 0;

static uint64_t nextOrientTsTicks(uint64_t hint) {
    uint64_t ts = hint ? hint : mach_absolute_time();
    uint64_t prev = __atomic_load_n(&gLastOrientTs, __ATOMIC_ACQUIRE);
    for (;;) {
        uint64_t next = (ts <= prev) ? (prev + 1u) : ts;
        if (__atomic_compare_exchange_n(&gLastOrientTs, &prev, next, false,
                                        __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
            return next;
        }
    }
}

static void writeOrientCache(uint8_t oidx, uint64_t tsTicks) {
    uint32_t s = __atomic_load_n(&gOrientCache.seq, __ATOMIC_RELAXED);
    __atomic_store_n(&gOrientCache.seq, s + 1u, __ATOMIC_RELEASE);
    gOrientCache.valid = 1u;
    gOrientCache.orient = oidx;
    gOrientCache.tsTicks = tsTicks;
    __atomic_store_n(&gOrientCache.seq, s + 2u, __ATOMIC_RELEASE);
}

static bool readOrientCache(uint8_t *outOrient, uint64_t *outTs) {
    for (int i = 0; i < 8; i++) {
        uint32_t s1 = __atomic_load_n(&gOrientCache.seq, __ATOMIC_ACQUIRE);
        if (s1 & 1u) continue;
        uint8_t v = gOrientCache.valid;
        uint8_t o = gOrientCache.orient;
        uint64_t ts = gOrientCache.tsTicks;
        uint32_t s2 = __atomic_load_n(&gOrientCache.seq, __ATOMIC_ACQUIRE);
        if (s1 == s2) {
            if (!v) return false;
            if (outOrient) *outOrient = o;
            if (outTs) *outTs = ts;
            return true;
        }
    }
    return false;
}

static void attachOrientTimestampChild(OSObject *event) {
    if (!event) return;
    OSArray *existing = *reinterpret_cast<OSArray **>(reinterpret_cast<uint8_t *>(event) + 24);
    if (existing) return;
    OSObject *child = OSMetaClass::allocClassWithName("IOHIDEvent");
    if (!child) return;
    uint64_t rawTs = *reinterpret_cast<const uint64_t *>(reinterpret_cast<const uint8_t *>(event) + 48);
    uint64_t ts = nextOrientTsTicks(rawTs);
    if (gOrientCache.valid) {
        writeOrientCache(gOrientCache.orient, ts);
    }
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
static const unsigned char kProxDescriptor[] = {
    0x06, 0x00, 0xFF, /* Usage Page (Vendor 0xFF00) */
    0x09, 0x08,       /* Usage (0x08 Proximity) */
    0xA1, 0x01,       /* Collection (Application) */
    0x85, 0x0B,       /*   Report ID (11 - unused, suppresses spurious stock report events) */
    0x09, 0x01,       /*   Usage (Vendor 1) */
    0x15, 0x00,       /*   Logical Min (0) */
    0x26, 0xFF, 0x00, /*   Logical Max (255) */
    0x75, 0x08,       /*   Report Size (8) */
    0x95, 0x01,       /*   Report Count (1) */
    0x81, 0x02,       /*   Input (Data, Var, Abs) */
    0xC0,             /* End Collection */
};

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
    AlsEventData *slot = &gAlsDataRing[__atomic_fetch_add(&gAlsDataRingIdx, 1u, __ATOMIC_RELAXED) & 15u];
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

/* Wave 4 (#32): IOHIDProximityEventData (21H461 IOHIDFamily size=24, type=14). */
enum { kProxSetProperties = 44, kProxEventType = 14 };
constexpr uint16_t kProxMaskNear = 0x0440u; /* Receiver (0x40) | ReceiverCrudeMonitoring (0x400) */
constexpr uint16_t kProxMaskFar  = 0x0000u;

struct ProxEventData {
    uint32_t size;
    uint32_t type;
    uint32_t options;
    uint8_t  depth;
    uint8_t  reserved[3];
    uint16_t detectionMask;
    uint16_t proximityType;
    uint32_t level;
};
static_assert(sizeof(ProxEventData) == 24, "IOHIDProximityEventData size");

static uintptr_t *proxWrappedTable = nullptr;
static uintptr_t originalProxDispatch = 0;
static uintptr_t originalProxCopyEvent = 0;
static uintptr_t originalProxSetProperties = 0;
static void (*gProxModeCallback)(void *, uint32_t) = nullptr;
static void *gProxModeCtx = nullptr;
static volatile uint32_t gLatestProxValid = 0u;
static volatile uint32_t gLatestProxNear = 0u;
static volatile uint32_t gLatestProxAdc = 0u;
static volatile uint32_t gProxActive = 0u;
static volatile int32_t gProxCurMode = -1;
static ProxEventData gProxDataRing[16];
static uint32_t gProxDataRingIdx = 0u;
static uint64_t gLastProxTs = 0u;
static uint32_t gProxModeLogCount = 0u;

static OSObject *makeProxEvent(uint16_t mask, uint32_t level) {
    OSObject *evt = OSMetaClass::allocClassWithName("IOHIDEvent");
    if (!evt) return nullptr;
    uint64_t ts = mach_absolute_time();
    if (ts <= gLastProxTs) ts = gLastProxTs + 1;
    gLastProxTs = ts;
    ProxEventData *slot = &gProxDataRing[__atomic_fetch_add(&gProxDataRingIdx, 1u, __ATOMIC_RELAXED) & 15u];
    memset(slot, 0, sizeof(*slot));
    slot->size = sizeof(ProxEventData);
    slot->type = kProxEventType;
    slot->detectionMask = mask;
    slot->proximityType = 0u; /* level */
    slot->level = level;
    uint8_t *raw = reinterpret_cast<uint8_t *>(evt);
    *reinterpret_cast<void **>(raw + 16) = slot;
    *reinterpret_cast<uint64_t *>(raw + 40) = 0xFFFFFFFFULL;
    *reinterpret_cast<uint64_t *>(raw + 48) = ts;
    *reinterpret_cast<uint64_t *>(raw + 64) = (1ULL << kProxEventType);
    *reinterpret_cast<uint32_t *>(raw + 72) = 0u;
    return evt;
}

static OSObject *proxCopyEvent(IOService *self, uint32_t type, OSObject *matching, IOOptionBits options) {
    if (type == kProxEventType &&
        __atomic_load_n(&gProxActive, __ATOMIC_ACQUIRE) != 0u &&
        __atomic_load_n(&gLatestProxValid, __ATOMIC_ACQUIRE) != 0u) {
        const uint16_t mask = __atomic_load_n(&gLatestProxNear, __ATOMIC_RELAXED) ? kProxMaskNear : kProxMaskFar;
        return makeProxEvent(mask, __atomic_load_n(&gLatestProxAdc, __ATOMIC_RELAXED));
    }
    if (!originalProxCopyEvent) return nullptr;
    return reinterpret_cast<OSObject *(*)(IOService *, uint32_t, OSObject *, IOOptionBits)>(
        originalProxCopyEvent)(self, type, matching, options);
}

static IOReturn proxSetProperties(IOService *self, OSObject *properties) {
    if (OSDictionary *dict = OSDynamicCast(OSDictionary, properties)) {
        if (OSNumber *num = OSDynamicCast(OSNumber, dict->getObject("DetectionMode"))) {
            const uint32_t mode = num->unsigned32BitValue();
            if (gProxModeLogCount < 16u) {
                ++gProxModeLogCount;
                printf("[enuma-prox] DetectionMode=%u\n", mode);
            }
            if (gProxModeCallback) gProxModeCallback(gProxModeCtx, mode);
        }
    }
    if (!originalProxSetProperties) return kIOReturnUnsupported;
    return reinterpret_cast<IOReturn(*)(IOService *, OSObject *)>(originalProxSetProperties)(self, properties);
}

static void installProxOnly(IORegistryEntry *driver, void (*modeCb)(void *, uint32_t), void *modeCtx) {
    if (!driver) return;
    const OSMetaClass *meta = driver->getMetaClass();
    const char *name = meta ? meta->getClassName() : nullptr;
    if (!name || strcmp(name, "IOHIDEventDriver") != 0) return;
    gProxModeCallback = modeCb;
    gProxModeCtx = modeCtx;
    uintptr_t *table = *reinterpret_cast<uintptr_t **>(driver);
    if (table == proxWrappedTable) return;
    if (!proxWrappedTable) {
        uintptr_t *copy = static_cast<uintptr_t *>(IOMalloc(kSlots * sizeof(uintptr_t)));
        if (!copy) return;
        memcpy(copy, table, kSlots * sizeof(uintptr_t));
        originalProxDispatch = copy[kDispatch];
        originalProxCopyEvent = copy[kAlsCopyEvent];
        originalProxSetProperties = copy[kProxSetProperties];
        copy[kAlsCopyEvent] = reinterpret_cast<uintptr_t>(&proxCopyEvent);
        copy[kProxSetProperties] = reinterpret_cast<uintptr_t>(&proxSetProperties);
        __asm__ volatile("dmb ish" ::: "memory");
        proxWrappedTable = copy;
    }
    *reinterpret_cast<uintptr_t **>(driver) = proxWrappedTable;
}

static IOReturn proxDispatchAction(OSObject *owner, void *p0, void *, void *, void *) {
    if (!owner || !p0 || !originalProxDispatch) return kIOReturnSuccess;
    reinterpret_cast<void(*)(IOService *, OSObject *, IOOptionBits)>(originalProxDispatch)(
        static_cast<IOService *>(owner), static_cast<OSObject *>(p0), 0);
    return kIOReturnSuccess;
}

static void dispatchProxEvent(IORegistryEntry *driver, uint16_t mask, uint32_t level) {
    if (!driver || !originalProxDispatch) return;
    OSObject *evt = makeProxEvent(mask, level);
    if (!evt) return;
    IOWorkLoop *dl = static_cast<IOService *>(driver)->getWorkLoop();
    if (dl && !dl->inGate()) {
        dl->runAction(&proxDispatchAction, driver, evt);
    } else {
        reinterpret_cast<void(*)(IOService *, OSObject *, IOOptionBits)>(originalProxDispatch)(
            static_cast<IOService *>(driver), evt, 0);
    }
    evt->release();
}
} // namespace sensor_edge

class EnumaSensorSpuClient : public IOUserClient {
    OSDeclareDefaultStructors(EnumaSensorSpuClient)
public:
    IOReturn clientClose() override {
        if (!isInactive()) terminate();
        return kIOReturnSuccess;
    }
    IOReturn externalMethod(uint32_t selector,
                            IOExternalMethodArguments *arguments,
                            IOExternalMethodDispatch *dispatch = nullptr,
                            OSObject *target = nullptr,
                            void *reference = nullptr) override;
};

class NativeHidSensor : public IOHIDDevice {
    OSDeclareDefaultStructors(NativeHidSensor)
    IOWorkLoop *inputLoop = nullptr;
    IOTimerEventSource *timer = nullptr;
    IOService *alsProvider = nullptr;
    IORegistryEntry *alsDriver = nullptr;
    uint8_t sensorMode = 0; // 1=accel, 2=gyro, 3=orient, 4=als
    uint8_t lastOrientMask = 0;
    int8_t lastOrient = -1;
    bool hasOrient = false;
    bool orientDelivered = false;
    bool initialAlsPushed = false;
    uint32_t lastPushedAlsLux = 0;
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
                } else if (sensorMode == 5) {
                    native_prox_hid_reports[0] = 1;
                    alsDriver = driver;
                    driver->setProperty("Built-In", true);
                    driver->setProperty("Placement", 1ULL, 32);
                    driver->setProperty("NeedsHostState", false);
                    driver->setProperty("PrimaryUsagePage", 0xFF00ULL, 32);
                    driver->setProperty("PrimaryUsage", 0x0008ULL, 32);
                    if (IORegistryEntry *parent = driver->getParentEntry(gIOServicePlane)) {
                        parent->setProperty("Built-In", true);
                        parent->setProperty("Placement", 1ULL, 32);
                        parent->setProperty("NeedsHostState", false);
                        parent->setProperty("PrimaryUsagePage", 0xFF00ULL, 32);
                        parent->setProperty("PrimaryUsage", 0x0008ULL, 32);
                    }
                    sensor_edge::installProxOnly(driver, &NativeHidSensor::proxModeChanged, this);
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

    void sendOrientation(bool forceClear) {
        if (sensorMode != 3 || !hasOrient || lastOrient < 0 || lastOrient > 6) return;
        if (!hasEventDriverCached()) return; // keep orientDelivered == false until driver binds
        const uint8_t oidx = static_cast<uint8_t>(lastOrient);
        const uint8_t mask = static_cast<uint8_t>(1u << oidx);
        if (forceClear || lastOrientMask == mask) {
            unsigned char clr[2] = {5, 0};
            IOBufferMemoryDescriptor *cb = IOBufferMemoryDescriptor::withBytes(clr, sizeof(clr), kIODirectionNone);
            if (cb) {
                (void)submitReport(cb);
                OSSafeReleaseNULL(cb);
            }
            lastOrientMask = 0;
        }
        unsigned char r5[2] = {5, mask};
        IOBufferMemoryDescriptor *ob = IOBufferMemoryDescriptor::withBytes(r5, sizeof(r5), kIODirectionNone);
        IOReturn rc = ob ? submitReport(ob) : kIOReturnNoMemory;
        OSSafeReleaseNULL(ob);
        if (rc == kIOReturnSuccess) {
            lastOrientMask = mask;
            orientDelivered = true;
            native_orient_hid_reports[1] = native_orient_hid_reports[1] + 1;
            native_orient_hid_reports[2] = oidx;
        }
        native_orient_hid_reports[3] = static_cast<uint32_t>(rc);
    }

    static IOReturn orientReplayAction(OSObject *owner, void *, void *, void *, void *) {
        auto *self = OSDynamicCast(NativeHidSensor, owner);
        if (self && self->sensorMode == 3 && self->hasOrient) {
            self->sendOrientation(true);
        }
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
        if (!self || self->sensorMode != 3) return kIOReturnSuccess;
        const uint32_t ocmd = static_cast<uint32_t>(uintptr_t(p0));
        const bool forceOrient = (ocmd & 0x100u) != 0u;
        const uint32_t oidx = ocmd & 0xffu;
        if (oidx <= 6u) {
            const bool changed = (!self->hasOrient || self->lastOrient != static_cast<int8_t>(oidx));
            self->lastOrient = static_cast<int8_t>(oidx);
            self->hasOrient = true;
            if (changed || forceOrient) self->orientDelivered = false;
            sensor_edge::writeOrientCache(static_cast<uint8_t>(oidx), sensor_edge::nextOrientTsTicks(0));
            if (changed || forceOrient || !self->orientDelivered) {
                self->sendOrientation(forceOrient);
            }
        }
        return kIOReturnSuccess;
    }

    static void proxNotify(void *ctx, uint32_t near, uint32_t adc) {
        auto *self = static_cast<NativeHidSensor *>(ctx);
        if (self && self->inputLoop) {
            self->inputLoop->runAction(&NativeHidSensor::proxAction, self,
                reinterpret_cast<void *>(uintptr_t(near)),
                reinterpret_cast<void *>(uintptr_t(adc)));
        }
    }
    static IOReturn proxAction(OSObject *owner, void *p0, void *p1, void *, void *) {
        auto *self = OSDynamicCast(NativeHidSensor, owner);
        if (!self || self->sensorMode != 5) return kIOReturnSuccess;
        const uint32_t near = static_cast<uint32_t>(uintptr_t(p0)) ? 1u : 0u;
        const uint32_t adc = static_cast<uint32_t>(uintptr_t(p1));
        __atomic_store_n(&sensor_edge::gLatestProxNear, near, __ATOMIC_RELAXED);
        __atomic_store_n(&sensor_edge::gLatestProxAdc, adc, __ATOMIC_RELAXED);
        __atomic_store_n(&sensor_edge::gLatestProxValid, 1u, __ATOMIC_RELEASE);
        native_prox_hid_reports[3] = near;
        /* Never gate on !dispOff: FAR must wake screen after call-ear NEAR blanking. */
        if (__atomic_load_n(&sensor_edge::gProxActive, __ATOMIC_ACQUIRE) != 0u &&
            self->hasEventDriverCached() && self->alsDriver) {
            sensor_edge::dispatchProxEvent(
                self->alsDriver,
                near ? sensor_edge::kProxMaskNear : sensor_edge::kProxMaskFar,
                adc);
            native_prox_hid_reports[1] = native_prox_hid_reports[1] + 1;
        }
        return kIOReturnSuccess;
    }
    static void proxModeChanged(void *ctx, uint32_t mode) {
        auto *self = static_cast<NativeHidSensor *>(ctx);
        if (self && self->inputLoop) {
            self->inputLoop->runAction(&NativeHidSensor::proxModeAction, self,
                reinterpret_cast<void *>(uintptr_t(mode)));
        }
    }
    static IOReturn proxModeAction(OSObject *owner, void *p0, void *, void *, void *) {
        auto *self = OSDynamicCast(NativeHidSensor, owner);
        if (!self || self->sensorMode != 5) return kIOReturnSuccess;
        const uint32_t mode = static_cast<uint32_t>(uintptr_t(p0));
        const int32_t prev = __atomic_load_n(&sensor_edge::gProxCurMode, __ATOMIC_ACQUIRE);
        __atomic_store_n(&sensor_edge::gProxCurMode, static_cast<int32_t>(mode), __ATOMIC_RELEASE);
        native_prox_hid_reports[2] = mode;
        if (mode == 0u) {
            __atomic_store_n(&sensor_edge::gProxActive, 0u, __ATOMIC_RELEASE);
            __atomic_store_n(&sensor_edge::gLatestProxValid, 0u, __ATOMIC_RELEASE);
            if (&native_prox_set_demand) native_prox_set_demand(0u);
        } else if (prev <= 0) {
            __atomic_store_n(&sensor_edge::gProxActive, 1u, __ATOMIC_RELEASE);
            __atomic_store_n(&sensor_edge::gLatestProxValid, 0u, __ATOMIC_RELEASE);
            if (&native_prox_set_demand) native_prox_set_demand(1u);
        } else {
            /* Mode switch while active: keep SLPI stream running & re-emit snapshot. */
            if (__atomic_load_n(&sensor_edge::gLatestProxValid, __ATOMIC_ACQUIRE) != 0u &&
                self->hasEventDriverCached() && self->alsDriver) {
                const uint32_t near = __atomic_load_n(&sensor_edge::gLatestProxNear, __ATOMIC_RELAXED);
                const uint32_t adc = __atomic_load_n(&sensor_edge::gLatestProxAdc, __ATOMIC_RELAXED);
                sensor_edge::dispatchProxEvent(
                    self->alsDriver,
                    near ? sensor_edge::kProxMaskNear : sensor_edge::kProxMaskFar,
                    adc);
                native_prox_hid_reports[1] = native_prox_hid_reports[1] + 1;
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
            const bool dispOff = (&enuma_bl_diag != nullptr) &&
                (__atomic_load_n(&enuma_bl_diag[3], __ATOMIC_RELAXED) == 0u) &&
                (__atomic_load_n(&enuma_bl_diag[5], __ATOMIC_RELAXED) == 0u);
            if (!dispOff) {
                const uint32_t prev = self->lastPushedAlsLux;
                const uint32_t diff = (lux > prev) ? (lux - prev) : (prev - lux);
                const uint32_t thresh = (prev / 10u > 2u) ? (prev / 10u) : 2u;
                const bool zeroCross = ((prev == 0u) != (lux == 0u));
                if (!self->initialAlsPushed || zeroCross || diff >= thresh) {
                    sensor_edge::dispatchAlsEvent(self->alsDriver, lux, mlux);
                    self->initialAlsPushed = true;
                    self->lastPushedAlsLux = lux;
                    native_als_hid_reports[1] = native_als_hid_reports[1] + 1;
                    native_als_hid_reports[2] = mlux;
                    native_als_hid_reports[3] = 0u;
                }
            }
        }
        return kIOReturnSuccess;
    }

    static void tick(OSObject *owner, IOTimerEventSource *source) {
        auto *self = OSDynamicCast(NativeHidSensor, owner);
        if (!self) return;
        const bool bound = self->hidStarted && self->hasEventDriverCached();
        if (self->sensorMode == 3) {
            if (bound && self->hasOrient && !self->orientDelivered) {
                self->sendOrientation(false);
            }
            if (!bound) source->setTimeoutMS(100);
            return;
        }
        if (self->sensorMode == 1 || self->sensorMode == 2) {
            if (!bound) source->setTimeoutMS(100);
            return;
        }
        if (self->sensorMode == 4) {
            if (bound && self->alsDriver) {
                if (!self->initialAlsPushed &&
                    __atomic_load_n(&sensor_edge::gLatestAlsValid, __ATOMIC_ACQUIRE) != 0u) {
                    const uint32_t lux = __atomic_load_n(&sensor_edge::gLatestAlsLux, __ATOMIC_RELAXED);
                    const uint32_t mlux = __atomic_load_n(&sensor_edge::gLatestAlsMlux, __ATOMIC_RELAXED);
                    sensor_edge::dispatchAlsEvent(self->alsDriver, lux, mlux);
                    self->initialAlsPushed = true;
                    self->lastPushedAlsLux = lux;
                    native_als_hid_reports[1] = native_als_hid_reports[1] + 1;
                }
                return; // 0 Hz once bound; future updates are threshold-driven by alsAction
            }
            source->setTimeoutMS(100);
            return;
        }
        if (self->sensorMode == 5) {
            if (!bound) source->setTimeoutMS(100);
            return; // 0 Hz idle once bound; DetectionMode drives SLPI stream on demand
        }
        source->setTimeoutMS(bound ? 1000 : 100);
    }

public:
    void setSensorMode(uint8_t m) { sensorMode = m; }
    void replayOrientationNow() {
        if (sensorMode != 3 || !inputLoop) return;
        if (inputLoop->inGate()) {
            if (hasOrient) sendOrientation(true);
        } else {
            inputLoop->runAction(&NativeHidSensor::orientReplayAction, this);
        }
    }
    IOReturn newUserClient(task_t owner, void *security, UInt32 type,
                           OSDictionary *properties, IOUserClient **handler) override {
        if (sensorMode != 3 || type != sensor_edge::kSpuUserClientType || !handler) {
            return IOHIDDevice::newUserClient(owner, security, type, properties, handler);
        }
        auto *client = new EnumaSensorSpuClient;
        if (!client) return kIOReturnNoMemory;
        if (!client->initWithTask(owner, security, type, properties) || !client->attach(this)) {
            client->release();
            return kIOReturnError;
        }
        if (!client->start(this)) {
            client->detach(this);
            client->release();
            return kIOReturnError;
        }
        uint32_t cnt = __atomic_fetch_add(&sensor_edge::gSpuLogCount, 1u, __ATOMIC_RELAXED);
        if (cnt < 24u) {
            char name[32] = {};
            proc_selfname(name, sizeof(name));
            printf("[enuma-spu] open ('ashd') proc=%s\n", name);
        }
        *handler = client;
        return kIOReturnSuccess;
    }
    OSString *newTransportString() const override { return OSString::withCString("SLPI"); }
    OSString *newProductString() const override {
        return OSString::withCString(
            sensorMode == 1 ? "enuma SLPI Accelerometer" :
            sensorMode == 2 ? "enuma SLPI Gyroscope" :
            sensorMode == 3 ? "enuma SLPI Orientation" :
            sensorMode == 5 ? "enuma SLPI Proximity" :
                              "enuma SLPI Ambient Light");
    }
    IOReturn newReportDescriptor(IOMemoryDescriptor **out) const override {
        if (!out) return kIOReturnBadArgument;
        const void *src = kSensorDescriptor;
        size_t len = sizeof(kSensorDescriptor);
        if (sensorMode == 2) { src = kGyroDescriptor; len = sizeof(kGyroDescriptor); }
        else if (sensorMode == 3) { src = kOrientDescriptor; len = sizeof(kOrientDescriptor); }
        else if (sensorMode == 4) { src = kAlsDescriptor; len = sizeof(kAlsDescriptor); }
        else if (sensorMode == 5) { src = sensor_edge::kProxDescriptor; len = sizeof(sensor_edge::kProxDescriptor); }
        IOBufferMemoryDescriptor *buf = IOBufferMemoryDescriptor::withBytes(src, len, kIODirectionNone);
        if (!buf) return kIOReturnNoMemory;
        *out = buf;
        return kIOReturnSuccess;
    }
    bool start(IOService *provider) override {
        if (sensorMode == 1) { setProperty("Built-In", true); setProperty("SlpiMotionSensor", true); }
        else if (sensorMode == 2) { setProperty("Built-In", true); setProperty("SlpiGyroSensor", true); }
        else if (sensorMode == 3) {
            setProperty("Built-In", true);
            setProperty("SlpiOrientSensor", true);
            OSDictionary *types = OSDictionary::withCapacity(1);
            OSString *path = OSString::withCString(sensor_edge::kSpuPluginPath);
            if (types && path && types->setObject(sensor_edge::kSpuPluginType, path)) {
                setProperty("IOCFPlugInTypes", types);
            }
            OSSafeReleaseNULL(types);
            OSSafeReleaseNULL(path);
            setProperty("NativeSandboxGrantProcess", "*");
        }
        else if (sensorMode == 4) {
            setProperty("Built-In", true);
            setProperty("SlpiAlsSensor", true);
            if (provider) {
                provider->retain();
                alsProvider = provider;
            }
        }
        else if (sensorMode == 5) {
            setProperty("Built-In", true);
            setProperty("Placement", 1ULL, 32);
            setProperty("NeedsHostState", false);
            setProperty("PrimaryUsagePage", 0xFF00ULL, 32);
            setProperty("PrimaryUsage", 0x0008ULL, 32);
            setProperty("SlpiProxSensor", true);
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
        else if (sensorMode == 5 && &native_prox_set_sink) native_prox_set_sink(&NativeHidSensor::proxNotify, this);
        timer->setTimeoutMS(100);
        return true;
    }
    void stop(IOService *provider) override {
        if (sensorMode == 1 && &native_sensor_set_sink) native_sensor_set_sink(nullptr, nullptr);
        else if (sensorMode == 2 && &native_gyro_set_sink) native_gyro_set_sink(nullptr, nullptr);
        else if (sensorMode == 3 && &native_orient_set_sink) native_orient_set_sink(nullptr, nullptr);
        else if (sensorMode == 4 && &native_als_set_sink) native_als_set_sink(nullptr, nullptr);
        else if (sensorMode == 5) {
            if (&native_prox_set_sink) native_prox_set_sink(nullptr, nullptr);
            if (&native_prox_set_demand) native_prox_set_demand(0u);
        }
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
OSDefineMetaClassAndStructors(EnumaSensorSpuClient, IOUserClient)

IOReturn EnumaSensorSpuClient::externalMethod(uint32_t selector,
                                              IOExternalMethodArguments *arguments,
                                              IOExternalMethodDispatch *,
                                              OSObject *,
                                              void *) {
    if (!arguments) return kIOReturnBadArgument;
    if (isInactive()) return kIOReturnNotAttached;
    const uint32_t inSize = arguments->structureInputSize;
    const uint32_t outRoom = arguments->structureOutput ? arguments->structureOutputSize : 0u;
    if (arguments->structureOutput && outRoom) {
        bzero(arguments->structureOutput, outRoom);
    }
    arguments->scalarOutputCount = 0;
    arguments->structureOutputSize = 0;

    if (selector == 4u || selector == 5u) {
        uint32_t cnt = __atomic_fetch_add(&sensor_edge::gSpuLogCount, 1u, __ATOMIC_RELAXED);
        if (cnt < 24u) {
            printf("[enuma-spu] sel=%u %s\n", selector, selector == 4u ? "open" : "close");
        }
        return kIOReturnSuccess;
    }

    if (selector == 6u) {
        uint32_t cnt = __atomic_fetch_add(&sensor_edge::gSpuLogCount, 1u, __ATOMIC_RELAXED);
        if (inSize == 1u && outRoom >= 10u && arguments->structureInput && arguments->structureOutput) {
            uint8_t orient = 0;
            uint64_t tsTicks = 0;
            const uint8_t cmd = static_cast<const uint8_t *>(arguments->structureInput)[0];
            if (sensor_edge::readOrientCache(&orient, &tsTicks)) {
                uint8_t *out = static_cast<uint8_t *>(arguments->structureOutput);
                out[0] = cmd;
                out[1] = orient;
                memcpy(out + 2, &tsTicks, sizeof(tsTicks));
                arguments->structureOutputSize = 10u;
                if (cnt < 24u) {
                    printf("[enuma-spu] sel=6 getLastOrient cmd=0x%02x orient=%u ts=%llu\n",
                           cmd, orient, static_cast<unsigned long long>(tsTicks));
                }
            } else if (cnt < 24u) {
                printf("[enuma-spu] sel=6 getLastOrient cmd=0x%02x empty\n", cmd);
            }
        } else if (cnt < 24u) {
            printf("[enuma-spu] sel=6 cfg in=%u outRoom=%u\n", inSize, outRoom);
        }
        if (NativeHidSensor *dev = OSDynamicCast(NativeHidSensor, getProvider())) {
            dev->replayOrientationNow();
        }
        return kIOReturnSuccess;
    }

    return kIOReturnUnsupported;
}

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
extern "C" IOService *native_hid_prox_allocate(void) {
    auto *d = new NativeHidSensor; if (d) d->setSensorMode(5); return d;
}
