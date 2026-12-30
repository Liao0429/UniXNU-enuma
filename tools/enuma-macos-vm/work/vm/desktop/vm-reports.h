// SPDX-License-Identifier: BSD-2-Clause-Patent
// Generate the four standard reports defined by PipaMacHidInput.cpp.
// The transport forwards reports on the existing IOHIDDevice work loop.
#pragma once
#include <stdint.h>

namespace vmhid {
struct Reports {
    uint8_t keys[9]={1};
    uint32_t x=0,y=0,maxX=32767,maxY=32767;
    uint8_t buttons=0;
    bool moved=false;
    static uint16_t coordinate(uint32_t value,uint32_t maximum) {
        if (!maximum) return 0;
        return (uint16_t)((uint64_t)(value>maximum?maximum:value)*32767/maximum);
    }
    template<class Output>
    void key(uint8_t usage,bool down,Output &out) {
        if (usage>=0xe0 && usage<=0xe7) {
            const uint8_t mask=(uint8_t)(1u<<(usage-0xe0));
            if (down) keys[1]|=mask;
            else keys[1]&=(uint8_t)~mask;
        } else if (usage && usage<=101) {
            unsigned empty=9,held=9;
            for (unsigned j=3;j<9;++j) {
                if (!keys[j] && empty==9) empty=j;
                if (keys[j]==usage) held=j;
            }
            if (down && held==9 && empty<9) keys[empty]=usage;
            else if (!down && held<9) keys[held]=0;
            else return;
        } else return;
        out(keys,sizeof(keys));
    }
    template<class Output>
    void handle(uint16_t type,uint16_t code,uint32_t value,Output &out) {
        if (type==3 && code<=1) {
            if (!code) x=value;else y=value;
            moved=true;
        } else if (type==1 && ((code>=0x110 && code<=0x112) || code==0x14a)) {
            uint8_t mask=(uint8_t)(1u<<(code==0x14a?0:code-0x110));
            if (value) buttons|=mask;
            else buttons&=(uint8_t)~mask;
            moved=true;
        } else if (type==1 && code<128 && value<2) {
            key(kUsages[code],value!=0,out);
        } else if (type==2 && (code==8 || code==6)) {
            int32_t steps=(int32_t)value;
            if (steps>50) steps=50;
            if (steps<-50) steps=-50;
            uint16_t wheel=(uint16_t)(steps*40);
            uint8_t report[5]={4,0,0,0,0};
            unsigned pos=code==8?1u:3u;
            report[pos]=(uint8_t)wheel;report[pos+1]=(uint8_t)(wheel>>8);
            out(report,sizeof(report));
        } else if (type==0 && code==0 && moved) {
            uint16_t px=coordinate(x,maxX),py=coordinate(y,maxY);
            uint8_t report[6]={3,buttons,(uint8_t)px,(uint8_t)(px>>8),(uint8_t)py,(uint8_t)(py>>8)};
            out(report,sizeof(report));
            moved=false;
        }
    }
};
}
