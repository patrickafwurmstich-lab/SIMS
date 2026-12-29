"""Stream aligned mono PCM stems into the offline MIC engine."""
import argparse
from contextlib import ExitStack, contextmanager
from pathlib import Path
import wave
import numpy as np
from .pressure import PressureMixer


def decode(raw, width):
    if width == 2:
        return np.frombuffer(raw, '<i2').astype(np.float32) / 32768.
    if width != 3:
        raise ValueError("Expected 16 or 24 bit PCM")
    lo, mid, hi = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32).T
    signed = lo | (mid << 8) | ((hi - ((hi & 128) << 1)) << 16)
    return signed.astype(np.float32) / 8388608.


def blocks(paths, rate=48000, pa_per_fs=1.):
    """Yield pressure planes and valid frames. Tracks begin at sample zero."""
    if not 1 <= len(paths) <= 8 or rate not in (48000, 96000):
        raise ValueError("Expected 1–8 tracks and 48 or 96 kHz")
    scale = np.broadcast_to(np.asarray(pa_per_fs, dtype=float), (len(paths),))
    if not np.all(np.isfinite(scale) & (scale > 0) & (scale <= np.finfo(np.float32).max)):
        raise ValueError("Invalid virtual pressure calibration")
    with ExitStack() as stack:
        tracks = [stack.enter_context(wave.open(str(path), 'rb')) for path in paths]
        for path, track in zip(paths, tracks):
            if (track.getnchannels() != 1 or track.getframerate() != rate or
                    track.getsampwidth() not in (2, 3) or track.getcomptype() != 'NONE'):
                raise ValueError(f"{path}: use WAV PCM mono 16/24 bits, {rate} Hz")
        length = max(t.getnframes() for t in tracks)
        if not length:
            raise ValueError("Empty session")
        for pos in range(0, length, 128):
            planes = np.zeros((len(paths), 128), np.float32)
            for c, track in enumerate(tracks):
                n = min(128, track.getnframes() - pos)
                if n <= 0:
                    continue
                raw = track.readframes(n)
                if len(raw) != n * track.getsampwidth():
                    raise ValueError(f"Truncated WAV: {paths[c]}")
                planes[c, :n] = decode(raw, track.getsampwidth()) * scale[c]
            yield planes, min(128, length - pos)


@contextmanager
def _new_output(path):
    dest = open(path, 'xb')
    try:
        with dest:
            yield dest
    except BaseException:
        Path(path).unlink(missing_ok=True)
        raise


def render(library, paths, output, *, rate=48000, gain=40, pad=False,
           pa_per_fs=1., volts_per_pa=.01):
    """Render a mono PCM24 preview without replacing an existing file."""
    with PressureMixer(library, rate, volts_per_pa, gain, pad, channels=len(paths)) as mic:
        mic.track_peaks()
        clipped = frames = 0
        with ExitStack() as stack:
            stream = blocks(paths, rate, pa_per_fs)
            stack.callback(stream.close)
            first = next(stream)
            dest = stack.enter_context(_new_output(output))
            writer = stack.enter_context(wave.open(dest, 'wb'))
            writer.setparams((1, 3, rate, 0, 'NONE', ''))
            block = first
            while block is not None:
                x, n = block
                y = mic.process(x)[:n]
                clipped += int(np.count_nonzero(np.abs(y) > 1))
                pcm = np.clip(np.rint(y.astype(float) * 8388608),
                              -8388608, 8388607).astype('<i4')
                writer.writeframesraw(pcm.view('u1').reshape(-1, 4)[:, :3].tobytes())
                frames += n
                block = next(stream, None)
        return frames, clipped, mic.peak_history()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('library')
    parser.add_argument('output')
    parser.add_argument('tracks', nargs='+')
    parser.add_argument('--rate', type=int, default=48000)
    parser.add_argument('--gain', type=int, default=40)
    parser.add_argument('--pad', action='store_true')
    parser.add_argument('--pa-per-fs', type=float, default=1.)
    args = parser.parse_args()
    frames, over, stats = render(args.library, args.tracks, args.output,
                                 rate=args.rate, gain=args.gain, pad=args.pad,
                                 pa_per_fs=args.pa_per_fs)
    print(f"{frames} amostras, {over} excessos na soma mono")
    for i, peak in enumerate(stats['max_dbfs']):
        print(f"MIC {i+1}: {peak:.2f} dBFS, excessos ADC {stats['over_samples'][i]}")
