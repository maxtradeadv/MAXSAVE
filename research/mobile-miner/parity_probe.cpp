// Isolated diagnostic: exact RandomX V2 hashes, no network access.
#include "randomx.h"
#include <array>
#include <cstdio>
#include <cstdint>
int main() {
    std::array<unsigned char,32> key{}, digest{};
    std::array<unsigned char,120> header{};
    const unsigned char domain[]={'M','S','V','P','O','W','0','2'};
    for (unsigned i=0;i<8;++i) header[i]=domain[i];
    auto *cache=randomx_alloc_cache(RANDOMX_FLAG_DEFAULT);
    if (!cache) return 1;
    for (unsigned k=0;k<2;++k) {
        for (unsigned i=0;i<key.size();++i) key[i]=(i*17+k*53)&255;
        randomx_init_cache(cache,key.data(),key.size());
        auto *vm=randomx_create_vm(RANDOMX_FLAG_V2,cache,nullptr);
        if (!vm) {randomx_release_cache(cache);return 2;}
        for (unsigned n=0;n<4;++n) {
            for (unsigned i=8;i<header.size();++i) header[i]=(i*13+k*31+n*7)&255;
            randomx_calculate_hash(vm,header.data(),header.size(),digest.data());
            for (auto c:digest) std::printf("%02x",unsigned(c));
            std::puts("");
        }
        randomx_destroy_vm(vm);
    }
    randomx_release_cache(cache);
    return 0;
}
