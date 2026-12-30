// Local source-storage adapter. Each disk must satisfy modern VirtIO,
// read-only media, its own signed geometry and the VerifiedRoot block checks.
void enuma_virtio_init(void) __asm__("__GLOBAL__sub_I_NativeVirtioBlock.cpp");
extern volatile uint32_t native_virtio_verified_devices;
extern volatile uint32_t native_data_store_stage;
extern volatile uint64_t native_data_store_bytes;

static void probe_virtio_media(void) {
    OSDictionary *matching = IOService::nameMatching("virtio,mmio");
    OSIterator *devices = matching ? IOService::getMatchingServices(matching) : nullptr;
    OSSafeReleaseNULL(matching);
    if (!devices) {
        IOLog("EnumaVM: virtio,mmio provider list absent\n");
        return;
    }
    unsigned count=0,ro=0,started=0;
    while (IOService *provider=OSDynamicCast(IOService, devices->getNextObject())) {
        ++count;
        if (provider->getResources()!=kIOReturnSuccess) continue;
        IOMemoryMap *mapping=provider->mapDeviceMemoryWithIndex(0,kIOMapAnywhere|kIOMapInhibitCache);
        if (!mapping) continue;
        if (mapping->getLength()<0x108) {mapping->release();continue;}
        volatile uint32_t *regs=reinterpret_cast<volatile uint32_t *>(mapping->getVirtualAddress());
        bool block=regs[0]==0x74726976 && regs[1]==2 && regs[2]==2;
        if (block) {regs[0x14/4]=0;__asm__ volatile("dsb osh" ::: "memory");}
        bool is_ro=block && (regs[0x10/4]&(1u<<5));
        unsigned long long phys=mapping->getPhysicalAddress();
        mapping->release();
        if (!is_ro) continue;
        ++ro;
        OSObject *object=OSMetaClass::allocClassWithName("NativeVirtioBlock");
        IOService *service=OSDynamicCast(IOService,object);
        SInt32 score=0;
        bool bound=false;
        if (service && service->init() && service->attach(provider)) {
            if (service->probe(provider,&score)==service) bound=service->start(provider);
            if (!bound) service->detach(provider);
        }
        if (bound) ++started;
        OSSafeReleaseNULL(object);
        IOLog("EnumaVM: read-only virtio-blk mmio=%llx started=%u verified=%u\n",phys,bound?1u:0u,native_virtio_verified_devices);
    }
    devices->release();
    IOLog("EnumaVM: mmio=%u ro=%u started=%u verified=%u\n",count,ro,started,native_virtio_verified_devices);
}
