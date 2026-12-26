"""Pošle na Discord oznámení o nové verzi overlaye. Bez knihoven, stačí Python 3.10+.

python oznameni.py v0.2.1               pošle zprávu
python oznameni.py v0.2.1 --nanecisto   jen ji vypíše a zkontroluje délku
python oznameni.py v0.2.1 --zkouska     pošle ji bez označení role a hned smaže

Text je v discord/<verze>.md: první řádek "Upozornit: ano" nebo "ne", pak česky, řádek "---", anglicky.
Když soubor chybí, vezmou se krátké novinky z vydání na GitHubu (proměnná POZNAMKY) a role se neoznačí.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = "https://github.com/PavelnaNetu/exilebench-overlay-releases"
TEXTY = Path(__file__).with_name("discord")
BARVA = 0xC8A15A
MAX_POPIS, MAX_CELKEM = 4096, 6000   # limity Discordu na jeden jazyk a na celou zprávu


def z_textu(text):
    """Vrátí (označit roli, česky, anglicky)."""
    hlava, _, telo = text.replace("\r\n", "\n").lstrip("\ufeff\n ").partition("\n")
    volba = re.fullmatch(r"Upozornit:\s*(ano|ne)", hlava.strip(), re.I)
    casti = [c.strip() for c in re.split(r"(?m)^---[ \t]*$", telo)]
    if not volba or len(casti) != 2 or not all(casti):
        raise ValueError('text musí mít první řádek "Upozornit: ano/ne", česky, řádek "---" a anglicky')
    return volba[1].lower() == "ano", *casti


def z_vydani(poznamky):
    """Krátké novinky z vydání: odrážky pod "## New in", česky jsou v citaci."""
    kus = re.search(r"(?ms)^## New in[^\n]*\n(.*?)(?=^Beta:|^## |\Z)", poznamky.replace("\r\n", "\n"))
    radky = kus[1].strip().split("\n") if kus else []
    cesky = "\n".join(r[1:].removeprefix(" ") for r in radky if r.startswith(">")).strip()
    anglicky = "\n".join(r for r in radky if not r.startswith(">")).strip()
    return False, cesky, anglicky


def zprava(tag, oznacit, cesky, anglicky, role):
    verze = tag.removeprefix("v")
    odkaz = f"{REPO}/releases/tag/{tag}"
    vlozky = []
    if cesky:
        vlozky.append({"title": f"ExileBench Overlay {verze} je venku", "color": BARVA, "description":
                       f"{cesky}\n\n**[Stáhnout]({odkaz})** · Už ho máš? Aplikace aktualizaci nabídne sama."})
    if anglicky or not cesky:
        vlozky.append({"title": f"ExileBench Overlay {verze} is out", "color": BARVA, "description":
                       f"{anglicky}\n\n**[Download]({odkaz})** · Already installed? The app offers the update by itself.".strip()})
    for v in vlozky:
        if len(v["description"]) > MAX_POPIS:
            raise ValueError(f"{v['title']}: {len(v['description'])} znaků, Discord dovolí {MAX_POPIS}")
    celkem = sum(len(v["title"]) + len(v["description"]) for v in vlozky)
    if celkem > MAX_CELKEM:
        raise ValueError(f"zpráva má {celkem} znaků, Discord dovolí {MAX_CELKEM}")
    role = role if oznacit else ""
    return {"content": f"<@&{role}>" if role else "", "embeds": vlozky,
            "allowed_mentions": {"parse": [], "roles": [role] if role else []}}


def volej(adresa, telo=None, metoda="POST"):
    data = json.dumps(telo).encode() if telo is not None else None
    for _ in range(4):
        req = urllib.request.Request(adresa, data=data, method=metoda, headers={
            "Content-Type": "application/json", "User-Agent": "Mozilla/5.0 (compatible; exilebench-release)"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                obsah = r.read()
            return json.loads(obsah) if obsah else None
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise RuntimeError(f"Server odpověděl {e.code}") from None
            time.sleep(min(float(e.headers.get("Retry-After") or 5), 60))
    raise RuntimeError("Server nás pořád brzdí")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    tag = next((a for a in sys.argv[1:] if not a.startswith("--")), "")
    nanecisto, zkouska = "--nanecisto" in sys.argv, "--zkouska" in sys.argv
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        sys.exit("Chybí verze, třeba v0.2.1")
    soubor = TEXTY / f"{tag[1:]}.md"
    if soubor.exists():
        oznacit, cesky, anglicky = z_textu(soubor.read_text(encoding="utf-8"))
    else:
        print(f"{soubor.name} chybí, beru krátké novinky z vydání")
        oznacit, cesky, anglicky = z_vydani(os.environ.get("POZNAMKY", ""))
    role = os.environ.get("ROLE_EXILEBENCH", "").strip()
    if oznacit and not zkouska and not re.fullmatch(r"\d{17,20}", role):
        if not nanecisto:
            sys.exit("ROLE_EXILEBENCH není nastavená")
        role = "ROLE"
    telo = zprava(tag, oznacit and not zkouska, cesky, anglicky, role)
    if nanecisto:
        print(telo["content"] or "(bez označení role)")
        for v in telo["embeds"]:
            print(f"\n=== {v['title']}\n{v['description']}")
        print(f"\nCelkem {sum(len(v['title']) + len(v['description']) for v in telo['embeds'])} z {MAX_CELKEM} znaků")
        return
    webhook = os.environ.get("WEBHOOK_EXILEBENCH", "").strip()
    if not re.fullmatch(r"https://(?:\w+\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/[\w-]+", webhook):
        sys.exit("WEBHOOK_EXILEBENCH chybí nebo nevypadá jako adresa webhooku (nesmí končit /github)")
    odpoved = volej(webhook + "?wait=true", telo)
    if zkouska:
        volej(f"{webhook}/messages/{odpoved['id']}", metoda="DELETE")
    print(f"Zkouška v pořádku, kanál {odpoved['channel_id']}, zpráva smazaná" if zkouska else f"{tag}: odesláno")


if __name__ == "__main__":
    main()
