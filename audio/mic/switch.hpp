#if (defined(_M_X64) || defined(__SSE2__)) && !defined(MIC_SCALAR)
#include <emmintrin.h>
#define MIC_PAIR_SSE2
#endif
#include "noise.hpp"
#pragma once
#include "preamp.hpp"
#include "../mixer/smooth.hpp"
namespace audio::front {
// One instance per channel. Smooth the combined transfer, never cascade
// independent compensation ramps for a simultaneous gain and PAD change.

// Each lane keeps its own history. Both ramps always start together.
#ifdef MIC_PAIR_SSE2
class MicSmoothPair {
public:
    struct Pair {
        __m128d v;
        Pair():v(_mm_setzero_pd()){}
        Pair(double x,double y):v(_mm_set_pd(y,x)){}
        explicit Pair(__m128d a):v(a){}
        double operator[](int i)const{return i?_mm_cvtsd_f64(_mm_unpackhi_pd(v,v)):_mm_cvtsd_f64(v);}
        Pair operator*(double n)const{return Pair(_mm_mul_pd(v,_mm_set1_pd(n)));}
        Pair operator/(double n)const{return Pair(_mm_div_pd(v,_mm_set1_pd(n)));}
        Pair operator-(Pair b)const{return Pair(_mm_sub_pd(v,b.v));}
        void operator+=(Pair b){v=_mm_add_pd(v,b.v);}
    };
private:
    struct Box {
        std::array<Pair,97> ring{};
        unsigned p=0,n=1;
        Pair total{},fresh{};
        void init(unsigned size,Pair x) noexcept {
            n=size; p=0; total=x*double(n); fresh=Pair{};
            for(unsigned i=0;i<n;++i) ring[i]=x;
        }
        Pair tick(Pair x) noexcept {
            total+=x-ring[p];
            ring[p++]=x;
            // Recompute once per revolution, distributing work over the window.
            fresh+=x;
            if(p==n){ total=fresh; fresh=Pair{}; p=0; }
            return total/double(n);
        }
    };
    std::array<Box,3> boxes;
public:
    void reset(unsigned length,Pair x) {
        if(!length || length>288 || length%3) throw std::invalid_argument("length");
        for(unsigned k=0;k<3;k++) boxes[k].init(length/3+(k!=0),x);
    }
    Pair tick(Pair x) noexcept {
        for(auto& b:boxes)x=b.tick(x);
        return x;
    }
};

#else
class MicSmoothPair {
    Smooth net,pad;
public:
    using Pair=std::array<double,2>;
    void reset(unsigned n,Pair x){net.reset(n,x[0]);pad.reset(n,x[1]);}
    Pair tick(Pair x) noexcept {return {net.tick(x[0]),pad.tick(x[1])};}
};
#endif
class LivePreamp {
    std::array<double,76> table{};
    MicSmoothPair ramps;
    std::optional<MicNoise> noise;
    unsigned rate_hz;
    double target=1,attenuation=1;
    unsigned duration,left=0;
public:
    struct Event {unsigned offset; Setting setting;};
    struct Peaks {
        double input=0, padded=0, output=0;
        unsigned invalid=0;
        Report margins() const noexcept {
            auto level=[](double peak){return calibration::dbu_from_rms(peak/std::numbers::sqrt2);};
            return {std::min(connector-level(input),after_pad-level(padded)),
                    preamp-level(output),calibration::sine_fs_dbu-level(output)};
        }
    };
    LivePreamp(unsigned rate,Setting s):rate_hz(rate),duration(rate/1000*3){
        if((rate!=48000&&rate!=96000)||!Limits::make(s))throw std::invalid_argument("preamp");
        for(int i=-15;i<=60;i++)table[i+15]=std::pow(10.,i/20.);
        target=table[s.gain_db+15-(s.pad?20:0)];
        attenuation=s.pad?.1:1;
        ramps.reset(duration,MicSmoothPair::Pair{target,attenuation});
    }
    LivePreamp(unsigned rate,Setting s,MicConfig mic):LivePreamp(rate,s){
        noise.emplace(rate,mic);
    }
    unsigned rate()const noexcept{return rate_hz;}
    unsigned remaining()const noexcept{return left;}
    [[nodiscard]] std::optional<Peaks> render(std::span<const float> x,std::span<float> out,
                                              std::span<const Event> events={}) noexcept {
        if(x.empty()||out.size()!=x.size())return {};
        unsigned last=0;
        for(auto e:events){
            if(e.offset<last||e.offset>=x.size()||!Limits::make(e.setting))return {};
            last=e.offset;
        }
        Peaks p;
        if(noise && !left && events.empty()){
            auto f=noise->fixed(target,attenuation);
            for(std::size_t i=0;i<x.size();i++){
            auto u=noise->stable(x[i],target,attenuation,f);
            double v=u.input,padded=u.padded,y=u.output,demand=u.converter;
            double z=calibration::normalized(demand);
            if(!std::isfinite(z)||std::abs(z)>std::numeric_limits<float>::max()){
                ++p.invalid;out[i]=0;continue;
            }
            p.input=std::max(p.input,std::abs(v));
            p.padded=std::max(p.padded,std::abs(padded));
            p.output=std::max(p.output,std::abs(y));
            out[i]=float(z);
        }
        return p;
        }

        for(std::size_t i=0;i<x.size();i++){
            while(!events.empty()&&events.front().offset==i){
                auto s=events.front().setting;
                events=events.subspan(1);
                if(!events.empty()&&events.front().offset==i)continue;
                double g=table[s.gain_db+15-(s.pad?20:0)],a=s.pad?.1:1;
                if(g!=target||a!=attenuation){left=duration;target=g;attenuation=a;}
            }
            double g=target,a=attenuation;
            if(left){
                auto pair=ramps.tick(MicSmoothPair::Pair{target,attenuation}); g=pair[0];a=pair[1];
                if(!--left){
                    g=target;a=attenuation;
                    ramps.reset(duration,MicSmoothPair::Pair{g,a});
                }
            }
            double v=x[i],padded=v*a,y=v*g,demand=y;
            if(noise){
                auto u=noise->apply(v,g,a);
                v=u.input;padded=u.padded;y=u.output;demand=u.converter;
            }
            double z=calibration::normalized(demand);
            if(!std::isfinite(z)||std::abs(z)>std::numeric_limits<float>::max()){
                ++p.invalid;out[i]=0;continue;
            }
            p.input=std::max(p.input,std::abs(v));
            p.padded=std::max(p.padded,std::abs(padded));
            p.output=std::max(p.output,std::abs(y));
            out[i]=float(z);
        }
        return p;
    }
};
}
