#include <IOKit/IODeviceTreeSupport.h>
#include <machine/machine_routines.h>
#include <pexpert/pexpert.h>
extern "C" {extern unsigned long gPhysBase, gPhysSize;}

// The OS table is supplied separately by DarwinBoot. Match the exact signed
// header in the kernel, then let vr_open authenticate the complete snapshot.
static bool resolveVmPolicy(const uint8_t *&manifest,uint64_t &bytes) {
    const uint64_t header=VR_HEADER_BYTES+VR_SIGNATURE_BYTES;
    if (bytes>header) return true;
    if (!manifest || bytes!=header) return false;
    IORegistryEntry *map=IORegistryEntry::fromPath("/chosen/memory-map",gIODTPlane);
    if (!map) return false;
    OSData *property=OSDynamicCast(OSData,map->getProperty("RootPolicies"));
    uint64_t range[2]={};
    if (property && property->getLength()==sizeof(range)) memcpy(range,property->getBytesNoCopy(),sizeof(range));
    map->release();
    uint64_t pa=range[0], length=range[1];
    if ((pa&4095) || length<48+header || length>(128ull<<20) ||
        pa<gPhysBase || length>gPhysSize || pa-gPhysBase>gPhysSize-length) return false;
    const uint8_t *data=reinterpret_cast<const uint8_t *>(ml_static_ptovirt(pa));
    if (!data || memcmp(data,"VROOTB01",8)) return false;
    uint64_t fields[5]={};
    memcpy(fields,data+8,sizeof(fields));
    if (fields[0]!=1 || fields[1]!=1 || fields[2]!=length || fields[3]!=48 || fields[4]!=length-48 ||
        memcmp(data+48,manifest,header)) return false;
    manifest=data+48;
    bytes=length-48;
    return true;
}
