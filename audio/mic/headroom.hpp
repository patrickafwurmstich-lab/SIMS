#pragma once
#include "calibration.hpp"
#include <algorithm>
#include <optional>
namespace audio::front {
struct Setting { int gain_db; bool pad; };
constexpr int pad_db=20, min_gain=5, max_gain=60;
constexpr double connector=30, after_pad=18, preamp=24;
struct Report {
    double input_margin, pre_margin, adc_margin;
    double margin() const noexcept {return std::min({input_margin,pre_margin,adc_margin});}
    double ideal_peak_dbfs() const noexcept {return -adc_margin;}
};
// All margins describe linear demand, including when upstream stages overload.
class Limits {
    double net, input_max;
    explicit Limits(Setting s):net(s.gain_db-(s.pad?pad_db:0)),
        input_max(std::min(connector,after_pad+(s.pad?pad_db:0))){}
    Report evaluate(double level) const noexcept {
        const double output=level+net;
        return {input_max-level,preamp-output,calibration::sine_fs_dbu-output};
    }
public:
    static std::optional<Limits> make(Setting s) noexcept {
        if(s.gain_db<min_gain||s.gain_db>max_gain)return {};
        return Limits(s);
    }
    double nominal_input_dbu() const noexcept {return calibration::nominal_dbu-net;}
    double max_sine_dbu() const noexcept {
        return std::min({input_max,preamp-net,calibration::sine_fs_dbu-net});
    }
    std::optional<Report> sine(double dbu) const noexcept {
        if(!std::isfinite(dbu)&&dbu!=-std::numeric_limits<double>::infinity())return {};
        return evaluate(dbu);
    }
    // Absolute sample peak in volts, expressed relative to the peak of a 0 dBu sine.
    std::optional<Report> peak_volts(double v) const noexcept {
        if(!std::isfinite(v))return {};
        if(v==0)return evaluate(-std::numeric_limits<double>::infinity());
        const double level=20*(std::log10(std::abs(v))-
            std::log10(std::numbers::sqrt2*calibration::ref_rms_v));
        return evaluate(level);
    }
};
}
