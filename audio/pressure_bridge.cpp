#include <vector>
#include "pressure_mixer.hpp"

extern "C" {
audio::PressureMixer* sims_create_channels(unsigned channels, unsigned rate, int gain, int pad,
                                  const double* sensitivity, const double* ohms) noexcept {
    if(!channels || channels>128 || !sensitivity) return nullptr;
    try {
        audio::MicMixer::Configs cfg{};
        audio::PressureMixer::Sensitivities s{};
        for(unsigned c=0;c<channels;++c){
            cfg[c]={c,2046,ohms ? ohms[c] : 150.0};
            s[c]=sensitivity[c];
        }
        return new audio::PressureMixer(rate,{gain,pad!=0},cfg,s,channels);
    } catch(...) { return nullptr; }
}
audio::PressureMixer* sims_create_loaded(unsigned rate, int gain, int pad,
                                  const double* sensitivity, const double* ohms) noexcept {
    return sims_create_channels(128,rate,gain,pad,sensitivity,ohms);
}
audio::PressureMixer* sims_create(unsigned rate, int gain, int pad,
                                  const double* sensitivity) noexcept {
    return sims_create_loaded(rate,gain,pad,sensitivity,nullptr);
}
void sims_destroy(audio::PressureMixer* p) noexcept { delete p; }

// Contiguous planar buffer of channels x 128 floats. Output: 128 mono frames.
int sims_process(audio::PressureMixer* p,const float* pa,float* out) noexcept {
    if(!p || !pa || !out) return 0;
    audio::MicMixer::Sources src{};
    for(unsigned c=0;c<p->channels();++c) src[c]={pa+128*c,128};
    return p->process(src,{out,128});
}

// Offline bridge. Rows are sorted by channel and sample offset.
int sims_events(audio::PressureMixer* p,const float* pa,float* out,
                const int* rows,unsigned count) noexcept {
    if(!p || !pa || !out || !rows || !count || count>128*128) return 0;
    try {
        std::vector<audio::front::Event> storage;
        storage.reserve(count);
        audio::MicMixer::Commands commands{};
        int last=-1;
        for(unsigned i=0;i<count;++i){
            const int* r=rows+4*i;
            int c=r[0],offset=r[1];
            if(c<0 || unsigned(c)>=p->channels() || offset<0 || offset>=128 ||
               c*128+offset<=last || r[2]<5 || r[2]>60 ||
               (r[3]!=0 && r[3]!=1)) return 0;
            last=c*128+offset;
            storage.push_back({unsigned(offset),{r[2],r[3]!=0}});
            auto n=commands[c].size()+1;
            commands[c]={storage.data()+storage.size()-n,n};
        }
        audio::MicMixer::Sources src{};
        for(unsigned c=0;c<p->channels();++c) src[c]={pa+128*c,128};
        return p->process(src,{out,128},commands);
    } catch(...) { return 0; }
}
}

// Query only on the owning thread, between calls to process.
extern "C" unsigned long long sims_meters(const audio::PressureMixer* p,
                                           double* rows, unsigned count) noexcept {
    if(!p || !rows || count!=p->channels()*7 || !p->clock()) return 0;
    for(const auto& s:std::span(p->stats()).first(p->channels())){
        const auto m=s.peaks.margins();
        *rows++=s.peaks.input;
        *rows++=m.input_margin;
        *rows++=m.pre_margin;
        *rows++=s.adc.demand;
        *rows++=double(s.adc.over);
        *rows++=double(s.adc.full);
        *rows++=double(s.peaks.invalid)+double(s.adc.invalid);
    }
    return p->clock();
}

// Compact optional history. Caller owns one pair per channel of doubles.
extern "C" void sims_accumulate(const audio::PressureMixer* p, double* history,
                                unsigned count) noexcept {
    if (!p || !history || count != p->channels()*2) return;
    for (const auto& s : std::span(p->stats()).first(p->channels())) {
        history[0] = std::max(history[0], double(s.adc.demand));
        history[1] += double(s.adc.over);
        history += 2;
    }
}

// Snapshot of post-ADC channels, before mono summation.
extern "C" int sims_planes(audio::PressureMixer* p, float* dest, unsigned count) noexcept {
    if (!p || !dest || !p->clock() || count != p->channels()*128) return 0;
    for (unsigned c=0; c<p->channels(); ++c) {
        auto src = p->plane(c);
        std::copy(src.begin(), src.end(), dest + 128*c);
    }
    return 1;
}
