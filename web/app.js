"use strict";
const $ = (s) => document.querySelector(s);
const { t, locale, english } = Dil; // dil.js
let guest = true;
let remote = false; // yönetici, cihaz panelini telefondan kullanıyor
let services = null;

async function api(path, method = "GET", body) {
  const res = await fetch("/api/" + path, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    const error = new Error(res.status);
    error.detail = await res.json().then((b) => (typeof b.detail === "string" ? b.detail : null), () => null);
    throw error;
  }
  return res.status === 204 ? null : res.json();
}

let noticeTimer;
function notice(text, ms, good = false) {
  clearTimeout(noticeTimer);
  $("#notice").textContent = text;
  $("#notice").hidden = !text;
  $("#notice").classList.toggle("good", good);
  if (ms) noticeTimer = setTimeout(() => notice(""), ms);
}

function ask(text, yes) {
  const dialog = $("#confirm");
  dialog.returnValue = "no";
  dialog.querySelector("p").textContent = text;
  dialog.querySelector("[value=yes]").textContent = yes;
  dialog.showModal();
  return new Promise((done) =>
    dialog.addEventListener("close", () => done(dialog.returnValue === "yes"), { once: true }));
}

// --- Sayfalar ---
const PRIVATE = ["notes", "ai", "system"];
async function route() {
  document.activeElement?.blur(); // yoksa ekran klavyesi yeni sayfada da açık kalır
  stopReading();
  await saveNote();
  let [name, query] = location.hash.slice(1).split("?");
  if (!document.getElementById("view-" + name) || (guest && PRIVATE.includes(name)) || (name === "kayit" && !services?.kayit) || (name === "pano" && !services?.pano) || (name === "sohbet" && !services?.sohbet) || (name === "hava" && !services?.hava) || (name === "sarsinti" && !services?.sarsinti)) name = "home";
  for (const view of document.querySelectorAll("main > section")) view.hidden = view.id !== "view-" + name;
  $("#home").hidden = name === "home";
  if (name === "kiwix") openKiwix(new URLSearchParams(query));
  if (name === "notes") showNotes();
  if (name === "map") openMap();
  else mapModule?.leave();
  if (name === "ai") api("ask/warm", "POST").catch(() => {}); // model, soru yazılırken yüklensin
  if (name === "licenses") openLicenses();
  if (name === "guide") openGuide(new URLSearchParams(query).get("konu"));
  if (name === "tools") showTools();
  clearInterval(kayitTimer);
  clearInterval(panoTimer);
  chat.stop?.abort();
  if (name === "kayit") showKayit();
  if (name === "sohbet") showSohbet();
  if (name === "pano") showPano();
  clearInterval(olcumTimer);
  if (name === "hava") { showHava(); olcumTimer = setInterval(showHava, 60000); }
  if (name === "sarsinti") { showSarsinti(); olcumTimer = setInterval(showSarsinti, 10000); }
  if (name === "system") { loadUpdate(); loadAdmin(); loadContent(); loadWired(); }
}

// --- Araçlar: kurulumda seçilen ve kendi sayfası olan uygulamalar ---
// Cog'da geri düğmesi yok: araç sayfası açılırsa panele dönülemez, yalnız adres gösterilir.
const COG = /\bCog\//.test(navigator.userAgent);
async function showTools() {
  try { services = await api("services"); } catch { /* son bilinen liste */ }
  const here = guest || remote ? location.hostname : "127.0.0.1", inline = guest || remote || !COG;
  $("#tools-cog").hidden = inline;
  $("#tools-list").replaceChildren(...services.araclar.map((tool) => {
    const li = el("li"), url = `http://${here}:${tool.port}${tool.yol}`;
    const name = english ? tool.ad_en : tool.ad;
    const main = inline ? Object.assign(el("a", name), { href: url }) : el("b", name);
    li.append(main);
    if (!tool.calisiyor) li.append(el("small", t("Henüz çalışmıyor. Konteynerle kurulan araçlar ilk açılışta internetten iner; birkaç dakika sürebilir.")));
    if (!guest && tool.ag) li.append(el("small", t("Ağdaki cihazlardan: bu cihazın adresi, {port} numaralı bağlantı noktası.", { port: tool.port })));
    else if (!inline) li.append(el("small", url));
    return li;
  }));
}

// --- Yaralı ve kayıp kayıt formu ---
// Cihaz ekranı her şeyi yapar. Telefonlar paylaşım açıksa görür, ekler ve düzeltir; silemez.
let kayitlar = [], durumlar = [], kayitFiltre = null, kayitTimer, kisi = null, kayitAyar = null;
const fold = (s) => s.toLocaleLowerCase("tr").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/\u0131/g, "i").replace(/\s+/g, " ").trim();
const kayitParts = (name) => { for (const part of ["giris", "liste"]) $("#kayit-" + part).hidden = part !== name; $("#kayit-form").hidden = name !== "form"; };

async function kayitApi(path, method, body) {
  try { return await api(path, method, body); } catch (error) {
    if (error.message === "401") { kayitParts("giris"); return null; }
    notice(t(error.detail ?? "Kayıtlara ulaşılamadı") + ".", 6000);
    throw error;
  }
}

async function showKayit() {
  clearInterval(kayitTimer);
  kayitParts("liste");
  await loadKayit();
  kayitTimer = setInterval(() => { if (!$("#kayit-liste").hidden && document.activeElement !== $("#kayit-ara")) loadKayit(); }, 10000);
  if (!guest) showKayitAyar();
}

async function loadKayit() {
  let data;
  try { data = await kayitApi("kayit"); } catch { return; }
  if (!data) return;
  ({ kayitlar, durumlar } = data);
  renderKayit();
}

function renderKayit() {
  const count = (d) => kayitlar.filter((k) => k.durum === d).length;
  $("#kayit-filtre").replaceChildren(...[null, ...durumlar].map((d) => {
    const b = el("button", `${d ? t(d) : t("Tümü")} ${d ? count(d) : kayitlar.length}`);
    b.setAttribute("aria-pressed", d === kayitFiltre);
    b.onclick = () => { kayitFiltre = d; renderKayit(); };
    return b;
  }));
  const q = fold($("#kayit-ara").value);
  const names = new Map();
  for (const k of kayitlar) names.set(fold(k.ad), (names.get(fold(k.ad)) ?? 0) + 1);
  const shown = kayitlar.filter((k) => (!kayitFiltre || k.durum === kayitFiltre)
    && (!q || fold([k.ad, k.konum, k.aciklama, k.iletisim, k.yas].join(" ")).includes(q)));
  $("#kayit-bos").hidden = shown.length > 0;
  $("#kayit-bos").textContent = kayitlar.length ? t("Aramaya uyan kayıt yok.") : t("Henüz kayıt yok.");
  $("#kayit-liste ul").replaceChildren(...shown.map((k) => {
    const li = el("li"), button = el("button"), head = el("div");
    head.append(el("b", k.ad), el("span", t(k.durum), "durum durum-" + durumlar.indexOf(k.durum)));
    button.append(head);
    const detail = [k.yas, k.konum].filter(Boolean).join(" · ");
    if (detail) button.append(el("small", detail));
    button.append(el("small", new Date(k.guncelleme * 1000).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" })));
    // Kayıp biri başka yerde yaralı ya da güvende olarak kaydedilmiş olabilir.
    if (names.get(fold(k.ad)) > 1) button.append(el("small", t("Aynı adla {n} kayıt var", { n: names.get(fold(k.ad)) }), "ayni"));
    button.onclick = () => editKayit(k);
    li.append(button);
    return li;
  }));
}
$("#kayit-ara").oninput = renderKayit;

function editKayit(k) {
  kisi = k;
  const form = $("#kayit-form");
  form.reset();
  $("#kayit-durum").replaceChildren(el("legend", t("Durum")), ...durumlar.map((d, i) => {
    const label = el("label"), input = Object.assign(el("input"), { type: "radio", name: "durum", value: d, required: true });
    label.append(input, el("span", t(d), "durum-yazi"));
    if (k ? k.durum === d : i === 0) input.checked = true;
    return label;
  }));
  for (const name of ["ad", "yas", "konum", "aciklama", "iletisim", "bildiren"]) form.elements[name].value = k?.[name] ?? "";
  $("#kayit-sil").hidden = guest || !k;
  $("#kayit-zaman").textContent = k ? t("Kaydedildi: {a}. Son değişiklik: {b}.", {
    a: new Date(k.olusturma * 1000).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" }),
    b: new Date(k.guncelleme * 1000).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" }),
  }) : "";
  form.dataset.saved = JSON.stringify(kayitForm());
  kayitParts("form");
  $("#view-kayit").scrollTop = 0;
  if (!k) form.elements.ad.focus();
}

function kayitForm() {
  const form = $("#kayit-form");
  return Object.fromEntries(["ad", "durum", "yas", "konum", "aciklama", "iletisim", "bildiren"].map((n) => [n, (form.elements[n].value ?? "").trim()]));
}

$("#kayit-form").onsubmit = async (e) => {
  e.preventDefault();
  const body = kayitForm();
  if (!body.ad) return;
  try {
    const saved = await kayitApi(kisi ? "kayit/" + kisi.id : "kayit", kisi ? "PUT" : "POST", body);
    if (!saved) return;
  } catch { return; }
  notice(t("Kayıt kaydedildi."), 3000, true);
  showKayit();
};
$("#kayit-geri").onclick = async () => {
  if ($("#kayit-form").dataset.saved !== JSON.stringify(kayitForm()) && !await ask(t("Kaydedilmemiş değişiklik var. Çıkılsın mı?"), t("Çık"))) return;
  showKayit();
};
$("#kayit-yeni").onclick = () => editKayit(null);
$("#kayit-sil").onclick = async () => {
  if (!await ask(t('"{ad}" kaydı silinsin mi? Geri alınamaz.', { ad: kisi.ad }), t("Sil"))) return;
  try { await kayitApi("kayit/" + kisi.id, "DELETE"); } catch { return; }
  showKayit();
};
$("#kayit-giris-form").onsubmit = async (e) => {
  e.preventDefault();
  const field = e.target.parola;
  try { await api("kayit/giris", "POST", { parola: field.value }); }
  catch (error) { notice(t(error.detail ?? "Kayıtlara ulaşılamadı") + ".", 6000); field.select(); return; }
  field.value = "";
  field.blur();
  showKayit();
};

// Paylaşım ayarı yalnız cihaz ekranında.
const PAYLASIM_NOT = {
  kapali: "Kayıtlar yalnız bu ekranda görünür.",
  parolali: "Telefon erişimi açıkken Wi-Fi ağına bağlanan telefonlar parolayla girip kayıt ekler ve düzeltir. Silme yalnız bu ekrandan yapılır.",
  acik: "Wi-Fi ağına bağlanan herkes parolasız görür, ekler ve düzeltir. Silme yalnız bu ekrandan yapılır.",
};
async function showKayitAyar() {
  try { kayitAyar = await api("kayit/ayar"); } catch { notice(t("Paylaşım ayarı okunamadı."), 5000); return; }
  for (const b of document.querySelectorAll("[data-paylasim]")) b.setAttribute("aria-pressed", b.dataset.paylasim === kayitAyar.paylasim);
  $("#kayit-paylasim-not").textContent = t(PAYLASIM_NOT[kayitAyar.paylasim]);
  $("#kayit-parola").hidden = kayitAyar.paylasim !== "parolali";
  $("#kayit-parola b").textContent = kayitAyar.parola.replace(/^(\d{4})(\d{4})$/, "$1 $2");
}
for (const b of document.querySelectorAll("[data-paylasim]")) b.onclick = async () => {
  const mode = b.dataset.paylasim;
  if (mode === kayitAyar?.paylasim) return;
  if (mode === "acik" && !await ask(t("Parolasız paylaşılsın mı? Wi-Fi ağına bağlanan herkes kişilerin bilgilerini görür ve değiştirebilir."), t("Parolasız paylaş"))) return;
  try { await api("kayit/ayar", "POST", { paylasim: mode }); } catch { notice(t("Paylaşım ayarı değiştirilemedi."), 5000); }
  showKayitAyar();
};
$("#kayit-parola-yeni").onclick = async () => {
  if (!await ask(t("Yeni parola verilsin mi? Girmiş telefonlar yeni parolayı yazmak zorunda kalır."), t("Yenile"))) return;
  try { await api("kayit/parola", "POST"); } catch { notice(t("Parola değiştirilemedi."), 5000); }
  showKayitAyar();
};
$("#kayit-aktar").onclick = async () => {
  if (!await ask(t("Kayıtlar USB belleğe aktarılsın mı? Dosya şifresizdir; belleği yalnız teslim edeceğin kişiye ver."), t("Aktar"))) return;
  const done = await stick(t("Aktarılıyor, belleği çıkarma."), "kayit/aktar", { dil: Dil.lang });
  if (done) notice(t("Aktarıldı: {n} kişi, {file}. Belleği çıkarabilirsin.", { n: done.kisi, file: done.file }), 12000, true);
};
$("#kayit-hepsini-sil").onclick = async () => {
  if (!await ask(t("Bütün kayıtlar silinsin mi? {n} kişi. Geri alınamaz.", { n: kayitlar.length }), t("Hepsini sil"))) return;
  try { await kayitApi("kayit", "DELETE"); } catch { return; }
  notice(t("Bütün kayıtlar silindi."), 4000, true);
  loadKayit();
};

// --- Duyuru panosu: herkes takma adla yazar, cihaz siler ---
let panoTimer;
const PANO_AD = "pano-ad";
async function showPano() {
  clearInterval(panoTimer);
  try { $("#pano-yaz").ad.value ||= localStorage.getItem(PANO_AD) ?? ""; } catch { /* gizli sekme */ }
  await loadPano();
  panoTimer = setInterval(loadPano, 10000);
}
async function loadPano() {
  let items;
  try { items = await api("pano"); } catch { notice(t("Pano yüklenemedi."), 5000); return; }
  $("#pano-bos").hidden = items.length > 0;
  $("#pano-temizle").hidden = guest || !items.length;
  $("#pano-liste").replaceChildren(...items.map((m) => {
    const li = el("li", "", m.cihaz ? "cihaz" : ""), head = el("div", "", "row");
    head.append(el("b", m.ad));
    if (m.cihaz) head.append(el("span", t("Cihazdan"), "etiket"));
    head.append(el("small", new Date(m.zaman * 1000).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" })));
    if (!guest) {
      const del = el("button", t("Sil"));
      del.onclick = async () => {
        if (!await ask(t("Bu mesaj silinsin mi?"), t("Sil"))) return;
        try { await api("pano/" + m.id, "DELETE"); } catch { notice(t("Mesaj silinemedi."), 5000); }
        loadPano();
      };
      head.append(del);
    }
    li.append(head, el("p", m.metin));
    return li;
  }));
}
$("#pano-yaz").onsubmit = async (e) => {
  e.preventDefault();
  const form = e.target, ad = form.ad.value.trim(), metin = form.metin.value.trim();
  if (!ad || !metin) return;
  try { await api("pano", "POST", { ad, metin }); }
  catch (error) { notice(t(error.detail ?? "Mesaj gönderilemedi") + ".", 6000); return; }
  try { localStorage.setItem(PANO_AD, ad); } catch { /* gizli sekme */ }
  form.metin.value = "";
  form.metin.blur();
  loadPano();
};
$("#pano-temizle").onclick = async () => {
  if (!await ask(t("Bütün mesajlar silinsin mi? Geri alınamaz."), t("Hepsini sil"))) return;
  try { await api("pano", "DELETE"); } catch { notice(t("Mesajlar silinemedi."), 5000); }
  loadPano();
};

// --- Yerel sohbet: anlık, herkese açık oda ve özel mesaj ---
// Yeni mesaj bekleyen istekle gelir: sunucu yeni mesaj olana kadar en çok 25 saniye bekletir.
const chat = { me: null, mesajlar: [], son: 0, donem: "", kisiler: [], secili: null, okunan: {}, stop: null };
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

async function showSohbet() {
  chat.stop?.abort();
  let me;
  try { me = await api("sohbet/ben"); } catch (error) { if (error.message !== "401") { notice(t("Sohbete ulaşılamadı."), 5000); return; } }
  if (!me?.id) return chatJoinForm("");
  chat.me = me;
  $("#sohbet-katil").hidden = true;
  $("#sohbet-oda").hidden = false;
  $("#sohbet-ben").textContent = t("Adın: {ad}", { ad: me.ad });
  const stop = chat.stop = new AbortController();
  chat.mesajlar = []; chat.son = 0; chat.donem = "";
  renderSohbet();
  let first = true;
  while (!stop.signal.aborted) {
    try {
      const query = new URLSearchParams({ sonra: chat.son, donem: chat.donem, bekle: !first });
      const res = await fetch("/api/sohbet/yeni?" + query, { signal: stop.signal });
      if (res.status === 401) return chatJoinForm("");
      if (!res.ok) throw new Error(res.status);
      const data = await res.json();
      if (chat.donem && data.donem !== chat.donem) { // cihaz mesaj sildi: baştan yükle
        chat.mesajlar = []; chat.son = 0; chat.donem = ""; first = true; continue;
      }
      chat.donem = data.donem;
      chat.son = data.son;
      chat.kisiler = data.kisiler;
      chat.mesajlar.push(...data.mesajlar);
      first = false;
      renderSohbet();
    } catch (error) {
      if (stop.signal.aborted) return;
      await sleep(3000); // ağ koptu: yeniden dene
    }
  }
}

function chatJoinForm(name) {
  $("#sohbet-oda").hidden = true;
  $("#sohbet-katil").hidden = false;
  $("#sohbet-katil").ad.value = name;
}
$("#sohbet-katil").onsubmit = async (e) => {
  e.preventDefault();
  const ad = e.target.ad.value.trim();
  if (!ad) return;
  try { await api("sohbet/katil", "POST", { ad }); }
  catch (error) { notice(t(error.detail ?? "Sohbete ulaşılamadı") + ".", 6000); return; }
  e.target.ad.blur();
  showSohbet();
};
$("#sohbet-ad").onclick = () => { chat.stop?.abort(); chatJoinForm(chat.me?.ad ?? ""); };

// Konuşma: null herkese açık oda, sayı o kişiyle özel yazışma.
const inChat = (m, who) => (who === null ? m.alici === null
  : (m.gonderen === chat.me.id && m.alici === who) || (m.gonderen === who && m.alici === chat.me.id));

function renderSohbet() {
  const list = $("#sohbet-mesajlar");
  const atBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 60;
  // Kişiler: şu an bağlı olanlar ve daha önce özel yazışılanlar.
  const people = new Map(chat.kisiler.map((p) => [p.id, { ...p, bagli: true }]));
  for (const m of chat.mesajlar) {
    if (m.alici === null) continue;
    const other = m.gonderen === chat.me.id ? { id: m.alici, ad: m.alici_ad } : { id: m.gonderen, ad: m.gonderen_ad, cihaz: m.cihaz };
    if (!people.has(other.id)) people.set(other.id, { ...other, bagli: false });
  }
  const names = [...people.values()].map((p) => p.ad);
  const unread = (who) => chat.mesajlar.filter((m) => inChat(m, who) && m.gonderen !== chat.me.id && m.id > (chat.okunan[who] ?? 0)).length;
  const chip = (who, label, extra = "") => {
    const b = el("button", label, extra);
    b.setAttribute("aria-pressed", chat.secili === who);
    const n = chat.secili === who ? 0 : unread(who);
    if (n) b.append(el("i", String(n)));
    b.onclick = () => { chat.secili = who; renderSohbet(); $("#sohbet-yaz").metin.focus(); };
    return b;
  };
  $("#sohbet-kisiler").replaceChildren(chip(null, t("Herkes")), ...[...people.values()].map((p) => {
    const twin = names.filter((n) => n === p.ad).length > 1 ? ` #${p.id}` : "";
    return chip(p.id, p.ad + twin + (p.cihaz ? ` · ${t("Cihaz")}` : ""), p.bagli ? "" : "yok");
  }));
  const shown = chat.mesajlar.filter((m) => inChat(m, chat.secili));
  if (shown.length) chat.okunan[chat.secili] = shown.at(-1).id;
  const target = people.get(chat.secili);
  $("#sohbet-ozel-not").hidden = chat.secili === null;
  $("#sohbet-yaz").metin.placeholder = chat.secili === null ? t("Herkese yaz") : t("{ad} kişisine özel yaz", { ad: target?.ad ?? "" });
  $("#sohbet-bos").hidden = shown.length > 0;
  $("#sohbet-bos").textContent = chat.secili === null ? t("Henüz mesaj yok. İlk mesajı sen yaz.") : t("Bu kişiyle henüz yazışmadın.");
  $("#sohbet-temizle").hidden = guest || !chat.mesajlar.length;
  list.replaceChildren(...shown.map((m) => {
    const li = el("li", "", [m.gonderen === chat.me.id && "ben", m.cihaz && "cihaz"].filter(Boolean).join(" ")), head = el("div", "", "row");
    head.append(el("b", m.gonderen_ad));
    if (m.cihaz) head.append(el("span", t("Cihazdan"), "etiket"));
    head.append(el("small", new Date(m.zaman * 1000).toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit" })));
    if (!guest && m.alici === null) {
      const del = el("button", t("Sil"));
      del.onclick = async () => {
        if (!await ask(t("Bu mesaj silinsin mi?"), t("Sil"))) return;
        try { await api("sohbet/" + m.id, "DELETE"); } catch { notice(t("Mesaj silinemedi."), 5000); }
      };
      head.append(del);
    }
    li.append(head, el("p", m.metin));
    return li;
  }));
  if (atBottom || chat.mesajlar.length === shown.length) list.scrollTop = list.scrollHeight;
}

$("#sohbet-yaz").onsubmit = async (e) => {
  e.preventDefault();
  const field = e.target.metin, metin = field.value.trim();
  if (!metin) return;
  try { await api("sohbet", "POST", { metin, alici: chat.secili }); }
  catch (error) { notice(t(error.detail ?? "Mesaj gönderilemedi") + ".", 6000); return; }
  field.value = "";
  const list = $("#sohbet-mesajlar");
  list.scrollTop = list.scrollHeight; // kendi mesajı gelince en altta görünsün
};
$("#sohbet-yaz").metin.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#sohbet-yaz").requestSubmit(); }
});
$("#sohbet-temizle").onclick = async () => {
  if (!await ask(t("Bütün sohbet silinsin mi? Özel mesajlar da silinir. Geri alınamaz."), t("Hepsini sil"))) return;
  try { await api("sohbet", "DELETE"); } catch { notice(t("Mesajlar silinemedi."), 5000); }
};

// Harita kitaplığı büyük olduğu için yalnızca harita açılınca yüklenir.
let mapModule;
async function openMap() {
  const fail = (text) => { $("#map-off").hidden = false; $("#map-error").textContent = text; };
  $("#map-off").hidden = true;
  if (!services.map.available) return fail(t("Harita dosyası cihazda yok."));
  try {
    mapModule ??= await import("./map.js");
    if (!location.hash.startsWith("#map")) return; // yüklenirken başka sayfaya geçildi
    await mapModule.open({ ...services.map, guest, api, ask, notice });
  } catch (error) { console.error(error); fail(t("Bu tarayıcı haritayı gösteremiyor.")); }
}

// --- Rehber ---
let guideData = null;

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function guideBody(entry) {
  const list = (tag, items) => { const l = el(tag); l.append(...items.map((i) => el("li", i))); return l; };
  const part = (title, items, tag, className) => {
    if (!items.length) return [];
    const box = el("div", "", className);
    box.append(el("h3", title), list(tag, items));
    return [box];
  };
  const nodes = [];
  if (entry.call) {
    const call = el("p", "", "call");
    call.append(el("strong", t("112'yi ara") + ": "), entry.call);
    nodes.push(call);
  }
  nodes.push(...part(t("Nasıl anlarsın"), entry.signs, "ul"), ...part(t("Ne yap"), entry.do, "ol"), ...part(t("Yapma"), entry.dont, "ul", "dont"));
  nodes.push(el("small", t("Kaynak") + ": " + entry.sources.join("; ")));
  return nodes;
}

async function openGuide(id) {
  try { guideData ??= await api("guide?dil=" + (english ? "en" : "tr")); } catch { notice(t("Rehber yüklenemedi."), 5000); return; }
  const entry = guideData.entries.find((e) => e.id === id);
  $("#view-guide .draft").hidden = guideData.approved;
  $("#view-guide .kaynakli").hidden = guideData.status !== "kaynak"; // uzman onaylıysa "uzman görmedi" yazmaz
  $("#guide-lang").hidden = guideData.dil === (english ? "en" : "tr");
  $("#guide-list").hidden = Boolean(entry);
  $("#guide-entry").hidden = !entry;
  $("#view-guide").scrollTop = 0;
  $("#guide-sesli").hidden = !services?.sesli?.includes(guideData.dil);
  if (entry) {
    $("#guide-entry article").replaceChildren(el("h1", entry.title), ...guideBody(entry));
    $("#guide-sesli").onclick = () => readAloud($("#guide-sesli"), guideSpeech(entry), guideData.dil);
    return;
  }
  const groups = [...new Set(guideData.entries.map((e) => e.group))];
  $("#guide-list").replaceChildren(...groups.flatMap((group) => {
    const ul = el("ul");
    for (const e of guideData.entries.filter((x) => x.group === group)) {
      const li = el("li"), link = el("a", e.title);
      link.href = "#guide?" + new URLSearchParams({ konu: e.id });
      li.append(link);
      ul.append(li);
    }
    return [el("h1", group), ul];
  }));
}
$("#guide-back").onclick = () => { location.hash = "guide"; };

// Rehber maddesi sesle: başlık, 112, belirtiler, adımlar numarasıyla, yapılmayacaklar.
function guideSpeech(entry) {
  return [
    entry.title + ".",
    entry.call && `${t("112'yi ara")}: ${entry.call}`,
    entry.signs.length && [t("Nasıl anlarsın."), ...entry.signs].join(" "),
    entry.do.length && [t("Ne yap."), ...entry.do.map((step, i) => `${i + 1}. ${step}`)].join(" "),
    entry.dont.length && [t("Yapma."), ...entry.dont].join(" "),
  ].filter(Boolean);
}

// --- Sesli okuma: metin parçalara bölünür, bir parça çalarken sonraki hazırlanır ---
const reading = { stop: null, button: null };
function stopReading() { reading.stop?.abort(); }

function speechChunks(parts) {
  const out = [];
  for (const part of parts) {
    let current = "";
    for (const sentence of part.match(/[^.!?…]+[.!?…]*\s*/g) ?? [part]) {
      if (current && (current + sentence).length > 400) { out.push(current.trim()); current = ""; }
      current += sentence;
      while (current.length > 900) { out.push(current.slice(0, 900)); current = current.slice(900); } // noktasız uzun metin
    }
    if (current.trim()) out.push(current.trim());
  }
  return out;
}

async function readAloud(button, parts, lang) {
  if (reading.button === button) { stopReading(); return; }
  stopReading();
  const stop = new AbortController(), label = button.textContent, audio = new Audio();
  Object.assign(reading, { stop, button });
  button.textContent = t("Durdur");
  button.setAttribute("aria-pressed", "true");
  stop.signal.addEventListener("abort", () => audio.pause());
  const speak = async (metin) => {
    const res = await fetch("/api/sesli", { method: "POST", signal: stop.signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ metin, dil: lang }) });
    if (!res.ok) throw Object.assign(new Error(res.status), { detail: await res.json().then((b) => b.detail, () => null) });
    return res.blob();
  };
  try {
    const list = speechChunks(parts);
    let next = speak(list[0]);
    for (let i = 0; i < list.length && !stop.signal.aborted; i++) {
      const blob = await next;
      if (i + 1 < list.length) { next = speak(list[i + 1]); next.catch(() => {}); }
      const url = URL.createObjectURL(blob);
      audio.src = url;
      await new Promise((done, fail) => {
        audio.onended = done;
        audio.onerror = () => fail(new Error("audio"));
        stop.signal.addEventListener("abort", done, { once: true });
        audio.play().catch(fail);
      });
      URL.revokeObjectURL(url);
    }
  } catch (error) {
    if (!stop.signal.aborted) notice(t(typeof error.detail === "string" ? error.detail : "Sesli okunamadı") + ".", 6000);
  } finally {
    if (reading.stop === stop) Object.assign(reading, { stop: null, button: null });
    button.textContent = label;
    button.setAttribute("aria-pressed", "false");
  }
}

// --- Kütüphane ---
// Arama panelde listelenir: maddenin yolu bilinsin ki sesli okunabilsin. Kütüphane 8081'de, ayrı kökenden açılır;
// panel çerçevede hangi sayfanın açık olduğunu göremez. Madde içi bağlantıyla geçilen sayfa bu yüzden okunamaz.
let kiwixKnown = null; // { path, dil } ya da null
const KIWIX_LANG = { tur: "tr", eng: "en" };
const langOfPath = (path) => (/_tr_|_tr\b/.test(path) ? "tr" : /_en_|_en\b/.test(path) ? "en" : Dil.lang);

async function openKiwix(params) {
  const query = params?.get("q"), article = params?.get("madde");
  const frame = $("#kiwix-frame");
  try { services = await api("services"); } catch { services = null; }
  const running = Boolean(services?.kiwix.running);
  $("#kiwix-off").hidden = running;
  for (const part of ["#kiwix-bar", "#kiwix-sonuclar"]) $(part).hidden = true;
  frame.hidden = true;
  if (!running) { frame.removeAttribute("src"); return; }
  const base = `http://${location.hostname}:${services.kiwix.port}/`;
  if (article?.startsWith("/content/")) {
    kiwixKnown = { path: article, dil: params.get("dil") || langOfPath(article) };
    let loads = 0;
    frame.onload = () => { if (++loads > 1) kiwixKnown = null; }; // ilk yükleme maddenin kendisi; sonrası bağlantıyla geçiş
    frame.src = base + article.slice(1);
    frame.hidden = false;
    $("#kiwix-bar").hidden = false;
    $("#kiwix-geri").hidden = !query;
    $("#kiwix-geri").onclick = () => { location.hash = "kiwix?" + new URLSearchParams({ q: query }); };
    $("#kiwix-sesli").hidden = guest || !services.sesli?.length;
    return;
  }
  kiwixKnown = null;
  if (query) return showResults(query);
  frame.onload = null;
  frame.hidden = false;
  if (!frame.getAttribute("src") || frame.src.includes("/content/")) frame.src = base + "?userlang=" + Dil.lang;
}

async function showResults(query) {
  const box = $("#kiwix-sonuclar");
  box.hidden = false;
  box.querySelector("h1").textContent = t("“{q}” için sonuçlar", { q: query });
  box.querySelector("ul").replaceChildren();
  $("#kiwix-bos").hidden = true;
  let data;
  try { data = await api("kutuphane/ara?" + new URLSearchParams({ q: query })); }
  catch { notice(t("Kütüphanede arama yapılamadı."), 5000); return; }
  const names = Object.fromEntries(data.diller.map((d) => [d.kod, d.ad]));
  $("#kiwix-bos").hidden = data.sonuclar.length > 0;
  box.querySelector("ul").replaceChildren(...data.sonuclar.map((hit) => {
    const li = el("li"), button = el("button");
    button.append(el("b", hit.title));
    if (data.diller.length > 1 && names[hit.dil]) button.append(el("small", names[hit.dil]));
    if (hit.snippet) button.append(el("small", hit.snippet));
    button.onclick = () => { location.hash = "kiwix?" + new URLSearchParams({ q: query, madde: hit.path, dil: KIWIX_LANG[hit.dil] ?? langOfPath(hit.path) }); };
    li.append(button);
    return li;
  }));
}

$("#kiwix-sesli").onclick = async () => {
  const button = $("#kiwix-sesli");
  if (reading.button === button) return stopReading();
  if (!kiwixKnown) return notice(t("Madde içindeki bağlantıyla açılan sayfa okunamaz. Maddeyi arama listesinden aç."), 8000);
  if (!services.sesli.includes(kiwixKnown.dil)) return notice(t("Bu dilde ses kurulu değil."), 6000);
  let data;
  try { data = await api("kutuphane/metin?" + new URLSearchParams({ yol: kiwixKnown.path })); }
  catch { notice(t("Madde okunamadı."), 5000); return; }
  if (!data.paragraflar.length) return notice(t("Bu sayfada okunacak metin yok."), 5000);
  readAloud(button, [data.baslik, ...data.paragraflar], kiwixKnown.dil);
};

// --- Notlar ---
let note = null; // { id, saved }
let saveTimer;
let saving = Promise.resolve();

async function showNotes() {
  note = null;
  $("#note-edit").hidden = true;
  $("#notes-list").hidden = false;
  let items;
  try { items = await api("notes"); } catch { notice(t("Notlar yüklenemedi."), 5000); return; }
  $("#notes-empty").hidden = items.length > 0;
  $("#notes-list ul").replaceChildren(...items.map((item) => {
    const li = document.createElement("li");
    const button = document.createElement("button");
    const title = document.createElement("span");
    const date = document.createElement("small");
    title.textContent = item.body.trim().split("\n")[0] || t("Boş not");
    date.textContent = new Date(item.updated * 1000).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" });
    button.append(title, date);
    button.onclick = () => editNote(item);
    li.append(button);
    return li;
  }));
}

function editNote(item) {
  note = item ? { id: item.id, saved: item.body } : { id: null, saved: "" };
  $("#notes-list").hidden = true;
  $("#note-edit").hidden = false;
  $("#note-state").textContent = "";
  $("#note-edit textarea").value = note.saved;
  if (!item) $("#note-edit textarea").focus();
}

// Kayıtlar sıraya girer; yeni not için iki kez oluşturma isteği gitmez.
function saveNote() {
  clearTimeout(saveTimer);
  const current = note;
  if (!current) return saving;
  const body = $("#note-edit textarea").value;
  saving = saving.then(async () => {
    if (current.deleted || body === current.saved) return;
    try {
      const path = current.id ? "notes/" + current.id : "notes";
      const saved = await api(path, current.id ? "PUT" : "POST", { body });
      current.id = saved.id;
      current.saved = body;
      if (note === current) $("#note-state").textContent = t("Kaydedildi");
    } catch {
      $("#note-state").textContent = t("Kaydedilemedi");
      notice(t("Not kaydedilemedi. Yeniden deneniyor."), 5000);
      if (note === current) saveTimer = setTimeout(saveNote, 3000);
    }
  });
  return saving;
}

$("#note-edit textarea").addEventListener("input", () => {
  $("#note-state").textContent = t("Kaydediliyor");
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveNote, 600);
});
$("#note-new").onclick = () => editNote(null);
$("#note-back").onclick = async () => {
  const current = note;
  await saveNote();
  if (current && !current.deleted && $("#note-edit textarea").value !== current.saved) return;
  showNotes();
};
$("#note-delete").onclick = async () => {
  if (!await ask(t("Bu not silinsin mi? Geri alınamaz."), t("Sil"))) return;
  const current = note;
  clearTimeout(saveTimer);
  await saving;
  try {
    if (current.id) await api("notes/" + current.id, "DELETE");
    current.deleted = true;
    showNotes();
  } catch { notice(t("Not silinemedi."), 5000); }
};

// --- Kaynaklar ve lisanslar ---
async function openLicenses() {
  $("#license-text").hidden = true;
  $("#license-list").hidden = false;
  let data;
  try { data = await api("licenses"); } catch { notice(t("Liste yüklenemedi."), 5000); return; }
  const part = (title, items) => [el("h2", title), ...items.map((item) => {
    const row = el("div", "", "license");
    row.append(el("b", t(item.name)), el("span", `${t(item.owner)}, ${t(item.license)}`), el("small", t(item.detail).replace("kayıt", t("kayıt")).replace("ülke", t("ülke"))));
    if (item.text) {
      const button = el("button", t("Lisans metni"));
      button.setAttribute("aria-label", `${item.name}: ${t("Lisans metni")}`);
      button.onclick = () => openLicenseText(item.text);
      row.append(button);
    }
    return row;
  })];
  $("#license-list").replaceChildren(el("h1", t("Kaynaklar ve lisanslar")),
    ...part(t("İçerik"), data.content), ...part(t("Yazılım"), data.software),
    el("p", t("İşletim sistemi ve üzerindeki programlar Debian ve Raspberry Pi OS paketleridir. Her birinin lisansı cihazda /usr/share/doc klasöründedir.")));
}

async function openLicenseText(file) {
  try {
    const res = await fetch("lisans/" + file);
    if (!res.ok) throw new Error(res.status);
    $("#license-text pre").textContent = await res.text();
  } catch { notice(t("Lisans metni açılamadı."), 5000); return; }
  $("#license-list").hidden = true;
  $("#license-text").hidden = false;
  $("#view-licenses").scrollTop = 0;
}
$("#license-back").onclick = () => { $("#license-text").hidden = true; $("#license-list").hidden = false; };

// --- Yapay zekâ ---
let asking = null; // sürmekte olan yanıtın durdurucusu

function askState(text) {
  $("#ask-state").textContent = text;
  $("#ask-state").hidden = !text;
}

function showSources(sources) {
  $("#answer-sources").hidden = false;
  $("#answer-sources ul").replaceChildren(...sources.map((source) => {
    const li = document.createElement("li");
    const link = document.createElement("a");
    link.textContent = source.title;
    link.href = "#kiwix?" + new URLSearchParams({ madde: source.path });
    const quote = el("p");
    let rest = source.text;
    // Soruya en yakın cümleler vurgulanır; gerisi olduğu gibi kalır.
    for (const part of [...source.marks].sort((a, b) => source.text.indexOf(a) - source.text.indexOf(b))) {
      const at = rest.indexOf(part);
      if (at < 0) continue;
      quote.append(rest.slice(0, at), el("mark", part));
      rest = rest.slice(at + part.length);
    }
    quote.append(rest);
    li.append(link, quote);
    return li;
  }));
}

const EMERGENCY = t("Hayati tehlike varsa 112'yi ara.");

const ASK_EVENTS = {
  guide: (e) => {
    askState("");
    $("#answer-guide").hidden = false;
    $("#answer-guide .draft").hidden = e.approved;
    $("#answer-guide .kaynakli").hidden = e.status !== "kaynak";
    $("#answer-guide div").replaceChildren(...e.entries.map((entry) => {
      const box = el("details");
      box.open = e.entries.length === 1;
      box.append(el("summary", entry.title), ...guideBody(entry));
      return box;
    }));
  },
  sources: (e) => {
    showSources(e.sources);
    $("#ask-critical").hidden = !e.critical;
    askState(e.critical ? "" : t("Özet hazırlanıyor, bir dakikadan uzun sürebilir. Beklerken işaretli cümlelere bakabilirsin."));
  },
  text: (e) => { askState(t("Özet aşağıda, kaynakların altında.")); $("#answer-box").hidden = false; $("#answer").textContent += e.text; },
  check: (e) => {
    $("#answer-check").hidden = false;
    $("#answer-check").textContent = t("Dikkat: özetteki {n} sayısı kaynakta yazmıyor. Yukarıdaki metne güven.", { n: e.numbers.join(", ") });
  },
  none: (e) => askState(t("Kütüphanede bu konuda bir şey bulunamadı. Soruyu başka sözcüklerle dene.") + (e.critical ? ` ${EMERGENCY}` : "")),
  error: (e) => askState(t(e.text) + (e.critical ? ` ${EMERGENCY}` : "")),
  done: (e) => askState(e.critical ? "" : $("#answer").textContent ? t("Özet aşağıda, kaynakların altında.") : t("Yanıt üretilemedi.")),
};

$("#ask").onsubmit = async (e) => {
  e.preventDefault();
  if (asking) { asking.abort(); return; }
  const question = e.target.question.value.trim();
  if (question.length < 2) return;
  const button = $("#ask button");
  asking = new AbortController();
  button.textContent = t("Durdur");
  $("#answer").textContent = "";
  $("#answer-box").hidden = true;
  $("#answer-check").hidden = true;
  $("#answer-sources").hidden = true;
  $("#answer-guide").hidden = true;
  $("#ask-critical").hidden = true;
  askState(t("Kütüphanede aranıyor…"));
  try {
    const res = await fetch("/api/ask", {
      method: "POST", signal: asking.signal,
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question, dil: Dil.lang }),
    });
    if (!res.ok) throw new Error((await res.json()).detail);
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      const lines = (buffer + value).split("\n");
      buffer = lines.pop();
      for (const line of lines) { const event = JSON.parse(line); ASK_EVENTS[event.type](event); }
    }
  } catch (error) {
    askState(error.name === "AbortError" ? t("Durduruldu.") : typeof error.message === "string" && error.message.startsWith("Yapay") ? t(error.message) : t("Yapay zekâya ulaşılamadı."));
  }
  asking = null;
  button.textContent = t("Sor");
};

// --- Pil ve sistem ---
const SOURCE = (b) => (b.plugged ? t("Şarja takılı") : t("Pil"));
let wasCritical = false;

function renderStatus(status) {
  // Güncelleme ya da geri dönüşten sonra panel yeni sürümle açılır: ekran da yeni dosyaları yüklesin.
  if (shownVersion && status.surum && status.surum !== shownVersion) { location.reload(); return; }
  shownVersion = status.surum;
  const b = status.battery;
  const known = b.percent !== undefined;
  $("#battery").hidden = Boolean(b.absent); // masaüstü bilgisayarda pil yok
  $("#battery-text").textContent = known && b.available ? `${b.plugged ? "⚡ " : ""}${Dil.percent(b.percent)}` : t("Pil ?");
  $("#battery-fill").style.width = (known ? b.percent : 0) + "%";
  $("#battery").classList.toggle("low", b.level === "warning" || b.level === "critical");
  $("#net").hidden = !status.hotspot;
  $("#hotspot").setAttribute("aria-checked", status.hotspot);

  if (b.level === "warning" && $("#notice").hidden) notice(t("Pil azaldı. Şarja tak veya pilleri değiştir."), 8000);

  const critical = b.level === "critical" && !status.powered_off;
  if (critical) {
    $("#countdown").textContent = t("{n} saniye sonra kapanacak", { n: b.countdown });
    if (!wasCritical) saveNote();
    if (!$("#critical").open) $("#critical").showModal();
  } else if ($("#critical").open) $("#critical").close();
  wasCritical = critical;
  if (status.powered_off && !$("#off").open && !offDismissed) $("#off").showModal();
  if (!status.powered_off) offDismissed = false;

  const rows = known ? [
    [t("Doluluk"), Dil.percent(b.percent)],
    [t("Kalan süre"), b.hours_left === null ? "–" : t("yaklaşık {n} saat", { n: b.hours_left.toLocaleString(locale) })],
    [t("Kaynak"), SOURCE(b)],
    [b.plugged ? t("Şarj gücü") : t("Tüketim"), `${b.watts.toLocaleString(locale)} W`],
    [t("Gerilim"), b.cell_voltage ? t("{a} V (hücre {b} V)", { a: b.voltage.toLocaleString(locale), b: b.cell_voltage.toLocaleString(locale) }) : `${b.voltage.toLocaleString(locale)} V`],
  ] : b.absent ? [[t("Kaynak"), t("Priz")]] : [[t("Pil"), t("Okunamıyor")]];
  if (b.uneven) rows.push([t("Uyarı"), t("Pillerin gerilimi farklı. Dördünü birlikte, aynı tür pille değiştir.")]);
  const pairs = (list) => list.flatMap(([k, v]) => [el("dt", k), el("dd", v)]);
  $("#battery-details").replaceChildren(...pairs(rows));

  const net = status.network;
  $("#network").hidden = !net;
  if (net) $("#network").replaceChildren(...pairs([[t("Ağ adı"), net.ad], [t("Parola"), net.parola], [t("Adres"), "http://10.42.0.1"]]));
  const slider = $("#brightness input");
  $("#brightness").hidden = status.brightness === null;
  if (document.activeElement !== slider) slider.value = status.brightness;

  $("#dev").hidden = !status.simulated;
  if (known && document.activeElement !== $("#dev-percent")) $("#dev-percent").value = b.percent;
  if (known) $("#dev-plugged").checked = b.plugged;
}

let offDismissed = false;
$("#off button").onclick = () => { offDismissed = true; $("#off").close(); };
$("#critical").addEventListener("cancel", (e) => e.preventDefault());

async function refresh() {
  try { renderStatus(await api("status")); }
  catch { $("#battery-text").textContent = t("Bağlantı yok"); }
}

$("#battery").onclick = () => { location.hash = "system"; };
$("#hotspot").onclick = async () => {
  const enabled = $("#hotspot").getAttribute("aria-checked") !== "true";
  if (!enabled && remote && !await ask(t("Wi-Fi ağı kapanırsa bu telefonun cihazla bağlantısı da kesilir. Ağ, cihaz yeniden açılınca geri gelir. Kapatılsın mı?"), t("Kapat"))) return;
  try { await api("hotspot", "POST", { enabled }); }
  catch { notice(t("Telefon erişimi değiştirilemedi."), 5000); }
  refresh();
};
$("#brightness input").onchange = async (e) => {
  e.target.blur();
  try { await api("brightness", "POST", { percent: Number(e.target.value) }); } catch { notice(t("Parlaklık değiştirilemedi."), 5000); }
  refresh();
};
$("#poweroff").onclick = async () => {
  if (!await ask(t("Cihaz kapatılsın mı?"), english ? "Shut down" : "Kapat")) return;
  try { await api("poweroff", "POST"); } catch { notice(t("Cihaz kapatılamadı."), 5000); }
  refresh();
};

// --- Yedekleme ---
const counts = (b) => t("{a} not, {b} nokta", { a: b.notes, b: b.points });

async function stick(working, path, body) {
  const buttons = [$("#backup"), $("#restore"), $("#kayit-aktar"), $("#guncelleme-usb"), $("#guncelleme-kopyala")];
  for (const button of buttons) button.disabled = true;
  notice(working, 0, true);
  try {
    const result = await api(path, "POST", body);
    notice("");
    return result;
  } catch (error) {
    notice(t(error.detail ?? "USB bellek kullanılamadı") + ".", 8000);
    return null;
  } finally {
    for (const button of buttons) button.disabled = false;
  }
}

$("#backup").onclick = async () => {
  const done = await stick(t("Yedekleniyor, belleği çıkarma."), "backup");
  if (done) notice(t("Yedeklendi: {n}. Belleği çıkarabilirsin.", { n: counts(done) }), 10000, true);
};
$("#restore").onclick = async () => {
  const items = await stick(t("Bellek okunuyor."), "backup/list");
  if (!items) return;
  $("#backups-empty").hidden = items.length > 0;
  $("#backups ul").replaceChildren(...items.map((item) => {
    const li = el("li");
    const button = el("button", item.broken ? t("Bozuk dosya")
      : new Date(item.created * 1000).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" }));
    button.append(el("small", item.broken ? item.file : counts(item)));
    button.disabled = Boolean(item.broken);
    button.onclick = async () => {
      $("#backups").close();
      const added = await stick(t("Geri yükleniyor, belleği çıkarma."), "backup/restore", { file: item.file });
      if (!added) return;
      notice(added.notes + added.points ? t("Eklendi: {n}. Belleği çıkarabilirsin.", { n: counts(added) }) : t("Yedektekilerin hepsi cihazda zaten var."), 10000, true);
    };
    li.append(button);
    return li;
  }));
  $("#backups").showModal();
};
$("#backups-close").onclick = () => $("#backups").close();

// --- Güncelleme ---
let shownVersion = null;
let updateTimer;
let updateState = null;
// Root servisi başlatıldı ama durumunu henüz yazmadı: ekran yeni iş görünene kadar (en çok 30 sn) izler.
// Cihazın saati telefonunkinden farklı olabilir: yalnız iş damgasının değişmesine bakılır.
let jobAsked = null;
const recent = (job) => Date.now() / 1000 - job.zaman < 600;

function renderUpdate(s) {
  updateState = s;
  $("#guncelleme-surum").textContent = t("Kurulu sürüm: {n}", { n: s.surum });
  const found = s.bulunan;
  $("#guncelleme-bulunan").hidden = !found;
  if (found) {
    $("#guncelleme-baslik").textContent = t("Yeni sürüm: {n}", { n: found.surum }) + " · " + t("{n} MB", { n: Math.max(1, Math.round(found.boyut / 1e6)).toLocaleString(locale) });
    $("#guncelleme-notlar").textContent = (english && found.notlar.en) || found.notlar.tr;
    $("#guncelleme-eksik").hidden = !found.eksik_paket.length;
    $("#guncelleme-kur").textContent = found.kaynak === "internet" ? t("İndir") : t("Kur");
  }
  const job = s.is && recent(s.is) ? s.is : null;
  if (jobAsked && ((s.is?.zaman ?? null) !== jobAsked.before || Date.now() - jobAsked.at > 30000)) jobAsked = null;
  const running = Boolean(s.indirme) || job?.durum === "suruyor" || Boolean(jobAsked);
  let text = "";
  if (s.indirme) text = t("İndiriliyor: {n}", { n: Dil.percent(Math.floor(100 * s.indirme.inen / s.indirme.boyut)) });
  else if (job?.durum === "suruyor") text = t(job.ileti) + "…";
  else if (s.indirme_hatasi) text = t(s.indirme_hatasi) + ".";
  else if (job?.durum === "hata") text = t(job.ileti) + ".";
  else if (job?.durum === "bitti" && job.is === "uygula") text = t("Güncellendi: {n}", { n: job.surum });
  else if (job?.durum === "bitti" && job.is !== "guvenlik") text = t(job.ileti) + (job.surum ? ": " + job.surum : "");
  $("#guncelleme-is").textContent = text;
  $("#guncelleme-is").hidden = !text;
  $("#guncelleme-is").classList.toggle("hata", job?.durum === "hata" || Boolean(s.indirme_hatasi && !s.indirme));
  const tools = s.araclar ?? [];
  $("#guncelleme-araclar").hidden = !tools.length;
  $("#guncelleme-araclar-liste").replaceChildren(...tools.map((a) =>
    el("li", (english ? a.ad_en : a.ad) + ": " + (a.simdi ? a.simdi + " → " : "") + a.yeni)));
  $("#guncelleme-denetle").hidden = !s.internet;
  $("#guncelleme-kopyala").hidden = !s.kopya;
  $("#guncelleme-geri").hidden = !s.onceki;
  $("#guncelleme-geri").textContent = t("{n} sürümüne dön", { n: s.onceki ?? "" });
  for (const id of ["#guncelleme-kur", "#guncelleme-vazgec", "#guncelleme-denetle", "#guncelleme-usb", "#guncelleme-kopyala", "#guncelleme-geri", "#guncelleme-araclar-kur", "#guvenlik"]) $(id).disabled = running;
  $("#guvenlik").setAttribute("aria-checked", s.guvenlik);
  $("#yeniden-baslat").hidden = !s.yeniden_baslat;
  clearTimeout(updateTimer);
  if (running && location.hash === "#system") updateTimer = setTimeout(loadUpdate, 1000);
}

async function loadUpdate() {
  clearTimeout(updateTimer);
  try { renderUpdate(await api("guncelleme")); }
  catch { if (location.hash === "#system") updateTimer = setTimeout(loadUpdate, 2000); } // panel yeniden başlıyor olabilir
}

async function updateAction(path, method = "POST", body) {
  const starts = ["guncelleme/kur", "guncelleme/geri", "guncelleme/araclar", "guncelleme/guvenlik"].includes(path);
  try {
    const before = updateState?.is?.zaman ?? null;
    const s = await api(path, method, body) ?? await api("guncelleme");
    if (starts) jobAsked = { before, at: Date.now() };
    renderUpdate(s);
  }
  catch (error) { notice(t(error.detail ?? "Cihaz bu işlemi yapamadı") + ".", 8000); loadUpdate(); }
}

$("#guncelleme-denetle").onclick = async () => {
  notice(t("Denetleniyor."), 0, true);
  try {
    const s = await api("guncelleme/denetle", "POST");
    notice(s.guncel ? t("Cihaz güncel.") : "", 5000, true);
    renderUpdate(s);
  } catch (error) { notice(t(error.detail ?? "Cihaz bu işlemi yapamadı") + ".", 8000); }
};
$("#guncelleme-usb").onclick = async () => {
  const s = await stick(t("Bellek okunuyor, çıkarma."), "guncelleme/usb");
  if (s) renderUpdate(s);
};
$("#guncelleme-kopyala").onclick = async () => {
  const done = await stick(t("Kopyalanıyor, belleği çıkarma."), "guncelleme/usb-kopyala");
  if (done) notice(t("Kopyalandı: {n}. Belleği çıkarabilirsin.", { n: done.dosya }), 10000, true);
};
$("#guncelleme-kur").onclick = async () => {
  const found = updateState?.bulunan;
  if (!found) return;
  if (found.kaynak === "internet") return updateAction("guncelleme/indir");
  if (!await ask(t("{n} sürümü kurulsun mu? Panel birkaç saniye kapanıp yeniden açılır.", { n: found.surum }), t("Kur"))) return;
  updateAction("guncelleme/kur");
};
$("#guncelleme-vazgec").onclick = () => updateAction("guncelleme/bulunan", "DELETE");
$("#guncelleme-geri").onclick = async () => {
  if (!await ask(t("Önceki sürüme ({n}) dönülsün mü?", { n: updateState.onceki }), t("Dön"))) return;
  updateAction("guncelleme/geri");
};
$("#guncelleme-araclar-kur").onclick = async () => {
  if (!await ask(t("Araçlar güncellensin mi? Büyük araçlarda indirme uzun sürebilir."), t("Güncelle"))) return;
  updateAction("guncelleme/araclar");
};
$("#guvenlik").onclick = async () => {
  await updateAction("guncelleme/guvenlik", "POST", { acik: $("#guvenlik").getAttribute("aria-checked") !== "true" });
  setTimeout(loadUpdate, 800);
};

const devBattery = async (body) => {
  try { await api("dev/battery", "POST", body); } catch { notice(t("Sahte pil ayarlanamadı."), 5000); }
  refresh();
};
$("#dev-percent").onchange = (e) => { e.target.blur(); devBattery({ percent: Number(e.target.value) }); };
$("#dev-plugged").onchange = (e) => devBattery({ plugged: e.target.checked });

// --- Telefondan yönetim (yönetici parolası) ---
async function loadAdmin() {
  try {
    const s = await api("yonetici");
    $("#yonetim-durum").textContent = s.acik
      ? t("Açık. Cihazın Wi-Fi ağına bağlanan telefon, ana ekrandaki “Yönetici girişi” ile bu paneli açabilir.")
      : s.ekran ? t("Kapalı. Parola belirlersen cihazı telefondan da yönetebilirsin.") : t("Kapalı. Bu cihazın ekranı yok: yönetmek için parola belirle.");
  } catch { $("#yonetim-durum").textContent = t("Yönetim ayarı okunamadı."); }
}
$("#yonetim-form").onsubmit = async (e) => {
  e.preventDefault();
  try {
    await api("yonetici/parola", "POST", { parola: $("#yonetim-parola").value });
    $("#yonetim-parola").value = "";
    notice(t("Yönetici parolası kaydedildi. Açık yönetici girişleri kapandı."), 5000, true);
  } catch { notice(t("Parola kaydedilemedi. En az 8 karakter olmalı."), 5000); }
  loadAdmin();
};
$("#yonetici-gir").onclick = () => { $("#yonetici-hata").hidden = true; $("#yonetici-pencere").showModal(); $("#yonetici-parola").focus(); };
$("#yonetici-vazgec").onclick = () => $("#yonetici-pencere").close();
$("#yonetici-form").onsubmit = async (e) => {
  e.preventDefault();
  try {
    await api("yonetici/giris", "POST", { parola: $("#yonetici-parola").value });
    location.reload();
  } catch (error) {
    $("#yonetici-hata").textContent = error.detail ? t(error.detail) : t("Giriş yapılamadı.");
    $("#yonetici-hata").hidden = false;
  }
};
$("#yonetici-cik").onclick = async () => {
  try { await api("yonetici/cikis", "POST"); } catch { /* çerez yine silinir */ }
  location.hash = "";
  location.reload();
};

// --- Hava ve sarsıntı (acil/olcum.py) ---
let olcumTimer, havaGun = 1;
const num = (v, digits = 1) => (v == null ? "–" : v.toLocaleString(locale, { maximumFractionDigits: digits, minimumFractionDigits: digits }));
const when = (s, withDate = true) => new Date(s * 1000).toLocaleString(locale, withDate ? { dateStyle: "short", timeStyle: "short" } : { timeStyle: "short" });
const SVG = "http://www.w3.org/2000/svg";
function svg(tag, attrs) {
  const node = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  return node;
}
// Tek değişkenli çizgi grafik: en düşük ve en yüksek değer ile başlangıç ve bitiş zamanı yazılı.
function lineChart(points, title, unit, digits = 1) {
  const box = el("figure", "", "grafik");
  const values = points.filter((p) => p[1] != null);
  box.append(el("figcaption", title));
  if (values.length < 2) { box.append(el("small", t("Henüz yeterli ölçüm yok."))); return box; }
  const W = 600, H = 140, P = 6;
  const xs = values.map((p) => p[0]), ys = values.map((p) => p[1]);
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)], [lo, hi] = [Math.min(...ys), Math.max(...ys)];
  const span = hi - lo || 1;
  const d = values.map((p, i) => `${i ? "L" : "M"}${(P + (p[0] - x0) / (x1 - x0 || 1) * (W - 2 * P)).toFixed(1)},${(H - P - (p[1] - lo) / span * (H - 2 * P)).toFixed(1)}`).join("");
  const chart = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `${title}: ${num(lo, digits)}–${num(hi, digits)} ${unit}`, preserveAspectRatio: "none" });
  chart.append(svg("path", { d, fill: "none", stroke: "var(--accent)", "stroke-width": 2, "vector-effect": "non-scaling-stroke" }));
  box.append(chart, el("small", `${when(x0)} – ${when(x1)} · ${t("en düşük")} ${num(lo, digits)} ${unit}, ${t("en yüksek")} ${num(hi, digits)} ${unit}`));
  return box;
}

async function showHava() {
  let s;
  try { s = await api("hava?gun=" + havaGun); } catch { notice(t("Hava ölçümleri okunamadı."), 5000); return; }
  const now = s.anlik ?? s.son ?? {};
  const rows = [[t("Sıcaklık"), now.sicaklik, "°C", 1], [t("Nem"), now.nem, "%", 0], [t("Basınç"), now.basinc, "hPa", 1], ["PM2.5", now.pm25, "µg/m³", 0], ["PM10", now.pm10, "µg/m³", 0]]
    .filter((r) => r[1] != null);
  if (s.kalite) rows.push([t("Hava kalitesi (24 saat)"), t(s.kalite), "", null]);
  if (s.basinc_3s != null) rows.push([t("Basınç, son 3 saat"), (s.basinc_3s > 0 ? "+" : "") + num(s.basinc_3s), "hPa", null]);
  $("#hava-simdi").replaceChildren(...rows.flatMap(([k, v, u, d]) => [el("dt", k), el("dd", d == null ? `${v} ${u}`.trim() : `${num(v, d)} ${u}`)]));
  $("#hava-uyari").hidden = !s.uyari;
  $("#hava-uyari").textContent = t("Basınç son 3 saatte {n} hPa düştü: hava bozabilir, fırtına ve kuvvetli yağış olabilir.", { n: num(-s.basinc_3s) });
  const series = (key) => s.seri.map((r) => [r.zaman, r[key]]);
  const charts = [lineChart(series("sicaklik"), t("Sıcaklık"), "°C"), lineChart(series("nem"), t("Nem"), "%", 0), lineChart(series("basinc"), t("Basınç"), "hPa")];
  if (s.seri.some((r) => r.pm25 != null)) charts.push(lineChart(series("pm25"), "PM2.5", "µg/m³", 0));
  $("#hava-grafik").replaceChildren(...charts);
  const found = [s.sensor.hava, s.sensor.toz].filter(Boolean);
  $("#hava-sensor").textContent = found.length ? t("Sensör: {n}", { n: found.join(", ") }) : t("Sensör bulunamadı. BME280 ya da toz sensörünü takınca bir dakika içinde bulunur.");
}
$("#hava-aralik").onclick = (e) => {
  const gun = Number(e.target.dataset?.gun);
  if (!gun) return;
  havaGun = gun;
  for (const b of $("#hava-aralik").children) b.setAttribute("aria-pressed", String(b === e.target));
  showHava();
};

const SIDDET = ["", "Hissedilmez", "Zayıf", "Zayıf", "Hafif", "Orta", "Güçlü", "Çok güçlü", "Şiddetli", "Şiddetli", "Yıkıcı"];
async function showSarsinti() {
  let s;
  try { s = await api("sarsinti"); } catch { notice(t("Sarsıntı kayıtları okunamadı."), 5000); return; }
  $("#sarsinti-sensor").textContent = s.sensor ? t("Sensör: {n}", { n: s.sensor }) : t("İvmeölçer bulunamadı. ADXL345, ADXL355 ya da MPU6050 takınca bir dakika içinde bulunur.");
  $("#sarsinti-deneme").hidden = !s.deneme;
  $("#sarsinti-temizle").hidden = !s.olaylar.length;
  $("#sarsinti-bos").hidden = s.olaylar.length > 0;
  $("#sarsinti-liste").replaceChildren(...s.olaylar.map((o) => {
    const button = el("button", "");
    button.append(el("b", `${when(o.baslangic)} · ${t(SIDDET[o.siddet])} (${o.siddet})`),
      el("small", t("{s} sn, en yüksek ivme {a} m/s² ({g} g)", { s: num(o.sure), a: num(o.tepe, 2), g: num(o.tepe / 9.80665, 3) })));
    button.onclick = () => showWave(o.id);
    return el("li", "").appendChild(button).parentNode;
  }));
}
async function showWave(id) {
  let o;
  try { o = await api("sarsinti/" + id); } catch { return; }
  const w = o.dalga, points = w.deger.map((v, i) => [o.baslangic - w.once + i * w.aralik, v]);
  $("#sarsinti-dalga").replaceChildren(lineChart(points, t("Sarsıntı: {z}", { z: when(o.baslangic) }), "m/s²", 2));
  $("#sarsinti-dalga").hidden = false;
  $("#sarsinti-dalga").scrollIntoView({ block: "nearest" });
}
$("#sarsinti-temizle").onclick = async () => {
  if (!(await ask(t("Bütün sarsıntı kayıtları silinsin mi?"), t("Sil")))) return;
  try { await api("sarsinti", "DELETE"); $("#sarsinti-dalga").hidden = true; showSarsinti(); }
  catch { notice(t("Kayıtlar silinemedi."), 5000); }
};
$("#sarsinti-deneme").onclick = async () => { await api("sarsinti/deneme", "POST"); notice(t("Sahte sarsıntı başladı; birkaç saniye sonra listede görünür."), 6000, true); };

// --- Kablolu ağdan erişim ---
function renderWired(s) {
  $("#kablolu").setAttribute("aria-checked", String(s.acik));
  const where = s.adresler.map((a) => "http://" + a).concat(s.acik ? ["http://" + s.ad] : []);
  $("#kablolu-adres").hidden = !s.acik;
  $("#kablolu-adres").textContent = s.adresler.length ? t("Adres: {n}", { n: where.join(", ") }) : t("Kablo takılı değil.");
}
async function loadWired() {
  try { renderWired(await api("kablolu")); } catch { /* eski sürüm ya da geçici hata: anahtar olduğu gibi kalır */ }
}
$("#kablolu").onclick = async () => {
  const on = $("#kablolu").getAttribute("aria-checked") !== "true";
  // Telefondan, kablolu ağ üzerinden yöneten kişi kapatınca kendi bağlantısını da keser.
  if (!on && remote && !location.hostname.startsWith("10.42.") && !(await ask(t("Bu cihaza kablolu ağdan bağlıysan bağlantın kesilir. Kapatılsın mı?"), t("Erişimi kapat")))) return;
  try { renderWired(await api("kablolu", "POST", { enabled: on })); }
  catch (error) { notice(t(error.detail ?? "Cihaz bu işlemi yapamadı") + ".", 8000); }
};

// --- İçerik: ekleme ve çıkarma kurulum ekranında (8070), yeni sürüm ve USB belleğe kopyalama burada ---
const gb = (n) => n < 1e9 ? t("{n} MB", { n: Math.max(1, Math.round(n / 1e6)).toLocaleString(locale) })
  : t("{n} GB", { n: (n / 1e9).toLocaleString(locale, { maximumFractionDigits: n < 1e10 ? 1 : 0 }) });
let contentTimer, contentFound = [];

function renderContent(s) {
  $("#icerik-ozet").textContent = t("{n} içerik, {a}.", { n: s.kurulu.length, a: gb(s.boyut) }) + (s.bos == null ? "" : " " + t("Boş yer: {n}.", { n: gb(s.bos) }));
  $("#icerik-liste").replaceChildren(...s.kurulu.map((r) => el("li", `${english && r.ad_en ? r.ad_en : r.ad} · ${gb(r.boyut)}`)));
  contentFound = s.yeni;
  $("#icerik-yeni").hidden = !s.yeni.length;
  $("#icerik-yeni-liste").replaceChildren(...s.yeni.map((r) => el("li", `${english && r.ad_en ? r.ad_en : r.ad}: ${r.eski ?? "?"} → ${r.yeni} · ${gb(r.boyut)}`)));
  const k = s.kopya, copying = k.durum === "suruyor";
  $("#icerik-kopya").hidden = k.durum === "bos";
  $("#icerik-kopya").classList.toggle("hata", k.durum === "hata");
  $("#icerik-kopya").textContent = copying ? t("USB belleğe kopyalanıyor: {a} / {b}. Belleği çıkarma.", { a: gb(k.inen), b: gb(k.boyut) })
    : k.durum === "bitti" ? t("İçerik USB belleğe kopyalandı. Belleği çıkarabilirsin; başka bir cihaz “USB bellekten ekle” ile alır.")
    : t(k.hata ?? "USB bellek kullanılamadı") + ".";
  for (const id of ["#icerik-ekle", "#icerik-usb", "#icerik-kopyala", "#icerik-guncelle"]) $(id).disabled = copying;
  $("#icerik-kopyala").disabled ||= !s.kurulu.length;
  $("#icerik-denetle").disabled = !s.kurulu.length;
  clearTimeout(contentTimer);
  if (copying && location.hash === "#system") contentTimer = setTimeout(loadContent, 1000);
}

async function loadContent() {
  try { renderContent(await api("icerik")); }
  catch { $("#icerik-ozet").textContent = t("İçerik bilgisi okunamadı."); }
}

// Kurulum ekranı kök servisi olarak açılır; dinlemeye başlayınca oraya geçilir. Telefondan da aynı adres, 8070 kapısıyla.
async function openContentScreen(path, body, page = "") {
  notice(t("İçerik ekranı açılıyor."), 0, true);
  try {
    const { kod, port } = await api(path, "POST", body);
    for (let i = 0; i < 60; i++) {
      if ((await api("icerik")).acik) {
        location.href = `${location.protocol}//${location.hostname}:${port}/?kod=${kod}${page}`;
        return;
      }
      await new Promise((r) => setTimeout(r, 500));
    }
    notice(t("İçerik ekranı açılamadı.") , 8000);
  } catch (error) { notice(t(error.detail ?? "Cihaz bu işlemi yapamadı") + ".", 8000); }
}
$("#icerik-ekle").onclick = () => openContentScreen("icerik/ac", { usb: false });
$("#icerik-usb").onclick = () => openContentScreen("icerik/ac", { usb: true });
$("#icerik-guncelle").onclick = () => openContentScreen("icerik/guncelle", { ids: contentFound.map((r) => r.id) }, "#ozet");
$("#icerik-denetle").onclick = async () => {
  notice(t("Denetleniyor."), 0, true);
  try {
    const { yeni } = await api("icerik/denetle", "POST");
    notice(yeni.length ? "" : t("İçerik güncel."), 5000, true);
    loadContent();
  } catch (error) { notice(t(error.detail ?? "Cihaz bu işlemi yapamadı") + ".", 8000); }
};
$("#icerik-kopyala").onclick = async () => {
  try { renderContent({ ...(await api("icerik")), kopya: await api("icerik/usb-kopyala", "POST") }); }
  catch (error) { notice(t(error.detail ?? "USB bellek kullanılamadı") + ".", 8000); }
};

// --- Başlangıç ---
$("#home").onclick = () => { location.hash = ""; };
$("#kiwix-retry").onclick = () => openKiwix();
$("#search").onsubmit = (e) => {
  e.preventDefault();
  const q = e.target.q.value.trim();
  if (q) location.hash = "kiwix?" + new URLSearchParams({ q });
};
function tick() {
  $("#clock").textContent = new Date().toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit" });
}

async function start() {
  try { services = await api("services"); }
  catch { notice(t("Panel servisine ulaşılamıyor. Yeniden deneniyor.")); setTimeout(start, 2000); return; }
  notice("");
  if (Dil.start(services.dil)) return; // kurulumun dili başkaysa sayfa o dille yeniden açılır
  guest = services.guest;
  remote = Boolean(services.uzak);
  $("#yonetici-cik").hidden = !services.yonetici;
  if (guest) api("yonetici/durum").then((s) => { $("#yonetici-gir").hidden = !s.acik; }, () => {});
  $("nav a[href='#guide']").hidden = !services.guide;
  $("#locate").hidden = !services.gps;
  $("#tools-link").hidden = !services.araclar.length;
  $("#kayit-link").hidden = !services.kayit;
  $("#pano-link").hidden = !services.pano;
  $("#hava-link").hidden = !services.hava;
  $("#sarsinti-link").hidden = !services.sarsinti;
  $("#sohbet-link").hidden = !services.sohbet;
  if (guest) for (const item of document.querySelectorAll("[data-private]")) item.hidden = true;
  else { refresh(); setInterval(refresh, 2000); }
  addEventListener("hashchange", route);
  route();
}
$("#lang").textContent = english ? "Türkçe" : "English";
$("#lang").lang = english ? "tr" : "en";
$("#lang").onclick = async () => { await saveNote(); Dil.set(english ? "tr" : "en"); };
tick();
setInterval(tick, 5000);
start();
