#!/usr/bin/env python3
"""Собирает VLESS (Reality/XHTTP/WS) и Hysteria2 ключи из sources.txt,
отбирает лучшие под РФ (RU-шлюзы + Европа) и пишет sub.txt для Happ."""
import base64, json, os, socket, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

TITLE = os.getenv("PROFILE_TITLE", "LongLife VLESS+HY2")
MAX_KEYS = int(os.getenv("MAX_KEYS", "50"))
SKIP_CHECK = os.getenv("SKIP_CHECK", "0") == "1"
TIMEOUT = float(os.getenv("TCP_TIMEOUT", "3"))

# Приоритет: российские шлюзы (RU/Moscow/White) + ближайшая Европа
COUNTRIES = [c.strip().lower() for c in os.getenv(
    "COUNTRIES",
    "🇷🇺,russia,moscow,msk,spb,white,cidr,"
    "🇩🇪,🇳🇱,🇫🇮,🇸🇪,🇪🇪,🇵🇱,🇱🇻,🇱🇹,"
    "germany,netherlands,finland,sweden,estonia,poland,latvia,lithuania,"
    "[ru],[de],[nl],[fi],[se],[ee],[pl],ru-,de-,nl-,fi-,se-,ee-,pl-"
).split(",") if c.strip()]

MIN_AFTER_FILTER = 15
ALLOWED_SCHEMES = ("vless://", "hysteria2://", "hy2://")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "ignore")


def extract(text):
    if "://" not in text:
        try:
            pad = "=" * (-len(text.strip()) % 4)
            text = base64.b64decode(text.strip() + pad).decode("utf-8", "ignore")
        except Exception:
            return []
    res = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(ALLOWED_SCHEMES):
            res.append(s)
    return res


def parse(link):
    try:
        u = urllib.parse.urlsplit(link)
        if not (u.hostname and u.port):
            return None
        return {
            "link": link,
            "scheme": u.scheme.lower(),
            "user": u.username or "",
            "host": u.hostname,
            "port": u.port,
            "remark": urllib.parse.unquote(u.fragment),
        }
    except Exception:
        return None


def check_node(node):
    # Hysteria2 работает по UDP, TCP-пинг для неё не подходит — оставляем сразу с приоритетом
    if node["scheme"] in ("hysteria2", "hy2"):
        return 10
    if SKIP_CHECK:
        return 0
    best = None
    for _ in range(2):
        t = time.time()
        try:
            with socket.create_connection((node["host"], node["port"]), timeout=TIMEOUT):
                ms = int((time.time() - t) * 1000)
                best = ms if best is None else min(best, ms)
        except Exception:
            pass
    return best


def main():
    urls = [l.strip() for l in open("sources.txt", encoding="utf-8")
            if l.strip() and not l.startswith("#")]
    seen, nodes = set(), []
    for url in urls:
        try:
            links = extract(fetch(url))
            print(f"{url}: {len(links)} ключей", file=sys.stderr)
        except Exception as e:
            print(f"{url}: ОШИБКА {e}", file=sys.stderr)
            continue
        for link in links:
            n = parse(link)
            if not n:
                continue
            key = (n["scheme"], n["host"], n["port"], n["user"])
            if key not in seen:
                seen.add(key)
                nodes.append(n)

    if COUNTRIES:
        flt = [n for n in nodes if any(c in n["remark"].lower() for c in COUNTRIES)]
        if len(flt) >= MIN_AFTER_FILTER:
            nodes = flt
        else:
            print("Мало ключей после фильтра стран, фильтр отключён", file=sys.stderr)

    with ThreadPoolExecutor(max_workers=64) as ex:
        pings = list(ex.map(check_node, nodes))

    alive = sorted([(p, n) for p, n in zip(pings, nodes) if p is not None], key=lambda x: x[0])
    alive = alive[:MAX_KEYS]
    print(f"Отобрано: {len(alive)} из {len(nodes)}", file=sys.stderr)
    if not alive:
        print("Нет живых ключей, sub.txt не перезаписан", file=sys.stderr)
        sys.exit(0)

    lines = [f"#profile-title: {TITLE}", "#profile-update-interval: 1"]
    for ms, n in alive:
        base = n["link"].split("#")[0]
        tag = "HY2" if n["scheme"] in ("hysteria2", "hy2") else f"{ms}ms"
        name = f"[{tag}] {n['remark']}".strip()
        lines.append(base + "#" + urllib.parse.quote(name))

    if os.path.exists("routing.json"):
        data = json.load(open("routing.json", encoding="utf-8"))
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
        lines.append("happ://routing/onadd/" + base64.b64encode(raw).decode())

    open("sub.txt", "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"sub.txt: {len(alive)} ключей сохранено", file=sys.stderr)


if __name__ == "__main__":
    main()
