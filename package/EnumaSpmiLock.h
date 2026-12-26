/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Cross-driver SPMI Arbiter v5 serialization lock for enuma (SM8250-AC).
 * Prevents RDATA0 crosstalk / 0xFF / stale reads between EnumaButtonsDriver,
 * EnumaPowerControl, EnumaBattery, EnumaRtc, and EnumaUsbCdc init path.
 * Modeled on package/AppsSmmuLock.h.
 */
#ifndef ENUMA_SPMI_LOCK_H
#define ENUMA_SPMI_LOCK_H

#ifdef __cplusplus
extern "C" {
#endif

extern bool enuma_spmi_bus_lock(void) __attribute__((weak_import));
extern void enuma_spmi_bus_unlock(void) __attribute__((weak_import));

#ifdef __cplusplus
}

class EnumaSpmiLock {
    bool held;
public:
    EnumaSpmiLock()
        : held(&enuma_spmi_bus_lock && &enuma_spmi_bus_unlock && enuma_spmi_bus_lock()) {}
    ~EnumaSpmiLock() { unlock(); }
    void unlock() {
        if (held) {
            held = false;
            enuma_spmi_bus_unlock();
        }
    }
    bool is_held() const { return held; }
    EnumaSpmiLock(const EnumaSpmiLock &) = delete;
    EnumaSpmiLock &operator=(const EnumaSpmiLock &) = delete;
};
#endif

#endif // ENUMA_SPMI_LOCK_H
