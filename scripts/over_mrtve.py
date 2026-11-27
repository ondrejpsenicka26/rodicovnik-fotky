"""Znovu ověří weby, které při auditu nešly načíst nebo ukazovaly výchozí stránku serveru.

Vstup:  audit/mrtve.json   [web, ...]
Výstup: audit/mrtve-vysledek.json  {web: [{varianta, stav, final, titulek, delka, ms}, ...]}
Zkouší původní adresu, http/https a s/bez www; na web nejvýš 4 žádosti, 1 s mezi nimi.
"""
import html, json, re, socket, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = "RodicovnikBot/1.0 (+https://github.com/ondrejpsenicka26/rodicovnik-fotky; prehled skolek v CR)"
MS = re.compile(r"mateřsk|materska|školk|skolk|dětsk[áéou]+\s+skupin|\bMŠ\b|předškol", re.I)
_gai = socket.getaddrinfo
socket.getaddrinfo = lambda *a, **k: [x for x in _gai(*a, **k) if x[0] == socket.AF_INET] or _gai(*a, **k)


def varianty(w):
    p = urllib.parse.urlparse(w)
    host = p.netloc
    holy = host[4:] if host.startswith("www.") else host
    out = [w]
    for sch in ("https", "http"):
        for h in (holy, "www." + holy):
            u = f"{sch}://{h}{p.path or '/'}"
            if u.rstrip("/") != w.rstrip("/") and u not in out:
                out.append(u)
    return out[:5]


def zkus(u):
    try:
        req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept-Language": "cs"})
        r = urllib.request.urlopen(req, timeout=25)
        t = r.read(600_000).decode("utf-8", "replace")
        m = re.search(r"<title[^>]*>(.*?)</title>", t, re.I | re.S)
        txt = re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", t))
        return {"varianta": u, "stav": r.status, "final": r.geturl(),
                "titulek": html.unescape(m.group(1)).strip()[:120] if m else "", "delka": len(txt.split()),
                "ms": len(MS.findall(txt))}
    except Exception as e:  # noqa: BLE001
        return {"varianta": u, "stav": str(e)[:120]}


def web(w):
    out = []
    for u in varianty(w):
        r = zkus(u)
        out.append(r)
        if r.get("stav") == 200 and r.get("delka", 0) > 30:
            break
        time.sleep(1)
    return w, out


weby = json.load(open("audit/mrtve.json"))
with ThreadPoolExecutor(8) as ex:
    vys = dict(ex.map(web, weby))
json.dump(vys, open("audit/mrtve-vysledek.json", "w"), ensure_ascii=False, indent=1)
print(len(vys))
