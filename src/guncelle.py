"""Gol Pusulasi - guncelleme: fikstur ve skorlari alir, tahminleri kurar, mac baslayinca kilitler, panel verisini yazar.
Kullanim: guncelle.py [--cevrimdisi]"""
import copy, json, os, shutil, sys, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone
import numpy as np, pandas as pd
import ajan as A, gozcu as H, motor as M, oran as B, piyasa as Y, sezon as Z, toto as T
from motor import D, KOR, LIG, OLCU, R, SEC

IST = timezone(timedelta(hours=3)); URL = 'https://site.api.espn.com/apis/site/v2/sports/soccer/{}/scoreboard?dates={}&limit=300'
BAG = ('uefa.europa', 'uefa.europa.conf')      # yalniz ligleri birbirine baglamak icin; panelde gosterilmez
ALT, UST = .80, .87      # gunun yonu: bu araliktaki en yuksek ihtimal; yoksa 'net yon yok'
AD = {'Besiktas': 'Beşiktaş', 'Caykur Rizespor': 'Çaykur Rizespor', 'Fenerbahce': 'Fenerbahçe', 'Genclerbirligi': 'Gençlerbirliği', 'Goztepe': 'Göztepe', 'Istanbul Basaksehir': 'Başakşehir', 'Kasimpasa': 'Kasımpaşa',
      'Eyupspor': 'Eyüpspor', 'Erzurum BB': 'Erzurumspor', 'Fatih Karagümrük': 'Karagümrük', 'Antalyaspor': 'Antalyaspor', 'Estrela': 'Estrela Amadora'}
ad = lambda x: AD.get(x, x)


def yaz(f, s): t = f.with_suffix('.tmp'); t.write_text(s, encoding='utf-8'); os.replace(t, f)
def oku(f, y): return json.loads(f.read_text(encoding='utf-8')) if f.exists() else y
def num(x):
    try: return float(str(x).replace('%', ''))
    except (TypeError, ValueError): return np.nan


def satir(e, lig):
    c = e['competitions'][0]; st = e['status']['type']; t = {x['homeAway']: x for x in c['competitors']}
    if set(t) != {'home', 'away'}: return None
    r = dict(id=str(e['id']), lig=lig, tarih=pd.Timestamp(e['date']).tz_convert('UTC'), sezon=e['season']['year'], tur=e['season'].get('slug'), durum=st['name'], bitti=bool(st['completed']), notr=bool(c.get('neutralSite', False)))
    for k, p in (('home', 'ev'), ('away', 'dep')):
        r[p + '_id'] = str(t[k]['team']['id']); r[p] = t[k]['team']['displayName']; r[p + '_gol'] = num(t[k].get('score')); s = {x['name']: num(x.get('displayValue')) for x in t[k].get('statistics', [])}
        for a, n in (('sut', 'totalShots'), ('isabetli', 'shotsOnTarget'), ('korner', 'wonCorners'), ('top', 'possessionPct')): r[f'{p}_{a}'] = s.get(n, np.nan)
    return r


def birlestir(m, S):
    """Yeni satirlar eskinin yerine gecer; hicbir mac silinmez."""
    if not S: return m
    y = pd.DataFrame(S).drop_duplicates('id', keep='last'); d = pd.concat([m[~m.id.isin(y.id)], y[m.columns]], ignore_index=True); d['tarih'] = pd.to_datetime(d.tarih, utc=True).astype('datetime64[us, UTC]')
    for a in ('id', 'lig', 'ev', 'dep', 'ev_id', 'dep_id'): d[a] = d[a].astype(str)
    return d.sort_values(['tarih', 'id']).reset_index(drop=True)


def indir(m, an, ac=urllib.request.urlopen, bekle=1.2):
    """Ay ay, tek tek ve aralikli istek. Ilk redde durur; kaynaga yuklenilmez."""
    ay = {an.strftime('%Y%m')}; ay |= {(an + timedelta(days=9)).strftime('%Y%m'), (an - timedelta(days=4)).strftime('%Y%m')}; son = pd.Timestamp(an) - pd.Timedelta(days=4)
    eksik = m[~m.bitti & (m.tarih < son) & (m.tarih > pd.Timestamp(an) - pd.Timedelta(days=100)) & m.durum.eq('STATUS_SCHEDULED')]; ay |= set(eksik.tarih.dt.strftime('%Y%m')); S, n = [], 0
    for lig in [*LIG, *BAG]:
        for a in sorted(ay):
            try:
                with ac(urllib.request.Request(URL.format(lig, a), headers={'User-Agent': 'Mozilla/5.0'}), timeout=20) as h: j = json.loads(h.read())
            except urllib.error.HTTPError as e:
                if e.code in (400, 404): continue
                return S, f'Kaynak {e.code} verdi, {n} dosyadan sonra durdum'
            except (OSError, ValueError) as e: return S, f'Bağlantı sorunu ({type(e).__name__}), {n} dosyadan sonra durdum'
            S += [x for x in (satir(e, lig) for e in j.get('events', [])) if x]; n += 1; time.sleep(bekle)
    return S, None


def yaklasan(z, an):
    m, s = z['m'], pd.Timestamp(an); return m[m.lig.isin(LIG) & m.durum.eq('STATUS_SCHEDULED') & (m.tarih > s) & (m.tarih < s + pd.Timedelta(days=8)) & z['P']['1'].notna()]


KARNE = ('1', 'X', '2', 'U25')


def kilitle(K, z, an, E=None, P0=None):
    """Baslamamis maclarin tahminini tazeler; baslayan mac bir daha degismez. Gunun yonu ilk verildigi gibi kalir.
    Canli karne icin: sp = Pinnacle ihtimali, ep = oranlardan ogrenme eklenmeden onceki tahminimiz (P0)."""
    m, P = z['m'], z['P']; u = yaklasan(z, an)
    for i, r in u.iterrows():
        e = K['mac'].get(r.id, {}); ek = {}
        if E and r.id in E and all(k in E[r.id]['p'] for k in KARNE): ek['sp'] = {k: E[r.id]['p'][k] for k in KARNE}
        elif 'sp' in e: ek['sp'] = e['sp']
        if 'hb' in e: ek['hb'] = e['hb']
        if P0 is not None: ek['ep'] = {k: round(float(P0.at[i, k]), 4) for k in KARNE}
        K['mac'][r.id] = dict(t=r.tarih.isoformat(), lig=r.lig, ev=ad(r.ev), dep=ad(r.dep), p={k: round(float(v), 4) for k, v in P.loc[i].items() if v == v}, an=an.isoformat(timespec='seconds'), **ek)
    g = an.astimezone(IST).date().isoformat()
    if g not in K['yon']:
        b = [(p, i, k) for i, r in u.iterrows() if r.tarih.tz_convert(IST).date().isoformat() == g for k, p in P.loc[i].items() if ALT <= p <= UST]
        if b: p, i, k = max(b); r = m.loc[i]; K['yon'][g] = dict(id=r.id, k=k, p=round(float(p), 4), an=an.isoformat(timespec='seconds'))
    return u


def yedekle(an, tut=14):
    """Kilitli kaydin gunluk yedegi; son 14 gun saklanir."""
    f, d = D/'kayit.json', D/'yedek'; h = d/f"kayit-{an.astimezone(IST).date().isoformat()}.json"
    if not f.exists() or h.exists(): return
    d.mkdir(exist_ok=True); json.loads(f.read_text(encoding='utf-8')); shutil.copy2(f, h)      # bozuk kayit yedeklenmez, hata verir
    for x in sorted(d.glob('kayit-????-??-??.json'))[:-tut]: x.unlink()
    if (D/'piyasa.pkl').exists(): shutil.copy2(D/'piyasa.pkl', d/'piyasa.pkl')      # oran gecmisi yeniden indirilemez


def tek_calis():
    """Ayni anda ikinci yenilemeyi engeller; kilit, program kapaninca kendiliginden kalkar."""
    if sys.platform != 'win32': return True      # bulutta sirayi is akisi korur
    import msvcrt
    k = open(D/'calisiyor.kilit', 'a+')
    try: k.seek(0); msvcrt.locking(k.fileno(), msvcrt.LK_NBLCK, 1); return k
    except OSError: k.close(); return None


def son(m, tid, t, n=6):
    q = m[(m.ev_id.eq(tid) | m.dep_id.eq(tid)) & m.ok & (m.tarih < t)].tail(n); o = []
    for r in q.itertuples(): e = r.ev_id == tid; a, b = (r.ev_gol, r.dep_gol) if e else (r.dep_gol, r.ev_gol); o.append([int(a), int(b), int(e), ad(r.dep if e else r.ev), r.tarih.strftime('%d.%m')])
    return o


def takimlar(z, an):
    """Her takim, liginin ortalama rakibine karsi tarafsiz sahada: beklenen atilan ve yenen gol."""
    m, L = z['m'], {}; T = M.Tasarim(m); b = T.b; w = z['bil'][max(z['bil'])]['agirlik']; son_elo = {}
    for i, (e, d) in enumerate(zip(m.ev_id, m.dep_id)): son_elo[e], son_elo[d] = z['elo'][i]
    al = M.ana_lig(m); li = {x: i for i, x in enumerate(sorted(set(al.values())) + ['diger'])}; yi = {x: i for i, x in enumerate(sorted(m.lig.unique()))}; q = m[(m.tarih > pd.Timestamp('2026-07-01' if an.year == 2026 or an.month < 7 and an.year == 2027 else f'{an.year if an.month > 6 else an.year - 1}-07-01', tz='UTC')) & (m.tarih < pd.Timestamp(an))]; P = z['P']
    for lig in LIG:
        if lig.startswith('uefa'): continue
        s = q[q.lig.eq(lig)]; tid = sorted(set(s.ev_id) | set(s.dep_id))
        if not tid: continue
        ix = np.array([T.t[x] for x in tid]); A, Y, ev = Z.guc(m, z['TH'], w, son_elo, lig, tid, T); so = Z.ozet(A, Y, ev, Z.tek_mac(s[s.ok], len(tid)), tid)
        th = z['TH']['korner']; tb = th[yi[lig]] + th[b[1] + yi[lig]]/2 + th[b[2] + li[lig]] + th[b[3] + li[lig]]; a, d = th[b[4] + ix], th[b[5] + ix]; KA, KY = np.exp(tb + a + d.mean()), np.exp(tb + a.mean() + d); o = []
        for j, x in enumerate(tid):
            e, d2 = s[s.ev_id.eq(x) & s.ok], s[s.dep_id.eq(x) & s.ok]; pu = 3*(e.ev_gol > e.dep_gol).sum() + (e.ev_gol == e.dep_gol).sum() + 3*(d2.dep_gol > d2.ev_gol).sum() + (d2.ev_gol == d2.dep_gol).sum()
            bk = (3*P.loc[e.index, '1'] + P.loc[e.index, 'X']).sum() + (3*P.loc[d2.index, '2'] + P.loc[d2.index, 'X']).sum(); isim = (e.ev if len(e) else d2.dep).iloc[-1] if len(e) + len(d2) else x
            o.append(dict(ad=ad(isim), at=round(float(np.exp(A[j])), 2), ye=round(float(np.exp(Y[j])), 2), ka=round(float(KA[j]), 1), ky=round(float(KY[j]), 1), mac=len(e) + len(d2), puan=int(pu), bek=round(float(bk), 1), **so[j]))
        L[lig] = sorted(o, key=lambda x: x['ye'] - x['at'])
    return L


def arsiv(z):
    """Suzgec icin: 2023-24 sezonundan beri macin baslamasindan once kurulmus tahminler ve gercek sonuclar."""
    m, P = z['m'], z['P']; v = m[m.ok & m.lig.isin(LIG) & P['1'].notna() & (m.tarih >= '2023-07-01')]; T = sorted({ad(x) for x in v.ev} | {ad(x) for x in v.dep}); ti = {x: i for i, x in enumerate(T)}; l = list(LIG); K = ['1', 'X', 'U15', 'U25', 'U35', 'KGV', 'K85U', 'K95U', 'K105U']
    p = (P.loc[v.index, K]*1000).round().fillna(-1).astype(int).values; k = (v.ev_korner + v.dep_korner).fillna(-1).astype(int).values
    return dict(k=K, lig=l, takim=T, m=[[r.tarih.strftime('%y%m%d'), l.index(r.lig), ti[ad(r.ev)], ti[ad(r.dep)], int(r.ev_gol), int(r.dep_gol), int(k[j]), *p[j].tolist()] for j, r in enumerate(v.itertuples())])


def sonuclar(m, K):
    ix = {x: i for i, x in enumerate(m.id)}; C = {}
    for x in K['mac']:
        if x in ix:
            r = m.loc[ix[x]]
            if r.ok: c = r.ev_korner + r.dep_korner; C[x] = [int(r.ev_gol), int(r.dep_gol), int(c) if c == c else None]
            elif r.durum in ('STATUS_POSTPONED', 'STATUS_CANCELED', 'STATUS_ABANDONED') or r.bitti: C[x] = 'iptal'
    return C


def ajanlar(K, u, E, an, oranlar, C, haber=None):
    """Bugunun baslamamis ve orani bilinen maclarindan kuponlar. 30 saatten eski oranla kupon verilmez."""
    if not oranlar or pd.Timestamp(an) - pd.Timestamp(oranlar['alindi']) > pd.Timedelta(hours=30): return
    y = an.astimezone(IST); g = y.date().isoformat()
    if y.hour < 12 and pd.Timestamp(oranlar['alindi']).tz_convert(IST).date() != y.date(): return      # sabah: gunun orani gelmeden dunku oranla kupon verilmez
    q = u[u.tarih.map(lambda t: t.tz_convert(IST).date().isoformat()).eq(g)] if len(u) else u
    K.setdefault('ajan_habersiz', copy.deepcopy(K.get('ajan', {})))      # Gozcu'suz ikiz, Gozcu basladigi gunku kasayla baslar
    h = [dict(id=i, o=E[i]['o'], p=E[i]['p'], b=K['mac'][i]['p']) for i in q.id if i in E]; e = (an.isoformat(timespec='seconds'), oranlar['alindi'], C, M.sonuc)
    A.ver(K, g, [dict(x, yasak=H.yasak((haber or {}).get(x['id'], []))) for x in h], *e); A.ver(K, g, h, *e, kol='ajan_habersiz')


def gozcu(K, u, an, oranlar, cevrimdisi=False):
    """Haberleri tarar, yaklasan maclarla eslestirir. Kisa olcum mac baslayana kadar kayda yazilir (hb), sonra kilitlenir. Sorun cikarsa ajanlar habersiz devam eder."""
    try:
        v = H.eldeki() if cevrimdisi else H.guncelle(an)
        if not v: return None, {}
        r = H.rapor(v['haber'], {x.id: (ad(x.ev), ad(x.dep), x.tarih.to_pydatetime()) for x in u.itertuples()}, an, oranlar['alindi'] if oranlar else None)
        for i, L in r.items():
            o = H.ozet(L)
            if o: K['mac'][i]['hb'] = o
        return v, r
    except Exception as e: print(f'Gozcu calisamadi: {type(e).__name__} {e}', flush=True); return None, {}


def toto(K, z, E, an, oranlar, haber=None, cevrimdisi=False):
    """Spor Toto listesi ve kuponu. Buradaki hicbir sorun ana yenilemeyi durdurmaz; yari kalan is kayda gecmez."""
    try:
        if cevrimdisi: return None
        k = copy.deepcopy(dict(toto=K.get('toto', {}))); h = T.guncelle(k, z['m'], z['P'], E, an, haber, oranlar['alindi'] if oranlar else None); json.dumps(k, allow_nan=False); K['toto'] = k['toto']; return h
    except Exception as e: print(f'Toto calisamadi: {type(e).__name__} {e}', flush=True); return f'Spor Toto adımı çalışamadı ({type(e).__name__})'


def toto_ozet(K, an, hata=None):
    try: return T.ozet(K, an, hata)
    except Exception as e: print(f'Toto ozeti: {type(e).__name__} {e}', flush=True); return None


def panel(z, K, u, an, hata, oranlar=None, oran_hata=None, E=None, C=None, gz=(None, {}), toto_hata=None):
    m, X = z['m'], []; s = pd.Timestamp(an); E = E or {}; C = sonuclar(m, K) if C is None else C
    for i, r in u.iterrows():
        din = []
        for t in (r.ev_id, r.dep_id): o = m[(m.ev_id.eq(t) | m.dep_id.eq(t)) & (m.tarih < r.tarih)].tarih; din.append(int((r.tarih - o.iloc[-1]).days) if len(o) else None)
        X.append(dict(id=r.id, t=r.tarih.isoformat(), l=r.lig, e=ad(r.ev), d=ad(r.dep), lh=round(float(z['L'][i, 0]), 4), la=round(float(z['L'][i, 1]), 4), rho=round(float(z['rho'][i]), 3), km=None if np.isnan(z['KM'][i]) else round(float(z['KM'][i]), 1),
                      p=K['mac'][r.id]['p'], se=son(m, r.ev_id, r.tarih), sd=son(m, r.dep_id, r.tarih), din=din, **({'io': E[r.id]['o'], 'pp': E[r.id]['p'], 'pl': B.skor_gucu(E[r.id]['p'])} if r.id in E else {})))
    aj = dict(bilgi={a: v[:3] for a, v in A.AJAN.items()}, kasa=A.KASA, tutar=A.TUTAR, gecmis=oku(D/'ajan_gecmis.json', None), kupon=[dict(gun=g, a=a, **{k: v for k, v in b.items() if k != 's'}, s=[dict(x, ad=f"{K['mac'][x['id']]['ev']} – {K['mac'][x['id']]['dep']}", t=K['mac'][x['id']]['t']) for x in b['s']]) for g, G in sorted(K.get('ajan', {}).items()) for a, b in G.items()])
    v, r = gz; aj['habersiz'] = [dict(gun=g, a=a, tutar=b['tutar'], s=[dict(id=x['id'], k=x['k'], o=x['o']) for x in b['s']]) for g, G in sorted(K.get('ajan_habersiz', {}).items()) for a, b in G.items()]
    hbr = dict(an=v['an'], toplam=len(v['haber']), kaynak=v['kaynak'], mac=r, yasak={i: y for i, L in r.items() if (y := H.yasak(L))}) if v else None
    V = dict(toto=toto_ozet(K, an, toto_hata), ajan=aj, haber=hbr, an=an.isoformat(timespec='seconds'), hata=hata, oran=dict(an=oranlar['alindi'] if oranlar else None, mac=len(E), kayit=len(oranlar['maclar']) if oranlar else 0, hata=oran_hata), lig=LIG, sec={k: [v[0], v[1]] for k, v in SEC.items()}, mac=X, sonuc=C, kilit={x: y for x, y in K['mac'].items() if pd.Timestamp(y['t']) <= s}, yon=[dict(gun=g, **y, ev=K['mac'][y['id']]['ev'], dep=K['mac'][y['id']]['dep'], t=K['mac'][y['id']]['t'], lig=K['mac'][y['id']]['lig']) for g, y in sorted(K['yon'].items())], takim=takimlar(z, an))
    j = lambda x: json.dumps(x, ensure_ascii=False, separators=(',', ':'), allow_nan=False); yaz(R/'panel/veri.js', 'window.VERI=' + j(V) + ';'); yaz(R/'panel/arsiv.js', 'window.ARSIV=' + j(arsiv(z)) + ';'); return V


def main(cevrimdisi=False):
    an = datetime.now(timezone.utc); yedekle(an); m = pd.read_pickle(D/'maclar.pkl'); hata = None
    if not cevrimdisi:
        print('Fikstur ve skorlar aliniyor...', flush=True); S, hata = indir(m, an)
        if S: m = birlestir(m, S); m.to_pickle(D/'maclar.tmp.pkl'); os.replace(D/'maclar.tmp.pkl', D/'maclar.pkl')
        print(f'  {len(S)} mac kaydi yenilendi' + (f' | {hata}' if hata else ''), flush=True)
    print('Tahminler hesaplaniyor...', flush=True); y = D/'yuruyus.pkl'; e = pd.read_pickle(y) if y.exists() else None; z = M.calistir(eski=e if e and 'TH' in e else None); z['m'].tarih.is_monotonic_increasing or sys.exit('sira bozuk'); pd.to_pickle(z, D/'yuruyus.tmp.pkl'); os.replace(D/'yuruyus.tmp.pkl', y)
    K = oku(D/'kayit.json', dict(mac={}, yon={})); O, oh = B.getir(); u = yaklasan(z, an); E = B.esle(O, u) if O else {}; P0 = z['P']; z = Y.uygula(z, Y.ekle(E), u.index.values); kilitle(K, z, an, E, P0); C = sonuclar(z['m'], K); gz = gozcu(K, u, an, O, cevrimdisi); ajanlar(K, u, E, an, O, C, gz[1]); th = toto(K, z, E, an, O, gz[1], cevrimdisi); yaz(D/'kayit.json', json.dumps(K, ensure_ascii=False)); V = panel(z, K, u, an, hata, O, oh, E, C, gz, th); print(f"Oranlar: {V['oran']['mac']}/{V['oran']['kayit']} mac eslesti" + (f' | {oh}' if oh else ''), flush=True); print(f"Gozcu: {V['haber']['toplam']} haber, {len(V['haber']['mac'])} macla ilgili, {len(V['haber']['yasak'])} uyari" if V['haber'] else 'Gozcu: haber yok', flush=True); print(f"Tamam: {len(V['mac'])} yaklasan mac, {len(V['kilit'])} kilitli tahmin", flush=True); return V


if __name__ == '__main__':
    if sys.platform == 'win32' and (D/'BULUTTA.txt').exists():      # iki ayri kayit olusmasin
        if sys.stdout: print('Gol Pusulasi artik bulutta yenileniyor; bilgisayarda calistirilmaz.')
        sys.exit(0)
    kilit = tek_calis()
    if not kilit:
        if sys.stdout: print('Zaten yenileniyor; panel eldeki bilgilerle aciliyor.')
        sys.exit(0)
    if '--sessiz' in sys.argv:      # zamanlanmis gorev: pencere yok, cikti dosyaya
        sys.stdout = sys.stderr = open(D/'yenileme.log', 'w', encoding='utf-8', buffering=1); print(datetime.now().strftime('%d.%m.%Y %H:%M'))
    main('--cevrimdisi' in sys.argv)
