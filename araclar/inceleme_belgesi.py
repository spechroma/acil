"""Rehberden, onaylayacak uzman için yazdırılabilir inceleme belgesi (PDF) üretir.

Kullanım: .venv/bin/python araclar/inceleme_belgesi.py [çıktı.pdf]
Soruları rehber/rehber.md içindeki "uzman:" satırlarından alır. LibreOffice gerekir.
"""

import hashlib
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from acil.guide import Guide  # noqa: E402

# Yanıtı en çok beklenen konular: maddenin kimliği ve neden öncelikli olduğu.
URGENT: dict[str, str] = {}  # bütün sorular kaynaklarla yanıtlandı (25 Aralık 2026)
MONTHS = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
NS = " ".join(f'xmlns:{p}="urn:oasis:names:tc:opendocument:xmlns:{u}:1.0"' for p, u in {
    "office": "office", "style": "style", "text": "text", "table": "table",
    "fo": "xsl-fo-compatible", "svg": "svg-compatible"}.items())


def style(name, family="paragraph", para="", text="", extra=""):
    body = f"<style:paragraph-properties {para}/>" if para else ""
    body += f"<style:text-properties {text}/>" if text else ""
    return f'<style:style style:name="{name}" style:family="{family}">{body}{extra}</style:style>'


BOLD = 'fo:font-weight="bold" style:font-weight-asian="bold"'
KEEP = 'fo:keep-with-next="always"'
LINE = 'fo:border-bottom="0.5pt solid #8a8a8a"'
STYLES = "".join([
    style("Title", para='fo:margin-bottom="0.15cm"', text=f'fo:font-size="20pt" {BOLD}'),
    style("Sub", para='fo:margin-bottom="0.5cm"', text='fo:color="#444444"'),
    style("H1", para=f'fo:margin-top="0.45cm" fo:margin-bottom="0.15cm" {KEEP}', text=f'fo:font-size="13pt" {BOLD}'),
    style("H1New", para=f'fo:break-before="page" fo:margin-bottom="0.2cm" {KEEP}', text=f'fo:font-size="15pt" {BOLD}'),
    style("Topic", para=f'fo:margin-top="0.75cm" fo:margin-bottom="0.1cm" fo:padding-top="0.15cm" fo:border-top="1.5pt solid #222222" {KEEP}',
          text=f'fo:font-size="13pt" {BOLD}'),
    style("Label", para=f'fo:margin-top="0.18cm" {KEEP}', text=BOLD),
    style("P", para='fo:margin-bottom="0.15cm" fo:orphans="2" fo:widows="2"'),
    style("Item", para='fo:margin-left="1.2cm" fo:text-indent="-1.2cm" fo:keep-together="always"'),
    style("Note", para='fo:margin-top="0.2cm"'),
    style("Src", para='fo:margin-bottom="0.04cm" fo:keep-together="always"', text='fo:font-size="8.5pt"'),
    style("Last", para=f'fo:margin-left="1.2cm" fo:text-indent="-1.2cm" fo:keep-together="always" {KEEP}'),
    style("SmallK", para=f'fo:margin-top="0.12cm" fo:margin-bottom="0.15cm" {KEEP}', text='fo:font-size="8.5pt" fo:color="#444444"'),
    style("Small", para='fo:margin-top="0.12cm" fo:margin-bottom="0.15cm" fo:keep-together="always"',
          text='fo:font-size="8.5pt" fo:color="#444444"'),
    style("Cell", para='fo:keep-together="always"'),
    style("CellK", para=f'fo:keep-together="always" {KEEP}'),
    style("Write", para=f'{LINE} fo:padding-bottom="0cm" style:join-border="false" fo:line-height="0.75cm"'),
    style("Foot", para='fo:text-align="center"', text='fo:font-size="8.5pt" fo:color="#444444"'),
    style("B", "text", text=BOLD),
    style("Box", "text", text='style:font-name="DejaVu Sans"'),
])
AUTO = """
<style:style style:name="TK" style:family="table"><style:table-properties style:width="17cm" table:align="margins"
 fo:margin-top="0.1cm" fo:margin-bottom="0.15cm" fo:keep-with-next="always" style:may-break-between-rows="false"/></style:style>
<style:style style:name="T" style:family="table"><style:table-properties style:width="17cm" table:align="margins"
 fo:margin-top="0.1cm" fo:margin-bottom="0.15cm" style:may-break-between-rows="false"/></style:style>
<style:style style:name="R" style:family="table-row"><style:table-row-properties fo:keep-together="always"/></style:style>
<style:style style:name="Ask" style:family="table-cell"><style:table-cell-properties fo:background-color="#eeeeee"
 fo:padding="0.2cm" fo:border="0.75pt solid #555555"/></style:style>
<style:style style:name="Plain" style:family="table-cell"><style:table-cell-properties
 fo:padding="0.1cm" fo:border="0.5pt solid #8a8a8a"/></style:style>
<style:style style:name="CNo" style:family="table-column"><style:table-column-properties style:column-width="1.4cm"/></style:style>
<style:style style:name="CTopic" style:family="table-column"><style:table-column-properties style:column-width="5.6cm"/></style:style>
<style:style style:name="CWhy" style:family="table-column"><style:table-column-properties style:column-width="8.6cm"/></style:style>
<style:style style:name="CPage" style:family="table-column"><style:table-column-properties style:column-width="1.4cm"/></style:style>
<style:style style:name="CKey" style:family="table-column"><style:table-column-properties style:column-width="5cm"/></style:style>
<style:style style:name="CVal" style:family="table-column"><style:table-column-properties style:column-width="12cm"/></style:style>
<style:page-layout style:name="A4"><style:page-layout-properties fo:page-width="21cm" fo:page-height="29.7cm"
 fo:margin-top="1.7cm" fo:margin-bottom="1.2cm" fo:margin-left="2.2cm" fo:margin-right="1.8cm"/>
 <style:footer-style><style:header-footer-properties fo:min-height="0.8cm" fo:margin-top="0.3cm"/></style:footer-style></style:page-layout>
"""


def p(name, *parts):
    """Paragraf; parçalar XML'dir, düz metin için t() kullanılır."""
    return f'<text:p text:style-name="{name}">{"".join(parts)}</text:p>'


def t(text):
    return escape(text)


def b(text):
    return f'<text:span text:style-name="B">{escape(text)}</text:span>'


def box(text):
    return f'<text:span text:style-name="Box">☐</text:span> {escape(text)}<text:s text:c="4"/>'


def lines(count):
    return p("Write") * count


def table(columns, rows, cell="Plain", name="T"):
    cols = "".join(f'<table:table-column table:style-name="{c}"/>' for c in columns) or "<table:table-column/>"
    body = "".join('<table:table-row table:style-name="R">' + "".join(
        f'<table:table-cell table:style-name="{cell}" office:value-type="string">{c}</table:table-cell>' for c in row)
        + "</table:table-row>" for row in rows)
    return f'<table:table table:style-name="{name}">{cols}{body}</table:table>'


def questions(text: str) -> dict[str, str]:
    """Maddenin kimliği → uzmana soru."""
    found = {}
    for section in re.split(r"^# ", text, flags=re.M)[1:]:
        asked = re.search(r"^uzman: (.+)$", section, re.M)
        if asked:
            found[section.split(" | ")[0]] = asked[1]
    return found


def fingerprint(text: str) -> str:
    """Onayın hangi metne verildiğini gösteren kısa kod; onay satırı koda girmez."""
    return hashlib.sha256(text.split("\n", 1)[1].encode()).hexdigest()[:8]


def build(path: Path, today: date) -> str:
    text = path.read_text("utf-8")
    entries, asked, code = Guide(path).entries, questions(text), fingerprint(text)
    number = {e["id"]: i for i, e in enumerate(entries, 1)}
    unknown = [k for k in URGENT if k not in asked]
    if unknown:
        raise ValueError(f"Öncelik listesindeki maddede soru yok: {', '.join(unknown)}")
    day = f"{today.day} {MONTHS[today.month - 1]} {today.year}"
    aid = sum(e["group"] == "İlk yardım" for e in entries)

    out = [
        p("Title", t("İlk yardım ve afet rehberi: uzman incelemesi")),
        p("Sub", t(f"Taslak, {day}. Metin kodu: {code}")),
        p("P", t("Bu rehber, internet ve elektrik yokken kullanılan, pilli ve dokunmatik ekranlı bir afet bilgi cihazında "
                 "gösterilecek. Okuyacak kişi ilk yardım eğitimi almamış olabilir, telaşlıdır ve 112'ye ulaşamayabilir.")),
        p("P", t(f"Belgede {len(entries)} konu var: {aid} ilk yardım, {len(entries) - aid} afet. Metinler aşağıdaki kaynaklardan "
                 "kendi sözcüklerimizle yazıldı ve henüz hiçbir uzman tarafından onaylanmadı. Onaylanmayan metin, dağıtılan cihazlarda gösterilmez.")),
        p("H1", t("Sizden istenen")),
        p("Item", t("1.  Her konuyu okuyup altındaki kutulardan birini işaretleyin.")),
        p("Item", t("2.  Düzeltilecek satırı numarasıyla belirtin. Örnek: 12.4, 12. konunun 4. satırıdır.")),
        p("Item", t(f"3.  Gri kutulardaki {len(asked)} soruyu yanıtlayın. Kaynaklar çeliştiğinde ya da yetmediğinde sorduk.")),
        p("Item", t("4.  Son sayfadaki onay bölümünü doldurup imzalayın.")),
        p("Note", t("Uzmanlığınızın dışında kalan konuları boş bırakabilirsiniz. Doğum konusunu bir ebe ya da kadın doğum uzmanının, "
                 "afet konularını AFAD ya da itfaiyeden bir yetkilinin ayrıca görmesi iyi olur.")),
        p("H1", t("Önce bunlara bakın")),
        p("P", t("Vaktiniz azsa bu konulardan başlayın. Yanıtlanmazsa metin eksik ya da riskli kalır.")),
        table(["CNo", "CTopic", "CWhy", "CPage"],
              [[p("Cell", b("Konu")), p("Cell", b("Başlık")), p("Cell", b("Neden öncelikli")), p("Cell", b("Sayfa"))]] + [
                  [p("Cell", t(str(number[k]))), p("Cell", t(entries[number[k] - 1]["title"])), p("Cell", t(why)),
                   p("Cell", f'<text:bookmark-ref text:reference-format="page" text:ref-name="k-{k}">–</text:bookmark-ref>')]
                  for k, why in URGENT.items()]),
        p("Small", t("Sorularda geçen “Kitap”, Sağlık Bakanlığı İlk Yardım Eğitim Kitabı'nın 5 Kasım 2026 tarihli baskısıdır. "
                     "RCUK: İngiltere Resüsitasyon Konseyi. ERC: Avrupa Resüsitasyon Konseyi. NHS: İngiltere Ulusal Sağlık Hizmeti. "
                     "EPA: ABD Çevre Koruma Ajansı.")),
    ]
    group, order = None, 0
    for i, entry in enumerate(entries, 1):
        if entry["group"] != group:
            group = entry["group"]
            out.append(p("H1New", t("İlk yardım konuları" if group == "İlk yardım" else "Afet konuları")))
        out.append(p("Topic", f'<text:bookmark text:name="k-{entry["id"]}"/>', t(f"{i}. {entry['title']}")))
        row = 0
        for key, label in (("signs", "Nasıl anlaşılır"), ("do", "Yapılacaklar"), ("dont", "Yapılmayacaklar")):
            if entry[key]:
                out.append(p("Label", t(label)))
            for item in entry[key]:
                row += 1
                out.append(p("Item", t(f"{i}.{row}"), "<text:tab/>", t(item)))
        if entry["call"]:
            row += 1
            out.append(p("Label", t("112 ne zaman aranır")))
            out.append(p("Last", t(f"{i}.{row}"), "<text:tab/>", t(entry["call"])))
        out.append(p("SmallK", t("Kaynak: " + "; ".join(entry["sources"]))))
        if entry["id"] in asked:
            order += 1
            out.append(table([], [[p("CellK", b(f"Soru {order}: "), t(asked[entry["id"]])) + lines(3)]], "Ask", "TK"))
        out.append(table([], [[p("CellK", box("Uygun"), box("Düzeltilmeli"), box("Çıkarılmalı"), box("Uzmanlığım dışında")) + lines(2)]]))

    out.append(p("H1New", t("Kaynaklar")))
    for source in text.split("# Kaynaklar\n")[1].splitlines():
        if source:
            _, name, url = source.split(" | ")
            out.append(p("Src", t(name), "<text:line-break/>", t(url)))
    out += [
        p("H1New", t("Genel görüş ve onay")),
        p("P", t("Eksik gördüğünüz konular ve genel görüşleriniz:")), lines(8),
        p("H1", t("Onay kapsamı")),
        p("P", box("Tüm konular, belirttiğim düzeltmeler yapıldıktan sonra")),
        p("P", box("Yalnızca “Uygun” ya da “Düzeltilmeli” işaretlediğim konular, düzeltmelerden sonra")),
        p("P", box("Onaylamıyorum. Düzeltilmiş metni yeniden görmek istiyorum")),
        p("P", t("")),
        table(["CKey", "CVal"], [[p("Cell", t(k)), p("Write", t(v))] for k, v in (
            ("Ad soyad", ""), ("Unvan ve uzmanlık", ""), ("Kurum", ""), ("Belge ya da sicil no", ""),
            ("İletişim", ""), ("İncelenen metin", f"{code}, {day}"), ("Tarih", ""), ("İmza", ""))]),
        p("Small", t("Onay yalnızca yukarıdaki metin kodu için geçerlidir. Metin değişirse kod da değişir.")),
    ]

    default = ('<style:default-style style:family="paragraph"><style:paragraph-properties style:tab-stop-distance="1.2cm"/>'
               '<style:text-properties style:font-name="Noto Sans" fo:font-size="10pt" fo:language="tr" fo:country="TR"/></style:default-style>')
    footer = p("Foot", t(f"Taslak, uzman onayı yok. Metin kodu: {code}. Sayfa "), "<text:page-number>1</text:page-number>",
               " / ", "<text:page-count>1</text:page-count>")
    return (f'<?xml version="1.0" encoding="UTF-8"?><office:document {NS} office:version="1.3" '
            'office:mimetype="application/vnd.oasis.opendocument.text">'
            '<office:font-face-decls><style:font-face style:name="Noto Sans" svg:font-family="\'Noto Sans\'"/>'
            '<style:font-face style:name="DejaVu Sans" svg:font-family="\'DejaVu Sans\'"/></office:font-face-decls>'
            f'<office:styles>{default}{STYLES}</office:styles><office:automatic-styles>{AUTO}</office:automatic-styles>'
            f'<office:master-styles><style:master-page style:name="Standard" style:page-layout-name="A4"><style:footer>{footer}'
            f'</style:footer></style:master-page></office:master-styles><office:body><office:text>{"".join(out)}'
            '</office:text></office:body></office:document>')


def main():
    target = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "belgeler" / "rehber-inceleme.pdf").resolve()
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / f"{target.stem}.fodt"
        source.write_text(build(ROOT / "rehber" / "rehber.md", date.today()), "utf-8")
        subprocess.run(["soffice", f"-env:UserInstallation=file://{folder}/profil", "--headless", "--convert-to", "pdf",
                        "--outdir", folder, str(source)], check=True, capture_output=True, timeout=180)
        made = Path(folder) / f"{target.stem}.pdf"
        if not made.exists():
            raise SystemExit("LibreOffice PDF üretemedi")
        target.write_bytes(made.read_bytes())
    print(target)


if __name__ == "__main__":
    main()
