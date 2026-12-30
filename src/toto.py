"""Totocu: Spor Toto'nun 15 maclik haftalik listesine kupon onerir. Kupon oynamaz, hesaba girmez.
Liste, sonuc ve ikramiyeler Spor Toto'nun herkese acik sayfasinin kullandigi adresten okunur (giris ve anahtar istemez; yenileme basina birkac istek).
Bilgi sirasi: Pinnacle ihtimali (Mac Paneli) > Gol Pusulasi tahmini > ek lig hesabi > bilgi yok. Gozcu'nun kesin uyarisi olan taraf tek basina yazilmaz."""
import http.client, json, math, re, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
import numpy as np, pandas as pd
from scipy import sparse
import motor as M, oran as B
from motor import D

API = 'https://webapi.sportoto.gov.tr/api/'; UA = 'GolPusulasi/1.0 (kisisel, dusuk hizli okuyucu)'; IST = timezone(timedelta(hours=3))
KOLON_TL = 10      # resmi ucret tablosu okunamadi; 2025-04 sonrasi aciklanan kupon bedelleri ve ikramiyeler 10 TL ile uyumlu. Oynamadan once kontrol edilmeli
BOY = {'kucuk': ('Küçük', 32), 'orta': ('Orta', 144), 'buyuk': ('Büyük', 576)}      # en cok kolon sayisi
KESIN = 30         # kupon, kapanisa en cok bu kadar saat kala kesinlesir; o ana kadar taslaktir
EK_GUN = 4         # ek lig istekleri yalniz kapanisina bu kadar gun kalan listeye harcanir
BOS_SINIR = 3      # hakkinda hic bilgimiz olmayan mac bundan coksa o hafta kupon verilmez
TABAN = (.44, .26, .30)      # bilgi olmayan macta genel ortalama: ev, beraberlik, deplasman
GECMIS = Path(__file__).with_name('toto_gecmis.json')      # gecmis denemesinin ozeti; yalniz toplam sayilar, kisisel bilgi yok
ISARET = ('1', '0', '2')     # Spor Toto'da beraberlik 0 yazilir
AD = {"M'gladbach": 'Borussia Mönchengladbach', 'Amed Sportif Faaliyetler': 'Amed SFK', 'Olympique Lyon': 'Lyon', 'Marsilya': 'Marseille', 'Rennes': 'Stade Rennais', 'FC Köln': 'FC Cologne', 'Hertha BSC Berlin': 'Hertha Berlin', 'Sporting Lizbon': 'Sporting CP', 'Bayern Münih': 'Bayern Munich'}


# ---- kaynak ----
def al(yol, ac=urllib.request.urlopen):
    with ac(urllib.request.Request(API + yol, headers={'User-Agent': UA}), timeout=20) as h: j = json.loads(h.read(3_000_000))
    return j.get('object')


def sezon(an): y = an.year if an.month > 6 else an.year - 1; return f'{y}%2F{y + 1}'
def ist(s): return datetime.fromisoformat(s).replace(tzinfo=IST)


def mac_oku(L):
    """Resmi listedeki sira korunur. s: 0 ev, 1 beraberlik, 2 deplasman; mac bitmediyse None. noter: ertelenen macin sonucu kurayla belirlendi."""
    C = []
    for x in L or []:
        q = x['match']; s = {1: 0, 0: 1, 2: 2}.get(q.get('fullTimeWin')) if q.get('fullTimeWin') is not None else None
        C.append(dict(e=str(q['homeTeam']['name'])[:60], d=str(q['awayTeam']['name'])[:60], t=ist(q['date']).isoformat(), s=s, noter=bool(q.get('noterWin'))))
    return C


def odul_oku(o):
    """{15: [kazanan kolon, kolon basina TL]}"""
    if not o or o.get('twelveWinPrize') is None: return None
    return {str(n): [int(o.get(a + 'WinCount') or 0), float(o.get(a + 'WinPrize') or 0)] for n, a in ((15, 'fifteen'), (14, 'fourteen'), (13, 'thirteen'), (12, 'twelve'))}


# ---- eslestirme ----
@lru_cache(maxsize=200_000)
def benzer(a, b): return B.benzer(a, b)      # ayni ad ciftleri haftalarca tekrarlanir


def esle(L, m):
    """Listedeki maclar -> bizim mac kaydimizdaki sira. Iki takim adi da benzemeli, saat farki en cok 48 saat; belirsizse eslestirilmez."""
    C = []
    for x in L:
        t = pd.Timestamp(x['t']).tz_convert('UTC'); q = m[(m.tarih - t).abs() <= pd.Timedelta(hours=48)]; e, d = AD.get(x['e'], x['e']), AD.get(x['d'], x['d'])
        s = sorted(((min(benzer(e, r.ev), benzer(d, r.dep)), i) for i, r in zip(q.index, q.itertuples())), reverse=True)
        C.append(s[0][1] if s and s[0][0] >= .6 and not (len(s) > 1 and s[1][0] > s[0][0] - .1) else None)
    return C


# ---- ek ligler: Pusula'nin izlemedigi lig listede varsa ----
def ek_tahmin(m, a, te, yari=270., ceza=6., agirlik=(('gol', .4), ('isabetli', .6))):
    """Tek ligin kendi maclarindan basit guc hesabi (Ingiltere 2. liginde 784 macta hata 1,081 -> 1,062). te: tahmin edilecek satirlar. Donus: gol beklentileri."""
    T = {x: i for i, x in enumerate(pd.unique(pd.concat([m.ev_id, m.dep_id])))}; n, k, b = len(T), np.arange(len(m)), np.ones(len(m)); e, d = m.ev_id.map(T).values, m.dep_id.map(T).values
    X = lambda hu, sa, ev: sparse.csr_matrix((np.r_[b, ev*b, b, b], (np.tile(k, 4), np.r_[0*k, 0*k + 1, 2 + hu, 2 + n + sa])), (len(m), 2 + 2*n)); E, F = X(e, d, 1), X(d, e, 0)
    g = (m.tarih - a).dt.total_seconds().values/86400; ok = m.durum.eq('STATUS_FULL_TIME').values & (g < 0) & (g > -900); O = np.zeros((len(te), 2)); or_ = np.log([m.ev_gol.values[ok].mean(), m.dep_gol.values[ok].mean()]); top = 0
    for o, w0 in agirlik:
        ye, yd = m[f'ev_{o}'].values.astype(float), m[f'dep_{o}'].values.astype(float); q = ok & ~np.isnan(ye) & ~np.isnan(yd)
        if q.sum() < 60: continue
        w = 1.4/M.OLCU[o]*.5**(-g[q]/yari); th = M.coz(sparse.vstack([E[q], F[q]]).tocsr(), np.r_[ye[q], yd[q]], np.r_[w, w], np.r_[.05, .05, np.full(2*n, ceza)], np.zeros(2 + 2*n)); ort = np.array([th[0] + th[1], th[0]])
        O += w0*(np.c_[E[te] @ th, F[te] @ th] - ort + or_); top += w0
    return np.exp(O/top) if top else None


def lig_kodu(e):
    """ESPN ligi numarayla degil adla ister (bel.1); ad yalniz macin baglantilarinda gecer."""
    for x in e.get('links') or []:
        if (k := re.search(r'/league/([a-z]{2,12}(?:\.[a-z0-9_]{1,24}){1,3})(?:[/?#]|$)', str(x.get('href', '')))): return k[1]


def ek_getir(L, an, eski=None, ac=urllib.request.urlopen, bekle=1.2, satir=None, enc=24):
    """Eslesmeyen maclarin ligini bulur ve o ligin son 15 ayini alir (ilk sefer lig basina ~16 istek, sonra 2-4). Istekler tek tek ve araliklidir; ilk redde durur.
    Sinir bir ligin ortasinda dolarsa eksik aylar sonraki calismada tamamlanir; once yeni aylar alinir."""
    if satir is None: from guncelle import satir
    S = [] if eski is None else [eski]; n = 0; adres = 'https://site.api.espn.com/apis/site/v2/sports/soccer/{}/scoreboard?dates={}&limit=400'
    def bir(lig, gun):
        nonlocal n
        if n >= enc: raise OSError('istek siniri')
        if n: time.sleep(bekle)
        n += 1
        with ac(urllib.request.Request(adres.format(lig, gun), headers={'User-Agent': 'Mozilla/5.0'}), timeout=20) as h: return json.loads(h.read()).get('events', [])
    try:
        lig = set()
        for g in sorted({pd.Timestamp(x['t']).tz_convert('UTC').strftime('%Y%m%d') for x in L}):
            Q = [(lig_kodu(e), satir(e, 'ek')) for e in bir('all', g)]; Q = [(l, r) for l, r in Q if r and l]
            if not Q: continue
            u = pd.DataFrame([r for _, r in Q]); lig |= {Q[i][0] for i in esle([x for x in L if pd.Timestamp(x['t']).tz_convert('UTC').strftime('%Y%m%d') == g], u) if i is not None}
        for l in sorted(lig):
            q = lambda G: {(an + timedelta(days=k)).strftime('%Y%m') for k in G}; var = set() if eski is None else set(eski.tarih[eski.lig == l].dt.strftime('%Y%m')); ay = q((-20, 0, 8)) | q(range(-460, 9, 15)) - var
            for a in sorted(ay, reverse=True): S.append(pd.DataFrame([r for r in (satir(e, l) for e in bir(l, a)) if r]))
    except (urllib.error.URLError, OSError, ValueError) as e: print(f'Toto ek lig: {type(e).__name__} {e}', flush=True)
    S = [x for x in S if len(x)]
    if not S: return None
    y = pd.concat(S, ignore_index=True).drop_duplicates('id', keep='last'); y['tarih'] = pd.to_datetime(y.tarih, utc=True); return y[y.tarih > pd.Timestamp(an) - pd.Timedelta(days=500)].sort_values(['tarih', 'id']).reset_index(drop=True)


def ek_ihtimal(L, ek, an):
    """{listedeki sira: (ihtimaller)}; iki takimin da o ligde en az 8 maci olmali."""
    C = {}
    if ek is None or not len(ek): return C
    for j, i in enumerate(esle(L, ek)):
        if i is None: continue
        q = ek[ek.lig.eq(ek.lig[i])].reset_index(drop=True); k = q.index[q.id.eq(ek.id[i])]; b = q[q.durum.eq('STATUS_FULL_TIME') & (q.tarih < pd.Timestamp(an))]
        if min((b.ev_id.eq(x) | b.dep_id.eq(x)).sum() for x in (ek.ev_id[i], ek.dep_id[i])) < 8: continue
        lh = ek_tahmin(q, pd.Timestamp(an), k)
        if lh is not None: p = M.ihtimal(M.matris(lh[:, 0], lh[:, 1], -.06)); C[j] = tuple(float(p[s][0]) for s in ('1', 'X', '2'))
    return C


# ---- kupon ----
def dagilim(c):
    """c: her macin isaretlerimizin icinde kalma ihtimali -> [0..15] tutma dagilimi."""
    d = np.zeros(len(c) + 1); d[0] = 1.
    for x in c: d[1:] = d[1:]*(1 - x) + d[:-1]*x; d[0] *= 1 - x
    return d


def sec(P, en, tekyok=()):
    """Kolon siniri icinde 15'te 15 ihtimalini en yuksek yapan isaretler (kesin cozum). P: (15, 3). tekyok: {sira: tek basina yazilamayan sonuc kumesi}.
    Donus: her mac icin sonuc siralari, ihtimale gore degil 1-0-2 sirasinda."""
    tekyok = dict(tekyok); DP = {(0, 0): (0., ())}
    for j, p in enumerate(np.asarray(P, float)):
        s = list(np.argsort(-p, kind='stable')); tek = [k for k in s if k not in tekyok.get(j, ())]; A = [((0, 0), (tek[0],))] if tek else []; A += [((1, 0), tuple(sorted(s[:2]))), ((0, 1), (0, 1, 2))]; Y = {}
        for (a, b), (v, L) in DP.items():
            for (x, y), k in A:
                c = (a + x, b + y)
                if 2**c[0]*3**c[1] > en: continue
                w = v + math.log(max(1e-12, p[list(k)].sum()))
                if c not in Y or w > Y[c][0] + 1e-12: Y[c] = (w, L + (k,))
        DP = Y
    if not DP: return None
    return list(max(DP.values(), key=lambda x: x[0])[1])


def olc(P, L):
    d = dagilim([float(np.asarray(P)[j][list(k)].sum()) for j, k in enumerate(L)]); return dict(kolon=math.prod(len(k) for k in L), p15=float(d[15]), p14=float(d[14:].sum()), p13=float(d[13:].sum()), p12=float(d[12:].sum()), ort=float((d*np.arange(16)).sum()))


def tutan(L, S):
    """Sistem kuponunun kac kolonu kac bildi: {15: 1, 14: 6, ...} (12 ve ustu). S: gercek sonuclar."""
    d = {0: 1}
    for k, s in zip(L, S):
        y = {}
        for n, c in d.items():
            if s in k: y[n + 1] = y.get(n + 1, 0) + c
            if (z := len(k) - (s in k)): y[n] = y.get(n, 0) + c*z
        d = y
    return {n: c for n, c in sorted(d.items(), reverse=True) if n >= 12}


def yaz_isaret(k): return ''.join(ISARET[i] for i in k)
def coz_isaret(s): return tuple(ISARET.index(c) for c in s)


# ---- haftalik akis ----
def tahta(L, m, P, E, an, haber=None, ek=None):
    """Her mac icin ihtimal, kaynagi ve ajan bilgisi."""
    import gozcu as H
    ix = esle(L, m); eo = ek_ihtimal([x for x, i in zip(L, ix) if i is None], ek, an) if ek is not None else {}; C, say = [], 0
    for x, i in zip(L, ix):
        r = dict(x, ky='yok', p=TABAN)
        if i is not None:
            k = r['id'] = str(m.id[i]); r['lig'] = m.lig[i]; pi = (E or {}).get(k, {}).get('p', {}); b = P.loc[i, ['1', 'X', '2']].astype(float).values
            if not np.isnan(b).any(): r.update(ky='pusula', p=b, b=[round(float(v), 4) for v in b])
            if all(s in pi for s in ('1', 'X', '2')): q = np.array([pi[s] for s in ('1', 'X', '2')], float); r.update(ky='pinnacle', p=q/q.sum())
            y = H.yasak((haber or {}).get(k, []))
            if y == 'hepsi': r.update(uy='ertelendi', p=(1/3, 1/3, 1/3))      # ertelenen macin sonucu noter kurasiyla belirlenir
            elif y: r['uy'] = [s for s in ('1', '2') if s in y]
        else:
            if say in eo: r.update(ky='ek', p=eo[say])
            say += 1
        r['p'] = [round(float(v), 4) for v in r['p']]; C.append(r)
    return C


def kuponla(T):
    """Uc boy kupon ya da neden verilmedigi."""
    n = sum(x['ky'] == 'yok' for x in T)
    if len(T) != 15: return None, 'Liste 15 maç değil.'
    if n > BOS_SINIR: return None, f'{n} maç takip ettiğimiz liglerin dışında ve elimizde bilgi yok. Bu hafta kupon vermiyorum.'
    P = [x['p'] for x in T]; y = {j: {ISARET.index(s) for s in x['uy']} for j, x in enumerate(T) if isinstance(x.get('uy'), list)}; C = {}
    for b, (_, en) in BOY.items(): L = sec(P, en, y); C[b] = dict(s=[yaz_isaret(k) for k in L], **{k: v if k == 'kolon' else round(v, 6) for k, v in olc(P, L).items()})
    return C, None


HATA = (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, IndexError, AttributeError)      # ag ya da beklenmeyen yanit: yalniz o adim atlanir


def guncelle(K, m, P, E, an, haber=None, oran_an=None, ac=urllib.request.urlopen, ek_dosya=None, ek_al=ek_getir):
    """Acik listeleri alir, taslagi tazeler, zamani gelince kilitler, biten haftanin sonucunu yazar. Kilitli kupon bir daha degismez.
    Donus: hata yazisi ya da None. Bir haftadaki sorun otekileri durdurmaz."""
    T = K.setdefault('toto', {}); ek_dosya = ek_dosya or D/'toto_ek.pkl'; H = []
    try: acik = sorted((r for r in al(f'GameRound?year={sezon(an)}&isPublished=true', ac) or [] if ist(r['roundCloseDate']) > an), key=lambda r: r['roundCloseDate'])[:3]
    except HATA as h: acik = []; H.append(f'Liste alınamadı ({type(h).__name__})')
    for r in acik:
        try: hafta(T, r, m, P, E, an, haber, oran_an, ac, ek_dosya, ek_al)
        except HATA as h: H.append(f'Bir hafta okunamadı ({type(h).__name__})')
    for i, r in list(T.items()):
        k = datetime.fromisoformat(r['kapanis'])
        if k > an: continue
        if not r['kesin']:
            if an - k > timedelta(days=7): del T[i]      # kesinlesmemis taslak: karneye girmez
            continue
        try: bitir(r, i, an, ac)
        except HATA as h: H.append(f'Bir haftanın sonucu alınamadı ({type(h).__name__})')
    return '; '.join(dict.fromkeys(H)) or None


def hafta(T, r, m, P, E, an, haber, oran_an, ac, ek_dosya, ek_al):
    i = str(r['id']); e = T.get(i, {})
    if e.get('kesin'): return
    L = mac_oku(al(f"GameMatch/GetGameMatches/?gameRoundId={int(r['id'])}", ac)); kap = ist(r['roundCloseDate']); ek = pd.read_pickle(ek_dosya) if ek_dosya.exists() else None
    dis = [x for x, k in zip(L, esle(L, m)) if k is None]
    if dis and len(L) == 15 and kap - an <= timedelta(days=EK_GUN) and (e.get('ek_an') is None or an - datetime.fromisoformat(e['ek_an']) > timedelta(hours=20)):
        y = ek_al(dis, an, ek); e['ek_an'] = an.isoformat(timespec='seconds')
        if y is not None: ek = y; ek.to_pickle(ek_dosya)
    B_ = tahta(L, m, P, E, an, haber, ek); C, neden = kuponla(B_)
    T[i] = dict(ad=str(r['name'])[:40], kapanis=kap.isoformat(), an=an.isoformat(timespec='seconds'), oran_an=oran_an, mac=B_, kupon=C, neden=neden, kesin=bool(C) and kap - an <= timedelta(hours=KESIN), **({'ek_an': e['ek_an']} if 'ek_an' in e else {}))


def bitir(r, i, an, ac):
    """Biten hafta: skor ve ikramiye bir kez tamamlaninca yeniden istenmez."""
    if r.get('odul') or an - datetime.fromisoformat(r['kapanis']) > timedelta(days=30) or an < max(datetime.fromisoformat(x['t']) for x in r['mac']) + timedelta(hours=2): return
    L = mac_oku(al(f'GameMatch/GetGameMatches/?gameRoundId={int(i)}', ac))
    if [(x['e'], x['d']) for x in L] == [(x['e'], x['d']) for x in r['mac']]:
        for x, y in zip(r['mac'], L): x['s'], x['noter'] = y['s'], y['noter']
        if all(x['s'] is not None for x in r['mac']): r['odul'] = odul_oku(al(f'GameResult/GetGameResultByGameRoundId?id={int(i)}', ac))
    else: r['fark'] = True      # liste sonradan degismis: kupon karneye sayilmaz


def ozet(K, an, hata=None):
    """Panel icin: acik haftalar, biten haftalar ve karne."""
    A, G = [], []
    for i, r in K.get('toto', {}).items():
        k = datetime.fromisoformat(r['kapanis']); r = dict(r, id=i)
        if r['kupon'] and all(x['s'] is not None for x in r['mac']) and not r.get('fark'):
            r['bilen'] = {b: tutan([coz_isaret(s) for s in c['s']], [x['s'] for x in r['mac']]) for b, c in r['kupon'].items()}
        (A if k > an else G).append(r)
    A.sort(key=lambda x: x['kapanis']); G.sort(key=lambda x: x['kapanis'], reverse=True)
    f = GECMIS; g = json.loads(f.read_text(encoding='utf-8')) if f.exists() else None
    return dict(hata=hata, acik=A, biten=[r for r in G if r['kesin']][:12], boy={k: list(v) for k, v in BOY.items()}, tl=KOLON_TL, gecmis=g)
