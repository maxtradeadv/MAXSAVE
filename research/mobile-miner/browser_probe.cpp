// Foreground research benchmark only. No networking, wallet or block submission.
#include "randomx.h"
#include <cstdint>
#include <cstring>
#include <emscripten/emscripten.h>
static randomx_cache* cache=nullptr;
static randomx_vm* vm=nullptr;
extern "C" {
EMSCRIPTEN_KEEPALIVE void probe_close() {
    if(vm) randomx_destroy_vm(vm);
    if(cache) randomx_release_cache(cache);
    vm=nullptr; cache=nullptr;
}
EMSCRIPTEN_KEEPALIVE int probe_init(const unsigned char* key) {
    probe_close();
    cache=randomx_alloc_cache(RANDOMX_FLAG_DEFAULT);
    if(!cache) return 0;
    randomx_init_cache(cache,key,32);
    vm=randomx_create_vm(RANDOMX_FLAG_V2,cache,nullptr);
    if(!vm) {probe_close();return 0;}
    return 1;
}
EMSCRIPTEN_KEEPALIVE int probe_hash(const unsigned char* header,unsigned char* out) {
    if(!vm) return 0;
    randomx_calculate_hash(vm,header,120,out);
    return 1;
}
}
