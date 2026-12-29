#include "engine.hpp"
#include <bit>
#ifndef FACTORY
#error Compile separately for each variant
#endif
// Factory, audio namespace and all global bench types renamed per TU.
// DSP headers are exact copies; neither binary can bind the other's DSP symbols.
#define audio AUDIO_NS
#define Mic MIC_TYPE
#define Timer TIMER_TYPE
#define Metric METRIC_TYPE
#define Budget BUDGET_TYPE
#define ms MS_FUNCTION
#include "core.hpp"
namespace {
struct Impl final : Engine {
    Mic m;
    explicit Impl(unsigned rate):m(rate){}
    double block(int mode) override {return m.block(mode);}
    void snapshot(std::span<float> values) const override {
        if(values.size()!=snapshot_size)throw std::runtime_error("snapshot size");
        // Mixer::input exposes a non-const view; this reads without modification.
        auto& mixer=const_cast<Mic&>(m).mixer;
        for(unsigned c=0;c<128;++c){
            auto plane=mixer.input(c);
            std::copy(plane.begin(),plane.end(),values.begin()+c*128);
        }
        std::copy(m.y.begin(),m.y.end(),values.begin()+128*128);
    }
    void meters(std::span<std::uint64_t> out)const override{
        if(out.size()!=meter_size)throw std::runtime_error("meter size");
        for(unsigned c=0;c<128;c++){
            auto [p,q]=m.stats[c];auto* d=out.data()+8*c;
            d[0]=std::bit_cast<std::uint64_t>(p.input);
            d[1]=std::bit_cast<std::uint64_t>(p.padded);
            d[2]=std::bit_cast<std::uint64_t>(p.output);
            d[3]=p.invalid;d[4]=q.over;d[5]=q.full;d[6]=q.invalid;
            d[7]=std::bit_cast<std::uint32_t>(q.demand);
        }
    }
    double sum() const override {return m.sum;}
};
}
std::unique_ptr<Engine> FACTORY(unsigned rate){return std::make_unique<Impl>(rate);}
