#pragma once
#include "calibration.hpp"
#include <cstdint>
#include <stdexcept>
namespace audio::front {
struct MicConfig {
    unsigned physical_id;
    std::uint64_t seed;
    double source_ohms=150;
};
class MicNoise {
    std::uint64_t index=0,key;
    double direct,deltaLoad,sd0,sd1,post,adc;
    // SplitMix64 finalizer. Four centered uniform digits per sample, unit variance.
    static std::uint64_t mix(std::uint64_t z) noexcept {
        z=(z^(z>>30))*0xbf58476d1ce4e5b9ULL;
        z=(z^(z>>27))*0x94d049bb133111ebULL;
        return z^(z>>31);
    }
    double white(unsigned lane) const noexcept {
        auto v=mix(key+(index*512+lane)*0x9e3779b97f4a7c15ULL);
        constexpr auto mask=0x0000ffff0000ffffULL;
        auto pairs=(v&mask)+((v>>16)&mask);
        int sum=int(pairs&0xffffffffULL)+int(pairs>>32);
        return (sum-131070)*0.0000264289979213;
    }
public:
    MicNoise(unsigned rate,MicConfig cfg){
        double rs=cfg.source_ohms;
        if(cfg.physical_id>=128||!(rs>=0&&rs<=600)||(rate!=48000&&rate!=96000))
            throw std::invalid_argument("MIC config");
        key=mix(cfg.seed)+4ULL*cfg.physical_id*0x9e3779b97f4a7c15ULL;
        constexpr double B=19980,K=4*1.380649e-23*293.15*B;
        constexpr double R=5000,Z=10500,H=R/(R+150),Q=.1*H*(Z+150);
        auto sq=[](double v){return v*v;};
        auto V=calibration::rms_volts;
        const double residual=sq(V(-128)*H)-K*150*H-sq(V(-94)/1000);
        const double scale=std::sqrt(rate/(2*B));
        direct=R/(R+rs);
        const double loaded=Q/(Z+rs);
        deltaLoad=loaded/.1-direct;
        // Thermal variance of the whole passive network, not per resistor again.
        sd0=scale*std::sqrt(K*rs*direct+residual);
        sd1=scale*std::sqrt(K*Q*(rs+Z-Q)/(rs+Z)+residual);
        post=scale*std::sqrt(sq(V(-94))-sq(V(-98)));
        const double step=calibration::fs_peak_v/8388608;
        adc=std::sqrt(sq(scale*V(-98))-sq(step)/12);
    }
    struct Sample {double input,padded,output,converter;};
    struct Fixed {double load,sd,ratio;};
    Fixed fixed(double g,double a) const noexcept {
        double t=(1-a)/.9;
        return {direct+t*deltaLoad,sd0+t*(sd1-sd0),g/a};
    }
    Sample stable(double x,double g,double a,Fixed f) noexcept {
        double input=x*f.load;
        double y=input*g+white(0)*f.sd*f.ratio+post*white(1);
        double z=y+adc*white(2);
        ++index;
        return {input,input*a,y,z};
    }
    Sample apply(double x,double g,double a) noexcept {
        double t=(1-a)/.9;
        double load=direct+t*deltaLoad;
        double input=x*load;
        double y=input*g+white(0)*(sd0+t*(sd1-sd0))*(g/a)+post*white(1);
        double z=y+adc*white(2);
        ++index;
        return {input,input*a,y,z};
    }
};
}
