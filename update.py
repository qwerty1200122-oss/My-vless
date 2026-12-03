#!/usr/bin/env python3
"""Собирает VLESS-ключи из sources.txt, проверяет доступность порта,
оставляет самые быстрые и пишет sub.txt для Happ (с роутингом)."""
import base64, json, os, re, socket, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

TITLE = os.getenv("PROFILE_TITLE", "LongLife VLESS")
MAX_KEYS = int(os.getenv("MAX_KEYS", "30"))
REALITY_ONLY = os.getenv("REALITY_ONLY", "1") == "1"
SKIP_CHECK = os.getenv("SKIP_CHECK", "0") == "1"   # только для тестов
TIMEOUT = float(os.getenv("TCP_TIMEOUT", "3"))
# Страны по тексту в названии ключа. Пусто = без фильтра.
COUNTRIES = [c.strip().lower() for c in os.getenv(
    "COUNTRIES",
    "🇩🇪,🇳🇱,🇫🇮,🇸🇪,🇪🇪,germany,netherlands,finland,sweden,estonia,"
    "[de],[nl],[fi],[se],[ee],de-,nl-,fi-,se-,ee-").split(",") if c.strip()]
MIN_AFTER_FILTER = 10  # если после фильтра по странам меньше — фильтр отключается


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "ignore")


def extract(text):
    if "://" not in text:  # возможно, всё в base64
        try:
            pad = "=" * (-len(text.strip()) % 4)
            text = base64.b64decode(text.strip() + pad).decode("utf-8", "ignore")
        except Exception:
            return []
    return [l.strip() for l in text.splitlines() if l.strip().startswith("vless://")]


def parse(link):
    try:
        u = urllib.parse.urlsplit(link)
        q = urllib.parse.parse_qs(u.query)
        if not (u.username and u.hostname and u.port):
            return None
        return {
            "link": link, "uuid": u.username, "host": u.hostname, "port": u.port,
            "security": (q.get("security", [""])[0]).lower(),
            "remark": urllib.parse.unquote(u.fragment),
        }
    except Exception:
        return None


def tcp_ms(node):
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
            print(f"{url}: {len(links)} vless", file=sys.stderr)
        except Exception as e:
            print(f"{url}: ОШИБКА {e}", file=sys.stderr)
            continue
        for link in links:
            n = parse(link)
            if not n or (REALITY_ONLY and n["security"] != "reality"):
                continue
            key = (n["host"], n["port"], n["uuid"])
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
        pings = list(ex.map(tcp_ms, nodes))
    alive = sorted([(p, n) for p, n in zip(pings, nodes) if p is not None], key=lambda x: x[0])
    alive = alive[:MAX_KEYS]
    print(f"Живых: {len(alive)} из {len(nodes)}", file=sys.stderr)
    if not alive:
        print("Нет живых ключей, sub.txt не перезаписан", file=sys.stderr)
        sys.exit(0)

    lines = [f"#profile-title: {TITLE}", "#profile-update-interval: 1"]
    for ms, n in alive:
        base = n["link"].split("#")[0]
        name = f"{ms}ms {n['remark']}".strip()
        lines.append(base + "#" + urllib.parse.quote(name))

    if os.path.exists("routing.json"):
        data = json.load(open("routing.json", encoding="utf-8"))
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
        lines.append("happ://routing/onadd/" + base64.b64encode(raw).decode())

    open("sub.txt", "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"sub.txt: {len(alive)} ключей", file=sys.stderr)


if __name__ == "__main__":
    main()
