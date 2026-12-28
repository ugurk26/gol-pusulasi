"""Bulut bilgisayarindan kaynaklara ulasiliyor mu? Parola gerektirmez, hicbir sey kaydetmez. ESPN'e iki istek, her haber sitesine bir istek."""
import json, sys, time, urllib.request
from datetime import datetime, timezone
import gozcu as H
from guncelle import URL

if __name__ == '__main__':
    an = datetime.now(timezone.utc); kotu = 0
    for lig in ('tur.1', 'eng.1'):
        try:
            with urllib.request.urlopen(urllib.request.Request(URL.format(lig, an.strftime('%Y%m')), headers={'User-Agent': 'Mozilla/5.0'}), timeout=20) as r: print('ESPN', lig, r.status, len(json.loads(r.read()).get('events', [])), 'mac')
        except Exception as e: kotu += 1; print('ESPN', lig, 'HATA', type(e).__name__, getattr(e, 'code', ''))
        time.sleep(1.2)
    for a, x in H.tara(an)['kaynak'].items(): print('haber', a, x['n'], x['hata'] or '')
    sys.exit(1 if kotu else 0)
