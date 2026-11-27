"""Pro kontrolu věku přijímaných dětí stáhne stránku, ze které věk pochází (a úvod webu),
a vytáhne všechny věty o věku dětí.

Vstup:  audit/veky.json   {slug: {url, web}}
Výstup: audit/veky-vysledek.json  {slug: {url: [věty], …}}
"""
import html, json, re, socket, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = "RodicovnikBot/1.0 (+https://github.com/ondrejpsenicka26/rodicovnik-fotky; prehled skolek v CR)"
_gai = socket.getaddrinfo
socket.getaddrinfo = lambda *a, **k: [x for x in _gai(*a, **k) if x[0] == socket.AF_INET] or _gai(*a, **k)
VEK = re.compile(r"(od|do|ve\s+věku|věk\w*)\s+(\d+([,.]\d)?|dvou|tří|čtyř|jednoho|půl|jeden|dva|tři)\s*[-–]?\s*(\d+\s*)?"
                 r"(let|roku|roků|rok|měsíc\w*|letých|leté)|\b(dvouleté|tříleté|dvouletých|tříletých|batolat)", re.I)


def vety(u):
    try:
        req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept-Language": "cs"})
        t = urllib.request.urlopen(req, timeout=25).read(1_500_000).decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return [f"CHYBA {str(e)[:100]}"]
    t = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = re.sub(r"\s+", " ", t)
    out = []
    for v in re.split(r"(?<=[.!?])\s+", t):
        if VEK.search(v) and len(out) < 25:
            v = v.strip()[:320]
            if v not in out:
                out.append(v)
    return out


def jeden(polozka):
    slug, z = polozka
    r = {}
    for u in dict.fromkeys([z["url"], z["web"]]):
        if u:
            r[u] = vety(u)
            time.sleep(1)
    return slug, r


vstup = json.load(open("audit/veky.json"))
with ThreadPoolExecutor(8) as ex:
    vys = dict(ex.map(jeden, vstup.items()))
json.dump(vys, open("audit/veky-vysledek.json", "w"), ensure_ascii=False, indent=1)
print(len(vys))
