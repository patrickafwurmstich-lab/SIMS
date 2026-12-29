#include "pressure_mixer.hpp"

extern "C" {
audio::PressureMixer* sims_create(unsigned rate, int gain, int pad,
                                  const double* sensitivity) noexcept {
    if(!sensitivity) return nullptr;
    try {
        audio::MicMixer::Configs cfg{};
        audio::PressureMixer::Sensitivities s{};
        for(unsigned c=0;c<128;++c){
            cfg[c]={c,2046,150};
            s[c]=sensitivity[c];
        }
        return new audio::PressureMixer(rate,{gain,pad!=0},cfg,s);
    } catch(...) { return nullptr; }
}
void sims_destroy(audio::PressureMixer* p) noexcept { delete p; }

// Contiguous planar buffer of 128 x 128 floats. Output: 128 mono frames.
int sims_process(audio::PressureMixer* p,const float* pa,float* out) noexcept {
    if(!p || !pa || !out) return 0;
    audio::MicMixer::Sources src{};
    for(unsigned c=0;c<128;++c) src[c]={pa+128*c,128};
    return p->process(src,{out,128});
}
}
