"""
ui_kit - the app's look and feel.

  * DPI scaling, so the window is crisp on high-resolution screens
  * anti-aliased rounded shapes (drawn at 4x and shrunk with Pillow; plain canvas shapes without Pillow)
  * rounded buttons, an iOS-style switch, a pill text field, a slim scrollbar, smooth wheel scrolling,
    and a price chart
  * a title bar that matches the theme (Windows 10/11) and a generated app icon
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes
import math
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import font as tkfont

HAS_PIL = False
Image = ImageDraw = ImageTk = None
UI = 1.0            # screen scale: 1.0 = 96 dpi
SS = 4              # supersampling factor for anti-aliased shapes
_CACHE: dict = {}
_PATCHED = False


# --------------------------------------------------------------------------- #
# Setup
# --------------------------------------------------------------------------- #
def load_pil() -> bool:
    global HAS_PIL, Image, ImageDraw, ImageTk
    try:
        from PIL import Image as _I, ImageDraw as _D, ImageTk as _T
        Image, ImageDraw, ImageTk, HAS_PIL = _I, _D, _T, True
    except Exception:  # noqa: BLE001
        HAS_PIL = False
    return HAS_PIL


def enable_dpi_awareness():
    """Call before any Tk window exists. Without it Windows blurs the whole app on scaled screens."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass
    try:                                    # own taskbar identity (so the app's icon is used)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Deals.App.1")
    except Exception:  # noqa: BLE001
        pass


def init_scale(root) -> float:
    global UI
    try:
        dpi = float(root.winfo_fpixels("1i"))
    except Exception:  # noqa: BLE001
        dpi = 96.0
    UI = 1.0 if sys.platform == "darwin" else max(1.0, min(3.0, dpi / 96.0))
    return UI


def px(n) -> int:
    return int(round(n * UI))


_PADS = ("padx", "pady", "ipadx", "ipady")


def _scaled(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return px(v)
    if isinstance(v, (tuple, list)):
        return tuple(px(x) if isinstance(x, (int, float)) else x for x in v)
    return v


def patch_geometry():
    """On scaled screens, multiply every pack()/grid() padding by the scale so layouts keep their proportions."""
    global _PATCHED
    if _PATCHED or UI < 1.01:
        return
    _PATCHED = True
    for cls, names in ((tk.Pack, ("pack", "pack_configure")), (tk.Grid, ("grid", "grid_configure"))):
        orig = getattr(cls, names[1])

        def make(orig):
            def configure(self, cnf=None, **kw):
                cnf = dict(cnf or {})
                for d in (cnf, kw):
                    for k in _PADS:
                        if k in d:
                            d[k] = _scaled(d[k])
                return orig(self, cnf, **kw)
            return configure

        new = make(orig)
        for n in names:
            setattr(cls, n, new)


# --------------------------------------------------------------------------- #
# Colour helpers
# --------------------------------------------------------------------------- #
def rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def mix(a, b, t: float):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


# --------------------------------------------------------------------------- #
# Anti-aliased shapes
# --------------------------------------------------------------------------- #
def can_aa() -> bool:
    return HAS_PIL and hasattr(ImageDraw.ImageDraw, "rounded_rectangle")


def _resample():
    return getattr(Image, "Resampling", Image).LANCZOS


def _remember(key, photo):
    if len(_CACHE) > 800:
        for k in list(_CACHE)[:400]:          # drop the oldest half, not everything (clearing it all made the UI stutter)
            _CACHE.pop(k, None)
    _CACHE[key] = photo
    return photo


def aa_rrect(w, h, r, fill, outline, bw, bg):
    """Smooth rounded rectangle blended onto the background colour."""
    key = ("rr", w, h, r, fill, outline, bw, bg)
    ph = _CACHE.get(key)
    if ph is None:
        S = SS
        big = Image.new("RGB", (w * S, h * S), rgb(bg))
        d = ImageDraw.Draw(big)
        box = (0, 0, w * S - 1, h * S - 1)
        if outline and outline != fill and bw > 0:
            d.rounded_rectangle(box, radius=r * S, fill=rgb(outline))
            d.rounded_rectangle((bw * S, bw * S, w * S - 1 - bw * S, h * S - 1 - bw * S),
                                radius=max(0, r - bw) * S, fill=rgb(fill))
        else:
            d.rounded_rectangle(box, radius=r * S, fill=rgb(fill))
        ph = _remember(key, ImageTk.PhotoImage(big.resize((w, h), _resample())))
    return ph


def aa_pill(w, h, fill):
    """Smooth pill with a transparent surround (for badges that sit on pictures)."""
    key = ("pill", w, h, fill)
    ph = _CACHE.get(key)
    if ph is None:
        S = SS
        m = Image.new("L", (w * S, h * S), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, w * S - 1, h * S - 1), radius=h * S // 2, fill=255)
        img = Image.new("RGBA", (w, h), rgb(fill) + (255,))
        img.putalpha(m.resize((w, h), _resample()))
        ph = _remember(key, ImageTk.PhotoImage(img))
    return ph


def aa_badge(w, h, fill, outline, bw):
    """A round button with a thin ring and a transparent surround, so it sits cleanly on top of a picture
    (the old one had square dark corners showing on light photos)."""
    key = ("badge", w, h, fill, outline, bw)
    ph = _CACHE.get(key)
    if ph is None:
        S = SS
        outer = Image.new("L", (w * S, h * S), 0)
        ImageDraw.Draw(outer).ellipse((0, 0, w * S - 1, h * S - 1), fill=255)
        inner = Image.new("L", (w * S, h * S), 0)
        ImageDraw.Draw(inner).ellipse((bw * S, bw * S, w * S - 1 - bw * S, h * S - 1 - bw * S), fill=255)
        rgb_img = Image.composite(Image.new("RGB", (w * S, h * S), rgb(fill)),
                                  Image.new("RGB", (w * S, h * S), rgb(outline)), inner).resize((w, h), _resample())
        rgb_img.putalpha(outer.resize((w, h), _resample()))
        ph = _remember(key, ImageTk.PhotoImage(rgb_img))
    return ph


def draw_badge(cv, x, y, size, fill, outline, bw):
    size = int(size)
    if can_aa():
        ph = aa_badge(size, size, fill, outline, int(bw))
        cv.__dict__.setdefault("_keep", []).append(ph)
        return cv.create_image(x, y, image=ph, anchor="nw")
    return cv.create_oval(x, y, x + size, y + size, fill=fill, outline=outline, width=bw)


def aa_switch(w, h, d, pos, off, on, knob_off, knob_on, bg):
    key = ("sw", w, h, d, round(pos, 2), off, on, knob_off, knob_on, bg)
    ph = _CACHE.get(key)
    if ph is None:
        S, m = SS, max(1, (h - d) // 2)
        big = Image.new("RGB", (w * S, h * S), rgb(bg))
        dr = ImageDraw.Draw(big)
        dr.rounded_rectangle((0, 0, w * S - 1, h * S - 1), radius=h * S // 2, fill=mix(rgb(off), rgb(on), pos))
        x = (m + pos * (w - 2 * m - d)) * S
        y = m * S
        shadow = mix(rgb(bg), (0, 0, 0), 0.22)
        dr.ellipse((x, y + S, x + d * S, y + d * S + S), fill=mix(rgb(off), shadow, 0.5))
        dr.ellipse((x, y, x + d * S, y + d * S), fill=mix(rgb(knob_off), rgb(knob_on), pos))
        ph = _remember(key, ImageTk.PhotoImage(big.resize((w, h), _resample())))
    return ph


def rrect(cv, x1, y1, x2, y2, r, **kw):
    """Plain canvas rounded rectangle (fallback when Pillow isn't available)."""
    r = max(1, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y1 + r, x2, y2 - r,
           x2, y2 - r, x2, y2, x2 - r, y2, x2 - r, y2, x1 + r, y2, x1 + r, y2, x1, y2, x1, y2 - r,
           x1, y2 - r, x1, y1 + r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


def draw_rrect(cv, x, y, w, h, r, fill, outline, bw, bg, tags=None):
    """Draw a rounded rectangle at (x, y): an anti-aliased image if possible, else a canvas polygon."""
    w, h, r = int(w), int(h), int(r)
    if can_aa():
        ph = aa_rrect(w, h, r, fill, outline, bw, bg)
        cv.__dict__.setdefault("_keep", []).append(ph)
        return cv.create_image(x, y, image=ph, anchor="nw", tags=tags)
    return rrect(cv, x + 1, y + 1, x + w - 1, y + h - 1, r, fill=fill, outline=outline or fill, width=1, tags=tags)


def draw_pill(cv, x, y, w, h, fill):
    w, h = int(w), int(h)
    if can_aa():
        ph = aa_pill(w, h, fill)
        cv.__dict__.setdefault("_keep", []).append(ph)
        return cv.create_image(x, y, image=ph, anchor="nw")
    return rrect(cv, x, y, x + w, y + h, h / 2, fill=fill, outline=fill)


# --------------------------------------------------------------------------- #
# Widgets
# --------------------------------------------------------------------------- #
class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", _RECT), ("rcWork", _RECT), ("dwFlags", ctypes.c_ulong)]


class Frameless:
    """Turns the main window into a borderless, rounded one that Deals draws itself (Windows only). Provides drag-to-move,
    edge resizing, minimise / maximise / close, and keeps a taskbar icon. enable() returns False if anything fails, and
    the app then keeps the normal Windows frame."""
    GRIP = 7

    def __init__(self, app):
        self.app, self.hwnd, self.maxed, self.normal, self.on = app, None, False, None, False
        self._drag = self._rs = None

    # -- setup ---------------------------------------------------------------
    def enable(self) -> bool:
        if sys.platform != "win32":
            return False
        app = self.app
        try:
            app.update_idletasks()
            app.overrideredirect(True)
            app.update_idletasks()
            u32 = ctypes.windll.user32
            self.hwnd = u32.GetParent(app.winfo_id()) or app.winfo_id()
            ex = u32.GetWindowLongW(self.hwnd, -20)
            u32.SetWindowLongW(self.hwnd, -20, (ex & ~0x80) | 0x40000)        # not a tool window; show in the taskbar
            app.withdraw()
            app.after(40, self._finish)
            self.on = True
            self._grips()
            app.bind("<Map>", self._mapped, add="+")
            return True
        except Exception:  # noqa: BLE001
            try:
                app.overrideredirect(False)
            except tk.TclError:
                pass
            self.on = False
            return False

    def _finish(self):
        app = self.app
        try:
            app.attributes("-alpha", 0.0)
            app.deiconify()
            app.update_idletasks()
            self._corners(True)
            self._shadow()
            ctypes.windll.user32.SetForegroundWindow(self.hwnd)
            self.fade(1.0, 180, start=0.0)
            app.after(1500, lambda: None if getattr(self, "_min_pending", False) else app.attributes("-alpha", 1.0))
        except Exception:  # noqa: BLE001
            try:
                app.attributes("-alpha", 1.0)
            except tk.TclError:
                pass

    def _corners(self, rounded: bool):
        try:                                                  # Windows 11: softly rounded corners (ignored on Windows 10)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(self.hwnd, 33, ctypes.byref(ctypes.c_int(2 if rounded else 1)), 4)
            P = self.app.P
            r, g, b = rgb(P["border"])
            ctypes.windll.dwmapi.DwmSetWindowAttribute(self.hwnd, 34, ctypes.byref(ctypes.c_int(r | (g << 8) | (b << 16))), 4)
        except Exception:  # noqa: BLE001
            pass

    def _shadow(self):
        try:                                                  # a soft drop shadow, as normal windows have
            class MARGINS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_int), ("r", ctypes.c_int), ("t", ctypes.c_int), ("b", ctypes.c_int)]
            ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(self.hwnd, ctypes.byref(MARGINS(1, 1, 1, 1)))
        except Exception:  # noqa: BLE001
            pass

    # -- move ----------------------------------------------------------------
    def drag_handle(self, widget):
        widget.bind("<ButtonPress-1>", self._p, add="+")
        widget.bind("<B1-Motion>", self._m, add="+")
        widget.bind("<Double-Button-1>", lambda e: self.toggle_max(), add="+")

    def _cursor(self):
        pt = ctypes.wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y

    def _rect(self):
        r = _RECT()
        ctypes.windll.user32.GetWindowRect(self.hwnd, ctypes.byref(r))
        return r.left, r.top, r.right, r.bottom

    def _place(self, x, y, w=None, h=None):
        """Move / resize with the Windows API directly - far smoother than Tk's geometry() while dragging."""
        flags = 0x0004 | 0x0010 | (0x0001 if w is None else 0)           # NOZORDER | NOACTIVATE | (NOSIZE)
        ctypes.windll.user32.SetWindowPos(self.hwnd, 0, int(x), int(y), int(w or 0), int(h or 0), flags)

    def _p(self, e):
        try:
            cx, cy = self._cursor()
            l, t, _r, _b = self._rect()
            self._drag = (cx - l, cy - t)
        except Exception:  # noqa: BLE001
            self._drag = (e.x_root - self.app.winfo_x(), e.y_root - self.app.winfo_y())

    def _m(self, e):
        if self.maxed or not self._drag:
            return
        try:
            cx, cy = self._cursor()
            self._place(cx - self._drag[0], cy - self._drag[1])
        except Exception:  # noqa: BLE001
            self.app.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    # -- fades (stand-ins for the animations a normal window gets) ----------------
    def fade(self, to, ms=130, then=None, start=None):
        app = self.app
        try:
            cur = float(app.attributes("-alpha")) if start is None else start
        except (tk.TclError, ValueError, TypeError):
            cur = 1.0
        steps = max(1, ms // 14)
        self._fade_gen = getattr(self, "_fade_gen", 0) + 1
        gen = self._fade_gen

        def tick(i=1):
            if gen != self._fade_gen:
                return
            v = cur + (to - cur) * (i / steps)
            try:
                app.attributes("-alpha", max(0.0, min(1.0, v)))
            except tk.TclError:
                return
            if i < steps:
                app.after(14, tick, i + 1)
            elif then:
                then()
        tick()

    def _mapped(self, e):
        if e.widget is self.app and getattr(self, "_min_pending", False):
            self._min_pending = False
            self.fade(1.0, 160, start=0.0)

    # -- min / max / close ---------------------------------------------------
    def minimize(self):
        def go():
            try:
                self._min_pending = True
                ctypes.windll.user32.ShowWindow(self.hwnd, 6)
                self.app.after(400, self._watch_restore)
            except Exception:  # noqa: BLE001
                self._min_pending = False
                self.app.attributes("-alpha", 1.0)
        self.fade(0.0, 110, then=go)

    def _watch_restore(self):
        """Fade back in once the window has been restored from the taskbar."""
        if not getattr(self, "_min_pending", False):
            return
        try:
            if ctypes.windll.user32.IsIconic(self.hwnd):
                self.app.after(200, self._watch_restore)
                return
        except Exception:  # noqa: BLE001
            pass
        self._min_pending = False
        self.fade(1.0, 170, start=0.0)

    def toggle_max(self):
        app = self.app
        if self.maxed:
            if self.normal:
                app.geometry(self.normal)
            self.maxed = False
            self._corners(True)
            return
        self.normal = app.geometry()
        try:
            u32 = ctypes.windll.user32
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(mi)
            u32.GetMonitorInfoW(u32.MonitorFromWindow(self.hwnd, 2), ctypes.byref(mi))
            w = mi.rcWork
            app.geometry(f"{w.right - w.left}x{w.bottom - w.top}+{w.left}+{w.top}")
        except Exception:  # noqa: BLE001
            app.geometry(f"{app.winfo_screenwidth()}x{app.winfo_screenheight() - px(48)}+0+0")
        self.maxed = True
        self._corners(False)

    # -- resize --------------------------------------------------------------
    def _grips(self):
        app, g = self.app, px(self.GRIP)
        spec = [("n", dict(relx=0, rely=0, relwidth=1, height=g), "sb_v_double_arrow"),
                ("s", dict(relx=0, rely=1, relwidth=1, height=g, y=-g), "sb_v_double_arrow"),
                ("w", dict(relx=0, rely=0, relheight=1, width=g), "sb_h_double_arrow"),
                ("e", dict(relx=1, rely=0, relheight=1, width=g, x=-g), "sb_h_double_arrow"),
                ("nw", dict(relx=0, rely=0, width=2 * g, height=2 * g), "size_nw_se"),
                ("ne", dict(relx=1, rely=0, width=2 * g, height=2 * g, x=-2 * g), "size_ne_sw"),
                ("sw", dict(relx=0, rely=1, width=2 * g, height=2 * g, y=-2 * g), "size_ne_sw"),
                ("se", dict(relx=1, rely=1, width=2 * g, height=2 * g, x=-2 * g, y=-2 * g), "size_nw_se")]
        self.grips = []
        for side, place, cursor in spec:
            f = tk.Frame(app, cursor=cursor, bd=0, highlightthickness=0)
            f.place(**place)
            f.bind("<ButtonPress-1>", lambda e, s=side: self._rp(e, s))
            f.bind("<B1-Motion>", self._rm)
            self.grips.append(f)

    def raise_grips(self):
        for f in getattr(self, "grips", []):
            try:
                f.lift()
            except tk.TclError:
                pass

    def recolour(self, bg):
        for f in getattr(self, "grips", []):
            try:
                f.configure(bg=bg)
            except tk.TclError:
                pass

    def _rp(self, e, side):
        try:
            cx, cy = self._cursor()
            l, t, r, b = self._rect()
            self._rs = (side, cx, cy, l, t, r - l, b - t)
        except Exception:  # noqa: BLE001
            a = self.app
            self._rs = (side, e.x_root, e.y_root, a.winfo_x(), a.winfo_y(), a.winfo_width(), a.winfo_height())

    def _rm(self, e):
        if not self._rs or self.maxed:
            return
        side, x0, y0, wx, wy, ww, wh = self._rs
        try:
            cx, cy = self._cursor()
        except Exception:  # noqa: BLE001
            cx, cy = e.x_root, e.y_root
        dx, dy = cx - x0, cy - y0
        mw, mh = self.app.minsize()
        x, y, w, h = wx, wy, ww, wh
        if "e" in side:
            w = max(mw, ww + dx)
        if "s" in side:
            h = max(mh, wh + dy)
        if "w" in side:
            w = max(mw, ww - dx)
            x = wx + (ww - w)
        if "n" in side:
            h = max(mh, wh - dy)
            y = wy + (wh - h)
        try:
            self._place(x, y, w, h)
        except Exception:  # noqa: BLE001
            self.app.geometry(f"{w}x{h}+{x}+{y}")


def cap(t):
    """Start with a capital letter (leaves iPhone / eBay / URLs alone)."""
    if isinstance(t, str) and len(t) > 1 and t[0].isalpha() and t[0].islower() and not t[1].isupper() \
            and not t.startswith(("http", "www", "ntfy.")):
        return t[0].upper() + t[1:]
    return t


def _round_corners(win):
    """Windows 11: ask for softly rounded corners on a borderless pop-up."""
    if sys.platform != "win32":
        return
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)
    except Exception:  # noqa: BLE001
        pass


class StyledMenu:
    """A themed drop-down list (same calls as tk.Menu: add_command / add_separator / tk_popup / grab_release).
    Rows have comfortable padding, a hover highlight, a tick on the current choice and an optional hover tip."""
    _open = None

    def __init__(self, app, parent=None, tip_for=None):
        self.app, self.items, self.top, self.tip_for = app, [], None, tip_for
        self.tip_win, self._tip_job = None, None

    def add_command(self, label="", command=None, state="normal", checked=False, tip=None, **kw):
        self.items.append((label, command, state, checked, tip))

    def add_separator(self):
        self.items.append(None)

    def grab_release(self):
        pass

    def close(self, *_):
        self._hide_tip()
        if self.top is not None:
            try:
                self.top.destroy()
            except tk.TclError:
                pass
        self.top = None
        if StyledMenu._open is self:
            StyledMenu._open = None

    def _hide_tip(self):
        if self._tip_job:
            try:
                self.app.after_cancel(self._tip_job)
            except (tk.TclError, ValueError):
                pass
            self._tip_job = None
        if self.tip_win is not None:
            try:
                self.tip_win.destroy()
            except tk.TclError:
                pass
            self.tip_win = None

    def _show_tip(self, row, text):
        self._hide_tip()
        P, app = self.app.P, self.app
        try:
            tw = tk.Toplevel(app)
            tw.overrideredirect(True)
            tw.attributes("-topmost", True)
            tw.configure(bg=P["border"])
            inner = tk.Frame(tw, bg=P["bg"])
            inner.pack(padx=1, pady=1)
            tk.Label(inner, text=text, font=app.f_small, bg=P["bg"], fg=P["muted"], justify="left",
                     wraplength=px(260), padx=px(12), pady=px(8)).pack()
            tw.update_idletasks()
            x = self.top.winfo_rootx() + self.top.winfo_width() + px(6)
            if x + tw.winfo_reqwidth() > app.winfo_screenwidth() - 8:          # no room on the right: put it on the left
                x = max(8, self.top.winfo_rootx() - tw.winfo_reqwidth() - px(6))
            y = row.winfo_rooty()
            tw.geometry(f"+{x}+{y}")
            self.tip_win = tw
        except tk.TclError:
            self.tip_win = None

    def tk_popup(self, x, y):
        app, P = self.app, self.app.P
        if StyledMenu._open is not None:
            StyledMenu._open.close()
        top = tk.Toplevel(app)
        top.withdraw()                                             # build it unseen, then show it once, in place
        self.top, StyledMenu._open = top, self
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.configure(bg=P["border"])
        body = tk.Frame(top, bg=P["bg"])
        body.pack(padx=1, pady=1)
        fnt = app.f_norm
        measure = tkfont.Font(font=fnt).measure
        width = max((measure(cap(it[0])) for it in self.items if it), default=80) + px(64)
        for it in self.items:
            if it is None:
                tk.Frame(body, bg=P["line"], height=1).pack(fill="x", padx=px(10), pady=px(4))
                continue
            label, cmd, state, checked, tip = it
            tip = tip or (self.tip_for(label) if self.tip_for else None)
            off = state == "disabled"
            row = tk.Frame(body, bg=P["bg"], cursor="arrow" if off else "hand2")
            row.pack(fill="x", padx=px(4), pady=1)
            mark = tk.Label(row, text="\u2713" if checked else "", font=app.f_small, bg=P["bg"], fg=P["accent"], width=2)
            mark.pack(side="left", padx=(px(6), 0))
            txt = tk.Label(row, text=cap(label), font=app.f_bold if checked else fnt, bg=P["bg"],
                           fg=P["muted"] if off else P["fg"], anchor="w", padx=px(4), pady=px(6), width=max(8, width // px(8)))
            txt.pack(side="left", fill="x", expand=True, padx=(0, px(10)))
            parts = (row, mark, txt)
            if off:
                continue

            def enter(e, parts=parts, tip=tip, row=row):
                for w in parts:
                    w.configure(bg=P["hover"])
                self._hide_tip()
                if tip:
                    self._tip_job = app.after(350, lambda: self._show_tip(row, tip))

            def leave(e, parts=parts):
                for w in parts:
                    w.configure(bg=P["bg"])
                self._hide_tip()

            def click(e, cmd=cmd):
                self.close()
                if cmd:
                    app.after(10, cmd)
            for w in parts:
                w.bind("<Enter>", enter)
                w.bind("<Leave>", leave)
                w.bind("<Button-1>", click)
        top.update_idletasks()
        w, h = top.winfo_reqwidth(), top.winfo_reqheight()
        sw, sh = app.winfo_screenwidth(), app.winfo_screenheight()
        x = max(4, min(x, sw - w - 8))
        if y + h > sh - 40:                                       # not enough room below: open upwards
            y = max(4, y - h - px(34))
        top.geometry(f"+{int(x)}+{int(y)}")
        _round_corners(top)
        top.deiconify()
        top.bind("<Escape>", self.close)
        try:
            top.focus_force()
            top.grab_set()
        except tk.TclError:
            pass

        def outside(e):
            if e.widget is top or not str(e.widget).startswith(str(top)):
                inside = top.winfo_rootx() <= e.x_root <= top.winfo_rootx() + top.winfo_width() and \
                         top.winfo_rooty() <= e.y_root <= top.winfo_rooty() + top.winfo_height()
                if not inside:
                    self.close()
        top.bind("<Button-1>", outside, add="+")
        top.bind("<FocusOut>", lambda e: app.after(120, self._maybe_close))

    def _maybe_close(self):
        try:
            if self.top is not None and not self.top.focus_displayof():
                self.close()
        except (tk.TclError, KeyError):
            self.close()


class RoundButton(tk.Canvas):
    """Pill-shaped button. style: outline | solid | ghost."""

    def __init__(self, app, parent, text, command, font, pad=(12, 4), style="outline"):
        self.app, self.label_text, self.command = app, cap(text), command
        self.font_, self.pad, self.style_, self.hover = font, pad, style, False
        self.badge = False                      # red notification dot in the top-right corner
        self.fobj = tkfont.Font(font=font)
        super().__init__(parent, bd=0, highlightthickness=0, cursor="hand2")
        self._fit()
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<Button-1>", lambda e: self.command() if self.command else None)
        self.redraw()

    def _fit(self):
        self.bw = self.fobj.measure(self.label_text) + 2 * px(self.pad[0])
        self.bh = self.fobj.metrics("linespace") + 2 * px(self.pad[1])
        tk.Canvas.configure(self, width=self.bw, height=self.bh)

    def _hover(self, on):
        self.hover = on
        self.redraw()

    def redraw(self):
        P = self.app.P
        tk.Canvas.configure(self, bg=P["bg"])
        self.delete("all")
        self._keep = []
        if self.style_ == "solid":
            fill = P["muted"] if self.hover else P["fg"]
            outline, tcol = fill, P["bg"]
        elif self.style_ == "ghost":
            fill = P["hover"] if self.hover else P["bg"]
            outline, tcol = fill, P["fg"]
        else:
            fill = P["hover"] if self.hover else P["bg"]
            outline, tcol = (P["fg"] if self.hover else P["border"]), P["fg"]
        draw_rrect(self, 0, 0, self.bw, self.bh, self.bh // 2, fill, outline, max(1, px(1)), P["bg"])
        self.create_text(self.bw / 2, self.bh / 2, text=self.label_text, font=self.font_, fill=tcol)
        if self.badge:
            d, ring = px(9), px(2)
            x, y = self.bw - px(8) - d, px(5)
            draw_pill(self, x - ring, y - ring, d + 2 * ring, d + 2 * ring, fill)        # gap around the dot
            draw_pill(self, x, y, d, d, P["alert"])

    def configure(self, cnf=None, **kw):
        if "text" in kw:
            self.label_text = cap(kw.pop("text"))
            self._fit()
        if cnf or kw:
            tk.Canvas.configure(self, cnf, **kw)
        self.redraw()

    config = configure


class Switch(tk.Canvas):
    """iOS-style on/off switch with a sliding knob."""

    def __init__(self, app, parent, value=False, command=None):
        self.W, self.H, self.D = px(44), px(26), px(20)
        super().__init__(parent, width=self.W, height=self.H, bd=0, highlightthickness=0, cursor="hand2")
        self.app, self.value, self.command = app, bool(value), command
        self.pos = 1.0 if self.value else 0.0
        self.bind("<Button-1>", lambda e: self.toggle())
        self.redraw()

    def get(self):
        return self.value

    def set(self, value):
        self.value = bool(value)
        self.pos = 1.0 if self.value else 0.0
        self.redraw()

    def toggle(self):
        self.value = not self.value
        self._animate()
        if self.command:
            self.command(self.value)

    def _animate(self):
        target = 1.0 if self.value else 0.0
        self.pos += (target - self.pos) * 0.5
        done = abs(target - self.pos) < 0.04
        if done:
            self.pos = target
        try:
            self.redraw()
            if not done:
                self.after(14, self._animate)
        except tk.TclError:
            pass

    def redraw(self):
        P, dark = self.app.P, self.app.dark
        off = "#3a3a3a" if dark else "#d9d9d9"
        knob_off, knob_on = ("#d0d0d0", "#000000") if dark else ("#ffffff", "#ffffff")
        tk.Canvas.configure(self, bg=P["bg"])
        self.delete("all")
        self._keep = []
        if can_aa():
            ph = aa_switch(self.W, self.H, self.D, self.pos, off, P["fg"], knob_off, knob_on, P["bg"])
            self._keep.append(ph)
            self.create_image(0, 0, image=ph, anchor="nw")
            return
        track = P["fg"] if self.pos >= 0.5 else off
        rrect(self, 1, 1, self.W - 1, self.H - 1, self.H / 2, fill=track, outline=track)
        m = (self.H - self.D) / 2
        x = m + self.pos * (self.W - 2 * m - self.D)
        self.create_oval(x, m, x + self.D, m + self.D, fill=knob_on if self.pos >= 0.5 else knob_off, outline="")


class PillEntry(tk.Canvas):
    """Rounded text field. Key bindings and focus go to the inner entry."""

    def __init__(self, app, parent, var, width=30, show="", font=None, big=False):
        self.app, self.font_ = app, font or app.f_norm
        f = tkfont.Font(font=self.font_)
        self.ph = f.metrics("linespace") + px(18 if big else 12)
        self.w = f.measure("0") * width + 2 * px(14)
        super().__init__(parent, height=self.ph, width=self.w, bd=0, highlightthickness=0)
        self.focused = False
        self.entry = tk.Entry(self, textvariable=var, show=show, font=self.font_, relief="flat", bd=0,
                              highlightthickness=0)
        self.win = self.create_window(self.ph / 2, self.ph / 2, window=self.entry, anchor="w")
        tk.Canvas.bind(self, "<Configure>", self._cfg)
        tk.Canvas.bind(self, "<Button-1>", lambda e: self.entry.focus_set())
        self.entry.bind("<FocusIn>", lambda e: self._focus(True))
        self.entry.bind("<FocusOut>", lambda e: self._focus(False))
        self.redraw()

    def bind(self, seq=None, func=None, add=None):
        return self.entry.bind(seq, func, add)

    def focus_set(self):
        self.entry.focus_set()

    def _focus(self, on):
        self.focused = on
        self.redraw()

    def _cfg(self, e):
        self.w = e.width
        self.itemconfigure(self.win, width=int(max(10, e.width - self.ph)))
        self.redraw()

    def redraw(self):
        P = self.app.P
        tk.Canvas.configure(self, bg=P["bg"])
        self.entry.configure(bg=P["bg"], fg=P["fg"], insertbackground=P["fg"],
                             selectbackground=P["fg"], selectforeground=P["bg"])
        self.delete("pill")
        self._keep = []
        draw_rrect(self, 0, 0, self.w, self.ph, self.ph // 2, P["bg"], P["fg"] if self.focused else P["border"],
                   max(1, px(1)), P["bg"], tags="pill")
        self.tag_lower("pill")


def _sun(d, cx, cy, D, col):
    r = 0.16 * D
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col)
    for k in range(8):
        a = math.radians(k * 45)
        d.line((cx + math.cos(a) * 0.27 * D, cy + math.sin(a) * 0.27 * D,
                cx + math.cos(a) * 0.40 * D, cy + math.sin(a) * 0.40 * D), fill=col, width=max(2, int(0.055 * D)))


def _moon(d, cx, cy, D, col, under):
    r = 0.28 * D
    d.ellipse((cx - 0.03 * D - r, cy - r, cx - 0.03 * D + r, cy + r), fill=col)
    r2, ox, oy = 0.24 * D, 0.11 * D, 0.09 * D
    d.ellipse((cx + ox - r2, cy - oy - r2, cx + ox + r2, cy - oy + r2), fill=under)


def aa_theme(w, h, pos, track, border, knob, icon_on, icon_off, bg):
    key = ("th", w, h, round(pos, 2), track, border, knob, icon_on, icon_off, bg)
    ph = _CACHE.get(key)
    if ph is None:
        S, bw = SS, max(1, round(UI))
        big = Image.new("RGB", (w * S, h * S), rgb(bg))
        dr = ImageDraw.Draw(big)
        dr.rounded_rectangle((0, 0, w * S - 1, h * S - 1), radius=h * S // 2, fill=rgb(border))
        dr.rounded_rectangle((bw * S, bw * S, w * S - 1 - bw * S, h * S - 1 - bw * S),
                             radius=(h // 2 - bw) * S, fill=rgb(track))
        m = max(2, int(h * 0.12))
        dd = h - 2 * m
        kx = (m + pos * (w - 2 * m - dd)) * S
        dr.ellipse((kx, m * S, kx + dd * S, (m + dd) * S), fill=rgb(knob))
        cl, cr, cy, D = (m + dd / 2) * S, (w - m - dd / 2) * S, h / 2 * S, dd * S
        sun_on_knob = pos < 0.5
        _sun(dr, cl, cy, D, rgb(icon_on if sun_on_knob else icon_off))
        _moon(dr, cr, cy, D, rgb(icon_off if sun_on_knob else icon_on), rgb(track if sun_on_knob else knob))
        ph = _remember(key, ImageTk.PhotoImage(big.resize((w, h), _resample())))
    return ph


class ThemeToggle(tk.Canvas):
    """Light/dark switch drawn as one pill with a sun and a moon. Built at the same height as the other
    top-bar controls so everything lines up."""

    def __init__(self, app, parent, value, command, height):
        self.h = int(height)
        self.w = int(self.h * 2.1)
        super().__init__(parent, width=self.w, height=self.h, bd=0, highlightthickness=0, cursor="hand2")
        self.app, self.value, self.command = app, bool(value), command
        self.pos = 1.0 if self.value else 0.0
        self.bind("<Button-1>", lambda e: self.toggle())
        self.redraw()

    def get(self):
        return self.value

    def set(self, value):
        self.value = bool(value)
        self.pos = 1.0 if self.value else 0.0
        self.redraw()

    def toggle(self):
        self.value = not self.value
        self._animate()
        if self.command:
            self.command(self.value)

    def _animate(self):
        target = 1.0 if self.value else 0.0
        self.pos += (target - self.pos) * 0.5
        done = abs(target - self.pos) < 0.04
        if done:
            self.pos = target
        try:
            self.redraw()
            if not done:
                self.after(14, self._animate)
        except tk.TclError:
            pass

    def redraw(self):
        P = self.app.P
        tk.Canvas.configure(self, bg=P["bg"])
        self.delete("all")
        self._keep = []
        if can_aa():
            ph = aa_theme(self.w, self.h, self.pos, P["hover"], P["border"], P["fg"], P["bg"], P["muted"], P["bg"])
            self._keep.append(ph)
            self.create_image(0, 0, image=ph, anchor="nw")
            return
        rrect(self, 1, 1, self.w - 1, self.h - 1, self.h / 2, fill=P["hover"], outline=P["border"])
        m = self.h * 0.12
        dd = self.h - 2 * m
        x = m + self.pos * (self.w - 2 * m - dd)
        self.create_oval(x, m, x + dd, m + dd, fill=P["fg"], outline="")


def aa_spinner(size, k, n, fg, track, bg):
    key = ("sp", size, k, n, fg, track, bg)
    ph = _CACHE.get(key)
    if ph is None:
        S = SS
        big = Image.new("RGB", (size * S, size * S), rgb(bg))
        dr = ImageDraw.Draw(big)
        pad, wid = size * 0.10 * S, max(2, int(size * 0.09 * S))
        box = (pad, pad, size * S - pad, size * S - pad)
        dr.arc(box, 0, 360, fill=rgb(track), width=wid)
        start = k * 360.0 / n
        dr.arc(box, start, start + 110, fill=rgb(fg), width=wid)
        r, c = (size * S - 2 * pad) / 2 - wid / 2, size * S / 2
        for ang in (start, start + 110):
            x, y = c + r * math.cos(math.radians(ang)), c + r * math.sin(math.radians(ang))
            dr.ellipse((x - wid / 2, y - wid / 2, x + wid / 2, y + wid / 2), fill=rgb(fg))
        ph = _remember(key, ImageTk.PhotoImage(big.resize((size, size), _resample())))
    return ph


class Spinner(tk.Canvas):
    """A small animated activity ring."""
    FRAMES = 24

    def __init__(self, app, parent, size=44):
        self.size = px(size)
        super().__init__(parent, width=self.size, height=self.size, bd=0, highlightthickness=0)
        self.app, self.k, self.job = app, 0, None
        self.redraw()

    def start(self):
        if self.job is None:
            self._tick()

    def stop(self):
        if self.job is not None:
            try:
                self.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None

    def _tick(self):
        self.k = (self.k + 1) % self.FRAMES
        try:
            self.redraw()
            self.job = self.after(66, self._tick)
        except tk.TclError:
            self.job = None

    def redraw(self):
        P = self.app.P
        tk.Canvas.configure(self, bg=P["bg"])
        self.delete("all")
        self._keep = []
        if can_aa():
            ph = aa_spinner(self.size, self.k, self.FRAMES, P["fg"], P["border"], P["bg"])
            self._keep.append(ph)
            self.create_image(0, 0, image=ph, anchor="nw")
        else:
            pad = self.size * 0.12
            self.create_arc(pad, pad, self.size - pad, self.size - pad, start=-self.k * 360 / self.FRAMES,
                            extent=110, style="arc", outline=P["fg"], width=max(2, px(3)))


class ProgressBar(tk.Canvas):
    """A thin rounded progress bar. set(0..1)."""

    def __init__(self, app, parent, width=320, height=6):
        self.app, self.frac = app, 0.0
        self.bh, self.bw = px(height), px(width)
        super().__init__(parent, width=self.bw, height=self.bh, bd=0, highlightthickness=0)
        tk.Canvas.bind(self, "<Configure>", self._cfg)
        self.redraw()

    def _cfg(self, e):
        self.bw = e.width
        self.redraw()

    def set(self, frac):
        frac = max(0.0, min(1.0, float(frac)))
        if abs(frac - self.frac) < 0.004 and (frac not in (0.0, 1.0) or frac == self.frac):
            return                                    # nothing visible would change: skip the redraw
        self.frac = frac
        self.redraw()

    def redraw(self):
        P = self.app.P
        tk.Canvas.configure(self, bg=P["bg"])
        self.delete("all")
        self._keep = []
        draw_rrect(self, 0, 0, self.bw, self.bh, self.bh // 2, P["border"], P["border"], 0, P["bg"])
        if self.frac > 0:
            draw_rrect(self, 0, 0, max(self.bh, self.frac * self.bw), self.bh, self.bh // 2, P["fg"], P["fg"], 0, P["border"])


class SlimScrollbar(tk.Canvas):
    """A thin rounded scrollbar that only shows when there is something to scroll."""

    def __init__(self, app, parent, command):
        self.app, self.command = app, command
        self.lo, self.hi, self.drag = 0.0, 1.0, None
        super().__init__(parent, width=px(12), bd=0, highlightthickness=0)
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._move)
        self.bind("<ButtonRelease-1>", lambda e: setattr(self, "drag", None))

    def set(self, lo, hi):
        self.lo, self.hi = float(lo), float(hi)
        self.redraw()

    def _span(self):
        h = max(1, self.winfo_height())
        top = self.lo * h
        bot = max(self.hi * h, top + px(32))
        return h, top, bot

    def redraw(self):
        P = self.app.P
        tk.Canvas.configure(self, bg=P["bg"])
        self.delete("all")
        self._keep = []
        if self.hi - self.lo >= 0.999:
            return
        h, top, bot = self._span()
        draw_rrect(self, px(4), top, px(5), bot - top, px(2), P["border"], P["border"], 0, P["bg"])

    def _press(self, e):
        h, top, bot = self._span()
        if top <= e.y <= bot:
            self.drag = (e.y, self.lo)
        else:
            self.command("moveto", max(0.0, e.y / h - (self.hi - self.lo) / 2))

    def _move(self, e):
        if self.drag:
            h = max(1, self.winfo_height())
            self.command("moveto", max(0.0, min(1.0, self.drag[1] + (e.y - self.drag[0]) / h)))


class ScrollFrame:
    """A scrollable area with eased (smooth) wheel scrolling and a slim scrollbar."""

    def __init__(self, app, parent):
        self.app = app
        self.outer = app.frame(parent)
        self.canvas = app.reg(tk.Canvas(self.outer, bd=0, highlightthickness=0), "canvas")
        self.sb = app.reg(SlimScrollbar(app, self.outer, self.canvas.yview), "redraw")
        self.canvas.configure(yscrollcommand=self.sb.set)
        self.sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = app.frame(self.canvas)
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._resize)
        self.on_width = None
        self._target, self._animating, self._last = 0.0, False, 0.0
        app.scrollers[str(self.canvas)] = self

    def _resize(self, e):
        if e.width < px(300):                      # a minimised window reports a tiny size: don't re-lay-out everything for it
            return
        self.canvas.itemconfigure(self.win, width=e.width)
        if self.on_width:
            self.on_width(e.width)

    def clear(self):
        for ch in self.inner.winfo_children():
            ch.destroy()
        self.canvas.yview_moveto(0)
        self._target, self._animating = 0.0, False

    def _content(self):
        box = self.canvas.bbox("all")
        total = (box[3] - box[1]) if box else 0
        return total, max(0, total - self.canvas.winfo_height())

    def scroll(self, e):
        if getattr(e, "num", None) == 4:
            d = -1
        elif getattr(e, "num", None) == 5:
            d = 1
        else:
            d = -1 if e.delta > 0 else 1
        total, room = self._content()
        if total <= 0 or room <= 0:
            return
        self._tot = total                      # measured once per wheel click, not on every animation frame
        self.app.scroll_until = time.perf_counter() + 0.35     # cards ignore hover while the page is moving
        if not self._animating:
            self._target = self.canvas.yview()[0] * total
        self._target = min(room, max(0.0, self._target + d * px(90)))
        if not self._animating:
            self._animating, self._last = True, time.perf_counter()
            self._tick()

    def _tick(self):
        total = getattr(self, "_tot", 0)
        if total <= 0:
            self._animating = False
            return
        now = time.perf_counter()
        dt, self._last = min(0.1, now - self._last), now
        self.app.scroll_until = now + 0.35
        cur = self.canvas.yview()[0] * total
        diff = self._target - cur
        try:
            if abs(diff) < 1.0:
                self.canvas.yview_moveto(self._target / total)
                self._animating = False
                return
            # time-based easing: a slow frame moves further instead of queueing up (which is what left blank patches)
            step = diff * (1 - math.exp(-dt / 0.06))
            if abs(step) < 1.0:
                step = 1.0 if diff > 0 else -1.0
            self.canvas.yview_moveto(round(cur + step) / total)
            self.canvas.after(16, self._tick)
        except tk.TclError:
            self._animating = False


class Chart:
    """Smooth price-history line chart (oldest to newest) with a soft fill; the last point turns accent
    coloured when the price has fallen."""

    def __init__(self, app, parent, points, height=40, on_click=None, lines=(), fixed_gutter=False):
        self.app, self.points, self.fixed_gutter = app, points, fixed_gutter
        self.lines = [(v, k) for v, k in lines if v]          # [(price, 'target' | 'usual')] dashed guides
        self.cv = app.reg(tk.Canvas(parent, height=px(height), bd=0, highlightthickness=0), "canvas")
        self._job, self._size = None, None
        self.cv.bind("<Configure>", self._resized)
        if on_click:
            self.cv.bind("<Button-1>", lambda e: on_click())
            self.cv.configure(cursor="hand2")

    def _resized(self, e):
        """Redraw once the size settles, not on every pixel of a resize, and never for an unchanged size."""
        if (e.width, e.height) == self._size:
            return
        self._size = (e.width, e.height)
        if self._job:
            try:
                self.cv.after_cancel(self._job)
            except Exception:  # noqa: BLE001
                pass
        self._job = self.cv.after(60, lambda: self.draw(*self._size))

    def pack(self, **kw):
        self.cv.pack(**kw)

    def _gutter(self):
        """Room on the left for the guide labels, so they never sit on top of the graph."""
        if not self.lines and not self.fixed_gutter:
            return 0
        f = tkfont.Font(font=self.app.f_small)
        if self.fixed_gutter:                          # same room in every row, whichever guides it has
            return max(f.measure("target"), f.measure("usual")) + px(12)
        return max(f.measure("target" if k == "target" else "usual") for _, k in self.lines) + px(12)

    def _guides(self, w, h, lo, hi, pad, left=0):
        """Dashed guide lines for the target price (accent) and the usual non-sale price (muted); each is named in the
        left margin, level with its line, away from the graph."""
        cv, P = self.cv, self.app.P
        fh = tkfont.Font(font=self.app.f_small).metrics("linespace")
        last_y = None
        for v, kind in sorted(self.lines, key=lambda t: -t[0]):
            y = h / 2 if hi == lo else (h - pad) - (h - 2 * pad) * (v - lo) / (hi - lo)
            col = P["accent"] if kind == "target" else P["muted"]
            cv.create_line(left, y, w - pad, y, fill=col, dash=(4, 3))
            ty = y if last_y is None or y - last_y >= fh else last_y + fh      # two labels close together: stack them
            ty = min(max(ty, fh / 2), h - fh / 2)
            cv.create_text(left - px(6), ty, anchor="e", text="target" if kind == "target" else "usual",
                           fill=col, font=self.app.f_small)
            last_y = ty

    def draw(self, w, h):
        cv, P, pts, pad = self.cv, self.app.P, self.points, px(6)
        left = self._gutter()
        cv.delete("all")
        cv._keep = []
        if w < 20 or h < 10:
            return
        if len(pts) < 2:
            cv.create_line(left + pad, h // 2, w - pad, h // 2, fill=P["border"], dash=(2, 3))
            if pts:
                r = px(3)
                cv.create_oval(w - pad - 2 * r, h // 2 - r, w - pad, h // 2 + r, fill=P["fg"], outline=P["fg"])
            return
        every = list(pts) + [v for v, _ in self.lines]
        lo, hi, n = min(every), max(every), len(pts)
        coords = []
        for i, v in enumerate(pts):
            x = left + pad + (w - left - 2 * pad) * i / (n - 1)
            y = h / 2 if hi == lo else (h - pad) - (h - 2 * pad) * (v - lo) / (hi - lo)
            coords.append((x, y))
        dot = P["accent"] if pts[-1] < pts[0] else P["fg"]
        if can_aa() and w > 0 and h > 0:
            S = SS
            big = Image.new("RGB", (w * S, h * S), rgb(P["bg"]))
            dr = ImageDraw.Draw(big)
            tint = mix(rgb(P["bg"]), rgb(P["fg"]), 0.07)
            dr.polygon([(x * S, y * S) for x, y in coords] + [(coords[-1][0] * S, h * S), (coords[0][0] * S, h * S)],
                       fill=tint)
            line = [(x * S, y * S) for x, y in coords]
            try:
                dr.line(line, fill=rgb(P["fg"]), width=max(S, int(1.7 * UI * S)), joint="curve")
            except TypeError:
                dr.line(line, fill=rgb(P["fg"]), width=max(S, int(1.7 * UI * S)))
            if n <= 24:
                rr = 2.2 * UI * S
                for x, y in coords[:-1]:
                    dr.ellipse((x * S - rr, y * S - rr, x * S + rr, y * S + rr), fill=rgb(P["bg"]), outline=rgb(P["fg"]),
                               width=max(1, int(UI * S * 0.8)))
            x, y = coords[-1]
            ro, ri = 4.6 * UI * S, 3.2 * UI * S
            dr.ellipse((x * S - ro, y * S - ro, x * S + ro, y * S + ro), fill=rgb(P["bg"]))
            dr.ellipse((x * S - ri, y * S - ri, x * S + ri, y * S + ri), fill=rgb(dot))
            ph = ImageTk.PhotoImage(big.resize((w, h), _resample()))
            cv._keep.append(ph)
            cv.create_image(0, 0, image=ph, anchor="nw")
            self._guides(w, h, lo, hi, pad, left)
            return
        flat = [c for xy in coords for c in xy]
        cv.create_line(*flat, fill=P["fg"], width=max(1, px(1)))
        self._guides(w, h, lo, hi, pad, left)
        x, y = coords[-1]
        r = px(3)
        cv.create_oval(x - r, y - r, x + r, y + r, fill=dot, outline=dot)


# --------------------------------------------------------------------------- #
# Window chrome
# --------------------------------------------------------------------------- #
def style_titlebar(win, dark: bool, bg: str, fg: str, border: str):
    """Make the Windows title bar match the app (dark mode + caption colours on Windows 11)."""
    if sys.platform != "win32":
        return
    try:
        win.update_idletasks()
        hwnd = int(win.wm_frame(), 16)
        dwm = ctypes.windll.dwmapi

        def attr(a, v):
            dwm.DwmSetWindowAttribute(hwnd, a, ctypes.byref(ctypes.c_int(v)), 4)

        def colorref(h):
            r, g, b = rgb(h)
            return r | (g << 8) | (b << 16)

        for a in (20, 19):                                 # immersive dark mode (20 = current, 19 = early Win10)
            attr(a, 1 if dark else 0)
        attr(35, colorref(bg))                             # caption colour (Windows 11)
        attr(36, colorref(fg))                             # caption text
        attr(34, colorref(border))                         # window border
        ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0027)   # repaint the frame
    except Exception:  # noqa: BLE001
        pass


def make_icon(size: int = 256):
    """A black rounded square with a white D and an emerald asterisk (D*)."""
    if not HAS_PIL:
        return None
    S, n = 4, size * 4
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ink = (10, 10, 10, 255)
    d.rounded_rectangle((0, 0, n - 1, n - 1), radius=int(n * 0.22), fill=ink)
    x0, y0, x1, y1 = n * 0.245, n * 0.225, n * 0.705, n * 0.775
    r = (y1 - y0) / 2
    d.rectangle((x0, y0, x1 - r, y1), fill="white")
    d.pieslice((x1 - 2 * r, y0, x1, y1), -90, 90, fill="white")
    t = n * 0.11
    ir = r - t
    d.rectangle((x0 + t, y0 + t, x1 - r, y1 - t), fill=ink)
    d.pieslice((x1 - r - ir, y0 + t, x1 - r + ir, y1 - t), -90, 90, fill=ink)
    import math
    ax, ay, ar, aw = n * 0.735, n * 0.28, n * 0.115, n * 0.043
    green = (16, 185, 129, 255)
    for k in range(6):                                           # six round-ended spokes = an asterisk
        a = math.radians(90 + 60 * k)
        dx, dy = math.cos(a) * ar, math.sin(a) * ar
        d.line((ax, ay, ax + dx, ay + dy), fill=green, width=int(aw))
        d.ellipse((ax + dx - aw / 2, ay + dy - aw / 2, ax + dx + aw / 2, ay + dy + aw / 2), fill=green)
    return im.resize((size, size), _resample())


# --------------------------------------------------------------------------- #
# Notification-area (system tray) icon - plain ctypes, no extra packages.
# New icons start in Windows' "hidden icons" overflow, which is where Deals lives until you pin it.
# --------------------------------------------------------------------------- #
class Tray:
    """A tray icon with a right-click menu (Open / status / Check now / Quit / Force quit).
    `on_event(name)` is called from the tray's own thread with 'open', 'check', 'quit' or 'force'."""
    WM_TRAY = 0x0400 + 20
    ID_OPEN, ID_CHECK, ID_QUIT, ID_FORCE = 1, 2, 3, 4

    def __init__(self, on_event, tip="Deals", icon_path=None):
        self.on_event, self.tip_text, self.icon_path = on_event, tip, icon_path
        self.status_text, self.ok, self.hwnd, self._hicon = "", False, None, None
        self._ready = threading.Event()
        self._thread = None

    # ------------------------------------------------------------------ public --
    def start(self):
        if sys.platform != "win32" or self._thread:
            return False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait(3.0)
        return self.ok

    def status(self, text):
        """What Deals is doing (shown in the tooltip and at the top of the menu)."""
        self.status_text = (text or "").strip()
        self._modify()

    def notify(self, title, text):
        if not self.ok:
            return
        try:
            nid = self._nid(0x10)                                   # NIF_INFO
            nid.szInfoTitle, nid.szInfo, nid.dwInfoFlags = title[:63], text[:255], 1
            self._sh.Shell_NotifyIconW(1, ctypes.byref(nid))        # NIM_MODIFY
        except Exception:  # noqa: BLE001
            pass

    def stop(self):
        try:
            if self.hwnd:
                self._u.PostMessageW(self.hwnd, 0x0010, 0, 0)        # WM_CLOSE
        except Exception:  # noqa: BLE001
            pass

    # ---------------------------------------------------------------- internals --
    def _tip(self):
        t = "Deals" + (f" - {self.status_text}" if self.status_text else "")
        return t[:120]

    def _nid(self, flags):
        w = ctypes.wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", w.DWORD), ("b", w.WORD), ("c", w.WORD), ("d", ctypes.c_ubyte * 8)]

        class NID(ctypes.Structure):
            _fields_ = [("cbSize", w.DWORD), ("hWnd", w.HWND), ("uID", w.UINT), ("uFlags", w.UINT),
                        ("uCallbackMessage", w.UINT), ("hIcon", w.HANDLE), ("szTip", ctypes.c_wchar * 128),
                        ("dwState", w.DWORD), ("dwStateMask", w.DWORD), ("szInfo", ctypes.c_wchar * 256),
                        ("uVersion", w.UINT), ("szInfoTitle", ctypes.c_wchar * 64), ("dwInfoFlags", w.DWORD),
                        ("guidItem", GUID), ("hBalloonIcon", w.HANDLE)]
        nid = NID()
        nid.cbSize, nid.hWnd, nid.uID, nid.uFlags = ctypes.sizeof(NID), self.hwnd, 1, flags
        nid.uCallbackMessage, nid.hIcon, nid.szTip = self.WM_TRAY, self._hicon, self._tip()
        return nid

    def _add(self):
        try:
            self._sh.Shell_NotifyIconW(0, ctypes.byref(self._nid(0x7)))     # NIM_ADD: message | icon | tip
            return True
        except Exception:  # noqa: BLE001
            return False

    def _modify(self):
        if not self.ok:
            return
        try:
            self._sh.Shell_NotifyIconW(1, ctypes.byref(self._nid(0x7)))
        except Exception:  # noqa: BLE001
            pass

    def _menu(self):
        u, w = self._u, ctypes.wintypes
        menu = u.CreatePopupMenu()
        try:
            u.AppendMenuW(menu, 0, self.ID_OPEN, "Open Deals")
            u.SetMenuDefaultItem(menu, self.ID_OPEN, 0)
            u.AppendMenuW(menu, 0x800, 0, None)
            u.AppendMenuW(menu, 0x3, 0, self.status_text or "Idle")             # greyed status line
            u.AppendMenuW(menu, 0, self.ID_CHECK, "Check watchlist now")
            u.AppendMenuW(menu, 0x800, 0, None)
            u.AppendMenuW(menu, 0, self.ID_QUIT, "Quit Deals")
            u.AppendMenuW(menu, 0, self.ID_FORCE, "Force quit")
            pt = w.POINT()
            u.GetCursorPos(ctypes.byref(pt))
            u.SetForegroundWindow(self.hwnd)                                    # so the menu closes when you click away
            cmd = u.TrackPopupMenu(menu, 0x0100 | 0x0002 | 0x0020, pt.x, pt.y, 0, self.hwnd, None)
            u.PostMessageW(self.hwnd, 0, 0, 0)
        finally:
            u.DestroyMenu(menu)
        name = {self.ID_OPEN: "open", self.ID_CHECK: "check", self.ID_QUIT: "quit", self.ID_FORCE: "force"}.get(cmd)
        if name:
            self._fire(name)

    def _fire(self, name):
        try:
            self.on_event(name)
        except Exception:  # noqa: BLE001
            pass

    def _run(self):
        try:
            w = ctypes.wintypes
            u = self._u = ctypes.WinDLL("user32", use_last_error=True)
            self._sh = ctypes.WinDLL("shell32", use_last_error=True)
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            LRESULT = ctypes.c_ssize_t
            WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

            class WNDCLASS(ctypes.Structure):
                _fields_ = [("style", w.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                            ("cbWndExtra", ctypes.c_int), ("hInstance", w.HANDLE), ("hIcon", w.HANDLE),
                            ("hCursor", w.HANDLE), ("hbrBackground", w.HANDLE), ("lpszMenuName", w.LPCWSTR),
                            ("lpszClassName", w.LPCWSTR)]

            u.DefWindowProcW.argtypes, u.DefWindowProcW.restype = [w.HWND, w.UINT, w.WPARAM, w.LPARAM], LRESULT
            u.RegisterClassW.argtypes, u.RegisterClassW.restype = [ctypes.POINTER(WNDCLASS)], w.ATOM
            u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                          ctypes.c_int, w.HWND, w.HANDLE, w.HANDLE, w.LPVOID]
            u.CreateWindowExW.restype = w.HWND
            u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
            u.LoadImageW.argtypes = [w.HANDLE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]
            u.LoadImageW.restype = w.HANDLE
            u.CreatePopupMenu.restype = w.HANDLE
            u.AppendMenuW.argtypes = [w.HANDLE, w.UINT, ctypes.c_size_t, w.LPCWSTR]
            u.SetMenuDefaultItem.argtypes = [w.HANDLE, w.UINT, w.UINT]
            u.TrackPopupMenu.argtypes = [w.HANDLE, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.LPVOID]
            u.DestroyMenu.argtypes = [w.HANDLE]
            u.SetForegroundWindow.argtypes = [w.HWND]
            k.GetModuleHandleW.argtypes, k.GetModuleHandleW.restype = [w.LPCWSTR], w.HANDLE
            self._sh.Shell_NotifyIconW.argtypes = [w.DWORD, ctypes.c_void_p]
            taskbar_created = u.RegisterWindowMessageW("TaskbarCreated")

            self._hicon = None
            if self.icon_path and os.path.exists(self.icon_path):
                self._hicon = u.LoadImageW(None, self.icon_path, 1, 0, 0, 0x10 | 0x40)   # ICON, from file, default size
            if not self._hicon:
                lib = ctypes.WinDLL("user32")
                lib.LoadIconW.restype = w.HANDLE
                self._hicon = lib.LoadIconW(None, ctypes.c_void_p(32512))             # fall back to the stock app icon

            def proc(hwnd, msg, wp, lp):
                try:
                    if msg == self.WM_TRAY:
                        ev = lp & 0xFFFF
                        if ev in (0x0202, 0x0203):                  # left click / double click
                            self._fire("open")
                        elif ev in (0x0205, 0x007B):                # right click / context menu key
                            self._menu()
                        return 0
                    if msg == taskbar_created:                      # Explorer restarted: put the icon back
                        self._add()
                        return 0
                    if msg == 0x0002:                               # WM_DESTROY
                        self._sh.Shell_NotifyIconW(2, ctypes.byref(self._nid(0)))
                        u.PostQuitMessage(0)
                        return 0
                except Exception:  # noqa: BLE001
                    pass
                return u.DefWindowProcW(hwnd, msg, wp, lp)

            self._proc = WNDPROC(proc)                              # keep a reference or it is garbage collected
            wc = WNDCLASS()
            wc.lpfnWndProc, wc.hInstance, wc.lpszClassName = self._proc, k.GetModuleHandleW(None), "DealsTrayWindow"
            u.RegisterClassW(ctypes.byref(wc))
            self.hwnd = u.CreateWindowExW(0, "DealsTrayWindow", "Deals", 0, 0, 0, 0, 0, None, None, wc.hInstance, None)
            self.ok = bool(self.hwnd) and self._add()
        except Exception:  # noqa: BLE001
            self.ok = False
        finally:
            self._ready.set()
        if not self.ok:
            return
        try:
            msg = ctypes.wintypes.MSG()
            while self._u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                self._u.TranslateMessage(ctypes.byref(msg))
                self._u.DispatchMessageW(ctypes.byref(msg))
        except Exception:  # noqa: BLE001
            pass
        self.ok = False


# --------------------------------------------------------------------------- #
# iOS-style pop-up cards: one per item, stacked in the corner, fade in and out, never take focus
# --------------------------------------------------------------------------- #
class PopupStack:
    W, PAD, GAP, KEY = 360, 14, 10, "#010203"

    def __init__(self, root, palette, family="Segoe UI", scale=lambda v: v, on_open=None):
        self.root, self.palette, self.family, self.px, self.on_open = root, palette, family, scale, on_open
        self.cards: list = []

    def show(self, title, text="", url=None, secs=9.0, tag="Deals"):
        """Add a card. Returns it (card.update(...) / card.close() work later)."""
        c = _PopupCard(self, title, text, url, secs, tag)
        self.cards.append(c)
        self._layout()
        c.fade_in()
        return c

    def clear(self):
        for c in list(self.cards):
            c.close(now=True)

    def _area(self):
        try:
            if sys.platform == "win32":
                r = ctypes.wintypes.RECT()
                ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)     # SPI_GETWORKAREA
                return r.left, r.top, r.right, r.bottom
        except Exception:  # noqa: BLE001
            pass
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight() - self.px(40)

    def _layout(self):
        l, t, r, b = self._area()
        y = b - self.px(16)
        for c in reversed(self.cards):
            y -= c.h
            c.move(r - c.w - self.px(16), y)
            y -= self.px(self.GAP)
        # drop the oldest if they would run off the top
        while self.cards and y < t and len(self.cards) > 1:
            self.cards[0].close(now=True)
            return

    def _gone(self, c):
        if c in self.cards:
            self.cards.remove(c)
            self._layout()


class _PopupCard:
    def __init__(self, stack, title, text, url, secs, tag):
        self.s, self.url, self.secs = stack, url, secs
        px, P = stack.px, stack.palette()
        self.dead, self.hover, self.alpha = False, False, 0.0
        self.w = px(stack.W)
        win = self.win = tk.Toplevel(stack.root)
        win.withdraw()
        win.overrideredirect(True)
        self.keyed = False
        try:
            win.attributes("-topmost", True)
            win.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        fam = stack.family
        self.f_tag = tkfont.Font(family=fam, size=-px(11))
        self.f_title = tkfont.Font(family=fam, size=-px(14), weight="bold")
        self.f_text = tkfont.Font(family=fam, size=-px(13))
        pad = px(stack.PAD)
        inner = self.w - pad * 2
        # measure
        tw = self.f_title.measure(title)
        t_lines = 1 if tw <= inner else 2
        self.title = title
        body = (text or "").strip()
        self.cv = tk.Canvas(win, width=self.w, height=10, highlightthickness=0, bd=0, bg=stack.KEY)
        self.cv.pack()
        self.draw(P, title, body, tag, t_lines)
        self._place_ok = False
        for w in (self.cv,):
            w.bind("<Enter>", lambda e: setattr(self, "hover", True))
            w.bind("<Leave>", lambda e: (setattr(self, "hover", False), self._arm()))
            w.bind("<Button-1>", self._click)
            w.bind("<Button-3>", lambda e: self.close())
        self._timer = None

    def draw(self, P, title, body, tag, t_lines=1):
        s, px = self.s, self.s.px
        cv, pad, w = self.cv, px(self.s.PAD), self.w
        cv.delete("all")
        inner = w - pad * 2 - px(20)
        card = "#1c1c1e" if P["bg"] == "#000000" else "#ffffff"
        edge = P.get("border") or P["muted"]
        # measure body height
        ids = []
        y = pad
        tag_id = cv.create_text(pad + px(2), y, text=tag.upper(), anchor="nw", fill=P["muted"], font=self.f_tag)
        y += px(18)
        t_id = cv.create_text(pad, y, text=title, anchor="nw", fill=P["fg"], font=self.f_title, width=inner)
        y = cv.bbox(t_id)[3] + px(2)
        if body:
            b_id = cv.create_text(pad, y, text=body, anchor="nw", fill=P["muted"], font=self.f_text, width=inner)
            y = cv.bbox(b_id)[3]
        h = int(y + pad)
        self.h = h
        cv.configure(height=h)
        r = px(18)
        pts = []
        for (cx, cy, a0) in ((w - r, r, 270), (w - r, h - r, 0), (r, h - r, 90), (r, r, 180)):
            for k in range(0, 91, 10):
                ang = math.radians(a0 + k)
                pts += [cx + r * math.cos(ang), cy + r * math.sin(ang)]
        shape = cv.create_polygon(pts, smooth=False, fill=card, outline=edge)
        cv.tag_lower(shape)
        # a small accent dot like an app icon
        cv.create_oval(w - pad - px(8), pad + px(2), w - pad, pad + px(10), fill=P.get("accent", P["fg"]), outline="")
        self.win.configure(bg=s.KEY)
        try:
            self.win.attributes("-transparentcolor", s.KEY)
            self.keyed = True
        except tk.TclError:
            self.win.configure(bg=card)
            cv.configure(bg=card)

    def _nonactive(self):
        if sys.platform != "win32":
            return
        try:
            self.win.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.win.winfo_id()) or self.win.winfo_id()
            u = ctypes.windll.user32
            st = u.GetWindowLongW(hwnd, -20)
            u.SetWindowLongW(hwnd, -20, st | 0x08000000 | 0x80 | 0x08)       # NOACTIVATE | TOOLWINDOW | TOPMOST
        except Exception:  # noqa: BLE001
            pass

    def move(self, x, y):
        self.x, self.y = int(x), int(y)
        try:
            self.win.geometry(f"{self.w}x{self.h}+{self.x}+{self.y}")
        except tk.TclError:
            pass

    def fade_in(self):
        self._nonactive()
        try:
            self.win.deiconify()
            self.win.attributes("-topmost", True)
        except tk.TclError:
            return
        self._ramp(0.97, 0.12, then=self._arm)

    def _ramp(self, target, step, then=None):
        if self.dead and target > 0:
            return
        self.alpha += step if target > self.alpha else -step
        if (step > 0 and self.alpha >= target) or (step < 0 and self.alpha <= target):
            self.alpha = target
        try:
            self.win.attributes("-alpha", max(0.0, min(1.0, self.alpha)))
        except tk.TclError:
            return
        if self.alpha != target:
            self.win.after(16, lambda: self._ramp(target, step, then))
        elif then:
            then()

    def _arm(self):
        if self._timer:
            try:
                self.win.after_cancel(self._timer)
            except tk.TclError:
                pass
        if self.secs and not self.dead:
            self._timer = self.win.after(int(self.secs * 1000), self._tick)

    def _tick(self):
        if self.hover:
            return self._arm()
        self.close()

    def _click(self, _e=None):
        if self.url and self.s.on_open:
            try:
                self.s.on_open(self.url)
            except Exception:  # noqa: BLE001
                pass
        self.close()

    def update(self, title=None, text=None, secs=None):
        """Change what an open card says (e.g. 'Searching...' -> 'Found 24 results')."""
        if self.dead:
            return
        self.draw(self.s.palette(), title if title is not None else self.title, (text or "").strip(), "Deals")
        if title is not None:
            self.title = title
        if secs is not None:
            self.secs = secs
        self.s._layout()
        self._arm()

    def close(self, now=False):
        if self.dead:
            return
        self.dead = True

        def done():
            try:
                self.win.destroy()
            except tk.TclError:
                pass
            self.s._gone(self)
        if now:
            return done()
        self._ramp(0.0, 0.08, then=done) if self.alpha > 0 else done()
