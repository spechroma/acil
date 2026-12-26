import { EN } from "./metin.js";

const $ = (s) => document.querySelector(s);
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const KEY = "acil-kurulum";
const CONTINENTS = ["avrupa", "asya", "afrika", "kuzey-amerika", "guney-amerika", "okyanusya", "antarktika"];
let catalog, byId, pick, problem = "", timer;
let adminPassword = ""; // tarayıcıda saklanmaz, yalnız kurulum isteğiyle gider

// --- Dil ---
const english = () => pick?.dil === "en";
// Metinler kodda Türkçe durur, İngilizceleri metin.js içindedir.
const t = (text, values = {}) => (english() ? EN[text] ?? text : text).replace(/\{(\w+)\}/g, (_, k) => values[k]);
const tx = (o, field = "ad") => (english() && o[field + "_en"]) || o[field];
const number = (v, digits = 0) => v.toLocaleString(english() ? "en" : "tr", { maximumFractionDigits: digits });
const gb = (n) => (n >= 1e9 ? `${number(n / 1e9, n < 1e10 ? 1 : 0)} GB` : `${number(n / 1e6)} MB`);
// Sunucunun bilinen hataları çevrilir; bilinmeyen hata İngilizce ekranda genel bir cümle olur.
const told = (text) => (!english() || EN[text] ? t(text) : t("İşlem yapılamadı."));

// Uzaktan kurulumda (SSH ile başlatılan Pi) her istek SSH'de yazan kodu taşır.
const CODE = "acil-kurulum-kodu";
const code = () => { try { return sessionStorage.getItem(CODE) ?? ""; } catch { return ""; } };
// Panel içerik ekranını kodla açar (?kod=...): kod saklanır, adresten silinir.
{
  const given = new URLSearchParams(location.search).get("kod");
  if (given) { try { sessionStorage.setItem(CODE, given); } catch { /* gizli pencere */ } history.replaceState(null, "", location.pathname + location.hash); }
}
const contentOnly = () => catalog?.kip === "icerik";
async function api(path, body) {
  const headers = { "x-kurulum-kodu": code(), ...(body === undefined ? {} : { "content-type": "application/json" }) };
  const answer = await fetch("/api/" + path, body === undefined ? { headers } : { method: "POST", headers, body: JSON.stringify(body) });
  const data = await answer.json().catch(() => ({}));
  if (answer.status === 401 || answer.status === 429) throw Object.assign(new Error(told(data.detail ?? "")), { kod: true });
  if (!answer.ok) throw new Error(typeof data.detail === "string" ? told(data.detail) : t("İşlem yapılamadı."));
  return data;
}
function askCode(error) {
  const wrong = Boolean(code()) && error;
  $("#page").innerHTML = `<h1>${t("Kurulum kodu")}</h1><p>${t("Kurulumu başlattığın SSH ekranında yazan kodu gir.")}</p>
    <form id="kod-form" class="fields"><div><label class="field" for="kod">${t("Kod")}</label><input id="kod" inputmode="numeric" autocomplete="off" maxlength="12" required></div></form>
    <div class="actions"><button id="kod-gir" class="primary" form="kod-form">${t("Devam et")}</button></div>${wrong ? `<p class="alert">${esc(error.message)}</p>` : ""}`;
  $("#kod-form").onsubmit = (e) => { e.preventDefault(); try { sessionStorage.setItem(CODE, $("#kod").value.trim()); } catch { /* gizli pencere */ } location.reload(); };
  $("#kod").focus();
}

// --- Seçimler ---
const suits = (i) => catalog.gruplar.find((g) => g.id === i.grup)?.oneri?.includes("acil") ?? true;
// Önerilen paket 1 GB bellekli karta sığar: yapay zekâ modeli ayrıca, cihaza uyuyorsa önerilir.
const advised = () => [...catalog.icerik.filter((i) => i.onerilen && i.adim !== "model" && suits(i)).map((i) => i.id), "ulke-TR"];
// Cihaz biliniyorsa ona uyan en iyi model (katalog sırası), bilinmiyorsa yok.
const bestModel = () => (pick && device() ? catalog.icerik.find((i) => i.adim === "model" && !i.yakinda && !unfit(i)) : null);
let quickAI = true; // karşılama sayfasındaki "Yapay zekâ da kur" kutusu
function recommended() {
  const model = quickAI ? bestModel() : null;
  return {
    dil: pick?.dil ?? (navigator.language.startsWith("tr") ? "tr" : "en"), il: pick?.il ?? "",
    yetenek: catalog.yetenekler.filter((y) => y.onerilen && (y.id !== "model" || model)).map((y) => y.id),
    icerik: [...advised(), ...(model ? [model.id] : [])], moduller: [],
    cihaz: pick?.cihaz ?? "", ozel: pick?.ozel ?? null, ram: pick?.ram ?? 0, isletim: "", sistem: Object.fromEntries(catalog.sistem.map((s) => [s.id, s.acik])),
  };
}
function load() {
  const base = recommended(), old = catalog.secim;
  if (old) {
    Object.assign(base, { dil: old.dil ?? base.dil, icerik: old.icerik ?? base.icerik, il: old.il ?? "", moduller: old.moduller ?? [], sistem: { ...base.sistem, ...old.sistem } });
    if (old.icerik?.some((i) => i.startsWith("yer-"))) base.icerik = [...base.icerik, "harita-yerler"];
    base.yetenek = catalog.yetenekler.map((y) => y.id).filter((y) => base.icerik.some((i) => byId[i]?.adim === y));
  }
  let kept = {};
  // İçerik kipinde başlangıç cihazdaki kurulumdur; bu tarayıcıda kalan eski seçimler karışmaz.
  // Cihaz kurulumda seçilendir (boşsa bu cihazın kendisi algılanır); bellek denetimi ona göre yapılır.
  if (contentOnly()) Object.assign(base, { ekran: old?.ekran === false ? "yok" : "var", cihaz: old?.model_cihaz ?? "", ram: old?.ram ?? base.ram });
  else try { kept = JSON.parse(localStorage.getItem(KEY)) ?? {}; } catch { /* bozuk kayıt: baştan */ }
  pick = { ...base, ...kept };
  pick.icerik = pick.icerik.filter((i) => byId[i] && !byId[i].yakinda && !i.startsWith("yer-"));
  if (![...["", "ozel"], ...catalog.modeller.map((m) => m.id)].includes(pick.cihaz)) pick.cihaz = "";
  pick.moduller = pick.moduller.filter((m) => catalog.moduller.some((x) => x.id === m && !x.yakinda));
  settle();
}
// Uzaktan kurulumda araçlar sistem bölümünü büyütür, içeriğe kalan yer o kadar azalır.
function space() {
  if (catalog?.uzak) { catalog.bosHam ??= catalog.bos; catalog.bos = Math.max(0, catalog.bosHam - (pick ? systemExtra() * 1.25 : 0)); }
}
const save = () => { if (!contentOnly()) try { localStorage.setItem(KEY, JSON.stringify(pick)); } catch { /* gizli pencere */ } };
const has = (id) => pick.icerik.includes(id);
const inMap = (code) => has("ulke-dunya") || has("ulke-" + code);
// Yer arama dosyaları (yer-XX) seçilen ülkelere göre kendiliğinden eklenir.
// Kapatılan yeteneğin, cihaza uymayan seçeneğin ve haritası seçilmeyen ülkenin seçimleri saklanır ama kurulmaz.
function active() {
  const list = catalog.icerik.filter((i) => (i.id.startsWith("yer-") ? has("harita-yerler") : has(i.id)) && pick.yetenek.includes(i.adim)
    && (!i.ulke || [i.ulke].flat().some(inMap)) && (!has("ulke-dunya") || !i.kita) && !unfit(i));
  return list.some((i) => i.kita) ? [byId["harita-temel"], ...list] : list;
}
const sum = (list) => list.reduce((n, i) => n + i.boyut, 0);
const todo = () => sum(active().filter((i) => !i.kurulu));
const toggle = (list, id, on) => (on ? [...new Set([...list, id])] : list.filter((x) => x !== id));
const modules = () => catalog.moduller.filter((m) => pick.moduller.includes(m.id) && !unfit(m));

const systemExtra = () => modules().reduce((n, m) => n + (m.mb ?? 0), 0) * 1e6;

// --- Cihaz ve gereksinim ---
const kind = (id) => catalog.cihazlar.find((c) => c.id === id);
// Seçili cihazın özellikleri: tanınan cihaz, listeden bir model ya da elle düzeltilen bilgiler.
function device() {
  const b = catalog.bulunan, model = catalog.modeller.find((m) => m.id === pick.cihaz);
  if (model) return { ...kind(model.tur), ...model, sistemler: kind(model.tur).sistemler, yz: kind(model.tur).yz && model.yz !== false, bellek: model.ram.includes(pick.ram) ? pick.ram : model.ram.at(-1) };
  const own = pick.cihaz === "ozel" ? pick.ozel : { tur: b.tur, islemci: b.ad, cekirdek: b.cekirdek, grafik: b.grafik, bellek: b.bellek && Math.round(b.bellek / 1.0737e8) / 10 };
  const k = kind(own.tur);
  return k && { ...k, ...own, ad: own.islemci || k.ad, ad_en: own.islemci || k.ad_en, yz: k.yz && (own.cekirdek ?? 4) >= 4 };
}
// Ekransız cihazda ekran tarayıcısı çalışmaz: ölçülen Cog belleği (206 MB) düşülür. Ekran sunucusu ve ekran klavyesi
// de kalkar; onlar ölçülmediği için düşülmez (tahmin güvenli yanda kalır).
const SCREEN_MB = 206;
const headless = () => pick.ekran === "yok";
// Ölçümler: açılışta sistem ve ekran 424 MB; kütüphane ve harita 260 MB. Beşte bir pay, belleğin bir kısmını donanım kullanır.
const ramFor = (mb) => [0.5, 1, 2, 4, 8, 16, 32].find((g) => g * 950 >= mb * 1.2 || (g === 0.5 && mb <= 424));
const ramText = (g) => (g < 1 ? `${g * 1024} MB` : `${number(g, 1)} GB`);
const enough = (have, need) => !have || have >= need * 0.9;
// Seçenek cihaza uymuyorsa nedeni, uyuyorsa boş metin.
function unfit(o) {
  if (o.elde_yok) return t("Yalnız USB bellekten kurulur; internetten indirme adresi henüz yok.");
  const d = device();
  if (!d) return "";
  if (o.adim === "model" && !d.yz) return t("Bu cihazın işlemcisi yapay zekâya yetmez.");
  if (o.turler && !o.turler.includes(d.tur ?? d.id)) return t("Yalnız tek kart bilgisayarlarda çalışır.");
  const ram = o.adim === "model" ? ramFor(684 + (o.bellek ?? 0)) : o.ram ?? 0;
  if (!enough(d.bellek, ram)) return t("En az {n} bellek ister.", { n: ramText(ram) });
  return "";
}
// Seçili model cihaza ağır gelirse çalışan daha hafif modele geçilir.
function settle() {
  const old = pick.icerik.map((i) => byId[i]).find((i) => i.adim === "model"), other = catalog.icerik.find((i) => i.adim === "model" && !i.yakinda && !unfit(i));
  if (old && other && unfit(old)) pick.icerik = [...pick.icerik.filter((i) => i !== old.id), other.id];
}
function system() {
  const d = device();
  return catalog.isletim.find((s) => s.id === (d?.sistemler.includes(pick.isletim) ? pick.isletim : d?.sistemler[0]));
}
const features = () => catalog.sistem.filter((s) => !s.sistemler || s.sistemler.includes(system()?.id));
function need() {
  const list = active(), model = list.find((i) => i.grup === "model"), extra = modules();
  const memory = 424 - (headless() ? SCREEN_MB : 0) + catalog.yetenekler.filter((y) => pick.yetenek.includes(y.id)).reduce((n, y) => n + y.bellek, 0) + (model?.bellek ?? 0) + extra.reduce((n, m) => n + (m.bellek ?? 0), 0);
  const ram = Math.max(1, ramFor(memory) ?? 32, ...extra.map((m) => m.ram ?? 0));
  const system = 6e9 + systemExtra(); // sistem, günlükler ve notlar (Pi OS'ta sistem bölümü 4,6 GB); araçlar
  const content = sum(list), disk = content + system;
  const card = [16, 32, 64, 128, 256, 512, 1000, 2000].find((g) => g * 0.93e9 >= disk * 1.05);
  return { memory, ram, content, system, disk, card, ai: Boolean(model) };
}
const fits = (d, n) => (d.yz || !n.ai) && d.ram.some((g) => g >= n.ram);
function trouble(n = need()) {
  const d = device();
  if (!d) return t("Bu cihaz desteklenmiyor. Listeden başka bir cihaz seçebilirsin.");
  if (!enough(d.bellek, n.ram)) return t("Bu cihazın belleği seçtiklerin için az. {ram} GB gerekir.", { ram: n.ram });
  return "";
}

let before = {};
function sidebar() {
  const n = need(), bad = trouble(n), extra = [...new Set(modules().map((m) => tx(m, "donanim")))];
  const fit = catalog.cihazlar.filter((d) => fits(d, n)).map((d) => `${tx(d)}${d.ram[0] < n.ram ? ` (${n.ram} GB${d.ram.at(-1) > n.ram ? "+" : ""})` : ""}`);
  const card = n.card >= 1000 ? `${n.card / 1000} TB` : `${n.card} GB`;
  const row = (id, name, value, why) => `<dt>${name}</dt><dd id="need-${id}" class="${before[id] && before[id] !== value ? "changed" : ""}"><b>${value}</b><small>${why}</small></dd>`;
  const ram = `${n.ram} GB`, cpu = n.ai ? t("4 çekirdek, Raspberry Pi 4 ya da daha hızlı") : t("Çift çekirdek ya da daha iyi");
  $("#need").innerHTML = `<summary><span>${t("En düşük gereksinim")}</span> <b>${t("{a} bellek, {b} kart", { a: ram, b: card })}</b></summary><dl>
    ${row("ram", t("Bellek"), ram, t("Yaklaşık {n} GB kullanılır", { n: number(n.memory / 1000, 1) }))}
    ${row("disk", t("Kart ya da disk"), card, t("{a} içerik, {b} sistem", { a: gb(n.content), b: gb(n.system) }))}
    ${row("cpu", t("İşlemci"), cpu, t("Yapay zekâ en çok işlemciyi zorlar."))}
    ${extra.length ? `<dt>${t("Ek donanım")}</dt><dd>${extra.map(esc).join("<br>")}</dd>` : ""}
    <dt>${t("Uygun cihazlar")}</dt><dd><ul>${fit.map((f) => `<li>${esc(f)}</li>`).join("")}</ul></dd></dl>
    <p class="${bad ? "alert" : "ok"}">${bad || t("Seçtiğin cihaz uygun: {ad}", { ad: esc(tx(device() ?? { ad: "" })) })}</p>
    <small>${t("Ölçümlerimize dayanan tahmindir. Gerçek kullanımda biraz değişir.")}</small>`;
  before = { ram, disk: card, cpu };
}

// --- Parçalar ---
const color = (group) => `--c: var(--${group.startsWith("wikipedia") ? "wikipedia" : group})`;
const language = (dil) => (dil ? `<span class="tag ${dil}">${dil === "en" ? t("İngilizce") : t("Türkçe")}</span> ` : "");
const installed = (i) => (i.kurulu ? `<span class="tag">${t("Kurulu")}</span>` : i.bellekte ? `<span class="tag">${t("USB bellekte")}</span>` : "");
const box = (type, name, o, on, rest, { c = "", right = "", off = o.yakinda || Boolean(o.neden) || Boolean(o.elde_yok), big = false } = {}) => `<label class="card ${big ? "big" : ""}" style="${c}">
  <input type="${type}" name="${name}" value="${o.id}" ${on ? "checked" : ""} ${off ? "disabled" : ""}><b>${esc(tx(o))}</b>${right ? `<span class="size">${right}</span>` : ""}${rest}${o.neden ? `<small class="why">${o.neden}</small>` : ""}</label>`;
const card = (type, name, i, extra = "") => box(type, name, i, has(i.id) && !i.neden,
  `<small>${esc(tx(i, "aciklama"))}</small>${extra}<small>${t("Lisans")}: ${esc(tx(i, "lisans"))}</small><span>${language(i.dil)}${installed(i)}</span>`,
  { c: color(i.grup), right: i.yakinda ? t("Yakında") : gb(i.boyut) });
let showAll = false;
// Cihaza uymayanlar listeden düşer; istenirse nedeniyle birlikte gösterilir.
function choices(list, draw) {
  const why = (o) => unfit(o) || (o.boyut > catalog.bos && !o.kurulu && !has(o.id) ? t("Boş yere sığmıyor.") : ""), bad = list.filter(why);
  const cards = list.filter((o) => !bad.includes(o)).map((o) => draw(o));
  return { cards: showAll ? [...cards, ...bad.map((o) => draw({ ...o, neden: why(o) }))] : cards, hidden: bad.length };
}
const hiddenNote = (n) => (n ? `<p class="hiddennote">${showAll ? t("{n} seçenek cihazına uymuyor, nedenleri kartlarda yazıyor.", { n }) : t("{n} seçenek cihazına uymadığı için gizlendi.", { n })} <button id="showall">${showAll ? t("Gizle") : t("Göster")}</button></p>` : "");
const none = (name, c) => `<label class="card" style="${c}"><input type="radio" name="${name}" value="" ${catalog.icerik.some((i) => i.grup === name && has(i.id)) ? "" : "checked"}><b>${t("İstemiyorum")}</b></label>`;
const grid = (cards) => `<div class="grid">${cards.join("")}</div>`;
const head = (title, text) => `<h1>${title}</h1><p>${text}</p>`;

function support() {
  const d = catalog.destek, safe = (u) => /^(https:|mailto:)/.test(u ?? "") ? esc(u) : "";
  const links = [[d.bagis, t("Bağış yap")], [d.sponsorluk, t("Kurumsal sponsor ol")]].filter(([u]) => safe(u));
  const btc = /^bc1[02-9ac-hj-np-z]{11,71}$/.test(d.bitcoin ?? "") ? d.bitcoin : "";
  return `<div class="support"><h2>${t("Destekleyenler")}</h2>
    <p>${t("A.C.İ.L. ücretsizdir ve reklam içermez. Geliştirmesi bağış ve kurumsal sponsorlukla sürer.")}</p>
    ${d.sponsorlar.length ? `<p>${d.sponsorlar.map((s) => esc(s)).join(", ")}</p>` : ""}
    ${links.length ? `<div class="actions">${links.map(([u, name]) => `<a class="button" href="${safe(u)}" target="_blank" rel="noopener">${name}</a>`).join("")}</div>`
      : ""}
    ${btc ? `<div class="btc"><img src="bitcoin.svg" alt="${t("Bitcoin adresinin QR kodu")}" width="148" height="148">
      <div><p><b>${t("Bitcoin ile bağış")}</b></p><p class="muted">${t("Telefondaki cüzdanla kodu tara ya da adresi kopyala.")}</p>
      <input id="btc-adres" readonly value="${esc(btc)}" aria-label="${t("Bitcoin adresi")}">
      <button type="button" id="btc-kopyala">${t("Kopyala")}</button></div></div>` : ""}
    ${links.length || btc ? "" : `<p class="muted">${t("Bağış ve sponsorluk başvuruları henüz açılmadı.")}</p>`}</div>`;
}
// Adres seçilip panoya kopyalanır; panoya erişim yoksa (http) seçili kalır, kullanıcı kendisi kopyalar.
document.addEventListener("click", async (e) => {
  if (e.target.id !== "btc-kopyala") return;
  const field = $("#btc-adres");
  field.select();
  try { await navigator.clipboard.writeText(field.value); e.target.textContent = t("Kopyalandı"); }
  catch { e.target.textContent = t("Seçildi, Ctrl+C ile kopyala"); }
});

// --- Harita sayfası ---
const KITA = { avrupa: "Avrupa", asya: "Asya", afrika: "Afrika", "kuzey-amerika": "Kuzey Amerika", "guney-amerika": "Güney Amerika", okyanusya: "Okyanusya", antarktika: "Antarktika" };
const opened = new Set();
let query = "";
const plain = (s) => s.toLocaleLowerCase("tr").normalize("NFD").replace(/\p{M}/gu, "").replace(/ı/g, "i");
const countries = (kita) => catalog.icerik.filter((i) => i.kita === kita);
function mapPage() {
  const all = has("ulke-dunya"), sort = (a, b) => tx(a).localeCompare(tx(b), english() ? "en" : "tr");
  const chosen = catalog.icerik.filter((i) => i.kita && has(i.id)).sort(sort);
  const row = (i) => `<label class="line" data-name="${esc(plain(i.ad + " " + i.ad_en))}"><input type="checkbox" name="icerik" value="${i.id}" ${has(i.id) ? "checked" : ""}><span>${esc(tx(i))}</span>${installed(i)}<small>${gb(i.boyut)}</small></label>`;
  const part = (kita) => {
    const list = countries(kita).sort(sort), on = list.filter((i) => has(i.id));
    return `<details class="part" data-kita="${kita}" ${opened.has(kita) ? "open" : ""}><summary><b>${t(KITA[kita])}</b> <small>${on.length ? t("{n} seçili, {boyut}", { n: on.length, boyut: gb(sum(on)) }) : t("{n} ülke ve bölge, {boyut}", { n: list.length, boyut: gb(sum(list)) })}</small></summary>
      <button class="all" id="hepsi-${kita}" data-all="${kita}">${on.length === list.length ? t("Hepsini kaldır") : t("Hepsini seç")}</button><div class="lines">${list.map(row).join("")}</div></details>`;
  };
  const places = byId["harita-yerler"], extra = catalog.icerik.filter((i) => i.ulke && [i.ulke].flat().some(inMap));
  return head(t("Harita"), t("İstediğin kadar ülke seç. Seçmediğin yerler kaba hâliyle yine görünür."))
    + grid([card("checkbox", "icerik", { ...byId["ulke-dunya"], aciklama: "Bütün ülkeler, sokak ayrıntısıyla. İndirmesi saatler sürer.", aciklama_en: EN["Bütün ülkeler, sokak ayrıntısıyla. İndirmesi saatler sürer."] })])
    + (all ? "" : `<label class="field" for="ara">${t("Ülke ara")}</label><input id="ara" type="search" autocomplete="off" value="${esc(query)}" placeholder="${t("Örnek: Türkiye")}">
      <p class="chosen">${chosen.length ? chosen.map((i) => `<button class="chip" id="cikar-${i.id}" data-drop="${i.id}" aria-label="${t("{ad}: kaldır", { ad: esc(tx(i)) })}">${esc(tx(i))} <span aria-hidden="true">×</span></button>`).join("") : t("Henüz ülke seçmedin.")}</p>
      ${CONTINENTS.map(part).join("")}<p id="none" hidden>${t("Ülke bulunamadı.")}</p>`)
    + `<h2>${t("Yer arama")}</h2>${grid([card("checkbox", "icerik", { ...places, boyut: sum(extra), kurulu: extra.length > 0 && extra.every((i) => i.kurulu) })])}`
    + (inMap("TR") ? `<label class="field" for="il">${t("Türkiye'de öncelikli il")}</label><p class="muted">${t("Harita bu il ile açılır ve il aramada öne çıkar.")}</p><select id="il"><option value="">${t("Öncelikli il yok")}</option>${catalog.iller.map((i) => `<option ${i === pick.il ? "selected" : ""}>${esc(i)}</option>`).join("")}</select>` : "");
}
function filter() {
  const words = plain(query.trim());
  let found = 0;
  for (const part of document.querySelectorAll(".part")) {
    let here = 0;
    for (const line of part.querySelectorAll(".line")) { line.hidden = !line.dataset.name.split(" ").some((w, n, a) => a.slice(n).join(" ").startsWith(words)); here += !line.hidden; }
    part.hidden = !here; found += here;
    part.querySelector(".all").hidden = Boolean(words);
    part.open = words ? here > 0 : opened.has(part.dataset.kita);
  }
  if ($("#none")) $("#none").hidden = found > 0;
}

// --- Cihaz sayfası ---
const GROUPS = [["Raspberry Pi", ["pi5", "pi4", "pi3"]], ["Diğer tek kart bilgisayarlar", ["sbc"]]];
const specs = (d) => [d.islemci, d.cekirdek && t("{n} çekirdek", { n: d.cekirdek }), d.grafik && d.grafik !== "—" && t("{ad} grafik", { ad: d.grafik })].filter(Boolean).join(", ");
function devicePage() {
  const b = catalog.bulunan, d = device(), s = system(), listed = catalog.modeller.some((m) => m.id === pick.cihaz), own = pick.cihaz === "ozel";
  const found = [b.ad, b.mimari, b.cekirdek && t("{n} çekirdek", { n: b.cekirdek }), b.grafik && t("{ad} grafik", { ad: b.grafik }), b.bellek && t("{n} GB bellek", { n: number(b.bellek / 1.0737e9) })].filter(Boolean).join(", ");
  const way = (id, ad, text, on) => box("radio", "yol", { id, ad, ad_en: EN[ad] }, on, `<span>${text}</span>`, { big: true });
  const field = (id, name, input) => `<div><label class="field" for="${id}">${name}</label>${input}</div>`;
  const options = (list, on) => list.map(([v, name]) => `<option value="${esc(v)}" ${v === on ? "selected" : ""}>${esc(name)}</option>`).join("");
  const os = catalog.isletim.filter((o) => d?.sistemler.includes(o.id));
  return head(t("Hangi cihaza kurulacak?"), t("Sonraki adımlarda yalnız bu cihazda çalışan seçenekler gösterilir."))
    + `<div class="grid">${way("bu", "Bu cihaz", b.tur ? esc(found) : t("Bu cihaz desteklenmiyor. Listeden başka bir cihaz seçebilirsin."), !pick.cihaz)}${way("liste", "Listeden seç", t("Raspberry Pi modelleri ve diğer tek kart bilgisayarlar."), listed)}${way("ozel", "Özel", t("Bulunan bilgileri kendin düzelt."), own)}</div>`
    + (listed ? `<div class="fields">${field("model", t("Model"), `<select id="model">${GROUPS.map(([name, kinds]) => `<optgroup label="${t(name)}">${options(catalog.modeller.filter((m) => kinds.includes(m.tur)).map((m) => [m.id, m.ad]), pick.cihaz)}</optgroup>`).join("")}</select>`)}
        ${field("ram", t("Bellek"), `<select id="ram">${options(d.ram.map((g) => [String(g), ramText(g)]), String(d.bellek))}</select>`)}</div><p class="muted">${esc(specs(d))}. ${esc(tx(kind(d.tur), "aciklama"))}</p>` : "")
    + (own ? `<div class="fields">${field("o-tur", t("Cihaz türü"), `<select id="o-tur" data-own="tur">${options(catalog.cihazlar.map((c) => [c.id, tx(c)]), pick.ozel.tur)}</select>`)}
        ${field("o-islemci", t("İşlemci"), `<input id="o-islemci" data-own="islemci" maxlength="80" value="${esc(pick.ozel.islemci)}">`)}
        ${field("o-cekirdek", t("Çekirdek sayısı"), `<input id="o-cekirdek" data-own="cekirdek" type="number" min="1" max="256" value="${esc(pick.ozel.cekirdek)}">`)}
        ${field("o-bellek", t("Bellek (GB)"), `<input id="o-bellek" data-own="bellek" type="number" min="0.5" max="1024" step="0.5" value="${esc(pick.ozel.bellek)}">`)}
        ${field("o-grafik", t("Grafik birimi"), `<input id="o-grafik" data-own="grafik" maxlength="80" value="${esc(pick.ozel.grafik)}">`)}</div>
        <p class="muted">${esc(tx(kind(pick.ozel.tur), "aciklama"))} ${t("Grafik birimi şimdilik yalnız kaydedilir; yapay zekâ işlemcide çalışır.")}</p>` : "")
    + screenPart()
    + `<details id="advanced" ${pick.isletim || opened.has("advanced") ? "open" : ""}><summary><b>${t("İşletim sistemi")}: ${esc(s?.ad ?? "—")}</b> <small>${t("Cihaza göre seçildi. İstersen değiştir.")}</small></summary>
      ${os.length ? grid(os.map((o) => box("radio", "isletim", o, o === s, `<small>${esc(tx(o, "not"))}</small><span>${o.hazir ? "" : `<span class="tag">${t("Kurulumu hazırlanıyor")}</span>`}</span>`))) : `<p class="muted">${t("Önce bir cihaz seç.")}</p>`}</details>`;
}

// --- Ekran ve yönetim ---
function screenPart() {
  const screens = [["var", "Ekranlı", "Dokunmatik ekran ya da monitör takılır. Panel cihazın ekranında açılır; telefonlar da Wi-Fi ile bağlanabilir."],
    ["yok", "Ekransız", "Ekran gerekmez, en ucuz kurulum. Cihaz kendi Wi-Fi ağını hep açık tutar, herkes telefondan kullanır."]];
  const none = headless();
  return `<h2>${t("Ekran")}</h2>${catalog.bulunan.ekran === false && catalog.uzak ? `<p class="muted">${t("Bu karta ekran takılı görünmüyor.")}</p>` : ""}
    ${grid(screens.map(([id, ad, text]) => box("radio", "ekran", { id, ad: t(ad), ad_en: EN[ad] }, (pick.ekran ?? "var") === id, `<span>${t(text)}</span>`, { big: true })))}
    <h2>${t("Yönetici parolası")}</h2><p class="muted">${none ? t("Gerekli, en az 8 karakter. Cihazın ayarlarını (kapatma, güncelleme, yedek, silme) telefondan bu parolayla açarsın. Unutma; yazıp sakla.")
      : t("İsteğe bağlı, en az 8 karakter. Belirlersen cihaz telefondan da yönetilebilir. Sonradan panelin Sistem bölümünden de belirlenir.")}</p>
    <input id="yonetici" type="password" autocomplete="new-password" minlength="8" maxlength="100" aria-label="${t("Yönetici parolası")}" value="${esc(adminPassword)}">`;
}

// --- Sayfalar ---
const LEVELS = ["Yok", "Temel", "Orta", "Geniş"];
const PAGES = {
  yetenek: { ad: "Yetenekler", draw: () => {
    const list = choices(catalog.yetenekler.map((y) => (y.id === "model" && catalog.icerik.filter((i) => i.adim === "model" && !i.yakinda).every(unfit) ? { ...y, adim: "model", bellek: 2300 } : y)),
      (y) => box("checkbox", "yetenek", y, pick.yetenek.includes(y.id) && !y.neden, `<span>${esc(tx(y, "aciklama"))}</span>`, { c: color(y.id === "kutuphane" ? "wikipedia" : y.id), big: true }));
    return head(t("Cihazın ne yapsın?"), t("İstediğin kadarını seç. Notlar ve acil rehber sayfası her kurulumda bulunur.")) + grid(list.cards) + hiddenNote(list.hidden);
  } },
  harita: { ad: "Harita", draw: mapPage },
  kutuphane: { ad: "Kütüphane", draw: () => head(t("Kütüphane"), t("Türkçe ve İngilizce paketler ayrı ayrı seçilir, ikisi birlikte de kurulabilir. İçeriği sonradan da ekleyebilirsin.")) + catalog.gruplar.map((g) => {
    const items = catalog.icerik.filter((i) => i.grup === g.id), list = choices(items, (i) => card(g.tek ? "radio" : "checkbox", g.tek ? g.id : "icerik", i));
    if (g.tek) return `<h2>${esc(tx(g))} ${language(g.dil)}</h2>${grid([none(g.id, color(g.id)), ...list.cards])}${hiddenNote(list.hidden)}`;
    const level = levelOf(items);
    return `<h2>${esc(tx(g))}</h2><p class="muted">${esc(tx(g, "aciklama"))}</p>
      <div class="levels" style="${color(g.id)}">${LEVELS.map((l, n) => `<button id="sev-${g.id}-${n}" data-group="${g.id}" data-level="${n}" aria-pressed="${n === level}">${t(l)}${n ? ` · ${gb(sum(items.filter((i) => i.seviye <= n)))}` : ""}</button>`).join("")}</div>${grid(list.cards)}${hiddenNote(list.hidden)}`;
  }).join("") },
  model: { ad: "Yapay zekâ", draw: () => head(t("Yapay zekâ modeli"), t("Her modele aynı 100 Türkçe soruyu sorduk. Çubukta yeşil doğru, sarı eksik, kırmızı yanlış cevaptır."))
    + (() => {
      const list = choices(catalog.icerik.filter((i) => i.adim === "model"), (i) => {
        const score = t("{a} doğru, {b} eksik, {c} yanlış", { a: i.puan[0], b: i.puan[1], c: i.puan[2] });
        return card("radio", "model", i, `<span class="score" role="img" aria-label="${score}"><i style="width:${i.puan[0]}%"></i><i style="width:${i.puan[1]}%"></i></span><small>${score}</small>`);
      });
      return grid([...list.cards, none("model", color("model"))]) + hiddenNote(list.hidden);
    })() },
  modul: { ad: "Araçlar", draw: () => {
    let hidden = 0;
    const parts = catalog.kategoriler.map((k) => {
      const list = choices(catalog.moduller.filter((m) => m.kategori === k.id),
        (m) => box("checkbox", "modul", m, pick.moduller.includes(m.id) && !m.neden,
          `<small>${esc(tx(m, "aciklama"))}</small>${m.donanim ? `<small>${t("Gerekli donanım")}: ${esc(tx(m, "donanim"))}</small>` : ""}<small>${t("Lisans")}: ${esc(tx(m, "lisans"))}</small>${toolNote(m)}`,
          { right: m.yakinda ? t("Yakında") : gb(m.mb * 1e6) }));
      hidden += list.hidden;
      return list.cards.length ? `<h2>${esc(tx(k))}</h2>${grid(list.cards)}` : "";
    });
    return head(t("Araçlar"), t("İstediğin araçları seç. “Yakında” yazanları hazırlıyoruz.")) + hiddenNote(hidden) + parts.join("");
  } },
  cihaz: { ad: "Cihaz", draw: devicePage },
  sistem: { ad: "Sistem", draw: () => head(t("İşletim sistemi özellikleri"), t("{ad} ile gelen özelliklerdir. İşaretini kaldırdıkların cihazda kaldırılmak ya da kapatılmak üzere kaydedilir.", { ad: esc(system()?.ad ?? t("İşletim sistemi")) }))
    + grid(features().map((s) => box("checkbox", "sistem", s, pick.sistem[s.id], `<small>${esc(tx(s, "aciklama"))}</small>`, { right: s.mb < 1 ? t("1 MB'tan az") : `${s.mb} MB` }))) },
  ozet: { ad: "Özet", draw: () => {
    const list = active(), rest = list.filter((i) => !i.kita), maps = list.filter((i) => i.kita), off = features().filter((s) => !pick.sistem[s.id]), over = todo() > catalog.bos, bad = trouble();
    const row = (name, value, i) => `<tr ${i ? `style="${color(i.grup)}"` : ""}><td>${i ? '<i class="dot"></i>' : ""}${name}</td><td>${value}</td></tr>`;
    return head(t("Kuruluma hazır"), list.length && !todo() ? t("Seçtiğin içeriklerin hepsi kurulu. Yalnız ayarlar yenilenecek.") : list.length ? t("{n} içerik, {boyut} yazılacak. İndirme yarıda kalırsa kaldığı yerden sürer.", { n: list.length, boyut: gb(todo()) }) : t("Hiç içerik seçmedin. Yalnız ayarlar yazılacak."))
      + (problem ? `<p class="alert" role="alert">${esc(problem)}</p>` : over ? `<p class="alert" role="alert">${t("Seçtiklerin sığmıyor, {n} azaltman gerekiyor.", { n: gb(todo() - catalog.bos) })}</p>` : "")
      + (bad ? `<p class="alert">${bad}</p>` : "")
      + (headless() && !adminPassword ? `<p class="alert">${t("Ekransız cihaz için Cihaz adımında yönetici parolası belirle.")}</p>` : "")
      + (contentOnly() ? `<p class="note">${t("Seçmediğin içerikler silinir. İçerik değişirken panel ve telefon bağlantısı kapanır; bitince kendiliğinden açılır.")}${catalog.usb ? " " + t("USB bellekte bulunan dosyalar indirilmez, bellekten kopyalanır.") : ""}</p>`
        : catalog.uzak ? `<p class="note">${t("A.C.İ.L. bu cihaza kurulacak: önce içerikler iner, sonra paketler, araçlar ve ekran ayarlanır. Bittiğinde cihaz yeniden başlatılır.")} ${t("İçerik ayrı, korumalı bir alana yazılır; cihaz açıkken yalnız okunur.")}</p>` : `<p class="note">${t("Bu deneme sürümü içerikleri indirir ve seçimlerini kaydeder. İşletim sistemini ve modülleri cihaza kurma adımı hazırlanıyor.")}</p>`) + `
      <table>${maps.length ? row(`${t("Harita")}: ${maps.length > 8 ? t("{n} ülke ve bölge", { n: maps.length }) : maps.map((i) => esc(tx(i))).join(", ")}`, gb(sum(maps)), maps[0]) : ""}
      ${rest.map((i) => row(groupName(i) + esc(tx(i)), i.kurulu ? t("Kurulu") : gb(i.boyut), i)).join("")}</table><table class="plain">
      ${row(t("Cihaz"), esc([tx(device() ?? { ad: "—" }), device()?.bellek && t("{n} bellek", { n: ramText(device().bellek) })].filter(Boolean).join(", ")))}${contentOnly() ? "" : row(t("İşletim sistemi"), esc(system()?.ad ?? "—"))}
      ${contentOnly() ? "" : row(t("Ekran"), headless() ? t("Ekransız: telefondan kullanılır") : t("Ekranlı"))
        + row(t("Yönetici parolası"), adminPassword ? t("Belirlendi") : t("Yok"))
        + row(t("Araçlar"), modules().map((m) => esc(tx(m))).join(", ") || t("Yok"))}
      ${pick.yetenek.includes("harita") && inMap("TR") ? row(t("Öncelikli il"), esc(pick.il) || t("Seçilmedi")) : ""}
      ${contentOnly() ? "" : row(t("Kaldırılacak veya kapatılacak sistem özellikleri"), off.map((s) => esc(tx(s))).join(", ") || t("Yok"))}</table>`;
  } },
};
// Aracın nerede açıldığı ve kurulurken bilinmesi gerekenler.
function toolNote(m) {
  if (m.yakinda) return "";
  const where = m.adres ? (m.adres.ag ? t("Panelin Araçlar bölümünden ve ağdaki telefonlardan açılır.") : t("Panelin Araçlar bölümünden açılır."))
    : m.panel ? t("Panelde kendi bölümü olur.") : m.dugme ? t("Rehberde ve kütüphanede “Sesli oku” düğmesi çıkar.")
    : m.ekran ? t("Haritada düğmesi var. Gerçek alıcıyla henüz denenmedi.") : t("Yalnız yazılımı kurulur, panelde ekranı henüz yok.");
  const notes = [where, m.kur === "konteyner" && t("Kurulumdan sonraki ilk açılışta internetten iner."), m.not && tx(m, "not")].filter(Boolean);
  return notes.map((n) => `<small>${esc(n)}</small>`).join("");
}
const groupName = (i) => (i.grup.startsWith("wikipedia") ? esc(tx(catalog.gruplar.find((g) => g.id === i.grup))) + ": " : "");
const levelOf = (items) => [0, 1, 2, 3].find((n) => items.every((i) => has(i.id) === i.seviye <= n)) ?? -1;
const path = () => {
  const caps = ["harita", "kutuphane", "model"].filter((y) => pick.yetenek.includes(y));
  return contentOnly() ? ["yetenek", ...caps, "ozet"] : ["cihaz", "yetenek", ...caps, "modul", "sistem", "ozet"];
};

function welcome() {
  const quick = advised().map((i) => byId[i]).filter((i) => !unfit(i)), model = bestModel(), lightest = catalog.icerik.find((i) => i.adim === "model" && !i.yakinda && i.bellek === Math.min(...catalog.icerik.filter((m) => m.adim === "model" && !m.yakinda).map((m) => m.bellek)));
  const size = () => gb(sum(quick) + byId["harita-temel"].boyut + (quickAI && model ? model.boyut : 0));
  const modelRam = (m) => ramText(ramFor(684 + m.bellek));
  const ai = model ? `<label class="quick-ai"><input id="quick-ai" type="checkbox" ${quickAI ? "checked" : ""}> ${t("Yapay zekâ da kur: {ad}, {boyut}. En az {ram} bellek ister.", { ad: esc(tx(model)), boyut: gb(model.boyut), ram: modelRam(model) })}</label>`
    : `<p class="muted">${device() ? t("Bu cihaz yapay zekâya yetmez; önerilen paket onsuz kurulur.") : t("Önerilen paket 1 GB bellekli karta sığar. Yapay zekâ en az {ram} bellek ister; cihazını “Kendim seçeyim” ile seçersen eklenebilir.", { ram: modelRam(lightest) })}</p>`;
  $("#page").innerHTML = `<div class="hero"><img class="wordmark" src="logo.svg" alt="A.C.İ.L."><h1>${t("İnternet kesilince de çalışan bilgi")}</h1>
    <p>${t("Wikipedia, dünya haritası, toplanma alanları ve yapay zekâ kendi cihazında. Ne kurulacağına sen karar verirsin.")}</p>
    <div class="actions"><button id="custom" class="primary">${t("Kendim seçeyim")}</button><button id="quick">${t("Önerilen acil durum kurulumu")} · <span id="quick-boyut">${size()}</span></button></div>${ai}</div>
    ${support()}`;
  if (model) $("#quick-ai").onchange = (e) => { quickAI = e.target.checked; $("#quick-boyut").textContent = size(); };
  $("#custom").onclick = () => { location.hash = "cihaz"; };
  $("#quick").onclick = () => { pick = recommended(); settle(); save(); location.hash = pick.il ? "ozet" : "harita"; };
}

function foot() {
  const list = active().filter((i) => !i.kurulu), total = todo(), scale = Math.max(catalog.bos, total) || 1;
  const sums = {};
  for (const i of list) { const g = i.grup.startsWith("wikipedia") ? "wikipedia" : i.grup; sums[g] = (sums[g] ?? 0) + i.boyut; }
  $("#bar").innerHTML = Object.entries(sums).map(([g, n]) => `<i style="${color(g)};width:${100 * n / scale}%"></i>`).join("");
  $("#bar").setAttribute("aria-label", t("{a} seçildi, {b} boş yer var", { a: gb(total), b: gb(catalog.bos) }));
  $("#chosen").textContent = t("{n} yazılacak", { n: gb(total) });
  $("#free").textContent = total > catalog.bos ? `· ${t("{n} sığmıyor", { n: gb(total - catalog.bos) })}` : `· ${t("sonra {n} boş kalır", { n: gb(catalog.bos - total) })}`;
  $("#storage").classList.toggle("over", total > catalog.bos);
}

function draw(keepScroll = false) {
  clearTimeout(timer);
  document.documentElement.lang = pick.dil;
  document.title = t("A.C.İ.L. kurulumu");
  for (const b of document.querySelectorAll("[data-dil]")) b.setAttribute("aria-pressed", b.dataset.dil === pick.dil);
  const name = location.hash.slice(1), steps = path(), at = steps.indexOf(name), wizard = at >= 0;
  $("#steps").hidden = $("#foot").hidden = $("#need").hidden = !wizard;
  if (name === "kuruluyor") { seen = ""; return progress(); }
  const scroll = $("#page").scrollTop, focus = document.activeElement;
  const again = focus?.id ? `#${CSS.escape(focus.id)}` : focus?.name ? `input[name="${focus.name}"][value="${focus.value}"]` : "";
  if (!wizard && contentOnly()) { location.hash = "yetenek"; return; }
  if (!wizard) welcome();
  else {
    $("#page").innerHTML = PAGES[name].draw();
    $("#steps").innerHTML = steps.map((s, n) => `<li class="${n < at ? "done" : n === at ? "now" : ""}" ${n === at ? 'aria-current="step"' : ""}>${t(PAGES[s].ad)}</li>`).join("");
    $("#back").textContent = t("Geri");
    $("#next").textContent = name === "ozet" ? t("Kurulumu başlat") : t("İleri");
    $("#next").disabled = name === "ozet" && (todo() > catalog.bos || (headless() && !adminPassword));
    if (name === "harita") filter();
    foot(); sidebar();
  }
  $("#page").scrollTop = keepScroll ? scroll : 0;
  if (keepScroll && again) $("#page").querySelector(again)?.focus({ preventScroll: true });
  else if (!keepScroll) $("#page").focus({ preventScroll: true });
}

// --- Kurulum ---
const STATE = { bekliyor: "Sırada", hazirlaniyor: "Hazırlanıyor", iniyor: "İniyor", kopyalaniyor: "Kopyalanıyor", dogrulaniyor: "Doğrulanıyor", tamam: "Tamam", hata: "Olmadı" };
const TITLE = { suruyor: "Kuruluyor", duruyor: "Durduruluyor", durdu: "Kurulum durduruldu", hata: "Bazı içerikler kurulamadı", bitti: "Kurulum tamam" };
const EXPLAIN = { suruyor: "Bu sayfayı kapatsan da kurulum sürer. Bilgisayarı kapatma.", durdu: "Devam edersen kaldığı yerden sürer.", hata: "Kurulanlar kullanılabilir. Yeniden denersen yalnız eksikler tamamlanır.", bitti: "Seçtiğin içerikler kuruldu ve kontrol edildi." };
let seen = "";
async function progress() {
  let s;
  try { s = await api("durum"); } catch { s = null; }
  if (location.hash !== "#kuruluyor") return;
  if (!s) { // sunucu yanıt vermiyor: ekran son hâliyle kalır
    if (!$("#lost")) $("#page").insertAdjacentHTML("afterbegin", `<p id="lost" class="alert" role="alert">${t("Kurulum programına ulaşılamıyor. Yeniden deneniyor.")}</p>`);
  } else if (s.durum === "bos") { location.hash = "basla"; return; }
  else {
    const running = ["suruyor", "duruyor"].includes(s.durum);
    const done = s.icerik.reduce((n, i) => n + i.inen, 0), all = sum(s.icerik);
    const broken = s.durum === "hata" && s.icerik.some((i) => i.id === "sistem" && i.durum === "hata");
    const html = `<h1>${t(broken ? "Sistem kurulamadı" : TITLE[s.durum])}</h1><p role="status">${t(broken ? "Cihaz bu hâliyle açılmayabilir. Yeniden dene." : EXPLAIN[s.durum] ?? EXPLAIN.suruyor)}</p>
      <progress max="${all || 1}" value="${s.durum === "bitti" ? all || 1 : done}" aria-label="${t("Toplam ilerleme")}"></progress><p>${gb(done)} / ${gb(all)}</p>
      <table>${s.icerik.map((i) => `<tr style="${color(byId[i.id].grup)}"><td><i class="dot"></i>${groupName(byId[i.id])}${esc(tx(byId[i.id]))}${i.hata ? `<br><small class="bad">${esc(told(i.hata))}</small>` : ""}</td>
        <td class="${i.durum === "hata" ? "bad" : ""}">${t(STATE[i.durum])}${["iniyor", "kopyalaniyor"].includes(i.durum) ? ` ${Math.floor(100 * i.inen / i.boyut)}%` : ""}</td></tr>`).join("")}</table>
      <div class="actions">${running ? `<button id="stop" ${s.durum === "duruyor" ? "disabled" : ""}>${t("Durdur")}</button>` : s.durum === "bitti" ? (contentOnly() ? "" : catalog.uzak ? `<button id="reboot" class="primary">${t("Yeniden başlat")}</button>` : `<button id="home">${t("Başa dön")}</button>`) : `<button id="retry" class="primary">${s.durum === "durdu" ? t("Devam et") : t("Yeniden dene")}</button><button id="edit">${t("Seçimleri değiştir")}</button>`}${!running && contentOnly() ? `<button id="panel" ${s.durum === "bitti" ? 'class="primary"' : ""}>${t("Panele dön")}</button>` : ""}</div>
      ${s.durum === "bitti" && catalog.uzak ? `<p>${t(headless() ? "Yeniden başlayınca cihaz Wi-Fi ağını açar. Bu sayfa kapanır." : "Yeniden başlayınca cihaz panelle açılır. Bu sayfa kapanır. Cihaz bundan sonra ağda acil.local adıyla bulunur.")}</p>` : ""}${s.durum === "bitti" && s.wifi ? label(s.wifi) : ""}${s.durum === "bitti" ? support() : ""}`;
    if (html !== seen || !$("#page progress")) {
      const had = document.activeElement?.id;
      $("#page").innerHTML = seen = html;
      if (had && $("#" + had)) $("#" + had).focus({ preventScroll: true });
      if ($("#stop")) $("#stop").onclick = async () => { $("#stop").disabled = true; await api("durdur", {}).catch(() => {}); progress(); };
      if ($("#retry")) $("#retry").onclick = start;
      if ($("#edit")) $("#edit").onclick = () => refresh("ozet");
      if ($("#reboot")) $("#reboot").onclick = () => { $("#reboot").disabled = true; api("yeniden-baslat", {}).catch((error) => { $("#reboot").disabled = false; $("#reboot").insertAdjacentHTML("afterend", `<p class="alert">${esc(error.message)}</p>`); }); };
      if ($("#home")) $("#home").onclick = () => refresh("basla");
      if ($("#yazdir")) $("#yazdir").onclick = () => print();
      if ($("#panel")) $("#panel").onclick = backToPanel;
    }
    if (!running) return;
  }
  clearTimeout(timer);
  timer = setTimeout(progress, 1000);
}
// İçerik kipi biter: servis kapanır, içerik bölümü salt okunur bağlanır, panel yeniden açılır.
async function backToPanel() {
  $("#panel").disabled = true;
  try { await api("bitir", {}); } catch (error) { $("#panel").disabled = false; $("#panel").insertAdjacentHTML("afterend", `<p class="alert">${esc(error.message)}</p>`); return; }
  $("#page").innerHTML = `<h1>${t("Panel açılıyor")}</h1><p role="status">${t("Birkaç saniye sürer.")}</p>`;
  const here = ["127.0.0.1", "localhost"].includes(location.hostname);
  setTimeout(() => { location.href = here ? "http://127.0.0.1:8080/" : `http://${location.hostname}/`; }, 6000);
}
// Kurulum sonunda cihaza yapıştırılacak etiket: telefonların bağlanacağı ağ ve açacakları adres.
function label(w) {
  return `<div id="etiket"><img src="logo.svg" alt="A.C.İ.L." width="160">
    <dl><dt>${t("Wi-Fi ağı")}</dt><dd>${esc(w.ad)}</dd><dt>${t("Wi-Fi parolası")}</dt><dd>${esc(w.parola)}</dd><dt>${t("Telefonda aç")}</dt><dd>http://10.42.0.1</dd></dl>
    <small>${t("Bağlanınca tarayıcıda bu adresi aç. Rehber, harita ve kütüphane internetsiz çalışır.")}</small></div>
    <div class="actions"><button id="yazdir">${t("Etiketi yazdır")}</button></div>`;
}
async function refresh(to) {
  try { catalog = await api("katalog"); byId = Object.fromEntries(catalog.icerik.map((i) => [i.id, i])); byId.sistem = { id: "sistem", ad: catalog.kip === "icerik" ? "İçerik bölümü" : "A.C.İ.L.", ad_en: catalog.kip === "icerik" ? "Content partition" : "A.C.İ.L.", grup: "harita" }; space(); } catch (error) { if (error.kod || !catalog) throw error; /* eski bilgi kalır */ }
  location.hash = to;
}
async function start() {
  problem = "";
  const list = active();
  try {
    await api("kur", {
      dil: pick.dil, ekran: !headless(), yonetici: adminPassword || null, icerik: list.map((i) => i.id), moduller: modules().map((m) => m.id), sistem: Object.fromEntries(features().map((s) => [s.id, pick.sistem[s.id]])),
      il: list.some((i) => i.id === "harita-yerler") && pick.il || null, cihaz: device()?.tur ?? null, model: catalog.modeller.some((m) => m.id === pick.cihaz) ? pick.cihaz : null, ram: device()?.bellek ?? null,
      donanim: device() ? { islemci: device().islemci ?? null, cekirdek: device().cekirdek ?? null, grafik: device().grafik ?? null } : {}, isletim: system()?.id === pick.isletim ? pick.isletim : null,
    });
  } catch (error) {
    problem = error instanceof TypeError ? t("Kurulum programına ulaşılamıyor. Program açık mı?") : error.message;
    if (location.hash === "#ozet") draw(); else location.hash = "ozet";
    return;
  }
  if (location.hash === "#kuruluyor") progress(); else location.hash = "kuruluyor";
}

// --- Olaylar ---
$("#page").addEventListener("change", ({ target: e }) => {
  if (e.id === "ara") return;
  if (e.id === "il") pick.il = e.value;
  else if (e.id === "ram") { pick.ram = Number(e.value); settle(); }
  else if (e.id === "yonetici") {
    adminPassword = e.value.length >= 8 ? e.value : "";
    if (e.value && !adminPassword) { e.setCustomValidity(t("En az 8 karakter yaz.")); e.reportValidity(); e.setCustomValidity(""); }
    sidebar(); return;
  } else if (e.name === "ekran") pick.ekran = e.value;
  else if (e.name === "yetenek") pick.yetenek = toggle(pick.yetenek, e.value, e.checked);
  else if (e.name === "modul") { pick.moduller = toggle(pick.moduller, e.value, e.checked); space(); }
  else if (e.name === "yol" || e.id === "model") {
    if (e.value === "ozel") { const d = device() ?? {}; pick.ozel = { tur: d.tur ?? "sbc", islemci: d.islemci ?? "", cekirdek: d.cekirdek ?? 4, bellek: d.bellek ?? 4, grafik: d.grafik ?? "" }; }
    pick.cihaz = { bu: "", liste: catalog.modeller.find((m) => m.tur === device()?.tur)?.id ?? catalog.modeller[0].id }[e.value] ?? e.value;
    pick.isletim = ""; pick.ram = 0; settle();
  } else if (e.dataset.own) pick.ozel[e.dataset.own] = e.type === "number" ? Math.min(Number(e.max), Math.max(Number(e.min), Number(e.value) || Number(e.min))) : e.value;
  else if (e.name === "isletim") pick.isletim = e.value;
  else if (e.name === "sistem") pick.sistem[e.value] = e.checked;
  else if (e.type === "radio") pick.icerik = [...pick.icerik.filter((i) => byId[i].grup !== e.name), ...(e.value ? [e.value] : [])];
  else pick.icerik = toggle(pick.icerik, e.value, e.checked);
  save(); draw(true);
});
$("#page").addEventListener("input", ({ target: e }) => { if (e.id === "ara") { query = e.value; filter(); } });
$("#page").addEventListener("toggle", ({ target: e }) => {
  const id = e.dataset.kita ?? e.id;
  if (!query.trim() || !e.dataset.kita) e.open ? opened.add(id) : opened.delete(id);
}, true);
$("#page").addEventListener("click", ({ target }) => {
  const b = target.closest("button");
  if (b?.dataset.level) for (const i of catalog.icerik.filter((x) => x.grup === b.dataset.group)) pick.icerik = toggle(pick.icerik, i.id, i.seviye <= Number(b.dataset.level));
  else if (b?.dataset.all) { const list = countries(b.dataset.all), on = !list.every((i) => has(i.id)); for (const i of list) pick.icerik = toggle(pick.icerik, i.id, on); }
  else if (b?.id === "showall") showAll = !showAll;
  else if (b?.dataset.drop) pick.icerik = toggle(pick.icerik, b.dataset.drop, false);
  else return;
  save(); draw(true);
});
for (const b of document.querySelectorAll("[data-dil]")) b.onclick = () => { if (!pick) return; pick.dil = b.dataset.dil; save(); before = {}; draw(true); };
$("#next").onclick = () => {
  const steps = path(), at = steps.indexOf(location.hash.slice(1));
  if (at === steps.length - 1) start(); else location.hash = steps[at + 1];
};
$("#back").onclick = () => { const steps = path(); location.hash = steps[steps.indexOf(location.hash.slice(1)) - 1] ?? "basla"; };
addEventListener("hashchange", () => { if (location.hash !== "#ozet") problem = ""; if (pick) draw(); });

try {
  await refresh(location.hash.slice(1) || "basla");
  load(); space();
  const wide = matchMedia("(min-width: 1001px)"), side = () => { $("#need").open = wide.matches; };
  wide.onchange = side; side();
  if (["suruyor", "duruyor"].includes((await api("durum")).durum)) location.hash = "kuruluyor";
  draw();
} catch (error) {
  console.error(error);
  if (error.kod) { askCode(error); throw error; }
  $("#page").innerHTML = `<h1>Kurulum açılamadı</h1><p>Kurulum programını yeniden başlatıp sayfayı yenile.</p><p lang="en">Setup could not open. Restart the setup program and reload the page.</p>`;
}
