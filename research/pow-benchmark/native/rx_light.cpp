// Research-only light RandomX v2 verifier. No network or wallet access.
#include "randomx.h"
#include <array>
#include <iostream>
#include <memory>
#include <string>
#include <vector>
#include <stdexcept>

static std::vector<unsigned char> decode(const std::string& s, size_t bytes) {
    if (s.size() != bytes * 2) throw std::runtime_error("wrong input length");
    std::vector<unsigned char> out(bytes);
    auto digit = [](char c) -> unsigned {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        throw std::runtime_error("invalid hex");
    };
    for (size_t i=0; i<bytes; ++i) out[i] = (digit(s[2*i]) << 4) | digit(s[2*i+1]);
    return out;
}

int main(int argc, char** argv) {
    try {
        if (argc < 3 || argc > 66) throw std::runtime_error("expected key and 1-64 headers");
        auto key = decode(argv[1], 32);
        std::vector<std::vector<unsigned char>> headers;
        for (int i=2; i<argc; ++i) headers.push_back(decode(argv[i], 120));
        using Cache = std::unique_ptr<randomx_cache, decltype(&randomx_release_cache)>;
        using VM = std::unique_ptr<randomx_vm, decltype(&randomx_destroy_vm)>;
        Cache cache(randomx_alloc_cache(RANDOMX_FLAG_DEFAULT), randomx_release_cache);
        if (!cache) throw std::runtime_error("cache allocation failed");
        randomx_init_cache(cache.get(), key.data(), key.size());
        VM vm(randomx_create_vm(RANDOMX_FLAG_V2, cache.get(), nullptr), randomx_destroy_vm);
        if (!vm) throw std::runtime_error("VM allocation failed");
        for (const auto& header : headers) {
        std::array<unsigned char, RANDOMX_HASH_SIZE> hash{};
        randomx_calculate_hash(vm.get(), header.data(), header.size(), hash.data());
        const char* hex = "0123456789abcdef";
        for (auto c : hash) std::cout << hex[c >> 4] << hex[c & 15];
        std::cout << '\n';
        }
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
