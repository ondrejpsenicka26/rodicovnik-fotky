"""Audit webů přiřazených školkám: patří web opravdu této školce a co na něm stojí o věku, ceně a provozu.

Vstup:  audit/vstup.json   {slug: {web, ico, psc, ulice, nazev, obec}}
Výstup: audit/vysledek-<CAST>.json  {web: {...}}  (CAST z env, 0..POCET-1; weby se dělí podle otisku)

Na jeden web nejvýš 7 žádostí (úvod + stránky typu kontakt / o nás / přijímání / ceník / provoz),
mezi žádostmi na stejný web 1 s, řídí se robots.txt a identifikuje se.
Ukládá jen krátké úryvky kolem klíčových slov (IČO, věk, cena, provoz), ne celé texty.
"""
import hashlib, html, json, os, re, socket, time, unicodedata, urllib.error, urllib.parse, urllib.request, urllib.robotparser
from concurrent.futures import ThreadPoolExecutor

UA = "RodicovnikBot/1.0 (+https://github.com/ondrejpsenicka26/rodicovnik-fotky; prehled skolek v CR)"
CAST = int(os.environ.get("CAST", "0"))
POCET = int(os.environ.get("POCET", "1"))
_gai = socket.getaddrinfo
socket.getaddrinfo = lambda *a, **k: [x for x in _gai(*a, **k) if x[0] == socket.AF_INET] or _gai(*a, **k)

vstup = json.load(open("audit/vstup.json"))
weby = {}
for slug, z in vstup.items():
    weby.setdefault(z["web"].rstrip("/"), []).append(slug)
moje = sorted(w for w in weby if int(hashlib.md5(w.encode()).hexdigest(), 16) % POCET == CAST)
VYSTUP = f"audit/vysledek-{CAST}.json"
vystup = json.load(open(VYSTUP)) if os.path.exists(VYSTUP) else {}

ODKAZY = re.compile(r"kontakt|o-nas|o-skol|o-skolc|o-ms|zakladni-udaje|zakladni-informace|informace|"
                    r"prijim|zapis|cenik|skolne|uplata|platby|provoz|otevir|rezim|pro-rodice|materska|skolka|"
                    r"\bms\b|o-nas|about|dokument|povinne", re.I)
CIZI = re.compile(r"casino|kasino|sázk|poker|viagra|porn|escort|doména je na prodej|domain (is )?for sale|"
                  r"buy this domain|parkovan|parked|tato doména|this domain is", re.I)
VZORY = {
    "ico": re.compile(r"I[ČC]O?\s*[:.]?\s*\d[\d ]{6,10}", re.I),
    "vek": re.compile(r"(od\s+(\d|dvou|tří|tri|čtyř|ctyr|jednoho|půl|pul)[^.\n]{0,25}(let|roků|roku|měsíc|mesic))|"
                      r"(ve\s+věku|ve\s+veku|věk\s+dětí|vek\s+deti|děti\s+od|deti\s+od|přijímáme|prijimame)", re.I),
    "cena": re.compile(r"školné|skolne|úplata|uplata|kč\s*/\s*měs|kč\s+měsíčně|kč\s+za\s+měsíc|cena\s+za", re.I),
    "provoz": re.compile(r"provoz(ní\s+doba|\s+školky|\s+mš|\s+je|\s*:)|otevřeno|otevírací\s+doba|provozní\s+doba|"
                         r"\b([5-9])[:.]([0-5]\d)\s*[-–—]\s*(1[5-9])[:.]([0-5]\d)", re.I),
}
MS = re.compile(r"mateřsk|materska|školk|skolk|dětsk[áéou]+\s+skupin|detsk[aeou]+\s+skupin|\bMŠ\b|kindergarten|předškol", re.I)


def bez(s):
    return "".join(c for c in unicodedata.normalize("NFD", (s or "").lower()) if unicodedata.category(c) != "Mn")


_robots = {}


def smim(u):
    p = urllib.parse.urlparse(u)
    k = f"{p.scheme}://{p.netloc}"
    if k not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            req = urllib.request.Request(k + "/robots.txt", headers={"User-Agent": UA})
            rp.parse(urllib.request.urlopen(req, timeout=15).read(300_000).decode("utf-8", "replace").splitlines())
        except Exception:  # noqa: BLE001
            rp = None
        _robots[k] = rp
    rp = _robots[k]
    return True if rp is None else rp.can_fetch(UA, u)


def nacti(u):
    req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept-Language": "cs"})
    with urllib.request.urlopen(req, timeout=25) as r:
        final = r.geturl()
        ct = r.headers.get("Content-Type", "")
        if "html" not in ct.lower() and ct:
            return final, ""
        data = r.read(2_500_000)
    m = re.search(r"charset=([\w-]+)", ct, re.I) or re.search(rb'charset=["\']?([\w-]+)', data[:3000], re.I)
    enc = (m.group(1).decode() if isinstance(m.group(1), bytes) else m.group(1)) if m else "utf-8"
    try:
        return final, data.decode(enc, errors="replace")
    except LookupError:
        return final, data.decode("utf-8", errors="replace")


def text_z(t):
    t = re.sub(r"<script.*?</script>|<style.*?</style>|<noscript.*?</noscript>", " ", t, flags=re.I | re.S)
    t = re.sub(r"<(br|p|div|li|tr|h\d)[^>]*>", "\n", t, flags=re.I)
    return re.sub(r"[ \t\r\f\v]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))


def uryvky(text, vzor, n=8, okoli=140):
    out = []
    for m in vzor.finditer(text):
        a, b = max(0, m.start() - okoli), min(len(text), m.end() + okoli)
        s = re.sub(r"\s+", " ", text[a:b]).strip()
        if not any(s[:60] in o for o in out):
            out.append(s)
        if len(out) >= n:
            break
    return out


def audit(web):
    try:
        if not smim(web):
            return web, {"chyba": "robots"}
        final, t = nacti(web)
        tit = re.search(r"<title[^>]*>(.*?)</title>", t, re.I | re.S)
        titulek = html.unescape(re.sub(r"\s+", " ", tit.group(1))).strip()[:150] if tit else ""
        texty = [(final, text_z(t))]
        host = urllib.parse.urlparse(final).netloc
        odkazy = []
        for m in re.finditer(r'<a[^>]+href=["\']([^"\'#]+)["\']', t, re.I):
            u = urllib.parse.urljoin(final, html.unescape(m.group(1)))
            pu = urllib.parse.urlparse(u)
            if pu.netloc == host and pu.scheme.startswith("http") and not re.search(r"\.(pdf|jpe?g|png|gif|docx?|xlsx?|zip)$", pu.path, re.I) \
                    and ODKAZY.search(bez(urllib.parse.unquote(u))) and u.rstrip("/") != final.rstrip("/") and u not in odkazy:
                odkazy.append(u)
        odkazy.sort(key=lambda u: (0 if re.search(r"kontakt|o-nas|zakladni", u, re.I) else 1 if re.search(r"prijim|zapis|cenik|skoln|uplat|provoz|rodic", u, re.I) else 2, len(u)))
        for u in odkazy[:6]:
            if not smim(u):
                continue
            time.sleep(1)
            try:
                f2, t2 = nacti(u)
            except Exception:  # noqa: BLE001
                continue
            texty.append((f2, text_z(t2)))
        vse = "\n".join(x for _, x in texty)
        cisla = re.sub(r"\s", "", vse)
        ica = sorted(set(re.sub(r"\D", "", m.group(0))[-8:] for m in VZORY["ico"].finditer(vse) if len(re.sub(r"\D", "", m.group(0))) >= 7))
        v = {
            "final": final,
            "titulek": titulek,
            "stranky": [u for u, _ in texty],
            "delka": len(vse),
            "cizi": bool(CIZI.search(titulek) or (len(vse) < 3000 and CIZI.search(vse))),
            "ms": len(MS.findall(vse)),
            "ica": ica[:12],
            "cisla_hash": None,
            "u_vek": uryvky(vse, VZORY["vek"]),
            "u_cena": uryvky(vse, VZORY["cena"]),
            "u_provoz": uryvky(vse, VZORY["provoz"]),
            "u_ico": uryvky(vse, VZORY["ico"], n=4, okoli=80),
            "sloty": {},
        }
        tb = bez(vse)
        for slug in weby[web]:
            z = vstup[slug]
            ico = (z.get("ico") or "").strip()
            ul = bez(z.get("ulice") or "")
            jm = [w for w in re.findall(r"\w{5,}", bez(z.get("nazev") or "")) if w not in ("materska", "skola", "skolka", "detska", "skupina", "zakladni", "soukroma", "prispevkova", "organizace")]
            v["sloty"][slug] = {
                "ico": bool(ico and ico.lstrip("0") and ico in cisla),
                "psc": bool(z.get("psc") and z["psc"] in cisla),
                "ulice": bool(len(ul) >= 5 and ul in tb),
                "jmeno": sum(1 for w in jm if w in tb),
                "jmeno_z": len(jm),
            }
        return web, v
    except Exception as e:  # noqa: BLE001
        return web, {"chyba": str(e)[:120]}


zbyva = [w for w in moje if w not in vystup]
print("cast", CAST, "webu", len(moje), "zbyva", len(zbyva), flush=True)
start = time.time()
with ThreadPoolExecutor(12) as ex:
    for n, (w, v) in enumerate(ex.map(audit, zbyva)):
        vystup[w] = v
        if n % 50 == 0:
            print(n, round(time.time() - start), flush=True)
            json.dump(vystup, open(VYSTUP, "w"), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        if time.time() - start > 5 * 3600:
            break
json.dump(vystup, open(VYSTUP, "w"), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
print("hotovo", len(vystup), "chyb", sum(1 for v in vystup.values() if "chyba" in v))
