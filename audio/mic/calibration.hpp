#pragma once
#include <cmath>
#include <numbers>
#include <limits>

namespace audio::calibration {
// Fixed post-preamp reference plane. Not a microphone input sensitivity.
inline constexpr double ref_rms_v=0.775;
inline constexpr double nominal_dbu=4;
inline constexpr double sine_fs_dbu=22;
inline constexpr double headroom_db=sine_fs_dbu-nominal_dbu;
inline constexpr double invalid=std::numeric_limits<double>::quiet_NaN();

inline double rms_volts(double dbu) noexcept {
    if(dbu==-std::numeric_limits<double>::infinity())return 0;
    if(!std::isfinite(dbu))return invalid;
    double v=ref_rms_v*std::pow(10.,dbu/20.);
    return std::isfinite(v) && v>0 ? v : invalid;
}
inline double dbu_from_rms(double v) noexcept {
    if(v==0)return -std::numeric_limits<double>::infinity();
    if(!std::isfinite(v)||v<0)return invalid;
    return 20*(std::log10(v)-std::log10(ref_rms_v));
}
inline const double fs_peak_v=std::numbers::sqrt2*rms_volts(sine_fs_dbu);
// Signed instantaneous voltage. Preserve overload for the future ADC stage.
inline double normalized(double volts) noexcept {
    return std::isfinite(volts)?volts/fs_peak_v:invalid;
}
inline double volts_from_sample(double x) noexcept {
    double v=x*fs_peak_v;
    return std::isfinite(v)?v:invalid;
}
// Only for a sine wave with a known RMS level.
inline double sine_peak_dbfs(double dbu) noexcept {
    return dbu== -std::numeric_limits<double>::infinity() || std::isfinite(dbu)
        ? dbu-sine_fs_dbu : invalid;
}
}
