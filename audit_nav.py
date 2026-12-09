#!/usr/bin/env python3
"""Audit navigation HTML — verification seule, aucune modification."""
import argparse
import json
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

try:
    from bs4 import BeautifulSoup
except ImportError:
    sys.stderr.write("Dependance manquante: pip install beautifulsoup4\n")
    sys.exit(2)


def pick_parser():
    for name in ("lxml", "html.parser"):
        try:
            BeautifulSoup("<p>x</p>", name)
            return name
        except Exception:
            continue
    sys.stderr.write("Aucun parser HTML disponible (ni lxml ni html.parser).\n")
    sys.exit(2)


HTML_PARSER = pick_parser()


CDN_RESOURCES = [
    {
        "kind": "link",
        "url": "https://filedn.eu/llN3kr5vmyEBPIWCwFj3O6h/Site_Web/basedusite.css",
        "rel": "stylesheet",
    },
    {
        "kind": "link",
        "url": "https://filedn.eu/llN3kr5vmyEBPIWCwFj3O6h/Site_Web/style.css",
        "rel": "stylesheet",
    },
    {
        "kind": "script",
        "url": "https://filedn.eu/llN3kr5vmyEBPIWCwFj3O6h/Site_Web/script.js",
        "defer": True,
    },
    {
        "kind": "script",
        "url": "https://filedn.eu/llN3kr5vmyEBPIWCwFj3O6h/Site_Web/menu.js",
        "defer": True,
    },
]

RUBRIQUE_KEYS = {
    "accueil": "URL_ACCUEIL",
    "menu rapide": "URL_PROGET",
    "aleatoire": "URL_SITEALEATOIRE",
    "mes bannieres": "URL_BANNIERES",
    "musique pascal": "URL_MUSIQUE",
    "menu sociaux": "URL_SOCIAUX",
    "mon arts": "URL_ARTS",
    "video en ligne": "URL_VIDEO_LIGNE",
    "clips video": "URL_CLIPS",
    "folie de pascal": "URL_MEMO",
    "illution optique": "URL_ILLUSION",
    "illusion optique": "URL_ILLUSION",
}

REQUIRED_URL_KEYS = sorted(set(RUBRIQUE_KEYS.values()))


def normalize_text(s):
    if not s:
        return ""
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = s.lower().strip()
    return " ".join(s.split())


def load_config(path, require_root=True):
    p = Path(path)
    if not p.is_file():
        sys.stderr.write(f"Config introuvable: {p}\n")
        sys.exit(2)
    with p.open("r", encoding="utf-8") as f:
        cfg = json.load(f)

    if require_root:
        root = cfg.get("ROOT_DIR", "").strip()
        if not root or root.startswith("<") or not Path(root).is_dir():
            sys.stderr.write(f"ROOT_DIR invalide ou absent: {root!r}\n")
            sys.exit(2)

    missing = []
    for key in REQUIRED_URL_KEYS:
        val = cfg.get(key, "").strip()
        if not val or val.startswith("<"):
            missing.append(key)
    if missing:
        sys.stderr.write("Config incomplet. URLs vides: " + ", ".join(missing) + "\n")
        sys.exit(2)

    return cfg


def detect_encoding(raw):
    head = raw[:4096].decode("ascii", errors="ignore").lower()
    if "charset=" in head:
        try:
            enc = (
                head.split("charset=", 1)[1]
                .split('"')[0]
                .split("'")[0]
                .split(">")[0]
                .split(";")[0]
                .strip()
            )
            "test".encode(enc)
            return enc
        except Exception:
            pass
    return "utf-8"


def read_html(path):
    raw = path.read_bytes()
    enc = detect_encoding(raw)
    return raw.decode(enc, errors="replace")


def classify_url_diff(expected, found):
    if not found:
        return "missing"
    e = urlparse(expected)
    f = urlparse(found)
    if not f.scheme:
        return "local_path"
    if f.netloc.lower() != e.netloc.lower():
        return "domain_swap"
    if f.path != e.path:
        if f.path.lower() == e.path.lower():
            return "case_diff"
        return "path_swap"
    if f.query != e.query or f.fragment != e.fragment:
        return "extra_param"
    return "other"


def find_near_match(tags, attr, expected_url):
    filename = expected_url.rsplit("/", 1)[-1].lower()
    for t in tags:
        val = (t.get(attr) or "").lower()
        if filename and filename in val:
            return t
    return None


def check_cdn(soup):
    head = soup.head or soup
    issues = []
    links = head.find_all("link", href=True)
    scripts = head.find_all("script", src=True)

    for res in CDN_RESOURCES:
        if res["kind"] == "link":
            match = next(
                (t for t in links if (t.get("href") or "").strip() == res["url"]),
                None,
            )
            if match is None:
                near = find_near_match(links, "href", res["url"])
                issues.append(
                    {
                        "resource": res["url"],
                        "type": "missing"
                        if near is None
                        else classify_url_diff(res["url"], (near.get("href") or "").strip()),
                        "found": (near.get("href") or "").strip() if near else None,
                        "line": getattr(near, "sourceline", None) if near else None,
                    }
                )
                continue
            rel = match.get("rel") or []
            if isinstance(rel, str):
                rel = [rel]
            if res["rel"] not in rel:
                issues.append(
                    {
                        "resource": res["url"],
                        "type": "rel_invalid",
                        "found": f"rel={rel}",
                        "line": getattr(match, "sourceline", None),
                    }
                )
        else:
            match = next(
                (t for t in scripts if (t.get("src") or "").strip() == res["url"]),
                None,
            )
            if match is None:
                near = find_near_match(scripts, "src", res["url"])
                issues.append(
                    {
                        "resource": res["url"],
                        "type": "missing"
                        if near is None
                        else classify_url_diff(res["url"], (near.get("src") or "").strip()),
                        "found": (near.get("src") or "").strip() if near else None,
                        "line": getattr(near, "sourceline", None) if near else None,
                    }
                )
                continue
            if res.get("defer") and not match.has_attr("defer"):
                issues.append(
                    {
                        "resource": res["url"],
                        "type": "defer_missing",
                        "found": None,
                        "line": getattr(match, "sourceline", None),
                    }
                )
    return issues


def link_label(a):
    candidates = [a.get_text(separator=" ", strip=True), a.get("title", ""), a.get("aria-label", "")]
    for img in a.find_all("img"):
        candidates.append(img.get("alt", ""))
        candidates.append(img.get("title", ""))
    for c in candidates:
        n = normalize_text(c)
        if n in RUBRIQUE_KEYS:
            return n
    return None


def check_navigation(soup, url_map):
    issues = []
    seen = set()
    for a in soup.find_all("a", href=True):
        label = link_label(a)
        if not label:
            continue
        key = RUBRIQUE_KEYS[label]
        expected = url_map[key]
        found = (a.get("href") or "").strip()
        seen.add(key)
        if found != expected:
            issues.append(
                {
                    "rubrique": label,
                    "key": key,
                    "expected": expected,
                    "found": found,
                    "type": classify_url_diff(expected, found),
                    "line": getattr(a, "sourceline", None),
                }
            )
    expected_keys = set(REQUIRED_URL_KEYS)
    for key in expected_keys - seen:
        issues.append(
            {
                "rubrique": key,
                "key": key,
                "expected": url_map[key],
                "found": None,
                "type": "rubrique_absente",
                "line": None,
            }
        )
    return issues


def audit_file(path, url_map):
    rec = {"path": str(path), "cdn_issues": [], "nav_issues": [], "ok": False, "error": None}
    try:
        html = read_html(path)
    except Exception as e:
        rec["error"] = f"read: {e}"
        return rec
    try:
        soup = BeautifulSoup(html, HTML_PARSER)
    except Exception as e:
        rec["error"] = f"parse: {e}"
        return rec
    rec["cdn_issues"] = check_cdn(soup)
    rec["nav_issues"] = check_navigation(soup, url_map)
    rec["ok"] = not rec["cdn_issues"] and not rec["nav_issues"]
    return rec


def render_report(results, root):
    lines = ["# Audit navigation HTML", ""]
    total = len(results)
    ok = sum(1 for r in results if r.get("ok"))
    errored = sum(1 for r in results if r.get("error"))
    ko = total - ok - errored
    lines.append(f"- Racine: `{root}`")
    lines.append(f"- Fichiers scannes: {total}")
    lines.append(f"- OK: {ok}")
    lines.append(f"- KO: {ko}")
    lines.append(f"- Erreurs lecture/parse: {errored}")
    lines.append("")

    histo = Counter()
    url_errors = Counter()
    for r in results:
        for i in r.get("cdn_issues", []):
            histo[i["type"]] += 1
            if i.get("found"):
                url_errors[i["found"]] += 1
        for i in r.get("nav_issues", []):
            histo[i["type"]] += 1
            if i.get("found"):
                url_errors[i["found"]] += 1

    if histo:
        lines.append("## Histogramme alterations")
        for t, n in histo.most_common():
            lines.append(f"- {t}: {n}")
        lines.append("")

    if url_errors:
        lines.append("## Top URLs erronees")
        for u, n in url_errors.most_common(10):
            lines.append(f"- ({n}x) `{u}`")
        lines.append("")

    lines.append("## Detail par fichier")
    lines.append("")
    for r in sorted(results, key=lambda x: (x.get("ok", False), x["path"])):
        if r.get("error"):
            lines.append(f"### [ERR] {r['path']}")
            lines.append(f"- {r['error']}")
            lines.append("")
            continue
        status = "OK" if r["ok"] else "KO"
        lines.append(f"### [{status}] {r['path']}")
        if r["cdn_issues"]:
            lines.append("")
            lines.append("**CDN menu:**")
            for i in r["cdn_issues"]:
                loc = f"L{i['line']}" if i.get("line") else "L?"
                lines.append(
                    f"- {loc} | type=`{i['type']}` | attendu=`{i['resource']}` | trouve=`{i.get('found')}`"
                )
        if r["nav_issues"]:
            lines.append("")
            lines.append("**Navigation:**")
            for i in r["nav_issues"]:
                loc = f"L{i['line']}" if i.get("line") else "L?"
                lines.append(
                    f"- {loc} | rubrique=`{i['rubrique']}` | type=`{i['type']}` | attendu=`{i['expected']}` | trouve=`{i.get('found')}`"
                )
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Audit liens navigation HTML (lecture seule)")
    parser.add_argument("--config", default="audit_config.json", help="Chemin config JSON")
    parser.add_argument("--root", default=None, help="Override ROOT_DIR du config")
    parser.add_argument("--output", default=None, help="Chemin rapport (defaut: ROOT_DIR/audit_report.md)")
    args = parser.parse_args()

    cfg = load_config(args.config, require_root=(args.root is None))
    if args.root:
        root_override = Path(args.root)
        if not root_override.is_dir():
            sys.stderr.write(f"--root invalide: {root_override}\n")
            sys.exit(2)
        root = root_override
    else:
        root = Path(cfg["ROOT_DIR"])
    url_map = {k: cfg[k].strip() for k in REQUIRED_URL_KEYS}

    files = sorted(
        p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in (".html", ".htm")
    )
    if not files:
        sys.stderr.write(f"Aucun .html/.htm trouve sous {root}\n")
        sys.exit(2)

    results = [audit_file(p, url_map) for p in files]
    report = render_report(results, root)

    out_path = Path(args.output) if args.output else (root / "audit_report.md")
    out_path.write_text(report, encoding="utf-8")
    print(f"Rapport ecrit: {out_path}")
    print(f"Fichiers: {len(results)} | OK: {sum(1 for r in results if r.get('ok'))} | KO/ERR: {sum(1 for r in results if not r.get('ok'))}")

    failed = any(not r.get("ok", False) for r in results)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
