#pragma once
#include <array>
#include <stdexcept>
namespace audio {
class Smooth {
    struct Box {
        std::array<double,321> ring{};
        unsigned p=0,n=1;
        double total=0,fresh=0;
        void init(unsigned size,double x) noexcept {
            n=size; p=0; total=x*n; fresh=0;
            for(unsigned i=0;i<n;++i) ring[i]=x;
        }
        double tick(double x) noexcept {
            total+=x-ring[p];
            ring[p++]=x;
            // Recompute once per revolution, distributing work over the window.
            fresh+=x;
            if(p==n){ total=fresh; fresh=0; p=0; }
            return total/n;
        }
    };
    std::array<Box,3> boxes;
public:
    void reset(unsigned length,double x) {
        if(!length || length>960 || length%3) throw std::invalid_argument("length");
        for(unsigned k=0;k<3;k++) boxes[k].init(length/3+(k!=0),x);
    }
    double tick(double x) noexcept {
        for(auto& b:boxes)x=b.tick(x);
        return x;
    }
};
}
