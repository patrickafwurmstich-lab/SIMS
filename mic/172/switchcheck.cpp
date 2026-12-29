#include "engine.hpp"
#include <algorithm>
#include <array>
#include <cstring>
#include <vector>
#include <stdexcept>
#include <iostream>
void verify(){
    // Separate-state and switch-state comparison at each block in each group.
    // Independent, single-version executables are checked by run.sh as well.
    std::array<float,snapshot_size> x{},y{};
    std::size_t bytes=0,cross=0,meterbytes=0;
    std::array<std::uint64_t,meter_size> mx{},my{};
    std::vector<std::uint64_t> meter_saved(32*meter_size);
    std::vector<float> chunk_data(32*snapshot_size);
    std::array<double,32> chunk_sum{};
    for(unsigned rate:{48000u,96000u})for(int mode:{6,7,11}){
        auto a=make_v5(rate),b=make_candidate(rate);
        auto refa=make_v5(rate),refb=make_candidate(rate);
        std::array<std::unique_ptr<Engine>*,2> switched{&a,&b},alone{&refa,&refb};
        for(int chunk=0;chunk<8;chunk++){
            for(int step=0;step<2;step++){
                auto v=(chunk+step)%2;
                auto& p=**switched[v];auto& q=**alone[v];
                for(int i=0;i<32;i++){
                    p.block(mode);q.block(mode);
                    p.snapshot(x);q.snapshot(y);
                    if(std::memcmp(x.data(),y.data(),sizeof(x))||p.sum()!=q.sum())
                        throw std::runtime_error("switch state differs");
                    p.meters(mx);q.meters(my);
                    if(mx!=my)throw std::runtime_error("meter switch mismatch");
                    meterbytes+=sizeof(mx);
                    auto* sm=meter_saved.data()+i*meter_size;
                    if(step==0)std::copy(mx.begin(),mx.end(),sm);
                    else {
                        if(!std::equal(mx.begin(),mx.end(),sm))throw std::runtime_error("meter cross mismatch");
                        meterbytes+=sizeof(mx);
                    }
                    bytes+=sizeof(x);
                    auto* saved=chunk_data.data()+i*snapshot_size;
                    if(step==0){
                        std::copy(x.begin(),x.end(),saved);
                        chunk_sum[i]=p.sum();
                    }else{
                        if(std::memcmp(x.data(),saved,sizeof(x))||p.sum()!=chunk_sum[i])
                            throw std::runtime_error("cross-version per-block mismatch");
                        cross+=sizeof(x);
                    }
                }
            }
            a->snapshot(x);b->snapshot(y);
            if(std::memcmp(x.data(),y.data(),sizeof(x))||a->sum()!=b->sum())
                throw std::runtime_error("cross-version mismatch");
            bytes+=sizeof(x);
        }
    }
    std::cout<<"switch_state_bytes "<<bytes<<" OK\n"<<"cross_version_each_block_bytes "<<cross<<" OK\nmeter_bytes "<<meterbytes<<" OK\n";
}
int main(){verify();}
