#include <cassert>
#include <initializer_list>
#include <vector>
#include "mac-reports.h"
int main() {
    vmhid::Reports state;
    std::vector<std::vector<uint8_t>> sent;
    auto sink=[&](const uint8_t *buf,unsigned length){sent.emplace_back(buf,buf+length);};
    auto expect=[&](std::initializer_list<uint8_t> want){
        assert(sent.size()==1 && sent[0]==std::vector<uint8_t>(want));
        sent.clear();
    };
    state.handle(1,125,1,sink);expect({1,8,0,0,0,0,0,0,0});
    state.handle(1,57,1,sink);expect({1,8,0,44,0,0,0,0,0});
    state.handle(1,57,2,sink);assert(sent.empty());
    state.handle(1,57,0,sink);expect({1,8,0,0,0,0,0,0,0});
    state.handle(1,125,0,sink);expect({1,0,0,0,0,0,0,0,0});
    state.handle(3,0,30000,sink);state.handle(3,1,16384,sink);assert(sent.empty());
    state.handle(0,0,0,sink);expect({3,0,48,117,0,64});
    state.handle(1,0x110,1,sink);state.handle(0,0,0,sink);expect({3,1,48,117,0,64});
    state.handle(1,0x110,0,sink);state.handle(0,0,0,sink);expect({3,0,48,117,0,64});
    state.handle(2,8,(uint32_t)-1,sink);expect({4,216,255,0,0});
    state.handle(1,28,1,sink);expect({1,0,0,40,0,0,0,0,0});
    state.handle(1,28,0,sink);expect({1,0,0,0,0,0,0,0,0});
    state.handle(1,59,1,sink);expect({1,0,0,58,0,0,0,0,0});
    state.handle(1,59,0,sink);expect({1,0,0,0,0,0,0,0,0});
    assert(vmhid::Reports::coordinate(~0u,0)==0 && vmhid::Reports::coordinate(100001,100000)==32767);
    state.handle(1,65535,1,sink);assert(sent.empty());
}
