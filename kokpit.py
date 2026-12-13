#!/usr/bin/python3
"""Kokpit – ovládání herních notebooků ASUS na Linuxu.

Bez argumentů otevře okno. S argumenty funguje jako příkaz:
  kokpit stav
  kokpit stav --json
  kokpit profil tichy|vyvazeny|vykon|dalsi
  kokpit nabijeni 20-100
  kokpit klavesnice 0-3|dalsi
  kokpit prepnout panel_od|boot_sound
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import hw  # noqa: E402

APP_ID = "cz.kokpit.Kokpit"
VERSION = "0.1"


# ======================= příkazová řádka =======================

def cli(args):
    aliases = {"tichy": "quiet", "tichý": "quiet", "vyvazeny": "balanced", "vyvážený": "balanced",
               "vykon": "performance", "výkon": "performance"}
    cmd = args[0]
    if cmd in ("stav", "status"):
        s = hw.sensors()
        if "--json" in args:
            s.update(model=hw.model(), profile=hw.profile(), profiles=hw.profiles(), dgpu=hw.dgpu(),
                     keyboard=hw.kbd(), gpu_mux=hw.wmi("gpu_mux_mode"), dgpu_disable=hw.wmi("dgpu_disable"),
                     panel_od=hw.wmi("panel_od"),
                     fan_curves={f: dict(zip(("points", "custom"), hw.fan_curve_live(f)))
                                 for f in hw.FAN_INDEX if hw.fan_curve_live(f)[0]})
            print(json.dumps(s, ensure_ascii=False, indent=2))
            return 0
        print(f"Model:     {hw.model()}")
        print(f"Profil:    {hw.PROFILE_NAMES.get(hw.profile(), (hw.profile(),))[0]}")
        for k, v in s["temps"].items():
            print(f"Teplota {k}: {v:.0f} °C")
        for k, v in s["fans"].items():
            print(f"Ventilátor {hw.FAN_NAMES.get(k, k)}: {v} ot/min")
        b = s["battery"]
        if b:
            print(f"Baterie:   {b['capacity']} % – {b['status']}, limit {b['limit']} %")
        print(f"dGPU:      {hw.dgpu()['text']}")
        return 0
    msg = None
    if cmd in ("profil", "profile") and len(args) == 2:
        target = aliases.get(args[1], args[1])
        if target in ("dalsi", "další", "next"):
            ps = hw.profiles()
            target = ps[(ps.index(hw.profile()) + 1) % len(ps)] if hw.profile() in ps else ps[0]
        ok, err = hw.run_helper("set", "profile", target)
        msg = "Režim: " + hw.PROFILE_NAMES.get(target, (target,))[0]
    elif cmd in ("nabijeni", "nabíjení", "charge") and len(args) == 2:
        ok, err = hw.run_helper("set", "charge_limit", args[1])
    elif cmd in ("klavesnice", "klávesnice", "kbd") and len(args) == 2:
        k = hw.kbd()
        if not k:
            print("Podsvícení klávesnice nenalezeno", file=sys.stderr)
            return 1
        v = (k["value"] + 1) % (k["max"] + 1) if args[1] in ("dalsi", "další", "next") else int(args[1])
        ok, err = hw.run_helper("set", "kbd_brightness", str(v))
    elif cmd in ("prepnout", "přepnout", "toggle") and len(args) == 2 and args[1] in ("panel_od", "boot_sound"):
        v = 0 if hw.wmi(args[1]) == 1 else 1
        ok, err = hw.run_helper("set", args[1], str(v))
        msg = {"panel_od": "Overdrive displeje", "boot_sound": "Zvuk při zapnutí"}[args[1]] + \
            (" zapnut" if v else " vypnut")
    else:
        print(__doc__)
        return 2
    if not ok:
        print(err, file=sys.stderr)
    elif msg and not sys.stdout.isatty():
        notify(msg)  # spuštěno klávesovou zkratkou – dej najevo, co se stalo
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


if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
    sys.exit(cli(sys.argv[1:]))


# ======================= grafické rozhraní =======================
# Jen standardní prvky libadwaita (stejné jako GNOME Nastavení), žádné vlastní CSS.

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402
import keys  # noqa: E402

PRESETS = {
    "Tichá": [[40, 0], [50, 20], [60, 45], [68, 75], [75, 110], [82, 150], [88, 200], [95, 255]],
    "Vyvážená": [[40, 20], [50, 45], [58, 70], [65, 100], [72, 135], [80, 175], [87, 220], [95, 255]],
    "Chladná": [[35, 50], [45, 80], [52, 110], [60, 145], [67, 180], [74, 215], [80, 245], [88, 255]],
}
KBD_LEVELS = ["Vypnuto", "Nízké", "Střední", "Vysoké"]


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


class FanCurve(Gtk.DrawingArea):
    """Graf křivky ventilátoru, body jdou tahat myší. Barvy bere z motivu."""
    TMIN, TMAX = 20, 110
    PAD = 36

    def __init__(self, on_change):
        super().__init__(content_height=280, hexpand=True, margin_top=12, margin_bottom=12,
                         margin_start=12, margin_end=12)
        self.points = [list(p) for p in PRESETS["Vyvážená"]]
        self.temp = None
        self.drag = None
        self.on_change = on_change
        self.set_draw_func(self._draw)
        g = Gtk.GestureDrag()
        g.connect("drag-begin", self._begin)
        g.connect("drag-update", self._update)
        g.connect("drag-end", lambda *a: setattr(self, "drag", None))
        self.add_controller(g)

    def _xy(self, t, p, w, h):
        return (self.PAD + (t - self.TMIN) / (self.TMAX - self.TMIN) * (w - 2 * self.PAD),
                h - self.PAD - p / 255 * (h - 2 * self.PAD))

    def _begin(self, g, x, y):
        w, h = self.get_width(), self.get_height()
        dist = [((px - x) ** 2 + (py - y) ** 2, i)
                for i, (px, py) in enumerate(self._xy(t, p, w, h) for t, p in self.points)]
        d, i = min(dist)
        self.drag = (i, x, y) if d < 400 else None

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

    def _draw(self, area, cr, w, h):
        fg = self.get_color()
        sm = Adw.StyleManager.get_default()
        if hasattr(sm, "get_accent_color_rgba"):  # libadwaita 1.6+
            accent = sm.get_accent_color_rgba()
        else:
            accent = Gdk.RGBA()
            accent.parse("#3584e4")
        alpha = 1 if self.get_sensitive() else .35
        cr.set_line_width(1)
        cr.set_font_size(10)
        for t in range(30, 111, 10):
            x, _ = self._xy(t, 0, w, h)
            cr.set_source_rgba(fg.red, fg.green, fg.blue, .08)
            cr.move_to(x, self.PAD); cr.line_to(x, h - self.PAD); cr.stroke()
            cr.set_source_rgba(fg.red, fg.green, fg.blue, .55)
            cr.move_to(x - 9, h - self.PAD + 16); cr.show_text(f"{t}°")
        for pct in range(0, 101, 25):
            _, y = self._xy(0, pct * 2.55, w, h)
            cr.set_source_rgba(fg.red, fg.green, fg.blue, .08)
            cr.move_to(self.PAD, y); cr.line_to(w - self.PAD, y); cr.stroke()
            cr.set_source_rgba(fg.red, fg.green, fg.blue, .55)
            cr.move_to(0, y + 4); cr.show_text(f"{pct} %")
        if self.temp:
            x, _ = self._xy(self.temp, 0, w, h)
            cr.set_source_rgba(fg.red, fg.green, fg.blue, .5)
            cr.set_dash([3, 3]); cr.move_to(x, self.PAD); cr.line_to(x, h - self.PAD); cr.stroke(); cr.set_dash([])
            cr.move_to(x + 4, self.PAD - 4); cr.show_text(f"{self.temp:.0f} °C")
        cr.set_source_rgba(accent.red, accent.green, accent.blue, alpha)
        cr.set_line_width(2)
        for i, (t, p) in enumerate(self.points):
            cr.line_to(*self._xy(t, p, w, h)) if i else cr.move_to(*self._xy(t, p, w, h))
        cr.stroke()
        for t, p in self.points:
            cr.arc(*self._xy(t, p, w, h), 5, 0, 6.3)
            cr.fill()


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Kokpit", default_width=760, default_height=int(os.environ.get("KOKPIT_HEIGHT", 720)))
        self.updating = False
        self.reapplied_for = None
        self.mux_at_start = hw.wmi("gpu_mux_mode")
        self.timers = {}

        stack = Adw.ViewStack()
        switcher = Adw.ViewSwitcher(stack=stack, policy=Adw.ViewSwitcherPolicy.WIDE)
        header = Adw.HeaderBar(title_widget=switcher)
        menu = Gio.Menu()
        menu.append("O aplikaci Kokpit", "app.about")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, primary=True,
                                       tooltip_text="Hlavní nabídka"))

        self.banner = Adw.Banner(title="Změna grafiky se projeví po restartu", button_label="Restartovat")
        self.banner.connect("button-clicked", self.ask_reboot)

        bar = Adw.ViewSwitcherBar(stack=stack)
        tv = Adw.ToolbarView(content=stack)
        tv.add_top_bar(header)
        tv.add_top_bar(self.banner)
        tv.add_bottom_bar(bar)
        self.toasts = Adw.ToastOverlay(child=tv)
        self.set_content(self.toasts)

        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 550sp"))
        bp.add_setter(header, "title-widget", Gtk.Label(label="Kokpit", css_classes=["title"]))
        bp.add_setter(bar, "reveal", True)
        self.add_breakpoint(bp)

        stack.add_titled_with_icon(self.page_overview(), "prehled", "Přehled", "speedometer-symbolic")
        if hw.fan_curve_supported():
            stack.add_titled_with_icon(self.page_fans(), "ventilatory", "Ventilátory", "weather-windy-symbolic")
        if hw.nvidia_pci() or hw.wmi("dgpu_disable") is not None:
            stack.add_titled_with_icon(self.page_gpu(), "grafika", "Grafika", "video-display-symbolic")
        stack.add_titled_with_icon(self.page_system(), "system", "Zařízení", "preferences-system-symbolic")
        if os.environ.get("KOKPIT_PAGE"):
            stack.set_visible_child_name(os.environ["KOKPIT_PAGE"])

        self.refresh()
        GLib.timeout_add_seconds(2, self.refresh)

    # ---------- pomocníci ----------

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=text, timeout=3))

    def helper(self, *args, ok_msg=None, done=None):
        try:
            proc = Gio.Subprocess.new(hw.helper_argv(*args),
                                      Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
        except GLib.Error as e:
            self.toast(f"Nepodařilo se spustit pomocníka: {e.message}")
            return

        def finished(p, res):
            _, out, err = p.communicate_utf8_finish(res)
            ok = p.get_successful()
            if ok and ok_msg:
                self.toast(ok_msg)
            elif not ok:
                lines = (err or out or "").strip().splitlines()
                self.toast(lines[-1] if lines else "Změnu se nepodařilo provést")
            if done:
                done(ok)
            self.refresh()
        proc.communicate_utf8_async(None, None, finished)

    def debounce(self, key, ms, fn):
        """Posuvníky a číselníky – zapisujeme až po chvilce klidu, ne při každém pohybu."""
        if self.timers.get(key):
            GLib.source_remove(self.timers[key])

        def go():
            self.timers[key] = None
            fn()
            return False
        self.timers[key] = GLib.timeout_add(ms, go)

    @staticmethod
    def group(title, desc=None):
        return Adw.PreferencesGroup(title=title, description=desc)

    # ---------- Přehled ----------

    def page_overview(self):
        page = Adw.PreferencesPage(description=hw.model())

        g = self.group("Režim výkonu", "Totéž přepíná Fn+F5 i nabídka baterie v GNOME.")
        self.profile_chk = {}
        first = None
        for p in hw.profiles():
            name, desc = hw.PROFILE_NAMES.get(p, (p, ""))
            row, chk = radio_row(name, desc, first)
            first = first or chk
            chk.connect("toggled", self.on_profile, p)
            self.profile_chk[p] = chk
            g.add(row)
        page.add(g)

        self.limit_row = None
        b = hw.battery()
        if b:
            g = self.group("Baterie")
            self.bat_row = Adw.ActionRow(title="Stav")
            self.bat_lbl = value_label()
            self.bat_row.add_suffix(self.bat_lbl)
            g.add(self.bat_row)
            if b["health"]:
                r = Adw.ActionRow(title="Zdraví baterie", subtitle="Kapacita oproti nové baterii")
                lbl = value_label()
                lbl.set_label(f"{b['health']} %")
                r.add_suffix(lbl)
                g.add(r)
            if b["limit"] is not None:
                self.limit_row = Adw.SpinRow.new_with_range(20, 100, 5)
                self.limit_row.set_title("Nabíjet maximálně do (%)")
                self.limit_row.set_subtitle("Když je notebook hlavně v zásuvce, 80 % prodlouží život baterie")
                self.limit_row.connect("notify::value", self.on_limit)
                g.add(self.limit_row)
                once = Adw.ActionRow(title="Jednorázově nabít na 100 %",
                                     subtitle="Po restartu se vrátí nastavený limit")
                btn = self.once_btn = Gtk.Button(label="Nabít", valign=Gtk.Align.CENTER)
                btn.connect("clicked", lambda *_: self.helper(
                    "set", "charge_limit", "100", "--no-save", ok_msg="Nabíjím na 100 % do příštího restartu"))
                once.add_suffix(btn)
                g.add(once)
            page.add(g)

        g = self.group("Senzory")
        self.sensor_lbl = {}
        s = hw.sensors()
        rows = [("cpu", "Procesor"), ("igpu", "Integrovaná grafika")]
        rows += [(f"fan_{f}", f"Ventilátor – {hw.FAN_NAMES.get(f, f).lower()}") for f in s["fans"]]
        for key, title in rows:
            if key in s["temps"] or key.startswith("fan_"):
                r = Adw.ActionRow(title=title)
                self.sensor_lbl[key] = value_label()
                r.add_suffix(self.sensor_lbl[key])
                g.add(r)
        page.add(g)
        return page

    def on_profile(self, chk, p):
        if self.updating or not chk.get_active():
            return
        self.reapplied_for = p
        self.helper("set", "profile", p)

    def on_limit(self, row, _p):
        if self.updating:
            return
        v = int(row.get_value())
        self.debounce("limit", 700, lambda: self.helper(
            "set", "charge_limit", str(v), ok_msg=f"Baterie se bude nabíjet do {v} %"))

    # ---------- Ventilátory ----------

    SLOTS_FILE = os.path.join(GLib.get_user_config_dir(), "kokpit", "sloty.json")

    def load_slots(self):
        try:
            with open(self.SLOTS_FILE) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def write_slots(self, slots):
        os.makedirs(os.path.dirname(self.SLOTS_FILE), exist_ok=True)
        with open(self.SLOTS_FILE, "w") as f:
            json.dump(slots, f, indent=2, ensure_ascii=False)

    def page_fans(self):
        page = Adw.PreferencesPage()
        g = self.group("Ventilátory",
                       "Každý režim výkonu má vlastní křivky. Kokpit je po přepnutí režimu znovu "
                       "nahraje a obnoví je i po restartu.")
        self.fan_profile_ids = hw.profiles()
        self.fan_profile = Adw.ComboRow(title="Režim", model=Gtk.StringList.new(
            [hw.PROFILE_NAMES.get(p, (p,))[0] for p in self.fan_profile_ids]))
        if hw.profile() in self.fan_profile_ids:
            self.fan_profile.set_selected(self.fan_profile_ids.index(hw.profile()))
        self.fan_profile.connect("notify::selected", lambda *_: self.load_profile_curves())
        g.add(self.fan_profile)

        self.fan_ids = [f for f in ("cpu", "gpu", "mid") if hw.fan_curve_live(f)[0]]
        self.fan_choice = Adw.ComboRow(title="Ventilátor", model=Gtk.StringList.new(
            [hw.FAN_NAMES[f] for f in self.fan_ids]))
        self.fan_choice.connect("notify::selected", lambda *_: self.show_fan())
        g.add(self.fan_choice)

        self.fan_enabled = Adw.SwitchRow(title="Vlastní křivka",
                                         subtitle="Vypnuto: otáčky řídí firmware podle továrního nastavení")
        self.fan_enabled.connect("notify::active", self.on_fan_switch)
        g.add(self.fan_enabled)
        page.add(g)

        g = self.group("Křivka", "Táhni body myší. Čárkovaná čára je aktuální teplota procesoru.")
        self.preset_row = Adw.ComboRow(title="Předvolba nebo slot")
        self.preset_row.connect("notify::selected", self.on_preset)
        g.add(self.preset_row)
        box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"], margin_top=12)
        self.curve = FanCurve(on_change=self.on_curve_edit)
        box.append(Gtk.ListBoxRow(child=self.curve, activatable=False))
        g.add(box)

        bar = Gtk.Box(spacing=8, margin_top=12)
        save_slot = Gtk.Button(label="Uložit jako slot…",
                               tooltip_text="Uloží křivky všech ventilátorů pod vlastním názvem")
        save_slot.connect("clicked", self.on_save_slot)
        self.del_slot = Gtk.Button(label="Smazat slot", visible=False, css_classes=["destructive-action"])
        self.del_slot.connect("clicked", self.on_delete_slot)
        self.apply_btn = Gtk.Button(label="Použít", css_classes=["suggested-action"], sensitive=False,
                                    hexpand=True, halign=Gtk.Align.END)
        self.apply_btn.connect("clicked", lambda *_: self.save_dirty())
        for w in (save_slot, self.del_slot, self.apply_btn):
            bar.append(w)
        g.add(bar)
        page.add(g)
        self.fill_presets()
        self.load_profile_curves()
        return page

    def fill_presets(self):
        self.slots = self.load_slots()
        self.preset_items = [("custom", None)] + [("preset", n) for n in PRESETS] + \
                            [("slot", n) for n in sorted(self.slots)]
        labels = ["Vlastní"] + list(PRESETS) + [f"Slot: {n}" for n in sorted(self.slots)]
        self.updating = True
        self.preset_row.set_model(Gtk.StringList.new(labels))
        self.preset_row.set_selected(0)
        self.updating = False
        self.del_slot.set_visible(False)

    def sel_profile(self):
        return self.fan_profile_ids[self.fan_profile.get_selected()]

    def sel_fan(self):
        return self.fan_ids[self.fan_choice.get_selected()]

    def load_profile_curves(self):
        """Načte křivky všech ventilátorů zvoleného režimu do editoru."""
        saved = hw.saved_state().get("fan_curves", {}).get(self.sel_profile(), {})
        self.edit = {f: [list(p) for p in (saved[f]["points"] if f in saved else PRESETS["Vyvážená"])]
                     for f in self.fan_ids}
        self.enabled = {f: bool(f in saved and saved[f]["enabled"]) for f in self.fan_ids}
        self.dirty = set()
        self.apply_btn.set_sensitive(False)
        self.show_fan()

    def show_fan(self):
        fan = self.sel_fan()
        self.curve.points = self.edit[fan]
        self.updating = True
        self.fan_enabled.set_active(self.enabled[fan])
        self.updating = False
        self.curve.set_sensitive(self.enabled[fan])
        self.curve.queue_draw()

    def mark_dirty(self, fans):
        for f in fans:
            self.dirty.add(f)
            self.enabled[f] = True
        self.updating = True
        self.fan_enabled.set_active(True)
        self.updating = False
        self.curve.set_sensitive(True)
        self.apply_btn.set_sensitive(True)

    def on_fan_switch(self, row, _p):
        if self.updating:
            return
        fan, on = self.sel_fan(), row.get_active()
        self.enabled[fan] = on
        self.curve.set_sensitive(on)
        self.curve.queue_draw()
        if on:
            self.dirty.add(fan)
            self.save_dirty()
        else:
            self.dirty.discard(fan)
            self.apply_btn.set_sensitive(bool(self.dirty))
            self.helper("fan-reset", self.sel_profile(), fan, ok_msg="Ventilátor řídí firmware")

    def on_preset(self, row, _p):
        if self.updating:
            return
        kind, name = self.preset_items[row.get_selected()]
        self.del_slot.set_visible(kind == "slot")
        if kind == "preset":
            self.edit[self.sel_fan()][:] = [list(p) for p in PRESETS[name]]
            self.mark_dirty([self.sel_fan()])
        elif kind == "slot":
            fans = [f for f in self.fan_ids if f in self.slots[name]]
            for f in fans:
                self.edit[f][:] = [list(p) for p in self.slots[name][f]]
            self.mark_dirty(fans)
            self.toast(f"Slot „{name}“ načten pro všechny ventilátory – potvrď tlačítkem Použít")
        self.curve.queue_draw()

    def on_curve_edit(self):
        self.mark_dirty([self.sel_fan()])
        if self.preset_row.get_selected():
            self.updating = True
            self.preset_row.set_selected(0)
            self.updating = False
            self.del_slot.set_visible(False)

    def save_dirty(self):
        prof = self.sel_profile()
        todo = [f for f in self.fan_ids if f in self.dirty]
        self.dirty = set()
        self.apply_btn.set_sensitive(False)

        def run(i=0, ok=True):
            if not ok or i == len(todo):
                if ok and todo:
                    self.toast("Křivky použity" if prof == hw.profile() else "Křivky uloženy pro tento režim")
                return
            f = todo[i]
            self.helper("fan-curve", prof, f, json.dumps({"enabled": True, "points": self.edit[f]}),
                        done=lambda ok: run(i + 1, ok))
        run()

    def on_save_slot(self, *_):
        d = Adw.AlertDialog(heading="Uložit slot",
                            body="Slot obsahuje křivky všech ventilátorů tak, jak jsou teď v editoru. "
                                 "Načteš ho v nabídce Předvolba nebo slot.")
        entry = Gtk.Entry(placeholder_text="Název, třeba Hraní nebo Noc", activates_default=True)
        d.set_extra_child(entry)
        d.add_response("cancel", "Zrušit")
        d.add_response("save", "Uložit")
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
            self.fill_presets()
            self.toast(f"Slot „{name}“ uložen")
        d.connect("response", on_resp)
        d.present(self)

    def on_delete_slot(self, *_):
        kind, name = self.preset_items[self.preset_row.get_selected()]
        if kind != "slot":
            return
        slots = self.load_slots()
        slots.pop(name, None)
        self.write_slots(slots)
        self.fill_presets()
        self.toast(f"Slot „{name}“ smazán")

    # ---------- Grafika ----------

    def page_gpu(self):
        page = Adw.PreferencesPage()
        g = self.group("Režim grafiky")
        self.gpu_chk = {}
        first = None
        modes = [
            ("eco", "Eco", "Dedikovaná grafika je úplně vypnutá. Nejdelší výdrž na baterii."),
            ("hybrid", "Hybridní", "Obraz kreslí integrovaná grafika, dedikovaná se zapne jen na hry."),
        ]
        if hw.wmi("gpu_mux_mode") is not None:
            modes.append(("ultimate", "Jen dedikovaná (MUX)",
                          "Displej je připojený přímo k NVIDII. Nejvíc FPS, vyšší spotřeba. "
                          "Vyžaduje restart a ovladač NVIDIA."))
        for key, title, sub in modes:
            row, chk = radio_row(title, sub, first)
            first = first or chk
            chk.connect("toggled", self.on_gpu_mode, key)
            self.gpu_chk[key] = chk
            g.add(row)
        page.add(g)

        g = self.group("Stav")
        self.dgpu_row = Adw.ActionRow(title="Dedikovaná grafika NVIDIA")
        self.dgpu_lbl = value_label()
        self.dgpu_row.add_suffix(self.dgpu_lbl)
        g.add(self.dgpu_row)
        self.hint_row = Adw.ActionRow(title="Grafika zbytečně bere energii", visible=False)
        self.hint_row.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"]))
        hint_btn = Gtk.Button(label="Zapnout Eco", valign=Gtk.Align.CENTER)
        hint_btn.connect("clicked", lambda *_: self.gpu_chk["eco"].set_active(True))
        self.hint_row.add_suffix(hint_btn)
        g.add(self.hint_row)
        if hw.wmi("egpu_connected") == 1:
            self.egpu = Adw.SwitchRow(title="Externí grafika XG Mobile")
            self.egpu.connect("notify::active", lambda r, _: self.updating or self.helper(
                "set", "egpu_enable", str(int(r.get_active()))))
            g.add(self.egpu)
        page.add(g)
        if hw.nvidia_pci() or hw.wmi("dgpu_disable") == 1:
            if hw.driver_manager_supported():
                page.add(self.group_drivers())
            else:
                g = self.group("Ovladač NVIDIA")
                g.add(Adw.ActionRow(title="Správa ovladačů zatím funguje jen na Debianu 13",
                                    subtitle="Na jiných distribucích nainstaluj ovladač jejich vlastním nástrojem."))
                page.add(g)
        return page

    # ---------- ovladače NVIDIA ----------

    def group_drivers(self):
        g = self.group("Ovladač NVIDIA",
                       "Instaluje se jen z oficiálních zdrojů: z repozitáře NVIDIE nebo Debianu.")
        self.drv_status = Adw.ActionRow(title="Teď")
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
            chk.connect("toggled", lambda *_: self.update_driver_buttons())
            self.drv_chk[key] = chk
            g.add(row)

        info = Adw.ActionRow(title="nvdriver (QuixiAI)",
                             subtitle="Komunitní ovladač, který odstraňuje softwarové zámky NVIDIE (limit relací "
                                      "NVENC, P2P, vGPU). Verze 0.1 je dva týdny stará a na skutečném hardwaru "
                                      "byla otestovaná jen na Tesla V100, proto ji Kokpit neinstaluje sám.")
        info.add_suffix(Gtk.LinkButton(uri="https://github.com/QuixiAI/nvdriver", label="Projekt",
                                       valign=Gtk.Align.CENTER))
        g.add(info)

        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=12)
        self.drv_remove = Gtk.Button(label="Odebrat ovladač")
        self.drv_remove.connect("clicked", lambda *_: self.confirm_driver(None))
        self.drv_install = Gtk.Button(label="Nainstalovat", css_classes=["suggested-action"])
        self.drv_install.connect("clicked", lambda *_: self.confirm_driver(self.selected_driver()))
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
        self.drv_install.set_label("Přepnout" if st["installed"] else "Nainstalovat")
        self.drv_remove.set_visible(bool(st["installed"]))

    def refresh_driver(self):
        st = self.drv_state = hw.driver_status()
        if st["loaded"]:
            text = st["loaded"]
        elif st["installed"]:
            text = f"{st['installed']} (po restartu)"
        else:
            text = "Žádný ovladač"
        self.drv_lbl.set_label(text)
        if st["choice"] in self.drv_chk:
            self.drv_chk[st["choice"]].set_active(True)
        self.update_driver_buttons()

    def confirm_driver(self, choice):
        texts = {
            "nvidia-595": "Přidá oficiální repozitář NVIDIE, stáhne zhruba 500 MB a zkompiluje modul jádra. "
                          "Aktualizace zůstanou ve větvi 595.",
            "nvidia-latest": "Přidá oficiální repozitář NVIDIE, stáhne zhruba 500 MB a zkompiluje modul jádra. "
                             "Aktualizace půjdou vždy na nejnovější verzi.",
            "nvk": "Odblokuje open-source ovladač nouveau. Případný ovladač NVIDIA odebere.",
            "debian-550": "Zapne v systému repozitáře contrib a non-free a nainstaluje ovladač 550 z Debianu. "
                          "Tahle větev už nedostává bezpečnostní opravy.",
            None: "Odebere ovladač NVIDIA i repozitář, který Kokpit přidal. Grafika pak zůstane bez ovladače.",
        }
        title = "Odebrat ovladač?" if choice is None else \
            f"Nainstalovat {dict((k, t) for k, t, *_ in hw.DRIVERS)[choice]}?"
        d = Adw.AlertDialog(heading=title, body=texts[choice] + "\n\nZměna se projeví po restartu.")
        d.add_response("cancel", "Zrušit")
        d.add_response("ok", "Odebrat" if choice is None else "Nainstalovat")
        d.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE if choice is None
                                  else Adw.ResponseAppearance.SUGGESTED)
        d.connect("response", lambda d, r: r == "ok" and self.run_driver(choice))
        d.present(self)

    def run_driver(self, choice):
        """Dlouhá operace – ukaž průběh a výpis apt, ať je vidět, co se děje."""
        dlg = Adw.Dialog(title="Ovladač NVIDIA", content_width=560, content_height=460, can_close=False)
        tv = Adw.ToolbarView()
        tv.add_top_bar(Adw.HeaderBar(show_end_title_buttons=False))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12, margin_bottom=18,
                      margin_start=18, margin_end=18)
        stage = Gtk.Label(label="Spouštím…", xalign=0, wrap=True, css_classes=["heading"])
        bar = Gtk.ProgressBar(pulse_step=0.08)
        log = Gtk.TextView(editable=False, monospace=True, cursor_visible=False, wrap_mode=Gtk.WrapMode.CHAR,
                           top_margin=6, bottom_margin=6, left_margin=6, right_margin=6)
        sw = Gtk.ScrolledWindow(child=log, vexpand=True, css_classes=["card"])
        exp = Gtk.Expander(label="Podrobný výpis", child=sw, vexpand=True)
        close = Gtk.Button(label="Zavřít", sensitive=False, halign=Gtk.Align.END)
        reboot = Gtk.Button(label="Restartovat", visible=False, css_classes=["suggested-action"])
        actions = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        actions.append(close)
        actions.append(reboot)
        for w in (stage, bar, exp, actions):
            box.append(w)
        tv.set_content(box)
        dlg.set_child(tv)
        close.connect("clicked", lambda *_: dlg.force_close())
        reboot.connect("clicked", lambda *_: (dlg.force_close(), self.ask_reboot()))
        dlg.present(self)

        pulse = GLib.timeout_add(120, lambda: bar.pulse() or True)
        args = ("driver", choice) if choice else ("driver-remove",)
        try:
            proc = Gio.Subprocess.new(hw.helper_argv(*args),
                                      Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        except GLib.Error as e:
            stage.set_label(f"Nepodařilo se spustit: {e.message}")
            close.set_sensitive(True)
            return
        stream = Gio.DataInputStream.new(proc.get_stdout_pipe())
        buf = log.get_buffer()

        def on_line(s, res):
            line, _ = s.read_line_finish_utf8(res)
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
                stage.set_label("Nepovedlo se. Podrobnosti jsou ve výpisu.")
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
                self.toast("Eco půjde zapnout po restartu v hybridním režimu")
                steps = [("gpu_mux", "1")]
            else:
                steps = [("dgpu_disable", "1")]

        def run(i=0, ok=True):
            if not ok:
                self.refresh_gpu()
            elif i < len(steps):
                self.helper("set", *steps[i], done=lambda ok: run(i + 1, ok))
            else:
                self.toast("Režim grafiky změněn")

        if any(s[0] == "gpu_mux" for s in steps):
            d = Adw.AlertDialog(heading="Přepnout režim grafiky?",
                                body="Změna MUX se projeví až po restartu počítače.")
            d.add_response("cancel", "Zrušit")
            d.add_response("ok", "Přepnout")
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

    def ask_reboot(self, *_):
        d = Adw.AlertDialog(heading="Restartovat počítač?", body="Neuložená práce bude ztracena.")
        d.add_response("cancel", "Zrušit")
        d.add_response("reboot", "Restartovat")
        d.set_response_appearance("reboot", Adw.ResponseAppearance.DESTRUCTIVE)
        d.connect("response", lambda d, r: r == "reboot" and Gio.Subprocess.new(
            ["systemctl", "reboot"], Gio.SubprocessFlags.NONE))
        d.present(self)

    # ---------- Zařízení ----------

    def page_system(self):
        page = Adw.PreferencesPage()
        self.kbd_row = None
        k = hw.kbd()
        if k:
            g = self.group("Klávesnice")
            levels = KBD_LEVELS if k["max"] == 3 else [str(i) for i in range(k["max"] + 1)]
            self.kbd_row = Adw.ComboRow(title="Podsvícení", model=Gtk.StringList.new(levels))
            self.kbd_row.connect("notify::selected", lambda r, _: self.updating or self.helper(
                "set", "kbd_brightness", str(r.get_selected())))
            g.add(self.kbd_row)
            page.add(g)

        self.switches = {}
        g = self.group("Displej a zvuk")
        for key, title, sub in [
            ("panel_od", "Overdrive displeje", "Rychlejší odezva pixelů, ostřejší pohyb ve hrách"),
            ("boot_sound", "Zvuk při zapnutí", "Zvuk ROG při startu počítače"),
        ]:
            if hw.wmi(key) is not None:
                r = Adw.SwitchRow(title=title, subtitle=sub)
                r.connect("notify::active", lambda r, _, key=key: self.updating or self.helper(
                    "set", key, str(int(r.get_active()))))
                self.switches[key] = r
                g.add(r)
        if self.switches:
            page.add(g)

        self.spins = {}
        if hw.wmi("nv_dynamic_boost") is not None:
            g = self.group("NVIDIA", "Projeví se jen s nainstalovaným ovladačem NVIDIA.")
            for key, title, sub, lo, hi in [
                ("nv_dynamic_boost", "Dynamic Boost (W)", "Kolik wattů navíc si grafika smí vzít od procesoru", 5, 25),
                ("nv_temp_target", "Cílová teplota (°C)", "Nad touto teplotou grafika zpomalí", 75, 87),
            ]:
                r = Adw.SpinRow.new_with_range(lo, hi, 1)
                r.set_title(title)
                r.set_subtitle(sub)
                r.connect("notify::value", lambda r, _, key=key: self.updating or self.debounce(
                    key, 700, lambda: self.helper("set", key, str(int(r.get_value())))))
                self.spins[key] = r
                g.add(r)
            page.add(g)

        if keys.available():
            self.keys_group = self.group(
                "Klávesové zkratky",
                "Přiřaď akce klávesám ASUS, třeba klávese ROG, nebo libovolné kombinaci. "
                "Fn+F5 přepíná režimy přímo ve firmwaru, ta se přiřadit nedá.")
            add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Přidat zkratku",
                             css_classes=["flat"], valign=Gtk.Align.CENTER)
            add.connect("clicked", lambda *_: self.shortcut_dialog())
            self.keys_group.set_header_suffix(add)
            self.key_rows = []
            page.add(self.keys_group)
            self.refresh_keys()

        g = self.group("Systém")
        for title, val in [("Model", hw.model()), ("Jádro", os.uname().release),
                           ("Uložené nastavení", "/etc/kokpit/state.json")]:
            r = Adw.ActionRow(title=title, subtitle=val, subtitle_selectable=True,
                              css_classes=["property"])
            g.add(r)
        page.add(g)
        return page

    # ---------- klávesové zkratky ----------

    def refresh_keys(self):
        for r in self.key_rows:
            self.keys_group.remove(r)
        self.key_rows = []
        bindings = keys.list_bindings()
        if not bindings:
            r = Adw.ActionRow(title="Zatím žádné zkratky", subtitle="Přidej je tlačítkem +")
            self.key_rows.append(r)
            self.keys_group.add(r)
        for b in bindings:
            r = Adw.ActionRow(title=keys.ACTION_NAMES.get(b["command"], b["command"]))
            r.add_suffix(Gtk.ShortcutLabel(accelerator=b["binding"], valign=Gtk.Align.CENTER,
                                           disabled_text="Bez klávesy"))
            rm = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text="Odebrat",
                            css_classes=["flat"], valign=Gtk.Align.CENTER)
            rm.connect("clicked", lambda _b, p=b["path"]: (keys.remove(p), self.refresh_keys()))
            r.add_suffix(rm)
            self.key_rows.append(r)
            self.keys_group.add(r)

    def shortcut_dialog(self):
        dlg = Adw.Dialog(title="Nová zkratka", content_width=460)
        tv = Adw.ToolbarView()
        header = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        cancel = Gtk.Button(label="Zrušit")
        cancel.connect("clicked", lambda *_: dlg.close())
        save = Gtk.Button(label="Přidat", css_classes=["suggested-action"], sensitive=False)
        header.pack_start(cancel)
        header.pack_end(save)
        tv.add_top_bar(header)

        page = Adw.PreferencesPage()
        g = Adw.PreferencesGroup()
        key_row = Adw.ActionRow(title="Klávesa", subtitle="Stiskni klávesu nebo kombinaci…")
        label = Gtk.ShortcutLabel(disabled_text="Čekám na stisk", valign=Gtk.Align.CENTER)
        key_row.add_suffix(label)
        again = Gtk.Button(label="Znovu", valign=Gtk.Align.CENTER, visible=False)
        key_row.add_suffix(again)
        g.add(key_row)
        action = Adw.ComboRow(title="Akce", model=Gtk.StringList.new(
            [n for _, n in keys.ACTIONS] + ["Vlastní příkaz…"]))
        g.add(action)
        custom = Adw.EntryRow(title="Příkaz", visible=False)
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
                return True  # samotný modifikátor – čekáme dál
            state["accel"] = Gtk.accelerator_name(keyval, mods)
            state["capturing"] = False
            label.set_accelerator(state["accel"])
            key_row.set_subtitle(None)
            again.set_visible(True)
            valid()
            return True

        def recapture(*_):
            state.update(accel=None, capturing=True)
            label.set_accelerator("")
            key_row.set_subtitle("Stiskni klávesu nebo kombinaci…")
            again.set_visible(False)
            valid()

        ctrl = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        ctrl.connect("key-pressed", on_key)
        dlg.add_controller(ctrl)
        again.connect("clicked", recapture)
        action.connect("notify::selected", lambda *_: (custom.set_visible(
            action.get_selected() == len(keys.ACTIONS)), valid()))
        custom.connect("changed", lambda *_: valid())

        def on_save(*_):
            i = action.get_selected()
            cmd = keys.ACTIONS[i][0] if i < len(keys.ACTIONS) else custom.get_text().strip()
            keys.add(state["accel"], cmd)
            self.refresh_keys()
            self.toast("Zkratka přidána")
            dlg.close()
        save.connect("clicked", on_save)
        dlg.present(self)

    # ---------- obnovování ----------

    def refresh(self):
        s = hw.sensors()
        for key, lbl in self.sensor_lbl.items():
            if key.startswith("fan_"):
                lbl.set_label(f"{s['fans'].get(key[4:], 0)} ot/min")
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
            self.curve.temp = s["temps"].get("cpu")
            self.curve.queue_draw()
        self.refresh_gpu()
        self.reapply_curves(prof)
        return True

    def reapply_curves(self, prof):
        """Profil přepnutý jinudy (Fn+F5, GNOME) – firmware zahodí vlastní křivky, nahrajeme je znovu."""
        if prof == self.reapplied_for:
            return
        self.reapplied_for = prof
        curves = hw.saved_state().get("fan_curves", {}).get(prof, {})
        if any(c.get("enabled") and not hw.fan_curve_live(f)[1] for f, c in curves.items()):
            self.helper("set", "profile", prof, "--no-save", ok_msg="Vlastní křivky ventilátorů znovu nahrány")


class App(Adw.Application):
    def __init__(self):
        flags = Gio.ApplicationFlags.NON_UNIQUE if os.environ.get("KOKPIT_PAGE") else Gio.ApplicationFlags.DEFAULT_FLAGS
        super().__init__(application_id=APP_ID, flags=flags)
        about = Gio.SimpleAction(name="about")
        about.connect("activate", self.on_about)
        self.add_action(about)

    def do_activate(self):
        (self.get_active_window() or Window(self)).present()

    def on_about(self, *_):
        Adw.AboutDialog(
            application_name="Kokpit", version=VERSION, application_icon="computer-symbolic",
            developer_name="Přispěvatelé projektu Kokpit", license_type=Gtk.License.GPL_3_0,
            comments="Ovládání herních notebooků ASUS na Linuxu. Bez služeb na pozadí, "
                     "bez reklam a bez telemetrie.",
        ).present(self.get_active_window())


if __name__ == "__main__":
    sys.exit(App().run(sys.argv))
