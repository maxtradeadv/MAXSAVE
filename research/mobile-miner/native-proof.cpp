// Generate bounded offline proof fixtures using unmodified desktop RandomX v2.
// Real network target and genesis; no publishing or network access.
#include "randomx.h"
#include <cstdio>
#include <cstdint>
#include <string>
#include <vector>
#include <iostream>
#include <stdexcept>
static std::vector<unsigned char> decode(const std::string&s){
 std::vector<unsigned char> v;for(size_t i=0;i<s.size();i+=2)v.push_back(std::stoul(s.substr(i,2),nullptr,16));return v;
}
int main(int argc,char**argv){
 if(argc!=2)return 1;
 auto key=decode(argv[1]);if(key.size()!=32)return 2;
 auto*cache=randomx_alloc_cache(RANDOMX_FLAG_DEFAULT);if(!cache)return 3;
 randomx_init_cache(cache,key.data(),32);
 auto*vm=randomx_create_vm(RANDOMX_FLAG_V2,cache,nullptr);if(!vm){randomx_release_cache(cache);return 4;}
 std::string line;
 while(std::cin>>line){
  auto raw=decode(line);if(raw.size()!=120)return 5;
  unsigned char d[32];randomx_calculate_hash(vm,raw.data(),raw.size(),d);
  for(auto c:d)std::printf("%02x",unsigned(c));std::puts("");std::fflush(stdout);
 }
 randomx_destroy_vm(vm);randomx_release_cache(cache);
}
