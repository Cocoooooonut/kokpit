#!/usr/bin/python3
"""Kokpit: control center for ASUS gaming laptops on Linux.

Without arguments it opens the window. With arguments it works as a command:
  kokpit status [--json]
  kokpit profile quiet|balanced|performance|next
  kokpit charge 20-100
  kokpit kbd 0-3|next
  kokpit toggle panel_od|boot_sound
  kokpit --version
(Czech aliases also work: stav, profil tichy|vyvazeny|vykon|dalsi, nabijeni, klavesnice, prepnout.)
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import i18n  # noqa: E402
from i18n import _  # noqa: E402
import hw  # noqa: E402

APP_ID = "cz.kokpit.Kokpit"
VERSION = "0.3.0-dev"


# ======================= command line =======================

ALIASES = {
    "stav": "status", "profil": "profile", "nabijeni": "charge", "nabíjení": "charge",
    "klavesnice": "kbd", "klávesnice": "kbd", "prepnout": "toggle", "přepnout": "toggle",
    "tichy": "quiet", "tichý": "quiet", "vyvazeny": "balanced", "vyvážený": "balanced",
    "vykon": "performance", "výkon": "performance", "dalsi": "next", "další": "next",
}


def cli(args):
    args = [ALIASES.get(a, a) for a in args]
    cmd = args[0]
    if cmd == "--version":
        print(f"Kokpit {VERSION}")
        return 0
    if cmd == "status":
        s = hw.sensors()
        if "--json" in args:
            s.update(model=hw.model(), profile=hw.profile(), profiles=hw.profiles(), dgpu=hw.dgpu(),
                     keyboard=hw.kbd(), gpu_mux=hw.wmi("gpu_mux_mode"), dgpu_disable=hw.wmi("dgpu_disable"),
                     panel_od=hw.wmi("panel_od"), version=VERSION,
                     fan_curves={f: dict(zip(("points", "custom"), hw.fan_curve_live(f)))
                                 for f in hw.FAN_INDEX if hw.fan_curve_live(f)[0]})
            print(json.dumps(s, ensure_ascii=False, indent=2))
            return 0
        rows = [(_("Model"), hw.model()),
                (_("Mode"), hw.PROFILE_NAMES.get(hw.profile(), (hw.profile(),))[0])]
        names = {"cpu": _("CPU"), "igpu": _("Integrated GPU")}
        rows += [(names.get(k, k), f"{v:.0f} °C") for k, v in s["temps"].items()]
        rows += [(hw.FAN_NAMES.get(k, k), _("{rpm} RPM").format(rpm=v))
                 for k, v in s["fans"].items()]
        b = s["battery"]
        if b:
            rows.append((_("Battery"), _("{capacity} % – {status}, limit {limit} %").format(**b)))
        rows.append(("dGPU", hw.dgpu()["text"]))
        width = max(len(r[0]) for r in rows) + 2
        for label, value in rows:
            print(f"{label + ':':<{width}}{value}")
        return 0
    msg = None
    if cmd == "profile" and len(args) == 2:
        target = args[1]
        if target == "next":
            ps = hw.profiles()
            target = ps[(ps.index(hw.profile()) + 1) % len(ps)] if hw.profile() in ps else ps[0]
        ok, err = hw.run_helper("set", "profile", target)
        msg = _("Mode: {name}").format(name=hw.PROFILE_NAMES.get(target, (target,))[0])
    elif cmd == "charge" and len(args) == 2:
        ok, err = hw.run_helper("set", "charge_limit", args[1])
    elif cmd == "kbd" and len(args) == 2:
        k = hw.kbd()
        if not k:
            print(_("Keyboard backlight not found"), file=sys.stderr)
            return 1
        v = (k["value"] + 1) % (k["max"] + 1) if args[1] == "next" else int(args[1])
        ok, err = hw.run_helper("set", "kbd_brightness", str(v))
    elif cmd == "toggle" and len(args) == 2 and args[1] in ("panel_od", "boot_sound"):
        v = 0 if hw.wmi(args[1]) == 1 else 1
        ok, err = hw.run_helper("set", args[1], str(v))
        msg = {("panel_od", 1): _("Panel overdrive on"), ("panel_od", 0): _("Panel overdrive off"),
               ("boot_sound", 1): _("Boot sound on"), ("boot_sound", 0): _("Boot sound off")}[(args[1], v)]
    else:
        print(__doc__)
        return 2
    if not ok:
        print(err, file=sys.stderr)
    elif msg and not sys.stdout.isatty():
        notify(msg)  # started by a key binding: show what happened
    elif msg:
        print(msg)
    return 0 if ok else 1


def notify(text):
    try:
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        bus.call_sync("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                      "org.freedesktop.Notifications", "Notify",
                      GLib.Variant("(susssasa{sv}i)", ("Kokpit", 0, "computer-symbolic", text, "", [],
                                                       {"transient": GLib.Variant("b", True)}, 1500)),
                      None, Gio.DBusCallFlags.NONE, 2000, None)
    except Exception:
        pass


if len(sys.argv) > 1 and (not sys.argv[1].startswith("-") or sys.argv[1] == "--version"):
    sys.exit(cli(sys.argv[1:]))


# ======================= window =======================
# Only standard libadwaita widgets (the same as GNOME Settings), no custom CSS.

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk  # noqa: E402
import display  # noqa: E402
import keys  # noqa: E402

# Fans whose curve follows the CPU temperature. Measured on GV601RM: with the dGPU asleep and the
# CPU at 92 °C, the CPU and GPU fans ran at 6800 and 5000 RPM while the middle fan stood still,
# so the middle fan follows the dGPU's temperature.
CPU_TEMP_FANS = ("cpu", "gpu")

PRESETS = {
    "quiet": [[40, 0], [50, 20], [60, 45], [68, 75], [75, 110], [82, 150], [88, 200], [95, 255]],
    "balanced": [[40, 20], [50, 45], [58, 70], [65, 100], [72, 135], [80, 175], [87, 220], [95, 255]],
    "cool": [[35, 50], [45, 80], [52, 110], [60, 145], [67, 180], [74, 215], [80, 245], [88, 255]],
}
# Curve presets have their own names: in some languages they differ from the mode names.
PRESET_NAMES = {"quiet": _("Silent"), "balanced": _("Moderate"), "cool": _("Cool")}
KBD_LEVELS = [_("Off"), _("Low"), _("Medium"), _("High")]


def value_label():
    return Gtk.Label(css_classes=["dim-label", "numeric"], valign=Gtk.Align.CENTER)


def radio_row(title, subtitle, group_with):
    row = Adw.ActionRow(title=title, subtitle=subtitle)
    chk = Gtk.CheckButton(valign=Gtk.Align.CENTER)
    if group_with:
        chk.set_group(group_with)
    row.add_prefix(chk)
    row.set_activatable_widget(chk)
    return row, chk


def group(title=None, desc=None):
    return Adw.PreferencesGroup(title=title or "", description=desc)


class Page(Gtk.ScrolledWindow):
    """Like Adw.PreferencesPage, but wide windows get two columns instead of one narrow strip."""

    def __init__(self, window, description=None):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        self.window = window
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24,
                            margin_top=24, margin_bottom=24, margin_start=12, margin_end=12)
        if description:
            self.body.append(Gtk.Label(label=description, wrap=True, css_classes=["dim-label"]))
        self.set_child(Adw.Clamp(maximum_size=1180, tightening_threshold=900, child=self.body))

    def add(self, widget):
        """A full-width group."""
        self.body.append(widget)

    def columns(self, left, right):
        """Two lists of groups side by side; one column on narrow windows."""
        row = Gtk.Box(spacing=24, homogeneous=True)
        for groups in (left, right):
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, valign=Gtk.Align.START)
            for g in groups:
                if g is not None:
                    col.append(g)
            row.append(col)
        self.window.column_boxes.append(row)
        self.body.append(row)


class FanCurve(Gtk.DrawingArea):
    """Fan curve graph with draggable points. Other fans are drawn faded. Colours come from the theme."""
    TMIN, TMAX = 20, 110
    PAD = 36

    def __init__(self, on_change, on_commit):
        super().__init__(content_height=300, hexpand=True, margin_top=12, margin_bottom=12,
                         margin_start=12, margin_end=12)
        self.points = [list(p) for p in PRESETS["balanced"]]
        self.others = []
        self.faint = False
        self.temp = None
        self.drag = None
        self.on_change, self.on_commit = on_change, on_commit
        self.set_draw_func(self._draw)
        g = Gtk.GestureDrag()
        g.connect("drag-begin", self._begin)
        g.connect("drag-update", self._update)
        g.connect("drag-end", self._end)
        self.add_controller(g)

    def _xy(self, t, p, w, h):
        return (self.PAD + (t - self.TMIN) / (self.TMAX - self.TMIN) * (w - 2 * self.PAD),
                h - self.PAD - p / 255 * (h - 2 * self.PAD))

    def _begin(self, g, x, y):
        w, h = self.get_width(), self.get_height()
        dist = [((px - x) ** 2 + (py - y) ** 2, i)
                for i, (px, py) in enumerate(self._xy(t, p, w, h) for t, p in self.points)]
        d, i = min(dist)
        self.drag = (i, x, y) if d < 600 else None  # generous target for touchscreens

    def _update(self, g, dx, dy):
        if self.drag is None:
            return
        i, sx, sy = self.drag
        w, h = self.get_width(), self.get_height()
        t = round(self.TMIN + (sx + dx - self.PAD) / (w - 2 * self.PAD) * (self.TMAX - self.TMIN))
        p = round((h - self.PAD - sy - dy) / (h - 2 * self.PAD) * 255)
        lo_t, hi_t = (self.points[i - 1][0] if i else self.TMIN), (self.points[i + 1][0] if i < 7 else self.TMAX)
        lo_p, hi_p = (self.points[i - 1][1] if i else 0), (self.points[i + 1][1] if i < 7 else 255)
        self.points[i] = [max(lo_t, min(hi_t, t)), max(lo_p, min(hi_p, p))]
        self.queue_draw()
        self.on_change()

    def _end(self, *a):
        if self.drag is not None:
            self.drag = None
            self.queue_draw()
            self.on_commit()

    def _draw(self, area, cr, w, h):
        fg = self.get_color()
        sm = Adw.StyleManager.get_default()
        if hasattr(sm, "get_accent_color_rgba"):  # libadwaita 1.6+
            accent = sm.get_accent_color_rgba()
        else:
            accent = Gdk.RGBA()
            accent.parse("#3584e4")
        alpha = 1 if self.get_sensitive() and not self.faint else .35
        cr.set_line_width(1)
        cr.set_font_size(11)
        for t in range(30, 111, 10):
            x = self._xy(t, 0, w, h)[0]
            cr.set_source_rgba(fg.red, fg.green, fg.blue, .08)
            cr.move_to(x, self.PAD); cr.line_to(x, h - self.PAD); cr.stroke()
            cr.set_source_rgba(fg.red, fg.green, fg.blue, .55)
            cr.move_to(x - 9, h - self.PAD + 16); cr.show_text(f"{t}°")
        for pct in range(0, 101, 25):
            y = self._xy(0, pct * 2.55, w, h)[1]
            cr.set_source_rgba(fg.red, fg.green, fg.blue, .08)
            cr.move_to(self.PAD, y); cr.line_to(w - self.PAD, y); cr.stroke()
            cr.set_source_rgba(fg.red, fg.green, fg.blue, .55)
            cr.move_to(0, y + 4); cr.show_text(f"{pct} %")
        if self.temp:
            x = self._xy(self.temp, 0, w, h)[0]
            cr.set_source_rgba(fg.red, fg.green, fg.blue, .5)
            cr.set_dash([3, 3]); cr.move_to(x, self.PAD); cr.line_to(x, h - self.PAD); cr.stroke(); cr.set_dash([])
            cr.move_to(x + 4, self.PAD - 6); cr.show_text(f"{self.temp:.0f} °C")
        # other fans, faded
        cr.set_line_width(1.5)
        for name, pts in self.others:
            cr.set_source_rgba(fg.red, fg.green, fg.blue, .3 * alpha)
            for i, (t, p) in enumerate(pts):
                cr.line_to(*self._xy(t, p, w, h)) if i else cr.move_to(*self._xy(t, p, w, h))
            cr.stroke()
            x, y = self._xy(*pts[-1], w, h)
            cr.set_source_rgba(fg.red, fg.green, fg.blue, .55 * alpha)
            cr.move_to(min(x + 6, w - 120), max(y + 4, 12))
            cr.show_text(name)
        # the fan being edited
        cr.set_source_rgba(accent.red, accent.green, accent.blue, alpha)
        cr.set_line_width(2.5)
        for i, (t, p) in enumerate(self.points):
            cr.line_to(*self._xy(t, p, w, h)) if i else cr.move_to(*self._xy(t, p, w, h))
        cr.stroke()
        for t, p in self.points:
            cr.arc(*self._xy(t, p, w, h), 6, 0, 6.3)
            cr.fill()
        if self.drag is not None:  # value of the point being dragged
            t, p = self.points[self.drag[0]]
            x, y = self._xy(t, p, w, h)
            cr.set_source_rgba(fg.red, fg.green, fg.blue, .9)
            cr.move_to(min(x + 10, w - 90), max(y - 12, 14))
            cr.show_text(f"{t} °C · {round(p / 2.55)} %")


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        # With breakpoints the window must state its minimum size itself (GNOME HIG: 360 × 294),
        # otherwise it can be made narrower than its content and the content gets cut off.
        super().__init__(application=app, title="Kokpit", default_width=int(os.environ.get("KOKPIT_WIDTH", 1000)),
                         default_height=int(os.environ.get("KOKPIT_HEIGHT", 760)),
                         width_request=360, height_request=294)
        self.updating = False
        self.reapplied_for = None
        self.mux_at_start = hw.wmi("gpu_mux_mode")
        self.timers = {}
        self.column_boxes = []

        stack = Adw.ViewStack()
        switcher = Adw.ViewSwitcher(stack=stack, policy=Adw.ViewSwitcherPolicy.WIDE)
        header = Adw.HeaderBar(title_widget=switcher)
        menu = Gio.Menu()
        menu.append(_("About Kokpit"), "app.about")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, primary=True,
                                       tooltip_text=_("Main menu")))

        self.banner = Adw.Banner(title=_("The graphics change takes effect after a reboot"),
                                 button_label=_("Reboot"))
        self.banner.connect("button-clicked", self.ask_reboot)

        bar = Adw.ViewSwitcherBar(stack=stack)
        tv = Adw.ToolbarView(content=stack)
        tv.add_top_bar(header)
        tv.add_top_bar(self.banner)
        tv.add_bottom_bar(bar)
        self.toasts = Adw.ToastOverlay(child=tv)
        self.set_content(self.toasts)

        stack.add_titled_with_icon(self.page_overview(), "overview", _("Overview"), "speedometer-symbolic")
        if hw.fan_curve_supported():
            stack.add_titled_with_icon(self.page_fans(), "fans", _("Fans"), "weather-windy-symbolic")
        if hw.nvidia_pci() or hw.wmi("dgpu_disable") is not None:
            stack.add_titled_with_icon(self.page_gpu(), "graphics", _("Graphics"), "video-display-symbolic")
        stack.add_titled_with_icon(self.page_display(), "display", _("Display"), "display-brightness-symbolic")
        stack.add_titled_with_icon(self.page_system(), "device", _("Device"), "preferences-system-symbolic")
        if os.environ.get("KOKPIT_PAGE"):
            stack.set_visible_child_name(os.environ["KOKPIT_PAGE"])

        # Narrow window: one column, and the page switcher moves to the bottom.
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 600sp"))
        narrow.add_setter(header, "title-widget", Gtk.Label(label="Kokpit", css_classes=["title"]))
        narrow.add_setter(bar, "reveal", True)
        middle = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 860sp"))
        # Icons above the labels: five pages with their full names don't fit side by side here.
        middle.add_setter(switcher, "policy", Adw.ViewSwitcherPolicy.NARROW)
        for bp in (middle, narrow):  # when several match, libadwaita applies the last one added
            for box in self.column_boxes:
                bp.add_setter(box, "orientation", Gtk.Orientation.VERTICAL)
            self.add_breakpoint(bp)

        self.refresh()
        GLib.timeout_add_seconds(2, self.refresh)

    # ---------- helpers ----------

    def toast(self, text, undo=None):
        t = Adw.Toast(title=text, timeout=4 if undo else 3)
        if undo:
            t.set_button_label(_("Undo"))
            t.connect("button-clicked", lambda *a: undo())
        self.toasts.add_toast(t)

    def helper(self, *args, ok_msg=None, done=None, undo=None):
        try:
            proc = Gio.Subprocess.new(hw.helper_argv(*args),
                                      Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
        except GLib.Error as e:
            self.toast(_("Could not start the helper: {error}").format(error=e.message))
            return

        def finished(p, res):
            out, err = p.communicate_utf8_finish(res)[1:]
            ok = p.get_successful()
            if ok and ok_msg:
                self.toast(ok_msg, undo)
            elif not ok:
                lines = (err or out or "").strip().splitlines()
                self.toast(lines[-1] if lines else _("The change could not be applied"))
            if done:
                done(ok)
            self.refresh()
        proc.communicate_utf8_async(None, None, finished)

    def debounce(self, key, ms, fn):
        """Spin buttons, sliders, dragging: write only after a short pause, not on every step."""
        if self.timers.get(key):
            GLib.source_remove(self.timers[key])

        def go():
            self.timers[key] = None
            fn()
            return False
        self.timers[key] = GLib.timeout_add(ms, go)

    # ---------- Overview ----------

    def page_overview(self):
        page = Page(self, hw.model())

        g = group(_("Performance mode"), _("Fn+F5 and the GNOME battery menu switch the same modes."))
        self.profile_chk = {}
        first = None
        for p in hw.profiles():
            name, desc = hw.PROFILE_NAMES.get(p, (p, ""))
            row, chk = radio_row(name, desc, first)
            first = first or chk
            chk.connect("toggled", self.on_profile, p)
            self.profile_chk[p] = chk
            g.add(row)
        left = [g]

        self.limit_row = None
        right = []
        b = hw.battery()
        if b:
            g = group(_("Battery"))
            self.bat_row = Adw.ActionRow(title=_("Status"))
            self.bat_lbl = value_label()
            self.bat_row.add_suffix(self.bat_lbl)
            g.add(self.bat_row)
            if b["health"]:
                r = Adw.ActionRow(title=_("Battery health"), subtitle=_("Capacity compared to a new battery"))
                lbl = value_label()
                lbl.set_label(f"{b['health']} %")
                r.add_suffix(lbl)
                g.add(r)
            if b["limit"] is not None:
                self.limit_row = Adw.SpinRow.new_with_range(20, 100, 5)
                self.limit_row.set_title(_("Charge up to (%)"))
                self.limit_row.set_subtitle(_("If the laptop is mostly plugged in, 80 % extends battery life"))
                self.limit_row.connect("notify::value", self.on_limit)
                g.add(self.limit_row)
                once = Adw.ActionRow(title=_("Charge to 100 % once"),
                                     subtitle=_("Your limit comes back after the next reboot"))
                self.once_btn = Gtk.Button(label=_("Charge"), valign=Gtk.Align.CENTER)
                self.once_btn.connect("clicked", lambda *a: self.helper(
                    "set", "charge_limit", "100", "--no-save",
                    ok_msg=_("Charging to 100 % until the next reboot")))
                once.add_suffix(self.once_btn)
                g.add(once)
            left.append(g)

        g = group(_("Sensors"))
        self.sensor_lbl = {}
        s = hw.sensors()
        rows = [("cpu", _("CPU")), ("igpu", _("Integrated GPU"))]
        rows += [(f"fan_{f}", hw.FAN_NAMES.get(f, f)) for f in s["fans"]]
        for key, title in rows:
            if key in s["temps"] or key.startswith("fan_"):
                r = Adw.ActionRow(title=title)
                self.sensor_lbl[key] = value_label()
                r.add_suffix(self.sensor_lbl[key])
                g.add(r)
        right.append(g)
        page.columns(left, right)
        return page

    def on_profile(self, chk, p):
        if self.updating or not chk.get_active():
            return
        self.reapplied_for = p
        self.helper("set", "profile", p)

    def on_limit(self, row, _pspec):
        if self.updating:
            return
        v = int(row.get_value())
        self.debounce("limit", 700, lambda: self.helper(
            "set", "charge_limit", str(v), ok_msg=_("The battery will charge up to {limit} %").format(limit=v)))

    # ---------- Fans ----------
    # One switch per mode (custom curves on/off for all fans), one graph that shows every fan,
    # changes apply as soon as you let go of a point, with Undo in the notification.

    SLOTS_FILE = os.path.join(GLib.get_user_config_dir(), "kokpit", "slots.json")

    def load_slots(self):
        for path in (self.SLOTS_FILE, os.path.join(os.path.dirname(self.SLOTS_FILE), "sloty.json")):
            try:
                with open(path) as f:
                    return json.load(f)
            except (OSError, ValueError):
                continue
        return {}

    def write_slots(self, slots):
        os.makedirs(os.path.dirname(self.SLOTS_FILE), exist_ok=True)
        with open(self.SLOTS_FILE, "w") as f:
            json.dump(slots, f, indent=2, ensure_ascii=False)

    def page_fans(self):
        page = Page(self)
        self.fan_profile_ids = hw.profiles()
        self.fan_ids = [f for f in ("cpu", "gpu", "mid") if hw.fan_curve_live(f)[0]]

        g = group(_("Fan control"))
        self.fan_profile = Adw.ComboRow(title=_("Performance mode"),
                                        subtitle=_("Each mode has its own curves"),
                                        model=Gtk.StringList.new(
                                            [hw.PROFILE_NAMES.get(p, (p,))[0] for p in self.fan_profile_ids]))
        if hw.profile() in self.fan_profile_ids:
            self.fan_profile.set_selected(self.fan_profile_ids.index(hw.profile()))
        self.fan_profile.connect("notify::selected", lambda *a: self.load_profile_curves())
        g.add(self.fan_profile)
        self.fan_enabled = Adw.SwitchRow(title=_("Custom fan curves"),
                                         subtitle=_("Off: the firmware controls the fans with its factory curves"))
        self.fan_enabled.connect("notify::active", self.on_fan_switch)
        g.add(self.fan_enabled)
        page.add(g)

        self.curve_group = group(_("Curves"), _("Drag a point and let go: the change applies right away."))
        self.curve_group.set_header_suffix(self.fan_menu_button())

        self.fan_buttons, self.fan_rpm = {}, {}
        tabs = Gtk.Box(css_classes=["linked"], halign=Gtk.Align.CENTER, margin_top=12, homogeneous=True)
        first = None
        for f in self.fan_ids:
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=6, margin_end=6)
            inner.append(Gtk.Label(label=hw.FAN_SHORT[f], css_classes=["heading"]))
            self.fan_rpm[f] = Gtk.Label(css_classes=["caption", "numeric", "dim-label"])
            inner.append(self.fan_rpm[f])
            b = Gtk.ToggleButton(child=inner, group=first, tooltip_text=hw.FAN_NAMES[f])
            first = first or b
            b.connect("toggled", lambda b, f=f: b.get_active() and self.show_fan(f))
            self.fan_buttons[f] = b
            tabs.append(b)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(tabs)
        self.fan_status = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, margin_top=8,
                                    margin_start=12, margin_end=12, css_classes=["dim-label"])
        box.append(self.fan_status)
        self.read_factory_btn = Gtk.Button(label=_("Read factory curves"), halign=Gtk.Align.CENTER,
                                           margin_top=6, css_classes=["pill"], visible=False)
        self.read_factory_btn.connect("clicked", self.on_read_factory)
        box.append(self.read_factory_btn)
        self.curve = FanCurve(on_change=lambda: None, on_commit=self.on_curve_commit)
        box.append(self.curve)
        card = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        card.append(Gtk.ListBoxRow(child=box, activatable=False))
        self.curve_group.add(card)
        page.add(self.curve_group)

        self.sel_fan_id = self.fan_ids[0]
        self.load_profile_curves()
        self.fan_buttons[self.sel_fan_id].set_active(True)
        return page

    def fan_menu_button(self):
        """Presets, slots and helpers in one standard menu next to the graph."""
        self.fan_actions = Gio.SimpleActionGroup()
        self.insert_action_group("fans", self.fan_actions)
        for name, cb, ptype in [("preset", self.on_preset, "s"), ("slot", self.on_slot, "s"),
                                ("delete-slot", self.on_delete_slot, "s"), ("save-slot", self.on_save_slot, None),
                                ("copy-all", self.on_copy_all, None)]:
            a = Gio.SimpleAction(name=name, parameter_type=GLib.VariantType(ptype) if ptype else None)
            a.connect("activate", cb)
            self.fan_actions.add_action(a)
        self.fan_menu = Gtk.MenuButton(label=_("Presets"), valign=Gtk.Align.CENTER,
                                       css_classes=["flat"], always_show_arrow=True)
        self.fill_fan_menu()
        return self.fan_menu

    def fill_fan_menu(self):
        self.slots = self.load_slots()
        menu = Gio.Menu()
        presets = Gio.Menu()
        for key, name in PRESET_NAMES.items():
            presets.append(name, f"fans.preset::{key}")
        menu.append_section(_("For all fans"), presets)
        if self.slots:
            slots = Gio.Menu()
            for name in sorted(self.slots):
                item = Gio.MenuItem.new(name, None)
                item.set_action_and_target_value("fans.slot", GLib.Variant("s", name))
                slots.append_item(item)
            menu.append_section(_("Your slots"), slots)
        tools = Gio.Menu()
        tools.append(_("Save as slot…"), "fans.save-slot")
        if self.slots:
            delete = Gio.Menu()
            for name in sorted(self.slots):
                item = Gio.MenuItem.new(name, None)
                item.set_action_and_target_value("fans.delete-slot", GLib.Variant("s", name))
                delete.append_item(item)
            tools.append_submenu(_("Delete slot"), delete)
        tools.append(_("Use this curve for all fans"), "fans.copy-all")
        menu.append_section(None, tools)
        self.fan_menu.set_menu_model(menu)

    def sel_profile(self):
        return self.fan_profile_ids[self.fan_profile.get_selected()]

    def load_profile_curves(self):
        """Load the curves of all fans of the selected mode."""
        st = hw.saved_state()
        saved = st.get("fan_curves", {}).get(self.sel_profile(), {})
        factory = st.get("factory_curves", {}).get(self.sel_profile(), {})
        self.edit, self.fan_kind = {}, {}
        for f in self.fan_ids:
            if f in saved and saved[f].get("enabled"):
                pts, kind = saved[f]["points"], "custom"
            elif f in factory:
                pts, kind = factory[f], "factory"
            else:
                pts, kind = PRESETS["balanced"], "unknown"
            self.edit[f] = [list(p) for p in pts]
            self.fan_kind[f] = kind
        self.last_applied = self.snapshot()
        on = "custom" in self.fan_kind.values()
        self.updating = True
        self.fan_enabled.set_active(on)
        self.updating = False
        self.show_fan(self.sel_fan_id)

    def show_fan(self, fan):
        self.sel_fan_id = fan
        self.curve.points = self.edit[fan]
        self.curve.others = [(hw.FAN_NAMES[f], self.edit[f]) for f in self.fan_ids
                             if f != fan and self.fan_kind[f] != "unknown"]
        self.curve.faint = self.fan_kind[fan] == "unknown"
        self.curve.temp = hw.sensors()["temps"].get("cpu") if fan in CPU_TEMP_FANS else None
        status = {
            "custom": _("Custom curve"),
            "factory": _("Factory curve from the firmware. Drag a point to make your own."),
            "unknown": _("Kokpit hasn't read the factory curves of this mode yet. It does so when you "
                         "switch to the mode, or now: the laptop goes through every mode for a moment."),
        }[self.fan_kind[fan]]
        self.read_factory_btn.set_visible(self.fan_kind[fan] == "unknown")
        if fan == "mid":
            status += "\n" + _("This fan follows the dedicated graphics card's temperature, "
                               "so it stands still while the card sleeps.")
        self.fan_status.set_label(status)
        self.curve.queue_draw()

    def on_read_factory(self, btn):
        btn.set_sensitive(False)

        def done(ok):
            btn.set_sensitive(True)
            if ok:
                self.load_profile_curves()
        self.helper("factory-curves", ok_msg=_("Factory curves read"), done=done)

    def snapshot(self):
        return {f: [list(p) for p in pts] for f, pts in self.edit.items()}

    def apply_curves(self, fans, msg, before=None):
        """Save the given fans' curves one by one (the helper takes one fan per call)."""
        prof = self.sel_profile()
        fans = list(fans)

        def undo():
            for f, pts in before.items():
                self.edit[f][:] = pts
            self.show_fan(self.sel_fan_id)
            self.apply_curves(before.keys(), _("Change undone"))

        def run(i=0, ok=True):
            if not ok:
                return
            if i == len(fans):
                for f in fans:
                    self.fan_kind[f] = "custom"
                self.updating = True
                self.fan_enabled.set_active(True)  # dragging a factory curve turns custom curves on
                self.updating = False
                self.show_fan(self.sel_fan_id)
                self.last_applied = self.snapshot()
                if msg:
                    self.toast(msg if prof == hw.profile() else _("Curves saved for this mode"),
                               undo if before else None)
                return
            f = fans[i]
            self.helper("fan-curve", prof, f, json.dumps({"enabled": True, "points": self.edit[f]}),
                        done=lambda ok: run(i + 1, ok))
        run()

    def on_fan_switch(self, row, _pspec):
        if self.updating:
            return
        on = row.get_active()
        if on:
            self.apply_curves(self.fan_ids, _("Custom curves on"))
        else:
            prof = self.sel_profile()

            def run(i=0, ok=True):
                if ok and i < len(self.fan_ids):
                    self.helper("fan-reset", prof, self.fan_ids[i], done=lambda ok: run(i + 1, ok))
                elif ok:
                    self.load_profile_curves()
                    self.toast(_("The firmware controls the fans now"))
            run()

    def on_curve_commit(self):
        before = self.last_applied
        self.debounce("curve", 400, lambda: self.apply_curves([self.sel_fan_id], _("Curve applied"), before))

    def on_preset(self, action, param):
        before = self.snapshot()
        for f in self.fan_ids:
            self.edit[f][:] = [list(p) for p in PRESETS[param.get_string()]]
        self.show_fan(self.sel_fan_id)
        self.apply_curves(self.fan_ids, _("Preset “{name}” applied").format(
            name=PRESET_NAMES[param.get_string()]), before)

    def on_slot(self, action, param):
        name = param.get_string()
        before = self.snapshot()
        fans = [f for f in self.fan_ids if f in self.slots.get(name, {})]
        for f in fans:
            self.edit[f][:] = [list(p) for p in self.slots[name][f]]
        self.show_fan(self.sel_fan_id)
        self.apply_curves(fans, _("Slot “{name}” applied").format(name=name), before)

    def on_copy_all(self, *a):
        before = self.snapshot()
        for f in self.fan_ids:
            self.edit[f][:] = [list(p) for p in self.edit[self.sel_fan_id]]
        self.show_fan(self.sel_fan_id)
        self.apply_curves(self.fan_ids, _("All fans use this curve"), before)

    def on_save_slot(self, *a):
        d = Adw.AlertDialog(heading=_("Save slot"),
                            body=_("A slot holds the curves of all fans as they are now. "
                                   "You'll find it in the Presets menu."))
        entry = Gtk.Entry(placeholder_text=_("Name, e.g. Gaming or Night"), activates_default=True)
        d.set_extra_child(entry)
        d.add_response("cancel", _("Cancel"))
        d.add_response("save", _("Save"))
        d.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
        d.set_default_response("save")
        d.set_response_enabled("save", False)
        entry.connect("changed", lambda e: d.set_response_enabled("save", bool(e.get_text().strip())))

        def on_resp(d, r):
            if r != "save":
                return
            name = entry.get_text().strip()
            slots = self.load_slots()
            slots[name] = {f: self.edit[f] for f in self.fan_ids}
            self.write_slots(slots)
            self.fill_fan_menu()
            self.toast(_("Slot “{name}” saved").format(name=name))
        d.connect("response", on_resp)
        d.present(self)

    def on_delete_slot(self, action, param):
        name = param.get_string()
        slots = self.load_slots()
        removed = slots.pop(name, None)
        self.write_slots(slots)
        self.fill_fan_menu()

        def undo():
            s = self.load_slots()
            s[name] = removed
            self.write_slots(s)
            self.fill_fan_menu()
        self.toast(_("Slot “{name}” deleted").format(name=name), undo if removed else None)

    # ---------- Graphics ----------

    def page_gpu(self):
        page = Page(self)
        g = group(_("Graphics mode"))
        self.gpu_chk = {}
        first = None
        modes = [
            ("eco", _("Eco"), _("The dedicated GPU is completely off. Longest battery life.")),
            ("hybrid", _("Hybrid"), _("The integrated GPU draws the screen, the dedicated one wakes up for games.")),
        ]
        if hw.wmi("gpu_mux_mode") is not None:
            modes.append(("ultimate", _("dGPU only (MUX)"),
                          _("The display is wired straight to the NVIDIA GPU. Most FPS, higher power draw. "
                            "Needs a reboot and the NVIDIA driver.")))
        for key, title, sub in modes:
            row, chk = radio_row(title, sub, first)
            first = first or chk
            chk.connect("toggled", self.on_gpu_mode, key)
            self.gpu_chk[key] = chk
            g.add(row)
        mode_group = g

        g = group(_("Status"))
        self.dgpu_row = Adw.ActionRow(title=_("NVIDIA dedicated GPU"))
        self.dgpu_lbl = value_label()
        self.dgpu_row.add_suffix(self.dgpu_lbl)
        g.add(self.dgpu_row)
        self.hint_row = Adw.ActionRow(title=_("The GPU is wasting power"), visible=False)
        self.hint_row.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"]))
        hint_btn = Gtk.Button(label=_("Turn on Eco"), valign=Gtk.Align.CENTER)
        hint_btn.connect("clicked", lambda *a: self.gpu_chk["eco"].set_active(True))
        self.hint_row.add_suffix(hint_btn)
        g.add(self.hint_row)
        if hw.wmi("egpu_connected") == 1:
            self.egpu = Adw.SwitchRow(title=_("XG Mobile external GPU"))
            self.egpu.connect("notify::active", lambda r, pspec: self.updating or self.helper(
                "set", "egpu_enable", str(int(r.get_active()))))
            g.add(self.egpu)
        page.columns([mode_group], [g])
        if hw.nvidia_pci() or hw.wmi("dgpu_disable") == 1:
            if hw.driver_manager_supported():
                page.add(self.group_drivers())
            else:
                g = group(_("NVIDIA driver"))
                g.add(Adw.ActionRow(title=_("Driver management currently works on Debian 13 only"),
                                    subtitle=_("On other distributions, install the driver with their own tool.")))
                page.add(g)
        return page

    # ---------- NVIDIA drivers ----------

    def group_drivers(self):
        g = group(_("NVIDIA driver"),
                  _("Installed only from official sources: NVIDIA's or Debian's repository."))
        self.drv_status = Adw.ActionRow(title=_("Now"))
        self.drv_lbl = value_label()
        self.drv_status.add_suffix(self.drv_lbl)
        g.add(self.drv_status)

        self.drv_chk = {}
        first = None
        for key, title, badge, desc in hw.DRIVERS:
            row, chk = radio_row(title, desc, first)
            first = first or chk
            tag = Gtk.Label(label=badge, valign=Gtk.Align.CENTER,
                            css_classes=["caption", "success" if key == "nvidia-595" else
                                         "error" if key == "debian-550" else "warning"])
            row.add_suffix(tag)
            chk.connect("toggled", lambda *a: self.update_driver_buttons())
            self.drv_chk[key] = chk
            g.add(row)

        info = Adw.ActionRow(title="nvdriver (QuixiAI)",
                             subtitle=_("Community driver that removes NVIDIA's software locks (NVENC session "
                                        "limit, P2P, vGPU). Version 0.1 is very new and has only been tested on "
                                        "real hardware with a Tesla V100, so Kokpit does not install it."))
        info.add_suffix(Gtk.LinkButton(uri="https://github.com/QuixiAI/nvdriver", label=_("Project"),
                                       valign=Gtk.Align.CENTER))
        g.add(info)

        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=12)
        self.drv_remove = Gtk.Button(label=_("Remove driver"))
        self.drv_remove.connect("clicked", lambda *a: self.confirm_driver(None))
        self.drv_install = Gtk.Button(label=_("Install"), css_classes=["suggested-action"])
        self.drv_install.connect("clicked", lambda *a: self.confirm_driver(self.selected_driver()))
        buttons.append(self.drv_remove)
        buttons.append(self.drv_install)
        g.add(buttons)
        self.refresh_driver()
        return g

    def selected_driver(self):
        return next((k for k, c in self.drv_chk.items() if c.get_active()), None)

    def update_driver_buttons(self):
        st = self.drv_state
        sel = self.selected_driver()
        self.drv_install.set_sensitive(bool(sel) and sel != st["choice"])
        self.drv_install.set_label(_("Switch") if st["installed"] else _("Install"))
        self.drv_remove.set_visible(bool(st["installed"]))

    def refresh_driver(self):
        st = self.drv_state = hw.driver_status()
        if st["loaded"]:
            text = st["loaded"]
        elif st["installed"]:
            text = _("{driver} (after reboot)").format(driver=st["installed"])
        else:
            text = _("No driver")
        self.drv_lbl.set_label(text)
        if st["choice"] in self.drv_chk:
            self.drv_chk[st["choice"]].set_active(True)
        self.update_driver_buttons()

    def confirm_driver(self, choice):
        download = _("Adds NVIDIA's official repository, downloads about 500 MB and builds a kernel module.")
        texts = {
            "nvidia-595": download + " " + _("Updates stay on the 595 branch."),
            "nvidia-latest": download + " " + _("Updates always go to the newest version."),
            "nvk": _("Unblocks the open-source nouveau driver. Removes the NVIDIA driver if there is one."),
            "debian-550": _("Enables the contrib and non-free repositories and installs Debian's 550 driver. "
                            "This branch no longer gets security fixes."),
            None: _("Removes the NVIDIA driver and the repository Kokpit added. "
                    "The GPU will then have no driver."),
        }
        names = {k: t for k, t, *rest in hw.DRIVERS}
        title = _("Remove the driver?") if choice is None else \
            _("Install {driver}?").format(driver=names[choice])
        d = Adw.AlertDialog(heading=title, body=texts[choice] + "\n\n" + _("The change takes effect after a reboot."))
        d.add_response("cancel", _("Cancel"))
        d.add_response("ok", _("Remove") if choice is None else _("Install"))
        d.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE if choice is None
                                  else Adw.ResponseAppearance.SUGGESTED)
        d.connect("response", lambda d, r: r == "ok" and self.run_driver(choice))
        d.present(self)

    def run_driver(self, choice):
        """Long operation: show progress and the apt log so it's clear what's happening."""
        dlg = Adw.Dialog(title=_("NVIDIA driver"), content_width=560, content_height=460, can_close=False)
        tv = Adw.ToolbarView()
        tv.add_top_bar(Adw.HeaderBar(show_end_title_buttons=False))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12, margin_bottom=18,
                      margin_start=18, margin_end=18)
        stage = Gtk.Label(label=_("Starting…"), xalign=0, wrap=True, css_classes=["heading"])
        bar = Gtk.ProgressBar(pulse_step=0.08)
        log = Gtk.TextView(editable=False, monospace=True, cursor_visible=False, wrap_mode=Gtk.WrapMode.CHAR,
                           top_margin=6, bottom_margin=6, left_margin=6, right_margin=6)
        sw = Gtk.ScrolledWindow(child=log, vexpand=True, css_classes=["card"])
        exp = Gtk.Expander(label=_("Details"), child=sw, vexpand=True)
        close = Gtk.Button(label=_("Close"), sensitive=False, halign=Gtk.Align.END)
        reboot = Gtk.Button(label=_("Reboot"), visible=False, css_classes=["suggested-action"])
        actions = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        actions.append(close)
        actions.append(reboot)
        for w in (stage, bar, exp, actions):
            box.append(w)
        tv.set_content(box)
        dlg.set_child(tv)
        close.connect("clicked", lambda *a: dlg.force_close())
        reboot.connect("clicked", lambda *a: (dlg.force_close(), self.ask_reboot()))
        dlg.present(self)

        pulse = GLib.timeout_add(120, lambda: bar.pulse() or True)
        args = ("driver", choice) if choice else ("driver-remove",)
        try:
            proc = Gio.Subprocess.new(hw.helper_argv(*args),
                                      Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        except GLib.Error as e:
            stage.set_label(_("Could not start: {error}").format(error=e.message))
            close.set_sensitive(True)
            return
        stream = Gio.DataInputStream.new(proc.get_stdout_pipe())
        buf = log.get_buffer()

        def on_line(s, res):
            line = s.read_line_finish_utf8(res)[0]
            if line is None:
                proc.wait_async(None, on_exit)
                return
            if line.startswith("==> "):
                stage.set_label(line[4:])
            buf.insert(buf.get_end_iter(), line + "\n")
            log.scroll_to_iter(buf.get_end_iter(), 0, False, 0, 0)
            s.read_line_async(GLib.PRIORITY_DEFAULT, None, on_line)

        def on_exit(p, res):
            p.wait_finish(res)
            GLib.source_remove(pulse)
            bar.set_fraction(1)
            ok = p.get_successful()
            if not ok:
                stage.set_label(_("It didn't work. See the details below."))
                exp.set_expanded(True)
            close.set_sensitive(True)
            reboot.set_visible(ok)
            self.refresh_driver()

        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, on_line)

    def gpu_mode(self):
        if hw.wmi("gpu_mux_mode") == 0:
            return "ultimate"
        return "eco" if hw.wmi("dgpu_disable") == 1 else "hybrid"

    def on_gpu_mode(self, chk, key):
        if self.updating or not chk.get_active():
            return
        cur = self.gpu_mode()
        steps = []
        if key == "ultimate":
            steps = ([("dgpu_disable", "0")] if cur == "eco" else []) + [("gpu_mux", "0")]
        elif key == "hybrid":
            steps = [("gpu_mux", "1")] if cur == "ultimate" else [("dgpu_disable", "0")]
        elif key == "eco":
            if cur == "ultimate":
                self.toast(_("Eco can be turned on after rebooting into Hybrid mode"))
                steps = [("gpu_mux", "1")]
            else:
                steps = [("dgpu_disable", "1")]

        def run(i=0, ok=True):
            if not ok:
                self.refresh_gpu()
            elif i < len(steps):
                self.helper("set", *steps[i], done=lambda ok: run(i + 1, ok))
            else:
                self.toast(_("Graphics mode changed"))

        if any(s[0] == "gpu_mux" for s in steps):
            d = Adw.AlertDialog(heading=_("Switch graphics mode?"),
                                body=_("The MUX change takes effect after the computer reboots."))
            d.add_response("cancel", _("Cancel"))
            d.add_response("ok", _("Switch"))
            d.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
            d.connect("response", lambda d, r: run() if r == "ok" else self.refresh_gpu())
            d.present(self)
        else:
            run()

    def refresh_gpu(self):
        if not hasattr(self, "gpu_chk"):
            return
        self.updating = True
        mode = self.gpu_mode()
        if mode in self.gpu_chk:
            self.gpu_chk[mode].set_active(True)
        self.updating = False
        st = hw.dgpu()
        self.dgpu_lbl.set_label(st["text"])
        self.hint_row.set_visible(bool(st["hint"]))
        self.hint_row.set_subtitle(st["hint"] or "")
        self.banner.set_revealed(hw.wmi("gpu_mux_mode") != self.mux_at_start)

    def ask_reboot(self, *a):
        d = Adw.AlertDialog(heading=_("Reboot the computer?"), body=_("Unsaved work will be lost."))
        d.add_response("cancel", _("Cancel"))
        d.add_response("reboot", _("Reboot"))
        d.set_response_appearance("reboot", Adw.ResponseAppearance.DESTRUCTIVE)
        d.connect("response", lambda d, r: r == "reboot" and Gio.Subprocess.new(
            ["systemctl", "reboot"], Gio.SubprocessFlags.NONE))
        d.present(self)

    # ---------- Display ----------

    def page_display(self):
        page = Page(self)
        self.switches = {}
        left, right = [], []

        g = group(_("Built-in display"))
        panel = display.builtin()
        if panel and len(panel["rates"]) > 1:
            self.rate_ids = [mode_id for hz, mode_id in panel["rates"]]
            rate = Adw.ComboRow(title=_("Refresh rate"),
                                subtitle=_("A lower rate saves battery, a higher one is smoother"),
                                model=Gtk.StringList.new([f"{hz} Hz" for hz, mode_id in panel["rates"]]))
            rate.set_selected([hz for hz, m in panel["rates"]].index(panel["rate"])
                              if panel["rate"] in [hz for hz, m in panel["rates"]] else 0)
            rate.connect("notify::selected", self.on_rate)
            g.add(rate)
        if panel and panel["hdr_supported"]:
            hdr = Adw.SwitchRow(title="HDR", subtitle=_("High dynamic range. Brighter highlights in HDR "
                                                        "videos and games; set brightness in GNOME as usual."),
                                active=panel["hdr"])
            hdr.connect("notify::active", lambda r, p: display.apply_builtin(hdr=r.get_active())
                        or self.toast(_("The display setting could not be changed")))
            g.add(hdr)
        modes = hw.mini_led_modes()
        if modes:
            self.mini_modes = modes
            mini = Adw.ComboRow(title=_("Mini-LED local dimming"),
                                model=Gtk.StringList.new([hw.MINI_LED_NAMES.get(m, (str(m),))[0] for m in modes]))
            cur = hw.wmi("mini_led_mode")
            if cur in modes:
                mini.set_selected(modes.index(cur))
                mini.set_subtitle(hw.MINI_LED_NAMES.get(cur, ("", ""))[1])
            mini.connect("notify::selected", self.on_mini_led)
            g.add(mini)
        if hw.wmi("panel_od") is not None:
            r = Adw.SwitchRow(title=_("Panel overdrive"), subtitle=_("Faster pixel response, sharper motion in games"))
            r.connect("notify::active", lambda r, p: self.updating or self.helper(
                "set", "panel_od", str(int(r.get_active()))))
            self.switches["panel_od"] = r
            g.add(r)
        if panel or modes or hw.wmi("panel_od") is not None:
            left.append(g)

        ts = display.gsettings("org.gnome.settings-daemon.peripherals.touchscreen") \
            if display.has_accelerometer() else None
        tablet = hw.tablet_supported()
        if ts or tablet:
            g = group(_("Touch and rotation"))
            if ts:
                r = Adw.SwitchRow(title=_("Rotation lock"),
                                  subtitle=_("Keep the screen orientation when you turn the laptop into "
                                             "tablet or tent mode"))
                ts.bind("orientation-lock", r, "active", Gio.SettingsBindFlags.DEFAULT)
                g.add(r)
            if tablet:
                self.add_tablet_rows(g)
            left.append(g)

        right.append(self.group_colours())
        page.columns(left, right)
        return page

    def add_tablet_rows(self, g):
        cfg = hw.saved_state().get("tablet", {})
        exp = Adw.ExpanderRow(title=_("When folded into a tablet"),
                              subtitle=_("GNOME already rotates the screen and shows the on-screen keyboard"),
                              show_enable_switch=True, enable_expansion=bool(cfg.get("enabled")),
                              expanded=bool(cfg.get("enabled")))
        prof_ids = ["keep"] + hw.profiles()
        prof = Adw.ComboRow(title=_("Performance mode"), model=Gtk.StringList.new(
            [_("Don't change")] + [hw.PROFILE_NAMES.get(p, (p,))[0] for p in prof_ids[1:]]))
        prof.set_selected(prof_ids.index(cfg["profile"]) if cfg.get("profile") in prof_ids else 0)
        kbd = Adw.SwitchRow(title=_("Turn off keyboard backlight"),
                            subtitle=_("The keyboard faces the table. It lights up again when you fold back."),
                            active=cfg.get("kbd_off", True))
        exp.add_row(prof)
        exp.add_row(kbd)
        g.add(exp)

        def changed(*a):
            on = exp.get_enable_expansion()
            args = ("tablet", str(int(on)), prof_ids[prof.get_selected()], str(int(kbd.get_active())))
            self.debounce("tablet", 300, lambda: self.helper(
                *args, ok_msg=_("Tablet mode actions on") if on else _("Tablet mode actions off")))
        exp.connect("notify::enable-expansion", changed)
        prof.connect("notify::selected", changed)
        kbd.connect("notify::active", changed)

    def on_rate(self, row, _pspec):
        if display.apply_builtin(mode_id=self.rate_ids[row.get_selected()]):
            self.toast(_("Refresh rate changed"))
        else:
            self.toast(_("The display setting could not be changed"))

    def on_mini_led(self, row, _pspec):
        m = self.mini_modes[row.get_selected()]
        row.set_subtitle(hw.MINI_LED_NAMES.get(m, ("", ""))[1])
        self.helper("set", "mini_led_mode", str(m))

    def group_colours(self):
        g = group(_("Colours"))
        dev, profs = display.profiles()
        if dev:
            gv = display.gnome_version()
            sub = _("Accurate colours need a profile for your panel, for example from a calibration. "
                    "GNOME before version 49 applies only its calibration curves.") if gv and gv < 49 else \
                _("Accurate colours need a profile for your panel, for example from a calibration.")
            self.colour_profiles = [p for p, title, fname in profs]
            names = [_("Native (no profile)")] + [title or os.path.basename(fname) for p, title, fname in profs]
            row = Adw.ComboRow(title=_("Colour profile"), subtitle=sub, model=Gtk.StringList.new(names))
            row.set_selected(1 if profs and display.enabled(dev) else 0)
            row.connect("notify::selected", lambda r, p: self.on_colour_profile(dev, r.get_selected()))
            imp = Gtk.Button(icon_name="document-open-symbolic", tooltip_text=_("Import an ICC profile…"),
                             css_classes=["flat"], valign=Gtk.Align.CENTER)
            imp.connect("clicked", lambda *a: self.import_icc(dev))
            row.add_suffix(imp)
            g.add(row)
        color = display.gsettings("org.gnome.settings-daemon.plugins.color")
        if color:
            nl = Adw.SwitchRow(title=_("Night Light"), subtitle=_("Warmer colours in the evening, easier on the eyes"))
            color.bind("night-light-enabled", nl, "active", Gio.SettingsBindFlags.DEFAULT)
            g.add(nl)
            warm = Adw.ActionRow(title=_("Warmth"))
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1700, 4700, 100)
            scale.set_inverted(True)  # right = warmer (lower Kelvin)
            scale.set_hexpand(True)
            scale.set_draw_value(False)
            scale.set_value(color.get_uint("night-light-temperature"))
            scale.connect("value-changed", lambda s: color.set_uint("night-light-temperature", int(s.get_value())))
            warm.add_suffix(scale)
            nl.bind_property("active", warm, "sensitive", GObject.BindingFlags.SYNC_CREATE)
            g.add(warm)
        return g

    def on_colour_profile(self, dev, idx):
        if idx == 0:
            display.set_enabled(dev, False)
        else:
            display.set_enabled(dev, True)
            display.make_default(dev, self.colour_profiles[idx - 1])
        self.toast(_("Colour profile changed"))

    def import_icc(self, dev):
        f = Gtk.FileFilter(name=_("ICC colour profiles"))
        f.add_pattern("*.icc")
        f.add_pattern("*.icm")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(f)
        dlg = Gtk.FileDialog(title=_("Import an ICC profile"), filters=filters)

        def done(d, res):
            try:
                file = d.open_finish(res)
            except GLib.Error:
                return
            if display.import_profile(dev, file.get_path()):
                self.toast(_("Profile imported. Reopen Kokpit to see it in the list."))
            else:
                self.toast(_("The profile could not be imported"))
        dlg.open(self, None, done)

    # ---------- Device ----------

    def page_system(self):
        page = Page(self)
        left, right = [], []
        self.kbd_row = None
        k = hw.kbd()
        aura = hw.aura_hidraw()
        if k or aura:
            g = group(_("Keyboard"))
            if k:
                levels = KBD_LEVELS if k["max"] == 3 else [str(i) for i in range(k["max"] + 1)]
                self.kbd_row = Adw.ComboRow(title=_("Brightness"), model=Gtk.StringList.new(levels))
                self.kbd_row.connect("notify::selected", lambda r, pspec: self.updating or self.helper(
                    "set", "kbd_brightness", str(r.get_selected())))
                g.add(self.kbd_row)
            if aura:
                self.add_aura_rows(g)
            left.append(g)

        if hw.wmi("boot_sound") is not None:
            g = group(_("Sound"))
            r = Adw.SwitchRow(title=_("Boot sound"), subtitle=_("The ROG sound when the computer starts"))
            r.connect("notify::active", lambda r, p: self.updating or self.helper(
                "set", "boot_sound", str(int(r.get_active()))))
            self.switches["boot_sound"] = r
            g.add(r)
            left.append(g)

        self.spins = {}
        if hw.wmi("nv_dynamic_boost") is not None:
            g = group("NVIDIA", _("Only has an effect with the NVIDIA driver installed."))
            for key, title, sub, lo, hi in [
                ("nv_dynamic_boost", _("Dynamic Boost (W)"),
                 _("How many extra watts the GPU may take from the CPU"), 5, 25),
                ("nv_temp_target", _("Temperature target (°C)"), _("Above this temperature the GPU slows down"),
                 75, 87),
            ]:
                r = Adw.SpinRow.new_with_range(lo, hi, 1)
                r.set_title(title)
                r.set_subtitle(sub)
                r.connect("notify::value", lambda r, pspec, key=key: self.updating or self.debounce(
                    key, 700, lambda: self.helper("set", key, str(int(r.get_value())))))
                self.spins[key] = r
                g.add(r)
            left.append(g)

        if keys.available():
            self.keys_group = group(
                _("Key bindings"),
                _("Assign actions to ASUS keys, such as the ROG key, or to any combination. "
                  "Fn+F5 switches modes directly in the firmware and can't be assigned."))
            add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text=_("Add a binding"),
                             css_classes=["flat"], valign=Gtk.Align.CENTER)
            add.connect("clicked", lambda *a: self.shortcut_dialog())
            self.keys_group.set_header_suffix(add)
            self.key_rows = []
            right.append(self.keys_group)
            self.refresh_keys()

        g = group(_("Application"))
        codes = [code for code, name in i18n.LANGUAGES]
        labels = [name or _("System default") for code, name in i18n.LANGUAGES]
        lang_row = Adw.ComboRow(title=_("Language"), model=Gtk.StringList.new(labels))
        current = i18n.chosen_language()
        lang_row.set_selected(codes.index(current) if current in codes else 0)
        lang_row.connect("notify::selected", lambda r, pspec: self.on_language(codes[r.get_selected()]))
        g.add(lang_row)
        right.append(g)

        g = group(_("System"))
        for title, val in [(_("Model"), hw.model()), (_("Kernel"), os.uname().release),
                           (_("Saved settings"), "/etc/kokpit/state.json"), (_("Version"), VERSION)]:
            r = Adw.ActionRow(title=title, subtitle=val, subtitle_selectable=True,
                              css_classes=["property"])
            g.add(r)
        right.append(g)
        page.columns(left, right)
        return page

    # ---------- keyboard lighting ----------

    def add_aura_rows(self, g):
        st = hw.saved_state()
        self.aura = dict({"mode": "static", "colour": "ff0000", "speed": "med"}, **st.get("aura", {}))
        modes = hw.aura_modes()
        mode_ids = [m for m, name in modes]
        speed_ids = [s for s, name in hw.AURA_SPEEDS]

        effect = Adw.ComboRow(title=_("Effect"), model=Gtk.StringList.new([n for m, n in modes]))
        effect.set_selected(mode_ids.index(self.aura["mode"]) if self.aura["mode"] in mode_ids else 0)
        g.add(effect)

        colour_row = Adw.ActionRow(title=_("Colour"))
        rgba = Gdk.RGBA()
        rgba.parse("#" + self.aura["colour"])
        colour_btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False), rgba=rgba,
                                           valign=Gtk.Align.CENTER)
        colour_row.add_suffix(colour_btn)
        colour_row.set_activatable_widget(colour_btn)
        g.add(colour_row)

        speed = Adw.ComboRow(title=_("Speed"), model=Gtk.StringList.new([n for s, n in hw.AURA_SPEEDS]))
        speed.set_selected(speed_ids.index(self.aura["speed"]) if self.aura["speed"] in speed_ids else 1)
        g.add(speed)

        def sync():
            m = mode_ids[effect.get_selected()]
            colour_row.set_sensitive(m in ("static", "breathe", "pulse"))
            speed.set_sensitive(m != "static")

        def changed(*a):
            sync()
            c = colour_btn.get_rgba()
            self.aura = {"mode": mode_ids[effect.get_selected()],
                         "colour": "%02x%02x%02x" % (round(c.red * 255), round(c.green * 255), round(c.blue * 255)),
                         "speed": speed_ids[speed.get_selected()]}
            self.debounce("aura", 300, lambda: self.helper("aura", self.aura["mode"], self.aura["colour"],
                                                           self.aura["speed"]))
        sync()
        effect.connect("notify::selected", changed)
        speed.connect("notify::selected", changed)
        colour_btn.connect("notify::rgba", changed)

        if hw.aura_power_supported():
            power = dict({"boot": 1, "awake": 1, "sleep": 0, "shutdown": 1}, **st.get("aura_power", {}))
            exp = Adw.ExpanderRow(title=_("When the keyboard lights up"))
            rows = {}

            def power_changed(*a):
                vals = [str(int(rows[k].get_active())) for k, t, s in hw.AURA_POWER]
                self.debounce("aura-power", 300, lambda: self.helper("aura-power", *vals))
            for key, title, sub in hw.AURA_POWER:
                r = Adw.SwitchRow(title=title, subtitle=sub, active=bool(power.get(key)))
                r.connect("notify::active", power_changed)
                rows[key] = r
                exp.add_row(r)
            g.add(exp)

    def on_language(self, code):
        if code == i18n.chosen_language():
            return
        i18n.set_language(code)
        # The whole UI is built in the chosen language, so simply start again.
        os.execv(sys.executable, [sys.executable, os.path.realpath(__file__)])

    # ---------- key bindings ----------

    def refresh_keys(self):
        for r in self.key_rows:
            self.keys_group.remove(r)
        self.key_rows = []
        bindings = keys.list_bindings()
        if not bindings:
            r = Adw.ActionRow(title=_("No bindings yet"), subtitle=_("Add one with the + button"))
            self.key_rows.append(r)
            self.keys_group.add(r)
        for b in bindings:
            title = keys.ACTION_NAMES.get(b["command"], b["command"])
            r = Adw.ActionRow(title=title, subtitle=_("ROG key") if b["binding"] == keys.ROG_KEY else None)
            r.add_suffix(Gtk.ShortcutLabel(accelerator=b["binding"], valign=Gtk.Align.CENTER,
                                           disabled_text=_("No key")))
            rm = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text=_("Remove"),
                            css_classes=["flat"], valign=Gtk.Align.CENTER)
            rm.connect("clicked", lambda btn, p=b["path"]: (keys.remove(p), self.refresh_keys()))
            r.add_suffix(rm)
            self.key_rows.append(r)
            self.keys_group.add(r)

    def shortcut_dialog(self):
        dlg = Adw.Dialog(title=_("New binding"), content_width=460)
        tv = Adw.ToolbarView()
        header = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        cancel = Gtk.Button(label=_("Cancel"))
        cancel.connect("clicked", lambda *a: dlg.close())
        save = Gtk.Button(label=_("Add"), css_classes=["suggested-action"], sensitive=False)
        header.pack_start(cancel)
        header.pack_end(save)
        tv.add_top_bar(header)

        page = Adw.PreferencesPage()
        g = Adw.PreferencesGroup()
        press = _("Press a key or a combination…")
        key_row = Adw.ActionRow(title=_("Key"), subtitle=press)
        label = Gtk.ShortcutLabel(disabled_text=_("Waiting for a key"), valign=Gtk.Align.CENTER)
        key_row.add_suffix(label)
        again = Gtk.Button(label=_("Again"), valign=Gtk.Align.CENTER, visible=False)
        key_row.add_suffix(again)
        g.add(key_row)
        action = Adw.ComboRow(title=_("Action"), model=Gtk.StringList.new(
            [name for cmd, name in keys.ACTIONS] + [_("Custom command…")]))
        g.add(action)
        custom = Adw.EntryRow(title=_("Command"), visible=False)
        g.add(custom)
        page.add(g)
        tv.set_content(page)
        dlg.set_child(tv)

        state = {"accel": None, "capturing": True}

        def valid():
            ok = bool(state["accel"]) and (action.get_selected() < len(keys.ACTIONS) or custom.get_text().strip())
            save.set_sensitive(ok)

        def on_key(ctrl, keyval, code, mods):
            if not state["capturing"]:
                return False
            if keyval == Gdk.KEY_Escape and not mods:
                return False
            mods &= Gtk.accelerator_get_default_mod_mask()
            if not Gtk.accelerator_valid(keyval, mods) and not Gdk.keyval_name(keyval).startswith("XF86"):
                return True  # a modifier on its own: keep waiting
            state["accel"] = Gtk.accelerator_name(keyval, mods)
            state["capturing"] = False
            label.set_accelerator(state["accel"])
            key_row.set_subtitle(None)
            again.set_visible(True)
            valid()
            return True

        def recapture(*a):
            state.update(accel=None, capturing=True)
            label.set_accelerator("")
            key_row.set_subtitle(press)
            again.set_visible(False)
            valid()

        ctrl = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        ctrl.connect("key-pressed", on_key)
        dlg.add_controller(ctrl)
        again.connect("clicked", recapture)
        action.connect("notify::selected", lambda *a: (custom.set_visible(
            action.get_selected() == len(keys.ACTIONS)), valid()))
        custom.connect("changed", lambda *a: valid())

        def on_save(*a):
            i = action.get_selected()
            cmd = keys.ACTIONS[i][0] if i < len(keys.ACTIONS) else custom.get_text().strip()
            keys.add(state["accel"], cmd)
            self.refresh_keys()
            self.toast(_("Binding added"))
            dlg.close()
        save.connect("clicked", on_save)
        dlg.present(self)

    # ---------- refresh ----------

    def refresh(self):
        s = hw.sensors()
        for key, lbl in self.sensor_lbl.items():
            if key.startswith("fan_"):
                lbl.set_label(_("{rpm} RPM").format(rpm=s["fans"].get(key[4:], 0)))
            elif key in s["temps"]:
                lbl.set_label(f"{s['temps'][key]:.0f} °C")
        b = s["battery"]
        if b:
            text = f"{b['capacity']} % · {b['status']}"
            if b["power"]:
                text += f" · {b['power']:.1f} W"
            self.bat_lbl.set_label(text)

        self.updating = True
        prof = hw.profile()
        if prof in self.profile_chk:
            self.profile_chk[prof].set_active(True)
        if self.limit_row and b and b["limit"] is not None and not self.timers.get("limit"):
            self.limit_row.set_value(b["limit"])
            self.once_btn.set_sensitive(b["limit"] < 100)
        k = hw.kbd()
        if self.kbd_row and k:
            self.kbd_row.set_selected(k["value"])
        for key, r in self.switches.items():
            r.set_active(hw.wmi(key) == 1)
        for key, r in self.spins.items():
            v = hw.wmi(key)
            if v is not None and not self.timers.get(key):
                r.set_value(v)
        self.updating = False

        if hasattr(self, "curve"):
            self.curve.temp = s["temps"].get("cpu") if self.sel_fan_id in CPU_TEMP_FANS else None
            self.curve.queue_draw()
            for f, lbl in self.fan_rpm.items():
                rpm = s["fans"].get(f)
                lbl.set_label(_("{rpm} RPM").format(rpm=rpm) if rpm is not None else "")
        self.refresh_gpu()
        self.reapply_curves(prof)
        return True

    def reapply_curves(self, prof):
        """Mode switched elsewhere (Fn+F5, GNOME): the firmware drops custom curves, so load them again."""
        if prof == self.reapplied_for:
            return
        self.reapplied_for = prof
        curves = hw.saved_state().get("fan_curves", {}).get(prof, {})
        if any(c.get("enabled") and not hw.fan_curve_live(f)[1] for f, c in curves.items()):
            self.helper("set", "profile", prof, "--no-save", ok_msg=_("Custom fan curves loaded again"))


class App(Adw.Application):
    def __init__(self):
        flags = Gio.ApplicationFlags.NON_UNIQUE if os.environ.get("KOKPIT_PAGE") \
            else Gio.ApplicationFlags.DEFAULT_FLAGS
        super().__init__(application_id=APP_ID, flags=flags)
        about = Gio.SimpleAction(name="about")
        about.connect("activate", self.on_about)
        self.add_action(about)

    def do_activate(self):
        win = self.get_active_window()
        if not win:
            win = Window(self)
            if not os.environ.get("KOKPIT_PAGE") and keys.available():
                try:
                    if keys.ensure_rog_key():
                        win.refresh_keys() if hasattr(win, "keys_group") else None
                        win.toast(_("The ROG key now opens Kokpit. You can change it on the Device page."))
                except GLib.Error:
                    pass
        win.present()

    def on_about(self, *a):
        Adw.AboutDialog(
            application_name="Kokpit", version=VERSION, application_icon="computer-symbolic",
            developer_name=_("Kokpit contributors"), license_type=Gtk.License.GPL_3_0,
            website="https://github.com/Cocoooooonut/kokpit",
            issue_url="https://github.com/Cocoooooonut/kokpit/issues",
            comments=_("Control center for ASUS gaming laptops on Linux. "
                       "No background services, no ads, no telemetry.") + "\n\n" +
            _("Unofficial and not affiliated with ASUS or NVIDIA. Provided without any warranty: "
              "it changes firmware settings and installs drivers, so use it at your own risk."),
        ).present(self.get_active_window())


if __name__ == "__main__":
    sys.exit(App().run([sys.argv[0]]))
