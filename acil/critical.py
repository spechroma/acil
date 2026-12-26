"""Yanlış özetin can yakabileceği konular: bunlarda model çalışmaz, rehber ve kaynak metni olduğu gibi gösterilir."""

import re

from .places import fold

# (kütüphanede aranacak ad, sadeleştirilmiş soruda aranan kalıp). Sıra önemli: özel konu genelden önce gelir.
TOPICS = [(name, re.compile(pattern)) for name, pattern in [
    ("göz yaralanması", r"\bgoz(u|e|lerim|un)?\w*\b.*\b(kac[mt]|sicra|batt|yan|asit|toz|damla|kanl)"),
    ("burun kanaması", r"\bbur[un]\w* .*\b(kani|kana|sik)|\bkan(iyor|ama).*\bbur[un]"),
    ("turnike", r"\bturnike"),
    ("karbonmonoksit", r"karbon ?monoksit|\bsoba\w*.*(zehir|basi|bas agri|mide|uyku|kok)|\bmangal|\bjenerator\w*.*(ev|oda|banyo|ic|kapal|balkon)"),
    ("zehirlenme", r"zehirle|zehir\b|\b(deterjan|camasir suyu|asit|tiner|ilac|hap)\w*.*\b(icti|icmis|yut)|\byut(tu|ul|mus)"),
    ("elektrik çarpması", r"\belektri\w*.*\b(carp|kapil|tel|kablo)|\bakima kapil"),
    ("sıcak çarpması", r"\b(sicak|gunes|isi)\w* carp"),
    ("bayılma", r"\bbayi(l|g)|\bbilin(c|ci)\w*|\bsokta\b|\bsoka gir"),
    ("kalp masajı", r"\bkalp\w* (masaj|dur)|\bkalbi\w* dur|\bsuni solunum|\btemel yasam|\bgog(u|s)\w* .*\bbas(i|t)"),
    ("solunum yolu tıkanması", r"\btikan(d|m|a)|\bboga(z|zi)\w*.*\b(kac|tak)|\bnefes|\bsolu(num|yam|k al)|\bbogul|\bheimlich|\bbebe\w* (sirt|karn)"),
    ("kanama", r"\bkan(a|i)(ma|yan|yor|yip|di\b|r\b)|\bkan (kayb|akiyor|dol|geliyor)|\bkani? dur"),
    ("klor", r"\bklor\w* (gaz|kok|siz|hava)"),
    ("gaz kaçağı", r"\bgaz\w* (kok|kac|siz)|\bgaz vana"),
    ("su arıtma", r"camasir suyu|\bklor|\bsu(yu|yun|yunu|lari?)?\b.*\b(ic(il|eb|me|sem|ey)|kaynat|arit)|\bkaynat"),
    ("hipotermi", r"\bdon(ma|an|du|mus|uyor)(?!r)|\bhipotermi|\busu(yor|yen|du|me)"),
    ("yanık", r"\byani[kg]|\byan(an|di)\b|\byakti|\bhasl|\btutustu|\balev al"),
    ("kırık", r"\bkiri[kg](?!kale)|\bkiril(di|an)|\bciki[kg]|\bburkul"),
    ("kalp krizi", r"\bkalp (kriz|agri|sikis|carp)|\bkalbi|\bgog(us|s)\w* (agri|sikis)"),
    ("nöbet", r"\bsara\b|\bepilepsi|\bhavale gec|\bnobet(?!ci| tut| deg)"),
    ("inme", r"\binme(li)?\b|\bfelc"),
    ("ısırık", r"\bisir|\bsoktu|\bsokma|\bsokan|\bakrep|\byilan|\bkene|\bkuduz|\barinin igne"),
    ("alerji", r"\balerji|\banafilak"),
    ("doğum", r"\bdogum(?! ?(gun|yer|tar))|\bdoguruyor|\bhamile|\bdusuk yap"),
    ("diyabet", r"\binsulin|\bsekerim\b|\bseker(i)? (dus|cik|hasta|koma)|\bdiyabet"),
    ("ishal", r"\bishal"),
    ("ilaç", r"\bila[c]|\bdoz(u|aj)?\b|\bmiligram|\bantibiyotik|\bparasetamol|\baspirin|\bsuru[pb]|\bhap[il]?\b|\bserum|\basi(si|yi)?\b"),
    ("yara", r"\byara(l[iy]\w*|y[ia]|si|m|n[ia]|da|lar\w*)?\b|\bbatti|\bparma\w* kes|\bdikis at"),
    ("deprem sonrası", r"\bsarsinti\w* (bitt|dur|gect)|\bdeprem\w* (sonra|ardindan|bitt)|\bartci"),
    ("enkaz", r"\benkaz|\bgocuk"),
    ("deprem anı", r"\bdeprem\w*.*\b(sirasi|aninda|(?<!neden )(?<!nasil )(?<!niye )(?<!nicin )(?<!nerede )olu(r|yor)|olunca|ne yap|korun|saklan)|\bsarsinti"),
    ("yangın", r"\byangin\w*.*\b(ne yap|nasil cik|nasil kac|cikar|cikti|var|basla)"),
    ("sel", r"\bsel\w{0,3}\b.*\b(ne yap|geliyor|gelirse|basti|kapil|kurtul|korun)|\bsu basti"),
    ("heyelan", r"\b(heyelan|toprak kay)\w*.*\b(yap|belirti|kac|anla|korun)"),
    ("çığ", r"\bcig\w*.*\b(ne yap|altinda|kapil|korun|duserse)"),
    ("tsunami", r"\btsunami\w*.*\b(ne yap|kac|korun|belirti|geliyor|anla)"),
    ("yıldırım", r"\byildirim\w*.*\b(ne yap|carp|korun|duserse)"),
    ("kbrn", r"\bkbrn|\bkimyasal (sizinti|saldiri|kaza)|\b(radyasyon|nukleer)\w*.*\b(ne yap|korun)"),
    ("afet çantası", r"\b(afet|deprem|acil durum)\w* canta"),
    ("ilk yardım", r"\bilk ?yardim|\bates\w* (cikti|yuksek)|\btansiyon"),
]]

# İngilizce sorular: kalıplar bilerek geniştir. Fazladan yakalanan soruda yalnız özet verilmez, kaynak metni yine gösterilir.
TOPICS_EN = [(name, re.compile(pattern)) for name, pattern in [
    ("eye injury", r"\beyes?\b.*\b(injur|hurt|acid|chemical|splash|dust|burn|stuck|glass|wash|rinse|blood)|\b(in|into) (my|the|his|her|their) eyes?\b"),
    ("nosebleed", r"\bnose ?bleed|\bbleed\w* nose|\bnose\b.*\bbleed"),
    ("tourniquet", r"\btourniquet"),
    ("carbon monoxide", r"\bcarbon monoxide|\bgenerator\b.*\b(indoor|inside|house|room|garage|balcony)|\b(charcoal|stove|heater)\b.*\b(indoor|inside|room|headache|fume|smell)"),
    ("poisoning", r"\bpoison|\bswallow|\boverdos|\b(drank|drunk|ate)\b.*\b(bleach|detergent|acid|pills?|medicine|cleaner)"),
    ("electric shock", r"\belectr\w* (shock|burn)|\belectrocut|\bdowned (power|electric)|\blive wire"),
    ("heat stroke", r"\bheat ?(stroke|exhaust)|\bsun ?stroke|\boverheat\w* (person|child|baby)"),
    ("unconscious", r"\bunconscious|\bunrespons|\bfaint|\bpassed out|\bin shock\b|\bcoma\b|\bcollapse[ds]?\b"),
    ("cardiopulmonary resuscitation", r"\bcpr\b|\bresuscitat|\bchest compress|\bcardiac arrest|\bheart (has )?stop|\bno pulse|\bdefibrillat"),
    ("choking", r"\bchok(e|ed|es|ing)\b|\bheimlich|\bbreath|\bsuffocat|\bdrown|\bairway"),
    ("bleeding", r"\bbleed|\bblood loss|\bhemorrhag|\bhaemorrhag|\blosing blood"),
    ("chlorine", r"\bchlorine\b.*\b(gas|leak|smell|air)"),
    ("gas leak", r"\bgas (leak|smell)|\bsmell\w* (of )?gas\b"),
    ("water purification", r"\b(drink|purif|boil|disinfect|filter|treat|safe)\w*\b.*\bwater|\bwater\b.*\b(drink|purif|boil|disinfect|filter|treat|safe)|\bbleach|\bchlorine"),
    ("hypothermia", r"\bhypotherm|\bfrost ?bit|\bfreez\w* (person|child|hands?|feet|to death)"),
    ("burn", r"\bburn(s|ed|t)?\b|\bscald|\bon fire\b"),
    ("bone fracture", r"\bfractur|\bbroken (bone|arm|leg|wrist|ankle|rib|hip|finger|neck|back)|\bsplint|\bdislocat|\bsprain"),
    ("heart attack", r"\bheart (attack|pain)|\bchest (pain|tight)|\bpalpitat"),
    ("seizure", r"\bseizure|\bepilep|\bconvuls"),
    ("stroke", r"\bstroke\b"),
    ("snake bite", r"\bbit(e|es|ten)?\b.*\b(snake|dog|animal|tick|bat|cat|spider)|\b(snake|dog|animal|tick|bat|cat|spider)s?\b.*\bbit|\bsting|\bstung|\bscorpion|\brabies|\bvenom"),
    ("anaphylaxis", r"\ballerg|\banaphyla|\bepipen"),
    ("childbirth", r"\b(child)?birth\b|\blabou?r pain|\bin labou?r|\bpregnan|\bmiscarr|\bdeliver\w* (a |the )?baby"),
    ("diabetes", r"\binsulin|\bdiabet|\bblood sugar|\bhypoglyc"),
    ("diarrhea", r"\bdiarrh|\bdehydrat|\bcholera"),
    ("medication", r"\bdos(e|es|age)\b|\bmilligram|\bantibiotic|\bparacetamol|\bacetaminophen|\bibuprofen|\baspirin|\bpills?\b|\bmedic(ine|ation)|\btablets?\b|\bpainkiller|\bvaccin|\bhow (much|many) \w+ (can|should) (i|a child|my) (take|give)"),
    ("wound", r"\bwound|\b(deep|bad|infected) cut|\bcut (my|his|her|their|a)\b|\bstitch|\bstab|\bgunshot|\binfect"),
    ("rubble", r"\brubble|\btrapped\b|\bcollapsed building|\bcrush"),
    ("earthquake", r"\bearthquake\b.*\b(do|during|protect|safe|hide|survive|after|prepare)|\b(do|during|after|survive|safe)\b.*\bearthquake|\baftershock"),
    ("fire", r"\b(house|building|forest|wild|kitchen|electrical|grease) ?fire|\bfire\b.*\b(escape|put out|extinguish|do|exit)|\b(put out|extinguish|escape)\b.*\bfire|\bsmoke inhal"),
    ("flood", r"\bflood\w*\b.*\b(do|safe|escape|survive|drive|coming|car)|\b(do|survive|escape|during)\b.*\bflood"),
    ("landslide", r"\blandslide|\bmudslide"),
    ("avalanche", r"\bavalanche"),
    ("tsunami", r"\btsunami\b.*\b(do|escape|survive|safe|sign|coming|warn)|\b(do|survive|escape|during|sign)\w*\b.*\btsunami"),
    ("lightning", r"\blightning\b.*\b(do|safe|struck|strike|protect)|\b(do|struck|during)\b.*\blightning"),
    ("radiation", r"\bradiation\b|\bnuclear (attack|accident|bomb|explo|blast)|\bchemical (spill|attack|leak)|\bfallout\b"),
    ("first aid", r"\bfirst ?aid|\bhigh fever|\bfever\b|\bblood pressure|\binjur|\bemergency kit"),
]]


def topic(question: str) -> str | None:
    """Soru kritik bir konudaysa kütüphanede aranacak adı verir."""
    text = fold(question)
    return next((name for name, pattern in TOPICS + TOPICS_EN if pattern.search(text)), None)


# İngilizce konu adı -> rehberdeki (Türkçe) konu. Deprem ve afet çantası sorunun içeriğine göre ayrılır.
GUIDE_TOPICS = {
    "eye injury": "göz yaralanması", "nosebleed": "burun kanaması", "tourniquet": "turnike",
    "carbon monoxide": "karbonmonoksit", "poisoning": "zehirlenme", "electric shock": "elektrik çarpması",
    "heat stroke": "sıcak çarpması", "unconscious": "bayılma", "cardiopulmonary resuscitation": "kalp masajı",
    "choking": "solunum yolu tıkanması", "bleeding": "kanama", "chlorine": "klor", "gas leak": "gaz kaçağı",
    "water purification": "su arıtma", "hypothermia": "hipotermi", "burn": "yanık", "bone fracture": "kırık",
    "heart attack": "kalp krizi", "seizure": "nöbet", "stroke": "inme", "snake bite": "ısırık",
    "anaphylaxis": "alerji", "childbirth": "doğum", "diabetes": "diyabet", "diarrhea": "ishal",
    "medication": "ilaç", "wound": "yara", "rubble": "enkaz", "fire": "yangın", "flood": "sel",
    "landslide": "heyelan", "avalanche": "çığ", "tsunami": "tsunami", "lightning": "yıldırım",
    "radiation": "kbrn", "first aid": "ilk yardım",
}


def guide_topic(subject: str | None, question: str) -> str | None:
    """Rehberde bakılacak konu: Türkçe konu aynen, İngilizce konu karşılığı."""
    text = fold(question)
    if subject == "earthquake":
        return "deprem sonrası" if re.search(r"\bafter|\baftershock", text) else "deprem anı"
    if subject == "first aid" and re.search(r"\b(emergency|disaster|go) ?(kit|bag)", text):
        return "afet çantası"
    return GUIDE_TOPICS.get(subject, subject)
