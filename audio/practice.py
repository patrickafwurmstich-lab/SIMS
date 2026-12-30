"""Mix 8 practice sessions. WAV data stays in the original files."""
from dataclasses import asdict, fields
import json
import math
import os
from pathlib import Path
import wave

from .mix8 import Strip
from .tone import Tone, sections
from .dynamics import Dynamics, LIMITS
from .wav_mic import _new_output

FORMAT = "SIMS-Mix8-2"


def require(ok):
    if not ok:
        raise ValueError("Sessão inválida ou versão incompatível.")


def number(value, low, high, step=None):
    require(type(value) in (int, float) and low <= value <= high)
    if step:
        require(math.isclose(value / step, round(value / step), rel_tol=0, abs_tol=1e-8))
    return value


def record(obj, model):
    require(type(obj) is dict and set(obj) == {f.name for f in fields(model)})
    for f in fields(model):
        if type(f.default) is bool:
            require(type(obj[f.name]) is bool)


def decode_channel(data):
    record(data, Strip)
    number(data["db"], -90, 12, .5)
    for name in ("aux1", "aux2"):
        number(data[name], -90, 0, .5)
    number(data["pan"], -1, 1, .01)
    number(data["source_db"], -24, 24, 1)
    require(type(data["gain"]) is int)
    number(data["gain"], 5, 60)
    t, d = data["tone"], data["dynamics"]
    record(t, Tone)
    record(d, Dynamics)
    number(t["hpf"], 0, 500, 1)
    require(type(t["bands"]) is list and len(t["bands"]) == 4)
    for band in t["bands"]:
        require(type(band) is list and len(band) == 3)
        for value, limits in zip(band, ((20, 20000, 1), (-15, 15, .1), (.3, 10, .1))):
            number(value, *limits)
    tone = Tone(**{**t, "bands": tuple(map(tuple, t["bands"]))})
    sections(tone, 48000)
    for field, limits in zip(fields(Dynamics), LIMITS):
        if limits:
            number(d[field.name], *limits, 1 if limits[1] >= 500 else .1)
    return Strip(**{**data, "tone": tone, "dynamics": Dynamics(**d)})


def save_session(filename, tracks, banks, active):
    dest = Path(filename).absolute()
    names = []
    for track in tracks:
        path = Path(track).absolute()
        try:
            names.append(Path(os.path.relpath(path, dest.parent)).as_posix())
        except ValueError:  # Different Windows drives
            names.append(str(path))
    data = dict(format=FORMAT, tracks=names, active=active,
                banks=[dict(master=level, strips=list(map(asdict, strips)))
                       for strips, level in banks])
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2).encode()
    decode(raw)
    with _new_output(dest) as out:
        out.write(raw)


def decode(raw):
    require(len(raw) <= 262144)
    data = json.loads(raw.decode("utf-8"))
    require(type(data) is dict and data.get("format") in ("SIMS-Mix8-1", FORMAT))
    names = data.get("tracks")
    require(type(names) is list and 1 <= len(names) <= 8)
    for name in names:
        require(type(name) is str and name.lower().endswith(".wav") and chr(0) not in name)
        name.encode("utf-8")
    active = data.get("active")
    require(type(active) is int and active in (0, 1))
    require(type(data.get("banks")) is list and len(data["banks"]) == 2)
    banks = []
    for bank in data["banks"]:
        require(type(bank) is dict and type(bank.get("strips")) is list)
        require(len(bank["strips"]) == len(names))
        if data["format"] == "SIMS-Mix8-1":
            for channel in bank["strips"]:
                require(type(channel) is dict)
                channel.update(aux1=-90, aux2=-90)
        banks.append((tuple(map(decode_channel, bank["strips"])),
                      number(bank.get("master"), -90, 12, .5)))
    return names, banks, active


def read_session(filename):
    path = Path(filename).absolute()
    with path.open("rb") as src:
        names, banks, active = decode(src.read(262145))
    return [str(path.parent / name) for name in names], banks, active


def check_tracks(paths):
    for name in paths:
        path = Path(name)
        if not path.is_file():
            raise ValueError(f"Pista ausente: {path}")
        with wave.open(str(path), "rb") as wav:
            if (wav.getnchannels() != 1 or wav.getframerate() != 48000 or
                    wav.getsampwidth() not in (2, 3) or not wav.getnframes()):
                raise ValueError(f"Use WAV mono PCM 16/24 bits de 48 kHz: {path.name}")
            wav.setpos(wav.getnframes() - 1)
            if len(wav.readframes(1)) != wav.getsampwidth():
                raise ValueError(f"Pista incompleta: {path.name}")
