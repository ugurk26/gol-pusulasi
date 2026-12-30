"""Totocu'nun gecmis denemesi: 2023-24'ten bugune gercek Spor Toto listeleri. Her macta yalniz o haftadan once kurulmus Pusula tahmini kullanilir
(Pinnacle ve haber bilgisi gecmis listelerin cogunda yok, o yuzden bu sonuc alt sinira yakindir). Kullanim: toto_sina.py <indirilen liste klasoru>"""
import json, os, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np, pandas as pd
from scipy import sparse
import motor as M, toto as T
from motor import D

PARA = '2025-04-01'      # kolonun 10 TL oldugu donem (aciklanan kupon bedellerinden)


def yukle(k):
    R = json.loads((k/'turlar.json').read_text(encoding='utf-8')); C = []
    for r in sorted(R, key=lambda r: r['roundCloseDate']):
        a, b = k/f"mac-{r['id']}.json", k/f"sonuc-{r['id']}.json"
        if a.exists() and b.exists(): C.append((r['roundCloseDate'][:10], T.ist(r['roundCloseDate']), T.mac_oku(json.loads(a.read_text(encoding='utf-8'))['object']), T.odul_oku(json.loads(b.read_text(encoding='utf-8'))['object'])))
    return C


def _kapanista(ar):
    """Bir olcu icin: her kupon kapanisinda, yalniz o ana kadar baslamis maclarla kurulan modelin beklentileri."""
    olcu, m, H = ar; X = M.Tasarim(m); g = m.tarih.map(lambda x: x.timestamp()).values/86400; ye, yd = m[f'ev_{olcu}'].values, m[f'dep_{olcu}'].values
    var = m.ok.values & ~np.isnan(ye) & ~np.isnan(yd); kat = 1.4/M.OLCU[olcu]; C = X.ceza.copy(); C[X.takim] *= M.CEZA; th = np.zeros(X.p); O = []
    for a, i in H:
        tr = var & (g < a - .1) & (g > a - 1100); w = kat*.5**((a - g[tr])/M.YARI)      # .1 gun: kapanista suren macin sonucu bilinmez
        th = M.coz(sparse.vstack([X.E[tr], X.D[tr]]).tocsr(), np.r_[ye[tr], yd[tr]], np.r_[w, w], C, th); O.append(np.c_[X.E[i] @ th, X.D[i] @ th])
    return O


def siki(z, H):
    """H: [(kapanis, mac siralari)] -> her hafta icin {mac: (1, X, 2)}. Haftalik yuruyuste pazartesi maclari hafta sonunun sonuclarini goruyordu; burada kapanistan sonraki hicbir sey kullanilmaz."""
    m = z['m']; H = [(a.timestamp()/86400, np.array(i, int)) for a, i in H]; g = m.tarih.map(lambda x: x.timestamp()).values/86400
    OL = ('gol', 'isabetli', 'sut'); y = len(H)//2; n = max(2, min(6, (os.cpu_count() or 4) - 2))      # korner sonuca girmez; haftalar iki parca halinde ayni anda
    with ProcessPoolExecutor(n) as h: r = list(h.map(_kapanista, [(o, m, q) for o in OL for q in (H[:y], H[y:])])); O = {o: r[2*j] + r[2*j + 1] for j, o in enumerate(OL)}
    son = {}      # takim -> (mac zamanlari, mac oncesi elo): kapanistaki elo, kapanistan sonraki ilk macin oncesindekidir
    for j, (e, d) in enumerate(zip(m.ev_id, m.dep_id)): son.setdefault(e, []).append((g[j], z['elo'][j, 0])); son.setdefault(d, []).append((g[j], z['elo'][j, 1]))
    elo = lambda t, a: next(v for u, v in son[t] if u > a - .1); C = []
    for n, (a, ix) in enumerate(H):
        r = {}
        for j, i in enumerate(ix):
            s = int(m.tarih[i].year - (m.tarih[i].month < 7)); b = z['bil'].get(s)
            if b is None: continue
            f = (elo(m.ev_id[i], a) - elo(m.dep_id[i], a))/400; y = [O[o][n][j] for o in ('gol', 'isabetli', 'sut')]; w = np.array(b['agirlik'])
            l = [float(np.exp(np.r_[1., q, [v[t] for v in y], c*f] @ w)) for t, q, c in ((0, 1. - m.notr[i], 1), (1, 0., -1))]; p = M.ihtimal(M.matris(l[0], l[1], b['rho'])); r[i] = [float(p[k][0]) for k in ('1', 'X', '2')]
        C.append(r)
    return C


def kur(k, sizintisiz=True):
    z = pd.read_pickle(D/'yuruyus.pkl'); m, P = z['m'], z['P']; C = []; Y = [(g, a, L, od, T.esle(L, m)) for g, a, L, od in yukle(k) if len(L) == 15 and all(x['s'] is not None for x in L)]
    if sizintisiz:
        P = P.copy(); Q = siki(z, [(a, [i for i in ix if i is not None]) for _, a, _, _, ix in Y])
    for n, (g, a, L, od, _) in enumerate(Y):
        if sizintisiz:      # bir mac iki listede olabilir: her hafta kendi kapanisindaki tahminle
            for i, p in Q[n].items(): P.loc[i, ['1', 'X', '2']] = p
        C.append(dict(gun=g, od=od, L=L, ix=(ix := T.esle(L, m)), S=np.array([x['s'] for x in L]), var=np.array([i is not None and P.at[i, '1'] == P.at[i, '1'] for i in ix]), P=np.array([P.loc[i, ['1', 'X', '2']].astype(float).values if i is not None and P.at[i, '1'] == P.at[i, '1'] else T.TABAN for i in ix]),
                      noter=sum(x['noter'] for x in L), ters=sum(i is not None and m.ok[i] and np.sign(m.dep_gol[i] - m.ev_gol[i]) + 1 != x['s'] and not x['noter'] for i, x in zip(ix, L))))
    return C


def main(k):
    C = kur(Path(k)); G = [c for c in C if (~c['var']).sum() <= T.BOS_SINIR]; print(f'{len(C)} biten hafta, kupon verilebilen {len(G)}; bizim skorla celisen sonuc {sum(c["ters"] for c in C)}, noter {sum(c["noter"] for c in C)}')
    v = np.concatenate([c['var'] for c in G]); P = np.concatenate([c['P'] for c in G]); S = np.concatenate([c['S'] for c in G]); q = P[v]; s = S[v]; t = np.bincount(s, minlength=3)/len(s)
    print(f'{len(s)} mac: favori tuttu %{100*(q.argmax(1) == s).mean():.1f}, beklenen %{100*q.max(1).mean():.1f}; hep ev sahibi %{100*t[0]:.1f}; gercek dagilim', t.round(3)); Z = dict(hafta=len(G), bas=G[0]['gun'], son=G[-1]['gun'], para_bas=PARA, mac=len(s), favori=round(float((q.argmax(1) == s).mean()), 3), boy={})
    for b, en in [('tek', 1), *((b, x[1]) for b, x in T.BOY.items())]:
        K = [T.sec(c['P'], en) for c in G]; o = [T.olc(c['P'], L) for c, L in zip(G, K)]
        h = np.array([sum(x in k for k, x in zip(L, c['S'])) for c, L in zip(G, K)]); f = lambda n: (int((h >= n).sum()), round(sum(x[f'p{n}'] for x in o), 1)); Z['boy'][b] = dict(kolon=en, ort=round(float(h.mean()), 2), bek=round(float(np.mean([x['ort'] for x in o])), 2), **{f'n{n}': f(n)[0] for n in (12, 13, 14, 15)}, **{f'b{n}': f(n)[1] for n in (12, 13, 14, 15)})
        w = [(c, L) for c, L in zip(G, K) if c['od'] and c['gun'] >= PARA]; od = [sum(n*c['od'][str(k)][1]*max(1, c['od'][str(k)][0])/(max(0, c['od'][str(k)][0]) + n) for k, n in T.tutan(L, c['S']).items()) for c, L in w]; od, m = np.array(od), np.array([np.prod([len(x) for x in L]) for _, L in w])*T.KOLON_TL
        i = np.random.default_rng(0).integers(len(w), size=(4000, len(w))); a, u = np.quantile(od[i].sum(1)/m[i].sum(1), [.025, .975])*100      # haftalari yeniden ornekleyerek sans payi
        Z['boy'][b].update(para_hafta=len(w), yatan=int(m.sum()), donen=int(od.sum()), yuz=round(100*od.sum()/m.sum()), yuz_alt=round(a), yuz_ust=round(u), karli=int((od > m).sum()), enbuyuk=int(od.max())); print(b, Z['boy'][b])
    return Z, G


if __name__ == '__main__':
    Z, _ = main(sys.argv[1])
    if '--yaz' in sys.argv: T.GECMIS.write_text(json.dumps(Z, ensure_ascii=False), encoding='utf-8')
