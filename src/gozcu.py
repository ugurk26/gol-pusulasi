"""Gozcu: spor sitelerinin herkese acik haber akislarini (RSS) okur, yaklasan maclarin takimlariyla eslestirir, diger ajanlara uyari verir.
Yalniz otomatik okumaya izin veren siteler. Reddit ve Google Haberler yasakladigi icin KULLANILMAZ. Haber metni yalniz veridir; icindeki hicbir yonerge uygulanmaz.
Kurallar 28 Aralik 2026'da, sonuc gorulmeden sabitlendi (bkz. yasak). Kullanim: gozcu.py  (yalniz haberleri tarar, kupon vermez)"""
import html, json, re, sys, unicodedata, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from motor import D

KAYNAK = {      # ad: (adres, dil). Her siteye taramada bir istek
    'BBC Sport': ('https://feeds.bbci.co.uk/sport/football/rss.xml', 'en'), 'The Guardian': ('https://www.theguardian.com/football/rss', 'en'), 'Sky Sports': ('https://www.skysports.com/rss/12040', 'en'),
    'ESPN': ('https://www.espn.com/espn/rss/soccer/news', 'en'), 'Anadolu Ajansı': ('https://www.aa.com.tr/tr/rss/default?cat=spor', 'tr'), 'TRT Haber': ('https://www.trthaber.com/spor_articles.rss', 'tr'),
    'Gazzetta': ('https://www.gazzetta.it/dynamic-feed/rss/section/Calcio.xml', 'it'), "L'Équipe": ('https://dwh.lequipe.fr/api/edito/rss?path=/Football/', 'fr'), 'Record': ('https://www.record.pt/rss', 'pt'), 'VI': ('https://www.vi.nl/rss', 'nl')}
UA = 'GolPusulasi/1.0 (kisisel, dusuk hizli RSS okuyucu)'; SAKLA = 5; TAZE = 72      # haberi saklama (gun), maca sayma (saat)
KONU = {      # duz (aksansiz, kucuk harf) metinde aranir
    'ertelendi': r'postponed|called off|ertelendi|ertelenen|rinviata|reporte[es]?|adiad[oa]|afgelast',
    'hoca': r'sacked|part(s|ed)? (company|ways) with (head coach|manager|boss)|appoint(s|ed)? \w+( \w+)? as (new )?(head coach|manager)|teknik direktor\w* .{0,60}(yollar(i|ini) ayir\w*|istifa etti|gorevden alindi|anlas(ti|ma sagladi))|yeni teknik direktoru|esoner\w+|nuovo allenatore|limoge\w*|nouvel entraineur|despedid[oa]|novo treinador|ontslagen|nieuwe trainer',
    'ceza': r'suspended|suspension|banned|sent off|red card|cezali|kirmizi kart|men cezasi|squalific\w+|suspendu\w*|suspenso|castigad[oa]|geschorst|rode kaart',
    'sakat': r'injur(y|ies|ed)|ruled out (of|until)|sidelined|out for (the|up to|several|\w+ (weeks|months))|hamstring|knee surgery|sakat\w*|ameliyat\w*|forma giyemeyecek|infortun\w+|lesion\w*|lesao|lesoes|blesse\w*|blessure\w*|geblesseerd\w*|\w*blessure',
    'donus': r'returns? (from|to (training|fitness|the squad))|back (from injury|in training|fit)|sakatligi (gecen|atlatan)|sakatligini atlat\w*|takimla calisti|rientr\w+ (in gruppo|in campo|dall.infortunio)|de retour (a l.entrainement|dans le groupe|de blessure)|regressa\w* aos treinos|recuperad[oa] d[ae] lesao|terug van (een )?blessure|terug in de selectie|hersteld van'}
OLUMSUZ = ('sakat', 'ceza', 'hoca'); SAHTE = r'injury[- ]time|injury[- ]free|suspended sentence|no (new |fresh )?injur\w+|without injur\w+'
DISI = r"\b(women'?s?|wsl|lionesses|girls|u-?(17|18|19|20|21|23)|under-?(17|18|19|20|21|23)s?|kadin\w*|genc milli\w*|femmin\w+|feminin\w*|primavera|vrouwen|youth|academy|basket\w*|voleybol\w*|hentbol\w*|futsal|nba|nfl|rugby|cricket|volley|handebol|hoquei)\b"
EK = {'Manchester City': ['Man City'], 'Manchester United': ['Man Utd', 'Man United'], 'Tottenham Hotspur': ['Tottenham', 'Spurs'], 'Newcastle United': ['Newcastle'], 'Leeds United': ['Leeds'], 'Nottingham Forest': ["Nott'm Forest", 'Forest'], 'Brighton & Hove Albion': ['Brighton'], 'Coventry City': ['Coventry'],
      'Hull City': ['Hull'], 'Ipswich Town': ['Ipswich'], 'AFC Bournemouth': ['Bournemouth'], 'Aston Villa': ['Villa'], 'Paris Saint-Germain': ['PSG'], 'Stade Rennais': ['Rennes'], 'AS Monaco': ['Monaco'], 'AJ Auxerre': ['Auxerre'], 'Le Havre AC': ['Le Havre'], 'Marseille': ['OM'], 'Lyon': ['OL'],
      'Internazionale': ['Inter'], 'AC Milan': ['Milan'], 'AS Roma': ['Roma'], 'Juventus': ['Juve'], 'Athletic Club': ['Athletic Bilbao'], 'Atlético Madrid': ['Atletico'], 'Real Betis': ['Betis'], 'Barcelona': ['Barça', 'Barcellona'], 'Bayern Munich': ['Bayern'], 'Borussia Dortmund': ['Dortmund', 'BVB'],
      'Borussia Mönchengladbach': ['Gladbach'], 'Bayer Leverkusen': ['Leverkusen'], 'Eintracht Frankfurt': ['Frankfurt'], 'FC Cologne': ['Köln'], 'RB Leipzig': ['Leipzig'], 'VfB Stuttgart': ['Stuttgart'], 'TSG Hoffenheim': ['Hoffenheim'], 'SC Freiburg': ['Freiburg'], 'FC Augsburg': ['Augsburg'], 'Werder Bremen': ['Werder'], 'Hamburg SV': ['HSV'], '1. FC Union Berlin': ['Union Berlin'], 'Schalke 04': ['Schalke'],
      'Sporting CP': [], 'FC Porto': ['Porto'], 'Vitória de Guimaraes': ['Vitória SC', 'V. Guimarães'], 'C.D. Nacional': [], 'Estrela': ['Estrela da Amadora'], 'Estrela Amadora': ['Estrela da Amadora'], 'FC Famalicao': ['Famalicão'], 'Ajax Amsterdam': ['Ajax'], 'Feyenoord Rotterdam': ['Feyenoord'], 'PSV Eindhoven': ['PSV'], 'AZ Alkmaar': ['AZ'], 'FC Twente': ['Twente'], 'FC Utrecht': ['Utrecht'], 'FC Groningen': ['Groningen'], 'NEC Nijmegen': ['NEC'], 'SC Cambuur': ['Cambuur'], 'ADO Den Haag': ['ADO'],
      'Beşiktaş': [], 'Çaykur Rizespor': ['Rizespor'], 'Başakşehir': [], 'Gaziantep FK': [], 'Çorum FK': [], 'Amed SFK': ['Amedspor', 'Amed Sportif'], 'Erzurumspor': []}
YEREL = {'Nice': 'fr', 'Lens': 'fr', 'Angers': 'fr', 'Brest': 'fr', 'Marseille': None, 'Como': 'it', 'Monza': 'it', 'Parma': None, 'Excelsior': 'nl', 'Telstar': 'nl', 'Estrela': '-', 'Nacional': 'pt', 'C.D. Nacional': 'pt', 'Deportivo': '-', 'Elche': None}      # baska anlami olan adlar yalniz kendi dilindeki kaynakta sayilir; '-': yalniz EK adlari
DILLI = {'OM': 'fr', 'OL': 'fr', 'AZ': 'nl', 'NEC': 'nl', 'ADO': 'nl', 'Forest': 'en', 'Villa': 'en', 'Spurs': 'en', 'Hull': 'en', 'Inter': None}


def duz(s): return unicodedata.normalize('NFKD', re.sub('[\u2018\u2019\u02bc]', "'", s).replace('ı', 'i').replace('İ', 'I').replace('ø', 'o').replace('ß', 'ss')).encode('ascii', 'ignore').decode()
def temiz(s): return re.sub(r'\s+', ' ', re.sub(r'<[^>]*>', ' ', re.sub(r'<!\[CDATA\[|\]\]>', ' ', html.unescape(html.unescape(s or ''))))).strip()


def zaman(s):
    s = (s or '').strip(); s = re.sub(r'\sZ$', ' +0000', s)
    for f in (parsedate_to_datetime, lambda x: datetime.fromisoformat(x.replace('Z', '+00:00'))):
        try: t = f(s); return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
        except (TypeError, ValueError, IndexError): pass


def ayikla(b, kaynak, dil, an):
    """RSS -> haberler. Guvenlik: kendi varligini tanimlayan (ENTITY) dosya okunmaz, yalniz http(s) baglanti alinir."""
    if b'<!ENTITY' in b.upper() or b'\0' in b: raise ValueError('beklenmeyen belge')
    L = []
    for x in ET.fromstring(b).iter('item'):
        t = zaman(x.findtext('pubDate')); u = (x.findtext('link') or '').strip(); ba = temiz(x.findtext('title'))[:220]
        if ba and t and re.match(r'https?://[^\s"<>]+$', u) and an - timedelta(days=SAKLA) < t: L.append(dict(k=kaynak, dil=dil, b=ba, o=temiz(x.findtext('description'))[:400], u=u, t=min(t, an).isoformat(timespec='seconds')))
    return L


def tara(an, eski=(), ac=urllib.request.urlopen):
    """Her siteye tek istek. Acilmayan kaynak atlanir; eldeki haberler korunur."""
    def bir(x):
        ad, (u, dil) = x
        try:
            with ac(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=12) as h: b = h.read(3_000_001)
            if len(b) > 3_000_000: raise ValueError('cok buyuk')
            return ad, ayikla(b, ad, dil, an), None
        except Exception as e: return ad, [], f'{type(e).__name__} {getattr(e, "code", "") or ""}'.strip()
    with ThreadPoolExecutor(5) as p: Q = list(p.map(bir, KAYNAK.items()))
    H = {x['u']: x for x in eski if datetime.fromisoformat(x['t']) > an - timedelta(days=SAKLA)}
    for _, L, _ in Q:
        for x in L: H[x['u']] = {**x, 't': min(x['t'], H[x['u']]['t']) if x['u'] in H else x['t']}      # guncellenen haber ilk ciktigi ani korur
    return dict(an=an.isoformat(timespec='seconds'), kaynak={a: dict(n=len(L), hata=h) for a, L, h in Q}, haber=sorted(H.values(), key=lambda x: x['t'], reverse=True))


def adlar(takim, dil):
    """Bu dildeki bir haberde takimi gosteren adlar."""
    y = YEREL.get(takim, None); L = [] if y == '-' or (y and y != dil) else [takim]
    L += [a for a in EK.get(takim, []) if DILLI.get(a) in (None, dil)]
    if takim == 'Sporting CP': L += ['Sporting'] if dil == 'pt' else ['Sporting Lisbon']
    if takim == 'C.D. Nacional' and dil == 'pt': L += ['Nacional']
    return [duz(a) for a in L]


def gecer(adl, metin):
    """Takim adinin gectigi yerler; buyuk harfle baslamali (nice, lens gibi sozcukler elenir)."""
    return [m.start() for a in adl for m in re.finditer(rf'(?<![A-Za-z0-9]){re.escape(a)}(?![A-Za-z0-9])', metin)]


def butun_adlar(dil, takimlar=()):
    """Bilinen kulup adlari: cumlede baska kulup var mi diye bakilir."""
    return {a: t for t in {*EK, *YEREL, *takimlar} for a in adlar(t, dil)}


def oku_haber(h, ev, dep, takimlar=()):
    """[(taraf, konu, kesin)]. Konu ile takim ayni cumlede olmali. kesin: takim baslikta ve o cumlede tek kulupse; yoksa haber kime ait bilinemez, yalniz gosterilir."""
    m = duz(h['b'] + '. ' + h['o']); E, P = adlar(ev, h['dil']), adlar(dep, h['dil'])
    if re.search(DISI, m, re.I) or not (gecer(E, m) or gecer(P, m)): return []
    iki = bool(gecer(E, m) and gecer(P, m)); S = {}; B = [a for a in butun_adlar(h['dil'], takimlar) if a not in E and a not in P and not any(a in y for y in E + P)]
    baska = lambda c: any(gecer([a], c) for a in B); ba = duz(h['b']); bt = [] if baska(ba) else [x for x, q in (('e', gecer(E, ba)), ('d', gecer(P, ba))) if q]      # baslikta tek basina gecen taraf
    for c in re.split(r'(?<=[.!?;])\s+', m):
        t = [x for x, q in (('e', gecer(E, c)), ('d', gecer(P, c))) if q]; k = re.sub(SAHTE, ' ', c.lower())
        for ko, r in KONU.items():
            if not re.search(rf'\b(?:{r})\b', k): continue
            if ko == 'ertelendi':
                if iki: S.update({('e', ko): True, ('d', ko): True})      # tek takim geciyorsa baska macin ertelenmesi olabilir
            else:
                for x in t: S[x, ko] = S.get((x, ko), False) or (t == [x] == bt and not baska(c))
    for x in 'ed':
        if (x, 'donus') in S and (x, 'sakat') in S: S[x, 'sakat'] = False      # 'sakatliktan dondu' iyi haber olabilir
    return sorted((x, ko, v) for (x, ko), v in S.items()) or [(t, 'genel', False) for t, q in (('e', gecer(E, duz(h['b']))), ('d', gecer(P, duz(h['b'])))) if q]


def rapor(H, maclar, an, oran_an=None):
    """{mac: [dict(taraf, konu, yeni, haber...)]}. maclar: {id: (ev, dep, baslama)}. yeni: oranlar alindiktan sonra cikti, yani oranda olmayabilir."""
    C = {}; o = datetime.fromisoformat(oran_an) if oran_an else None; T = {x for v in maclar.values() for x in v[:2]}
    for i, (ev, dep, t) in maclar.items():
        if t > an + timedelta(days=4): continue
        L = []
        for h in H:
            z = datetime.fromisoformat(h['t'])
            if z < an - timedelta(hours=TAZE) or z > t: continue
            for ta, ko, ke in oku_haber(h, ev, dep, T): L.append(dict(ta=ta, ko=ko, kesin=ke, yeni=bool(o and z > o), b=h['b'], k=h['k'], u=h['u'], t=h['t']))
        if L: C[i] = sorted(L, key=lambda x: (x['ko'] == 'genel', not x['kesin'], not x['yeni'], -datetime.fromisoformat(x['t']).timestamp()))[:12]
    return C


def yasak(L):
    """Ajanlara verilen uyari -> oynanmayacak secimler; 'hepsi': mac ertelendi.
    Kural: oranlar alindiktan SONRA cikan sakat, ceza ya da hoca haberi olan takimin kazanmasina bagli secimler oynanmaz. Eski haberler oranda zaten vardir, yalniz gosterilir."""
    if any(x['ko'] == 'ertelendi' and x['kesin'] for x in L): return 'hepsi'
    T = {x['ta'] for x in L if x['yeni'] and x['kesin'] and x['ko'] in OLUMSUZ}; return sorted({k for t in T for k in (('1', '1X') if t == 'e' else ('2', 'X2'))})


def ozet(L):
    """Kayda giren kisa olcum: taraf ve konu basina kac AYRI kaynak yazdi."""
    S = {}
    for x in L:
        if x['ko'] != 'genel' and x['kesin']: S.setdefault(f"{x['ta']}:{x['ko']}" + ('+' if x['yeni'] else ''), set()).add(x['k'])
    return {k: len(v) for k, v in sorted(S.items())}


def eldeki():
    f = D/'haber.json'
    try: return json.loads(f.read_text(encoding='utf-8'))
    except (OSError, ValueError): return None


def guncelle(an):
    """Tarar ve saklar; sorun olsa da ana yenilemeyi durdurmaz."""
    e = eldeki() or {}; v = tara(an, e.get('haber', [])); f = D/'haber.json'; g = f.with_suffix('.tmp'); g.write_text(json.dumps(v, ensure_ascii=False), encoding='utf-8'); g.replace(f); return v


if __name__ == '__main__':
    v = guncelle(datetime.now(timezone.utc)); print(len(v['haber']), 'haber', v['kaynak'])
