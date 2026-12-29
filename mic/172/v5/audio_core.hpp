#pragma once
#include "smooth.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <limits>
#include <numbers>
#include <span>
#include <stdexcept>
#include <vector>

namespace audio {
using Tick = std::uint64_t;
constexpr unsigned max_channels = 128;
inline double linear(double db) noexcept { return std::pow(10.,db/20.); }
inline double decibels(double magnitude) noexcept {
    return 20.*std::log10(std::abs(magnitude));
}
inline float clean(float x) noexcept {
    return std::isnormal(x) ? x : 0.f;
}
inline std::int32_t pcm24(float x) noexcept {
    return static_cast<std::int32_t>(std::clamp(
        std::round(double(clean(x))*8388608.),-8388608.,8388607.));
}
struct Config {
    unsigned rate=48000, channels=2, block=128;
    bool valid() const noexcept {
        return (rate==48000 || rate==96000) && channels && channels<=max_channels
            && (block==64 || block==128 || block==256 || block==512);
    }
};
struct Strip {
    float gain=1; // signed linear coefficient, negative for polarity inversion
    bool mute=false;
};
struct Deadline {
    Tick calls=0, missed=0;
    void observe(double elapsed_seconds, Config cfg) noexcept {
        ++calls;
        if (!(elapsed_seconds>=0 && elapsed_seconds<=double(cfg.block)/cfg.rate))
            ++missed;
    }
};
class Tone {
    double phase=0, step;
public:
    Tone(double hz, unsigned rate) : step(0) {
        if (!rate || !(hz>=0 && hz<rate*.5)) throw std::invalid_argument("tone");
        step=hz/rate;
    }
    void fill(std::span<float> dst, float peak) noexcept {
        for (float& v: dst) {
            v=clean(float(peak*std::sin(2*std::numbers::pi*phase)));
            phase+=step;
            if (phase>=1.) phase-=1.;
        }
    }
};
// Single owner. Write input planes and parameters between calls only.
struct GainEvent { unsigned channel, offset; float target; };
enum class Mode { Block, Automation };
class Mixer {
    std::vector<Smooth> lanes;
    const Config cfg;
    Tick position;
    static constexpr unsigned ramp_ms=5;
    struct Ramp {
        double current=0, step=0;
        float target=0;
        unsigned left=0;
        bool fir=false;
    };
    std::array<Ramp,max_channels> ramps{};
    // Only block-boundary targets are supported. At most ceil(287/64)+1 taps.
    using Row=std::array<double,6>;
    std::array<Row,max_channels> history{};
    std::array<Row,288> weights{};
    unsigned taps=0;
    void prepare_weights(){
        const unsigned l=cfg.rate/1000, n=3*l;
        taps=1+(n-1+cfg.block-1)/cfg.block;
        // Integer impulse counts of the three boxcars, grouped by source block.
        std::array<unsigned,288> counts{};
        for(unsigned a=0;a<l;a++)for(unsigned b=0;b<=l;b++)
            for(unsigned c=0;c<=l;c++) ++counts[a+b+c];
        for(unsigned i=0;i<n;i++){
            for(unsigned j=0;j<n;j++)
                weights[i][j<=i?0:1+(j-i-1)/cfg.block]+=counts[j];
            for(double& w:weights[i]) w/=l*(l+1)*(l+1);
        }
    }
    std::vector<float> planes;
    std::array<double,512> sum{};
public:
    std::array<Strip,max_channels> strips{};
    explicit Mixer(Config c, Tick first=0, Mode mode=Mode::Block):cfg(c),position(first) {
        if (!cfg.valid()) throw std::invalid_argument("config");
        if(mode==Mode::Automation) lanes.resize(c.channels);
        else prepare_weights();
        planes.resize(c.channels*c.block);
    }
    // Call between blocks on the audio owner thread. Target is signed linear gain.
    bool ramp_gain(unsigned c,float target) noexcept {
        if(!lanes.empty()) return false;
        if(c>=cfg.channels || !std::isfinite(target)) return false;
        target=clean(target);
        auto& r=ramps[c];
        if(!r.left || strips[c].gain!=r.target) r.current=clean(strips[c].gain);
        else if(!r.fir && target==r.target) return true;
        r.fir=false;
        strips[c].gain=r.target=target;
        r.left=target==r.current ? 0 : cfg.rate*ramp_ms/1000;
        r.step=r.left ? (target-r.current)/r.left : 0.;
        return true;
    }
    // Continuous gain. One command per channel at each block boundary.
    bool smooth_gain(unsigned c,float target) noexcept {
        if(c>=cfg.channels || !std::isfinite(target)) return false;
        target=clean(target);
        auto& r=ramps[c];
        const unsigned n=cfg.rate*3/1000;
        if(!r.left || strips[c].gain!=r.target){
            r.left=0;
            r.current=clean(strips[c].gain);
        }
        if(!r.left && target==r.current) return true;
        if(!r.left || !r.fir){
            if(lanes.empty()) history[c].fill(r.current);
            else lanes[c].reset(n,r.current);
        }
        else if(target==r.target) return true;
        r.fir=true;
        r.left=n;
        strips[c].gain=r.target=target;
        return true;
    }
    unsigned rate() const noexcept {return cfg.rate;}
    Tick clock() const noexcept { return position; }
    std::span<float> input(unsigned ch) noexcept {
        if (ch>=cfg.channels) return {};
        return {planes.data()+cfg.block*ch,cfg.block};
    }
    // For device buffers: silence on rejection. Caller must still handle false.
    [[nodiscard]] bool process_or_silence(std::span<float> out,
                                           std::span<const GainEvent> events={}) noexcept {
        if(process(out,events))return true;
        std::fill(out.begin(),out.end(),0.f);
        return false;
    }
    [[nodiscard]] bool process(std::span<float> out,std::span<const GainEvent> events={}) noexcept {
        if(!events.empty() && (lanes.empty() || events.size()>cfg.channels*cfg.block))return false;
        // Validate the entire batch before touching audio, clock or filter state.
        unsigned last=0;
        for(auto e:events){
            if(e.channel>=cfg.channels || e.offset>=cfg.block || !std::isfinite(e.target))return false;
            unsigned key=e.channel*cfg.block+e.offset;
            if(key<last)return false;
            last=key;
        }
        if (out.size()!=cfg.block || position>std::numeric_limits<Tick>::max()-cfg.block)
            return false;
        std::fill_n(sum.data(),cfg.block,0.);
        for (unsigned c=0;c<cfg.channels;++c) {
            const double gain=clean(strips[c].gain);
            auto& r=ramps[c];
            if(r.left && gain!=r.target) r.left=0;
            if(!lanes.empty() && (r.left || (!events.empty() && events.front().channel==c))){
                const auto src=input(c);
                unsigned i=0;
                while(i<cfg.block){
                    if(!events.empty() && events.front().channel==c && events.front().offset==i){
                        float value;
                        do {
                            value=events.front().target;
                            events=events.subspan(1);
                        }while(!events.empty() && events.front().channel==c && events.front().offset==i);
                        smooth_gain(c,value);
                    }
                    const unsigned end=(!events.empty() && events.front().channel==c)?
                        events.front().offset:cfg.block;
                    for(;i<end;++i){
                        double v=clean(strips[c].gain);
                        if(r.left){
                            v=lanes[c].tick(r.target);
                            if(!--r.left)v=r.target;
                            r.current=v;
                        }
                        if(!strips[c].mute)sum[i]+=double(clean(src[i]))*v;
                    }
                }
                continue;
            }
            if(r.left && r.fir){
                auto& h=history[c];
                for(unsigned j=taps-1;j>0;--j) h[j]=h[j-1];
                h[0]=gain;
                const auto src=input(c);
                const unsigned count=std::min(cfg.block,r.left);
                const bool audible=!strips[c].mute;
                for(unsigned i=0;i<count;i++){
                    const auto& w=weights[i];
                    double v=w[0]*gain+w[1]*h[1];
                    for(unsigned j=2;j<taps;++j)v+=w[j]*h[j];
                    r.current=v;
                    if(audible)sum[i]+=double(clean(src[i]))*v;
                }
                r.left-=count;
                if(!r.left) r.current=gain;
                if(audible)for(unsigned i=count;i<cfg.block;i++)
                    sum[i]+=double(clean(src[i]))*gain;
                continue;
            }
            if(r.left){
                const auto src=input(c);
                for(unsigned i=0;i<cfg.block;++i){
                    if(r.left){
                        r.current+=r.step;
                        if(!--r.left) r.current=r.target;
                    }
                    if(!strips[c].mute) sum[i]+=double(clean(src[i]))*r.current;
                }
                continue;
            }
            if (!gain || strips[c].mute) continue;
            const auto src=input(c);
            for (unsigned i=0;i<cfg.block;++i)
                sum[i]+=double(clean(src[i]))*gain;
        }
        constexpr double limit=std::numeric_limits<float>::max();
        for (unsigned i=0;i<cfg.block;++i)
            out[i]=clean(float(std::clamp(sum[i],-limit,limit)));
        position+=cfg.block;
        return true;
    }
};
}
