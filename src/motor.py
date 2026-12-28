"""Gol Pusulasi - tahmin motoru.
Takim gucleri tek bir ortak modelde (butun ligler + Avrupa kupalari) dort olcuyle kurulur: gol, isabetli sut, sut, korner.
Hersey zaman siralidir: bir macin tahmininde yalniz o haftadan onceki maclar kullanilir."""
import os, sys
for _x in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'): os.environ.setdefault(_x, '1')      # 4 is parcacigi birbirini bogmasin (alt surecler bunu devralir)
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd
from scipy import sparse
from scipy.stats import nbinom, poisson

R = Path(__file__).resolve().parent.parent; D = R/'data'
LIG = {'tur.1': 'Süper Lig', 'eng.1': 'İngiltere Premier Lig', 'esp.1': 'İspanya La Liga', 'ger.1': 'Almanya Bundesliga', 'ita.1': 'İtalya Serie A',
       'fra.1': 'Fransa Ligue 1', 'ned.1': 'Hollanda Eredivisie', 'por.1': 'Portekiz Primeira Liga', 'uefa.champions': 'Şampiyonlar Ligi'}
OLCU = {'gol': 1.4, 'isabetli': 4.5, 'sut': 12.5, 'korner': 5.}      # sabit olcek: ceza butun olculerde benzer calissin; veriden hesaplanirsa gelecek sizar
YARI, CEZA = 270., 6.      # yari omur (gun), takim gucunu lig ortalamasina ceken pay
MAXG = 10


def oku():
    m = pd.read_pickle(D/'maclar.pkl').sort_values(['tarih', 'id']).reset_index(drop=True)
    y = m.bitti & ((m.ev_gol + m.dep_gol).notna())
    hukmen = m.lig.eq('tur.1') & m.bitti & m.tarih.between('2022-07-01', '2023-07-01') & ~((m.ev_sut + m.dep_sut) > 0)      # sahaya cikilmayan maclar
    m['ok'] = y & ~hukmen & m.durum.eq('STATUS_FULL_TIME')      # uzatmali maclarda skor 90 dakika degil
    for a in ('sut', 'isabetli', 'korner'):      # istatistigi girilmemis maclar 0 degil bos sayilir
        bos = ~((m['ev_sut'].fillna(0) + m['dep_sut'].fillna(0)) > 0) | (m['ev_korner'].fillna(0) + m['dep_korner'].fillna(0) == 0)
        for p in ('ev_', 'dep_'): m.loc[bos, p + a] = np.nan
    return m


def ana_lig(m):
    d = m[~m.lig.str.startswith('uefa')]; s = pd.concat([d[['ev_id', 'lig']].set_axis(['t', 'l'], axis=1), d[['dep_id', 'lig']].set_axis(['t', 'l'], axis=1)])
    return s.groupby('t').l.last().to_dict()


class Tasarim:
    """Satir basina: yarisma ortalamasi, ev sahibi, hucum/savunma ligi, hucum/savunma takimi."""
    def __init__(s, m):
        al = ana_lig(m); T = pd.unique(pd.concat([m.ev_id, m.dep_id])); s.t = {x: i for i, x in enumerate(T)}
        Y = sorted(m.lig.unique()); L = sorted(set(al.values())) + ['diger']; y, l, t = len(Y), len(L), len(T)
        c = m.lig.map({x: i for i, x in enumerate(Y)}).values; li = {x: i for i, x in enumerate(L)}
        e = m.ev_id.map(s.t).values; d = m.dep_id.map(s.t).values; le = m.ev_id.map(lambda x: li[al.get(x, 'diger')]).values; ld = m.dep_id.map(lambda x: li[al.get(x, 'diger')]).values
        n = len(m); b = np.cumsum([0, y, y, l, l, t, t]); s.p = b[-1]; s.b = b; bir = np.ones(n); ev = 1. - m.notr.astype(float).values
        def x(hu, sa, lh, ls, evs): k = np.arange(n); return sparse.csr_matrix((np.concatenate([bir, evs, bir, bir, bir, bir]), (np.tile(k, 6), np.concatenate([c, b[1] + c, b[2] + lh, b[3] + ls, b[4] + hu, b[5] + sa]))), (n, s.p))
        s.E, s.D = x(e, d, le, ld, ev), x(d, e, ld, le, 0*ev)
        s.ceza = np.concatenate([np.full(2*y, .05), np.full(2*l, 1.), np.full(2*t, 1.)]); s.takim = slice(b[4], b[6])


def coz(X, y, w, ceza, th):
    """Agirlikli Poisson, sirt (ridge) cezali Newton."""
    for _ in range(25):
        mu = np.exp(np.clip(X @ th, -6, 5)); g = X.T @ (w*(y - mu)) - ceza*th
        H = (X.T @ X.multiply((w*mu)[:, None])).toarray(); H[np.diag_indices_from(H)] += ceza; a = np.linalg.solve(H, g); th = th + a
        if np.abs(a).max() < 1e-4: break
    return th


def yuru(ar):
    """Bir olcu icin haftalik yeniden kurulan modelle zaman sirali beklenti; son hafta gelecek maclari da kapsar."""
    olcu, yari, ceza, bas = ar; m = oku(); T = Tasarim(m); g = (m.tarih.astype('int64')//10**6).values/86400 if m.tarih.dt.unit == 'us' else m.tarih.map(lambda x: x.timestamp()).values/86400
    ye, yd = m[f'ev_{olcu}'].values, m[f'dep_{olcu}'].values; var = m.ok.values & ~np.isnan(ye) & ~np.isnan(yd)
    kat = 1.4/OLCU[olcu]; C = T.ceza.copy(); C[T.takim] *= ceza; th = np.zeros(T.p); O = np.full((len(m), 2), np.nan); simdi = pd.Timestamp.now('UTC').timestamp()/86400
    h = np.arange(pd.Timestamp(bas, tz='UTC').timestamp()/86400, g.max() + 7, 7.)
    for a in [x for x in h if x < simdi] + [simdi]:      # gecmis hafta hafta; gelecek maclar su anki bilgiyle
        te = (g >= a) & (g < a + 7) if a < simdi else g >= a
        if te.any():
            tr = var & (g < a) & (g > a - 1100); w = kat*.5**((a - g[tr])/yari)
            th = coz(sparse.vstack([T.E[tr], T.D[tr]]).tocsr(), np.concatenate([ye[tr], yd[tr]]), np.concatenate([w, w]), C, th); O[te] = np.c_[T.E[te] @ th, T.D[te] @ th]
    return O, th


def elo(m):
    al = ana_lig(m); E = {}; o = np.zeros((len(m), 2)); i = 0; K, EV = 22., 60.
    for e, d, ge, gd, ok, n in zip(m.ev_id, m.dep_id, m.ev_gol, m.dep_gol, m.ok, m.notr):
        a, b = E.get(e, 1500. if e in al else 1420.), E.get(d, 1500. if d in al else 1420.); o[i] = a, b; i += 1
        if not ok: continue
        x = 1/(1 + 10**(-(a - b + (0 if n else EV))/400)); f = ge - gd; s = .5 + .5*np.sign(f); k = K*(1 + .5*max(0, abs(f) - 1))*(s - x); E[e], E[d] = a + k, b - k
    return o


_G = np.arange(MAXG + 1); _I, _J = np.indices((MAXG + 1, MAXG + 1))


def matris(lh, la, rho):
    """Skor tablosu (n, 11, 11): Poisson + Dixon-Coles dusuk skor duzeltmesi."""
    lh, la = np.atleast_1d(lh), np.atleast_1d(la); M = poisson.pmf(_G, lh[:, None])[:, :, None]*poisson.pmf(_G, la[:, None])[:, None, :]
    M[:, 0, 0] *= 1 - lh*la*rho; M[:, 0, 1] *= 1 + lh*rho; M[:, 1, 0] *= 1 + la*rho; M[:, 1, 1] *= 1 - rho; M = np.clip(M, 1e-12, None); return M/M.sum((1, 2), keepdims=True)


# secim kodu: (grup, ad, skor kosulu)
SEC = {'1': ('sonuc', 'Maç Sonucu 1', _I > _J), 'X': ('sonuc', 'Maç Sonucu X', _I == _J), '2': ('sonuc', 'Maç Sonucu 2', _I < _J),
       '1X': ('cifte', 'Çifte Şans 1-X', _I >= _J), '12': ('cifte', 'Çifte Şans 1-2', _I != _J), 'X2': ('cifte', 'Çifte Şans X-2', _I <= _J),
       'U15': ('gol', '1,5 Üst', _I + _J > 1), 'A15': ('gol', '1,5 Alt', _I + _J < 2), 'U25': ('gol', '2,5 Üst', _I + _J > 2), 'A25': ('gol', '2,5 Alt', _I + _J < 3),
       'U35': ('gol', '3,5 Üst', _I + _J > 3), 'A35': ('gol', '3,5 Alt', _I + _J < 4), 'KGV': ('kg', 'KG Var', (_I > 0) & (_J > 0)), 'KGY': ('kg', 'KG Yok', (_I == 0) | (_J == 0))}
KOR = {'K85U': (8.5, 1), 'K85A': (8.5, 0), 'K95U': (9.5, 1), 'K95A': (9.5, 0), 'K105U': (10.5, 1), 'K105A': (10.5, 0)}
for _k, (_c, _u) in KOR.items(): SEC[_k] = ('korner', f"Korner {str(_c).replace('.', ',')} {'Üst' if _u else 'Alt'}", None)


def ihtimal(M): return {k: M[:, v[2]].sum(1) for k, v in SEC.items() if v[2] is not None}


def sonuc(k, h, a, c=np.nan):
    """Secim tuttu mu (dizi ya da sayi)."""
    if k in KOR: q, u = KOR[k]; return (np.asarray(c) > q) == bool(u)
    return SEC[k][2][np.minimum(np.asarray(h, int), MAXG), np.minimum(np.asarray(a, int), MAXG)]


def karisim_ogren(F, y):
    """Dort gucten tek gol beklentisi: cezali Poisson."""
    return coz(sparse.csr_matrix(F), y, np.ones(len(y)), np.full(F.shape[1], 2.), np.zeros(F.shape[1]))


def kur(m, O, el):
    """Sezon sezon: karisim, rho ve korner dagilimi yalniz onceki sezonlardan ogrenilir."""
    n = len(m); sez = (m.tarih.dt.year - (m.tarih.dt.month < 7)).values; f = (el[:, 0] - el[:, 1])/400; z = np.zeros(n); b = np.ones(n)
    FE = np.c_[b, 1. - m.notr, O['gol'][:, 0], O['isabetli'][:, 0], O['sut'][:, 0], f]; FD = np.c_[b, z, O['gol'][:, 1], O['isabetli'][:, 1], O['sut'][:, 1], -f]
    var = ~np.isnan(FE).any(1) & ~np.isnan(FD).any(1); ge, gd = m.ev_gol.values, m.dep_gol.values; ok = m.ok.values
    L = np.full((n, 2), np.nan); rho = np.full(n, np.nan); KM = np.full(n, np.nan); KR = np.full(n, np.nan); bil = {}; tk = (m.ev_korner + m.dep_korner).values; ko = np.exp(O['korner']).sum(1)
    for s in sorted(set(sez[var])):
        tr = var & ok & (sez < s); te = var & (sez == s)
        if tr.sum() < 1500: continue
        th = karisim_ogren(np.r_[FE[tr], FD[tr]], np.r_[ge[tr], gd[tr]]); lt = np.exp(FE[tr] @ th), np.exp(FD[tr] @ th); hi, ai = np.minimum(ge[tr], MAXG).astype(int), np.minimum(gd[tr], MAXG).astype(int)
        r = min(np.arange(-.16, .05, .02), key=lambda q: -np.log(matris(*lt, q)[np.arange(tr.sum()), hi, ai]).sum())
        L[te] = np.c_[np.exp(FE[te] @ th), np.exp(FD[te] @ th)]; rho[te] = r
        kt = tr & ~np.isnan(tk) & ~np.isnan(ko); A = np.c_[np.ones(kt.sum()), ko[kt]]; q = np.linalg.lstsq(A, tk[kt], rcond=None)[0]; mu = A @ q; v = ((tk[kt] - mu)**2).mean(); KM[te] = q[0] + q[1]*ko[te]; KR[te] = max(1.02, v/mu.mean())
        bil[int(s)] = dict(agirlik=[round(float(x), 3) for x in th], rho=round(float(r), 2), mac=int(tr.sum()))
    P = pd.DataFrame(index=m.index, columns=list(SEC), dtype=float); i = np.where(~np.isnan(L[:, 0]))[0]
    for k, v in ihtimal(matris(L[i, 0], L[i, 1], rho[i][:, None][:, 0])).items(): P.loc[i, k] = v
    j = i[~np.isnan(KM[i])]
    for k, (c, u) in KOR.items(): x = nbinom.sf(int(c), KM[j]/(KR[j] - 1), 1/KR[j]); P.loc[j, k] = x if u else 1 - x
    return P, L, rho, KM, bil


def calistir(bas='2020-07-06', yari=YARI, ceza=CEZA, n=4, eski=None):
    """eski: onceki calismanin beklentileri; yalniz son haftalar yeniden hesaplanir, eski maclarin tahmini degismez."""
    m = oku()
    if eski is not None: bas = (pd.Timestamp.now('UTC') - pd.Timedelta(days=21)).strftime('%Y-%m-%d')
    with ProcessPoolExecutor(n) as h: r = list(h.map(yuru, [(o, yari, ceza, bas) for o in OLCU]))
    O = {o: x[0] for o, x in zip(OLCU, r)}; TH = {o: x[1] for o, x in zip(OLCU, r)}
    if eski is not None:
        sinir = pd.Timestamp(bas, tz='UTC')
        for o in OLCU: k = pd.DataFrame(eski['O'][o], index=eski['m'].id).reindex(m.id).values; e = (m.tarih < sinir).values; O[o][e] = k[e]
    el = elo(m); return dict(zip(('m', 'O', 'P', 'L', 'rho', 'KM', 'bil', 'TH', 'elo'), (m, O, *kur(m, O, el), TH, el)))


if __name__ == '__main__':
    z = calistir(); pd.to_pickle(z, D/'yuruyus.pkl'); print(z['bil'])
