import asyncio
import contextlib
import errno
import json
import logging
import shutil
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import BackgroundTasks, Cookie, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import ag, araclar, backup, olcum
from . import icerik as icerik_module
from .sensor import MockAccelerometer, MockWeather
from .ai import Library, Model, answer
from .battery import LaptopMonitor, MockBattery, PowerMonitor
from .config import Config
from .critical import topic
from .guide import Guide
from . import guncelleme
from .guncelleme import UpdateError, Updates
from .kayit import DURUMLAR, Giris, KisiIn, Kayit, Locked, Paylasim, to_csv
from .karo import Tiles
from .konum import position
from .licenses import listing
from .notes import NoteIn, Notes
from .pano import MesajIn, Pano, TelefonMesaj, TooFast
from . import sohbet as sohbet_module
from .sohbet import Katil, NoSuchPerson, Sohbet, TelefonKatil
from .ses import MAX_CHARS, Speech, SpeechError
from .places import Places
from .points import KINDS, PointIn, Points
from .system import MockSystem, PiSystem, run_command
from .ups import UpsHat
from .usb import FolderDisk, UsbDisk, UsbError
from . import yonetici as yonetici_module
from .yonetici import Yonetici

POLL_SECONDS = 2
KAYIT_COOKIE = "kayit"
KAYIT_HEADER = "x-kayit-anahtar"
SOHBET_COOKIE = "sohbet"
SOHBET_HEADER = "x-sohbet-anahtar"
WAIT_SECONDS = 25  # bekleyen sohbet isteği en çok bu kadar tutulur
YONETICI_COOKIE = "yonetici"
YONETICI_HEADER = "x-yonetici-anahtar"
# Yöneticinin telefonundan gelen istekte cihaz paneline geçirilen başlıklar ve geri dönenler.
PASS_IN = ("content-type", "accept", "range")
PASS_OUT = ("content-type", "content-disposition", "cache-control", "content-encoding", "content-range", "accept-ranges")
log = logging.getLogger("acil")


def install_settings(config: Config) -> dict:
    """Kurulumda seçilen ayarlar (araclar/kurulum.py yazar). Yoksa hiçbir il öncelikli değildir."""
    try:
        return json.loads((config.content_dir / "kurulum.json").read_text("utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        # Kimin kullanacağı bilinmiyorsa dağıtılmış sayılır: onaysız rehber gösterilmez.
        log.error("kurulum.json okunamadı, il önceliği kapalı: %s", error)
        return {"dagitim": True}


def wifi(config: Config) -> dict | None:
    """Telefon ağının adı ve parolası (sistem/kur.sh üretir). Misafir paneli bunu hiç okumaz."""
    try:
        return json.loads((config.data_dir / "wifi.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    dil: Literal["tr", "en"] = "tr"


class Brightness(BaseModel):
    percent: int = Field(ge=0, le=100)


class Dil(BaseModel):
    dil: Literal["tr", "en"] = "tr"


class Acik(BaseModel):
    acik: bool


class Okunacak(BaseModel):
    metin: str = Field(min_length=1, max_length=MAX_CHARS)
    dil: Literal["tr", "en"] = "tr"


class Toggle(BaseModel):
    enabled: bool


class YoneticiGiris(BaseModel):
    parola: str = Field(min_length=1, max_length=100)
    istemci: str = Field(default="", max_length=64)


class YoneticiParola(BaseModel):
    parola: str = Field(min_length=yonetici_module.MIN_LENGTH, max_length=100)


class BackupFile(BaseModel):
    file: str = Field(max_length=100)


class IcerikAc(BaseModel):
    usb: bool = False


class IcerikGuncelle(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=100)


def tools(config: Config, guest: bool) -> list[dict]:
    """Kurulumda seçilen ve kendi sayfası olan araçlar. Telefonlara yalnız ağa açık olanlar gösterilir."""
    try:
        found = araclar.links(araclar.load(), install_settings(config))
    except (OSError, ValueError, KeyError) as error:
        log.error("Araç listesi okunamadı: %s", error)
        return []
    return [t for t in found if t["ag"] or not guest]


class DevBattery(BaseModel):
    percent: float | None = Field(default=None, ge=0, le=100)
    plugged: bool | None = None


def model_file(config: Config) -> Path | None:
    """Kurulumda seçilen model; seçilmemişse en büyüğü (denemede en güvenilir olan)."""
    files = sorted((config.content_dir / "modeller").glob("*.gguf"), key=lambda f: f.stat().st_size)
    chosen = install_settings(config).get("model")
    return next((f for f in files if f.name == chosen), files[-1] if files else None)


def load_guide(config: Config) -> dict[str, Guide]:
    """Dile göre rehber (rehber.md, rehber.en.md). Onaysız rehber dağıtılan kurulumda gösterilmez."""
    guides = {"tr": Guide(config.guide_file)}
    english = config.guide_file.with_suffix(".en.md")
    guides["en"] = Guide(english) if english.exists() else guides["tr"]
    for guide in guides.values():
        if install_settings(config).get("dagitim") and not guide.approved:
            log.warning("Rehber onaysız: dağıtılan kurulumda gizlendi")
            guide.entries = []
    return guides


async def port_open(port: int) -> bool:
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), 0.5)
    except (OSError, asyncio.TimeoutError):
        return False
    writer.close()
    return True


def add_common(app: FastAPI, config: Config, guides: dict[str, Guide], guest: bool, kayit_state) -> None:
    library = Library(f"http://127.0.0.1:{config.kiwix_port}")
    """Hem cihaz panelinde hem misafir panelinde bulunan bölüm."""

    tiles = Tiles(config.content_dir / "harita")
    places = Places(config.content_dir / "harita", install_settings(config).get("il"))

    @app.get("/harita/{zoom}/{x}/{y}")
    def map_tile(zoom: int, x: int, y: int):
        if not (0 <= zoom <= 15 and 0 <= x < 1 << zoom and 0 <= y < 1 << zoom):
            raise HTTPException(404)
        data = tiles.tile(zoom, x, y)
        if data is None:  # tarayıcı daha kaba karoyu büyütüp gösterir
            raise HTTPException(404)
        return Response(data, media_type="application/x-protobuf", headers={"content-encoding": "gzip", "cache-control": "max-age=3600"})

    @app.get("/api/places")
    def search_places(q: str = Query(max_length=100)):
        return places.search(q)

    @app.get("/api/assembly")
    def assembly_points():
        # On binlerce kayıt: FastAPI'nin alan alan dönüştürmesi atlanır.
        body = json.dumps(places.assembly(), ensure_ascii=False, separators=(",", ":"))
        return Response(body, media_type="application/json")

    @app.get("/api/guide")
    def read_guide(dil: Literal["tr", "en"] = "tr"):
        return {**guides[dil].public(), "dil": "tr" if guides[dil] is guides["tr"] else "en"}

    @app.get("/api/licenses")
    def licenses():
        return listing(config.content_dir, Speech(config.piper_dir).languages())

    @app.get("/api/kutuphane/ara")
    async def library_search(q: str = Query(min_length=1, max_length=200)):
        try:
            return await library.search(q)
        except (httpx.HTTPError, ET.ParseError) as error:
            log.error("Kütüphane araması yapılamadı: %s", error)
            raise HTTPException(502, "Kütüphaneye ulaşılamıyor.") from error

    @app.get("/api/services")
    async def services(request: Request):
        found = tools(config, guest)
        return {
            "guest": guest,
            "dil": install_settings(config).get("dil", "tr"),
            "guide": bool(guides["tr"].entries),
            "kiwix": {"port": config.kiwix_port, "running": await port_open(config.kiwix_port), "diller": await library.languages()},
            "gps": not guest and "gps" in install_settings(config).get("moduller", []),
            "araclar": [{**t, "calisiyor": up} for t, up in zip(found, await asyncio.gather(*(port_open(t["port"]) for t in found)))],
            "kayit": await kayit_state(request),
            "sesli": [] if guest else Speech(config.piper_dir).languages(),
            "pano": "pano" in install_settings(config).get("moduller", []),
            "sohbet": "sohbet" in install_settings(config).get("moduller", []),
            "hava": not guest and "hava" in install_settings(config).get("moduller", []),
            "sarsinti": not guest and "sarsinti" in install_settings(config).get("moduller", []),
            "map": {**tiles.info(), "region": places.region(), "places": places.available},
        }


def foreign(request: Request) -> bool:
    """Kiwix içeriği başka portta çalışır; oradaki betikler panele komut gönderemesin.
    Port farklı olsa da tarayıcı aynı site sayar ve çerezleri gönderir: kaynak ayrıca denetlenir."""
    origin = request.headers.get("origin")
    return request.method not in ("GET", "HEAD") and bool(origin) and urlsplit(origin).netloc != request.headers.get("host")


def same_origin_only(app: FastAPI) -> None:
    @app.middleware("http")
    async def check(request: Request, call_next):
        if foreign(request):
            return JSONResponse({"detail": "Kaynak reddedildi"}, status_code=403)
        return await call_next(request)


def kayit_on(config: Config) -> bool:
    return "kayit" in install_settings(config).get("moduller", [])


class FreshFiles(StaticFiles):
    """Ekran (WebKit) panel dosyalarını önbellekten göstermesin: her açılışta sorar, değişmediyse 304 alır.
    Yoksa güncellemeden sonra eski CSS ve betik görünür."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["cache-control"] = "no-cache"
        return response


def mount_web(app: FastAPI, config: Config) -> None:
    app.mount("/", FreshFiles(directory=config.web_dir, html=True))


def create_guest_app(config: Config | None = None, panel_transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    """Wi-Fi ile bağlanan telefonlar için: not, pil ve sistem uçları burada hiç tanımlı değil.

    Kayıt formu paylaşılıyorsa istekler cihaz paneline iletilir; bu servis veri klasörünü göremez,
    paylaşım ve parola kuralını cihaz paneli uygular.
    """
    config = config or Config()
    panel = httpx.AsyncClient(base_url=f"http://127.0.0.1:{config.panel_port}", transport=panel_transport, timeout=10)

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        yield
        await panel.aclose()

    app = FastAPI(title="A.C.İ.L. misafir", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    same_origin_only(app)

    async def forward(method: str, path: str, token: str | None, body: dict | None = None, prefix: str = "/api/kayit-ag",
                      header: str = KAYIT_HEADER, params: dict | None = None, timeout: float = 10) -> httpx.Response:
        try:
            return await panel.request(method, prefix + path, json=body, params=params, headers={header: token or ""}, timeout=timeout)
        except httpx.HTTPError as error:
            log.error("Telefon isteği cihaz paneline iletilemedi: %s", error)
            raise HTTPException(502, "Cihaz paneline ulaşılamıyor") from error

    def reply(res: httpx.Response) -> Response:
        return Response(res.content, status_code=res.status_code, media_type=res.headers.get("content-type"))

    async def kayit_state(request: Request) -> dict | None:
        """Paylaşım kapalıysa ya da araç kurulu değilse telefonlar bölümü hiç görmez."""
        try:
            res = await forward("GET", "/durum", request.cookies.get(KAYIT_COOKIE))
        except HTTPException:
            return None
        return res.json() if res.status_code == 200 else None

    add_common(app, config, load_guide(config), guest=True, kayit_state=kayit_state)

    # --- Telefondan yönetim: yönetici anahtarı geçerliyse istek olduğu gibi cihaz paneline gider ---
    OWN = ("/api/yonetici/giris", "/api/yonetici/cikis", "/api/yonetici/durum")

    async def admin(token: str | None) -> bool:
        if not token:
            return False
        try:
            res = await panel.get("/api/yonetici-ag/denetle", headers={YONETICI_HEADER: token})
        except httpx.HTTPError:
            return False
        return res.status_code == 200

    @app.middleware("http")
    async def as_admin(request: Request, call_next):
        path = request.url.path
        if foreign(request):  # bu katman kaynak denetiminden önce çalışır
            return JSONResponse({"detail": "Kaynak reddedildi"}, status_code=403)
        if not path.startswith("/api/") or path in OWN or not await admin(request.cookies.get(YONETICI_COOKIE)):
            return await call_next(request)
        sent = panel.build_request(
            request.method, path, params=list(request.query_params.multi_items()), content=await request.body(),
            headers={k: v for k, v in request.headers.items() if k in PASS_IN},
            timeout=httpx.Timeout(10, read=WAIT_SECONDS + 300),  # yapay zekâ yanıtı ve bekleyen sohbet isteği uzun sürer
        )
        try:
            res = await panel.send(sent, stream=True)
        except httpx.HTTPError as error:
            log.error("Yönetici isteği cihaz paneline iletilemedi: %s", error)
            return JSONResponse({"detail": "Cihaz paneline ulaşılamıyor"}, status_code=502)
        headers = {k: v for k, v in res.headers.items() if k in PASS_OUT}
        if path == "/api/services" and res.status_code == 200:
            # Ekran telefonda: bağlantılar cihazın adresiyle açılır, yönetici çıkış yapabilir.
            data = json.loads(await res.aread())
            await res.aclose()
            return JSONResponse({**data, "uzak": True, "yonetici": True})
        return StreamingResponse(res.aiter_raw(), status_code=res.status_code, headers=headers, background=BackgroundTask(res.aclose))

    @app.get("/api/yonetici/durum")
    async def admin_state(request: Request):
        try:
            res = await panel.get("/api/yonetici-ag/durum")
        except httpx.HTTPError:
            return {"acik": False, "giris": False}
        return {"acik": res.status_code == 200 and res.json()["acik"], "giris": await admin(request.cookies.get(YONETICI_COOKIE))}

    @app.post("/api/yonetici/giris")
    async def admin_login(body: YoneticiGiris, request: Request):
        sent = {"parola": body.parola, "istemci": request.client.host if request.client else ""}
        res = await forward("POST", "/giris", None, sent, prefix="/api/yonetici-ag", header=YONETICI_HEADER)
        if res.status_code != 200:
            return reply(res)
        out = JSONResponse({"giris": True})
        out.set_cookie(YONETICI_COOKIE, res.json()["anahtar"], max_age=yonetici_module.SESSION_SECONDS, httponly=True, samesite="strict")
        return out

    @app.post("/api/yonetici/cikis")
    async def admin_logout(yonetici: str | None = Cookie(default=None)):
        if yonetici:
            await forward("POST", "/cikis", yonetici, prefix="/api/yonetici-ag", header=YONETICI_HEADER)
        out = JSONResponse({"giris": False})
        out.delete_cookie(YONETICI_COOKIE)
        return out

    @app.post("/api/kayit/giris")
    async def kayit_login(body: Giris, request: Request):
        res = await forward("POST", "/giris", None, {"parola": body.parola, "istemci": request.client.host if request.client else ""})
        if res.status_code != 200:
            return reply(res)
        out = JSONResponse({"giris": True})
        # Parola değişince anahtar geçersiz olur; süre yalnız unutulan telefonlar için.
        out.set_cookie(KAYIT_COOKIE, res.json()["anahtar"], max_age=30 * 86400, httponly=True, samesite="strict")
        return out

    @app.get("/api/kayit")
    async def kayit_list(kayit: str | None = Cookie(default=None)):
        return reply(await forward("GET", "", kayit))

    @app.post("/api/kayit", status_code=201)
    async def kayit_create(body: KisiIn, kayit: str | None = Cookie(default=None)):
        return reply(await forward("POST", "", kayit, body.model_dump()))

    @app.put("/api/kayit/{kisi_id}")
    async def kayit_update(kisi_id: int, body: KisiIn, kayit: str | None = Cookie(default=None)):
        return reply(await forward("PUT", f"/{kisi_id}", kayit, body.model_dump()))

    @app.get("/api/pano")
    async def pano_list():
        return reply(await forward("GET", "", None, prefix="/api/pano-ag"))

    def chat(method: str, path: str, token: str | None, body: dict | None = None, **rest):
        return forward(method, path, token, body, prefix="/api/sohbet-ag", header=SOHBET_HEADER, **rest)

    @app.post("/api/sohbet/katil")
    async def chat_join(body: Katil, request: Request, sohbet: str | None = Cookie(default=None)):
        sent = {**body.model_dump(), "istemci": request.client.host if request.client else ""}
        if sohbet:  # zaten katılmış: yalnız adı değişir, özel mesajları kaybolmaz
            res = await chat("POST", "/ad", sohbet, body.model_dump())
            if res.status_code != 401:
                return reply(res)
        res = await chat("POST", "/katil", None, sent)
        if res.status_code != 200:
            return reply(res)
        joined = res.json()
        out = JSONResponse({"id": joined["id"], "ad": joined["ad"], "cihaz": False})
        out.set_cookie(SOHBET_COOKIE, joined["anahtar"], max_age=365 * 86400, httponly=True, samesite="strict")
        return out

    @app.get("/api/sohbet/ben")
    async def chat_me(sohbet: str | None = Cookie(default=None)):
        return reply(await chat("GET", "/ben", sohbet))

    @app.get("/api/sohbet/yeni")
    async def chat_news(sonra: int = Query(0, ge=0), donem: str = Query("", max_length=40), bekle: bool = False,
                        sohbet: str | None = Cookie(default=None)):
        return reply(await chat("GET", "/yeni", sohbet, params={"sonra": sonra, "donem": donem, "bekle": bekle}, timeout=WAIT_SECONDS + 10))

    @app.post("/api/sohbet", status_code=201)
    async def chat_send(body: sohbet_module.MesajIn, request: Request, sohbet: str | None = Cookie(default=None)):
        sent = {**body.model_dump(), "istemci": request.client.host if request.client else ""}
        return reply(await chat("POST", "", sohbet, sent))

    @app.post("/api/pano", status_code=201)
    async def pano_write(body: MesajIn, request: Request):
        sent = {**body.model_dump(), "istemci": request.client.host if request.client else ""}
        return reply(await forward("POST", "", None, sent, prefix="/api/pano-ag"))

    mount_web(app, config)
    return app


def create_app(config: Config | None = None) -> FastAPI:
    config = config or Config()
    if config.device not in ("mock", "pi", "pc"):
        raise RuntimeError("ACIL_DEVICE yalnızca mock, pi ya da pc olabilir")

    real = config.device != "mock"
    battery = MockBattery()
    system = PiSystem() if real else MockSystem()
    stick = UsbDisk(run_command) if real else FolderDisk(config.data_dir / "sahte-usb")
    stick_busy = threading.Lock()
    downloads: set[asyncio.Task] = set()

    def shut_down():
        try:
            system.poweroff()
        except OSError as error:
            log.critical("Cihaz kapatılamadı: %s", error)
            monitor.reset()  # düşük pil sürüyorsa yeniden doğrulanır ve yeniden denenir

    if config.device == "pc":
        monitor = LaptopMonitor(shut_down)
    else:
        monitor = PowerMonitor(UpsHat() if real else battery, shut_down)
    notes = Notes(config.data_dir / "notes.db")
    points = Points(config.data_dir / "notes.db")
    kayit = Kayit(config.data_dir / "kayit.db")
    pano = Pano(config.data_dir / "pano.db")
    chat = Sohbet(config.data_dir / "sohbet.db")

    library = Library(f"http://127.0.0.1:{config.kiwix_port}")
    speech = Speech(config.piper_dir)
    admins = Yonetici(config.data_dir / "yonetici.json")
    root = config.system_root
    update_place, update_status = root / "var/lib/acil-guncelleme", root / "run/acil-guncelleme/durum.json"

    def start_update(action: str) -> None:
        if real:  # yetki: sistem/50-acil.rules
            run_command("systemctl", "start", "--no-block", f"acil-guncelle@{action}.service")
            return
        # Geliştirme: aynı kurucu sahte kökte, hiçbir komut çalıştırmadan
        installer = guncelleme.Installer(root, update_place, updates.staged, update_status, kind=updates.kind,
                                         run=lambda *_: None, installed=lambda _: True)
        job = {"uygula": installer.install, "geri": installer.roll_back, "araclar": installer.tools,
               "guvenlik-ac": lambda: installer.security(True), "guvenlik-kapat": lambda: installer.security(False)}[action]

        def work():
            try:
                job()
            except UpdateError as error:
                installer.status(action, "hata", str(error))
        threading.Thread(target=work, daemon=True).start()

    def tool_updates() -> list[dict]:
        try:
            return araclar.pending(araclar.load(), install_settings(config), root)
        except (OSError, ValueError, KeyError) as error:
            log.error("Araç sürümleri okunamadı: %s", error)
            return []

    updates = Updates(config.data_dir / "guncelleme", update_place, update_status, root, config.update_url, start_update,
                      tools=tool_updates)
    model = Model(model_file(config), config.model_port)
    guides = load_guide(config)

    async def poll_forever():
        while True:
            monitor.poll()
            await model.stop_if_idle()
            await speech.stop_if_idle()
            await asyncio.sleep(POLL_SECONDS)

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        task = asyncio.create_task(poll_forever())
        yield
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        await model.stop()
        await speech.stop()

    app = FastAPI(
        title="A.C.İ.L.", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    app.state.monitor = monitor

    same_origin_only(app)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    async def kayit_state(_request: Request) -> dict | None:
        return {"paylasim": kayit.settings()["paylasim"], "giris": True} if kayit_on(config) else None

    add_common(app, config, guides, guest=False, kayit_state=kayit_state)

    @app.get("/api/status")
    def status():
        hotspot = system.hotspot
        return {
            "battery": monitor.status(),
            "hotspot": hotspot,
            "network": wifi(config) if hotspot else None,
            "brightness": system.brightness,
            "powered_off": system.powered_off,
            "simulated": system.simulated,
            "surum": updates.version,  # değişirse ekran sayfayı yeniden yükler (güncelleme ya da geri dönüş)
        }

    def device(action, *values):
        """Cihaz işlemini yapar; olmazsa kullanıcıya anlaşılır hata döner."""
        try:
            action(*values)
        except OSError as error:
            log.error("Cihaz işlemi başarısız: %s", error)
            raise HTTPException(502, "Cihaz bu işlemi yapamadı") from error

    @app.post("/api/hotspot")
    def hotspot(body: Toggle):
        device(system.set_hotspot, body.enabled)
        return {"hotspot": system.hotspot}

    # --- Hava ölçümü ve sarsıntı kaydı (acil/olcum.py; cihazda sensörleri acil-sensor.service okur) ---
    chosen = lambda key: key in install_settings(config).get("moduller", [])
    weather_log = olcum.Hava(config.data_dir / "hava.db")
    shake_log = olcum.Sarsinti(config.data_dir / "sarsinti.db")
    fake: dict = {}
    if not real and (chosen("hava") or chosen("sarsinti")):
        # Geliştirme: sahte sensörler panelin içinde; boş grafik olmasın diye 3 günlük geçmiş yazılır.
        fake["ivme"] = MockAccelerometer()
        if not weather_log.series(0):
            past = MockWeather(clock=lambda: 0)
            for k in range(3 * 86400 // olcum.STEP, 0, -1):
                when = time.time() - k * olcum.STEP
                past.clock = lambda when=when: when
                weather_log.add(when, [past.read()])
        fake["olcum"] = olcum.Olcum(config.data_dir, lambda: {"hava": MockWeather(), "toz": None, "ivme": fake["ivme"]}, chosen("hava"), chosen("sarsinti"))
        fake["olcum"].start()

    def need(key: str) -> None:
        if not chosen(key):
            raise HTTPException(404, "Bu araç kurulu değil")

    @app.get("/api/hava")
    def weather(gun: int = 1):
        need("hava")
        state = olcum.read_status(config.data_dir)
        return {**weather_log.summary(time.time(), max(1, min(gun, 30))), "sensor": {"hava": state.get("hava"), "toz": state.get("toz")},
                "anlik": state.get("son"), "anlik_zaman": state.get("zaman")}

    @app.get("/api/sarsinti")
    def shakes():
        need("sarsinti")
        return {"olaylar": shake_log.list(), "sensor": olcum.read_status(config.data_dir).get("ivme"), "deneme": "ivme" in fake}

    @app.get("/api/sarsinti/{event_id}")
    def shake(event_id: int):
        need("sarsinti")
        found = shake_log.get(event_id)
        if not found:
            raise HTTPException(404, "Kayıt bulunamadı")
        return found

    @app.delete("/api/sarsinti", status_code=204)
    def clear_shakes():
        need("sarsinti")
        shake_log.clear()

    @app.post("/api/sarsinti/deneme", status_code=202)
    def fake_shake():
        if "ivme" not in fake:
            raise HTTPException(404, "Yalnız geliştirme kipinde")
        fake["ivme"].shake(6)
        return {"ok": True}

    # --- Kablolu ağdan erişim (acil/ag.py; yetki: sistem/50-acil.rules) ---
    @app.get("/api/kablolu")
    def wired_state():
        return {"acik": ag.enabled(root), "adresler": ag.addresses() if real else ["192.168.1.40"], "ad": ag.name()}

    @app.post("/api/kablolu")
    def wired_toggle(body: Toggle):
        if real:
            device(run_command, "systemctl", "start", f"acil-ag@kablolu-{'ac' if body.enabled else 'kapat'}.service")
        else:
            ag.write(root, body.enabled)
        return wired_state()

    @app.post("/api/brightness")
    def brightness(body: Brightness):
        device(system.set_brightness, body.percent)
        return {"brightness": system.brightness}

    @app.post("/api/poweroff")
    def poweroff():
        device(system.poweroff)
        return {"ok": True}

    # --- Yönetici parolası: telefondan yönetim (ekransız cihazda tek yol) ---
    @app.get("/api/yonetici")
    def admin_settings():
        return {"acik": admins.active, "ekran": install_settings(config).get("ekran", True)}

    @app.post("/api/yonetici/parola")
    def admin_password(body: YoneticiParola):
        admins.change(body.parola)
        return {"acik": True}

    @app.get("/api/yonetici-ag/durum")
    def admin_guest_state():
        return {"acik": admins.active}

    @app.post("/api/yonetici-ag/giris")
    def admin_guest_login(body: YoneticiGiris):
        if not admins.active:
            raise HTTPException(404, "Telefondan yönetim kapalı")
        try:
            token = admins.login(body.parola, body.istemci)
        except yonetici_module.Locked as error:
            raise HTTPException(429, "Çok fazla yanlış deneme. Bir dakika bekle") from error
        if token is None:
            raise HTTPException(403, "Parola yanlış")
        return {"anahtar": token}

    @app.get("/api/yonetici-ag/denetle")
    def admin_guest_check(x_yonetici_anahtar: str = Header(default="")):
        if not admins.allowed(x_yonetici_anahtar):
            raise HTTPException(401, "Yönetici girişi gerekiyor")
        return {"giris": True}

    @app.post("/api/yonetici-ag/cikis")
    def admin_guest_logout(x_yonetici_anahtar: str = Header(default="")):
        admins.logout(x_yonetici_anahtar)
        return {"giris": False}

    @app.get("/api/notes")
    def list_notes():
        return notes.list()

    @app.post("/api/notes", status_code=201)
    def create_note(note: NoteIn):
        return notes.create(note.body)

    @app.put("/api/notes/{note_id}")
    def update_note(note_id: int, note: NoteIn):
        updated = notes.update(note_id, note.body)
        if updated is None:
            raise HTTPException(404, "Not bulunamadı")
        return updated

    @app.delete("/api/notes/{note_id}", status_code=204)
    def delete_note(note_id: int):
        if not notes.delete(note_id):
            raise HTTPException(404, "Not bulunamadı")

    # --- Yaralı ve kayıp kayıt formu: cihaz ekranı her zaman tam yetkili ---
    def kayit_needed():
        if not kayit_on(config):
            raise HTTPException(404, "Kayıt formu kurulu değil")

    def kayit_add(body: KisiIn) -> dict:
        try:
            return kayit.create(body.model_dump())
        except OverflowError as error:
            raise HTTPException(507, "Kayıt sınırına ulaşıldı") from error

    def kayit_change(kisi_id: int, body: KisiIn) -> dict:
        updated = kayit.update(kisi_id, body.model_dump())
        if updated is None:
            raise HTTPException(404, "Kayıt bulunamadı")
        return updated

    @app.get("/api/kayit")
    def kayit_list():
        kayit_needed()
        return {"durumlar": DURUMLAR, "kayitlar": kayit.list()}

    @app.post("/api/kayit", status_code=201)
    def kayit_create(body: KisiIn):
        kayit_needed()
        return kayit_add(body)

    @app.put("/api/kayit/{kisi_id}")
    def kayit_update(kisi_id: int, body: KisiIn):
        kayit_needed()
        return kayit_change(kisi_id, body)

    @app.delete("/api/kayit/{kisi_id}", status_code=204)
    def kayit_delete(kisi_id: int):
        kayit_needed()
        if not kayit.delete(kisi_id):
            raise HTTPException(404, "Kayıt bulunamadı")

    @app.delete("/api/kayit")
    def kayit_delete_all():
        kayit_needed()
        return {"silinen": kayit.delete_all()}

    @app.post("/api/kayit/aktar")
    def kayit_export(body: Dil):
        """Kayıtları USB belleğe tablo dosyası olarak yazar (yetkililere teslim için)."""
        kayit_needed()
        rows = kayit.list()
        if not rows:
            raise HTTPException(409, "Aktarılacak kayıt yok")
        data = to_csv(rows, body.dil)
        target = with_stick(True, lambda folder: backup.save(folder, "acil-kayitlar", ".csv", data, time.time()))
        return {"file": target.name, "kisi": len(rows)}

    @app.get("/api/kayit/ayar")
    def kayit_settings():
        kayit_needed()
        return kayit.settings()

    @app.post("/api/kayit/ayar")
    def kayit_share(body: Paylasim):
        kayit_needed()
        return kayit.share(body.paylasim)

    @app.post("/api/kayit/parola")
    def kayit_password():
        kayit_needed()
        return kayit.renew_password()

    # Misafir panelinin ilettiği telefon istekleri. Silme ve ayar burada yok.
    def kayit_guest(token: str):
        kayit_needed()
        if not kayit.allowed(token):
            raise HTTPException(401, "Kayıtlar için parola gerekiyor")

    @app.get("/api/kayit-ag/durum")
    def kayit_guest_state(x_kayit_anahtar: str = Header(default="")):
        kayit_needed()
        mode = kayit.settings()["paylasim"]
        if mode == "kapali":
            raise HTTPException(404, "Kayıtlar paylaşılmıyor")
        return {"paylasim": mode, "giris": kayit.allowed(x_kayit_anahtar)}

    @app.post("/api/kayit-ag/giris")
    def kayit_guest_login(body: Giris):
        kayit_needed()
        try:
            token = kayit.login(body.parola, body.istemci)
        except Locked as error:
            raise HTTPException(429, "Çok fazla yanlış deneme. Bir dakika bekle") from error
        if token is None:
            raise HTTPException(403, "Parola yanlış")
        return {"anahtar": token}

    @app.get("/api/kayit-ag")
    def kayit_guest_list(x_kayit_anahtar: str = Header(default="")):
        kayit_guest(x_kayit_anahtar)
        return {"durumlar": DURUMLAR, "kayitlar": kayit.list()}

    @app.post("/api/kayit-ag", status_code=201)
    def kayit_guest_create(body: KisiIn, x_kayit_anahtar: str = Header(default="")):
        kayit_guest(x_kayit_anahtar)
        return kayit_add(body)

    @app.put("/api/kayit-ag/{kisi_id}")
    def kayit_guest_update(kisi_id: int, body: KisiIn, x_kayit_anahtar: str = Header(default="")):
        kayit_guest(x_kayit_anahtar)
        return kayit_change(kisi_id, body)

    # --- Duyuru panosu: cihaz yazar ve siler; telefonlar takma adla yazar ---
    def pano_needed():
        if "pano" not in install_settings(config).get("moduller", []):
            raise HTTPException(404, "Duyuru panosu kurulu değil")

    @app.get("/api/pano")
    def pano_list():
        pano_needed()
        return pano.list()

    @app.post("/api/pano", status_code=201)
    def pano_write(body: MesajIn):
        pano_needed()
        return pano.add(body.ad, body.metin, device=True)

    @app.delete("/api/pano/{mesaj_id}", status_code=204)
    def pano_delete(mesaj_id: int):
        pano_needed()
        if not pano.delete(mesaj_id):
            raise HTTPException(404, "Mesaj bulunamadı")

    @app.delete("/api/pano")
    def pano_delete_all():
        pano_needed()
        return {"silinen": pano.delete_all()}

    @app.get("/api/pano-ag")
    def pano_guest_list():
        pano_needed()
        return pano.list()

    @app.post("/api/pano-ag", status_code=201)
    def pano_guest_write(body: TelefonMesaj):
        pano_needed()
        try:
            return pano.add(body.ad, body.metin, device=False, client=body.istemci)
        except TooFast as error:
            raise HTTPException(429, "Çok sık yazıyorsun. Bir dakika bekle") from error

    # --- Yerel sohbet: cihaz ekranı da bir katılımcı (id 1) ---
    def chat_needed():
        if "sohbet" not in install_settings(config).get("moduller", []):
            raise HTTPException(404, "Yerel sohbet kurulu değil")

    def chat_post(person: int, body: sohbet_module.MesajIn, client: str | None = None) -> dict:
        try:
            return chat.send(person, body.metin, body.alici, client)
        except sohbet_module.TooFast as error:
            raise HTTPException(429, "Çok sık yazıyorsun. Bir dakika bekle") from error
        except NoSuchPerson as error:
            raise HTTPException(404, "Bu kişi sohbette yok") from error

    async def chat_wait(person: int, sonra: int, donem: str, bekle: bool) -> dict:
        return await chat.wait(person, sonra, donem, WAIT_SECONDS) if bekle else chat.news(person, sonra)

    @app.get("/api/sohbet/ben")
    def chat_me():
        chat_needed()
        return chat.me(sohbet_module.DEVICE) or {"id": None}

    @app.post("/api/sohbet/katil")
    def chat_join(body: Katil):
        chat_needed()
        return chat.rename(sohbet_module.DEVICE, body.ad)

    @app.get("/api/sohbet/yeni")
    async def chat_news(sonra: int = Query(0, ge=0), donem: str = Query("", max_length=40), bekle: bool = False):
        chat_needed()
        return await chat_wait(sohbet_module.DEVICE, sonra, donem, bekle)

    @app.post("/api/sohbet", status_code=201)
    def chat_send(body: sohbet_module.MesajIn):
        chat_needed()
        if not chat.me(sohbet_module.DEVICE):
            raise HTTPException(409, "Önce takma adını yaz")
        return chat_post(sohbet_module.DEVICE, body)

    @app.delete("/api/sohbet/{mesaj_id}", status_code=204)
    def chat_delete(mesaj_id: int):
        chat_needed()
        if not chat.delete(mesaj_id):
            raise HTTPException(404, "Mesaj bulunamadı")

    @app.delete("/api/sohbet")
    def chat_delete_all():
        chat_needed()
        return {"silinen": chat.delete_all()}

    # Misafir panelinin ilettiği telefon istekleri: kimlik anahtarla belirlenir.
    def chat_person(key: str) -> int:
        chat_needed()
        person = chat.who(key)
        if person is None:
            raise HTTPException(401, "Önce sohbete katıl")
        return person

    @app.post("/api/sohbet-ag/katil")
    def chat_guest_join(body: TelefonKatil):
        chat_needed()
        try:
            return chat.join(body.ad, body.istemci)
        except sohbet_module.TooFast as error:
            raise HTTPException(429, "Çok sık yeni ad aldın. Biraz bekle") from error

    @app.post("/api/sohbet-ag/ad")
    def chat_guest_rename(body: Katil, x_sohbet_anahtar: str = Header(default="")):
        return chat.rename(chat_person(x_sohbet_anahtar), body.ad)

    @app.get("/api/sohbet-ag/ben")
    def chat_guest_me(x_sohbet_anahtar: str = Header(default="")):
        return chat.me(chat_person(x_sohbet_anahtar))

    @app.get("/api/sohbet-ag/yeni")
    async def chat_guest_news(sonra: int = Query(0, ge=0), donem: str = Query("", max_length=40), bekle: bool = False,
                              x_sohbet_anahtar: str = Header(default="")):
        return await chat_wait(chat_person(x_sohbet_anahtar), sonra, donem, bekle)

    @app.post("/api/sohbet-ag", status_code=201)
    def chat_guest_send(body: sohbet_module.TelefonMesaj, x_sohbet_anahtar: str = Header(default="")):
        return chat_post(chat_person(x_sohbet_anahtar), body, body.istemci)

    @app.get("/api/position")
    def gps_position():
        return position()

    @app.get("/api/points")
    def list_points():
        return {"kinds": KINDS, "points": points.list()}

    @app.post("/api/points", status_code=201)
    def create_point(point: PointIn):
        return points.create(point.model_dump())

    @app.put("/api/points/{point_id}")
    def update_point(point_id: int, point: PointIn):
        updated = points.update(point_id, point.model_dump())
        if updated is None:
            raise HTTPException(404, "Nokta bulunamadı")
        return updated

    @app.delete("/api/points/{point_id}", status_code=204)
    def delete_point(point_id: int):
        if not points.delete(point_id):
            raise HTTPException(404, "Nokta bulunamadı")

    def with_stick(write: bool, action):
        if not stick_busy.acquire(blocking=False):
            raise HTTPException(409, "USB bellekte başka bir işlem sürüyor")
        try:
            with stick.open(write) as folder:
                return action(folder)
        except UsbError as error:
            raise HTTPException(409, str(error)) from error
        except OSError as error:
            log.error("USB bellek işlemi başarısız: %s", error)
            reason = {
                errno.ENOSPC: "USB bellekte yer yok", errno.EROFS: "USB bellek yazmaya karşı korumalı",
            }.get(error.errno, "USB bellek kullanılamadı. Çıkarıp yeniden tak")
            raise HTTPException(502, reason) from error
        finally:
            stick_busy.release()

    @app.post("/api/backup")
    def make_backup():
        return with_stick(True, lambda folder: backup.write(folder, notes, points))

    @app.post("/api/backup/list")
    def list_backups():
        return with_stick(False, backup.catalog)

    @app.post("/api/backup/restore")
    def restore_backup(body: BackupFile):
        return backup.restore(with_stick(False, lambda folder: backup.read(folder, body.file)), notes)

    # --- İçerik: ekleme ve çıkarma kurulum ekranında (içerik kipi), kopyalama ve yeni sürüm burada ---
    stick_copy = icerik_module.StickCopy()
    content_screen: dict = {}

    def open_content_screen(usb: bool) -> dict:
        code = icerik_module.prepare(config.data_dir, usb)
        if real:  # yetki: sistem/50-acil.rules; ekran 8070'te kök olarak açılır
            device(run_command, "systemctl", "start", "--no-block", icerik_module.SERVICE)
        elif "server" not in content_screen:
            # Geliştirme: içerik ekranı aynı süreçte, sahte içerik klasörüyle ve hiçbir komut çalıştırmadan açılır.
            import uvicorn

            from .setup import create_setup_app

            def finish():
                content_screen.pop("server").should_exit = True

            screen = create_setup_app(config.content_dir, config.content_dir, run=lambda *_: "", code=code, mode="icerik",
                                      versions=icerik_module.versions_file(config.data_dir), finish=finish)
            server = uvicorn.Server(uvicorn.Config(screen, host="127.0.0.1", port=icerik_module.PORT, log_level="warning"))
            threading.Thread(target=server.run, daemon=True).start()
            content_screen.update(server=server, code=code)
        return {"kod": content_screen.get("code", code), "port": icerik_module.PORT}

    @app.get("/api/icerik")
    async def content_state():
        settings = install_settings(config)
        rows = icerik_module.installed(config.content_dir, settings, config.data_dir)
        try:
            free = shutil.disk_usage(config.content_dir).free
        except OSError:
            free = None
        return {"kurulu": rows, "boyut": sum(r["boyut"] for r in rows), "bos": free, "kopya": stick_copy.state,
                "yeni": icerik_module.shown(config.data_dir, config.content_dir, settings), "acik": await port_open(icerik_module.PORT)}

    @app.post("/api/icerik/ac")
    def content_open(body: IcerikAc):
        if body.usb:  # bellek takılı ve okunuyor mu: kurulum ekranı açılmadan söylenir
            with_stick(False, lambda folder: None)
        return open_content_screen(body.usb)

    @app.post("/api/icerik/denetle")
    def content_check():
        try:
            return {"yeni": icerik_module.check(config.data_dir, config.content_dir, install_settings(config))}
        except httpx.HTTPError as error:
            log.error("Yeni sürümler denetlenemedi: %s", error)
            raise HTTPException(502, "Kiwix sunucusuna ulaşılamadı. İnternet bağlantısını denetle") from error

    @app.post("/api/icerik/guncelle")
    def content_update(body: IcerikGuncelle):
        icerik_module.approve(config.data_dir, body.ids)
        return open_content_screen(False)

    @app.post("/api/icerik/usb-kopyala", status_code=202)
    def content_to_stick():
        if stick_copy.busy():
            raise HTTPException(409, "Kopyalama sürüyor")
        rows = icerik_module.installed(config.content_dir, install_settings(config), config.data_dir)
        if not rows:
            raise HTTPException(409, "Kopyalanacak içerik yok")
        stick_copy.state = {"durum": "suruyor", "inen": 0, "boyut": sum(r["boyut"] for r in rows), "hata": None}

        def work():
            try:
                with_stick(True, lambda folder: stick_copy.run(folder, config.content_dir, rows))
            except HTTPException as error:
                stick_copy.state.update(durum="hata", hata=error.detail)
        threading.Thread(target=work, daemon=True).start()
        return stick_copy.state

    # --- Güncelleme (yalnız cihaz ekranı) ---
    def updating(action, *values):
        try:
            return action(*values)
        except UpdateError as error:
            raise HTTPException(409, str(error)) from error
        except OSError as error:
            log.error("Güncelleme işlemi başarısız: %s", error)
            raise HTTPException(502, "Cihaz bu işlemi yapamadı") from error

    @app.get("/api/guncelleme")
    def update_state():
        return updates.state()

    @app.post("/api/guncelleme/denetle")
    async def update_check():
        try:
            return await updates.check()
        except UpdateError as error:
            raise HTTPException(409, str(error)) from error

    @app.post("/api/guncelleme/indir", status_code=202)
    async def update_download():
        if updates.progress is not None:
            raise HTTPException(409, "İndirme sürüyor")
        if not updates.remote:
            raise HTTPException(409, "Önce güncellemeyi denetle")
        # Yanıt "indiriliyor" desin: ekran ilerlemeyi bundan sonra izler.
        updates.progress, updates.download_error = {"inen": 0, "boyut": updates.remote[0]["yuk"]["boyut"]}, None
        downloads.add(task := asyncio.create_task(updates.download()))
        task.add_done_callback(downloads.discard)
        return updates.state()

    @app.post("/api/guncelleme/usb")
    def update_from_stick():
        return with_stick(False, lambda folder: updating(updates.from_stick, folder))

    @app.post("/api/guncelleme/usb-kopyala")
    def update_to_stick():
        return {"dosya": with_stick(True, lambda folder: updating(updates.to_stick, folder))}

    @app.post("/api/guncelleme/kur", status_code=202)
    def update_install():
        updating(updates.install)
        return updates.state()

    @app.post("/api/guncelleme/geri", status_code=202)
    def update_roll_back():
        updating(updates.roll_back)
        return updates.state()

    @app.post("/api/guncelleme/araclar", status_code=202)
    def update_tools():
        updating(updates.refresh_tools)
        return updates.state()

    @app.delete("/api/guncelleme/bulunan", status_code=204)
    def update_discard():
        updates.discard()

    @app.post("/api/guncelleme/guvenlik", status_code=202)
    def update_security(body: Acik):
        updating(updates.security, body.acik)
        return updates.state()

    # --- Sesli okuma (yalnız cihaz ekranı: Piper işlemciyi yorar) ---
    @app.post("/api/sesli")
    async def read_aloud(body: Okunacak):
        try:
            return Response(await speech.say(body.metin, body.dil), media_type="audio/wav", headers={"cache-control": "no-store"})
        except SpeechError as error:
            raise HTTPException(503, str(error)) from error

    @app.get("/api/kutuphane/metin")
    async def library_text(yol: str = Query(max_length=1000)):
        if not yol.startswith("/content/") or ".." in yol:
            raise HTTPException(400, "Geçersiz madde")
        try:
            return await library.article(yol)
        except LookupError as error:
            raise HTTPException(404, "Madde bulunamadı") from error
        except httpx.HTTPError as error:
            raise HTTPException(502, "Kütüphaneye ulaşılamıyor.") from error

    @app.get("/api/ask")
    async def ask_status():
        return {"model": model.path.stem if model.path else None, "running": model.running}

    @app.post("/api/ask/warm", status_code=202)
    async def warm(tasks: BackgroundTasks):
        tasks.add_task(warm_model)

    async def warm_model():
        try:
            await model.warm()
        except (httpx.HTTPError, OSError, RuntimeError) as error:
            log.error("Model önceden hazırlanamadı: %s", error)

    @app.post("/api/ask")
    async def ask(body: Question):
        if model.path is None and not topic(body.question):
            raise HTTPException(503, "Yapay zekâ modeli cihazda yok")

        async def lines():
            async for event in answer(body.question, library, model, guides[body.dil], body.dil):
                yield json.dumps(event, ensure_ascii=False) + "\n"

        return StreamingResponse(lines(), media_type="application/x-ndjson")

    if not real:
        @app.post("/api/dev/battery")
        async def dev_battery(body: DevBattery):
            battery.set(body.percent, body.plugged)
            monitor.reset()
            monitor.poll()
            system.powered_off = False
            return monitor.status()

    mount_web(app, config)
    return app
