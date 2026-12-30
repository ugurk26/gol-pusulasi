"""Kayitlari ve panel verisini parolayla sifreler (PBKDF2-SHA256 + AES-256-GCM). Parola PANEL_PAROLA'dan okunur, yazdirilmaz.
sifre.py ac    : kayit.enc + (veri.enc ya da baslangic.enc) -> data
sifre.py kapat : data -> kayit.enc (kilitli kayitlar) ve veri.enc (mac gecmisi); panel/veri.js + arsiv.js -> panel/veri.enc.json"""
import gzip, json, os, secrets, sys
from base64 import b64decode, b64encode
from hashlib import pbkdf2_hmac
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
R = Path(__file__).resolve().parent.parent; TUR = 600_000; BAS = b'PUSULA1\n'
KAYIT = ('kayit.json', 'piyasa.pkl', 'ajan_gecmis.json'); VERI = ('maclar.pkl', 'yuruyus.pkl', 'haber.json', 'toto_ek.pkl')


def parola():
    p = os.environ.get('PANEL_PAROLA')
    if not p and sys.platform == 'win32':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as h: p = winreg.QueryValueEx(h, 'PANEL_PAROLA')[0]
        except OSError: pass
    if not p or len(p.strip()) < 16: raise SystemExit('PANEL_PAROLA yok ya da 16 karakterden kisa')
    return p.strip()


def anahtar(p, tuz, tur=TUR): return AESGCM(pbkdf2_hmac('sha256', p.encode(), tuz, tur))


def coz(s, p):
    """Mac Paneli'nin kayit.enc bicimi (yalniz okunur)."""
    x = json.loads(s); return anahtar(p, b64decode(x['tuz']), x['tur']).decrypt(b64decode(x['iv']), b64decode(x['veri']), None).decode()


def paketle(D, adlar, p):
    t, iv = secrets.token_bytes(16), secrets.token_bytes(12); v = json.dumps({a: b64encode((D/a).read_bytes()).decode() for a in adlar if (D/a).exists()}).encode()
    return BAS + t + iv + anahtar(p, t).encrypt(iv, gzip.compress(v, 6), BAS)


def cikar(b, D, adlar, p):
    """GCM dogrulamasi gecmeden tek bayt yazilmaz; yalniz beklenen dosya adlari kabul edilir."""
    n = len(BAS)
    if b[:n] != BAS: raise SystemExit('taninmayan dosya')
    V = json.loads(gzip.decompress(anahtar(p, b[n:n + 16]).decrypt(b[n + 16:n + 28], b[n + 28:], BAS)))
    if set(V) - set(adlar): raise SystemExit('beklenmeyen dosya adi')
    D.mkdir(parents=True, exist_ok=True)
    for a, x in V.items(): (D/a).write_bytes(b64decode(x))
    return sorted(V)


def panel(r, p):
    """Tarayici acar: govde gzip + AES-GCM."""
    f = lambda a, b: (r/'panel'/a).read_text(encoding='utf-8').removeprefix(f'window.{b}=').removesuffix(';')
    t, iv = secrets.token_bytes(16), secrets.token_bytes(12); g = gzip.compress(('{"VERI":' + f('veri.js', 'VERI') + ',"ARSIV":' + f('arsiv.js', 'ARSIV') + '}').encode(), 9)
    return json.dumps(dict(v=2, tur=TUR, tuz=b64encode(t).decode(), iv=b64encode(iv).decode(), veri=b64encode(anahtar(p, t).encrypt(iv, g, None)).decode()))


def kapat(p, r=R):
    D = r/'data'; json.loads((D/'kayit.json').read_text(encoding='utf-8'))      # bozuk kayit sifrelenip eskisinin yerine gecmesin
    for f, L in (('kayit.enc', KAYIT), ('veri.enc', VERI)): (r/f).write_bytes(paketle(D, L, p))
    (r/'panel/veri.enc.json').write_text(panel(r, p), encoding='ascii')


def ac(p, r=R):
    b = r/'veri.enc'; b = b if b.exists() else r/'baslangic.enc'
    return cikar((r/'kayit.enc').read_bytes(), r/'data', KAYIT, p) + cikar(b.read_bytes(), r/'data', VERI, p)


if __name__ == '__main__':
    k = sys.argv[1] if len(sys.argv) > 1 else ''
    if k == 'kapat': kapat(parola()); print('sifrelendi')
    elif k == 'ac': print('acildi', ac(parola()))
    else: raise SystemExit(__doc__)
