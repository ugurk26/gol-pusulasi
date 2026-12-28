"""Gol Pusulasi - ajanlar: her biri kendi kuraliyla gunde en cok bir SANAL kupon verir. Gercek bahis oynamaz, hicbir siteye baglanmaz.
Kurallar 26 Aralik 2026'da, gecmis denemesinden ONCE sabitlendi; sonuca bakip degistirilmez (yoksa karne anlamini yitirir).
Bekci, ilk bes ajanin denemesinden sonra eklendi; kurali (en az %3 pay) paneldeki 'en az oran' ile aynidir.
havuz: [dict(id, o={secim: iddaa orani}, p={secim: Pinnacle ihtimali}, b={secim: Pusula ihtimali}, yasak=Gozcu'nun uyardigi secimler ya da 'hepsi')]
28 Aralik 2026: Gozcu eklendi (kullanici istegi). Ajanlarin yontemi ayni; yalniz uyarilan secimleri oynamazlar. Etkisi olculsun diye ayni kuponlarin
Gozcu'suz ikizi K['ajan_habersiz'] icinde ayrica tutulur."""
KASA, TUTAR = 1000, 50
SONUC = ('1', 'X', '2', '1X', '12', 'X2'); GOL = ('U15', 'A15', 'U25', 'A25', 'U35', 'A35', 'KGV', 'KGY')
# ad, tek cumlelik yontem, ayak sayisi, uygunluk(o, p, b, secim), puan(o, p, b)
AJAN = {
    'kaptan': ('Kaptan', 'Sakin oynar: oranı en az 1,15 olan, tutma ihtimali en yüksek 2 maçı seçer.', 2, lambda o, p, b, k: o >= 1.15, lambda o, p, b: p),
    'dumenci': ('Dümenci', 'Pinnacle ile Gol Pusulası aynı takımı gösteriyorsa oynar, 2 maç.', 2, lambda o, p, b, k: k in SONUC and o >= 1.25 and min(p, b) >= .55, lambda o, p, b: min(p, b)),
    'golcu': ('Golcü', 'Kazananla ilgilenmez: yalnız alt/üst ve karşılıklı gol, 2 maç.', 2, lambda o, p, b, k: k in GOL and p >= .55 and o >= 1.25, lambda o, p, b: o*p),
    'sarraf': ('Sarraf', 'Oranı tartar: iddaa’nın en az kestiği tek seçimi bulur.', 1, lambda o, p, b, k: p >= .4, lambda o, p, b: o*p),
    'kasif': ('Kâşif', 'Cesurdur: 3 maçla yüksek oran arar, sık kaybeder.', 3, lambda o, p, b, k: p >= .45 and o >= 1.5, lambda o, p, b: o*p),
    'bekci': ('Bekçi', 'Oran değerinden yüksek değilse oynamaz. Neredeyse hep pas geçer.', 1, lambda o, p, b, k: p >= .3 and o*p >= 1.03, lambda o, p, b: o*p),
}


def kuponlar(havuz):
    """{ajan: [ayaklar] ya da None (pas)}. Bir macdan en cok bir secim; yeterli mac yoksa pas."""
    S = {}
    for a, (_, _, n, uygun, puan) in AJAN.items():
        en = []
        for m in havuz:
            y = m.get('yasak') or ()
            if y == 'hepsi': continue
            q = [(puan(o, m['p'][k], m['b'][k]), m['p'][k], k, o) for k, o in m['o'].items() if k not in y and m['p'].get(k) and m['b'].get(k) and uygun(o, m['p'][k], m['b'][k], k)]
            if q: s, p, k, o = max(q); en.append((s, m['id'], k, o, p))
        en.sort(key=lambda x: (-x[0], x[1])); S[a] = [dict(id=i, k=k, o=o, p=round(float(p), 4)) for _, i, k, o, p in en[:n]] if len(en) >= n else None
    return S


def bakiye(K, a, sonuc, tuttu, kol='ajan'):
    """Ajanin elindeki sanal para. sonuc[id]: [ev, dep, korner] / 'iptal' / yok; bekleyen kuponun tutari dusulmustur."""
    b = KASA
    for G in K.get(kol, {}).values():
        if a not in G: continue
        o, d = 1., 't'
        for x in G[a]['s']:
            r = sonuc.get(x['id'])
            if r is None: d = d if d == 'y' else 'a'
            elif r != 'iptal': o, d = o*x['o'], d if tuttu(x['k'], *r) else 'y'
        b += -G[a]['tutar'] + (G[a]['tutar']*o if d == 't' else 0)
    return b


def ver(K, gun, havuz, an, oran_an, sonuc=None, tuttu=None, kol='ajan'):
    """Kilitli kayit: bir ajan o gun kupon verdiyse bir daha degismez. Pas gecen ajan gun icinde yeniden bakabilir."""
    G = K.setdefault(kol, {}).setdefault(gun, {})
    for a, s in kuponlar(havuz).items():
        if a in G: continue
        if s and (sonuc is None or bakiye(K, a, sonuc, tuttu, kol) >= TUTAR):      # kasasi biten ajan durur
            G[a] = dict(s=s, tutar=TUTAR, an=an, oran_an=oran_an)
    if not G: del K[kol][gun]
    return G
