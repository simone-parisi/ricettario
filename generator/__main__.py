"""Validate recipes and render a self-contained static cookbook."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import warnings
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit

import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape
from PIL import Image, ImageDraw, ImageOps

from .recipes import compare, list_ingredients, read_recipe

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "website"
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def config_for(root, base_path=None):
    config = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
    path = urlsplit(base_path if base_path is not None else config["base_path"]).path
    parts = path.strip("/").split("/") if path.strip("/") else []
    if any(not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", part) for part in parts):
        raise ValueError("Invalid base path")
    config["base"] = "/" + "/".join(parts) + ("/" if parts else "")
    languages = config["languages"]
    if config["default_language"] not in languages or any(
        not SLUG.fullmatch(lang) or lang not in config["titles"] for lang in languages
    ):
        raise ValueError("Configure a title and valid identifier for every language")
    if config["theme"] not in {"system", "light", "dark"}:
        raise ValueError("theme must be system, light or dark")
    if config["measurement_system"] != "metric":
        raise ValueError("Only metric measurements are supported")
    return config


def load_collection(root, config):
    collection = {}
    for folder in sorted((root / "recipes").iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        if not SLUG.fullmatch(folder.name):
            raise ValueError(f"{folder}: use a lowercase URL slug")
        translations = {}
        for lang, settings in config["languages"].items():
            path = folder / f"{lang}.cook"
            if not path.is_file():
                warnings.warn(f"{folder.name}: missing {lang} translation", stacklevel=2)
                continue
            try:
                translations[lang] = read_recipe(path, settings["locale"])
            except (ValueError, KeyError, TypeError) as error:
                raise ValueError(f"{path}: {error}") from error
        if not translations:
            raise ValueError(f"{folder}: no usable translations")
        for message in compare(translations):
            warnings.warn(f"{folder.name}: {message}", stacklevel=2)
        collection[folder.name] = translations
    return collection


def image_variants(folder, out, stem):
    sources = sorted(path for path in folder.iterdir()
                     if path.stem.lower() == stem and
                     path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"})
    if not sources:
        return None
    if len(sources) > 1:
        raise ValueError(f"{folder}: more than one photograph named {stem}")
    images = []
    with Image.open(sources[0]) as source:
        original = ImageOps.exif_transpose(source).convert("RGB")
        for width in sorted({min(original.width, width) for width in (480, 960, 1440)}):
            photo = original.copy()
            photo.thumbnail((width, max(1, round(width * original.height / original.width))))
            relative = f"images/{folder.name}-{stem}-{photo.width}.webp"
            (out / relative).parent.mkdir(exist_ok=True)
            photo.save(out / relative, "WEBP", quality=82, method=6)
            images.append(dict(path=relative, width=photo.width, height=photo.height))
    return images


def write(out, path, text):
    target = out / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def display_quantity(q, locale):
    if not q:
        return ""
    value = q["value"]
    unit = q["unit"]
    if isinstance(value, str):
        return " ".join(part for part in (value, unit) if part)
    values = value if isinstance(value, list) else [value]
    if unit.lower() in {"g", "kg", "ml", "l"}:
        small, large = ("g", "kg") if unit.lower().endswith("g") else ("ml", "L")
        multiplier = 1000 if unit.lower() in {"kg", "l"} else 1
        values = [number * multiplier for number in values]
        if values[0] >= 1000:
            values = [number / 1000 for number in values]
            unit = large
        else:
            unit = small
    numbers = [format(number, ".5g") for number in values]
    amount = "–".join(numbers)
    if locale.startswith("it"):
        amount = amount.replace(".", ",")
    return " ".join(part for part in (amount, unit) if part)


def short_commit(root):
    if not (root / ".git").exists():
        return None
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=root,
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def build(root, out, config, collection):
    built_at = datetime.now(ZoneInfo("Europe/Rome")).replace(microsecond=0)
    commit = short_commit(root)
    env = Environment(loader=FileSystemLoader(WEB / "templates"), autoescape=select_autoescape(),
                      trim_blocks=True, lstrip_blocks=True)
    env.filters["amount"] = display_quantity
    for directory in ("css", "js", "icons", "audio"):
        shutil.copytree(WEB / directory, out / directory, dirs_exist_ok=True)
    (out / "images").mkdir(exist_ok=True)
    for banner in (WEB / "banners").glob("*.png"):
        with Image.open(banner) as image:
            image.save(out / "images" / banner.with_suffix(".webp").name, "WEBP", quality=86)
    for size in (192, 512):
        icon = Image.new("RGB", (size, size), "#174957")
        draw = ImageDraw.Draw(icon)
        for left in (0.25, 0.53):
            draw.rounded_rectangle((size * left, size * .29, size * (left + .22), size * .68),
                                   radius=size * .025, fill="#fff7ed")
        icon.save(out / "icons" / f"book-{size}.png")
    shutil.copyfile(root / "LICENSE", out / "software-license.txt")
    shutil.copyfile(root / "recipes/LICENSE", out / "content-license.txt")
    write(out, ".nojekyll", "")
    base = config["base"]
    photos = {}
    for slug, translations in collection.items():
        folder = root / "recipes" / slug
        count = max(len(recipe["steps"]) for recipe in translations.values())
        photos[slug] = {stem: image_variants(folder, out, stem)
                        for stem in ["cover", *(f"step-{n}" for n in range(1, count + 1))]}
    for lang, settings in config["languages"].items():
        ui = yaml.safe_load((WEB / "locales" / f"{lang}.yaml").read_text(encoding="utf-8"))
        common = dict(config=config, base=base, lang=lang, locale=settings["locale"], t=ui,
                      built_at=built_at, commit=commit)
        entries = []
        for slug, translations in collection.items():
            source = lang
            if source not in translations:
                source = config["default_language"]
            if source not in translations:
                source = next(iter(translations))
            recipe = translations[source]
            entry = dict(slug=slug, recipe=recipe, source=source,
                         content_locale=config["languages"][source]["locale"], photos=photos[slug],
                         ingredient_list=list_ingredients(recipe["ingredients"]))
            entries.append(entry)
            write(out, f"{lang}/{slug}/index.html", env.get_template("recipe.html").render(
                **common, **entry, page_title=recipe["title"]))
        entries.sort(key=lambda entry: entry["recipe"]["title"].casefold())
        categories = sorted({entry["recipe"]["category"] for entry in entries} - {""})
        tags = sorted({tag for entry in entries for tag in entry["recipe"]["tags"]})
        write(out, f"{lang}/index.html", env.get_template("collection.html").render(
            **common, entries=entries, categories=categories, tags=tags,
            page_title=config["titles"][lang]))
    default = config["default_language"]
    write(out, "index.html", env.get_template("start.html").render(
        config=config, base=base, default=default))
    write(out, "manifest.webmanifest", json.dumps({
        "name": config["titles"][default], "short_name": config["titles"][default],
        "lang": config["languages"][default]["locale"], "id": base,
        "start_url": base, "scope": base, "display": "standalone",
        "background_color": "#fff7ed", "theme_color": "#174957",
        "icons": [{"src": f"icons/book-{size}.png", "sizes": f"{size}x{size}",
                   "type": "image/png"} for size in (192, 512)],
    }, ensure_ascii=False))
    files = sorted(path for path in out.rglob("*") if path.is_file() and path.name != ".nojekyll")
    worker = (WEB / "worker.js").read_text(encoding="utf-8")
    digest = hashlib.sha256(worker.encode())
    urls = []
    for path in files:
        relative = path.relative_to(out).as_posix()
        checksum = hashlib.sha256(path.read_bytes())
        digest.update(relative.encode() + b"\0" + checksum.digest())
        url = relative.removesuffix("index.html") if path.name == "index.html" else relative
        urls.append((url, checksum.hexdigest()))
    write(out, "sw.js", worker.replace("__VERSION__", digest.hexdigest()[:20])
          .replace("__FILES__", json.dumps(urls)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["validate", "build"])
    parser.add_argument("--base-path")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    try:
        config = config_for(ROOT, args.base_path)
        recipes = load_collection(ROOT, config)
        if args.command == "build":
            output = args.output.resolve()
            if output == ROOT or output in ROOT.parents or any(
                output == directory or directory in output.parents
                for directory in (WEB, ROOT / "recipes", ROOT / "generator", ROOT / "tests", ROOT / ".git")
            ):
                raise ValueError("Choose a dedicated build output directory")
            if output.exists() and not (output / ".nojekyll").is_file() and any(output.iterdir()):
                raise ValueError("Build output must be empty or a previous cookbook build")
            output.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=output.parent) as temp:
                staged = Path(temp) / "site"
                staged.mkdir()
                build(ROOT, staged, config, recipes)
                if output.exists():
                    shutil.rmtree(output)
                staged.rename(output)
        print(f"{args.command}: {len(recipes)} recipes")
    except (ValueError, OSError, KeyError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
