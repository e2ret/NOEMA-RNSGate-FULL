"""Master out: low/high cut + EQ, mono bass + width, leveler (AGC), de-esser, compressor (1 or 3 bands), saturator.
Runs on air before volume and limiter."""
import threading
import time
from collections import deque

import numpy as np

import bpm as bpmdet

SR = 48000
BLOCK = SR // 200  # 5 ms: compressor gain steps, ramped in between
TAPS = 8192  # minimum phase FIR of filters + EQ (30 Hz needs a long one)
DESIGN_N = 32768

EQ_BANDS = ((60, "ls"), (150, "pk"), (400, "pk"), (1000, "pk"), (3000, "pk"), (6000, "pk"), (12000, "hs"))
EQ_RANGE = 12
EQ_PRESETS = {
    "Flat": (0, 0, 0, 0, 0, 0, 0),
    "Warm": (2, 1, 0, 0, -1, -1.5, -1),
    "Bright": (0, 0, 0, 0, 1.5, 2, 3),
    "Loudness": (3, 1, 0, -1, 0, 1.5, 2.5),
    "Bass boost": (4, 2, 0, 0, 0, 0, 0),
    "Voice": (-3, -1, 1, 2, 2, 0, -1),
    "Fix MP3": (1, -1, -1.5, 0, -1, -2, 0),
}
LOW_CUT_HZ = 30
HIGH_CUT_HZ = 20000

# leveler: dB/s up, dB/s down
AGC_SPEEDS = {"slow": (0.5, 1.5), "medium": (1.0, 3.0), "fast": (2.0, 6.0)}
AGC_WINDOW_S = 3.0
AGC_GATE_LUFS = -45  # quieter = a pause: the gain stays where it is
AGC_REL_GATE = 15  # a frame this far under the last 3 s = a fade or a break, not measured
AGC_REL_HOLD_S = 5
AGC_UP_GATE = 6  # the gain goes up only while frames are this close to the last 3 s

# compressor presets: threshold dBFS (RMS), ratio, attack ms, release ms, makeup dB
COMP_PRESETS = {
    "Gentle": (-20, 2.0, 25, 250, 2),
    "Radio": (-22, 3.0, 10, 200, 4),
    "Punchy": (-18, 4.0, 30, 120, 3),
    "Heavy": (-26, 6.0, 5, 300, 7),
}
COMP_KNEE = 6.0
# 3 bands: crossovers, attack/release of each band = the compressor's times x these
MB_CROSS = (150, 3000)
MB_NAMES = ("Low", "Mid", "High")
MB_TIME = (2.0, 1.0, 0.5)
# per band: threshold dBFS, ratio, gain dB
MB_PRESETS = {
    "Gentle": ((-24, 2.0, 1), (-22, 2.0, 1), (-26, 2.0, 2)),
    "Radio": ((-26, 3.0, 3), (-22, 3.0, 2), (-28, 3.0, 4)),
    "Clear": ((-22, 2.5, 0), (-24, 2.0, 2), (-30, 3.0, 3)),
    "Loud": ((-28, 4.0, 4), (-26, 4.0, 4), (-30, 4.0, 5)),
}
SPLIT_TAPS = 4095  # linear phase crossovers: 43 ms of delay, bands add up to the input exactly
DEESS_HZ = 4500
DEESS_TAPS = 511
DEESS_MAX = 10  # dB at most taken from the highs
MONO_HZ = (60, 200)

DEFAULTS = {
    "master_on": True, "master_preset": "Custom",
    "master_low_cut": False, "master_high_cut": False,
    "master_eq_on": False, "master_eq": "Flat", "master_eq_gains": list(EQ_PRESETS["Flat"]),
    "master_agc_on": False, "master_agc_target": -16, "master_agc_range": 9, "master_agc_speed": "medium",
    "master_comp_on": False, "master_comp": "Radio", "master_comp_thr": -22.0, "master_comp_ratio": 3.0,
    "master_comp_attack": 10, "master_comp_release": 200, "master_comp_makeup": 4.0,
    "master_sat_on": False, "master_sat_drive": 30,
    "master_mono_bass": False, "master_mono_hz": 120, "master_width": 100,
    "master_deess_on": False, "master_deess_thr": -30,
    "master_comp_bands": 1, "master_mb": "Radio",
    "master_mb_thr": [b[0] for b in MB_PRESETS["Radio"]], "master_mb_ratio": [b[1] for b in MB_PRESETS["Radio"]],
    "master_mb_gain": [b[2] for b in MB_PRESETS["Radio"]],
}


# the whole chain in one choice: light touches, the limiter stays the safety net
_OFF = {k: v for k, v in DEFAULTS.items() if k not in ("master_on", "master_preset")}
_GENTLE_1 = dict(master_comp_on=True, master_comp_bands=1, master_comp="Custom")


def _preset(desc, trim=0.0, **kv):
    """trim: dB on the compressor's makeup (or band gains) so the output lands on the leveler target."""
    d = dict(_OFF, **kv)
    if "master_eq_gains" in kv:
        d["master_eq_on"] = True
        d["master_eq"] = next((n for n, g in EQ_PRESETS.items() if list(g) == list(kv["master_eq_gains"])), "Custom")
    if d.get("master_comp_bands") == 3:
        mb = MB_PRESETS[d["master_mb"]]
        d.update(master_comp_on=True, master_mb_thr=[float(b[0]) for b in mb], master_mb_ratio=[b[1] for b in mb],
                 master_mb_gain=[float(b[2]) + trim for b in mb])
        if trim:
            d["master_mb"] = "Custom"
    elif d.get("master_comp_on"):
        d["master_comp_makeup"] = round(d["master_comp_makeup"] + trim, 1)
    return desc, d


CHAIN_PRESETS = dict((
    ("Light", _preset("a gentle touch: rumble out, levels evened",
                      master_low_cut=True, master_mono_bass=True, master_mono_hz=100,
                      master_agc_on=True, master_agc_target=-14, master_agc_range=6, master_agc_speed="slow",
                      **_GENTLE_1, master_comp_thr=-18.0, master_comp_ratio=1.5, master_comp_attack=30,
                      master_comp_release=300, master_comp_makeup=1.0)),
    ("Balanced", _preset("even and full, for any music", trim=2,
                         master_low_cut=True, master_high_cut=True, master_mono_bass=True, master_mono_hz=120,
                         master_eq_gains=[1, 0, -0.5, 0, 0, 0.5, 1],
                         master_agc_on=True, master_agc_target=-14, master_agc_range=6, master_agc_speed="medium",
                         master_comp_bands=3, master_mb="Gentle", master_comp_attack=15, master_comp_release=250)),
    ("Clear", _preset("less mud, more detail, soft S sounds", trim=2,
                      master_low_cut=True, master_mono_bass=True, master_mono_hz=120,
                      master_eq_gains=[0, -1, -1, 0, 1, 1.5, 2], master_deess_on=True, master_deess_thr=-28,
                      master_agc_on=True, master_agc_target=-14, master_agc_range=6, master_agc_speed="medium",
                      **_GENTLE_1, master_comp_thr=-20.0, master_comp_ratio=2.0, master_comp_attack=25,
                      master_comp_release=250, master_comp_makeup=1.5)),
    ("Modern", _preset("loud and wide like today's radio", trim=3,
                       master_low_cut=True, master_high_cut=True, master_mono_bass=True, master_mono_hz=120,
                       master_width=110, master_eq_gains=[2, 0.5, -0.5, 0, 0.5, 1, 1.5],
                       master_agc_on=True, master_agc_target=-13, master_agc_range=6, master_agc_speed="medium",
                       master_comp_bands=3, master_mb="Radio", master_comp_attack=10, master_comp_release=200,
                       master_sat_on=True, master_sat_drive=10)),
    ("Tape master", _preset("warm and round, like analog tape", trim=1.5,
                            master_low_cut=True, master_high_cut=True, master_mono_bass=True, master_mono_hz=100,
                            master_eq_gains=[1.5, 1, 0, 0, -0.5, -1, -1.5],
                            master_agc_on=True, master_agc_target=-14, master_agc_range=5, master_agc_speed="slow",
                            **_GENTLE_1, master_comp_thr=-20.0, master_comp_ratio=2.0, master_comp_attack=30,
                            master_comp_release=300, master_comp_makeup=2.0, master_sat_on=True, master_sat_drive=30)),
    ("Vinyl", _preset("soft highs, mono bass, a little warmth", trim=0.5,
                      master_low_cut=True, master_mono_bass=True, master_mono_hz=150, master_width=95,
                      master_eq_gains=[1, 1.5, 0.5, 0, -1, -1.5, -2.5],
                      master_agc_on=True, master_agc_target=-15, master_agc_range=5, master_agc_speed="slow",
                      **_GENTLE_1, master_comp_thr=-20.0, master_comp_ratio=1.8, master_comp_attack=25,
                      master_comp_release=250, master_comp_makeup=1.5, master_sat_on=True, master_sat_drive=20)),
    ("Soft", _preset("easy listening, nothing sharp", trim=0.5,
                     master_low_cut=True, master_eq_gains=[0, 0, 0, 0, -0.5, -1, -1], master_deess_on=True,
                     master_deess_thr=-30, master_agc_on=True, master_agc_target=-16, master_agc_range=6,
                     master_agc_speed="slow", **_GENTLE_1, master_comp_thr=-22.0, master_comp_ratio=1.5,
                     master_comp_attack=40, master_comp_release=400, master_comp_makeup=1.0)),
    ("Dance", _preset("deep tight bass, bright top", trim=3,
                      master_low_cut=True, master_high_cut=True, master_mono_bass=True, master_mono_hz=120,
                      master_width=110, master_eq_gains=[2.5, 1, -1, 0, 0.5, 1, 1.5],
                      master_agc_on=True, master_agc_target=-13, master_agc_range=6, master_agc_speed="medium",
                      master_comp_bands=3, master_mb="Radio", master_comp_attack=10, master_comp_release=200,
                      master_sat_on=True, master_sat_drive=10)),
    ("Rock", _preset("present guitars and drums", trim=2.5,
                     master_low_cut=True, master_mono_bass=True, master_mono_hz=100,
                     master_eq_gains=[1, 0, -0.5, 0.5, 1, 0.5, 0.5],
                     master_agc_on=True, master_agc_target=-13, master_agc_range=6, master_agc_speed="medium",
                     **_GENTLE_1, master_comp_thr=-20.0, master_comp_ratio=2.5, master_comp_attack=20,
                     master_comp_release=150, master_comp_makeup=2.0, master_sat_on=True, master_sat_drive=15)),
    ("Ambient", _preset("open and airy, dynamics kept",
                        master_low_cut=True, master_width=115, master_eq_gains=[0.5, 0, 0, 0, 0, 0.5, 1],
                        master_agc_on=True, master_agc_target=-16, master_agc_range=4, master_agc_speed="slow",
                        **_GENTLE_1, master_comp_thr=-24.0, master_comp_ratio=1.5, master_comp_attack=50,
                        master_comp_release=500, master_comp_makeup=1.0)),
    ("Talk", _preset("clear voices for shows and podcasts", trim=2.5,
                     master_low_cut=True, master_high_cut=True, master_mono_bass=True, master_mono_hz=150,
                     master_eq_gains=list(EQ_PRESETS["Voice"]), master_deess_on=True, master_deess_thr=-30,
                     master_agc_on=True, master_agc_target=-15, master_agc_range=9, master_agc_speed="medium",
                     **_GENTLE_1, master_comp_thr=-22.0, master_comp_ratio=3.0, master_comp_attack=10,
                     master_comp_release=200, master_comp_makeup=3.0)),
    ("CD quality", _preset("loud and dense like a CD master, -10 LUFS", trim=6.5,
                           master_low_cut=True, master_high_cut=True, master_mono_bass=True, master_mono_hz=120,
                           master_eq_gains=[1, 0, -0.5, 0, 0.5, 0.5, 1],
                           master_agc_on=True, master_agc_target=-10, master_agc_range=9, master_agc_speed="medium",
                           master_comp_bands=3, master_mb="Loud", master_comp_attack=10, master_comp_release=200,
                           master_sat_on=True, master_sat_drive=15)),
    ("Radio broadcast", _preset("FM station sound, 3 bands, -14 LUFS", trim=2.5,
                                master_low_cut=True, master_high_cut=True, master_mono_bass=True, master_mono_hz=120,
                                master_eq_gains=[1.5, 0.5, -0.5, 0, 0.5, 1, 1], master_deess_on=True, master_deess_thr=-28,
                                master_agc_on=True, master_agc_target=-14, master_agc_range=9, master_agc_speed="medium",
                                master_comp_bands=3, master_mb="Radio", master_comp_attack=10, master_comp_release=200,
                                master_sat_on=True, master_sat_drive=10)),
    ("Streaming platform", _preset("-14 LUFS like the big platforms, dynamics kept", trim=1.5,
                                   master_low_cut=True, master_high_cut=True,
                                   master_agc_on=True, master_agc_target=-14, master_agc_range=9, master_agc_speed="slow",
                                   **_GENTLE_1, master_comp_thr=-18.0, master_comp_ratio=1.5, master_comp_attack=30,
                                   master_comp_release=300, master_comp_makeup=0.0)),
    ("Multipurpose", _preset("safe for a mixed playlist", trim=2,
                             master_low_cut=True, master_high_cut=True, master_mono_bass=True, master_mono_hz=120,
                             master_deess_on=True, master_deess_thr=-26,
                             master_agc_on=True, master_agc_target=-14, master_agc_range=6, master_agc_speed="medium",
                             master_comp_bands=3, master_mb="Gentle", master_comp_attack=15, master_comp_release=250)),
))


def preset_settings(name):
    """All the master_* settings of a chain preset (Master DSP turned on), None if unknown."""
    p = CHAIN_PRESETS.get(name)
    return None if p is None else dict(p[1], master_on=True, master_preset=name)


def _biquad(kind, f, gain_db=0.0, q=0.707):
    """RBJ cookbook coefficients (b, a)."""
    w0 = 2 * np.pi * f / SR
    c, s = np.cos(w0), np.sin(w0)
    A = 10 ** (gain_db / 40)
    if kind == "pk":
        al = s / (2 * q)
        return (1 + al * A, -2 * c, 1 - al * A), (1 + al / A, -2 * c, 1 - al / A)
    if kind in ("ls", "hs"):
        al = s / 2 * np.sqrt(2)  # shelf slope 1
        sa = 2 * np.sqrt(A) * al
        if kind == "ls":
            return ((A * ((A + 1) - (A - 1) * c + sa), 2 * A * ((A - 1) - (A + 1) * c), A * ((A + 1) - (A - 1) * c - sa)),
                    ((A + 1) + (A - 1) * c + sa, -2 * ((A - 1) + (A + 1) * c), (A + 1) + (A - 1) * c - sa))
        return ((A * ((A + 1) + (A - 1) * c + sa), -2 * A * ((A - 1) + (A + 1) * c), A * ((A + 1) + (A - 1) * c - sa)),
                ((A + 1) - (A - 1) * c + sa, 2 * ((A - 1) - (A + 1) * c), (A + 1) - (A - 1) * c - sa))
    al = s / (2 * q)
    if kind == "hp":
        return ((1 + c) / 2, -(1 + c), (1 + c) / 2), (1 + al, -2 * c, 1 - al)
    return ((1 - c) / 2, 1 - c, (1 - c) / 2), (1 + al, -2 * c, 1 - al)  # lp


def _stages(low_cut, high_cut, gains):
    st = []
    if low_cut:  # 4th order Butterworth, 24 dB/oct
        st += [_biquad("hp", LOW_CUT_HZ, q=0.5412), _biquad("hp", LOW_CUT_HZ, q=1.3066)]
    if high_cut:
        st += [_biquad("lp", HIGH_CUT_HZ, q=0.5412), _biquad("lp", HIGH_CUT_HZ, q=1.3066)]
    for (f, kind), g in zip(EQ_BANDS, gains or ()):
        if abs(g) > 0.01:
            st.append(_biquad(kind, f, g, q=1.0))
    return st


def response_db(freqs, low_cut, high_cut, gains):
    """dB of the whole filter + EQ at these frequencies (for the curve in the GUI)."""
    z = np.exp(-1j * 2 * np.pi * np.asarray(freqs, dtype=float) / SR)
    h = np.ones(len(z))
    for b, a in _stages(low_cut, high_cut, gains):
        h = h * np.abs((b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z))
    return 20 * np.log10(np.maximum(h, 1e-6))


def _magnitude(st):
    n = DESIGN_N
    z = np.exp(-1j * 2 * np.pi * np.arange(n // 2 + 1) / n)
    h = np.ones(len(z))
    for b, a in st:
        h = h * np.abs((b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z))
    return h


def design_fir(low_cut, high_cut, gains, mono_hz=None):
    """Minimum phase FIRs (no pre-echo, little delay) for mid and side, TAPS x 2; None = nothing to do.
    mono_hz: the side also loses what is under it (bass in mono)."""
    st = _stages(low_cut, high_cut, gains)
    if not st and not mono_hz:
        return None
    side = st + ([_biquad("hp", mono_hz, q=0.5412), _biquad("hp", mono_hz, q=1.3066)] if mono_hz else [])
    return np.stack([_minphase(_magnitude(st)), _minphase(_magnitude(side))], 1)


def _minphase(h):
    n = DESIGN_N
    cep = np.fft.irfft(np.log(np.maximum(h, 1e-6)), n)
    cep[1:n // 2] *= 2
    cep[n // 2 + 1:] = 0
    imp = np.fft.irfft(np.exp(np.fft.rfft(cep)), n)[:TAPS]
    fade = TAPS // 8
    imp[-fade:] *= 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, fade))
    return imp


class FIR:
    """Overlap-save convolution, stereo; a new filter fades in over one frame."""

    def __init__(self):
        self.hist = None
        self.imp = None  # impulse in use, None = bypass
        self._spec = {}  # fft size -> spectrum of imp
        self._next = False  # (impulse,) waiting for the next frame
        self._lock = threading.Lock()

    def set(self, imp):
        with self._lock:
            self._next = (imp,)

    def pending(self):
        return self._next is not False

    def _run(self, x_ext, imp, n, L):
        if imp is None:
            return x_ext[-n:]
        key = (id(imp), L)
        spec = self._spec.get(key)
        if spec is None:
            spec = np.fft.rfft(imp, L, axis=0)  # one filter per column (mid, side)
            self._spec = {key: spec}
        y = np.fft.irfft(np.fft.rfft(x_ext, L, axis=0) * spec, L, axis=0)
        return y[TAPS - 1:TAPS - 1 + n]

    def process(self, x):
        n = x.shape[0]
        if self.hist is None or self.hist.shape[1] != x.shape[1]:
            self.hist = np.zeros((TAPS - 1, x.shape[1]))
        with self._lock:
            nxt, self._next = self._next, False
        old = self.imp
        if nxt is not False and nxt[0] is None and old is None:
            nxt = False
        if old is None and nxt is False:
            self.hist = np.concatenate((self.hist, x))[-(TAPS - 1):]
            return x
        x_ext = np.concatenate((self.hist, x))
        self.hist = x_ext[-(TAPS - 1):]
        L = 1 << int(np.ceil(np.log2(x_ext.shape[0])))
        y = self._run(x_ext, old, n, L)
        if nxt is not False:
            new = nxt[0]
            y2 = self._run(x_ext, new, n, L) if new is not None else x
            t = (np.arange(n) / n)[:, None]
            y = y * (1 - t) + y2 * t
            self.imp = new
            self._spec = {}
        return y


def lowpass_linear(fc, taps):
    """Windowed sinc (Blackman), gain 1 at 0 Hz, linear phase: delay (taps - 1) / 2."""
    k = np.arange(taps) - (taps - 1) / 2
    h = np.sinc(2 * fc / SR * k) * np.blackman(taps)
    return h / h.sum()


class Split:
    """Linear phase low passes on a stream: (delayed input, [low pass outputs]), the same delay for all."""

    def __init__(self, cuts, taps):
        self.taps = taps
        self.imps = [lowpass_linear(f, taps) for f in cuts]
        self.hist = None
        self._spec = {}

    def process(self, x):
        n, t = x.shape[0], self.taps
        if self.hist is None or self.hist.shape[1] != x.shape[1]:
            self.hist = np.zeros((t - 1, x.shape[1]))
        x_ext = np.concatenate((self.hist, x))
        self.hist = x_ext[-(t - 1):]
        L = 1 << int(np.ceil(np.log2(x_ext.shape[0])))
        spec = self._spec.get(L)
        if spec is None:
            spec = self._spec[L] = [np.fft.rfft(h, L)[:, None] for h in self.imps]
        X = np.fft.rfft(x_ext, L, axis=0)
        lows = [np.fft.irfft(X * h, L, axis=0)[t - 1:t - 1 + n] for h in spec]
        d = (t - 1) // 2
        return x_ext[t - 1 - d:t - 1 - d + n], lows

    def feed(self, x):
        """Off: only the history, so turning on has no hole."""
        t = self.taps
        if self.hist is None or self.hist.shape[1] != x.shape[1]:
            self.hist = np.zeros((t - 1, x.shape[1]))
        self.hist = np.concatenate((self.hist, x))[-(t - 1):]


def _ramp(a, b, n):
    return np.full(n, a) if a == b else np.linspace(a, b, n, endpoint=False)


class DeEsser:
    """Highs above 4.5 kHz pulled down while they are over the threshold (sibilants), the rest untouched."""

    def __init__(self):
        self.split = Split((DEESS_HZ,), DEESS_TAPS)
        self.thr = -30.0
        self.g = 0.0
        self.reduction_db = 0.0

    def process(self, x):
        dly, (lo,) = self.split.process(x)
        hi = dly - lo
        n = x.shape[0]
        nb = n // BLOCK
        if nb == 0:
            return lo + hi * 10 ** (self.g / 20)
        ms = np.mean(hi[:nb * BLOCK].reshape(nb, BLOCK, -1) ** 2, axis=(1, 2))
        over = 10 * np.log10(np.maximum(ms, 1e-12)) + 3.01 - self.thr
        tgt = -np.clip(over * 0.75, 0, DEESS_MAX)  # 4:1 over the threshold
        rel = np.exp(-BLOCK / (SR * 0.06))
        g, out = self.g, np.empty(nb)
        for i, t in enumerate(tgt):
            g = t if t < g else t + (g - t) * rel
            out[i] = g
        starts = np.concatenate(([self.g], out[:-1]))
        curve = (starts[:, None] + (out - starts)[:, None] * (np.arange(BLOCK) / BLOCK)[None, :]).ravel()
        if n > curve.size:
            curve = np.concatenate((curve, np.full(n - curve.size, out[-1])))
        self.g = float(out[-1])
        self.reduction_db = float(-out.min())
        return lo + hi * (10 ** (curve / 20))[:, None]

    def feed(self, x):
        self.split.feed(x)
        self.g, self.reduction_db = 0.0, 0.0


class MultiBand:
    """3 bands (crossovers 150 Hz, 3 kHz), a compressor each, summed back."""

    def __init__(self):
        self.split = Split(MB_CROSS, SPLIT_TAPS)
        self.comps = [Compressor() for _ in MB_NAMES]

    def set(self, thr, ratio, gain, attack, release):
        for c, t, r, g, k in zip(self.comps, thr, ratio, gain, MB_TIME):
            c.thr, c.ratio, c.makeup = t, r, g
            c.attack, c.release = attack * k, release * k

    def process(self, x):
        dly, (l1, l2) = self.split.process(x)
        bands = (l1, l2 - l1, dly - l2)
        return sum(c.process(b) for c, b in zip(self.comps, bands))

    def feed(self, x):
        self.split.feed(x)
        for c in self.comps:
            c.g, c.reduction_db = 0.0, 0.0

    @property
    def reduction(self):
        return [c.reduction_db for c in self.comps]


class Leveler:
    """Slow AGC on the loudness of the last 3 s: brings what is on air to the target, holds in the pauses."""

    def __init__(self):
        self.target = -16.0
        self.range_db = 9.0
        self.speed = "medium"
        self.gain_db = 0.0
        self.loud = None  # short-term LUFS before the leveler
        self._pow = deque()
        self._win = 0.0
        self._held = 0

    def process(self, x):
        n = x.shape[0]
        p = bpmdet.k_power(x)
        lf = bpmdet.lufs_of(p)
        # pauses and fades stay out of the measure: the gain holds instead of climbing
        quiet = lf is None or lf < AGC_GATE_LUFS
        if not quiet and self.loud is not None and lf < self.loud - AGC_REL_GATE:
            self._held += n
            quiet = self._held < AGC_REL_HOLD_S * SR  # quieter for this long = a quiet track: measured from here
            if not quiet:
                self._pow.clear()
                self._win = 0.0
        if not quiet:
            self._held = 0
            self._pow.append((n, p))
            self._win += n
            while self._win - self._pow[0][0] >= AGC_WINDOW_S * SR:
                self._win -= self._pow.popleft()[0]
            self.loud = bpmdet.lufs_of(sum(m * q for m, q in self._pow) / self._win)
        g0 = self.gain_db
        if not quiet and self.loud is not None:
            want = max(-self.range_db, min(self.range_db, self.target - self.loud))
            up, down = AGC_SPEEDS.get(self.speed, AGC_SPEEDS["medium"])
            dt = n / SR
            if want > g0:
                if lf >= self.loud - AGC_UP_GATE:  # going down (a fade): no raise
                    self.gain_db = min(want, g0 + up * dt)
            else:
                self.gain_db = max(want, g0 - down * dt)
        a, b = 10 ** (g0 / 20), 10 ** (self.gain_db / 20)
        if a == b:
            return x * a
        return x * np.linspace(a, b, n, endpoint=False)[:, None]

    def reset(self):
        self._pow.clear()
        self._win = 0.0
        self._held = 0
        self.gain_db = 0.0
        self.loud = None


class Compressor:
    """Feed-forward, stereo linked, RMS of 5 ms blocks, soft knee."""

    def __init__(self):
        self.thr, self.ratio, self.attack, self.release, self.makeup = COMP_PRESETS["Radio"]
        self.g = 0.0  # dB, <= 0
        self.reduction_db = 0.0

    def process(self, x):
        n = x.shape[0]
        nb = n // BLOCK
        if nb == 0:
            return x * 10 ** ((self.g + self.makeup) / 20)
        ms = np.mean(x[:nb * BLOCK].reshape(nb, BLOCK, -1) ** 2, axis=(1, 2))
        lvl = 10 * np.log10(np.maximum(ms, 1e-12)) + 3.01  # RMS of a sine = its peak - 3 dB: read as peak dBFS
        over = lvl - self.thr
        k = COMP_KNEE
        slope = 1 / max(1.0, self.ratio) - 1
        tgt = np.where(2 * over < -k, 0.0, np.where(2 * np.abs(over) <= k, slope * (over + k / 2) ** 2 / (2 * k), slope * over))
        att = np.exp(-BLOCK / (SR * max(0.5, self.attack) / 1000))
        rel = np.exp(-BLOCK / (SR * max(5, self.release) / 1000))
        g = self.g
        out = np.empty(nb)
        for i, t in enumerate(tgt):
            g = t + (g - t) * (att if t < g else rel)
            out[i] = g
        starts = np.concatenate(([self.g], out[:-1]))
        frac = np.arange(BLOCK) / BLOCK
        curve = (starts[:, None] + (out - starts)[:, None] * frac[None, :]).ravel()
        if n > curve.size:
            curve = np.concatenate((curve, np.full(n - curve.size, out[-1])))
        self.g = float(out[-1])
        self.reduction_db = float(-out.min())
        return x * (10 ** ((curve + self.makeup) / 20))[:, None]


class Saturator:
    """tanh soft clip: quiet parts as they are, peaks rounded (odd harmonics)."""

    def __init__(self):
        self.drive = 30

    def process(self, x):
        k = 0.2 + 2.3 * max(0, min(100, self.drive)) / 100
        return np.tanh(k * x) / k


class Master:
    """The chain, set from the settings (master_* keys). process() runs in the audio thread."""

    def __init__(self):
        self.fir = FIR()
        self.agc = Leveler()
        self.comp = Compressor()
        self._mb = None
        self._deess = None  # made when first used, let go with the master off
        self.sat = Saturator()
        self.filters_on = False
        self.agc_on = self.comp_on = self.sat_on = self.deess_on = False
        self.bands = 1
        self.width = 1.0
        self._width_now = 1.0
        self._mb_was = self._de_was = False
        self.on = True
        self._on_now = True  # what the last frame did: a change fades over one frame
        self.ms = 0.0  # processing time per frame (smoothed)
        self._fir_key = None
        self._design_lock = threading.Lock()

    @property
    def mb(self):
        if self._mb is None:
            self._mb = MultiBand()
            self._mb.set(*self.mb_cfg, self.comp.attack, self.comp.release)
        return self._mb

    @property
    def deess(self):
        if self._deess is None:
            self._deess = DeEsser()
            self._deess.thr = self._deess_thr
        return self._deess

    def release(self):
        """Master off: buffers and filters let go (made again when it comes back)."""
        self._mb = self._deess = None
        self.fir.hist, self.fir._spec = None, {}
        self.agc.reset()
        self.comp.g, self.comp.reduction_db = 0.0, 0.0
        self._mb_was = self._de_was = False
        self._width_now = self.width

    @property
    def active(self):
        if self.on != self._on_now:
            return True
        if not self.on:
            return False
        return (self.filters_on or self.agc_on or self.comp_on or self.sat_on or self.deess_on or self.fir.imp is not None
                or self.width != 1.0 or self._width_now != 1.0 or self._mb_was or self._de_was)

    def configure(self, s):
        g = s.get
        eq = [max(-EQ_RANGE, min(EQ_RANGE, float(v))) for v in (g("master_eq_gains") or [])][:len(EQ_BANDS)]
        eq += [0.0] * (len(EQ_BANDS) - len(eq))
        mono = int(max(MONO_HZ[0], min(MONO_HZ[1], g("master_mono_hz", 120)))) if g("master_mono_bass") else None
        key = (bool(g("master_low_cut")), bool(g("master_high_cut")), tuple(eq) if g("master_eq_on") else None, mono)
        if key != self._fir_key:
            self._fir_key = key
            # ~20 ms of numpy: not in the caller's thread (GUI, ctl); the newest change wins
            threading.Thread(target=self._design, args=(key,), daemon=True).start()
        self.filters_on = bool(key[0] or key[1] or key[2] or key[3])
        self.width = max(0, min(200, int(g("master_width", 100)))) / 100
        self.deess_on = bool(g("master_deess_on"))
        self._deess_thr = float(max(-50, min(-10, g("master_deess_thr", -30))))
        if self._deess is not None:
            self._deess.thr = self._deess_thr
        self.bands = 3 if int(g("master_comp_bands", 1) or 1) == 3 else 1
        mb = [list(g(k) or d) + list(d)[len(g(k) or d):] for k, d in
              (("master_mb_thr", DEFAULTS["master_mb_thr"]), ("master_mb_ratio", DEFAULTS["master_mb_ratio"]),
               ("master_mb_gain", DEFAULTS["master_mb_gain"]))]
        self.mb_cfg = ([max(-48, min(0, float(v))) for v in mb[0][:3]], [max(1, min(20, float(v))) for v in mb[1][:3]],
                       [max(-6, min(18, float(v))) for v in mb[2][:3]])
        if bool(g("master_agc_on")) and not self.agc_on:
            self.agc.reset()
        self.agc_on = bool(g("master_agc_on"))
        self.agc.target = float(max(-24, min(-8, g("master_agc_target", -16))))
        self.agc.range_db = float(max(1, min(18, g("master_agc_range", 9))))
        self.agc.speed = g("master_agc_speed") if g("master_agc_speed") in AGC_SPEEDS else "medium"
        self.comp_on = bool(g("master_comp_on"))
        c = self.comp
        c.thr = float(max(-48, min(0, g("master_comp_thr", -22))))
        c.ratio = float(max(1, min(20, g("master_comp_ratio", 3))))
        c.attack = float(max(0.5, min(200, g("master_comp_attack", 10))))
        c.release = float(max(10, min(2000, g("master_comp_release", 200))))
        c.makeup = float(max(-6, min(18, g("master_comp_makeup", 4))))
        if not self.comp_on:
            c.g, c.reduction_db = 0.0, 0.0
        if self._mb is not None:
            self._mb.set(*self.mb_cfg, c.attack, c.release)
        self.on = bool(g("master_on", True))
        self.sat_on = bool(g("master_sat_on"))
        self.sat.drive = int(max(0, min(100, g("master_sat_drive", 30))))

    def _design(self, key):
        with self._design_lock:
            if key == self._fir_key:
                imp = design_fir(*key)
                if key == self._fir_key:
                    self.fir.set(imp)

    def process(self, x):
        if self.on != self._on_now:  # Master DSP switched: one frame from one to the other
            self._on_now = self.on
            y = self._chain(x)
            t = (np.arange(len(x)) / len(x))[:, None]
            if not self.on:
                self.release()
                return y * (1 - t) + x * t
            return x * (1 - t) + y * t
        return self._chain(x)

    def _chain(self, x):
        t0 = time.perf_counter()
        x = self._mid_side(x)
        if self.agc_on:
            x = self.agc.process(x)
        x = self._switch(x, "deess", self.deess_on, "_de_was")
        mb = self.comp_on and self.bands == 3
        if self.comp_on and not mb:
            x = self.comp.process(x)
        x = self._switch(x, "mb", mb, "_mb_was")
        if self.sat_on:
            x = self.sat.process(x)
        self.ms = self.ms * 0.9 + (time.perf_counter() - t0) * 100
        return x

    def _mid_side(self, x):
        """Filters + EQ on mid and side (the side may lose its bass), then the width."""
        w0, w1 = self._width_now, self.width
        if x.shape[1] != 2 or (self.fir.imp is None and not self.fir.pending() and w0 == w1 == 1.0):
            self.fir.process(np.stack([x.mean(1), (x[:, 0] - x[:, 1]) / 2], 1) if x.shape[1] == 2 else x)  # keeps the history
            return x
        ms = np.stack([(x[:, 0] + x[:, 1]) / 2, (x[:, 0] - x[:, 1]) / 2], 1)
        ms = self.fir.process(ms)
        side = ms[:, 1] * _ramp(w0, w1, len(ms))
        self._width_now = w1
        return np.stack([ms[:, 0] + side, ms[:, 0] - side], 1)

    def _switch(self, x, name, on, was):
        """A stage with a delay (linear phase bands): fades in and out over one frame, its history fed once made."""
        before = getattr(self, was)
        setattr(self, was, on)
        if not on and not before:
            stage = getattr(self, "_" + name)
            if stage is not None:
                stage.feed(x)
            return x
        y = getattr(self, name).process(x)
        if on == before:
            return y
        t = (np.arange(len(x)) / len(x))[:, None]
        return y * t + x * (1 - t) if on else x * t + y * (1 - t)

    def state(self):
        if not self.on:
            return {"ms": 0.0, "off": True}
        mb = self.comp_on and self.bands == 3
        return {"agc_db": self.agc.gain_db if self.agc_on else None, "agc_in": self.agc.loud if self.agc_on else None,
                "comp_db": self.comp.reduction_db if self.comp_on and not mb else None,
                "mb_db": self._mb.reduction if mb and self._mb else None,
                "deess_db": self._deess.reduction_db if self.deess_on and self._deess else None, "ms": self.ms}
