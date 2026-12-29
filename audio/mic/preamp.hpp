#pragma once
#include "headroom.hpp"
#include <span>

namespace audio::front {
// Prepare off the audio thread. Source values are instantaneous volts.
class IdealPreamp {
    Limits limits;
    double factor;
    IdealPreamp(Setting s,Limits l):limits(l),
        factor(std::pow(10.,(s.gain_db-(s.pad?pad_db:0))/20.)){}
public:
    static std::optional<IdealPreamp> make(Setting s) noexcept {
        auto l=Limits::make(s);
        if(!l)return {};
        return IdealPreamp(s,*l);
    }
    struct Peaks {
        double in_v, out_v;
        unsigned invalid;
    };
    std::optional<Report> margins(const Peaks& peaks) const noexcept {
        return limits.peak_volts(peaks.in_v);
    }
    // Use distinct spans or exactly the same span. No ADC clipping here.
    [[nodiscard]] std::optional<Peaks> render(std::span<const float> volts,
                                            std::span<float> normalized) const noexcept {
        if(volts.empty()||volts.size()!=normalized.size())return {};
        Peaks p{};
        for(std::size_t i=0;i<volts.size();++i){
            double x=volts[i], y=x*factor;
            double z=calibration::normalized(y);
            if(!std::isfinite(z)||std::abs(z)>std::numeric_limits<float>::max()){
                normalized[i]=0;
                ++p.invalid;
                continue;
            }
            p.in_v=std::max(p.in_v,std::abs(x));
            p.out_v=std::max(p.out_v,std::abs(y));
            normalized[i]=float(z);
        }
        return p;
    }
};
}
