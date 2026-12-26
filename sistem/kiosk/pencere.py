#!/usr/bin/python3
"""Fare ve klavyeyle kullanılan tarayıcı penceresi: pencere.py [--pencere] FİLTRE [ADRES]

--pencere: masaüstünde kenarlıklı, boyutu değişen sıradan pencere. Yoksa ekranı kaplar (panel kipi).
Panelden bir aracın sayfası açılınca üstte "Panele dön" düğmesi görünür.
"""

import sys

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("WebKit", "6.0")
from gi.repository import Gdk, Gio, GLib, Gtk, WebKit  # noqa: E402

ARGS = [a for a in sys.argv[1:] if a != "--pencere"]
WINDOWED = "--pencere" in sys.argv[1:]
PANEL = "http://127.0.0.1:8080/"
ADDRESS = ARGS[1] if len(ARGS) > 1 else PANEL


def zoom(display):
    """Dikey dokunmatik ekranda (720x1280) 2 kat. Bilgisayarda ekran yüksekliğine göre, 1 ile 3 kat arasında."""
    size = display.get_monitors()[0].get_geometry()
    if size.width < size.height:
        return size.width / 360
    return max(1, min(3, size.height / 800))


def start(app):
    css = Gtk.CssProvider()
    css.load_from_data(b"window { background: #151917; } .geri { font-size: 1.3em; padding: 0.4em 1em; }")
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    WebKit.WebContext.get_default().set_cache_model(WebKit.CacheModel.DOCUMENT_VIEWER)
    view = WebKit.WebView(
        network_session=WebKit.NetworkSession.new_ephemeral(),  # profil bellekte
        settings=WebKit.Settings(enable_page_cache=False),
        zoom_level=zoom(Gdk.Display.get_default()),
    )
    view.connect("context-menu", lambda *_: True)  # uzun basınca menü açılmaz
    view.connect("web-process-terminated", lambda *_: view.reload())
    view.set_vexpand(True)
    back = Gtk.Button(label="‹ Panele dön", visible=False, css_classes=["geri"], halign=Gtk.Align.START)
    back.connect("clicked", lambda *_: view.load_uri(PANEL))
    # Panelin kendisinde ve kurulum ekranında gizli; araçların sayfalarında görünür.
    view.connect("notify::uri", lambda *_: back.set_visible(not (view.get_uri() or PANEL).startswith((PANEL, "http://127.0.0.1:8070/", "http://127.0.0.1:8081/"))))
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    box.append(back)
    box.append(view)
    window = Gtk.ApplicationWindow(application=app, child=box, title="A.C.İ.L.")
    if WINDOWED:
        window.set_default_size(1100, 800)
    else:
        window.set_decorated(False)
        window.maximize()  # tam ekran pencere, ekran klavyesini örter
    window.present()

    # Cog ile aynı kural dosyası: yalnız panel ve kütüphane açılır. Kural yüklenemezse pencere açılmaz.
    store = WebKit.UserContentFilterStore.new(GLib.get_user_runtime_dir() + "/filtre")
    rules = Gio.File.new_for_path(ARGS[0])

    def ready(_, result):
        try:
            view.get_user_content_manager().add_filter(store.save_from_file_finish(result))
        except GLib.Error as error:
            print(error.message, file=sys.stderr)
            app.quit()
            return
        view.load_uri(ADDRESS)

    store.save_from_file("acil", rules, None, ready)


# Masaüstünde her araç kendi penceresinde açılır: tek örnek kuralı yalnız panel kipinde.
app = Gtk.Application(application_id=None if WINDOWED else "tr.acil.Pencere")
app.connect("activate", start)
app.run([])
