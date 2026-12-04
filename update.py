#!/usr/bin/env python3
"""Собирает VLESS-ключи из sources.txt + прошлых удачных, проверяет их РЕАЛЬНО
через Xray (запрос через каждый прокси), оставляет лучшие и пишет sub.txt для Happ.
Если Xray недоступен, откатывается на простую TCP-проверку."""
import re, base64, json, os, socket, subprocess, sys, tempfile, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

TITLE = os.getenv("PROFILE_TITLE", "LongLife VLESS")
MAX_KEYS = int(os.getenv("MAX_KEYS", "40"))
MAX_CANDIDATES = int(os.getenv("MAX_CANDIDATES", "500"))
REALITY_ONLY = os.getenv("REALITY_ONLY", "0") == "1"   # 0 = любые VLESS (Reality/TLS/WS/gRPC)
COUNTRIES = [c.strip().lower() for c in os.getenv("COUNTRIES", "").split(",") if c.strip()]  # пусто = любые
XRAY = os.getenv("XRAY", "./xray/xray")
TEST_URL = os.getenv("TEST_URL", "https://cp.cloudflare.com/generate_204")
SKIP_CHECK = os.getenv("SKIP_CHECK", "0") == "1"       # только для тестов
BATCH, BASE_PORT = 40, 21000


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "ignore")


def extract(text):
    if "://" not in text:
        try:
            t = text.strip()
            text = base64.b64decode(t + "=" * (-len(t) % 4)).decode("utf-8", "ignore")
        except Exception:
            return []
    return [l.strip() for l in text.splitlines() if l.strip().startswith("vless://")]


def parse(link):
    try:
        u = urllib.parse.urlsplit(link)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if not (u.username and u.hostname and u.port):
            return None
        if q.get("encryption", "none") not in ("none", ""):
            return None  # новое VLESS-шифрование не поддерживаем
        return {"link": link, "uuid": u.username, "host": u.hostname, "port": u.port,
                "q": q, "security": q.get("security", "none").lower(),
                "remark": re.sub(r"^(\d+ms\s+)+", "", urllib.parse.unquote(u.fragment))}
    except Exception:
        return None


def outbound(n, tag):
    q, net = n["q"], n["q"].get("type", "tcp")
    if net == "tcp" and q.get("headerType", "none") not in ("none", ""):
        return None
    ss = {"network": net, "security": n["security"] if n["security"] in ("tls", "reality") else "none"}
    sni = q.get("sni") or q.get("host") or n["host"]
    if ss["security"] == "tls":
        ss["tlsSettings"] = {"serverName": sni, "fingerprint": q.get("fp") or "chrome"}
        if q.get("alpn"):
            ss["tlsSettings"]["alpn"] = q["alpn"].split(",")
    elif ss["security"] == "reality":
        if not q.get("pbk"):
            return None
        ss["realitySettings"] = {"serverName": sni, "fingerprint": q.get("fp") or "chrome",
                                 "publicKey": q["pbk"], "shortId": q.get("sid", ""),
                                 "spiderX": q.get("spx", "")}
    path = urllib.parse.unquote(q.get("path", "/"))
    if net == "ws":
        ss["wsSettings"] = {"path": path, "headers": {"Host": q.get("host") or sni}}
    elif net == "grpc":
        ss["grpcSettings"] = {"serviceName": q.get("serviceName", "")}
    elif net == "httpupgrade":
        ss["httpupgradeSettings"] = {"path": path, "host": q.get("host") or sni}
    elif net in ("xhttp", "splithttp"):
        ss["network"] = "xhttp"
        ss["xhttpSettings"] = {"path": path, "host": q.get("host") or sni, "mode": q.get("mode", "auto")}
    elif net != "tcp":
        return None
    user = {"id": n["uuid"], "encryption": "none"}
    if q.get("flow"):
        user["flow"] = q["flow"]
    return {"tag": tag, "protocol": "vless", "streamSettings": ss,
            "settings": {"vnext": [{"address": n["host"], "port": n["port"], "users": [user]}]}}


def build_config(batch):
    inb, outb, rules = [], [], []
    for i, n in enumerate(batch):
        outb_i = outbound(n, f"out{i}")
        if not outb_i:
            n["_skip"] = True
            continue
        inb.append({"tag": f"in{i}", "listen": "127.0.0.1", "port": BASE_PORT + i,
                    "protocol": "socks", "settings": {"udp": False}})
        outb.append(outb_i)
        rules.append({"type": "field", "inboundTag": [f"in{i}"], "outboundTag": f"out{i}"})
    return {"log": {"loglevel": "none"}, "inbounds": inb, "outbounds": outb,
            "routing": {"rules": rules}}


def curl_ms(port):
    best = None
    for _ in range(2):
        try:
            r = subprocess.run(["curl", "-s", "-o", "/dev/null", "--max-time", "8",
                                "-x", f"socks5h://127.0.0.1:{port}",
                                "-w", "%{http_code} %{time_total}", TEST_URL],
                               capture_output=True, text=True, timeout=12)
            code, t = r.stdout.split()
            if code in ("200", "204"):
                ms = int(float(t) * 1000)
                best = ms if best is None else min(best, ms)
            else:
                return None  # оба раза должны пройти
        except Exception:
            return None
    return best


def xray_test(nodes):
    res = {}
    for s in range(0, len(nodes), BATCH):
        batch = nodes[s:s + BATCH]
        cfg = build_config(batch)
        if not cfg["inbounds"]:
            continue
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(cfg, f)
        p = subprocess.Popen([XRAY, "run", "-c", f.name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        try:
            idx = [i for i, n in enumerate(batch) if not n.get("_skip")]
            with ThreadPoolExecutor(max_workers=20) as ex:
                for i, ms in zip(idx, ex.map(lambda i: curl_ms(BASE_PORT + i), idx)):
                    if ms is not None:
                        res[id(batch[i])] = ms
        finally:
            p.terminate()
            try: p.wait(5)
            except Exception: p.kill()
    return res


def tcp_ms(n):
    t = time.time()
    try:
        with socket.create_connection((n["host"], n["port"]), timeout=3):
            return int((time.time() - t) * 1000)
    except Exception:
        return None


def main():
    urls = [l.strip() for l in open("sources.txt", encoding="utf-8") if l.strip() and not l.startswith("#")]
    texts = []
    for url in urls:
        try:
            texts.append(fetch(url))
        except Exception as e:
            print(f"{url}: ОШИБКА {e}", file=sys.stderr)
    if os.path.exists("sub.txt"):                      # прошлые удачные ключи тоже перепроверяем
        texts.append(open("sub.txt", encoding="utf-8").read())

    seen, nodes = set(), []
    for t in texts:
        for link in extract(t):
            n = parse(link.split("#")[0] + "#" + (link.split("#", 1)[1] if "#" in link else ""))
            if not n or (REALITY_ONLY and n["security"] != "reality"):
                continue
            if COUNTRIES and not any(c in n["remark"].lower() for c in COUNTRIES):
                continue
            k = (n["host"], n["port"], n["uuid"])
            if k not in seen:
                seen.add(k); nodes.append(n)
    print(f"Уникальных кандидатов: {len(nodes)}", file=sys.stderr)

    # 1) быстрый отсев по TCP
    if not SKIP_CHECK:
        with ThreadPoolExecutor(max_workers=64) as ex:
            pings = list(ex.map(tcp_ms, nodes))
        pairs = sorted([(p, n) for p, n in zip(pings, nodes) if p is not None], key=lambda x: x[0])
        nodes = [n for _, n in pairs][:MAX_CANDIDATES]
        print(f"После TCP-проверки: {len(nodes)}", file=sys.stderr)

    # 2) реальная проверка через Xray
    if SKIP_CHECK:
        scored = [(0, n) for n in nodes]
    elif os.path.exists(XRAY):
        r = xray_test(nodes)
        scored = sorted([(r[id(n)], n) for n in nodes if id(n) in r], key=lambda x: x[0])
        print(f"Реально работают через Xray: {len(scored)}", file=sys.stderr)
    else:
        print("Xray не найден, остаёмся на TCP-проверке", file=sys.stderr)
        scored = [(tcp_ms(n) or 0, n) for n in nodes]

    scored = scored[:MAX_KEYS]
    if not scored:
        print("Нет живых ключей: sub.txt не перезаписан", file=sys.stderr)
        return

    lines = [f"#profile-title: {TITLE}", "#profile-update-interval: 1"]
    for ms, n in scored:
        name = f"{ms}ms {n['remark']}".strip()
        lines.append(n["link"].split("#")[0] + "#" + urllib.parse.quote(name))
    if os.path.exists("routing.json"):
        raw = json.dumps(json.load(open("routing.json", encoding="utf-8")),
                         ensure_ascii=False, separators=(",", ":")).encode()
        lines.append("happ://routing/onadd/" + base64.b64encode(raw).decode())
    open("sub.txt", "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"sub.txt: {len(scored)} ключей", file=sys.stderr)


if __name__ == "__main__":
    main()
