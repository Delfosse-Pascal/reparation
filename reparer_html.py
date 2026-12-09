#!/usr/bin/env python3
"""Patch HTML: substitue href rubriques vers URLs canoniques, ajoute CDN manquants.
Backup .bak par fichier. Lecture seule sans --apply."""
import argparse
import json
import shutil
import sys
import unicodedata
from pathlib import Path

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
    sys.stderr.write("Aucun parser HTML disponible.\n")
    sys.exit(2)


HTML_PARSER = pick_parser()

CDN_RESOURCES = [
    {
        "kind": "link",
        "url": "https://filedn.eu/llN3kr5vmyEBPIWCwFj3O6h/Site_Web/basedusite.css",
        "tag": '<link rel="stylesheet" href="https://filedn.eu/llN3kr5vmyEBPIWCwFj3O6h/Site_Web/basedusite.css">',
    },
    {
        "kind": "link",
        "url": "https://filedn.eu/llN3kr5vmyEBPIWCwFj3O6h/Site_Web/style.css",
        "tag": '<link rel="stylesheet" href="https://filedn.eu/llN3kr5vmyEBPIWCwFj3O6h/Site_Web/style.css">',
    },
    {
        "kind": "script",
        "url": "https://filedn.eu/llN3kr5vmyEBPIWCwFj3O6h/Site_Web/script.js",
        "tag": '<script src="https://filedn.eu/llN3kr5vmyEBPIWCwFj3O6h/Site_Web/script.js" defer></script>',
    },
    {
        "kind": "script",
        "url": "https://filedn.eu/llN3kr5vmyEBPIWCwFj3O6h/Site_Web/menu.js",
        "tag": '<script src="https://filedn.eu/llN3kr5vmyEBPIWCwFj3O6h/Site_Web/menu.js" defer></script>',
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


def normalize_text(s):
    if not s:
        return ""
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return " ".join(s.lower().strip().split())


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
            sys.stderr.write(f"ROOT_DIR invalide: {root!r}\n")
            sys.exit(2)
    return cfg


def patch_file(path, url_map, apply_changes, backup_ext, make_backup):
    raw = path.read_bytes()
    enc = detect_encoding(raw)
    try:
        text = raw.decode(enc, errors="replace")
    except Exception as e:
        return {"path": str(path), "error": f"decode: {e}", "changes": [], "patched": False}

    try:
        soup = BeautifulSoup(text, HTML_PARSER)
    except Exception as e:
        return {"path": str(path), "error": f"parse: {e}", "changes": [], "patched": False}

    a_patches = []
    for a in soup.find_all("a", href=True):
        label = link_label(a)
        if not label:
            continue
        key = RUBRIQUE_KEYS[label]
        expected = url_map.get(key)
        if not expected:
            continue
        current = a.get("href") or ""
        if current.strip() != expected:
            a_patches.append(
                {
                    "line": getattr(a, "sourceline", None),
                    "current": current,
                    "expected": expected,
                    "label": label,
                }
            )

    head = soup.head
    cdn_present = set()
    if head:
        for t in head.find_all("link", href=True):
            href = (t.get("href") or "").strip()
            if href in {r["url"] for r in CDN_RESOURCES}:
                cdn_present.add(href)
        for t in head.find_all("script", src=True):
            src = (t.get("src") or "").strip()
            if src in {r["url"] for r in CDN_RESOURCES}:
                cdn_present.add(src)
    missing_cdn = [r for r in CDN_RESOURCES if r["url"] not in cdn_present]

    if not a_patches and not missing_cdn:
        return {"path": str(path), "patched": False, "changes": []}

    changes = []
    lines = text.splitlines(keepends=True)

    for p in a_patches:
        ln = p.get("line")
        current = p["current"]
        expected = p["expected"]
        replaced = False
        if ln and 1 <= ln <= len(lines):
            line_text = lines[ln - 1]
            for old, new in (
                (f'href="{current}"', f'href="{expected}"'),
                (f"href='{current}'", f"href='{expected}'"),
            ):
                if old in line_text:
                    lines[ln - 1] = line_text.replace(old, new, 1)
                    changes.append(f"L{ln} | {p['label']} | {current} -> {expected}")
                    replaced = True
                    break
        if not replaced:
            changes.append(f"L{ln} | {p['label']} | ECHEC remplacement de `{current}` (motif non trouve sur la ligne)")

    new_text = "".join(lines)

    if missing_cdn:
        block = "\n    " + "\n    ".join(r["tag"] for r in missing_cdn) + "\n"
        if "</head>" in new_text:
            new_text = new_text.replace("</head>", block + "</head>", 1)
            for r in missing_cdn:
                changes.append(f"CDN ajoute: {r['url']}")
        elif "</HEAD>" in new_text:
            new_text = new_text.replace("</HEAD>", block + "</HEAD>", 1)
            for r in missing_cdn:
                changes.append(f"CDN ajoute (HEAD majuscule): {r['url']}")
        else:
            changes.append(f"AVERTISSEMENT: balise </head> introuvable, {len(missing_cdn)} CDN non injectes")

    will_change = new_text != text
    if will_change and apply_changes:
        if make_backup:
            bak = path.with_suffix(path.suffix + backup_ext)
            if not bak.exists():
                shutil.copy2(path, bak)
        path.write_text(new_text, encoding=enc, errors="replace")

    return {
        "path": str(path),
        "patched": will_change and apply_changes,
        "would_patch": will_change,
        "changes": changes,
    }


def main():
    parser = argparse.ArgumentParser(description="Patch HTML cassees (URLs + CDN manquants)")
    parser.add_argument("--config", default="audit_config.json")
    parser.add_argument("--root", default=None, help="Override ROOT_DIR du config")
    parser.add_argument("--apply", action="store_true", help="Applique reellement (sinon dry-run)")
    parser.add_argument("--backup", action="store_true", help="Cree fichier .bak avant ecrasement (defaut: non)")
    parser.add_argument("--backup-ext", default=".bak")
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
    url_map = {k: cfg[k].strip() for k in cfg if k.startswith("URL_")}

    files = sorted(
        p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in (".html", ".htm")
    )
    if not files:
        sys.stderr.write(f"Aucun .html/.htm sous {root}\n")
        sys.exit(2)

    results = [patch_file(p, url_map, args.apply, args.backup_ext, args.backup) for p in files]

    total = len(results)
    touched = sum(1 for r in results if r.get("would_patch"))
    applied = sum(1 for r in results if r.get("patched"))
    errored = sum(1 for r in results if r.get("error"))

    mode = "APPLY" if args.apply else "DRY-RUN"
    print(f"Mode: {mode}")
    print(f"Fichiers scannes: {total}")
    print(f"A modifier: {touched}")
    print(f"Modifies: {applied}")
    if errored:
        print(f"Erreurs: {errored}")
    print()

    log_name = "patch_log.md" if args.apply else "patch_log_dryrun.md"
    log_path = root / log_name
    with log_path.open("w", encoding="utf-8") as f:
        f.write(f"# Patch log ({mode})\n\n")
        f.write(f"- Racine: `{root}`\n")
        f.write(f"- Fichiers scannes: {total}\n")
        f.write(f"- A modifier: {touched}\n")
        f.write(f"- Modifies: {applied}\n")
        f.write(f"- Backup ext: `{args.backup_ext}`\n\n")
        for r in results:
            if r.get("error"):
                f.write(f"## [ERR] {r['path']}\n- {r['error']}\n\n")
                continue
            if r["changes"]:
                tag = "MODIFIE" if r.get("patched") else ("A MODIFIER" if r.get("would_patch") else "INFO")
                f.write(f"## [{tag}] {r['path']}\n")
                for c in r["changes"]:
                    f.write(f"- {c}\n")
                f.write("\n")
    print(f"Log: {log_path}")

    sys.exit(0 if errored == 0 else 1)


if __name__ == "__main__":
    main()
