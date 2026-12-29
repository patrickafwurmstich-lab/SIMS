#pragma once
#include <memory>
#include <span>
#include <cstddef>
#include <cstdint>
struct Engine {
    virtual ~Engine()=default;
    virtual double block(int mode)=0;
    virtual void snapshot(std::span<float> values) const=0;
    virtual void meters(std::span<std::uint64_t>) const=0;
    virtual double sum() const=0;
};
constexpr std::size_t meter_size=128*8;
constexpr std::size_t snapshot_size=129*128;
std::unique_ptr<Engine> make_v5(unsigned rate);
std::unique_ptr<Engine> make_candidate(unsigned rate);
