#pragma once
#include "mic_mixer.hpp"

namespace audio {
// Ideal linear microphones. The electrical load is applied once by MicNoise.
class PressureMixer {
public:
    using Sensitivities = std::array<double,128>; // open circuit V/Pa
    PressureMixer(unsigned rate, front::Setting initial, const MicMixer::Configs& configs,
                  const Sensitivities& sensitivity, unsigned channels=128)
        : mixer(rate,initial,configs,channels), scale(sensitivity), active(channels) {
        for(double s:std::span(scale).first(active))
            if(!std::isfinite(s) || s<=0) throw std::invalid_argument("sensitivity");
    }

    [[nodiscard]] bool process(const MicMixer::Sources& pressure, std::span<float> out,
                               const MicMixer::Commands& commands={}) noexcept {
        auto reject=[&](){ std::fill(out.begin(),out.end(),0.f); return false; };
        if(out.size()!=128) return reject();
        MicMixer::Sources inputs{};
        for(unsigned c=0;c<active;++c){
            if(pressure[c].size()!=128) return reject();
            inputs[c]=volts[c];
            for(unsigned i=0;i<128;++i){
                double v=double(pressure[c][i])*scale[c];
                if(!std::isfinite(v) || std::abs(v)>std::numeric_limits<float>::max())
                    return reject();
                volts[c][i]=static_cast<float>(v);
            }
        }
        return mixer.process(inputs,out,commands);
    }
    const MicMixer::Stats& stats() const noexcept { return mixer.stats(); }
    unsigned channels() const noexcept { return active; }
    std::span<const float> plane(unsigned c) noexcept { return mixer.plane(c); }
    Tick clock() const noexcept { return mixer.clock(); }
    [[nodiscard]] bool smooth_gain(unsigned c,float gain) noexcept {
        return mixer.smooth_gain(c,gain);
    }
private:
    MicMixer mixer;
    Sensitivities scale;
    const unsigned active;
    std::array<std::array<float,128>,128> volts{};
};
}
