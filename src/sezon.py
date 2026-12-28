"""Gol Pusulasi - sezon sonu: kalan maclari takim gucleriyle binlerce kez oynatir (sampiyonluk, ilk 4, son 3 ihtimalleri).
Kalan maclar cift devreli lig usulune gore bulunur. Averaj genel gol farkiyla; puan silme cezalari bilinmez.
sezon.py : gecmis sezonlarda sinama (26 Aralik'taki bilgiyle sezon sonu)."""
import numpy as np, pandas as pd
import motor as M

TUR, OYNAK = 5000, .08      # OYNAK: takim gucunun sezon sonuna kadar kayma payi (log gol); 35 lig sezonunda %80 araligi %81 tuttu


def guc(m, TH, w, elo_son, lig, tid, T=None):
    """Takimlarin ligin ortalama rakibine karsi tarafsiz sahadaki log gol beklentisi: (atar, yer, ev sahibi payi)."""
    T = T or M.Tasarim(m); b = T.b; al = M.ana_lig(m); li = {x: i for i, x in enumerate(sorted(set(al.values())) + ['diger'])}; yi = {x: i for i, x in enumerate(sorted(m.lig.unique()))}
    ix = np.array([T.t[x] for x in tid]); el = np.array([elo_son[x] for x in tid]); f = (el - el.mean())/400; A = np.full(len(tid), w[0] + w[1]/2) + w[5]*f; Y = np.full(len(tid), w[0] + w[1]/2) - w[5]*f; ev = w[1]/2
    for o, wo in zip(('gol', 'isabetli', 'sut'), w[2:5]):
        th = TH[o]; h = th[b[1] + yi[lig]]/2; tb = th[yi[lig]] + h + th[b[2] + li[lig]] + th[b[3] + li[lig]]; a, d = th[b[4] + ix], th[b[5] + ix]; A += wo*(tb + a + d.mean()); Y += wo*(tb + a.mean() + d); ev += wo*h
    return A, Y, ev


def oynat(A, Y, ev, puan, av, oynanan, n=TUR, oynak=OYNAK, tohum=1):
    """oynanan: {(ev sirasi, dep sirasi)}. Doner: (n, takim) puan ve sira (1 = lider)."""
    r = np.random.default_rng(tohum); k = len(A); K = [(i, j) for i in range(k) for j in range(k) if i != j and (i, j) not in oynanan]; P = np.tile(np.asarray(puan, float), (n, 1)); G = np.tile(np.asarray(av, float), (n, 1)); c = A.mean()
    if K:
        i, j = np.array(K).T; ea, ed = r.normal(0, oynak, (n, k)), r.normal(0, oynak, (n, k)); x = r.poisson(np.exp(A[i] + ea[:, i] + Y[j] + ed[:, j] - c + ev)); y = r.poisson(np.exp(A[j] + ea[:, j] + Y[i] + ed[:, i] - c - ev))
        for t in range(k): e, d = i == t, j == t; P[:, t] += (3*(x[:, e] > y[:, e]) + (x[:, e] == y[:, e])).sum(1) + (3*(y[:, d] > x[:, d]) + (x[:, d] == y[:, d])).sum(1); G[:, t] += (x[:, e] - y[:, e]).sum(1) + (y[:, d] - x[:, d]).sum(1)
    s = P*1000 + G + r.random(P.shape)*.5; return P, (-s).argsort(1).argsort(1) + 1


def durum(q, tid):
    """Oynanan lig maclarindan puan, averaj ve oynanan esleme."""
    ix = {x: i for i, x in enumerate(tid)}; p, a, o = np.zeros(len(tid)), np.zeros(len(tid)), set()
    for e, d, x, y in zip(q.ev_id, q.dep_id, q.ev_gol, q.dep_gol): i, j = ix[e], ix[d]; o.add((i, j)); p[i] += 3*(x > y) + (x == y); p[j] += 3*(y > x) + (x == y); a[i] += x - y; a[j] += y - x
    return p, a, o


def ozet(A, Y, ev, q, tid):
    p, a, o = durum(q, tid); P, S = oynat(A, Y, ev, p, a, o); n = len(tid)
    return [dict(son=round(float(P[:, t].mean()), 1), alt=int(np.quantile(P[:, t], .1)), ust=int(np.quantile(P[:, t], .9)), s1=round(float((S[:, t] == 1).mean()), 4), s4=round(float((S[:, t] <= 4).mean()), 4), dus=round(float((S[:, t] > n - 3).mean()), 4)) for t in range(n)]


def tek_mac(q, takim_say):
    """Yalniz normal lig maclari: her esleme bir kez (play-off ve baraj disarida)."""
    q = q.sort_values('tarih').drop_duplicates(['ev_id', 'dep_id']); s = pd.concat([q.ev_id, q.dep_id]).value_counts(); return q[q.ev_id.isin(s.index[:takim_say]) & q.dep_id.isin(s.index[:takim_say])]


def _gecmis(yil):
    """Bir sezon icin 26 Aralik'taki guclerle butun ligler."""
    from scipy import sparse
    z = pd.read_pickle(M.D/'yuruyus.pkl'); m = z['m']; T = M.Tasarim(m); a = pd.Timestamp(f'{yil}-12-26', tz='UTC'); g = (a - m.tarih).dt.total_seconds().values/86400; TH = {}; w = z['bil'][yil]['agirlik']
    for o in ('gol', 'isabetli', 'sut'):
        ye, yd = m[f'ev_{o}'].values, m[f'dep_{o}'].values; tr = m.ok.values & ~np.isnan(ye) & ~np.isnan(yd) & (g > 0) & (g < 1100); v = 1.4/M.OLCU[o]*.5**(g[tr]/M.YARI); C = T.ceza.copy(); C[T.takim] *= M.CEZA
        TH[o] = M.coz(sparse.vstack([T.E[tr], T.D[tr]]).tocsr(), np.r_[ye[tr], yd[tr]], np.r_[v, v], C, np.zeros(T.p))
    E = {}
    for i, (e, d, t) in enumerate(zip(m.ev_id, m.dep_id, m.tarih)):
        if t < a: E[e], E[d] = z['elo'][i]
    R = []
    for lig in M.LIG:
        s = m[m.lig.eq(lig) & m.ok & m.tarih.between(f'{yil}-07-01', f'{yil + 1}-06-30')]
        if lig.startswith('uefa') or (lig == 'tur.1' and yil == 2022) or not len(s): continue
        k = {'eng.1': 20, 'esp.1': 20, 'ita.1': 20}.get(lig) or int((pd.concat([s.ev_id, s.dep_id]).value_counts() > 25).sum()); s = tek_mac(s, k); tid = sorted(set(s.ev_id))
        if len(s) != k*(k - 1) or not set(tid) <= set(E): continue
        A, Y, ev = guc(m, TH, w, E, lig, tid, T); R.append((lig, yil, A, Y, ev, durum(s[s.tarih < a], tid), durum(s, tid)[:2]))
    return R


if __name__ == '__main__':
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(3) as h: R = [x for r in h.map(_gecmis, (2021, 2022, 2023, 2024, 2025)) for x in r]
    print(len(R), 'lig sezonu:', sorted({(x[0], x[1]) for x in R}))
    for oy in (0., .08, .12, .16, .2):
        ic, hata, L = [], [], {'s1': [], 's4': [], 'dus': []}
        for lig, yil, A, Y, ev, (p, a, o), (sp, sa) in R:
            P, S = oynat(A, Y, ev, p, a, o, 2000, oy); ger = (-(sp*1000 + sa)).argsort().argsort() + 1; n = len(A); ic += list((sp >= np.quantile(P, .1, 0)) & (sp <= np.quantile(P, .9, 0))); hata += list(sp - P.mean(0))
            for k, f in (('s1', lambda s: s == 1), ('s4', lambda s: s <= 4), ('dus', lambda s: s > n - 3)): L[k] += list(zip(f(S).mean(0), f(ger)))
        print(f'oynak {oy:.2f}: %80 araliga dusen %{np.mean(ic)*100:.0f}, ort. mutlak puan hatasi {np.abs(hata).mean():.1f}, yanlilik {np.mean(hata):+.1f}', end='')
        for k, l in L.items(): l = np.array(l, float); q = np.clip(l[:, 0], .001, .999); print(f' | {k} hata {-(l[:,1]*np.log(q) + (1-l[:,1])*np.log(1-q)).mean():.4f}', end='')
        print()
        if oy == OYNAK:
            for k, l in L.items():
                l = np.array(l, float); print('  ', k, ' '.join(f'%{int(u*100)}-{int(v*100)}: {l[c,0].mean()*100:.0f}->{l[c,1].mean()*100:.0f} (n={c.sum()})' for u, v in ((0, .1), (.1, .3), (.3, .6), (.6, .9), (.9, 1.01)) if (c := (l[:, 0] >= u) & (l[:, 0] < v)).sum()))
