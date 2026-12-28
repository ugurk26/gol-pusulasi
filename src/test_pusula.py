"""Gol Pusulasi testleri (ag kullanmaz, gercek kayda dokunmaz)."""
import io, json, unittest, urllib.error
from datetime import datetime, timedelta, timezone
import numpy as np, pandas as pd
import ajan as A, gozcu as H, guncelle as G, motor as M, oran as B, piyasa as Y, sezon as Z

AN = datetime(2026, 12, 26, 9, tzinfo=timezone.utc)
def olay(i, t, d='STATUS_SCHEDULED', b=False, g=(0, 0)):
    return dict(id=i, date=t, season=dict(year=2026, slug='x'), status=dict(type=dict(name=d, completed=b)), competitions=[dict(competitors=[dict(homeAway=k, team=dict(id=n, displayName=n), score=str(s), statistics=[]) for k, n, s in (('home', 'A', g[0]), ('away', 'B', g[1]))])])
def tablo(*o): return G.birlestir(pd.DataFrame(columns=list(G.satir(olay('0', '2026-01-01T00:00Z'), 'tur.1'))), [G.satir(x, 'tur.1') for x in o])


class T(unittest.TestCase):
    def test_matris(self):
        q = M.matris([1.5, .6], [1.1, 2.4], -.05); np.testing.assert_allclose(q.sum((1, 2)), 1); P = M.ihtimal(q)
        for a, b in (('1X', '2'), ('12', 'X'), ('X2', '1'), ('U25', 'A25'), ('U15', 'A15'), ('U35', 'A35'), ('KGV', 'KGY')): np.testing.assert_allclose(P[a] + P[b], 1)
        self.assertGreater(P['1'][0], P['2'][0]); self.assertLess(P['1'][1], P['2'][1])

    def test_sonuc(self):
        for k, y in (('1', 1), ('X', 0), ('1X', 1), ('X2', 0), ('U25', 1), ('A35', 1), ('KGV', 1), ('K85U', 1), ('K95U', 0), ('K95A', 1)): self.assertEqual(bool(M.sonuc(k, 2, 1, 9)), bool(y), k)

    def test_coz(self):
        from scipy import sparse
        r = np.random.default_rng(0); X = np.c_[np.ones(4000), r.normal(size=4000)]; y = r.poisson(np.exp(X @ [.2, .4])); np.testing.assert_allclose(M.coz(sparse.csr_matrix(X), y, np.ones(4000), np.zeros(2), np.zeros(2)), [.2, .4], atol=.05)

    def test_birlestir(self):
        m = tablo(olay('1', '2026-12-26T17:00Z'), olay('2', '2026-12-27T17:00Z')); y = G.birlestir(m, [G.satir(olay('1', '2026-12-26T17:00Z', 'STATUS_FULL_TIME', True, (2, 1)), 'tur.1')]); self.assertEqual((len(y), y.ev_gol[0], bool(y.bitti[0]), bool(y.bitti[1])), (2, 2, True, False))

    def test_indir_durur(self):
        n = []
        def ac(u, timeout):
            n.append(u.full_url)
            if len(n) == 3: raise urllib.error.HTTPError(u.full_url, 403, '', {}, None)
            return io.BytesIO(json.dumps(dict(events=[olay(str(len(n)), '2026-12-26T17:00Z')])).encode())
        S, h = G.indir(tablo(olay('9', '2026-12-30T17:00Z')), AN, ac, 0); self.assertEqual((len(S), len(n)), (2, 3)); self.assertIn('403', h)

    def test_kilit(self):
        m = tablo(olay('1', '2026-12-26T17:00Z'), olay('2', '2026-12-26T08:00Z'), olay('3', '2027-01-20T17:00Z')); P = pd.DataFrame({'1': [.5]*3, 'A35': [.84]*3, '1X': [.95]*3}, index=m.index); K = dict(mac={}, yon={}); z = dict(m=m, P=P); G.kilitle(K, z, AN)
        self.assertEqual(set(K['mac']), {'1'}); self.assertEqual((K['yon']['2026-12-26']['id'], K['yon']['2026-12-26']['k']), ('1', 'A35'))      # baslamis ve uzak mac alinmaz
        P['A35'] = .81; G.kilitle(K, z, AN + timedelta(hours=1)); self.assertEqual((K['mac']['1']['p']['A35'], K['yon']['2026-12-26']['p']), (.81, .84))      # baslamadan tahmin tazelenir, gunun yonu degismez
        P['A35'] = .7; G.kilitle(K, z, AN + timedelta(hours=9)); self.assertEqual(K['mac']['1']['p']['A35'], .81)      # mac basladi: kilitli

    def test_karne_kaydi(self):
        m = tablo(olay('1', '2026-12-26T17:00Z')); Q = lambda x: pd.DataFrame({'1': [x], 'X': [.25], '2': [.75 - x], 'U25': [.5]}, index=m.index); K = dict(mac={}, yon={}); s = {'1': .6, 'X': .2, '2': .2, 'U25': .55}
        G.kilitle(K, dict(m=m, P=Q(.5)), AN, {'1': dict(p={**s, 'KGV': .5})}, Q(.45)); r = K['mac']['1']; self.assertEqual((r['sp'], r['ep']['1'], r['p']['1']), (s, .45, .5))
        G.kilitle(K, dict(m=m, P=Q(.52)), AN + timedelta(hours=1), {}, Q(.46)); r = K['mac']['1']; self.assertEqual((r['sp'], r['ep']['1'], r['p']['1']), (s, .46, .52))      # oran o an gelmezse eskisi kalir
        G.kilitle(K, dict(m=m, P=Q(.1)), AN + timedelta(hours=9), {}, Q(.1)); self.assertEqual(K['mac']['1'], r)      # mac basladi: kilitli

    def test_yon_yok(self):
        m = tablo(olay('1', '2026-12-26T17:00Z')); K = dict(mac={}, yon={}); G.kilitle(K, dict(m=m, P=pd.DataFrame({'1': [.6], '1X': [.79]}, index=m.index)), AN); self.assertEqual(K['yon'], {})

    def test_oran_eslesme(self):
        for a, b in (('Everton FC', 'Everton'), ('Nacional da Madeira', 'C.D. Nacional'), ('Santa Clara Azores', 'Santa Clara'), ('Fenerbahce SK', 'Fenerbahçe'), ('Inter Milano', 'Internazionale')): self.assertGreaterEqual(B.benzer(a, b), .6, a)
        for a, b in (('Galatasaray', 'Fenerbahce'),): self.assertLess(B.benzer(a, b), .75, a)
        u = pd.DataFrame(dict(id=['1', '2'], lig=['eng.1']*2, tarih=pd.to_datetime(['2026-12-26T15:00Z']*2), ev=['Manchester City', 'Manchester United'], dep=['Everton', 'Fulham']))      # benzer iki ad: rakip ayirir
        x = lambda e, d, t='2026-12-26T15:00:00', l=17: dict(maclar=[dict(t=t, lig=l, ev=e, dep=d, oran=dict(iddaa={'101': {'101': 1.5, '102': 3.5, '103': 5.}}, pinnacle={'101': {'101': 1.7, '102': 4., '103': 6.}}))])
        c = B.esle(x('Manchester United', 'Fulham FC'), u); self.assertEqual(list(c), ['2']); self.assertAlmostEqual(sum(c['2']['p'][k] for k in ('1', 'X', '2')), 1, 3); self.assertEqual(c['2']['o'], {'1': 1.5, 'X': 3.5, '2': 5.})
        for y in (x('Fulham FC', 'Manchester United'), x('Manchester United', 'Fulham FC', '2026-12-27T15:00:00'), x('Manchester United', 'Fulham FC', l=8), x('Chelsea', 'Arsenal')): self.assertEqual(B.esle(y, u), {})      # ters saha, baska gun, baska lig, baska mac

    def test_ajan(self):
        m = lambda i, o1, p1, b1: dict(id=i, o={'1': o1, 'U25': 1.6}, p={'1': p1, 'U25': .56}, b={'1': b1, 'U25': .5}); h = [m('a', 1.3, .7, .7), m('b', 1.4, .65, .5), m('c', 1.5, .6, .62)]; S = A.kuponlar(h)
        self.assertEqual([x['id'] for x in S['kaptan']], ['a', 'b']); self.assertEqual([x['id'] for x in S['dumenci']], ['a', 'c']); self.assertEqual({x['k'] for x in S['golcu']}, {'U25'}); self.assertEqual((len(S['sarraf']), len(S['kasif']), S['bekci']), (1, 3, None))
        self.assertEqual(A.kuponlar(h[:1])['kaptan'], None); self.assertTrue(all(v is None for v in A.kuponlar([]).values())); self.assertEqual(A.kuponlar([m('d', 1.6, .7, .7)])['bekci'][0]['id'], 'd')
        K = {}; A.ver(K, 'g', h, 't', 't'); e = json.dumps(K); A.ver(K, 'g', [m('z', 1.2, .8, .8), m('y', 1.2, .8, .8), m('w', 1.6, .8, .8)], 't2', 't2'); self.assertEqual(json.loads(e)['ajan']['g'], {a: v for a, v in K['ajan']['g'].items() if a != 'bekci'}); self.assertIn('bekci', K['ajan']['g'])      # kupon kilitli; pas gecen yeniden bakabilir

    def test_ajan_kasa(self):
        K = dict(ajan={'g': {'x': dict(tutar=50, s=[dict(id='1', k='1', o=1.5), dict(id='2', k='U25', o=2.)])}}); f = lambda **r: A.bakiye(K, 'x', {k[1:]: v for k, v in r.items()}, M.sonuc)
        self.assertEqual((f(), f(_1=[2, 0, 9]), f(_1=[0, 2, 9]), f(_1=[2, 1, 9], _2=[2, 1, 9]), f(_1='iptal', _2=[2, 1, 9]), f(_1='iptal', _2='iptal')), (950, 950, 950, 1100, 1050, 1000))
        K = dict(ajan={str(i): {'sarraf': dict(tutar=50, s=[dict(id='1', k='1', o=1.5)])} for i in range(20)}); G2 = A.ver(K, 'yeni', [dict(id='3', o={'1': 1.5}, p={'1': .6}, b={'1': .6})], 't', 't', {'1': [0, 1, 9]}, M.sonuc); self.assertNotIn('sarraf', G2)      # kasa bitti

    def test_ajan_bugun(self):
        m = tablo(olay('1', '2026-12-26T17:00Z'), olay('2', '2026-12-27T17:00Z')); P = pd.DataFrame({'1': [.6]*2}, index=m.index); K = dict(mac={}, yon={}); u = G.kilitle(K, dict(m=m, P=P), AN); E = {i: dict(o={'1': 1.5}, p={'1': .6}) for i in '12'}
        G.ajanlar(K, u, E, AN, dict(alindi='2026-12-24T00:00:00+00:00'), {}); self.assertEqual(K.get('ajan', {}), {})      # eski oran
        G.ajanlar(K, u, E, AN, dict(alindi='2026-12-26T06:00:00+00:00'), {}); self.assertEqual(K['ajan']['2026-12-26']['sarraf']['s'][0]['id'], '1'); self.assertNotIn('kaptan', K['ajan']['2026-12-26'])      # yalniz bugunun maci

    def test_gozcu_okuma(self):
        h = lambda b, o='', dil='en': dict(b=b, o=o, dil=dil, k='x', u='https://x/' + b, t=AN.isoformat()); f = lambda x, e='Arsenal', d='Leeds United': H.oku_haber(x, e, d, ['Chelsea'])
        self.assertEqual(f(h('Arsenal striker ruled out until March')), [('e', 'sakat', True)]); self.assertEqual(f(h('Leeds defender suspended')), [('d', 'ceza', True)])
        self.assertEqual(f(h("Should Arsenal's goal have been ruled out for handball?")), [('e', 'genel', False)]); self.assertEqual(f(h('Arsenal score in injury time')), [('e', 'genel', False)])
        self.assertEqual(f(h('Chelsea striker injured as they beat Arsenal')), [('e', 'sakat', False)]); self.assertEqual(f(h('Ipswich search goes on', 'Arsenal boss sacked.')), [('e', 'hoca', False)])      # kime ait belirsiz
        self.assertEqual(f(h('Arsenal women lose injured captain')), []); self.assertEqual(f(h('Arsenal v Leeds postponed')), [('d', 'ertelendi', True), ('e', 'ertelendi', True)]); self.assertNotIn('ertelendi', str(f(h('Arsenal game postponed'))))
        self.assertEqual(H.oku_haber(h('A nice win, injured lens'), 'Nice', 'Lens'), []); self.assertEqual(f(h('Fenerbahçe’de sakatlık şoku', dil='tr'), 'Fenerbahçe', 'Göztepe'), [('e', 'sakat', True)]); self.assertEqual(f(h('Man City’s Haaland injured'), 'Manchester United', 'Manchester City'), [('d', 'sakat', True)])

    def test_gozcu_uyari(self):
        o = AN - timedelta(hours=2); h = lambda s, b='Arsenal striker injured': dict(b=b, o='', dil='en', k='x', u='https://x', t=(AN - timedelta(hours=s)).isoformat()); M1 = {'1': ('Arsenal', 'Fulham', AN + timedelta(hours=5))}; r = lambda *L: H.rapor(L, M1, AN, o.isoformat()).get('1', [])
        self.assertEqual(H.yasak(r(h(1))), ['1', '1X']); self.assertEqual(H.yasak(r(h(9))), []); self.assertEqual(r(h(90)), []); self.assertEqual(H.yasak(r(h(9, 'Arsenal v Fulham postponed'))), 'hepsi')      # eski haber oranda zaten var
        self.assertEqual((H.ozet(r(h(1))), H.ozet(r(h(9)))), ({'e:sakat+': 1}, {'e:sakat': 1})); self.assertEqual(H.yasak([]), [])

    def test_gozcu_akis(self):
        x = lambda u, t='Mon, 21 Dec 2026 08:00:00 GMT', b='A &amp; <b>B</b>': f'<rss><channel><item><title><![CDATA[{b}]]></title><link>{u}</link><pubDate>{t}</pubDate></item></channel></rss>'.encode(); z = datetime(2026, 12, 21, 9, tzinfo=timezone.utc)
        self.assertEqual(H.ayikla(x('https://a.b/c'), 'k', 'en', z)[0]['b'], 'A & B'); self.assertEqual(H.temiz('<![CDATA[ <p>Derbi</p> ]]>'), 'Derbi'); self.assertEqual(H.ayikla(x('javascript:alert(1)'), 'k', 'en', z), []); self.assertEqual(H.ayikla(x('https://a.b/c', 'Mon, 01 Jun 2026 08:00:00 GMT'), 'k', 'en', z), [])
        with self.assertRaises(ValueError): H.ayikla(b'<!DOCTYPE x [<!ENTITY a "b">]><rss/>', 'k', 'en', z)
        def ac(u, timeout):
            if 'bbci' not in u.full_url: raise OSError('kapali')
            return io.BytesIO(x('https://a.b/c'))
        e = [dict(u='https://eski', t=z.isoformat(), b='e', o='', k='k', dil='en')]; v = H.tara(z, e, ac); self.assertEqual({q['u'] for q in v['haber']}, {'https://a.b/c', 'https://eski'}); self.assertEqual(v['kaynak']['ESPN']['hata'], 'OSError')

    def test_ajan_gozcu(self):
        m = lambda i, y=(): dict(id=i, o={'1': 1.3, 'A35': 1.2}, p={'1': .75, 'A35': .7}, b={'1': .7, 'A35': .7}, yasak=y); K = {}
        self.assertEqual([(x['id'], x['k']) for x in A.kuponlar([m('a', ['1', '1X']), m('b')])['kaptan']], [('b', '1'), ('a', 'A35')]); self.assertIsNone(A.kuponlar([m('a', 'hepsi'), m('b')])['kaptan'])
        A.ver(K, 'g', [m('a', 'hepsi'), m('b')], 't', 't'); A.ver(K, 'g', [m('a'), m('b')], 't', 't', kol='ajan_habersiz'); self.assertNotIn('kaptan', K['ajan']['g']); self.assertIn('kaptan', K['ajan_habersiz']['g'])

    def test_ajan_sabah_orani(self):
        m = tablo(olay('1', '2026-12-26T17:00Z')); P = pd.DataFrame({'1': [.6]}, index=m.index); E = {'1': dict(o={'1': 1.5}, p={'1': .6})}; dun = dict(alindi='2026-12-25T13:00:00+00:00')
        for saat, var in ((5, False), (10, True)): t = AN.replace(hour=saat); K = dict(mac={}, yon={}); u = G.kilitle(K, dict(m=m, P=P), t); G.ajanlar(K, u, E, t, dun, {}); self.assertEqual(bool(K.get('ajan')), var)      # 08.00'de bekler, 13.00'te verir

    def test_sifre(self):
        import pathlib, tempfile, sifre as S
        t = S.TUR; S.TUR = 1000
        try:
            with tempfile.TemporaryDirectory() as d:
                r = pathlib.Path(d); (r/'data').mkdir(); (r/'panel').mkdir(); (r/'data/kayit.json').write_text('{"a": "ş"}', encoding='utf-8'); (r/'data/maclar.pkl').write_bytes(bytes(range(256))); (r/'panel/veri.js').write_text('window.VERI={"x":1};'); (r/'panel/arsiv.js').write_text('window.ARSIV={"y":2};')
                S.pbkdf2_hmac, e = (lambda h, p, s, n: e(h, p, s, 1000)), S.pbkdf2_hmac; S.kapat('p'*16, r); (r/'data/kayit.json').unlink(); (r/'data/maclar.pkl').unlink(); self.assertEqual(S.ac('p'*16, r), ['kayit.json', 'maclar.pkl'])
                self.assertEqual(((r/'data/kayit.json').read_text(encoding='utf-8'), (r/'data/maclar.pkl').read_bytes()), ('{"a": "ş"}', bytes(range(256)))); b = (r/'kayit.enc').read_bytes(); self.assertNotIn(b'kayit.json', b)
                for x, p in ((b, 'q'*16), (b[:-1] + bytes([b[-1] ^ 1]), 'p'*16)):
                    with self.assertRaises(Exception): S.cikar(x, r/'z', S.KAYIT, p)
                self.assertFalse((r/'z').exists())      # yanlis parola ya da bozuk dosya: hicbir sey yazilmaz
        finally: S.TUR = t; S.pbkdf2_hmac = e

    def test_skor_gucu(self):
        q = {k: float(v[0]) for k, v in M.ihtimal(M.matris(1.7, .9, -.06)).items()}; np.testing.assert_allclose(B.skor_gucu(q), [1.7, .9, -.06], atol=.01); self.assertIsNone(B.skor_gucu({'1': .5})); self.assertIsNone(B.skor_gucu({**q, 'KGV': .95}))      # eksik ya da celisen oran

    def test_sezon(self):
        q = pd.DataFrame(dict(ev_id=list('ABC'), dep_id=list('BCA'), ev_gol=[2, 1, 0], dep_gol=[0, 1, 3])); p, a, o = Z.durum(q, list('ABC')); self.assertEqual((p.tolist(), a.tolist(), len(o)), ([6, 1, 1], [5, -2, -3], 3))
        P, S = Z.oynat(np.log([2.5, 1.2, .8]), np.log([.8, 1.3, 1.8]), .12, p, a, o); self.assertEqual(sorted(S[0]), [1, 2, 3]); self.assertGreater((S[:, 0] == 1).mean(), .9); self.assertTrue(((P[:, 0] >= 6) & (P[:, 0] <= 12)).all())
        t = {(i, j) for i in range(3) for j in range(3) if i != j}; P, S = Z.oynat(np.zeros(3), np.zeros(3), 0, [9, 5, 1], [0]*3, t); self.assertTrue((S == [1, 2, 3]).all())      # sezon bitti

    def test_piyasa(self):
        import tempfile, pathlib
        t = pd.date_range('2026-10-01', periods=60, tz='UTC'); m = pd.DataFrame(dict(id=[str(i) for i in range(60)], tarih=t, ev_id=['A', 'B', 'C']*20, dep_id=['B', 'C', 'A']*20)); L = np.full((60, 2), 1.4); g = lambda e, d: (np.log(1.4) + .3*(e == 'A'), np.log(1.4) + .3*(d == 'A')); Q = pd.DataFrame([(i, *g(e, d)) for i, e, d in zip(m.id, m.ev_id, m.dep_id)], columns=['id', 'lh', 'la'])
        D = Y.fark(m, L, Q, np.array([57, 58])); self.assertGreater(D[0, 0], .15); self.assertGreater(D[0, 0], D[1, 0] + .1)      # sitelerin guclu gordugu A one cikar
        Q2 = Q.copy(); Q2.loc[Q2.id.isin(['57', '58', '59']), ['lh', 'la']] = 2.; np.testing.assert_allclose(Y.fark(m, L, Q2, np.array([57]))[0], D[0])      # macin kendi ve sonraki oranlari sizmaz
        q = {k: float(v[0]) for k, v in M.ihtimal(M.matris(1.6, 1.1, -.07)).items()}; np.testing.assert_allclose(np.exp(Y.beklenti(q)), [1.6, 1.1], atol=.01); self.assertIsNone(Y.beklenti({'1': .5}))
        with tempfile.TemporaryDirectory() as d: f = pathlib.Path(d)/'p.pkl'; Y.ekle({'1': dict(p=q)}, f); r = Y.ekle({'1': dict(p=q), '2': dict(p=q)}, f); self.assertEqual(sorted(r.id), ['1', '2'])

    def test_yedek(self):
        import tempfile, pathlib
        e = G.D
        try:
            with tempfile.TemporaryDirectory() as d:
                G.D = pathlib.Path(d); (G.D/'kayit.json').write_text('{"a": 1}'); [G.yedekle(AN + timedelta(days=i)) for i in range(20)]; (G.D/'kayit.json').write_text('{"a": 2}'); G.yedekle(AN + timedelta(days=19)); f = sorted((G.D/'yedek').iterdir()); self.assertEqual((len(f), f[-1].read_text()), (14, '{"a": 1}'))
        finally: G.D = e

    def test_gelecek_sizmaz(self):
        """Son sonuclar degisince o haftadan onceki tahminler degismemeli."""
        m = M.oku(); m = m[m.lig.eq('por.1') & (m.tarih > '2024-07-01') & (m.tarih < '2026-12-20')].reset_index(drop=True); e = M.oku
        try:
            M.oku = lambda: m.copy(); a = M.yuru(('gol', 270., 6., '2026-09-01'))[0]; b = m.copy(); s = b.tarih > '2026-11-30'; b.loc[s & b.ok, 'ev_gol'] = 9.; M.oku = lambda: b; c = M.yuru(('gol', 270., 6., '2026-09-01'))[0]
        finally: M.oku = e
        q = (m.tarih < '2026-11-30').values & ~np.isnan(a[:, 0]); self.assertGreater(q.sum(), 50); np.testing.assert_allclose(a[q], c[q]); el = M.elo(m); er = M.elo(b); np.testing.assert_allclose(el[q], er[q])


if __name__ == '__main__': unittest.main()
