#pragma once
#include <cstdint>
#include <stdexcept>
struct Trial {
    static constexpr int chunk_cycles=240;
    static constexpr int pairs=5;
    static constexpr int round_cycles=chunk_cycles*pairs*2;
    static constexpr int rounds=6;
    static constexpr int idle_cycles=600;
    int round,mode;
    explicit Trial(int r,int m):round(r),mode(m){
        if((r<0||r>=rounds)||(m!=0&&m!=6&&m!=7&&m!=11))throw std::runtime_error("trial");
    }
    int length() const {return mode==0?idle_cycles:round_cycles;}
    int variant(int i)const{
        if(i<0||i>=length())throw std::runtime_error("event index");
        if(mode==0)return -1;
        const int pair=i/(2*chunk_cycles);
        const int step=i/chunk_cycles%2;
        return (round+pair+step)%2;
    }
};
struct Cadence {
    unsigned rate,pending=0;
    unsigned blocks(){
        pending+=160*rate;
        const unsigned n=pending/(48000*128);
        pending%=48000*128;
        return n;
    }
};
