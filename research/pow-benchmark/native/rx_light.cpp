// Research-only light RandomX v2 verifier. No network or wallet access.
#include "randomx.h"
#include <array>
#include <iostream>
#include <memory>
#include <string>
#include <vector>
#include <stdexcept>
#include <thread>
#include <algorithm>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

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
        if (argc < 3 || argc > 70) throw std::runtime_error("expected key and 1-64 headers");
        int arg = 1;
        const bool fast = std::string(argv[arg]) == "--fast";
        if (fast) ++arg;
        const bool jit = arg < argc && std::string(argv[arg]) == "--secure-jit";
        if (jit) ++arg;
        unsigned workers = 1;
        if (arg < argc && std::string(argv[arg]) == "--threads") {
            ++arg;
            if (arg >= argc || std::string(argv[arg]).size() != 1 ||
                argv[arg][0] < '1' || argv[arg][0] > '4')
                throw std::runtime_error("threads must be 1-4");
            workers = argv[arg++][0] - '0';
        }
        const int first = arg + 1;
        if (first >= argc) throw std::runtime_error("missing key or header");
        const bool session = argc == first + 1 && std::string(argv[first]) == "--session";
        if (argc <= first || argc > first + 64) throw std::runtime_error("invalid batch size");
        auto key = decode(argv[first-1], 32);
        std::vector<std::vector<unsigned char>> headers;
        if (!session) for (int i=first; i<argc; ++i) headers.push_back(decode(argv[i], 120));
        using Cache = std::unique_ptr<randomx_cache, decltype(&randomx_release_cache)>;
        using VM = std::unique_ptr<randomx_vm, decltype(&randomx_destroy_vm)>;
        auto cache_flags = RANDOMX_FLAG_DEFAULT;
        auto flags = RANDOMX_FLAG_V2;
        if (jit) {
            auto available = randomx_get_flags();
            if (!(available & RANDOMX_FLAG_JIT)) throw std::runtime_error("JIT unavailable");
            cache_flags |= RANDOMX_FLAG_JIT;
            cache_flags |= static_cast<randomx_flags>(available & RANDOMX_FLAG_ARGON2);
            flags |= RANDOMX_FLAG_JIT;
            flags |= RANDOMX_FLAG_SECURE;
            if (available & RANDOMX_FLAG_HARD_AES) flags |= RANDOMX_FLAG_HARD_AES;
        }
        Cache cache(randomx_alloc_cache(cache_flags), randomx_release_cache);
        if (!cache) throw std::runtime_error("cache allocation failed");
        randomx_init_cache(cache.get(), key.data(), key.size());
        using Dataset = std::unique_ptr<randomx_dataset, decltype(&randomx_release_dataset)>;
        Dataset dataset(nullptr, randomx_release_dataset);
        if (fast) {
            dataset.reset(randomx_alloc_dataset(RANDOMX_FLAG_DEFAULT));
            if (!dataset) throw std::runtime_error("dataset allocation failed");
            randomx_init_dataset(dataset.get(), cache.get(), 0, randomx_dataset_item_count());
            flags |= RANDOMX_FLAG_FULL_MEM;
        }
        std::vector<VM> vms;
        const unsigned count = session ? workers : std::min(workers, static_cast<unsigned>(headers.size()));
        for (unsigned i=0; i<count; ++i) {
            VM vm(randomx_create_vm(flags, fast ? nullptr : cache.get(), dataset.get()), randomx_destroy_vm);
            if (!vm) throw std::runtime_error("VM allocation failed");
            vms.push_back(std::move(vm));
        }
        using Digest = std::array<unsigned char, RANDOMX_HASH_SIZE>;
        auto hash_one = [&](unsigned worker, const std::vector<unsigned char>& header, Digest& hash) {
            randomx_calculate_hash(vms[worker].get(), header.data(), header.size(), hash.data());
        };
        auto emit = [](const Digest& hash) {
            const char* hex = "0123456789abcdef";
            for (auto c : hash) std::cout << hex[c >> 4] << hex[c & 15];
            std::cout << std::endl;
        };
        auto process = [&](const std::vector<std::vector<unsigned char>>& batch) {
            std::vector<Digest> hashes(batch.size());
            const unsigned active = std::min(count, static_cast<unsigned>(batch.size()));
            std::vector<std::thread> threads;
            threads.reserve(active);
            auto run = [&](unsigned worker) {
                for (size_t i=worker; i<batch.size(); i+=active)
                    hash_one(worker, batch[i], hashes[i]);
            };
            try {
                for (unsigned i=1; i<active; ++i) threads.emplace_back(run, i);
                run(0);
            } catch (...) {
                for (auto& thread : threads) if (thread.joinable()) thread.join();
                throw;
            }
            for (auto& thread : threads) thread.join();
            for (const auto& hash : hashes) emit(hash);
        };
        if (session) {
#ifdef _WIN32
            if (_setmode(_fileno(stdin), _O_BINARY) == -1)
                throw std::runtime_error("binary stdin unavailable");
#endif
            std::cout << "READY" << std::endl;
            // A bounded request: one count byte (1..64), then fixed-size hex frames.
            for (;;) {
                const int n = std::cin.get();
                if (n == EOF && std::cin.eof()) break;
                if (n < 1 || n > 64) throw std::runtime_error("invalid session batch");
                std::vector<std::vector<unsigned char>> batch;
                for (int i=0; i<n; ++i) {
                    std::array<char,240> frame{};
                    if (!std::cin.read(frame.data(),frame.size()))
                        throw std::runtime_error("truncated session frame");
                    batch.push_back(decode(std::string(frame.data(),frame.size()),120));
                }
                process(batch);
            }
        } else {
            process(headers);
        }
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
