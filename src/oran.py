"""iddaa ve Pinnacle oranlari: Mac Paneli'nin kaydindan YALNIZ OKUNUR. OddsPapi istegi harcamaz, ana sistemin hicbir dosyasina yazmaz.
Sifreli bulut kaydi bellekte acilir; parola ve diger kayitlar diske yazilmaz, yazdirilmaz."""
import json, re, unicodedata, urllib.request
from difflib import SequenceMatcher
from pathlib import Path
import numpy as np, pandas as pd

ANA = Path(__file__).resolve().parents[2]/'iddaa-tahmin'; URL = 'https://raw.githubusercontent.com/ugurk26/mac-paneli/main/kayit.enc'
LIGNO = {52: 'tur.1', 7: 'uefa.champions', 17: 'eng.1', 8: 'esp.1', 35: 'ger.1', 23: 'ita.1', 34: 'fra.1', 37: 'ned.1', 238: 'por.1'}
PAZAR = {'101': {'101': '1', '102': 'X', '103': '2'}, '104': {'104': 'KGV', '105': 'KGY'}, '108': {'108': 'U15', '109': 'A15'}, '1010': {'1010': 'U25', '1011': 'A25'}, '1012': {'1012': 'U35', '1013': 'A35'}, '101902': {'101902': '1X', '101903': '12', '101904': 'X2'}}
AT = {'fc', 'afc', 'sc', 'cf', 'cd', 'ac', 'as', 'ss', 'fk', 'sk', 'sv', 'bv', 'club', 'de', 'da', 'do', 'the'}
ESAD = {'internazionale': 'inter milano', 'paris saint germain': 'psg paris saint germain', 'sporting cp': 'sporting lisbon cp', 'fc porto': 'porto'}


def sade(x):
    x = unicodedata.normalize('NFKD', str(x).replace('ı', 'i').replace('ø', 'o')).encode('ascii', 'ignore').decode().lower(); x = re.sub(r'\b([a-z])\.(?=[a-z]\.?)', r'\1', x); x = re.sub(r'[^a-z0-9]+', ' ', x).strip(); x = ESAD.get(x, x)
    return [k for k in x.split() if k not in AT] or x.split()


def benzer(a, b):
    """0-1: ortak kelime (basi tutan kisaltmalar dahil) ya da yazim benzerligi."""
    a, b = sade(a), sade(b); k, u = (a, b) if len(a) <= len(b) else (b, a); o = sum(any(x == y or min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x)) for y in u) for x in k)/len(k)
    return max(o, SequenceMatcher(None, ' '.join(a), ' '.join(b)).ratio())


def kuvvet(o):
    """Bahis payini cikarir: sum(q**k) = 1."""
    q = 1/np.asarray(o, float); a, b = .5, 4.
    for _ in range(60): k = (a + b)/2; a, b = (k, b) if (q**k).sum() > 1 else (a, k)
    return q**((a + b)/2)


def skor_gucu(p):
    """Pinnacle ihtimallerine en iyi uyan skor tablosu (ev gol, dep gol, rho). Yeterli pazar yoksa None."""
    from scipy.optimize import least_squares
    import motor as M
    K = [k for k in ('1', 'X', '2', 'U15', 'U25', 'U35', 'KGV') if k in p]
    if not {'1', 'U25'} <= set(K): return None
    def f(x): q = M.ihtimal(M.matris(np.exp(x[0]), np.exp(x[1]), x[2])); return [q[k][0] - p[k] for k in K]
    r = least_squares(f, [.3, .1, -.05], bounds=([-3, -3, -.2], [2, 2, .1])); return None if np.abs(r.fun).max() > .04 else [round(float(np.exp(r.x[0])), 4), round(float(np.exp(r.x[1])), 4), round(float(r.x[2]), 3)]


def getir(ac=urllib.request.urlopen):
    """(kayit, uyari). Once buluttaki kayit; olmazsa bu bilgisayardaki. Yeni olan kazanir."""
    A, h = [], None
    try:
        import sifre as S
        with ac(urllib.request.Request(URL, headers={'User-Agent': 'Mozilla/5.0'}), timeout=20) as r: b = r.read().decode('ascii')
        A.append(json.loads(json.loads(S.coz(b, S.parola()))['anlik.json']))
    except (Exception, SystemExit) as e: h = f'Buluttaki oran kaydı okunamadı ({type(e).__name__})'
    try: A.append(json.loads((ANA/'data/sistem/anlik.json').read_text(encoding='utf-8')))
    except (OSError, ValueError): pass
    return (max(A, key=lambda x: x['alindi']) if A else None), h


def cevir(oran):
    """Pazar kodlarini secim koduna cevirir: iddaa oranlari ve payi cikarilmis Pinnacle ihtimalleri."""
    o, p = {}, {}
    for pz, K in PAZAR.items():
        for k, a in K.items():
            v = (oran.get('iddaa', {}).get(pz) or {}).get(k)
            if v and v > 1: o[a] = float(v)
        f = oran.get('pinnacle', {}).get(pz) or {}
        if pz != '101902' and all((f.get(k) or 0) > 1 for k in K) and 1 < sum(1/f[k] for k in K) < 1.2:
            for a, v in zip(K.values(), kuvvet([f[k] for k in K])): p[a] = round(float(v), 4)
    if '1' in p: p |= {'1X': round(p['1'] + p['X'], 4), '12': round(p['1'] + p['2'], 4), 'X2': round(p['X'] + p['2'], 4)}
    return o, p


def esle(kayit, u):
    """u: yaklasan maclar. Ayni lig, ayni saat (en cok 15 dk fark) ve iki takim adi da benzer olmali; belirsizse eslestirilmez."""
    C, alinan = {}, set()
    for x in kayit['maclar']:
        t = pd.Timestamp(x['t'], tz='UTC') if pd.Timestamp(x['t']).tz is None else pd.Timestamp(x['t']); q = u[u.lig.eq(LIGNO.get(x['lig'], '?')) & ((u.tarih - t).abs() <= pd.Timedelta(minutes=15))]
        s = sorted(((min(benzer(x['ev'], r.ev), benzer(x['dep'], r.dep)), r.id) for r in q.itertuples()), reverse=True)
        if not s or s[0][0] < .6 or len(s) > 1 and s[1][0] > s[0][0] - .15 or s[0][1] in alinan: continue
        o, p = cevir(x['oran'])
        if o: C[s[0][1]] = dict(o=o, p=p); alinan.add(s[0][1])
    return C
