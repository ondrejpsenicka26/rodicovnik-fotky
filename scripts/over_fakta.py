"""Kontrola ceny a provozní doby: stáhne zdrojovou stránku a vrátí věty, ve kterých se uložená
částka nebo čas objevují, aby šlo poznat, k čemu se vztahují (školné vs. družina, stravné, jiná pobočka).

Vstup:  audit/fakta.json   {slug: {url, cena, od, do}}
Výstup: audit/fakta-vysledek.json  {slug: {cena: [věty], provoz: [věty]}}
"""
import html, json, re, socket, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = "RodicovnikBot/1.0 (+https://github.com/ondrejpsenicka26/rodicovnik-fotky; prehled skolek v CR)"
_gai = socket.getaddrinfo
socket.getaddrinfo = lambda *a, **k: [x for x in _gai(*a, **k) if x[0] == socket.AF_INET] or _gai(*a, **k)
_cache = {}


def text(u):
    if u not in _cache:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept-Language": "cs"})
            t = urllib.request.urlopen(req, timeout=25).read(1_500_000).decode("utf-8", "replace")
            t = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", t)
            t = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|td|th|h\d)>", " | ", t)
            _cache[u] = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))
        except Exception as e:  # noqa: BLE001
            _cache[u] = "CHYBA " + str(e)[:100]
        time.sleep(1)
    return _cache[u]


def okoli(t, vzor, n=6):
    out = []
    for m in re.finditer(vzor, t):
        s = t[max(0, m.start() - 160): m.end() + 120]
        if s not in out:
            out.append(s)
        if len(out) >= n:
            break
    return out


def jeden(polozka):
    slug, z = polozka
    t = text(z["url"])
    r = {"chyba": t[:120]} if t.startswith("CHYBA") else {}
    if z.get("cena") is not None:
        c = int(z["cena"])
        tis = f"{c // 1000}[ . ]?{c % 1000:03d}" if c >= 1000 else str(c)
        r["cena"] = okoli(t, rf"(?<![\d.,]){tis}(?![\d])")
    if z.get("od"):
        h, m = z["od"].split(":")
        r["provoz"] = okoli(t, rf"(?<!\d){int(h)}\s*[:.]\s*{m}(?!\d)", 4)
    return slug, r


vstup = json.load(open("audit/fakta.json"))
# stejné URL drží jedno vlákno (cache + 1 s mezi žádostmi na web)
skupiny = {}
for k, v in vstup.items():
    skupiny.setdefault(v["url"].split("/")[2] if "//" in v["url"] else v["url"], []).append((k, v))


def skupina(polozky):
    return [jeden(p) for p in polozky]


with ThreadPoolExecutor(8) as ex:
    vys = dict(x for sk in ex.map(skupina, skupiny.values()) for x in sk)
json.dump(vys, open("audit/fakta-vysledek.json", "w"), ensure_ascii=False, indent=1)
print(len(vys))
