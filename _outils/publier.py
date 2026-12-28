#!/usr/bin/env python3
"""Fabrique le site complet à partir des pages HTML et des articles écrits par le client.

  python3 _outils/publier.py [--racine .] [--sortie _site] [--aujourdhui AAAA-MM-JJ]

Le réglage est dans publication.json. Les pages HTML du site ne sont jamais modifiées dans le
dépôt : la copie finie est écrite dans le dossier de sortie. Si un article est illisible, rien
n'est produit et le script s'arrête : le site déjà en ligne reste donc tel quel.
"""
import argparse, datetime as dt, html, json, re, shutil, sys, unicodedata
from pathlib import Path
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import nh3, yaml
from markdown_it import MarkdownIt
from PIL import Image, ImageOps

MOIS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
LARGEURS = (480, 960, 1440)
HORS_SITE = {".git", ".github", "_outils", "_site", "contenu", "publication.json", ".pages.yml",
             ".gitignore", "node_modules", "LISEZ-MOI.md"}
BALISES = {"p", "br", "hr", "h2", "h3", "h4", "strong", "em", "s", "del", "ul", "ol", "li", "a", "img",
           "blockquote", "code", "pre", "table", "thead", "tbody", "tr", "th", "td", "figure", "figcaption"}
ATTRIBUTS = {"a": {"href", "title"}, "img": {"src", "alt", "title"}, "ol": {"start"}}


class Erreur(Exception):
    pass


avis = []


def slug(t):
    t = unicodedata.normalize("NFKD", t.replace("œ", "oe").replace("æ", "ae")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")


def date_fr(d):
    return f"{'1er' if d.day == 1 else d.day} {MOIS[d.month - 1]} {d.year}"


def texte_nu(h):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def couper(t, n):
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= n:
        return t
    return t[:n - 1].rsplit(" ", 1)[0].rstrip(" ,;:.") + "…"


def lire(f):
    brut = f.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    m = re.match(r"^---\n(.*?)\n---[ \t]*(?:\n|$)(.*)$", brut, re.S)
    if not m:
        raise Erreur(f"{f.name} : l'en-tête de l'article (titre, date) est absent ou abîmé.")
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as e:
        raise Erreur(f"{f.name} : l'en-tête de l'article est illisible ({str(e).splitlines()[0]}).")
    if not isinstance(meta, dict) or not str(meta.get("titre") or "").strip():
        raise Erreur(f"{f.name} : l'article n'a pas de titre.")
    return meta, m.group(2)


def lire_date(v, f):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        raise Erreur(f"{f.name} : la date « {v} » n'est pas valable.")


class Photos:
    """Redresse, allège et met en WebP. Supprime aussi les données cachées (lieu de prise de vue)."""

    def __init__(self, source, sortie):
        self.source, self.sortie, self.faites = source, sortie, {}

    def faire(self, chemin):
        nom = unquote(str(chemin).split("?")[0]).rsplit("/", 1)[-1]
        if nom in self.faites:
            return self.faites[nom]
        f = next((p for p in self.source.rglob("*") if p.is_file() and p.name == nom), None) if self.source.is_dir() else None
        res = None
        if not f:
            avis.append(f"photo introuvable, ignorée : {nom}")
        else:
            try:
                with Image.open(f) as im:
                    im = ImageOps.exif_transpose(im)
                    im = im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB")
                    base = slug(f.stem) or "photo"
                    if any(r and r["base"] == base for r in self.faites.values()):
                        base += "-" + slug(f.suffix)
                    self.sortie.mkdir(parents=True, exist_ok=True)
                    tailles = [l for l in LARGEURS if l < im.width] + ([im.width] if im.width <= LARGEURS[-1] else [])
                    versions = []
                    for l in tailles:
                        h = max(1, round(im.height * l / im.width))
                        n = f"{base}-{l}.webp"
                        im.resize((l, h), Image.LANCZOS).save(self.sortie / n, "WEBP", quality=78, method=5)
                        versions.append((n, l, h))
                    res = {"base": base, "versions": versions}
            except Exception as e:  # fichier abîmé ou format non géré : l'article paraît sans la photo
                avis.append(f"photo illisible, ignorée : {nom} ({type(e).__name__})")
        self.faites[nom] = res
        return res

    def balise(self, chemin, alt, dossier, tailles, rapide=False, classe=""):
        r = self.faire(chemin)
        if not r:
            return ""
        n, l, h = r["versions"][-1]
        jeu = ", ".join(f"{dossier}{a} {b}w" for a, b, _ in r["versions"])
        c = f' class="{classe}"' if classe else ""
        quand = 'fetchpriority="high"' if rapide else 'loading="lazy" decoding="async"'
        return (f'<img{c} src="{dossier}{n}" srcset="{jeu}" sizes="{tailles}" width="{l}" height="{h}" '
                f'alt="{html.escape(alt, quote=True)}" {quand}>')


def corps_html(md, photos, dossier, titre):
    h = MarkdownIt("commonmark", {"html": True, "linkify": True, "breaks": True}).enable(
        ["table", "strikethrough", "linkify"]).render(md)
    # Le titre de la page est déjà le seul h1.
    h = re.sub(r"<(/?)h1\b", r"<\1h2", h)
    h = re.sub(r"<(/?)h[56]\b", r"<\1h4", h)
    h = re.sub(r"<(/?)b>", r"<\1strong>", h)
    h = re.sub(r"<(/?)i>", r"<\1em>", h)
    h = nh3.clean(h, tags=BALISES, attributes=ATTRIBUTS, url_schemes={"http", "https", "mailto", "tel"},
                  link_rel=None)

    def image(m):
        a = dict(re.findall(r'(\w+)="([^"]*)"', m.group(0)))
        src = html.unescape(a.get("src", ""))
        if re.match(r"https?:", src):
            avis.append(f"photo d'un autre site, ignorée : {src}")
            return ""
        return photos.balise(src, html.unescape(a.get("alt", "")), dossier, "(max-width: 760px) 92vw, 680px")

    h = re.sub(r"<img\b[^>]*>", image, h)
    h = re.sub(r'<a href="(https?://[^"]+)"', r'<a href="\1" rel="noopener"', h)
    h = re.sub(r"(<table>.*?</table>)", r'<div class="tableau">\1</div>', h, flags=re.S)
    h = re.sub(r"<(p|h2|h3|h4)>(?:\s|&nbsp;|\u00a0|<br\s*/?>)*</\1>\n?", "", h)
    # Un premier intertitre identique au titre de la page ferait doublon.
    m = re.match(r"\s*<h2>(.*?)</h2>", h, re.S)
    if m and slug(texte_nu(m.group(1))) == slug(titre):
        h = h[m.end():]
    return h.strip()


def entre(page, nom, contenu, f):
    motif = re.compile(rf"(<!-- {nom} -->).*?(<!-- /{nom} -->)", re.S)
    if not motif.search(page):
        raise Erreur(f"{f} : le repère {nom} est absent de la page.")
    return motif.sub(lambda m: m.group(1) + contenu + m.group(2), page)


def carte(a, photos, base, niveau, premiere=False):
    img = photos.balise(a["photo"], "", base + "articles/photos/",
                        "(max-width: 760px) 92vw, 560px", classe="carte-photo") if a["photo"] else ""
    c = "carte-article" + ("" if img else " sans-photo") + (" a-la-une" if premiere else "")
    return (f'\n<article class="{c}">{img}<div class="carte-texte"><time datetime="{a["date"]}">{date_fr(a["date"])}</time>'
            f'<h{niveau}><a href="{base}articles/{a["slug"]}.html">{html.escape(a["titre"])}</a></h{niveau}>'
            f'<p>{html.escape(a["resume"])}</p></div></article>')


def un_site(racine, sortie, s, jour):
    dossier = sortie / s["site"] if s["site"] not in (".", "") else sortie
    contenu = racine / s["articles"]
    shutil.rmtree(dossier / "articles", ignore_errors=True)  # toujours refait à partir des textes du client
    photos = Photos(racine / s["photos"], dossier / "articles" / "photos")
    liste, vus = [], {}
    for f in sorted(contenu.glob("*.md")) if contenu.is_dir() else []:
        meta, md = lire(f)
        if meta.get("visible") is False:
            continue
        d = lire_date(meta.get("date") or jour, f)
        if d > jour:
            avis.append(f"programmé pour le {date_fr(d)} : {f.stem}")
            continue
        sl = slug(f.stem) or "article"
        if sl in vus:
            raise Erreur(f"{f.name} et {vus[sl]} donneraient la même adresse de page.")
        vus[sl] = f.name
        titre = re.sub(r"\s+", " ", str(meta["titre"])).strip()
        corps = corps_html(md, photos, "photos/", titre)
        nu = texte_nu(re.sub(r"<h\d>.*?</h\d>", " ", corps, flags=re.S))
        resume = str(meta.get("resume") or "").strip() or couper(nu, 155) or titre
        liste.append({"slug": sl, "titre": titre, "date": d, "resume": couper(resume, 240),
                      "photo": meta.get("photo") or "", "alt": str(meta.get("photo_description") or "").strip(),
                      "corps": corps, "minutes": max(1, round(len(nu.split()) / 220))})
    liste.sort(key=lambda a: (a["date"], a["slug"]), reverse=True)

    # Une page par article
    fm = dossier / "modele-article.html"
    modele = fm.read_text(encoding="utf-8")
    fm.unlink()
    for i, a in enumerate(liste):
        url = f'{s["url"]}articles/{a["slug"]}.html'
        photo = photos.balise(a["photo"], a["alt"], "photos/", "(max-width: 1100px) 92vw, 1040px", True,
                              "article-photo") if a["photo"] else ""
        rep = photos.faire(a["photo"]) if a["photo"] else None
        partage = f'{s["url"]}articles/photos/{rep["versions"][-1][0]}' if rep else s.get("image_partage", "")
        ld = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": a["titre"],
              "description": a["resume"], "datePublished": str(a["date"]), "inLanguage": "fr-FR",
              "mainEntityOfPage": url, "author": s["auteur"], "publisher": s["editeur"]}
        if partage:
            ld["image"] = partage
        autres = [x for x in liste if x is not a][:2]
        valeurs = {
            "TITRE": html.escape(a["titre"]), "TITRE_ONGLET": html.escape(f'{a["titre"]} | {s["nom"]}'),
            "RESUME": html.escape(a["resume"], quote=True), "URL": url, "DATE": str(a["date"]),
            "DATE_FR": date_fr(a["date"]), "MINUTES": f'{a["minutes"]} min', "PHOTO": photo, "CORPS": a["corps"],
            "IMAGE_PARTAGE": partage,
            "JSONLD": json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c"),
            "AUTRES": "".join(carte(x, photos, "../", 3) for x in autres),
            "AUTRES_CACHE": "" if autres else " hidden",
        }
        page = re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: valeurs[m.group(1)], modele)
        cible = dossier / "articles" / f'{a["slug"]}.html'
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_text(page, encoding="utf-8")

    vide = '\n<p class="aucun-article">Les premiers articles arrivent bientôt.</p>\n'
    fl = dossier / "articles.html"
    fl.write_text(entre(fl.read_text(encoding="utf-8"), "ARTICLES",
                        "".join(carte(a, photos, "", 2, i == 0) for i, a in enumerate(liste)) + "\n" if liste else vide, fl.name),
                  encoding="utf-8")
    fa = dossier / "index.html"
    fa.write_text(entre(fa.read_text(encoding="utf-8"), "DERNIERS-ARTICLES",
                        "".join(carte(a, photos, "", 3) for a in liste[:3]) + "\n" if liste else vide, fa.name), encoding="utf-8")
    fs = dossier / "sitemap.xml"
    if fs.exists():
        urls = "".join(f'\n  <url><loc>{html.escape(s["url"])}articles/{a["slug"]}.html</loc><lastmod>{a["date"]}</lastmod></url>'
                       for a in liste)
        fs.write_text(entre(fs.read_text(encoding="utf-8"), "ARTICLES", urls + "\n  ", fs.name), encoding="utf-8")
    print(f'{s["nom"]} : {len(liste)} article(s) en ligne')


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--racine", default=".")
    p.add_argument("--sortie", default="_site")
    p.add_argument("--aujourdhui")
    o = p.parse_args()
    racine = Path(o.racine).resolve()
    sortie = Path(o.sortie).resolve()
    jour = dt.date.fromisoformat(o.aujourdhui) if o.aujourdhui else dt.datetime.now(ZoneInfo("Europe/Paris")).date()
    reglage = json.loads((racine / "publication.json").read_text(encoding="utf-8"))
    essai = sortie.with_name(sortie.name + ".en-cours")
    shutil.rmtree(essai, ignore_errors=True)
    try:
        shutil.copytree(racine, essai, ignore=lambda d, noms: {n for n in noms if n == sortie.name or n == essai.name or
                                                               n == "__pycache__" or (Path(d) == racine and n in HORS_SITE)})
        for s in reglage["sites"]:
            un_site(racine, essai, s, jour)
    except Erreur as e:
        shutil.rmtree(essai, ignore_errors=True)
        print(f"::error::Publication arrêtée, le site en ligne n'a pas changé. {e}")
        sys.exit(1)
    shutil.rmtree(sortie, ignore_errors=True)
    essai.rename(sortie)
    for a in dict.fromkeys(avis):
        print(f"::warning::{a}")


if __name__ == "__main__":
    main()
