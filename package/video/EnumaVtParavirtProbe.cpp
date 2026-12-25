// SPDX-License-Identifier: BSD-2-Clause-Patent
// Minimal AppleVideoToolboxParavirtualizationDriver probe stub for iPadOS 17.7.11 (21H461).
// Protocol design reference: pubglite55-UniXNU-nuwa/drivers/QcomIris/kernel/VtParavirt.cpp
// (BSD-2-Clause-Patent; zero hardware/firmware assets copied from nuwa).
// Strictly gated behind boot-arg enuma-venus=1 (default 0 / disabled).
// Purpose: publish AppleVideoToolboxParavirtualizationDriver on IOResources and observe
// whether 21H461 VideoToolbox opens it (vt_paravirt_opens > 0) during video playback.

#include <IOKit/IOLib.h>
#include <IOKit/IOService.h>
#include <IOKit/IOUserClient.h>
#include <libkern/c++/OSMetaClass.h>
#include <pexpert/pexpert.h>

extern "C" int proc_selfpid(void);

extern "C" {
volatile uint32_t enuma_vtpv_stage = 0u;
volatile uint32_t enuma_vtpv_opens = 0u;
volatile uint32_t enuma_vtpv_messages = 0u;
volatile uint32_t enuma_vtpv_last_pid = 0u;
volatile uint32_t enuma_vtpv_last_sel = 0u;
int enuma_vtpv_probe_publish(void);
}

class AppleVideoToolboxParavirtualizationUserClient : public IOUserClient {
    OSDeclareDefaultStructors(AppleVideoToolboxParavirtualizationUserClient)
public:
    bool start(IOService *provider) override {
        if (!IOUserClient::start(provider)) return false;
        __atomic_fetch_add(&enuma_vtpv_opens, 1u, __ATOMIC_RELAXED);
        enuma_vtpv_last_pid = static_cast<uint32_t>(proc_selfpid());
        IOLog("EnumaVtpvProbe: OPEN by pid=%u (opens=%u)\n",
              enuma_vtpv_last_pid, enuma_vtpv_opens);
        return true;
    }

    IOReturn externalMethod(uint32_t selector, IOExternalMethodArguments *args,
                            IOExternalMethodDispatch *, OSObject *, void *) override {
        __atomic_fetch_add(&enuma_vtpv_messages, 1u, __ATOMIC_RELAXED);
        enuma_vtpv_last_sel = selector;
        enuma_vtpv_last_pid = static_cast<uint32_t>(proc_selfpid());
        IOLog("EnumaVtpvProbe: METHOD sel=%u pid=%u (msgs=%u)\n",
              selector, enuma_vtpv_last_pid, enuma_vtpv_messages);
        if (args && args->scalarOutput && args->scalarOutputCount > 0) {
            for (uint32_t i = 0u; i < args->scalarOutputCount; ++i) {
                args->scalarOutput[i] = 0u;
            }
        }
        return kIOReturnUnsupported;
    }

    IOReturn clientClose(void) override {
        terminate();
        return kIOReturnSuccess;
    }
};

OSDefineMetaClassAndStructors(AppleVideoToolboxParavirtualizationUserClient, IOUserClient)

class AppleVideoToolboxParavirtualizationDriver : public IOService {
    OSDeclareDefaultStructors(AppleVideoToolboxParavirtualizationDriver)
public:
    bool start(IOService *provider) override {
        if (!IOService::start(provider)) return false;
        setProperty("IOUserClientClass", "AppleVideoToolboxParavirtualizationUserClient");
        setProperty("NativeSandboxGrantProcess",
                    "mediaserverd,VTDecoderXPCService,VTEncoderXPCService,MobileSafari,"
                    "com.apple.WebKit.WebContent,com.apple.WebKit.GPU,SpringBoard,backboardd,Photos,AVKit,bili-universal");
        registerService(kIOServiceSynchronous);
        IOLog("EnumaVtpvProbe: AppleVideoToolboxParavirtualizationDriver published\n");
        return true;
    }
};

OSDefineMetaClassAndStructors(AppleVideoToolboxParavirtualizationDriver, IOService)

extern "C" int enuma_vtpv_probe_publish(void)
{
    uint32_t enabled = 0u;
    if (!PE_parse_boot_argn("enuma-venus", &enabled, sizeof(enabled)) || enabled == 0u) {
        return 0;
    }
    if (enuma_vtpv_stage == 2u) {
        return 0;
    }
    enuma_vtpv_stage = 1u;
    IOService *resources = IOService::getResourceService();
    auto *drv = OSTypeAlloc(AppleVideoToolboxParavirtualizationDriver);
    if (!drv || !resources || !drv->init() || !drv->attach(resources)) {
        OSSafeReleaseNULL(drv);
        IOLog("EnumaVtpvProbe: failed to attach driver\n");
        return -1;
    }
    if (!drv->start(resources)) {
        drv->detach(resources);
        drv->release();
        IOLog("EnumaVtpvProbe: failed to start driver\n");
        return -2;
    }
    drv->release();
    enuma_vtpv_stage = 2u;
    return 0;
}
