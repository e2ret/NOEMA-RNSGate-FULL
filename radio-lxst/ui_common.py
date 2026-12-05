# Shared look for the radio-lxst server and client windows.

import tkinter as tk
from tkinter import ttk

BG = "#202028"
PANEL = "#2b2b35"
EDGE = "#4b4b5c"
TEXT = "#d6d6e0"
DIM = "#8a8a9a"
LCD_BG = "#050805"
LCD = "#2cff4a"
LCD_DIM = "#145a1e"
RED = "#ff3b30"
AMBER = "#ffb020"
CYAN = "#8be3ff"
VIOLET = "#b48cff"
# named Tk fonts, created by apply_style() from what the system has (Windows, Linux, macOS)
UI_FONT = "RadioUi"
TITLE_FONT = "RadioTitle"
LCD_FONT = "RadioLcd"
LCD_BIG = "RadioLcdBig"
LCD_BOLD = "RadioLcdBold"
LCD_SMALL = "RadioLcdSmall"
LOG_FONT = "RadioLog"
MONO_FAMILIES = ("Consolas", "DejaVu Sans Mono", "Liberation Mono", "Noto Sans Mono", "Menlo", "Courier New")
UI_FAMILIES = ("Tahoma", "Segoe UI", "DejaVu Sans", "Noto Sans", "Liberation Sans", "Helvetica")
_FONTS = []
ACTIVE = "#5c5c70"  # button under the mouse
VU_OFF = "#0d1a0d"  # unlit meter segment
BOLD = False        # every font bold (the heavier themes)
SNOW = False        # snow falling on the display (XMAS)

# themes: colours and fonts; apply_theme() sets them, the windows then rebuild or restart
THEMES = {
    "Classic": {},
    "Dark": dict(BG="#121214", PANEL="#1c1c20", EDGE="#38383f", TEXT="#ececf0", DIM="#8e8e98",
                 LCD_BG="#0a0a0c", LCD="#e8e8ee", LCD_DIM="#3a3a44", RED="#ff453a", AMBER="#ffb340",
                 CYAN="#64d2ff", VIOLET="#bf8cff", ACTIVE="#4a4a54", VU_OFF="#17171b",
                 UI=("Segoe UI",), MONO=("Consolas",)),
    "Light": dict(BG="#dcdce2", PANEL="#f2f2f5", EDGE="#b8b8c4", TEXT="#1c1c24", DIM="#6a6a78",
                  LCD_BG="#c9d4bf", LCD="#18301a", LCD_DIM="#7d8f75", RED="#c62a22", AMBER="#a86400",
                  CYAN="#00668f", VIOLET="#5a34b0", ACTIVE="#cfcfd8", VU_OFF="#b5c1ab",
                  UI=("Segoe UI",), MONO=("Consolas",)),
    "Amber": dict(BG="#1a130c", PANEL="#241a10", EDGE="#4d3820", TEXT="#f2dcbc", DIM="#a88a68",
                  LCD_BG="#0e0904", LCD="#ffb000", LCD_DIM="#7a5410", RED="#ff5a36", AMBER="#ffe08a",
                  CYAN="#ffd27a", VIOLET="#e6a8ff", ACTIVE="#634a2c", VU_OFF="#21170a",
                  UI=("Tahoma",), MONO=("Lucida Console",), BOLD=True),
    "Blue Night": dict(BG="#0c1322", PANEL="#121b2e", EDGE="#283858", TEXT="#d6e0ff", DIM="#7987ad",
                       LCD_BG="#040914", LCD="#5ec8ff", LCD_DIM="#1f5a85", RED="#ff4f6a", AMBER="#ffc861",
                       CYAN="#9be7ff", VIOLET="#b9a2ff", ACTIVE="#34486e", VU_OFF="#0b1628",
                       UI=("Bahnschrift",), MONO=("Consolas",), BOLD=True),
    "Synthwave": dict(BG="#1a0f2e", PANEL="#241640", EDGE="#4a2d7a", TEXT="#f0e0ff", DIM="#9a85c0",
                      LCD_BG="#0d0618", LCD="#ff4fd8", LCD_DIM="#7a3a92", RED="#ff3d6e", AMBER="#ffb86b",
                      CYAN="#3df5ff", VIOLET="#c77dff", ACTIVE="#5c3a92", VU_OFF="#1d0f30",
                      UI=("Bahnschrift",), MONO=("Consolas",), BOLD=True),
    "On Air Red": dict(BG="#140808", PANEL="#1e0d0d", EDGE="#4a1c1c", TEXT="#f5dede", DIM="#a07a7a",
                       LCD_BG="#0a0303", LCD="#ff3b30", LCD_DIM="#7e2a24", RED="#fff0e0", AMBER="#ffb347",
                       CYAN="#ff9f8f", VIOLET="#e08aff", ACTIVE="#5e2424", VU_OFF="#1c0606",
                       UI=("Bahnschrift",), MONO=("Consolas",), BOLD=True),
    "Nord": dict(BG="#2e3440", PANEL="#3b4252", EDGE="#4c566a", TEXT="#eceff4", DIM="#a3acbf",
                 LCD_BG="#242933", LCD="#88c0d0", LCD_DIM="#56707f", RED="#bf616a", AMBER="#ebcb8b",
                 CYAN="#8fbcbb", VIOLET="#b48ead", ACTIVE="#5e6a82", VU_OFF="#2c323d",
                 UI=("Segoe UI",), MONO=("Consolas",)),
    "Sepia": dict(BG="#d9ccb2", PANEL="#f1e7d0", EDGE="#b8a684", TEXT="#3b2a1a", DIM="#7d6a52",
                  LCD_BG="#e6d9bb", LCD="#5a3a1a", LCD_DIM="#9c8562", RED="#a3301f", AMBER="#9a5a00",
                  CYAN="#2f5f6a", VIOLET="#6a3f7a", ACTIVE="#cdbd98", VU_OFF="#d3c4a2",
                  UI=("Georgia",), MONO=("Courier New",), BOLD=True),
    "Matrix": dict(BG="#000000", PANEL="#050a05", EDGE="#0f3d14", TEXT="#9dff9d", DIM="#4a9a52",
                   LCD_BG="#000000", LCD="#00ff41", LCD_DIM="#167a2c", RED="#ff2a2a", AMBER="#c8ff00",
                   CYAN="#6dffb0", VIOLET="#8dff6d", ACTIVE="#1a5c24", VU_OFF="#031206",
                   UI=("Segoe UI",), MONO=("Consolas",), BOLD=True),
    "High Contrast": dict(BG="#000000", PANEL="#000000", EDGE="#3a3a3a", TEXT="#ffffff", DIM="#d0d0d0",
                          LCD_BG="#000000", LCD="#ffff00", LCD_DIM="#8c8c00", RED="#ff4040", AMBER="#ffa500",
                          CYAN="#00ffff", VIOLET="#ff80ff", ACTIVE="#5a5a5a", VU_OFF="#1a1a1a",
                          UI=("Segoe UI",), MONO=("Consolas",), BOLD=True),
    "Ocean": dict(BG="#0a1c22", PANEL="#0f2830", EDGE="#1f4a55", TEXT="#d4f1f4", DIM="#7fa9b0",
                  LCD_BG="#04131a", LCD="#2ee6c8", LCD_DIM="#1f7a70", RED="#ff5c5c", AMBER="#ffcf5c",
                  CYAN="#7fe8ff", VIOLET="#a99cff", ACTIVE="#2a6270", VU_OFF="#0a2028",
                  UI=("Segoe UI",), MONO=("Consolas",)),
    "Sunset": dict(BG="#2a1426", PANEL="#351a30", EDGE="#6a3352", TEXT="#ffe6d6", DIM="#c09aa8",
                   LCD_BG="#1a0a16", LCD="#ff9e5e", LCD_DIM="#8f5046", RED="#ff4f6d", AMBER="#ffd36e",
                   CYAN="#ffb4a2", VIOLET="#e29bff", ACTIVE="#7d3d60", VU_OFF="#2a1222",
                   UI=("Bahnschrift",), MONO=("Consolas",), BOLD=True),
    "8-bit Blue": dict(BG="#40318d", PANEL="#352879", EDGE="#6c5eb5", TEXT="#e2deff", DIM="#a59be6",
                       LCD_BG="#2a2070", LCD="#b0a9ff", LCD_DIM="#6a5fc4", RED="#ff7777", AMBER="#eeee77",
                       CYAN="#aaffee", VIOLET="#cc88ff", ACTIVE="#7c70da", VU_OFF="#33287e",
                       UI=("Segoe UI",), MONO=("Lucida Console",), BOLD=True),
    "Ice": dict(BG="#dfe9f0", PANEL="#f4f8fb", EDGE="#b4c6d4", TEXT="#16222c", DIM="#5d7385",
                LCD_BG="#cfe2ee", LCD="#0d3a5c", LCD_DIM="#6f8fa6", RED="#c8323c", AMBER="#a65e00",
                CYAN="#006b8f", VIOLET="#5b3fb0", ACTIVE="#c9d8e4", VU_OFF="#b9cfdd",
                UI=("Segoe UI",), MONO=("Consolas",)),
    "Forest": dict(BG="#13201a", PANEL="#1a2b22", EDGE="#34503f", TEXT="#e2efe4", DIM="#8faa96",
                   LCD_BG="#08120c", LCD="#a8d8a0", LCD_DIM="#3f6a44", RED="#e8603a", AMBER="#e6c35c",
                   CYAN="#9ad6c0", VIOLET="#c3a6e0", ACTIVE="#3d5f4a", VU_OFF="#0e1d13",
                   UI=("Segoe UI",), MONO=("Consolas",)),
    "Pocket Green": dict(BG="#c4cfa1", PANEL="#d6dfb5", EDGE="#8b9a5b", TEXT="#0f380f", DIM="#4d6b2a",
                         LCD_BG="#9bbc0f", LCD="#0f380f", LCD_DIM="#4f7a1f", RED="#8a1c1c", AMBER="#5a4a00",
                         CYAN="#1f4f4f", VIOLET="#4a2a6a", ACTIVE="#b5c290", VU_OFF="#8bac0f",
                         UI=("Segoe UI",), MONO=("Consolas",), BOLD=True),
    "Cyberpunk": dict(BG="#0b0d12", PANEL="#12161f", EDGE="#b0002a", TEXT="#f0fbff", DIM="#5fd7e6",
                      LCD_BG="#06080c", LCD="#fcee0a", LCD_DIM="#6b6410", RED="#ffffff", AMBER="#ffd000",
                      CYAN="#00f0ff", VIOLET="#ff7ae0", ACTIVE="#e0103f", VU_OFF="#14140a",
                      UI=("Bahnschrift",), MONO=("Consolas",), BOLD=True),
    "Mint": dict(BG="#d6e8e0", PANEL="#eef7f3", EDGE="#a9c9bc", TEXT="#13261f", DIM="#5a7a6d",
                 LCD_BG="#c4e3d6", LCD="#0b4a3e", LCD_DIM="#6f9e90", RED="#c0392b", AMBER="#9a6200",
                 CYAN="#006f7a", VIOLET="#5a3fa8", ACTIVE="#c5ddd3", VU_OFF="#b0d3c5",
                 UI=("Segoe UI",), MONO=("Consolas",)),
    "XMAS": dict(BG="#0e3b24", PANEL="#124a2d", EDGE="#9e1020", TEXT="#fffaf0", DIM="#cfe3d2",
                 LCD_BG="#06200f", LCD="#ffd54a", LCD_DIM="#7a6a2a", RED="#ffffff", AMBER="#ffe9a8",
                 CYAN="#bfe9ff", VIOLET="#ffc2d6", ACTIVE="#d9283a", VU_OFF="#0b2c18",
                 UI=("Georgia",), MONO=("Consolas",), BOLD=True, SNOW=True),
}
THEME = "Classic"
_BASE = {k: globals()[k] for k in ("BG", "PANEL", "EDGE", "TEXT", "DIM", "LCD_BG", "LCD", "LCD_DIM", "RED", "AMBER",
                                   "CYAN", "VIOLET", "ACTIVE", "VU_OFF", "BOLD", "SNOW", "UI_FAMILIES", "MONO_FAMILIES")}


def theme_from(settings_path):
    """The theme name saved in a settings file, Classic if none or unknown."""
    try:
        import json
        with open(settings_path, encoding="utf-8") as f:
            name = json.load(f).get("theme", "Classic")
    except Exception:
        return "Classic"
    return name if name in THEMES else "Classic"


def apply_theme(name):
    """Before the windows' modules import the colours: they take them by name."""
    global THEME, UI_FAMILIES, MONO_FAMILIES
    t = THEMES.get(name)
    if t is None:
        return
    THEME = name
    g = globals()
    g.update(_BASE)  # from Classic each time: the theme can change while running
    for k, v in t.items():
        if k == "UI":
            UI_FAMILIES = v + UI_FAMILIES
        elif k == "MONO":
            MONO_FAMILIES = v + MONO_FAMILIES
        else:
            g[k] = v


UI_SIZES = ("Auto", "100%", "125%", "150%", "175%", "200%")
UI_SIZE = "100%"     # the app sets it from its settings before apply_style
SCALE = 1.0          # from UI_SIZE: fonts, list rows and the display grow by it
_SYS_SCALING = None  # Tk's own scaling at the first start (the screen's DPI), for Auto


def ui_size_from(value):
    return value if value in UI_SIZES else "100%"


def _set_scale(root):
    global SCALE, _SYS_SCALING
    if _SYS_SCALING is None:
        _SYS_SCALING = float(root.tk.call("tk", "scaling"))
    if UI_SIZE == "Auto":  # the desktop's scale, in steps of 25%
        s = round(_SYS_SCALING / (96 / 72) * 4) / 4
    else:
        try:
            s = int(str(UI_SIZE).rstrip("%")) / 100
        except ValueError:
            s = 1.0
    SCALE = max(1.0, min(2.0, s))
    # the layout is in pixels at 100%: points as on a 96 DPI screen times the UI size, or a high DPI
    # desktop (2560x1440 at 125-150%) makes the text bigger than the places drawn for it
    root.tk.call("tk", "scaling", 96 / 72 * SCALE)


def px(n):
    """Pixels at the UI size."""
    return int(round(n * SCALE))


def lcd_size(c, h=179):
    """(w, h) of a display canvas in 100% units: it is drawn at 100% and grown by lcd_scale."""
    w = c.winfo_width()
    hh = c.winfo_height()
    return int(w / SCALE) if w > 1 else 600, int(hh / SCALE) if hh > 1 else h


def lcd_scale(c):
    """After drawing a display at 100%: everything to the UI size (the fonts are already that big)."""
    if SCALE != 1.0:
        c.scale("all", 0, 0, SCALE, SCALE)


def lcd_xy(ev):
    """Mouse position on a display in 100% units."""
    return ev.x / SCALE, ev.y / SCALE


def _fit_size(root, fam, weight, width):
    """Largest pixel size (negative = pixels for Tk) whose 20 zeros are no wider than width."""
    from tkinter import font as tkfont
    for px in range(80, 6, -1):
        if tkfont.Font(root, family=fam, size=-px, weight=weight).measure("0" * 20) <= width:
            return -px
    return -7


def _make_fonts(root):
    from tkinter import font as tkfont
    _set_scale(root)
    for name in tkfont.names(root):  # fonts made before (Tk's own): size again with the new scaling
        try:
            f = tkfont.nametofont(name, root)
            f.configure(size=f.cget("size"))
        except tk.TclError:
            pass
    have = set(tkfont.families(root))
    mono = next((f for f in MONO_FAMILIES if f in have), tkfont.nametofont("TkFixedFont").actual("family"))
    ui = next((f for f in UI_FAMILIES if f in have), tkfont.nametofont("TkDefaultFont").actual("family"))
    ref = next((f for f in _BASE["MONO_FAMILIES"] if f in have), mono)  # the Classic display font here
    _TEXT_W.clear()
    for name, fam, size, weight in ((UI_FONT, ui, 9, "normal"), (TITLE_FONT, ui, 11, "bold"),
                                    (LCD_FONT, mono, 10, "normal"), (LCD_BIG, mono, 15, "bold"),
                                    (LCD_BOLD, mono, 10, "bold"), (LCD_SMALL, mono, 8, "normal"),
                                    (LOG_FONT, mono, 9, "normal")):
        weight = "bold" if BOLD else weight
        if fam == mono and mono != ref:  # wider theme font: same character width as Classic, same layout
            size = _fit_size(root, fam, weight, tkfont.Font(root, family=ref, size=size, weight=weight).measure("0" * 20))
        try:
            # keep a reference: Tk deletes a named font when its Python object is collected
            _FONTS.append(tkfont.Font(root, name=name, family=fam, size=size, weight=weight, exists=False))
        except tk.TclError:
            tkfont.nametofont(name).configure(family=fam, size=size, weight=weight)


def app_id(name):
    """Windows: own taskbar entry and icon instead of python.exe's. Call before the first window."""
    import sys
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"radio-lxst.{name}")
        except Exception:
            pass


def _icon_shapes(kind):
    """Shapes of a button icon in a 0..1 box: ("poly", points) convex, ("line", points, width),
    ("ring", cx, cy, r, width, skip_from_deg, skip_to_deg)."""
    speaker = [("poly", [(0.06, 0.36), (0.26, 0.36), (0.26, 0.64), (0.06, 0.64)]),
               ("poly", [(0.24, 0.36), (0.50, 0.12), (0.50, 0.88), (0.24, 0.64)])]
    return {
        "play": [("poly", [(0.20, 0.10), (0.88, 0.50), (0.20, 0.90)])],
        "stop": [("poly", [(0.16, 0.16), (0.84, 0.16), (0.84, 0.84), (0.16, 0.84)])],
        "next": [("poly", [(0.04, 0.16), (0.42, 0.50), (0.04, 0.84)]),
                 ("poly", [(0.40, 0.16), (0.78, 0.50), (0.40, 0.84)]),
                 ("poly", [(0.80, 0.16), (0.93, 0.16), (0.93, 0.84), (0.80, 0.84)])],
        "random": [("line", [(0.04, 0.26), (0.26, 0.26), (0.60, 0.74), (0.78, 0.74)], 0.10),
                   ("line", [(0.04, 0.74), (0.26, 0.74), (0.60, 0.26), (0.78, 0.26)], 0.10),
                   ("poly", [(0.72, 0.08), (0.97, 0.26), (0.72, 0.44)]),
                   ("poly", [(0.72, 0.56), (0.97, 0.74), (0.72, 0.92)])],
        "mute": speaker + [("ring", 0.50, 0.50, 0.20, 0.09, 50, 310), ("ring", 0.50, 0.50, 0.38, 0.09, 50, 310)],
        "unmute": speaker + [("line", [(0.62, 0.32), (0.94, 0.68)], 0.10), ("line", [(0.62, 0.68), (0.94, 0.32)], 0.10)],
        "restart": [("ring", 0.48, 0.54, 0.34, 0.11, 15, 85),
                    ("poly", [(0.44, 0.04), (0.74, 0.20), (0.44, 0.38)])],
    }[kind]


def _covered(shapes, x, y):
    import math
    for sh in shapes:
        if sh[0] == "poly":
            pts, sign = sh[1], 0
            for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
                c = (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)
                if c:
                    if sign and (c > 0) != (sign > 0):
                        break
                    sign = c
            else:
                return True
        elif sh[0] == "line":
            pts, half = sh[1], sh[2] / 2
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                dx, dy = x2 - x1, y2 - y1
                t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
                if math.hypot(x - x1 - t * dx, y - y1 - t * dy) <= half:
                    return True
        else:
            _, cx, cy, r, w, a0, a1 = sh
            if abs(math.hypot(x - cx, y - cy) - r) <= w / 2:
                a = math.degrees(math.atan2(cy - y, x - cx)) % 360
                if not a0 <= a <= a1:
                    return True
    return False


def button_icon(kind, colour, px=None):
    """Smooth button icon (play stop next random mute unmute restart) in one colour, drawn here (no Pillow):
    4x4 samples per pixel, handed to Tk as a PNG with alpha."""
    import base64
    import struct
    import zlib
    from tkinter import font as tkfont
    if px is None:
        try:
            f = ttk.Style().lookup("TButton", "font") or UI_FONT
            px = tkfont.nametofont(f).metrics("linespace") if isinstance(f, str) and f in tkfont.names() \
                else tkfont.Font(font=f).metrics("linespace")
            px = max(12, min(26, round(px * 0.95)))
        except Exception:
            px = 14
    if len(colour) == 7 and colour.startswith("#"):
        r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    else:
        r, g, b = (v >> 8 for v in tk._default_root.winfo_rgb(colour))
    shapes, n = _icon_shapes(kind), 4
    raw = bytearray()
    for py in range(px):
        raw.append(0)
        for pxx in range(px):
            hit = sum(_covered(shapes, (pxx + (i + 0.5) / n) / px, (py + (j + 0.5) / n) / px)
                      for i in range(n) for j in range(n))
            raw += bytes((r, g, b, round(255 * hit / (n * n))))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", px, px, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b""))
    return tk.PhotoImage(data=base64.b64encode(png))


def button_icons(pairs):
    """{kind: ttk image spec} for (kind, style) pairs: the icon in the style's text colour, grey when disabled
    like the text. Keep the dict: Tk drops images nobody holds."""
    st = ttk.Style()
    off = st.lookup("TButton", "foreground", ["disabled"]) or DIM
    out = {}
    for kind, style in pairs:
        on = st.lookup(f"{style}.TButton", "foreground") or TEXT
        out[kind] = (button_icon(kind, on), "disabled", button_icon(kind, off))
    return out


def set_icon(root, name):
    """Window and taskbar icon from icons/<name>.ico (Windows) and icons/<name>-N.png."""
    import os
    import sys
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
    try:
        if sys.platform == "win32":
            ico = os.path.join(d, f"{name}.ico")
            root.iconbitmap(default=ico)
            for ms in (300, 2000):  # once the frame exists
                root.after(ms, lambda: _win_seticon(root, ico))
        imgs = [tk.PhotoImage(file=os.path.join(d, f"{name}-{n}.png")) for n in (256, 64, 48, 32, 16)]
        root.iconphoto(True, *imgs)
        root._icons = imgs  # Tk drops images without a Python reference
    except Exception:
        pass  # missing files or an old Tk: the default icon stays


def _win_seticon(root, ico):
    """Tk leaves WM_GETICON empty and the taskbar then shows python's icon: set both sizes on the real frame."""
    try:
        import os
        import ctypes
        u = ctypes.windll.user32
        u.LoadImageW.restype = ctypes.c_void_p
        u.SendMessageW.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p)
        hwnd = int(root.wm_frame(), 16)
        for which, metric in ((1, 11), (0, 49)):  # ICON_BIG / SM_CXICON, ICON_SMALL / SM_CXSMICON
            n = u.GetSystemMetrics(metric)
            h = u.LoadImageW(None, ico, 1, n, n, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
            if h:
                u.SendMessageW(hwnd, 0x80, which, h)  # WM_SETICON
        name = os.path.splitext(os.path.basename(ico))[0]
        _win_window_appid(hwnd, f"radio-lxst.{name}")
    except Exception:
        pass


def _win_window_appid(hwnd, appid):
    """App id on the window itself: the process one alone still left the windows grouped under python."""
    import ctypes

    class GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]

    class PKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", ctypes.c_ulong)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                    ("p", ctypes.c_void_p), ("p2", ctypes.c_void_p)]

    def guid(s):
        g = GUID()
        ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(s), ctypes.byref(g))
        return g

    ctypes.windll.ole32.CoInitialize(None)
    store = ctypes.c_void_p()
    if ctypes.windll.shell32.SHGetPropertyStoreForWindow(
            ctypes.c_void_p(hwnd), ctypes.byref(guid("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")), ctypes.byref(store)):
        return
    vt = ctypes.cast(ctypes.cast(store, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(PKEY), ctypes.POINTER(PROPVARIANT))
    set_value, commit = proto(vt[6]), ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vt[7])
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vt[2])
    buf = ctypes.create_unicode_buffer(appid)
    pv = PROPVARIANT(vt=31, p=ctypes.cast(buf, ctypes.c_void_p).value)  # VT_LPWSTR
    set_value(store, ctypes.byref(PKEY(guid("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), 5)), ctypes.byref(pv))
    commit(store)
    release(store)


def stop_children():
    """Before os._exit: RNS stamp workers are forked processes and would keep hashing on every core.
    kill, not terminate: they inherit the SIGTERM handler of RNS and do not stop on it."""
    import multiprocessing
    for p in multiprocessing.active_children():
        p.kill()


def hms(sec):
    sec = int(sec)
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def apply_style(root):
    _make_fonts(root)
    st = ttk.Style(root)
    st.theme_use("clam")
    st.configure(".", background=BG, foreground=TEXT, fieldbackground=PANEL, font=UI_FONT,
                 bordercolor=EDGE, lightcolor=PANEL, darkcolor=BG, troughcolor=BG)
    st.configure("TNotebook", background=BG, borderwidth=0)
    st.configure("TNotebook.Tab", background=PANEL, foreground=DIM, padding=(px(12), px(4)))
    st.map("TNotebook.Tab", background=[("selected", EDGE)], foreground=[("selected", LCD)])
    st.configure("TFrame", background=PANEL)
    st.configure("TLabel", background=PANEL, foreground=TEXT)
    st.configure("Dim.TLabel", background=PANEL, foreground=DIM)
    st.map("TLabel", background=[("disabled", PANEL)], foreground=[("disabled", mix_color(DIM, PANEL, 0.45))])
    st.map("Dim.TLabel", background=[("disabled", PANEL)], foreground=[("disabled", mix_color(DIM, PANEL, 0.45))])
    st.configure("TCheckbutton", background=PANEL, foreground=TEXT)
    st.configure("TRadiobutton", background=PANEL, foreground=TEXT)
    st.map("TCheckbutton", background=[("active", PANEL)], foreground=[("disabled", mix_color(DIM, PANEL, 0.45))])
    st.configure("Bar.TCheckbutton", background=BG, foreground=TEXT)
    st.map("Bar.TCheckbutton", background=[("active", BG)])
    st.map("TRadiobutton", background=[("active", PANEL)])
    for o in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
        st.configure(o, background=EDGE, troughcolor=LCD_BG, bordercolor=EDGE, lightcolor=EDGE,
                     darkcolor=EDGE, arrowcolor=DIM, gripcount=0)
        st.map(o, background=[("pressed", LCD_DIM), ("active", LCD_DIM)],
               arrowcolor=[("pressed", LCD), ("active", LCD)], lightcolor=[("active", LCD_DIM)],
               darkcolor=[("active", LCD_DIM)])
    st.configure("TEntry", fieldbackground=LCD_BG, foreground=LCD, insertcolor=LCD)
    st.configure("TSpinbox", fieldbackground=LCD_BG, foreground=LCD, arrowcolor=TEXT)
    st.configure("TCombobox", fieldbackground=LCD_BG, foreground=LCD, arrowcolor=TEXT,
                 selectbackground=LCD_BG, selectforeground=LCD)
    st.map("TCombobox", fieldbackground=[("readonly", LCD_BG)], foreground=[("readonly", LCD)])
    root.option_add("*TCombobox*Listbox.background", LCD_BG)
    root.option_add("*TCombobox*Listbox.foreground", LCD)
    st.configure("TButton", background=EDGE, foreground=TEXT, padding=(px(10), px(3)))
    st.map("TButton", background=[("active", ACTIVE), ("disabled", PANEL)],
           foreground=[("disabled", DIM)])
    st.configure("TMenubutton", background=EDGE, foreground=TEXT, arrowcolor=TEXT, padding=(px(10), px(3)),
                 anchor="center")
    st.map("TMenubutton", background=[("active", ACTIVE)])
    st.configure("Air.TButton", foreground=LCD)
    st.configure("Stop.TButton", foreground=RED)
    st.configure("Next.TButton", foreground=TEXT)
    st.configure("Mute.TButton", foreground=AMBER)
    st.configure("Restart.TButton", foreground=VIOLET)
    st.configure("MasterOn.TButton", foreground=LCD)
    st.configure("MasterOff.TButton", foreground=DIM)
    st.configure("Treeview", background=LCD_BG, fieldbackground=LCD_BG, foreground=LCD,
                 rowheight=px(20), font=LCD_FONT, borderwidth=0)
    st.configure("Treeview.Heading", background=EDGE, foreground=TEXT, font=UI_FONT)
    st.map("Treeview", background=[("selected", LCD_DIM)])


def volume_scale(parent, var, length=220):
    """dB slider with a 0 dB tick under it; double click goes back to 0 dB."""
    box = tk.Frame(parent, bg=BG)
    sc = tk.Scale(box, from_=-24, to=12, resolution=0.5, orient="horizontal", variable=var,
                  showvalue=0, length=px(length), bg=BG, troughcolor=LCD_BG, activebackground=LCD,
                  highlightthickness=1, highlightbackground=EDGE, highlightcolor=EDGE,
                  bd=0, sliderlength=px(14), width=px(12))  # edge line: the trough shows on black themes too
    sc.pack(fill="x")
    tick = tk.Canvas(box, width=1, height=px(5), bg=BG, highlightthickness=0)
    tick.pack(fill="x")

    def draw(_ev=None):
        tick.delete("all")
        x = sc.coords(0.0)[0]
        tick.create_line(x, 0, x, px(5), fill=LCD, width=px(2))

    def zero(_ev):
        var.set(0.0)
        return "break"  # no trough step from the class binding

    sc.bind("<Configure>", draw)
    sc.bind("<Double-Button-1>", zero)
    tick.bind("<Double-Button-1>", zero)
    return box


VU_MIN_DB = -48.0  # bottom of the meters, linear in dB up to 0 dBFS
VU_TOP = 10        # first meter pixel row
VU_BOTTOM = 100    # last meter pixel row, the L / R labels below it stay above the bottom band
BAND_Y = 118       # line over the bottom band (track row + progress bar), full width
BAND_TEXT_Y = 130  # track row in the band
BAND_SEP_Y = 141   # line between the track row and the bar
BAND_BAR_Y = 153   # progress bar under it (no waveform), its times on the row below
LCD_H = 179        # display height without waveform
PWAVE_EXTRA = 42   # player: waveform row between the track row and the bar, its own line under it


def _vu_geom(c):
    """(bottom y, segments, dB per segment) of the meters."""
    bottom = VU_BOTTOM
    segs = max(16, (bottom - VU_TOP) // 3)
    return bottom, segs, -VU_MIN_DB / segs


def _vu_y(c, db):
    bottom, segs, step = _vu_geom(c)
    return bottom - (max(VU_MIN_DB, min(0.0, db)) - VU_MIN_DB) / step * 3 + 1


def mix_color(a, b, f):
    """a..b at f (0..1), for #rrggbb colours."""
    a, b = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * f):02x}" for x, y in zip(a, b))


def _seg_color(db):
    """Colour of a meter segment that lights from db up."""
    return RED if db >= -3 else AMBER if db >= -9 else LCD


VU_PEAK_HOLD = 1.5   # s the peak line stays
VU_PEAK_FALL = 12.0  # 1.5 dB segments per second after that (18 dB/s)


def draw_vu(c, w, levels, on, ceiling_db=None):
    """Two segmented L/R peak meters at the right edge of an LCD canvas, linear in dB (VU_MIN_DB..0 dBFS),
    as tall as the canvas allows, a peak line per channel, scale numbers lit up to the level now."""
    import math
    import time
    x0, mw = vu_box(c, w)
    bottom, segs, step = _vu_geom(c)
    now = time.monotonic()
    st = getattr(c, "_vu_state", None)
    if st is None:
        st = c._vu_state = {"peak": [0.0, 0.0], "at": [0.0, 0.0], "t": now}
    dt, st["t"] = now - st["t"], now
    thr = [VU_MIN_DB + i * step for i in range(segs)]  # segment i lights above this
    cols = [_seg_color(t) for t in thr]
    top = bottom - (segs - 1) * 3 - 2
    caps = []
    for ch, lbl in enumerate(("L", "R")):
        x = x0 + ch * (mw + 28)  # 28 px scale between the meters
        c.create_text(x + mw / 2, bottom + 10, text=lbl, fill=LCD_DIM, font=LCD_SMALL)
        db = 20 * math.log10(levels[ch]) if on and levels[ch] > 1e-6 else VU_MIN_DB - 1
        lit = max(0, min(segs, math.ceil((db - VU_MIN_DB) / step)))
        c.create_rectangle(x, top, x + mw, bottom, outline="", fill=VU_OFF)
        a = 0
        while a < lit:  # one block per colour zone, the gaps come after
            b = a
            while b < lit and cols[b] == cols[a]:
                b += 1
            c.create_rectangle(x, bottom - (b - 1) * 3 - 2, x + mw, bottom - a * 3, outline="", fill=cols[a])
            a = b
        pk = st["peak"]
        if lit >= pk[ch]:
            pk[ch], st["at"][ch] = float(lit), now
        elif now - st["at"][ch] > VU_PEAK_HOLD:
            pk[ch] = max(float(lit), pk[ch] - VU_PEAK_FALL * step / 1.5 * dt)
        pk[ch] = min(pk[ch], segs)
        if on and pk[ch] >= 1:
            sgi = min(segs - 1, int(round(pk[ch])) - 1)
            caps.append((x, bottom - sgi * 3, cols[sgi]))
    # all segment gaps of both meters in one zigzag line (its ends fall outside the meters)
    pts, left = [], True
    for k in range(1, segs):
        g = bottom - k * 3
        pts += [x0 - 1, g, x0 + 2 * mw + 29, g] if left else [x0 + 2 * mw + 29, g, x0 - 1, g]
        left = not left
    if len(pts) >= 4:
        c.create_line(*pts, fill=LCD_BG, width=SCALE)
    for x, y, col in caps:
        c.create_rectangle(x - 1, y - 3, x + mw + 1, y, outline="", fill=col)
    now_db = 20 * math.log10(max(levels)) if on and max(levels) > 1e-6 else VU_MIN_DB - 1
    off = mix_color(LCD_BG, LCD, 0.45)
    for db in (0, -6, -12, -18, -24, -36, -48):
        c.create_text(x0 + mw + 14, _vu_y(c, db) - 1, text=str(db), font=LCD_SMALL,
                      fill=_seg_color(db) if now_db >= db else off)
    c.create_text(x0 + mw + 14, bottom + 10, text="dB", fill=LCD_DIM, font=LCD_SMALL)
    if ceiling_db is not None:
        y = _vu_y(c, ceiling_db) - 1
        c.create_line(x0 - 3, y, x0 + 2 * mw + 31, y, fill=AMBER)


def vu_box(c, w):
    """(left x, meter width) of the VU: c.wide = centred in the whole space right of its separator."""
    if getattr(c, "wide", False):
        x0, x1 = w - 102 + 6, w - 6
        return x0, (x1 - x0 - 28) // 2
    return w - 96, 18


def badge_box(c, w):
    """(x0, x1) of the ON AIR / PLAYING badge: c.wide = the whole column between values and VU separators."""
    if getattr(c, "wide", False):
        return values_x(w) - 5 + 6, w - 102 - 6
    return w - 180, w - 108


def _rgb(col):
    return [int(col[i:i + 2], 16) for i in (1, 3, 5)]


def _cap_color():
    """Spectrum peak caps: yellow, darker on light displays, light tone where the display is yellow already."""
    lcd, bg = _rgb(LCD), _rgb(LCD_BG)
    if lcd[0] > 180 and lcd[1] > 160 and lcd[2] < 120:  # yellow display (Cyberpunk)
        return mix_color(LCD, "#ffffff", 0.6)
    if 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2] > 130:  # light display (Pocket Green too)
        return "#b39b00"
    return "#ffe600"


class Spectrum:
    """Bar analyser of the last audio frame (float, frames x channels), LCD style with falling peak caps.
    The audio thread only leaves its frame: the FFT runs here, at the display refresh."""
    LO, HI = 30.0, 22000.0
    FLOOR_DB = -66.0  # band power: quiet tracks and soft highs still show
    TOP_DB = 6.0      # full bar (with the tilt a loud master peaks around 0.8)
    FALL = 1.6        # bar height per second when the level drops
    PEAK_HOLD = 1.5   # s the cap stays, like the VU peak line
    PEAK_FALL = 0.7

    def __init__(self, rate=48000):
        self.rate = rate
        self.vals, self.peaks, self.at = [], [], []
        self.t = None

    def update(self, frame, n, on, bands=None):
        """New targets from the frame (None or off = silence), then rise at once / fall slowly.
        bands = levels 0..1 already worked out (remote station): regrouped to n."""
        import time
        import station_remote
        now = time.monotonic()
        dt = 0.12 if self.t is None else max(0.0, min(0.5, now - self.t))
        self.t = now
        if len(self.vals) != n:
            self.vals, self.peaks, self.at = [0.0] * n, [0.0] * n, [0.0] * n
        target = [0.0] * n
        if on and bands:
            m = len(bands)
            target = [max(bands[i * m // n:max(i * m // n + 1, (i + 1) * m // n)]) for i in range(n)]
        elif on and frame is not None and len(frame) >= 256:
            target = station_remote.band_levels(frame, n, self.rate)
        for i in range(n):
            self.vals[i] = max(target[i], self.vals[i] - self.FALL * dt)
            if self.vals[i] >= self.peaks[i]:
                self.peaks[i], self.at[i] = self.vals[i], now
            elif now - self.at[i] > self.PEAK_HOLD:
                self.peaks[i] = max(self.vals[i], self.peaks[i] - self.PEAK_FALL * dt)

    FREQ_LABELS = ((50, "50"), (100, "100"), (200, "200"), (500, "500"), (1000, "1k"), (2000, "2k"),
                   (5000, "5k"), (10000, "10k"), (20000, "20k"))
    GR_FULL = 12.0  # dB of limiter gain reduction that fills the GR strip

    def draw(self, c, x0, y0, x1, y1, frame, on, gr=None, ceiling_db=None, bands=None):
        """Bars between x0..x1, y0 (top)..y1 (bottom). Few items: a dim column, up to 3 colour blocks
        and a cap per bar, then the segment gaps drawn across all of them."""
        if x1 - x0 < 110 or y1 - y0 < 18:
            return
        ly = y1 - 1  # frequency labels under the bars, inside the box
        y1 -= 8
        if gr is not None:  # limiter on: gain reduction strip at the right, from the top down
            sx = x1 - 6
            x1 -= 12
            self._gr = max(gr, getattr(self, "_gr", 0.0) * 0.8) if on else 0.0
            c.create_rectangle(sx, y0, sx + 6, y1, outline="", fill=VU_OFF)
            if self._gr >= 0.05:
                c.create_rectangle(sx, y0, sx + 6, y0 + max(2.0, min(1.0, self._gr / self.GR_FULL) * (y1 - y0)),
                                   outline="", fill=RED)
            c.create_text(sx + 3, ly, text="GR", fill=RED if self._gr >= 0.05 else LCD_DIM, font=LCD_SMALL)
        from tkinter import font as tkfont
        f = tkfont.nametofont(LCD_SMALL)
        # dB scale at the left (bar level after the tilt: real dB at 500 Hz)
        sx1 = x0 + text_w(LCD_SMALL, "-60")
        sh = y1 - y0
        step = 12 if sh >= 84 else 20  # labels about 11 px tall: keep air between them
        scol = LCD if on else LCD_DIM
        for db in range(0, int(self.FLOOR_DB) - 1, -step):
            y = y1 - (db - self.FLOOR_DB) / (self.TOP_DB - self.FLOOR_DB) * sh
            if y <= y1 - 4:
                c.create_text(sx1, y, text=str(db), anchor="e", fill=scol, font=LCD_SMALL)
        c.create_text(sx1, ly, text="dB", anchor="e", fill=LCD_DIM, font=LCD_SMALL)
        x0 = sx1 + 5
        w = x1 - x0
        n = max(8, min(32, int(w // 11)))
        self.update(frame, n, on, bands)
        bw = w / n
        h = y1 - y0
        zones = ((0.0, 0.7, LCD), (0.7, 0.88, AMBER), (0.88, 1.0, RED))
        caps, cap = [], _cap_color()
        for i in range(n):
            bx0, bx1 = x0 + i * bw + 1, x0 + (i + 1) * bw - 2
            c.create_rectangle(bx0, y0, bx1, y1, outline="", fill=VU_OFF)
            v = self.vals[i]
            for lo, hi, col in zones:
                if v <= lo:
                    break
                c.create_rectangle(bx0, y1 - min(v, hi) * h, bx1, y1 - lo * h, outline="", fill=col)
            p = self.peaks[i]
            if on and p > 0.02:
                py = y1 - p * h
                caps.append((bx0, py, bx1, RED if p > 0.88 else cap))
        for y in range(int(y1) - 2, int(y0), -3):  # 2 px lit, 1 px gap: same segments as the VU
            c.create_line(x0, y, x1 + (12 if gr is not None else 0), y, fill=LCD_BG, width=SCALE)
        for bx0, py, bx1, col in caps:  # after the gaps: a whole 2 px line
            c.create_rectangle(bx0, py - 2, bx1, py, outline="", fill=col)
        if ceiling_db is not None:  # limiter ceiling on the bar scale (exact for a tone at 500 Hz)
            y = y1 - (ceiling_db - self.FLOOR_DB) / (self.TOP_DB - self.FLOOR_DB) * h
            c.create_line(x0, y, x1, y, fill=mix_color(LCD_BG, AMBER, 0.7), dash=(2, 2))
        import math
        span = math.log(self.HI / self.LO)
        last = x0 - 99
        col = LCD if on else LCD_DIM
        for hz, txt in self.FREQ_LABELS:  # bands are log spaced: same place on the axis
            x = x0 + w * math.log(hz / self.LO) / span
            half = text_w(LCD_SMALL, txt) / 2
            x = min(x, x1 - half)  # 20k sits near the right edge: pulled in, not dropped
            if x - half < last + 4:
                continue
            c.create_text(x, ly, text=txt, fill=col, font=LCD_SMALL)
            last = x + half


class Waveform:
    """Envelope of a whole file at its real level (peak and mean per 50 ms, 0..1 = full scale), worked out
    by ffmpeg in a thread; drawn as a few polygons (played / still to play) and a play head.
    With the gain on air and the limiter ceiling it shows where the limiter will act."""
    RATE = 16000     # Hz stereo decode: peaks within about 1 dB of the full rate, cheap enough
    BLOCK = 800      # frames per stored value (50 ms)
    KEEP = 4         # files kept in memory

    def __init__(self):
        import threading
        self._lock = threading.Lock()
        self._peaks = {}    # path -> (peaks, means) arrays, "" while busy, None failed
        self._order = []
        self._cols = None   # (path, n) -> columns

    def get(self, path):
        """(peaks, means) of path, None while worked out (the first call starts it) or when ffmpeg fails."""
        import threading
        if not path:
            return None
        with self._lock:
            if path in self._peaks:
                p = self._peaks[path]
                return p or None
            self._peaks[path] = ""
            self._order.append(path)
            while len(self._order) > self.KEEP:
                self._peaks.pop(self._order.pop(0), None)
        threading.Thread(target=self._work, args=(path,), daemon=True).start()
        return None

    def _work(self, path):
        import station_remote
        res = station_remote.cached_envelope(path)  # RATE and BLOCK are its defaults
        with self._lock:
            if path in self._peaks:
                self._peaks[path] = res

    def _columns(self, path, data, n):
        if self._cols and self._cols[0] == (path, n):
            return self._cols[1]
        import numpy as np
        peaks, means = data
        m = len(peaks)
        edges = [(i * m // n, max(i * m // n + 1, (i + 1) * m // n)) for i in range(n)]
        cols = (np.array([float(peaks[a:b].max()) if a < m else 0.0 for a, b in edges]),
                np.array([float(means[a:b].max()) if a < m else 0.0 for a, b in edges]))
        self._cols = ((path, n), cols)
        return cols

    def draw(self, c, x0, x1, y, half, path, frac, on, mixing=False, gain=1.0, ceiling=None, marks=()):
        """Envelope centred on y between x0..x1 (half = full scale), frac = 0..1 played. gain = linear gain on
        air (volume x normalize), ceiling = limiter ceiling (linear) or None: line, and the peaks over it in
        amber. marks: thousandths of the track where the limiter acted, a red tick above.
        False when not ready (nothing drawn but a dim centre line)."""
        data = self.get(path) if path else None
        if not data or x1 - x0 < 20:
            c.create_line(x0, y, x1, y, fill=LCD_DIM)
            return False
        n = max(2, int(x1 - x0) // 2)
        pk, mn = self._columns(path, data, n)
        pk = [min(half, max(0.5, v * gain * half)) for v in pk]
        mn = [min(half, max(0.5, v * gain * half)) for v in mn]
        dx = (x1 - x0) / (n - 1)
        frac = max(0.0, min(1.0, frac))
        cut = frac * (n - 1)
        k = int(cut)
        base = AMBER if mixing and on else (LCD if on else LCD_DIM)

        def shape(cols, i0, i1, col):
            if i1 <= i0:
                return
            top = [(x0 + i * dx, y - cols[i]) for i in range(i0, i1 + 1)]
            bot = [(x0 + i * dx, y + cols[i]) for i in range(i1, i0 - 1, -1)]
            c.create_polygon(*[v for pt in top + bot for v in pt], fill=col, outline=col)

        end = min(n - 1, k + 1) if frac > 0 else 0
        shape(pk, k, n - 1, mix_color(LCD_BG, base, 0.22 if on else 0.4))
        shape(mn, k, n - 1, mix_color(LCD_BG, base, 0.4 if on else 0.6))
        shape(pk, 0, end, mix_color(LCD_BG, base, 0.55))
        shape(mn, 0, end, base)
        if ceiling is not None and on:
            yc = min(half, ceiling * half)
            over = [max(yc, v) for v in pk]
            if max(over) > yc + 0.5:  # one polygon a side: zero thick where the peaks stay under the line
                for sgn in (-1, 1):
                    pts = [(x0 + i * dx, y + sgn * over[i]) for i in range(n)]
                    pts += [(x1, y + sgn * yc), (x0, y + sgn * yc)]
                    c.create_polygon(*[v for pt in pts for v in pt], fill=AMBER, outline="")
            line = mix_color(LCD_BG, AMBER, 0.7)
            c.create_line(x0, y - yc, x1, y - yc, fill=line, dash=(2, 2))
            c.create_line(x0, y + yc, x1, y + yc, fill=line, dash=(2, 2))
        if marks and on:  # where the limiter really acted, runs of columns
            cols = sorted({min(n - 1, int(m * n / 1000)) for m in marks})
            run = [cols[0], cols[0]]
            for ci in cols[1:] + [None]:
                if ci is not None and ci <= run[1] + 1:
                    run[1] = ci
                    continue
                c.create_line(x0 + run[0] * dx - 1, y - half - 2, x0 + run[1] * dx + 1, y - half - 2, fill=RED, width=px(2))
                if ci is not None:
                    run = [ci, ci]
        if on:
            hx = x0 + cut * dx
            c.create_line(hx, y - half - 2, hx, y + half + 2, fill=AMBER if mixing else mix_color(LCD, "#ffffff", 0.6))
        return True


class LiveWaveform(Waveform):
    """Waveform of the track built from the audio heard: the part already played fills in, the rest stays flat.
    One track at a time (key = track text and length), BUCKETS values over its length."""
    BUCKETS = 1000

    def __init__(self):
        super().__init__()
        self.key, self.data, self.last = None, None, None

    def add(self, key, pos, dur, peak, mean):
        import numpy as np
        if key != self.key:
            self.key, self.data, self.last = key, (np.zeros(self.BUCKETS, np.float32), np.zeros(self.BUCKETS, np.float32)), None
        b = max(0, min(self.BUCKETS - 1, int(pos / dur * self.BUCKETS))) if dur > 0 else 0
        a = self.last + 1 if self.last is not None and 0 < b - self.last <= 5 else b  # no holes between two refreshes
        pk, mn = self.data
        pk[a:b + 1] = np.maximum(pk[a:b + 1], peak)
        mn[a:b + 1] = np.maximum(mn[a:b + 1], mean)
        self.last = b

    def get(self, path):
        return self.data if path is not None and path == self.key else None

    def _columns(self, path, data, n):  # data grows: no cache
        import numpy as np
        peaks, means = data
        idx = (np.arange(n + 1) * len(peaks)) // n
        return (np.maximum.reduceat(peaks, idx[:-1]), np.maximum.reduceat(means, idx[:-1]))


def _mss(s):
    s = int(s)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def values_x(w):
    """x of the VOL / LIM / OUT column: measured, so a wider font (Linux, bold themes) stays clear of the VU."""
    need = text_w(LCD_FONT, "OUT -00.0") + 3 + text_w(LCD_SMALL, "dBFS pk")
    return w - 106 - need


def draw_separators(c, w, h, spec=None):
    """Thin lines between the display sections: text | spectrum | badge and values | VU, all of them
    over the bottom band. spec = (x0, top) of the spectrum, None when it is off."""
    col = mix_color(LCD_DIM, LCD_BG, 0.35)
    if spec:
        c.create_line(spec[0] - 12, spec[1], spec[0] - 12, BAND_Y, fill=col)
    x = values_x(w) - 5
    c.create_line(x, 8, x, BAND_Y, fill=col)
    c.create_line(w - 102, 8, w - 102, BAND_Y, fill=col)
    c.create_line(8, BAND_Y, w - 8, BAND_Y, fill=col)
    c.create_line(8, BAND_SEP_Y, w - 8, BAND_SEP_Y, fill=col)


def draw_track(c, y, x1, track, show, active, step, label="TRACK ON AIR:"):
    """LABEL  SHOW NAME: » show «  |  ARTIST/TITLE: » track «, all bold, centred between 12 and x1;
    a track too long for the row scrolls (step) and the row starts at the left."""
    amber = AMBER if active else LCD_DIM
    tag = mix_color(LCD_DIM, LCD, 0.55) if active else LCD_DIM  # SHOW NAME: / ARTIST/TITLE:, lighter than dim
    track, show = track or "", show or ""
    head = [(label + " ", LCD if active else LCD_DIM)]
    if show and track.startswith(show + " | "):
        track = track[len(show) + 3:]
        head += [("SHOW NAME: ", tag), (f"» {show} «", amber), ("  |  ", LCD_DIM)]
    head += [("SHOW NAME: " if show and track == show else "ARTIST/TITLE: ", tag), ("» ", amber)]  # titles hidden: show only
    track = track or "-"
    head_w = sum(_bold_w(t) for t, _ in head)
    end_w = _bold_w(" «")
    room = x1 - 12
    track_w = _bold_w(track)
    if head_w + track_w + end_w <= room:
        x = 12 + (room - head_w - track_w - end_w) // 2
    else:  # scrolls: a new text every tick, its width from the (monospace) character width, not cached
        x = 12
        cw = max(1, _bold_w("0"))
        n = max(1, int((room - head_w - end_w) // cw))
        track, track_w = marquee(track, n, step), n * cw
    for t, col in head + [(track, LCD if active else LCD_DIM), (" «", amber)]:
        c.create_text(x, y, text=t, anchor="w", fill=col, font=LCD_BOLD)
        x += track_w if t is track else _bold_w(t)


_TEXT_W = {}  # (font, text) -> width in px, cleared when the fonts change (theme)


def text_w(font, text):
    """Width of text in a named font in display units (100%), cached: the display measures the same strings
    at every refresh."""
    from tkinter import font as tkfont
    key = (font, text)
    if key not in _TEXT_W:
        if len(_TEXT_W) > 600:
            _TEXT_W.clear()
        _TEXT_W[key] = tkfont.nametofont(font).measure(text) / SCALE
    return _TEXT_W[key]


def _bold_w(text):
    return text_w(LCD_BOLD, text)


def spectrum_top(title, x0):
    """Top of the analyser: up beside the station name, lower when a long name reaches over it."""
    return 12 if 12 + text_w(LCD_BIG, title) + 12 < x0 else 34


def tree_box(parent, **kw):
    """Treeview in its own frame with scrollbars that show only when the rows or the columns do not fit.
    tree.on_scroll (if set) is called after every scroll change."""
    box = ttk.Frame(parent)
    tree = ttk.Treeview(box, **kw)
    auto_scrollbars(box, tree)
    tree.pack(side="left", fill="both", expand=True)
    return box, tree


def auto_scrollbars(box, tree):
    """Scrollbars in box (the tree's parent) that show only when needed; pack the tree after this."""
    sy = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
    sx = ttk.Scrollbar(box, orient="horizontal", command=tree.xview)
    if not hasattr(tree, "on_scroll"):
        tree.on_scroll = None

    def setter(sb, side, fill):
        def set_(lo, hi):
            sb.set(lo, hi)
            need = float(lo) > 0 or float(hi) < 1
            if need and not sb.winfo_ismapped():
                sb.pack(side=side, fill=fill, before=tree)
            elif not need and sb.winfo_ismapped():
                sb.pack_forget()
            if tree.on_scroll:
                tree.on_scroll()
        return set_

    tree.configure(yscrollcommand=setter(sy, "right", "y"), xscrollcommand=setter(sx, "bottom", "x"))


def cell_tip(tree, col, delay=500):
    """Hover on a cut cell of col: a small box with the whole text."""
    from tkinter import font as tkfont
    st = {"job": None, "tip": None, "row": None}

    def hide(_ev=None):
        if st["job"]:
            tree.after_cancel(st["job"])
        if st["tip"] is not None:
            st["tip"].destroy()
        st.update(job=None, tip=None, row=None)

    def font_of(iid):
        for t in tree.item(iid, "tags"):
            f = tree.tag_configure(t, "font")
            if f:
                return f
        return ttk.Style().lookup("Treeview", "font") or "TkDefaultFont"

    def show(iid):
        st["job"] = None
        if not tree.winfo_exists() or not tree.exists(iid):
            return
        text, box = str(tree.set(iid, col)), tree.bbox(iid, col)
        if not text or not box:
            return
        f = font_of(iid)
        try:
            fo = tkfont.nametofont(f) if isinstance(f, str) and " " not in f else tkfont.Font(font=f)
        except Exception:
            fo = tkfont.Font(font=f)
        x, y, w, h = box
        if x >= 0 and x + fo.measure(text) + 12 <= min(x + w, tree.winfo_width()):
            return  # whole text already visible
        tip = st["tip"] = tk.Toplevel(tree)
        tip.overrideredirect(True)
        try:
            tip.attributes("-topmost", True)
        except tk.TclError:
            pass
        sw = tree.winfo_screenwidth()
        tk.Label(tip, text=text, font=f, bg=PANEL, fg=TEXT, padx=6, pady=2, justify="left",
                 highlightthickness=1, highlightbackground=EDGE, wraplength=sw - 40).pack()
        tip.update_idletasks()
        px = min(tree.winfo_rootx() + max(x, 0), sw - tip.winfo_reqwidth() - 4)
        tip.geometry(f"+{max(0, px)}+{tree.winfo_rooty() + y + h + 2}")

    def motion(ev):
        row = tree.identify_row(ev.y)
        here = tree.identify_region(ev.x, ev.y) == "cell" and tree.column(tree.identify_column(ev.x), "id") == col
        if not here:
            return hide()
        if row == st["row"]:
            return
        hide()
        st["row"] = row
        st["job"] = tree.after(delay, show, row)

    tree.bind("<Motion>", motion, add="+")
    for ev in ("<Leave>", "<ButtonPress>", "<MouseWheel>", "<KeyPress>", "<Destroy>"):
        tree.bind(ev, hide, add="+")


def _fill_columns(tree, store, key, save, fill, saved, drag):
    """keep_columns with a fill column (see there)."""
    def shown():
        dc = tree["displaycolumns"]
        return tree["columns"] if dc in (("#all",), "#all") else dc

    def manual():
        return (store.get("columns") or {}).get(key) or {}

    def edge_col(x):
        total = sum(int(tree.column(c, "width")) for c in shown())
        pos, best = -tree.xview()[0] * total, (None, 1e9)  # x is on screen, the list may be scrolled
        for c in shown():
            pos += int(tree.column(c, "width"))
            if abs(pos - x) < best[1]:
                best = (c, abs(pos - x))
        return best[0]

    def refill(_ev=None):
        if fill in manual() or not tree.winfo_exists():
            return
        w = tree.winfo_width()
        if w <= 1:
            return
        rest = sum(int(tree.column(c, "width")) for c in shown() if c != fill)
        want = max(120, w - rest - 4)
        if int(tree.column(fill, "width")) != want:
            tree.column(fill, width=want)

    def press(ev):
        drag["on"] = tree.identify_region(ev.x, ev.y) == "separator"
        drag["col"] = edge_col(ev.x) if drag["on"] else None
        drag["w"] = int(tree.column(drag["col"], "width")) if drag["col"] else None

    def release(_ev):
        if not drag["on"]:
            return
        drag["on"] = False
        c = drag["col"]
        if c is None or int(tree.column(c, "width")) == drag["w"]:
            return  # a click on the edge, not a drag
        old = manual()
        cur = {k: int(tree.column(k, "width")) for k in tree["columns"]
               if k != fill or c == fill or fill in old}
        store.setdefault("columns", {})[key] = cur
        save()
        refill()  # another column changed: the fill column takes the rest

    def refit(ev):
        if tree.identify_region(ev.x, ev.y) != "separator":
            return
        if edge_col(ev.x) == fill and fill in manual():
            cur = dict(manual())
            del cur[fill]
            store.setdefault("columns", {})[key] = cur
            save()
            refill()
        return "break"

    tree.bind("<ButtonPress-1>", press, add="+")
    tree.bind("<ButtonRelease-1>", release, add="+")
    tree.bind("<Double-Button-1>", refit, add="+")
    tree.bind("<Configure>", refill, add="+")


CHAT_SIZE = 11  # default chat text size (points), the same in station and player


def _lum(c):
    v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]


def contrast(a, b):
    a, b = _lum(a), _lum(b)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def readable(fg, bg, ratio=4.5):
    """fg moved toward white or black (whichever bg needs) until it reaches the contrast ratio on bg."""
    try:
        if contrast(fg, bg) >= ratio:
            return fg
        end = "#ffffff" if contrast("#ffffff", bg) >= contrast("#000000", bg) else "#000000"
        for i in range(1, 21):
            c = mix_color(fg, end, i / 20)
            if contrast(c, bg) >= ratio:
                return c
        return end
    except (ValueError, IndexError):
        return fg


class ChatView:
    """RRC room in a tab: text that follows new lines unless scrolled up by hand, colours readable in every
    theme, and who is in the room on the right. The font is the named font "RadioChat"."""

    def __init__(self, parent, menu=None):
        bg = LCD_BG
        self.col = {"text": readable(LCD, bg, 7), "t": readable(LCD_DIM, bg), "nick": readable(LCD, bg, 7),
                    "me": readable(AMBER, bg), "auto": readable(LCD_DIM, bg), "dim": readable(DIM, bg),
                    "err": readable(RED, bg)}
        self.box = ttk.Frame(parent)
        side = tk.Frame(self.box, bg=BG)
        side.pack(side="right", fill="y", padx=(6, 0))
        self.count = tk.Label(side, text="", bg=BG, fg=DIM, font=UI_FONT, anchor="w")
        self.count.pack(fill="x")
        self.members = tk.Listbox(side, width=22, bg=bg, fg=self.col["text"], font="RadioChat", relief="flat",
                                  highlightthickness=0, activestyle="none", selectbackground=EDGE, height=4)
        self.members.pack(fill="both", expand=True)
        self.text = t = tk.Text(self.box, bg=bg, fg=self.col["text"], font="RadioChat", relief="flat",
                                wrap="word", insertbackground=self.col["text"], height=4, state="disabled")
        sb = ttk.Scrollbar(self.box, command=self._scroll)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(fill="both", expand=True)
        for tag in ("t", "nick", "me", "auto", "dim", "err"):
            t.tag_configure(tag, foreground=self.col[tag])
        # follows the end until scrolled up by hand: also lines that came while the tab was hidden
        self.follow = True
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            t.bind(ev, lambda e: t.after_idle(self._check), add="+")
        t.bind("<Configure>", lambda e: self.follow and t.see("end"), add="+")
        if menu:
            t.bind("<Button-3>", menu)
        self.shown_members = None

    def _scroll(self, *a):
        self.text.yview(*a)
        self._check()

    def _check(self):
        self.follow = self.text.yview()[1] >= 0.999

    def to_end(self):
        self.follow = True
        self.text.see("end")

    def add(self, lines):
        """(seq, time, kind, nick, text) lines from the chat."""
        import time as _t
        t = self.text
        t.configure(state="normal")
        for _seq, ts, kind, nick, text in lines:
            t.insert("end", _t.strftime("%H:%M ", _t.localtime(ts)), "t")
            if kind in ("msg", "me", "auto"):
                t.insert("end", f"<{nick}> ", "me" if kind != "msg" else "nick")
                t.insert("end", text + "\n", "auto" if kind == "auto" else ())
            elif kind == "action":
                t.insert("end", f"* {nick} {text}\n", "nick")
            elif kind in ("join", "part"):
                t.insert("end", f"{nick} {text}\n", "dim")
            elif kind == "error":
                t.insert("end", text + "\n", "err")
            else:
                t.insert("end", (f"-{nick}- " if nick else "-- ") + text + "\n", "dim")
        if int(t.index("end-1c").split(".")[0]) > 1000:
            t.delete("1.0", "200.0")
        t.configure(state="disabled")
        if self.follow:
            t.see("end")

    def clear(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")

    def set_members(self, members, joined):
        """[(nick, hash start)] from the last /who; empty and no count while out of the room."""
        names = sorted((n for n, _h in members), key=str.lower) if joined else None
        if names == self.shown_members:
            return
        self.shown_members = names
        self.members.delete(0, "end")
        for n in names or []:
            self.members.insert("end", n)
        self.count.configure(text="" if names is None else f"{len(names)} in the room")


def keep_columns(tree, store, key, save, stretch=None, cap=None, fill=None):
    """Only the stretch column follows the window (several drift on every resize); widths dragged by hand
    are kept in store["columns"][key] and come back after a restart or a theme change.
    stretch None: every column not dragged fits its content (up to cap[col] px, default 420),
    double click on its edge makes it fit again.
    fill: no column stretches; the fill column takes the room left in the window until it is dragged
    (then it keeps its width, even wider than the window), double click on its edge = fill again."""
    cap = cap or {}
    saved = (store.get("columns") or {}).get(key) or {}
    for c in tree["columns"]:
        tree.column(c, stretch=c == stretch)
        w = saved.get(c)
        if c != stretch and isinstance(w, int) and 20 <= w <= (4000 if c == fill else 1000):
            tree.column(c, width=w)
    drag = {"on": False, "col": None}
    if fill is not None:
        return _fill_columns(tree, store, key, save, fill, saved, drag)

    def edge_col(x):
        # the column whose right edge is nearest to x
        pos, best = 0, (None, 1e9)
        for c in tree["displaycolumns"] if tree["displaycolumns"] != ("#all",) else tree["columns"]:
            pos += int(tree.column(c, "width"))
            if abs(pos - x) < best[1]:
                best = (c, abs(pos - x))
        return best[0]

    def press(ev):
        drag["on"] = tree.identify_region(ev.x, ev.y) == "separator"
        drag["col"] = edge_col(ev.x) if drag["on"] else None
        drag["w"] = int(tree.column(drag["col"], "width")) if drag["col"] else None

    def release(_ev):
        if not drag["on"]:
            return
        drag["on"] = False
        cols = store.setdefault("columns", {})
        if stretch is None:
            cur = dict(cols.get(key) or {})
            w = int(tree.column(drag["col"], "width")) if drag["col"] else None
            if w is None or w == drag["w"]:
                return  # a click on the edge, not a drag
            cur[drag["col"]] = w
        else:
            cur = {c: int(tree.column(c, "width")) for c in tree["columns"] if c != stretch}
        if cols.get(key) != cur:
            cols[key] = cur
            save()

    tree.bind("<ButtonPress-1>", press, add="+")
    tree.bind("<ButtonRelease-1>", release, add="+")
    if stretch is not None:
        return
    from tkinter import font as tkfont

    def font_of(style):
        f = ttk.Style().lookup(style, "font") or "TkDefaultFont"
        try:
            return tkfont.nametofont(f)
        except Exception:
            return tkfont.Font(font=f)

    def fit_once():
        manual = (store.get("columns") or {}).get(key) or {}
        body, head = font_of("Treeview"), font_of("Treeview.Heading")
        rows = tree.get_children()
        for c in tree["columns"]:
            if c in manual:
                continue
            w = head.measure(tree.heading(c, "text")) + 18
            for iid in rows:
                w = max(w, body.measure(str(tree.set(iid, c))) + 14)
            w = max(28, min(w, cap.get(c, 420)))
            if int(tree.column(c, "width")) != w:
                tree.column(c, width=w)

    def fit():
        try:
            if tree.winfo_exists():
                fit_once()
                tree.after(1000, fit)
        except Exception:
            pass

    def refit(ev):
        if tree.identify_region(ev.x, ev.y) != "separator":
            return
        c = edge_col(ev.x)
        cols = store.setdefault("columns", {})
        cur = dict(cols.get(key) or {})
        if c in cur:
            del cur[c]
            cols[key] = cur
            save()
        fit_once()
        return "break"

    tree.bind("<Double-Button-1>", refit, add="+")
    tree.after(300, fit)


def peak_db(c, levels, on):
    """Highest peak of both channels over the last VU_PEAK_HOLD s, in dBFS (None when silent):
    the number of the VU meter's peak line."""
    import math
    import time
    now = time.monotonic()
    hist = getattr(c, "_pk_hist", None)
    if hist is None:
        hist = c._pk_hist = []
    if on and max(levels) > 1e-6:
        hist.append((now, 20 * math.log10(max(levels))))
    while hist and now - hist[0][0] > VU_PEAK_HOLD:
        hist.pop(0)
    return max(d for _t, d in hist) if hist and on else None


def lcd_value(c, x, y, text, unit, col):
    """LCD value with its unit after it in the small font (VOL +0.0 dB)."""
    c.create_text(x, y, text=text, anchor="w", fill=col, font=LCD_FONT)
    if unit:
        c.create_text(x + text_w(LCD_FONT, text) + 3, y + 1, text=unit, anchor="w", fill=col, font=LCD_SMALL)


def lcd_chars(c, x0, x1, font=None):
    """How many characters of the LCD font fit between x0 and x1."""
    from tkinter import font as tkfont
    return max(1, int((x1 - x0) // max(1, text_w(font or LCD_FONT, "0"))))


def marquee(text, n, step):
    """text cut to n characters, scrolling (step = animation counter) when longer."""
    if len(text) <= n:
        return text
    loop = text + "   ·   "
    off = step % len(loop)
    return (loop + loop)[off:off + n]


def draw_progress(c, x0, x1, y, progress, on, live="", step=0, mixing=False):
    """Bar of the track from x0 to x1, elapsed under its left end, time left / length under its right end.
    progress = (pos, length) or None.
    No length but a live text: the text scrolls inside the box (step = animation counter).
    mixing: drawn in amber (the caller blinks it while two tracks are mixed)."""
    if not progress and live and on:
        c.create_rectangle(x0, y - 7, x1, y + 7, outline=LCD_DIM)
        from tkinter import font as tkfont
        cw = max(1, text_w(LCD_SMALL, "0"))
        n = max(1, int((x1 - x0 - 8) // cw))
        loop = live + "   ·   "
        loop = loop * (n // len(loop) + 2)
        off = step % len(live + "   ·   ")
        c.create_text(x0 + 4, y, text=loop[off:off + n], anchor="w", fill=LCD, font=LCD_SMALL)
        return
    col = AMBER if mixing and on else (LCD if on and progress else LCD_DIM)
    pos, dur = progress if progress else (0, 0)
    left, right = (_mss(pos), f"-{_mss(max(0, dur - pos))} / {_mss(dur)}") if progress else ("-:--", "-:--")
    ty = y + BAR_HALF + TIMES_DY
    c.create_text(x0, ty, text=left, anchor="w", fill=col, font=LCD_SMALL)
    c.create_text(x1, ty, text=right, anchor="e", fill=col, font=LCD_SMALL)
    bx0, bx1 = x0, x1
    f = min(1.0, pos / dur) if progress and dur > 0 else 0.0
    style = BAR_STYLES.get(THEME, "classic") if EFFECTS else "classic"
    try:
        globals()["_bar_" + style](c, bx0, bx1, y, f, col, AMBER if mixing and on else LCD_DIM, bool(progress and dur > 0))
    except Exception:  # a style must never cost the display
        c.create_rectangle(bx0, y - BAR_HALF, bx1, y + BAR_HALF, outline=LCD_DIM)
    return bx0, bx1


BAR_HALF = 5  # progress bar: half height in px
TIMES_DY = 9  # times under the bar: their centre this far below its lower edge
EFFECTS = True  # theme effects on the display (bar styles); off = the classic bar everywhere
BAR_STYLES = {"On Air Red": "leds", "Amber": "leds", "Sepia": "leds",
              "8-bit Blue": "pixel", "Pocket Green": "pixel",
              "Synthwave": "neon", "Cyberpunk": "neon", "Sunset": "neon",
              "Matrix": "chars",
              "Ocean": "wave", "Ice": "wave", "Blue Night": "wave", "Forest": "wave",
              "XMAS": "candy"}
FX_STYLES = {"Matrix": "rain", "Synthwave": "grid", "Cyberpunk": "glitch", "On Air Red": "lamp", "Ocean": "bubbles"}
BAR_CHOICES = ("classic", "leds", "pixel", "neon", "chars", "wave", "candy",
               "dots", "slider", "gradient", "steps", "ecg", "ascii", "tape")
FX_CHOICES = ("none", "rain", "grid", "glitch", "lamp", "bubbles",
              "stars", "scanlines", "fireflies", "aurora", "notes", "vinyl", "drops")


def _gaps(c, x0, x1, y0, y1, step):
    """Background lines across a filled box: turns it into segments."""
    x = x0 + step - 1
    while x < x1:
        c.create_line(x, y0, x, y1 + 1, fill=LCD_BG)
        x += step


def _bar_classic(c, bx0, bx1, y, f, col, edge, live):
    H = BAR_HALF
    c.create_rectangle(bx0, y - H, bx1, y + H, outline=edge)
    if live:
        c.create_rectangle(bx0, y - H, bx0 + (bx1 - bx0) * f, y + H, outline="", fill=col)


def _bar_leds(c, bx0, bx1, y, f, col, edge, live):
    """Segments like the VU: dim ones, the lit ones up to the position."""
    H = BAR_HALF
    step = 7
    n = int((bx1 - bx0) // step)
    end = bx0 + n * step
    c.create_rectangle(bx0, y - H, end, y + H, outline="", fill=VU_OFF if edge == LCD_DIM else mix_color(LCD_BG, edge, 0.3))
    if live:
        k = int(round(f * n))
        if k:
            c.create_rectangle(bx0, y - H, bx0 + k * step, y + H, outline="", fill=col)
    _gaps(c, bx0, end, y - H, y + H, step)


def _bar_pixel(c, bx0, bx1, y, f, col, edge, live):
    """8-bit: big square blocks, the head block blinks."""
    H = BAR_HALF
    import time
    step = 9
    n = int((bx1 - bx0) // step)
    end = bx0 + n * step
    c.create_rectangle(bx0 - 2, y - H - 3, end + 1, y + H + 2, outline=edge, width=px(2))
    if live:
        k = f * n
        full = int(k)
        if full:
            c.create_rectangle(bx0 + 1, y - H, bx0 + full * step, y + H, outline="", fill=col)
            _gaps(c, bx0 + 1, bx0 + full * step, y - H, y + H, step)
        if full < n and int(time.monotonic() * 2.5) % 2 == 0:
            hx = bx0 + full * step
            c.create_rectangle(hx + 1, y - H, hx + step - 1, y + H, outline="", fill=col)


def _bar_neon(c, bx0, bx1, y, f, col, edge, live):
    """Thin glowing tube with a bright tip."""
    H = BAR_HALF
    c.create_line(bx0, y, bx1, y, fill=mix_color(LCD_BG, edge, 0.8), width=1)
    if not live or f <= 0:
        return
    fx = bx0 + (bx1 - bx0) * f
    for wd, k in ((2 * H + 3, 0.16), (H + 3, 0.4), (3, 1.0)):
        c.create_line(bx0, y, fx, y, fill=mix_color(LCD_BG, col, k), width=wd * SCALE, capstyle="round")
    tip = mix_color(col, "#ffffff", 0.7)
    c.create_oval(fx - H + 1, y - H + 1, fx + H - 1, y + H - 1, outline="", fill=tip)


_MATRIX = "ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖﾗﾘﾙﾚﾛﾜﾝ0123456789"


def _bar_chars(c, bx0, bx1, y, f, col, edge, live):
    """Matrix: the played part is changing glyphs, the head one white."""
    import random
    import time
    from tkinter import font as tkfont
    cw = max(1, text_w(LCD_SMALL, "0"))
    n = max(1, int((bx1 - bx0) // cw))
    k = int(f * n) if live else 0
    if k < n:
        c.create_text(bx0 + k * cw, y, text="·" * (n - k), anchor="w", fill=edge, font=LCD_SMALL)
    if k:
        t = time.monotonic() * 2.5  # each glyph changes at its own moment, not all at every refresh
        g = "".join(_MATRIX[(i * 13 + int(t + (i * 0.618) % 1) * 29) % len(_MATRIX)] for i in range(k - 1))
        c.create_text(bx0, y, text=g, anchor="w", fill=col, font=LCD_SMALL)
        c.create_text(bx0 + (k - 1) * cw, y, text=random.choice(_MATRIX), anchor="w",
                      fill=mix_color(col, "#ffffff", 0.75), font=LCD_SMALL)


def _bar_wave(c, bx0, bx1, y, f, col, edge, live):
    """Water: the filled part has a moving wavy top."""
    H = BAR_HALF
    import math
    import time
    c.create_rectangle(bx0, y - H - 1, bx1, y + 4, outline=edge)
    if not live or f <= 0:
        return
    fx = bx0 + (bx1 - bx0) * f
    t = time.monotonic() * 4
    top = []
    x = bx0
    while x < fx:
        top.append((x, y - H / 2 + 2.5 * math.sin(x / 7 + t)))
        x += 4
    top.append((fx, y - H / 2 + 2.5 * math.sin(fx / 7 + t)))
    pts = top + [(fx, y + H + 1), (bx0, y + H + 1)]
    c.create_polygon(*[v for p in pts for v in p], fill=col, outline="")


def _bar_candy(c, bx0, bx1, y, f, col, edge, live):
    """Candy cane: red and white stripes sliding along the played part."""
    H = BAR_HALF
    import time
    c.create_rectangle(bx0, y - H - 1, bx1, y + 4, outline=edge)
    if not live or f <= 0:
        return
    fx = bx0 + (bx1 - bx0) * f
    white = mix_color(col, "#ffffff", 0.85) if edge == LCD_DIM else col
    c.create_rectangle(bx0 + 1, y - H, fx, y + H, outline="", fill=white)
    off = (time.monotonic() * 12) % 14
    s = bx0 - 14 + off
    while s < fx:
        if s + 2 * H <= bx0 + 1:
            s += 14
            continue
        c.create_line(max(bx0 + 1, s), y + H - max(0, bx0 + 1 - s), min(fx, s + 2 * H), y - H + max(0, s + 2 * H - fx),
                      fill="#e0283a", width=4)
        s += 14


def _bar_dots(c, bx0, bx1, y, f, col, edge, live):
    """A row of dots, lit up to the position."""
    step = 8
    n = max(1, int((bx1 - bx0) // step))
    k = int(round(f * n)) if live else 0
    for i in range(n):
        cx = bx0 + i * step + step / 2
        if i < k:
            c.create_oval(cx - 3, y - 3, cx + 3, y + 3, outline="", fill=col)
        else:
            c.create_oval(cx - 2, y - 2, cx + 2, y + 2, outline=edge)


def _bar_slider(c, bx0, bx1, y, f, col, edge, live):
    """Media player: thin line and a round knob."""
    H = BAR_HALF
    c.create_line(bx0, y, bx1, y, fill=edge, width=2 * SCALE)
    if not live:
        return
    fx = bx0 + (bx1 - bx0) * f
    c.create_line(bx0, y, fx, y, fill=col, width=3 * SCALE)
    c.create_oval(fx - H, y - H, fx + H, y + H, outline=mix_color(col, "#ffffff", 0.6), fill=col)


def _bar_gradient(c, bx0, bx1, y, f, col, edge, live):
    """Filled part fading from dim to bright."""
    H = BAR_HALF
    c.create_rectangle(bx0, y - H, bx1, y + H, outline=edge)
    if not live or f <= 0:
        return
    fx = bx0 + (bx1 - bx0) * f
    x = bx0 + 1
    while x < fx:
        k = (x - bx0) / max(1.0, fx - bx0)
        c.create_rectangle(x, y - H + 1, min(x + 4, fx), y + H, outline="", fill=mix_color(LCD_BG, col, 0.2 + 0.8 * k))
        x += 4


def _bar_steps(c, bx0, bx1, y, f, col, edge, live):
    """Bars growing taller like a volume ramp, lit up to the position."""
    H = BAR_HALF
    step = 6
    n = max(1, int((bx1 - bx0) // step))
    k = int(round(f * n)) if live else 0
    off = mix_color(LCD_BG, edge, 0.6)
    for i in range(n):
        x = bx0 + i * step
        hh = 2 + (2 * H + 1) * (i + 1) / n
        c.create_rectangle(x, y + H + 1 - hh, x + step - 2, y + H + 1, outline="", fill=col if i < k else off)


_ECG = ((0, 0), (10, 0), (12, -2), (14, 0), (17, 0), (19, -7), (21, 6), (23, 0), (36, 0))


def _bar_ecg(c, bx0, bx1, y, f, col, edge, live):
    """Heartbeat line drawn up to the position, flat after it."""
    c.create_line(bx0, y, bx1, y, fill=mix_color(LCD_BG, edge, 0.7))
    if not live or f <= 0:
        return
    fx = bx0 + (bx1 - bx0) * f
    pts = []
    base = bx0
    while base < fx:
        for ox, oy in _ECG:
            x = base + ox
            if x > fx:
                break
            pts += [x, y + oy]
        base += 36
    pts += [fx, y]
    if len(pts) >= 4:
        c.create_line(*pts, fill=col, width=1.5 * SCALE)
    c.create_oval(fx - 2, y - 2, fx + 2, y + 2, outline="", fill=mix_color(col, "#ffffff", 0.6))


def _bar_ascii(c, bx0, bx1, y, f, col, edge, live):
    """Terminal: [#####-----]."""
    cw = max(1, text_w(LCD_SMALL, "0"))
    n = max(1, int((bx1 - bx0) // cw) - 2)
    k = int(f * n) if live else 0
    c.create_text(bx0, y, text="[" + "#" * k, anchor="w", fill=col, font=LCD_SMALL)
    c.create_text(bx0 + (k + 1) * cw, y, text="-" * (n - k) + "]", anchor="w", fill=edge, font=LCD_SMALL)


def _bar_tape(c, bx0, bx1, y, f, col, edge, live):
    """Cassette: two turning reels, the tape moving from the left one to the right one."""
    import math
    import time
    R = BAR_HALF + 2
    lx, rx = bx0 + R, bx1 - R
    t0, t1 = lx + R + 3, rx - R - 3
    fx = t0 + (t1 - t0) * (f if live else 0)
    c.create_line(t0, y + R - 1, t1, y + R - 1, fill=edge)
    if live and f > 0:
        c.create_line(t0, y + R - 1, fx, y + R - 1, fill=col, width=2 * SCALE)
    c.create_rectangle(fx - 1, y + R - 4, fx + 1, y + R + 1, outline="", fill=col if live else edge)
    a = time.monotonic() * 3 if live else 0
    for cx, amount in ((lx, 1 - f), (rx, f)):
        wound = 2.5 + (R - 3.5) * max(0.0, min(1.0, amount))
        c.create_oval(cx - wound, y - wound, cx + wound, y + wound, outline="", fill=mix_color(LCD_BG, col, 0.35))
        c.create_oval(cx - R, y - R, cx + R, y + R, outline=edge)
        for k in range(3):
            ang = a + k * 2.094
            c.create_line(cx, y, cx + 2.5 * math.cos(ang), y + 2.5 * math.sin(ang), fill=col)


_FLAKES = []


_FX = {}  # theme effect -> its seeded particles


def _particles(key, n, seed, make):
    if key not in _FX:
        import random
        rnd = random.Random(seed)
        _FX[key] = [make(rnd) for _ in range(n)]
    return _FX[key]


def draw_theme_fx(c, w, h, on):
    """Theme effect behind the display text (Effects on): dim, few items, worked out from the clock."""
    if not EFFECTS:
        return
    fx = globals().get("_fx_" + FX_STYLES.get(THEME, "none"))
    if fx:
        try:
            fx(c, w, h, on)
        except Exception:  # an effect must never cost the display
            pass
    draw_snow(c, w, h)


def _fx_rain(c, w, h, on):
    """Matrix: falling streaks fading upwards, a glyph at the head (text is slow in Tk: one per column)."""
    import time
    t = time.monotonic()
    fades = [mix_color(LCD_BG, LCD, k) for k in (0.08, 0.18)]
    head = mix_color(LCD_BG, LCD, 0.5)
    for i, (px, speed, n, ph) in enumerate(_particles("rain", 12, 7, lambda r: (
            r.random(), r.uniform(18, 45), r.randint(30, 70), r.random()))):
        y = (ph * (h + n + 14) + speed * t) % (h + n + 14) - 7
        x = int(6 + px * (w - 12))
        for k, col in enumerate(fades):
            c.create_rectangle(x - 1, y - n + k * n / 2, x + 1, y - n + (k + 1) * n / 2, outline="", fill=col)
        c.create_text(x, y, text=_MATRIX[(i * 7 + int(t * 3 + ph * 3) * 29) % len(_MATRIX)], anchor="n",
                      fill=head, font=LCD_SMALL)


def _fx_grid(c, w, h, on):
    """Synthwave: sun on the horizon and a floor grid running towards you."""
    import time
    hz = BAND_Y if h > BAND_Y + 20 else int(max(h * 0.6, h - 52))  # horizon on the line over the bottom band
    col = mix_color(LCD_BG, LCD, 0.17)
    sx, r = w * 0.55, 26
    c.create_arc(sx - r, hz - r, sx + r, hz + r, start=0, extent=180, style="pieslice", outline="",
                 fill=mix_color(LCD_BG, AMBER, 0.3))
    for k in range(4):  # the stripes cut in the lower half of the sun
        yy = hz - 3 - k * 6
        c.create_line(sx - r, yy, sx + r, yy, fill=LCD_BG, width=px(1 + (3 - k) // 2))
    c.create_line(0, hz, w, hz, fill=mix_color(LCD_BG, LCD, 0.3))
    mid = w / 2
    for i in range(-12, 13):
        c.create_line(mid + i * w / 50, hz, mid + i * w / 8, h, fill=col)
    s = (time.monotonic() * 0.35) % 1
    for k in range(7):
        p = (k + s) / 7
        yy = hz + (h - hz) * p * p
        c.create_line(0, yy, w, yy, fill=col)


def _fx_glitch(c, w, h, on):
    """Cyberpunk: now and then a burst of shifted colour slices."""
    import random
    import time
    t = time.monotonic()
    rnd = random.Random(int(t * 6))
    if rnd.random() > 0.07:
        return
    for _ in range(rnd.randint(2, 5)):
        y = rnd.uniform(0, h)
        x = rnd.uniform(0, w * 0.7)
        col = rnd.choice(("#00f0ff", "#ff2a6d", LCD))
        c.create_rectangle(x, y, x + rnd.uniform(40, w * 0.4), y + rnd.choice((1, 2, 3, 5)), outline="",
                           fill=mix_color(LCD_BG, col, 0.55))


def _fx_lamp(c, w, h, on):
    """On Air Red: the ON AIR lamp glows and breathes while on air."""
    import math
    import time
    if not on:
        return
    p = 0.5 + 0.5 * math.sin(time.monotonic() * 2.2)
    for d, k in ((9, 0.10), (6, 0.2), (3, 0.35)):
        bx0, bx1 = badge_box(c, w)
        c.create_rectangle(bx0 - d, 8 - d, bx1 + d, 28 + d, outline="",
                           fill=mix_color(LCD_BG, RED, k * (0.5 + 0.5 * p)))


def _fx_bubbles(c, w, h, on):
    """Ocean: bubbles rising and wobbling."""
    import math
    import time
    t = time.monotonic()
    col = mix_color(LCD_BG, LCD, 0.35)
    for px, py, speed, size, ph in _particles("bubbles", 20, 11, lambda r: (
            r.random(), r.random(), r.uniform(6, 16), r.choice((2, 3, 3, 4, 5)), r.random() * 6.3)):
        y = h + 6 - (py * (h + 12) + speed * t) % (h + 12)
        x = (px * w + math.sin(t * 1.3 + ph) * 4) % w
        c.create_oval(x, y, x + size, y + size, outline=col)


def _fx_stars(c, w, h, on):
    """Star field drifting to the left, twinkling."""
    import math
    import time
    t = time.monotonic()
    for px, py, speed, size, ph in _particles("stars", 40, 21, lambda r: (
            r.random(), r.random(), r.uniform(3, 14), r.choice((1, 1, 1, 2)), r.random() * 6.3)):
        x = (px * w - speed * t) % w
        k = 0.25 + 0.25 * (1 + math.sin(t * 2 + ph)) / 2 + speed / 40
        c.create_rectangle(x, py * h, x + size, py * h + size, outline="", fill=mix_color(LCD_BG, LCD, min(0.7, k)))


def _fx_scanlines(c, w, h, on):
    """Old CRT: fine lines and a slow bright band rolling down."""
    import time
    col = mix_color(LCD_BG, LCD, 0.07)
    for y in range(0, int(h), 3):
        c.create_line(0, y, w, y, fill=col)
    by = (time.monotonic() * 25) % (h + 40) - 20
    c.create_rectangle(0, by, w, by + 16, outline="", fill=mix_color(LCD_BG, LCD, 0.06))


def _fx_fireflies(c, w, h, on):
    """Fireflies wandering, lighting up and going out."""
    import math
    import time
    t = time.monotonic()
    glow = mix_color(AMBER, LCD, 0.3)
    for px, py, sp, ph in _particles("fireflies", 14, 31, lambda r: (
            r.random(), r.random(), r.uniform(0.15, 0.4), r.random() * 6.3)):
        x = (px * w + math.sin(t * sp + ph) * 30) % w
        y = (py * h + math.cos(t * sp * 1.3 + ph) * 18) % h
        k = max(0.0, math.sin(t * sp * 4 + ph * 2))
        if k < 0.05:
            continue
        c.create_oval(x - 4, y - 4, x + 4, y + 4, outline="", fill=mix_color(LCD_BG, glow, 0.18 * k))
        c.create_oval(x - 1.5, y - 1.5, x + 1.5, y + 1.5, outline="", fill=mix_color(LCD_BG, glow, 0.85 * k))


def _fx_aurora(c, w, h, on):
    """Northern lights: soft bands slowly waving."""
    import math
    import time
    t = time.monotonic() * 0.5
    for i, (col, k) in enumerate(((CYAN, 0.14), (VIOLET, 0.11), (LCD, 0.10))):
        base = h * (0.22 + i * 0.13)
        pts = []
        for x in range(-20, int(w) + 40, 20):
            pts += [x, base + 10 * math.sin(x / 55 + t + i * 1.7) + 5 * math.sin(x / 23 - t * 1.3 + i)]
        c.create_line(*pts, fill=mix_color(LCD_BG, col, k), width=12 * SCALE, smooth=True, capstyle="round")


_NOTES = "♪♫♩♬"


def _fx_notes(c, w, h, on):
    """Music notes rising slowly and fading out, only while it plays."""
    import math
    import time
    if not on:
        return
    t = time.monotonic()
    for i, (px, py, speed, ph) in enumerate(_particles("notes", 10, 41, lambda r: (
            r.random(), r.random(), r.uniform(6, 14), r.random() * 6.3))):
        p = (py + speed * t / (h + 20)) % 1
        y = h + 10 - p * (h + 20)
        x = (px * w + math.sin(t + ph) * 6) % w
        c.create_text(x, y, text=_NOTES[i % len(_NOTES)], fill=mix_color(LCD_BG, LCD, 0.05 + 0.35 * (1 - p)),
                      font=LCD_SMALL)


def _fx_vinyl(c, w, h, on):
    """A record behind the text, its shine turning while it plays."""
    import time
    cx, cy = w * 0.6, h * 0.42
    r = min(h * 0.36, 56)
    groove = mix_color(LCD_BG, LCD, 0.09)
    c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=mix_color(LCD_BG, LCD, 0.16))
    for k in (0.85, 0.7, 0.55):
        c.create_oval(cx - r * k, cy - r * k, cx + r * k, cy + r * k, outline=groove)
    lr = r * 0.3
    c.create_oval(cx - lr, cy - lr, cx + lr, cy + lr, outline="", fill=mix_color(LCD_BG, RED, 0.22))
    c.create_oval(cx - 2, cy - 2, cx + 2, cy + 2, outline="", fill=LCD_BG)
    a = (time.monotonic() * 120) % 360 if on else 30
    for start in (a, a + 180):
        c.create_arc(cx - r * 0.92, cy - r * 0.92, cx + r * 0.92, cy + r * 0.92, start=start, extent=25,
                     style="arc", outline=mix_color(LCD_BG, LCD, 0.3), width=2 * SCALE)


def _fx_drops(c, w, h, on):
    """Rain: slanted drops falling."""
    import time
    t = time.monotonic()
    col = mix_color(LCD_BG, CYAN, 0.3)
    for px, py, speed in _particles("drops", 30, 51, lambda r: (r.random(), r.random(), r.uniform(90, 160))):
        y = (py * (h + 20) + speed * t) % (h + 20) - 10
        x = (px * (w + 40) - speed * t * 0.25) % (w + 40) - 20
        c.create_line(x, y, x - 2, y + 7, fill=col)


def draw_snow(c, w, h):
    """XMAS: flakes falling slowly behind the display text; worked out from the clock, nothing to keep."""
    if not SNOW or not EFFECTS:
        return
    import math
    import random
    import time
    if not _FLAKES:
        rnd = random.Random(25)
        _FLAKES.extend((rnd.random(), rnd.random(), rnd.uniform(8, 22), rnd.choice((1, 1, 2, 2, 3)), rnd.random() * 6.3)
                       for _ in range(45))
    t = time.monotonic()
    for fx, fy, speed, size, ph in _FLAKES:
        y = (fy * (h + 10) + speed * t) % (h + 10) - 5
        x = (fx * w + math.sin(t * 0.6 + ph) * 6) % w
        c.create_oval(x, y, x + size, y + size, fill="#e8f4ff" if size > 1 else "#9fb8c8", outline="")


def draw_badge(c, w, text, on, blink, color=None):
    """ON AIR / PLAYING style box next to the meters."""
    color = color or RED
    x0, x1 = badge_box(c, w)
    if on:
        c.create_rectangle(x0, 8, x1, 28, outline=color, fill=color if blink else LCD_BG)
        c.create_text((x0 + x1) / 2, 18, text=text, fill=LCD_BG if blink else color, font=LCD_BOLD)
    else:
        c.create_rectangle(x0, 8, x1, 28, outline=LCD_DIM)
        c.create_text((x0 + x1) / 2, 18, text=text, fill=LCD_DIM, font=LCD_BOLD)


def restore_geometry(root, g, zoomed, default, min_wh=(0, 0)):
    """Last size and place ("WxH+X+Y"), the place only if still on a screen; default "WxH" otherwise."""
    import re
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    m = re.fullmatch(r"(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)", g or "")
    try:
        # Tk writes a window left of the screen as "+-10"
        w, h, x, y = (int(v.replace("+-", "-").lstrip("+")) for v in m.groups())
        w, h = min(max(w, min_wh[0]), sw), min(max(h, min_wh[1]), sh)
        on = -w + 120 < x < sw - 120 and 0 <= y < sh - 80  # a monitor may be gone
        root.geometry(f"{w}x{h}+{x}+{y}" if on else f"{w}x{h}")
    except Exception:
        if default:
            root.geometry(default)
    if zoomed:
        try:
            root.state("zoomed")
        except tk.TclError:
            root.attributes("-zoomed", True)  # Linux


def window_place(root):
    """(geometry or None when not a normal window, zoomed)."""
    try:
        zoomed = root.state() == "zoomed" or bool(root.attributes("-zoomed"))
    except tk.TclError:
        zoomed = root.state() == "zoomed"
    return (root.geometry() if not zoomed and root.state() == "normal" else None), zoomed


def track_geometry(root, on_change, wait_ms=1000):
    """on_change(geometry or None, zoomed) a second after the window is moved or resized: kept even
    if the program does not close cleanly."""
    st = {"job": None, "last": window_place(root)}

    def fire():
        st["job"] = None
        now = window_place(root)
        if now != st["last"] and (now[0] or now[1]):  # minimized: nothing
            st["last"] = now
            on_change(*now)

    def moved(ev):
        if ev.widget is root:
            if st["job"]:
                root.after_cancel(st["job"])
            st["job"] = root.after(wait_ms, fire)

    root.bind("<Configure>", moved, add="+")


def merge_json(path, kv):
    """Write only these keys into a JSON file, the rest as it is there."""
    import json
    import os
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    d.update(kv)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=2)
        os.replace(tmp, path)
    except OSError:
        pass


def copy_text(root, text):
    root.clipboard_clear()
    root.clipboard_append(text)
    root.update_idletasks()


def context_menu(root, event, items):
    """Dark right-click menu; items = [(label, callback) or None for a separator]."""
    m = tk.Menu(root, tearoff=0, bg=PANEL, fg=TEXT, activebackground=EDGE, activeforeground=LCD,
                bd=1, relief="flat", font=UI_FONT)
    last_sep = True
    for it in items:
        if it is None:
            if not last_sep:
                m.add_separator()
            last_sep = True
        else:
            m.add_command(label=it[0], command=it[1])
            last_sep = False
    global _MENU
    if _MENU is not None:  # one menu at a time
        try:
            _MENU.unpost()
            _MENU.destroy()
        except tk.TclError:
            pass
    _MENU = m
    m.bind("<Escape>", lambda e: m.unpost())
    if root.tk.call("tk", "windowingsystem") == "win32":
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()
    else:
        # X11: tk_popup returns at once, the grab must stay or a click outside never closes the menu
        m.tk_popup(event.x_root, event.y_root)
        root.after(400, _watch_menu, root, m, 0)


def _watch_menu(root, m, misses):
    # X11 menus are free windows: close it when the app loses focus (other desktop, other window)
    try:
        if not m.winfo_ismapped():
            return
        try:
            focused = root.focus_get() is not None
        except (KeyError, tk.TclError):
            focused = True
        misses = 0 if focused else misses + 1
        if misses >= 2:
            m.unpost()
            m.grab_release()
            return
        root.after(250, _watch_menu, root, m, misses)
    except tk.TclError:
        pass


_MENU = None


def update_banner(root, before, current, log=None):
    """Hidden bar shown above `before` when GitHub has a newer version; click opens the repo."""
    import queue
    import webbrowser
    import update_check
    found = queue.Queue()
    bar = tk.Label(root, text="", bg=PANEL, fg=AMBER, font=UI_FONT, anchor="w", cursor="hand2", padx=8, pady=3)
    bar.bind("<Button-1>", lambda ev: webbrowser.open(update_check.REPO_URL))
    bar.before = before  # the window can rebuild its widgets: it moves this then

    def poll():
        try:
            v = found.get_nowait()
            bar.configure(text=f"radio-lxst {v} is out (you have {current}) - click to open {update_check.REPO_URL}")
            if not bar.winfo_ismapped():
                bar.pack(fill="x", padx=8, pady=(0, 4), before=bar.before)
            if log:
                log(f"New version {v} on GitHub: {update_check.REPO_URL}")
        except queue.Empty:
            pass
        root.after(2000, poll)
    update_check.watch(current, found.put)
    root.after(2000, poll)
    return bar


def rns_lost():
    import rns_watch
    return rns_watch.lost()


def usage_watch(root, label):
    """CPU and RAM of this program and its children (ffmpeg, BPM analysis) in `label` every 2 s; needs psutil."""
    procs = {}

    def tick():
        try:
            import psutil
            me = procs.get("me") or procs.setdefault("me", psutil.Process())
            cpu, ram, seen = 0.0, 0, {"me"}
            for p in [me] + me.children(recursive=True):
                q = procs.setdefault(p.pid, p)  # same object: cpu_percent counts since the last call
                seen.add(p.pid)
                try:
                    cpu += q.cpu_percent(None)
                    ram += q.memory_info().rss
                except psutil.Error:
                    pass
            for k in set(procs) - seen:
                del procs[k]
            label.configure(text=f"CPU {cpu / (psutil.cpu_count() or 1):.0f}%   RAM {ram / 2**20:.0f} MB")
        except Exception:
            return  # no psutil: nothing shown
        root.after(2000, tick)

    tick()


def rns_watch(root, before):
    """Red bar above `before` while the shared RNS instance is gone, green for 5 s when it is back."""
    import time
    import rns_watch as rw
    rw.start()
    bar = tk.Label(root, text="", bg=RED, fg="#ffffff", font=UI_FONT, anchor="w", padx=8, pady=3)
    state = {"lost": False, "since": 0.0, "hide": 0.0}
    bar.before = before

    def show():
        if not bar.winfo_ismapped():
            bar.pack(fill="x", padx=8, pady=(0, 4), before=bar.before)

    def poll():
        lost = rw.lost()
        now = time.time()
        if lost and not state["lost"]:
            state["since"] = now
        elif not lost and state["lost"]:
            bar.configure(bg="#1f8a3a", text=f"Reticulum shared instance back after {hms(now - state['since'])}"
                                               " - network connection ready!")
            state["hide"] = now + 5
            show()
        if lost:
            bar.configure(bg=RED, text=f"Reticulum shared instance lost {hms(now - state['since'])} ago"
                                       " - waiting to reconnect... (is the rnsd instance running?)")
            state["hide"] = 0.0
            show()
        elif state["hide"] and now >= state["hide"]:
            state["hide"] = 0.0
            bar.pack_forget()
        state["lost"] = lost
        root.after(1000, poll)
    root.after(1000, poll)
    return bar


def about_tab(nb, app, current, icon=None):
    """About tab: icon and name, version, repo link, update check each time the tab is shown."""
    import os
    import threading
    import webbrowser
    import update_check
    f = ttk.Frame(nb, padding=16)
    head = tk.Frame(f, bg=PANEL)
    head.pack(pady=(8, 2))
    if icon:
        try:
            img = tk.PhotoImage(file=os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", f"{icon}-64.png"))
            tk.Label(head, image=img, bg=PANEL).pack(pady=(0, 6))
            head._img = img  # Tk drops images without a Python reference
        except Exception:
            pass
    tk.Label(head, text=app, bg=PANEL, fg=LCD, font=TITLE_FONT).pack()
    tk.Label(f, text=f"version {current}", bg=PANEL, fg=TEXT, font=UI_FONT).pack()
    tk.Label(f, text="internet radio over Reticulum (LXST)", bg=PANEL, fg=DIM, font=UI_FONT).pack(pady=(2, 12))
    link = tk.Label(f, text=update_check.REPO_URL, bg=PANEL, fg=AMBER, font=UI_FONT, cursor="hand2")
    link.pack()
    link.bind("<Button-1>", lambda ev: webbrowser.open(update_check.REPO_URL))
    status = tk.Label(f, text="", bg=PANEL, fg=DIM, font=UI_FONT)
    status.pack(pady=(12, 0))
    res = []

    def show(v):
        if v is None:
            status.configure(text="update check failed (no internet?)", fg=DIM)
        elif update_check.newer(v, current):
            status.configure(text=f"new version {v} available - click the link above", fg=AMBER)
        else:
            status.configure(text=f"up to date (GitHub has {v})", fg=LCD)

    def poll():
        if res:
            show(res.pop())
        else:
            f.after(300, poll)

    def check(ev=None):
        if status.cget("text").startswith("checking"):
            return
        status.configure(text="checking GitHub for updates...", fg=DIM)
        threading.Thread(target=lambda: res.append(update_check.latest_version()), daemon=True).start()
        f.after(300, poll)
    f.bind("<Map>", check)
    return f


def hash_of(name, identity_hash_hex):
    """Destination hash (hex) of an aspect like 'lxmf.delivery' for an identity hash."""
    import RNS
    return RNS.Destination.hash_from_name_and_identity(name, bytes.fromhex(identity_hash_hex)).hex()


class LogBox:
    def __init__(self, parent):
        self.text = tk.Text(parent, bg=LCD_BG, fg=LCD, font=LOG_FONT, relief="flat", wrap="word",
                            insertbackground=LCD, height=10)
        sb = ttk.Scrollbar(parent, command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set, state="disabled")
        sb.pack(side="right", fill="y")
        self.text.pack(fill="both", expand=True)

    def add(self, line):
        t = self.text
        t.configure(state="normal")
        t.insert("end", line.rstrip() + "\n")
        if int(t.index("end-1c").split(".")[0]) > 600:
            t.delete("1.0", "100.0")
        t.see("end")
        t.configure(state="disabled")


class CommandList:
    """Ready commands in a list laid over a box (not a popdown): a click puts one in the entry, an UPPERCASE
    last word (TEXT, TRACK, M:SS) comes selected to type over. Esc closes it."""

    def __init__(self, over, entry, var, items, title="Admin commands - click one to use it, Esc to close"):
        self.entry, self.var = entry, var
        self.frame = tk.Frame(over, bg=PANEL, highlightthickness=1, highlightbackground=AMBER)
        tk.Label(self.frame, text=title, bg=PANEL, fg=AMBER, font=UI_FONT, anchor="w").pack(fill="x", padx=6, pady=(4, 2))
        lb = tk.Listbox(self.frame, bg=PANEL, fg=TEXT, font=LOG_FONT, relief="flat", highlightthickness=0,
                        selectbackground=AMBER, selectforeground=PANEL, activestyle="none", exportselection=False)
        sb = ttk.Scrollbar(self.frame, command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        lb.pack(fill="both", expand=True, padx=(6, 0), pady=(0, 4))
        lb.insert("end", *items)
        lb.bind("<ButtonRelease-1>", lambda ev: self.pick())
        lb.bind("<Return>", lambda ev: self.pick())
        lb.bind("<Escape>", lambda ev: self.hide())
        entry.bind("<Escape>", lambda ev: self.hide(), add="+")
        self.lb = lb

    def show(self):
        self.frame.place(x=0, y=0, relwidth=1, relheight=1)
        self.frame.lift()
        self.lb.focus_set()
        if not self.lb.curselection():
            self.lb.selection_set(0)
            self.lb.activate(0)

    def hide(self):
        if self.frame.winfo_ismapped():
            self.frame.place_forget()
            self.entry.focus_set()

    def toggle(self):
        self.hide() if self.frame.winfo_ismapped() else self.show()

    def is_open(self):
        return self.frame.winfo_ismapped()

    def pick(self):
        sel = self.lb.curselection()
        if not sel:
            return
        self.var.set(self.lb.get(sel[0]))
        self.hide()
        line = self.var.get()
        box = self.entry
        box.focus_set()
        box.selection_clear()
        box.icursor("end")
        # the first run of UPPERCASE words is selected to be typed over (G1 ... G7 together, TRACK of "TRACK to POS")
        spans, pos = [], 0
        for w in line.split(" "):
            if pos and any(ch.isupper() for ch in w) and not any(ch.islower() for ch in w):
                spans.append((pos, pos + len(w)))
            elif spans:
                break
            pos += len(w) + 1
        if spans:
            box.selection_range(spans[0][0], spans[-1][1])
            box.icursor(spans[-1][1])


def micron_to_text(t, page, width=88):
    """A micron page into a Text widget: colours, bold, underline, alignment, dividers, links (a preview, not NomadNet)."""
    import tkinter.font as tkfont
    base = tkfont.Font(font=t.cget("font"))
    tags = {}

    def tag(fg, bg, bold, under, align):
        key = (fg, bg, bold, under, align)
        if key not in tags:
            name = f"m{len(tags)}"
            f = base.copy()
            f.configure(weight="bold" if bold else "normal", underline=under)
            opts = {"font": f, "justify": {"c": "center", "r": "right"}.get(align, "left")}
            if fg:
                opts["foreground"] = fg
            if bg:
                opts["background"] = bg
            t.tag_configure(name, **opts)
            t._micron_fonts = getattr(t, "_micron_fonts", []) + [f]  # fonts must outlive this call
            tags[key] = name
        return tags[key]

    def col(h):
        return "#" + "".join(c * 2 for c in h) if len(h) == 3 else "#" + h

    st = {"fg": None, "bg": None, "bold": False, "under": False, "align": "l"}
    literal = False
    for line in page.replace("\r", "").split("\n"):
        if line.strip() == "`=":
            literal = not literal
            continue
        if literal:
            t.insert("end", line + "\n", tag(st["fg"], st["bg"], False, False, st["align"]))
            continue
        if line.startswith("#"):
            continue
        if line == "-" or (len(line) == 2 and line[0] == "-"):
            ch = line[1] if len(line) == 2 else "─"
            t.insert("end", ch * width + "\n", tag("#666666", None, False, False, "l"))
            continue
        head = 0
        while line.startswith(">"):
            head += 1
            line = line[1:]
        i, out = 0, []
        while i < len(line):
            c = line[i]
            if c == "\\" and i + 1 < len(line):
                out.append((line[i + 1], dict(st)))
                i += 2
                continue
            if c == "`" and i + 1 < len(line):
                n = line[i + 1]
                if n == "F" and i + 4 < len(line) + 0:
                    st["fg"] = col(line[i + 2:i + 5])
                    i += 5
                elif n == "f":
                    st["fg"] = None
                    i += 2
                elif n == "B":
                    st["bg"] = col(line[i + 2:i + 5])
                    i += 5
                elif n == "b":
                    st["bg"] = None
                    i += 2
                elif n == "!":
                    st["bold"] = not st["bold"]
                    i += 2
                elif n == "_":
                    st["under"] = not st["under"]
                    i += 2
                elif n == "*":
                    i += 2
                elif n == "`":
                    st.update(fg=None, bg=None, bold=False, under=False, align="l")
                    i += 2
                elif n in "clr":
                    st["align"] = n
                    i += 2
                elif n == "a":
                    st["align"] = "l"
                    i += 2
                elif n == "[":
                    end = line.find("]", i)
                    end = len(line) if end < 0 else end
                    label = line[i + 2:end].split("`")[0] or line[i + 2:end]
                    for ch in label:
                        out.append((ch, dict(st, fg="#6cb6ff", under=True)))
                    i = end + 1
                elif n == "<":
                    end = line.find(">", i)
                    i = len(line) if end < 0 else end + 1
                else:
                    i += 2
                continue
            out.append((c, dict(st)))
            i += 1
        if head:
            text = "".join(ch for ch, _ in out)
            t.insert("end", " " + text + " \n", tag("#222222", "#bbbbbb", True, False, st["align"]))
            continue
        # a plain zero-width first character: Tk paints a centred line's left margin with the first tag's background
        if any(s["bg"] for _, s in out[:1]):
            t.insert("end", "\u200b", tag(None, None, False, False, st["align"]))
        for ch, s in out:
            t.insert("end", ch, tag(s["fg"], s["bg"], s["bold"] or False, s["under"], st["align"]))
        t.insert("end", "\n", tag(None, None, False, False, st["align"]))


# ---- custom themes: colours, bar and effect taken from different themes, saved in custom_themes.json ----

COLOR_KEYS = ("BG", "PANEL", "EDGE", "TEXT", "DIM", "LCD_BG", "LCD", "LCD_DIM", "RED", "AMBER", "CYAN", "VIOLET",
              "ACTIVE", "VU_OFF")
COLOR_NAMES = {"BG": "Window", "PANEL": "Panels", "EDGE": "Borders, buttons", "TEXT": "Text", "DIM": "Dim text",
               "LCD_BG": "Display background", "LCD": "Display text", "LCD_DIM": "Display dim",
               "RED": "Red (on air, peaks)", "AMBER": "Amber (warnings)", "CYAN": "Cyan", "VIOLET": "Violet",
               "ACTIVE": "Button under mouse", "VU_OFF": "Meter, unlit"}
BUILTIN_THEMES = tuple(THEMES)
CUSTOM_THEMES = {}  # name -> parts, as saved in the file
CUSTOM_FILE = None  # set by load_custom_themes


def _custom_path():
    import os
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "custom_themes.json")


def _is_color(v):
    import re
    return isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v) is not None


def theme_parts(name):
    """Everything a theme is made of, as the editor and the file keep it."""
    t = THEMES.get(name, {})
    p = {k: t.get(k, _BASE[k]) for k in COLOR_KEYS}
    p.update(UI=list(t.get("UI", ())), MONO=list(t.get("MONO", ())), BOLD=bool(t.get("BOLD", False)),
             SNOW=bool(t.get("SNOW", False)), BAR=BAR_STYLES.get(name, "classic"), FX=FX_STYLES.get(name, "none"))
    return p


def _clean_parts(p):
    """Parts from the file: anything missing or wrong comes from Classic."""
    q = theme_parts("Classic")
    if not isinstance(p, dict):
        return q
    for k in COLOR_KEYS:
        if _is_color(p.get(k)):
            q[k] = p[k].lower()
    for k in ("UI", "MONO"):
        if isinstance(p.get(k), list):
            q[k] = [str(f) for f in p[k] if isinstance(f, str)][:3]
    q["BOLD"], q["SNOW"] = bool(p.get("BOLD", False)), bool(p.get("SNOW", False))
    q["BAR"] = p.get("BAR") if p.get("BAR") in BAR_CHOICES else "classic"
    q["FX"] = p.get("FX") if p.get("FX") in FX_CHOICES else "none"
    return q


def _register(name, p):
    t = {k: p[k] for k in COLOR_KEYS}
    if p["UI"]:
        t["UI"] = tuple(p["UI"])
    if p["MONO"]:
        t["MONO"] = tuple(p["MONO"])
    t["BOLD"], t["SNOW"] = p["BOLD"], p["SNOW"]
    THEMES[name], BAR_STYLES[name], FX_STYLES[name] = t, p["BAR"], p["FX"]
    CUSTOM_THEMES[name] = p


def load_custom_themes():
    """Reads custom_themes.json (the station, player and remote share it); a theme in use stays even if gone."""
    import json
    global CUSTOM_FILE
    CUSTOM_FILE = _custom_path()
    try:
        with open(CUSTOM_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    for name in list(CUSTOM_THEMES):
        if name not in data and name != THEME:
            CUSTOM_THEMES.pop(name)
            THEMES.pop(name, None)
            BAR_STYLES.pop(name, None)
            FX_STYLES.pop(name, None)
    for name, p in data.items():
        name = str(name).strip()[:24]
        if name and name not in BUILTIN_THEMES:
            _register(name, _clean_parts(p))


def theme_names():
    """For the theme menus: built-in themes then the custom ones, read again (another window may have saved)."""
    load_custom_themes()
    return list(THEMES)


def _save_custom_file():
    import json
    import os
    tmp = CUSTOM_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(CUSTOM_THEMES, f, indent=1)
    os.replace(tmp, CUSTOM_FILE)


def save_custom_theme(name, parts):
    load_custom_themes()  # keep what another window saved meanwhile
    _register(name, _clean_parts(parts))
    _save_custom_file()


def delete_custom_theme(name):
    load_custom_themes()
    CUSTOM_THEMES.pop(name, None)
    THEMES.pop(name, None)
    BAR_STYLES.pop(name, None)
    FX_STYLES.pop(name, None)
    _save_custom_file()


def _hsv(h, s, v):
    import colorsys
    return "#" + "".join(f"{round(x * 255):02x}" for x in colorsys.hsv_to_rgb(h % 1.0, s, v))


def random_palette(rnd):
    """A new readable palette: dark or light, one hue for the window, another for the display."""
    h, a = rnd.random(), rnd.random()
    acc = lambda dh, s, v: _hsv(a + dh, s, v)  # noqa: E731
    if rnd.random() < 0.75:  # dark
        return dict(BG=_hsv(h, 0.45, 0.11), PANEL=_hsv(h, 0.42, 0.15), EDGE=_hsv(h, 0.40, 0.32),
                    TEXT=_hsv(h, 0.08, 0.95), DIM=_hsv(h, 0.22, 0.66), LCD_BG=_hsv(h, 0.55, 0.05),
                    LCD=acc(0, 0.70, 1.0), LCD_DIM=acc(0, 0.70, 0.48), RED=_hsv(0.98, 0.70, 1.0),
                    AMBER=_hsv(0.11, 0.62, 1.0), CYAN=acc(0.5, 0.40, 1.0), VIOLET=acc(0.25, 0.38, 1.0),
                    ACTIVE=_hsv(h, 0.40, 0.42), VU_OFF=_hsv(h, 0.50, 0.09))
    return dict(BG=_hsv(h, 0.10, 0.87), PANEL=_hsv(h, 0.05, 0.96), EDGE=_hsv(h, 0.15, 0.74),
                TEXT=_hsv(h, 0.30, 0.13), DIM=_hsv(h, 0.20, 0.45), LCD_BG=_hsv(h, 0.12, 0.85),
                LCD=acc(0, 0.85, 0.32), LCD_DIM=acc(0, 0.30, 0.58), RED=_hsv(0.0, 0.80, 0.76),
                AMBER=_hsv(0.09, 1.0, 0.62), CYAN=acc(0.5, 1.0, 0.52), VIOLET=acc(0.25, 0.60, 0.65),
                ACTIVE=_hsv(h, 0.08, 0.83), VU_OFF=_hsv(h, 0.15, 0.76))


THEME_FILE_TAG = "radio-lxst-theme"  # marks an exported theme file


def check_parts(p):
    """Parts from a file someone gives us: all colours must be there and valid. (parts, notes) or ValueError."""
    if not isinstance(p, dict):
        raise ValueError("not a theme")
    bad = [k for k in COLOR_KEYS if not _is_color(p.get(k))]
    if bad:
        raise ValueError("missing or wrong colours: " + ", ".join(bad))
    notes = []
    if "BAR" in p and p["BAR"] not in BAR_CHOICES:
        notes.append(f"unknown bar {str(p['BAR'])[:20]!r}, classic used")
    if "FX" in p and p["FX"] not in FX_CHOICES:
        notes.append(f"unknown effect {str(p['FX'])[:20]!r}, none used")
    return _clean_parts(p), notes


def theme_text(name, parts):
    """An exported theme as text: the file Export writes, the text Copy puts on the clipboard."""
    import json
    return json.dumps({THEME_FILE_TAG: 1, "name": name, "theme": _clean_parts(parts)}, indent=1)


def export_theme(path, name, parts):
    with open(path, "w", encoding="utf-8") as f:
        f.write(theme_text(name, parts))


def read_theme_file(path):
    """[(name, parts, notes)] from an exported theme or a whole custom_themes.json; ValueError says what is wrong."""
    import os
    if os.path.getsize(path) > 1_000_000:
        raise ValueError("file too big for a theme")
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except UnicodeDecodeError:
        raise ValueError("not a theme file (not JSON)")
    return read_theme_text(text, from_file=True)


def read_theme_text(text, from_file=False):
    """Same as read_theme_file, from text: a copied theme, also with words or a code block around it."""
    import json
    if len(text) > 1_000_000:
        raise ValueError("too much text for a theme")
    a, b = text.find("{"), text.rfind("}")
    try:
        data = json.loads(text[a:b + 1]) if 0 <= a < b else None
    except ValueError:
        data = None
    if data is None:
        raise ValueError("not a theme file (not JSON)" if from_file else
                         "no theme in the text (copy one with Copy in the theme editor)")
    if isinstance(data, dict) and THEME_FILE_TAG in data:
        items = [(data.get("name"), data.get("theme"))]
    elif isinstance(data, dict):
        items = list(data.items())
    else:
        raise ValueError("not a theme file")
    out = []
    for name, p in items:
        name = str(name or "").strip()[:24] or "Imported"
        try:
            parts, notes = check_parts(p)
        except ValueError as e:
            raise ValueError(f"{name}: {e}")
        out.append((name, parts, notes))
    if not out:
        raise ValueError("no themes in the file")
    return out


def _import_name(name, taken):
    """A name that is not a built-in theme nor in taken: 'Name 2', 'Name 3'..."""
    base, n, new = name[:21], 2, name
    while new in BUILTIN_THEMES or new in taken:
        new = f"{base} {n}"
        n += 1
    return new


def _next_custom_name():
    n = 1
    while f"Custom{n}" in THEMES:
        n += 1
    return f"Custom{n}"


def _with_parts(parts, fn):
    """Runs a drawing function with the colours of parts in place of the theme's, then puts them back."""
    g = globals()
    keep = {k: g[k] for k in COLOR_KEYS + ("SNOW", "EFFECTS")}
    try:
        g.update({k: parts[k] for k in COLOR_KEYS})
        g["SNOW"], g["EFFECTS"] = parts["SNOW"], True
        fn()
    finally:
        g.update(keep)


def theme_editor(root, on_saved):
    """Theme editor window. on_saved(name): the theme to use now (rebuilds the windows, this one included)."""
    from tkinter import colorchooser
    import math
    import time

    win = tk.Toplevel(root, bg=BG)
    win.title("Theme editor")
    win.transient(root)
    p = theme_parts(THEME)
    v_start = tk.StringVar(value=THEME)
    v_colors = tk.StringVar(value=THEME)
    v_bar = tk.StringVar(value=p["BAR"])
    v_fx = tk.StringVar(value=p["FX"])
    v_fonts = tk.StringVar(value=THEME)
    v_snow = tk.BooleanVar(value=p["SNOW"])
    v_bold = tk.BooleanVar(value=p["BOLD"])
    v_name = tk.StringVar(value=THEME if THEME in CUSTOM_THEMES else _next_custom_name())
    v_hex = {k: tk.StringVar(value=p[k]) for k in COLOR_KEYS}
    swatch = {}
    status = tk.StringVar(value="")

    f = ttk.Frame(win, padding=10)
    f.pack(fill="both", expand=True)
    names = list(THEMES)

    def combo(row, col, text, var, values, cmd, width=14):
        ttk.Label(f, text=text).grid(row=row, column=col, sticky="w", padx=(0, 6), pady=2)
        cb = ttk.Combobox(f, textvariable=var, values=values, width=width, state="readonly")
        cb.grid(row=row, column=col + 1, sticky="w", pady=2)
        cb.bind("<<ComboboxSelected>>", lambda e: cmd())
        return cb

    def show_colors():
        for k in COLOR_KEYS:
            v_hex[k].set(p[k])
            swatch[k].configure(bg=p[k])

    def pick_start():
        nonlocal p
        n = v_start.get()
        p = theme_parts(n)
        for var in (v_colors, v_fonts):
            var.set(n)
        v_bar.set(p["BAR"])
        v_fx.set(p["FX"])
        v_snow.set(p["SNOW"])
        v_bold.set(p["BOLD"])
        if n in CUSTOM_THEMES:
            v_name.set(n)
        show_colors()

    def pick_colors():
        q = theme_parts(v_colors.get())
        p.update({k: q[k] for k in COLOR_KEYS})
        show_colors()

    def pick_fonts():
        q = theme_parts(v_fonts.get())
        p.update(UI=q["UI"], MONO=q["MONO"], BOLD=q["BOLD"])
        v_bold.set(q["BOLD"])

    def pick_misc():
        p.update(BAR=v_bar.get(), FX=v_fx.get(), SNOW=v_snow.get(), BOLD=v_bold.get())

    combo(0, 0, "Start from", v_start, names, pick_start)
    ttk.Label(f, text="everything from one theme, then change the parts", style="Dim.TLabel").grid(
        row=0, column=2, columnspan=3, sticky="w", padx=8)
    combo(1, 0, "Colours from", v_colors, names, pick_colors)
    combo(1, 3, "Progress bar", v_bar, list(BAR_CHOICES), pick_misc, width=10)
    combo(2, 0, "Fonts from", v_fonts, names, pick_fonts)
    combo(2, 3, "Effect", v_fx, list(FX_CHOICES), pick_misc, width=10)
    chk = ttk.Frame(f)
    chk.grid(row=3, column=1, columnspan=4, sticky="w", pady=2)
    ttk.Checkbutton(chk, text="Snow", variable=v_snow, command=pick_misc).pack(side="left")
    ttk.Checkbutton(chk, text="Bold fonts", variable=v_bold, command=pick_misc).pack(side="left", padx=12)
    ttk.Button(chk, text="Randomize colours", command=lambda: randomize_colors()).pack(side="left", padx=(24, 0))
    f.columnconfigure(2, minsize=px(20))

    cols = ttk.Frame(f)
    cols.grid(row=4, column=0, columnspan=5, sticky="w", pady=(10, 4))

    def set_hex(k):
        v = v_hex[k].get().strip()
        if not v.startswith("#"):
            v = "#" + v
        if _is_color(v):
            p[k] = v.lower()
            swatch[k].configure(bg=p[k])
        v_hex[k].set(p[k])

    def choose(k):
        c = colorchooser.askcolor(color=p[k], parent=win, title=COLOR_NAMES[k])
        if c and c[1]:
            p[k] = c[1].lower()
            v_hex[k].set(p[k])
            swatch[k].configure(bg=p[k])

    for i, k in enumerate(COLOR_KEYS):
        r, c0 = i % 7, (i // 7) * 4
        ttk.Label(cols, text=COLOR_NAMES[k]).grid(row=r, column=c0, sticky="w", padx=(0 if c0 == 0 else 16, 6), pady=1)
        sw = tk.Label(cols, width=4, bg=p[k], relief="solid", bd=1, cursor="hand2")
        sw.grid(row=r, column=c0 + 1, pady=1)
        sw.bind("<Button-1>", lambda e, k=k: choose(k))
        swatch[k] = sw
        en = ttk.Entry(cols, textvariable=v_hex[k], width=9)
        en.grid(row=r, column=c0 + 2, padx=(6, 0), pady=1)
        en.bind("<Return>", lambda e, k=k: set_hex(k))
        en.bind("<FocusOut>", lambda e, k=k: set_hex(k))

    ttk.Label(f, text="Preview (fonts change after saving)", style="Dim.TLabel").grid(
        row=5, column=0, columnspan=5, sticky="w", pady=(8, 2))
    prev = tk.Frame(f, bg=EDGE)
    prev.grid(row=6, column=0, columnspan=5, sticky="w")
    PW, LW, H = 170, 330, 150
    cp = tk.Canvas(prev, width=px(PW), height=px(H), highlightthickness=0)
    cp.pack(side="left")
    cl = tk.Canvas(prev, width=px(LW), height=px(H), highlightthickness=0)
    cl.pack(side="left", padx=(2, 0))

    def draw_panel():
        cp.delete("all")
        cp.create_rectangle(0, 0, PW, H, fill=BG, outline="")
        cp.create_rectangle(8, 8, PW - 8, H - 8, fill=PANEL, outline=EDGE)
        cp.create_text(18, 24, text="Text", fill=TEXT, anchor="w", font=UI_FONT)
        cp.create_text(18, 42, text="Dim text", fill=DIM, anchor="w", font=UI_FONT)
        for x, col, t in ((18, EDGE, "Button"), (88, ACTIVE, "Hover")):
            cp.create_rectangle(x, 56, x + 62, 78, fill=col, outline=EDGE)
            cp.create_text(x + 31, 67, text=t, fill=TEXT, font=UI_FONT)
        for i, (col, t) in enumerate(((RED, "Red"), (AMBER, "Amber"), (CYAN, "Cyan"), (VIOLET, "Violet"))):
            cp.create_text(18 + (i % 2) * 66, 98 + (i // 2) * 18, text=t, fill=col, anchor="w", font=UI_FONT)
        lcd_scale(cp)

    def draw_lcd():
        cl.delete("all")
        cl.create_rectangle(0, 0, LW, H, fill=LCD_BG, outline="")
        fx = globals().get("_fx_" + p["FX"])
        if fx:
            try:
                fx(cl, LW, H, True)
            except Exception:
                pass
        draw_snow(cl, LW, H)
        cl.create_text(12, 26, text="radio-lxst", fill=LCD, anchor="w", font=LCD_BIG)
        cl.create_text(12, 56, text="Artist - Track title", fill=LCD, anchor="w", font=LCD_SMALL)
        cl.create_text(12, 74, text="next: something else", fill=LCD_DIM, anchor="w", font=LCD_SMALL)
        t = time.monotonic()
        for ch in range(2):  # small L/R meters
            lvl = 10 + int(8 * (1 + math.sin(t * 3 + ch)))
            for s in range(26):
                x = LW - 60 + s * 2
                col = (RED if s >= 23 else AMBER if s >= 18 else LCD) if s < lvl else VU_OFF
                cl.create_rectangle(x, 14 + ch * 14, x + 1, 24 + ch * 14, fill=col, outline="")
        cl.create_line(0, 92, LW, 92, fill=LCD_DIM)
        frac = (t % 20) / 20
        bar = globals().get("_bar_" + p["BAR"], _bar_classic)
        try:
            bar(cl, 12, LW - 12, 112, frac, LCD, LCD_DIM, True)
        except Exception:
            _bar_classic(cl, 12, LW - 12, 112, frac, LCD, LCD_DIM, True)
        cl.create_text(12, 112 + BAR_HALF + TIMES_DY, text=_mss(frac * 200), anchor="w", fill=LCD, font=LCD_SMALL)
        cl.create_text(LW - 12, 112 + BAR_HALF + TIMES_DY, text="-" + _mss(200 - frac * 200) + " / 3:20",
                       anchor="e", fill=LCD, font=LCD_SMALL)
        lcd_scale(cl)

    job = [None]

    def tick():
        if not win.winfo_exists():
            return
        _with_parts(p, lambda: (draw_panel(), draw_lcd()))
        job[0] = win.after(120, tick)

    bot = ttk.Frame(f)
    bot.grid(row=7, column=0, columnspan=5, sticky="we", pady=(10, 0))
    ttk.Label(bot, text="Name").pack(side="left")
    ttk.Entry(bot, textvariable=v_name, width=18).pack(side="left", padx=6)

    def save():
        name = v_name.get().strip()[:24]
        if not name:
            status.set("Give the theme a name")
            return
        if name in BUILTIN_THEMES:
            status.set(f"{name} is a built-in theme: choose another name")
            return
        for k in COLOR_KEYS:
            set_hex(k)
        pick_misc()
        try:
            save_custom_theme(name, p)
        except OSError as e:
            status.set(f"Could not save: {e}")
            return
        close()
        on_saved(name)

    def delete():
        name = v_name.get().strip()
        if name not in CUSTOM_THEMES:
            status.set(f"{name or 'That'} is not a custom theme")
            return
        try:
            delete_custom_theme(name)
        except OSError as e:
            status.set(f"Could not save: {e}")
            return
        close()
        on_saved("Classic" if name == THEME else THEME)

    def close():
        if job[0]:
            win.after_cancel(job[0])
        win.destroy()

    def randomize():
        import random
        rnd = random.Random()
        names = list(THEMES)
        if rnd.random() < 0.5:
            v_colors.set(rnd.choice(names))
            pick_colors()
        else:  # colours made up here, the menu says so
            v_colors.set("(random)")
            p.update(random_palette(rnd))
            show_colors()
        v_fonts.set(rnd.choice(names))
        pick_fonts()
        v_bar.set(rnd.choice(BAR_CHOICES))
        v_fx.set(rnd.choice(FX_CHOICES))
        v_snow.set(rnd.random() < 0.15)
        pick_misc()

    def randomize_colors():
        """Only the colours, always made up: bar, effect and fonts stay."""
        import random
        v_colors.set("(random)")
        p.update(random_palette(random.Random()))
        show_colors()

    def load_parts(name, parts, note):
        nonlocal p
        p = dict(parts)
        for var in (v_start, v_colors, v_fonts):
            var.set("(imported)")
        v_bar.set(p["BAR"])
        v_fx.set(p["FX"])
        v_snow.set(p["SNOW"])
        v_bold.set(p["BOLD"])
        v_name.set(name)
        show_colors()
        status.set(note)

    def do_import():
        from tkinter import filedialog
        path = filedialog.askopenfilename(parent=win, title="Import theme",
                                          filetypes=[("Theme", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            items = read_theme_file(path)
        except (OSError, ValueError) as e:
            status.set(f"Not imported: {e}")
            return
        take_items(items)

    def do_paste():
        try:
            text = win.clipboard_get()
        except tk.TclError:
            text = ""
        try:
            items = read_theme_text(text)
        except ValueError as e:
            status.set(f"Not pasted: {e}")
            return
        take_items(items)

    def do_copy():
        for k in COLOR_KEYS:
            set_hex(k)
        pick_misc()
        name = v_name.get().strip()[:24] or "Custom"
        copy_text(win, theme_text(name, p))
        status.set(f"{name} copied: paste it in a GitHub Discussion or in Paste of another radio-lxst")

    def take_items(items):
        notes = "; ".join(n for _, _, ns in items for n in ns)
        if len(items) == 1:
            name, parts, _ = items[0]
            name = _import_name(name, ()) if name in BUILTIN_THEMES else name
            extra = f" ({name} exists: Save replaces it)" if name in CUSTOM_THEMES else ""
            load_parts(name, parts, f"Loaded {name}: Save and use to keep it{extra}" + (f". {notes}" if notes else ""))
            return
        load_custom_themes()
        taken, first = set(CUSTOM_THEMES), None
        try:
            for name, parts, _ in items:  # a whole custom_themes.json: all kept, none replaced
                name = _import_name(name, taken)
                taken.add(name)
                _register(name, parts)
                first = first or (name, parts)
            _save_custom_file()
        except OSError as e:
            status.set(f"Could not save: {e}")
            return
        load_parts(first[0], first[1], f"{len(items)} themes imported, in the Theme menus now"
                   + (f". {notes}" if notes else ""))

    def do_export():
        import re
        from tkinter import filedialog
        for k in COLOR_KEYS:
            set_hex(k)
        pick_misc()
        name = v_name.get().strip()[:24] or "Custom"
        path = filedialog.asksaveasfilename(parent=win, title="Export theme", defaultextension=".json",
                                            initialfile=re.sub(r"[^\w\- ]", "_", name) + ".json",
                                            filetypes=[("Theme", "*.json")])
        if not path:
            return
        try:
            export_theme(path, name, p)
        except OSError as e:
            status.set(f"Could not export: {e}")
            return
        status.set(f"Exported to {path}")

    btns = ttk.Frame(bot)
    btns.pack(side="left", fill="x", expand=True)
    for i, (text, cmd) in enumerate((("Randomize", randomize), ("Save and use", save), ("Delete", delete),
                                     ("Close", close), ("Import", do_import), ("Export", do_export),
                                     ("Copy", do_copy), ("Paste", do_paste))):  # two rows of four
        ttk.Button(btns, text=text, command=cmd).grid(row=i // 4, column=i % 4, sticky="ew",
                                                     padx=(0 if i % 4 == 0 else 6, 0), pady=(0 if i < 4 else 6, 0))
    for c in range(4):
        btns.columnconfigure(c, weight=1, uniform="themebtn")
    ttk.Label(f, textvariable=status, style="Dim.TLabel").grid(row=8, column=0, columnspan=5, sticky="w", pady=(4, 0))
    win.protocol("WM_DELETE_WINDOW", close)
    win.withdraw()  # placed over the middle of the window that opened it, then shown
    win.update_idletasks()
    x = root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2
    y = root.winfo_rooty() + (root.winfo_height() - win.winfo_reqheight()) // 2
    x = max(0, min(x, win.winfo_screenwidth() - win.winfo_reqwidth()))
    y = max(0, min(y, win.winfo_screenheight() - win.winfo_reqheight() - 40))
    win.geometry(f"+{x}+{y}")
    win.deiconify()
    tick()
    return win


load_custom_themes()
