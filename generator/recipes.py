"""Adapt CookCLI's structured JSON to the cookbook's build model."""

import json
import math
import os
import re
import subprocess
import warnings

UNITS = {"g": ("g", 1), "kg": ("g", 1000), "ml": ("ml", 1), "l": ("ml", 1000), "cucchiaio": ("tbsp", 1), "tbsp": ("tbsp", 1)}
CLOCK = {"s": 1, "sec": 1, "second": 1, "seconds": 1, "secondi": 1,
         "m": 60, "min": 60, "minute": 60, "minutes": 60, "minuti": 60,
         "h": 3600, "hour": 3600, "hours": 3600, "ore": 3600}
TEMPERATURES = {"°c", "°f", "ºc", "ºf", "° c", "° f", "celsius", "fahrenheit"}


def number(value):
    if isinstance(value, (int, float)):
        return value
    if value["type"] == "regular":
        return value["value"]
    fraction = value.get("value", value)
    return (fraction.get("whole", 0) +
            fraction.get("num", fraction.get("numerator")) /
            fraction.get("den", fraction.get("denominator")))


def quantity(raw):
    if raw is None:
        return None
    unit = raw.get("unit") or ""
    value = raw["value"]
    match value["type"]:
        case "number":
            amount = number(value["value"])
        case "range":
            bounds = value.get("value", value)
            if isinstance(bounds, list):
                amount = list(map(number, bounds))
            else:
                start = bounds.get("start", bounds.get("min"))
                end = bounds.get("end", bounds.get("max"))
                amount = [number(start), number(end)]
        case "text":
            amount = value["value"]
        case _:
            raise ValueError(f"Unknown CookCLI quantity: {value}")
    for endpoint in amount if isinstance(amount, list) else [amount]:
        if not isinstance(endpoint, str) and not math.isfinite(endpoint):
            raise ValueError("Non-finite quantity")
    return {"value": amount, "unit": unit,
            "fixed": not raw.get("scalable", True) or unit.lower() in TEMPERATURES}


def plain_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(run["value"] for run in value)
    if not isinstance(value, dict):
        raise ValueError(f"Unknown CookCLI text: {value}")
    return plain_text(value.get("text", value.get("runs", value.get("value"))))


def read_recipe(path, locale):
    executable = os.environ.get("COOKCLI", "cook")
    try:
        result = subprocess.run(
            [executable, "recipe", "--format", "json", str(path.resolve())],
            capture_output=True, encoding="utf-8", timeout=30, check=False,
        )
    except FileNotFoundError as error:
        raise ValueError("Install CookCLI or set COOKCLI to its executable path") from error
    if result.returncode:
        raise ValueError(result.stderr.strip() or "CookCLI rejected recipe")
    if result.stderr.strip():
        warnings.warn(f"{path}: {result.stderr.strip()}", stacklevel=2)
    raw = json.loads(result.stdout)
    metadata = raw["metadata"]["map"]
    title = metadata.get("title")
    servings = metadata.get("servings", metadata.get("serves"))
    if not isinstance(title, str) or not title.strip():
        raise ValueError("A non-empty title is required")
    if isinstance(servings, str):
        match = re.fullmatch(r"([0-9]+)(?:\s+[^0-9].*)?", servings.strip())
        if match:
            servings = int(match[1])
    if type(servings) is not int or not 1 <= servings <= 1_000_000:
        raise ValueError("servings must be a positive integer up to 1,000,000")
    if str(metadata.get("locale")).replace("_", "-").lower() != locale.lower():
        raise ValueError(f"locale must match {locale}")

    ingredients = []
    for item in raw["ingredients"]:
        relation = item.get("relation") or {}
        ingredients.append({
            "name": item.get("alias") or item["name"],
            "quantity": quantity(item.get("quantity")),
            "note": item.get("note"),
            "optional": "?" in (item.get("modifiers") or ""),
            "reference": bool(item.get("reference")),
            "mention": (relation.get("relation") or {}).get("type") == "reference",
        })
    equipment = list(dict.fromkeys(item["name"] for item in raw["cookware"]))
    steps = []
    notes = []
    for section in raw["sections"]:
        heading = section.get("name")
        for block in section["content"]:
            if block["type"] in ("text", "note"):
                value = block["value"]
                notes.append(plain_text(value))
                continue
            if block["type"] != "step":
                raise ValueError(f"Unknown CookCLI block: {block['type']}")
            tokens = []
            for item in block["value"]["items"]:
                kind = item["type"]
                if kind == "text":
                    tokens.append({"text": plain_text(item["value"])})
                    continue
                index = item["index"]
                if kind == "ingredient":
                    ingredient = ingredients[index]
                    tokens.append({"ingredient": index, "text": ingredient["name"]})
                elif kind == "cookware":
                    tokens.append({"text": raw["cookware"][index]["name"]})
                elif kind in {"inlineQuantity", "inline_quantity", "inline-quantity"}:
                    tokens.append({"quantity": quantity(raw["inline_quantities"][index])})
                elif kind == "timer":
                    timer = raw["timers"][index]
                    duration = quantity(timer.get("quantity"))
                    seconds = None
                    if duration:
                        multiplier = CLOCK.get(duration["unit"].lower())
                        value = duration["value"]
                        start = value[0] if isinstance(value, list) else value
                        if multiplier and isinstance(start, (int, float)) and start > 0:
                            seconds = max(1, round(start * multiplier))
                    tokens.append({"quantity": duration, "text": timer.get("name") or "",
                                   "seconds": seconds, "timer": True})
                else:
                    raise ValueError(f"Unknown CookCLI step item: {kind}")
            steps.append({"heading": heading, "tokens": tokens})
            heading = None
    if any(not isinstance(metadata.get(key, ""), str)
           for key in ("description", "introduction", "category", "course")):
        raise ValueError("Description and category metadata must be text")
    if not steps or not ingredients:
        raise ValueError("At least one step and one ingredient are required")
    tags = metadata.get("tags", [])
    if isinstance(tags, str):
        tags = [tag.strip() for tag in tags.split(",") if tag.strip()]
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        raise ValueError("tags must be a list of strings")
    return dict(title=title, servings=servings, ingredients=ingredients, steps=steps,
                notes=notes, equipment=equipment, tags=tags,
                description=metadata.get("description", metadata.get("introduction", "")),
                category=metadata.get("category", metadata.get("course", "")),
                prep=metadata.get("prep time", metadata.get("time.prep")),
                cook=metadata.get("cook time", metadata.get("time.cook")))


def signature(recipe):
    """Compare numeric amounts independently of ingredient names and order."""
    amounts = []
    for item in recipe["ingredients"]:
        q = item["quantity"]
        if not q or isinstance(q["value"], str):
            continue
        unit, multiplier = UNITS.get(q["unit"].lower(), (q["unit"], 1))
        value = q["value"]
        start, end = value if isinstance(value, list) else (value, value)
        amounts.append((unit, round(start * multiplier, 8), round(end * multiplier, 8),
                        q["fixed"], item["optional"]))
    return sorted(amounts)


def list_ingredients(ingredients):
    """Combine compatible occurrences while retaining the amounts used in each step."""
    lines = []
    groups = {}
    for item in ingredients:
        q = item["quantity"]
        if item["mention"] and not q:
            continue
        if not q or isinstance(q["value"], str) or item["reference"]:
            lines.append(item.copy())
            continue
        unit, multiplier = UNITS.get(q["unit"].lower(), (q["unit"], 1))
        if unit == "tbsp":
            unit, multiplier = q["unit"], 1
        key = (item["name"].casefold(), item["note"], item["optional"], unit, q["fixed"])
        value = q["value"]
        bounds = [endpoint * multiplier for endpoint in value] if isinstance(value, list) else (
            value * multiplier
        )
        if key not in groups:
            line = item | {"quantity": q | {"value": bounds, "unit": unit}}
            groups[key] = line
            lines.append(line)
            continue
        total = groups[key]["quantity"]
        before = total["value"]
        if isinstance(before, list) or isinstance(bounds, list):
            left = before if isinstance(before, list) else [before, before]
            right = bounds if isinstance(bounds, list) else [bounds, bounds]
            total["value"] = [a + b for a, b in zip(left, right)]
        else:
            total["value"] += bounds
    return lines


def compare(translations):
    available = list(translations)
    if len(available) < 2:
        return []
    first, *others = available
    messages = []
    for lang in others:
        if translations[first]["servings"] != translations[lang]["servings"]:
            messages.append(f"{first} / {lang}: different serving counts")
        if signature(translations[first]) != signature(translations[lang]):
            messages.append(f"{first} / {lang}: different numeric ingredient quantities")
    return messages
