#pragma once
#include "mic/group.hpp"

namespace audio {
// One owner on the audio thread. Construct outside the callback.
class MicMixer {
public:
    using Sources = front::GroupMic::Sources;
    using Stats = front::GroupMic::Stats;
    using Commands = std::array<front::Events, 128>;
    using Configs = std::array<front::MicConfig, 128>;

    MicMixer(unsigned rate, front::Setting initial, const Configs& configs, unsigned channels=128)
        : mixer({rate, channels, 128}), mic(rate, initial, configs, channels) {}

    // No partial advancement on a malformed block. Keep the last valid meters.
    [[nodiscard]] bool process(const Sources& inputs, std::span<float> output,
                               const Commands& commands = {}) noexcept {
        if (output.size() != 128 ||
            mixer.clock() > std::numeric_limits<Tick>::max() - 128 ||
            !mic.capture_block(inputs, mixer, commands, meters)) {
            std::fill(output.begin(), output.end(), 0.f);
            return false;
        }
        return mixer.process_or_silence(output);
    }

    [[nodiscard]] bool smooth_gain(unsigned channel, float linear) noexcept {
        return mixer.smooth_gain(channel, linear);
    }
    const Stats& stats() const noexcept { return meters; }
    std::span<const float> plane(unsigned c) noexcept { return mixer.input(c); }
    Tick clock() const noexcept { return mixer.clock(); }
    unsigned rate() const noexcept { return mixer.rate(); }

private:
    Mixer mixer;
    front::GroupMic mic;
    Stats meters{};
};
}
