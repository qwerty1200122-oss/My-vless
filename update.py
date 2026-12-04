#!/usr/bin/env python3
"""Берёт уже проверенные под РФ списки с GitLab, убирает дубли по разным fp
и собирает чистый sub.txt для Happ."""
import base64, json, os, sys, urllib.parse, urllib.request

TITLE = os.getenv("PROFILE_TITLE", "LongLife CIDR-RU")
MAX_KEYS = int(os.getenv("MAX_KEYS", "80"))
ALLOWED_SCHEMES = ("vless://", "hysteria2://", "hy2://", "trojan://")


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
    return [l.strip() for l in text.splitlines() if l.strip().startswith(ALLOWED_SCHEMES)]


def parse(link):
    try:
        u = urllib.parse.urlsplit(link)
        if not (u.hostname and u.port):
            return None
        return {
            "link": link,
            "key": (u.scheme.lower(), u.hostname, u.port, u.username or ""),
        }
    except Exception:
        return None


def main():
    urls = [l.strip() for l in open("sources.txt", encoding="utf-8")
            if l.strip() and not l.startswith("#")]
    seen, result = set(), []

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
            # Убираем дубли одного и того же сервера с разными fp=safari/chrome/ios
            if n["key"] not in seen:
                seen.add(n["key"])
                result.append(n["link"])

    result = result[:MAX_KEYS]
    if not result:
        print("Нет ключей, sub.txt не перезаписан", file=sys.stderr)
        sys.exit(0)

    lines = [f"# profile-title: {TITLE}", "# profile-update-interval: 1"]
    lines.extend(result)

    if os.path.exists("routing.json"):
        data = json.load(open("routing.json", encoding="utf-8"))
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
        lines.append("happ://routing/onadd/" + base64.b64encode(raw).decode())

    open("sub.txt", "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"sub.txt: сохранено {len(result)} уникальных ключей", file=sys.stderr)


if __name__ == "__main__":
    main()
