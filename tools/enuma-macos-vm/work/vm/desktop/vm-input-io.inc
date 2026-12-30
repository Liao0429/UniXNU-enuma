// SPDX-License-Identifier: BSD-2-Clause-Patent
// QEMU VirtIO inputs share the macOS HID device's existing work loop.
// Do not retain keyboard reports or log keycodes outside the HID state.
Device devices[2];
unsigned deviceCount;
IOTimerEventSource *timer;
PipaMacHidInput *owner;

void tick(OSObject *object, IOTimerEventSource *source) {
    if (source!=timer || object!=owner || !owner) return;
    for (unsigned i=0;i<deviceCount;i++) devices[i].poll(owner);
    source->setTimeoutMS(8);
}
static bool detachQueue(Device &dev) {
    if (dev.mapping) {
        dev.write32(0x70,0);
        for (unsigned i=0;dev.read32(0x70) && i<1000;i++) IODelay(10);
        if (dev.read32(0x70)) return false;
    }
    OSSafeReleaseNULL(dev.ring);
    OSSafeReleaseNULL(dev.events);
    OSSafeReleaseNULL(dev.mapping);
    dev=Device{};
    return true;
}
void stop(PipaMacHidInput *target,IOWorkLoop *loop) {
    if (!owner || owner!=target || !loop) return;
    if (timer) {
        timer->cancelTimeout();
        loop->removeEventSource(timer);
        OSSafeReleaseNULL(timer);
    }
    owner=nullptr;
    for (Device &dev:devices) {
        if (!detachQueue(dev)) {
            native_virtio_input_failures=native_virtio_input_failures+1;
            IOLog("EnumaVM: VirtIO input reset timeout, keeping queue allocated\n");
        }
    }
    native_virtio_input_devices=deviceCount=0;
}
void start(PipaMacHidInput *target,IOWorkLoop *loop) {
    if (owner || !target || !loop || devices[0].mapping || devices[1].mapping) return;
    OSDictionary *match=IOService::nameMatching("virtio,mmio");
    OSIterator *it=match?IOService::getMatchingServices(match):nullptr;
    OSSafeReleaseNULL(match);
    if (!it) return;
    owner=target;
    while (IOService *provider=OSDynamicCast(IOService,it->getNextObject())) {
        if (deviceCount>=2) break;
        if (!provider->getProperty("dma-coherent") || provider->getResources()!=kIOReturnSuccess) continue;
        IOMemoryMap *map=provider->mapDeviceMemoryWithIndex(0,kIOMapAnywhere|kIOMapInhibitCache);
        if (!map) continue;
        uintptr_t addr=map->getVirtualAddress();
        if (map->getLength()<0x200 || mmioRead32(addr)!=0x74726976 ||
            mmioRead32(addr+4)!=2 || mmioRead32(addr+8)!=kDeviceInput) {
            map->release();continue;
        }
        Device &dev=devices[deviceCount];
        dev.mapping=map;dev.registers=addr;
        if (dev.start()) {++deviceCount;continue;}
        native_virtio_input_failures=native_virtio_input_failures+1;
        if (!detachQueue(dev)) break;
    }
    it->release();
    timer=deviceCount?IOTimerEventSource::timerEventSource(owner,&tick):nullptr;
    if (!timer || loop->addEventSource(timer)!=kIOReturnSuccess) {
        OSSafeReleaseNULL(timer);
        stop(target,loop);
        native_virtio_input_failures=native_virtio_input_failures+1;
    } else {
        native_virtio_input_devices=deviceCount;
        timer->setTimeoutMS(8);
    }
    IOLog("EnumaVM: VirtIO input devices=%u failures=%u\n",deviceCount,native_virtio_input_failures);
}
} // namespace enuma_input
