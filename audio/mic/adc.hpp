#pragma once
#include "../mixer/audio_core.hpp"
#include "switch.hpp"
namespace audio::front {
struct AdcStats {
    std::size_t over=0, full=0, invalid=0;
    float demand=0;
    bool clip() const noexcept { return over!=0; }
};
// Ideal signed PCM24. Overload is measured before quantization, independently
// of hitting an endpoint code. In-place to avoid allocating a second plane.
[[nodiscard]] inline AdcStats adc24(std::span<float> plane) noexcept {
    AdcStats s;
#ifdef MIC_PAIR_SSE2
    const auto sign=_mm_set1_ps(-0.f), one=_mm_set1_ps(1.f);
    auto peak=_mm_setzero_ps();
    auto over=_mm_setzero_si128(),full=over;
    while(plane.size()>=4 && plane.size()<=0xffffffffu){
        auto x=_mm_loadu_ps(plane.data());
        auto a=_mm_andnot_ps(sign,x);
        // Exceptional inputs and the remaining tail use the reference path.
        if(_mm_movemask_ps(_mm_castsi128_ps(_mm_cmpgt_epi32(_mm_castps_si128(a),_mm_set1_epi32(0x7f7fffff)))))break;
        peak=_mm_max_ps(peak,a);
        over=_mm_sub_epi32(over,_mm_castps_si128(_mm_cmpgt_ps(a,one)));
        auto mag=_mm_mul_ps(_mm_min_ps(a,one),_mm_set1_ps(8388608.f));
        auto whole=_mm_cvttps_epi32(mag);
        auto frac=_mm_sub_ps(mag,_mm_cvtepi32_ps(whole));
        auto rounded=_mm_sub_epi32(whole,_mm_castps_si128(_mm_cmpge_ps(frac,_mm_set1_ps(.5f))));
        auto neg=_mm_srai_epi32(_mm_castps_si128(x),31);
        auto limit=_mm_sub_epi32(_mm_set1_epi32(8388607),neg);
        full=_mm_sub_epi32(full,_mm_xor_si128(_mm_cmpgt_epi32(limit,rounded),_mm_set1_epi32(-1)));
        auto code=_mm_sub_epi32(_mm_xor_si128(rounded,neg),neg);
        auto out=_mm_min_ps(_mm_cvtepi32_ps(code),_mm_set1_ps(8388607.f));
        _mm_storeu_ps(plane.data(),_mm_mul_ps(out,_mm_set1_ps(0x1p-23f)));
        plane=plane.subspan(4);
    }
    float peaks[4]; unsigned counts[4],ends[4];
    _mm_storeu_ps(peaks,peak);
    _mm_storeu_si128(reinterpret_cast<__m128i*>(counts),over);
    _mm_storeu_si128(reinterpret_cast<__m128i*>(ends),full);
    for(int k=0;k<4;++k){
        s.demand=std::max(s.demand,peaks[k]);s.over+=counts[k];s.full+=ends[k];
    }
#endif
    for(float& x:plane){
        if(!std::isfinite(x)){x=0;++s.invalid;continue;}
        const float a=std::abs(x);
        s.demand=std::max(s.demand,a);
        s.over+=a>1.f;
        // Float input scales exactly by 2^23. Clamp before conversion to int.
        double scaled=std::clamp(double(x)*8388608.,-8388608.,8388607.);
        const auto code=static_cast<std::int32_t>(scaled+std::copysign(.5,scaled));
        s.full+=(code==-8388608||code==8388607);
        x=float(code)*0x1p-23f;
    }
    return s;
}
struct InputStats { LivePreamp::Peaks peaks; AdcStats adc; };
// Only analog sources go through this adapter. Mixer applies digital trim later.
[[nodiscard]] inline std::optional<InputStats> capture(
    LivePreamp& pre,std::span<const float> volts,Mixer& m,unsigned channel,
    std::span<const LivePreamp::Event> events={}) noexcept {
    auto plane=m.input(channel);
    if(plane.empty())return {};
    if(pre.rate()!=m.rate()){std::fill(plane.begin(),plane.end(),0.f);return {};}
    auto p=pre.render(volts,plane,events);
    if(!p){std::fill(plane.begin(),plane.end(),0.f);return {};}
    return InputStats{*p,adc24(plane)};
}
}
