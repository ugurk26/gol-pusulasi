"""Gol Pusulasi - piyasadan ogrenme: takimlarin ONCEKI maclarina verilen oranlardan cikan gol beklentisi ile bizim beklentimiz arasindaki
surekli farki takim takim ogrenir, yaklasan maclara ekler. Fikir: Wunderlich ve Memmert 2018 (oranlardan takim gucu); kod bize ait.
Ayarlar 2023-25 Super Lig maclarinda secildi, 801 yeni macta sinandi: 1X2 hata 0,9963 -> 0,9897 (siteler 0,9759).
data/piyasa.pkl: id, lh, la (oranlardan cikan log gol beklentisi). Her calismada yeni oranlar eklenir; silinirse gecmis oranlar kaybolur."""
import os
import numpy as np, pandas as pd
import motor as M

YARI, CEZA = 60., 2.; F = M.D/'piyasa.pkl'


def beklenti(p):
    """Pinnacle ihtimallerinden log gol beklentisi (ev, dep); celisen ya da eksik oranda None."""
    from scipy.optimize import least_squares
    K = [k for k in ('1', 'X', '2', 'U15', 'U25', 'U35') if k in p]
    if not {'1', 'X', '2'} <= set(K): return None
    def f(x): q = M.ihtimal(M.matris(np.exp(x[0]), np.exp(x[1]), -.07)); return [q[k][0] - p[k] for k in K]
    r = least_squares(f, [.3, .1], bounds=([-3, -3], [2, 2])); return None if np.abs(r.fun).max() >= .05 else (float(r.x[0]), float(r.x[1]))


def ekle(E, f=None):
    """E: {mac: dict(p=...)}. Baslamamis maclarin son orani eskisinin yerine gecer."""
    f = f or F; Q = pd.read_pickle(f) if f.exists() else pd.DataFrame(columns=['id', 'lh', 'la']); Y = [(i, *b) for i, x in E.items() if (b := beklenti(x['p']))]
    if Y: Q = pd.concat([Q[~Q.id.isin([y[0] for y in Y])], pd.DataFrame(Y, columns=['id', 'lh', 'la'])], ignore_index=True); t = f.with_suffix('.tmp.pkl'); Q.to_pickle(t); os.replace(t, f)
    return Q


def fark(m, L, Q, u):
    """u: yaklasan maclarin satir numaralari. Her mac icin yalniz ONCEKI gunlerin oranlari kullanilir; macin kendi orani girmez."""
    ix = pd.Series(np.arange(len(m)), index=m.id); q = Q[Q.id.isin(ix.index)]; i = ix[q.id].values; k = ~np.isnan(L[i, 0]); i = i[k]; R = q[['lh', 'la']].values.astype(float)[k] - np.log(L[i]); D = np.zeros((len(u), 2))
    gun = np.floor(m.tarih.map(lambda t: t.timestamp()/86400 + .125).values); T = {x: n for n, x in enumerate(pd.unique(np.r_[m.ev_id.values[i], m.dep_id.values[i], m.ev_id.values[u], m.dep_id.values[u]]))}; n = len(T); e, d = m.ev_id.map(T).values, m.dep_id.map(T).values
    for g in np.unique(gun[u]):
        te = np.where(gun[u] == g)[0]; s = (gun[i] < g) & (gun[i] > g - 5*YARI)
        if s.sum() < 30: continue
        a, r = i[s], R[s]; w = .5**((g - gun[a])/YARI); H = np.zeros((2*n + 2, 2*n + 2)); b = np.zeros(2*n + 2)
        for hu, sa, y, c in ((e[a], d[a], r[:, 0], 2*n), (d[a], e[a], r[:, 1], 2*n + 1)):
            I = np.c_[hu.astype(int), n + sa.astype(int), np.full(len(a), c)]
            for x in range(3):
                np.add.at(b, I[:, x], w*y)
                for v in range(3): np.add.at(H, (I[:, x], I[:, v]), w)
        H[np.diag_indices_from(H)] += np.r_[np.full(2*n, CEZA), 1., 1.]; th = np.linalg.solve(H, b); x, y = e[u[te]].astype(int), d[u[te]].astype(int); D[te] = np.c_[th[x] + th[n + y] + th[2*n], th[y] + th[n + x] + th[2*n + 1]]
    return D


def uygula(z, Q, u):
    """Yaklasan maclarin gol beklentisini ve gol bahislerinin ihtimallerini gunceller; korner ve gecmis maclar degismez."""
    if not len(u) or not len(Q): return z
    L = z['L'].copy(); L[u] *= np.exp(fark(z['m'], z['L'], Q, u)); P = z['P'].copy(); ok = u[~np.isnan(L[u, 0])]
    for k, v in M.ihtimal(M.matris(L[ok, 0], L[ok, 1], z['rho'][ok])).items(): P.iloc[ok, P.columns.get_loc(k)] = v
    return {**z, 'L': L, 'P': P}
