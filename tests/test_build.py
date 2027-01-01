import hashlib
import json
import re
import shutil
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import pytest
from PIL import Image

from generator.__main__ import ROOT, build, config_for, image_variants, load_collection
from generator.recipes import compare, quantity, read_recipe


@pytest.fixture(scope="session")
def examples():
    return load_collection(ROOT, config_for(ROOT))


def test_cookcli_quantities_and_notes(sample_root):
    examples = load_collection(sample_root, config_for(sample_root))
    toast = examples["crostini"]["en"]
    by_name = {i["name"]: i["quantity"] for i in toast["ingredients"]}
    assert by_name["water"] == {"value": 2, "unit": "L", "fixed": True}
    assert by_name["instant coffee"]["value"] == pytest.approx(0.5)
    assert "baking tray" in toast["equipment"]
    assert any("small batch" in note for note in toast["notes"])
    assert any(token.get("seconds") == 480 for step in toast["steps"] for token in step["tokens"])
    garlic = examples["bruschetta-aglio"]["en"]
    assert next(i for i in garlic["ingredients"] if i["name"] == "garlic cloves")["quantity"]["value"] == [1, 2]


def test_missing_and_invalid_translation(tmp_path):
    folder = tmp_path / "recipes" / "test-recipe"
    folder.mkdir(parents=True)
    source = folder / "it.cook"
    shutil.copyfile(ROOT / "tests/fixtures/recipes/crostini/it.cook", source)
    config = config_for(ROOT)
    config["noindex"] = False
    with pytest.warns(UserWarning, match="missing en translation"):
        collection = load_collection(tmp_path, config)
    output = tmp_path / "site"
    output.mkdir()
    shutil.copyfile(ROOT / "LICENSE", tmp_path / "LICENSE")
    shutil.copyfile(ROOT / "recipes/LICENSE", tmp_path / "recipes/LICENSE")
    build(tmp_path, output, config, collection)
    for page in output.rglob("*.html"):
        assert 'name="robots"' not in page.read_text()
    english = (output / "en/test-recipe/index.html").read_text()
    assert "Translation pending" in english and 'lang="it-IT"' in english
    source.write_text(source.read_text().replace("servings: 8", "servings: 0"))
    with pytest.raises(ValueError, match="positive integer"):
        read_recipe(source, "it-IT")


def test_compare_normalises_units_and_ignores_names_and_order():
    def recipe(name, amount, unit, servings):
        return {"servings": servings, "ingredients": [
            {"name": name, "quantity": {"value": amount, "unit": unit, "fixed": False},
             "mention": False, "optional": False},
        ]}
    translations = {"it": recipe("farina", 500, "g", 2),
                    "en": recipe("flour", 0.5, "kg", 2)}
    oil = recipe("olio", 30, "ml", 2)["ingredients"][0]
    translations["it"]["ingredients"].append(oil)
    translations["en"]["ingredients"].insert(0, oil | {"name": "oil"})
    assert compare(translations) == []
    translations["en"]["servings"] = 4
    translations["en"]["ingredients"][1]["quantity"]["value"] = 0.75
    assert compare(translations) == [
        "it / en: different serving counts", "it / en: different numeric ingredient quantities",
    ]


def test_quantity_adapter():
    regular = lambda value: {"type": "regular", "value": value}
    raw = {"scalable": False, "unit": "g",
           "value": {"type": "range", "value": {"start": regular(3), "end": regular(5)}}}
    assert quantity(raw) == {"value": [3, 5], "unit": "g", "fixed": True}
    assert quantity(None) is None


def test_image_variants(tmp_path):
    source = tmp_path / "cover.jpg"
    Image.new("RGB", (1100, 550), "olive").save(source)
    original = source.read_bytes()
    out = tmp_path / "out"
    out.mkdir()
    variants = image_variants(tmp_path, out, "cover")
    assert [item["width"] for item in variants] == [480, 960, 1100]
    for item in variants:
        with Image.open(out / item["path"]) as photo:
            assert photo.size == (item["width"], item["width"] // 2)
            assert photo.format == "WEBP"
    assert source.read_bytes() == original


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        self.urls.extend(values[key] for key in ("href", "src") if key in values)
        self.urls.extend(part.strip().split()[0] for part in values.get("srcset", "").split(",")
                         if part.strip())
        if "id" in values:
            self.ids.add(values["id"])


def test_build_links_and_integrity(tmp_path, examples):
    base = "/test-project/"
    config = config_for(ROOT, base)
    config["noindex"] = True
    build(ROOT, tmp_path, config, examples)
    html = list(tmp_path.rglob("*.html"))
    assert len(html) == 1 + 2 * (1 + len(examples))
    timestamps = set()
    for page in html:
        assert '<meta name="robots" content="noindex">' in page.read_text()
        if page != tmp_path / "index.html":
            stamp = re.search(r'<time datetime="([^"]+)"[^>]*>([^<]+)</time>', page.read_text())
            assert stamp
            timestamps.add(stamp.groups())
    assert len(timestamps) == 1
    from datetime import datetime
    from zoneinfo import ZoneInfo
    iso, shown = timestamps.pop()
    local = datetime.fromisoformat(iso).astimezone(ZoneInfo("Europe/Rome"))
    assert shown == local.strftime("%Y/%m/%d %H:%M %Z")
    for page in html:
        links = Links()
        links.feed(page.read_text())
        for href in links.urls:
            target = urlsplit(urljoin(base + page.relative_to(tmp_path).as_posix(), href))
            assert target.path.startswith(base)
            path = tmp_path / target.path.removeprefix(base)
            if path.is_dir():
                path /= "index.html"
            assert path.is_file(), (page, href)
            if target.fragment:
                assert target.fragment in links.ids
    manifest = json.loads((tmp_path / "manifest.webmanifest").read_text())
    assert manifest["scope"] == base
    worker = (tmp_path / "sw.js").read_text()
    assets = dict(json.loads(re.search(r"const files = (.*);", worker)[1]))
    for key, digest in assets.items():
        path = tmp_path / key
        if path.is_dir():
            path /= "index.html"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    for lang in ("it", "en"):
        pages = {url for url in assets if url.startswith(f"{lang}/") and url.endswith("/")}
        assert pages == {f"{lang}/"} | {f"{lang}/{slug}/" for slug in examples}


def test_repeated_numeric_ingredients_preserve_range():
    from generator.recipes import list_ingredients

    flour = dict(name="flour", note=None, optional=False, reference=False, mention=False)
    first = flour | {"quantity": {"value": [200, 300], "unit": "g", "fixed": False}}
    second = flour | {"quantity": {"value": 0.4, "unit": "kg", "fixed": False}}
    optional = first | {"optional": True}
    grouped = list_ingredients([first, second, optional])
    assert [item["quantity"]["value"] for item in grouped] == [[600, 700], [200, 300]]
    assert first["quantity"]["value"] == [200, 300]
