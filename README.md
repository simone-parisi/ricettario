# Il ricettario di Simone / Simone’s Cookbook

Simone’s bilingual cookbook is a static website built from independent
Cooklang recipes. It includes a searchable collection, favourites, recipe
scaling, cooking checklists and timers, a printable layout, and complete
offline browsing. The bilingual tomato bruschetta is the public demo recipe.

## Install and preview

Install Python 3.12 or later, [uv](https://docs.astral.sh/uv/), and
[CookCLI 0.42.0](https://github.com/cooklang/cookcli/releases/tag/v0.42.0).
Put the CookCLI `cook` executable on your PATH, or set `COOKCLI` to its
full path. On Windows the binary is called `cook.exe`.

```sh
uv sync
uv run python -m generator validate
uv run python -m generator build --base-path /
uv run python -m http.server 8000 --bind 127.0.0.1 --directory dist
```

Open <http://127.0.0.1:8000/>. Rebuild after editing files and close older
preview tabs to let any waiting service worker activate. The build directory
is managed by the generator. Supply a separate empty directory with
`--output` when you need more than one build.

Python uses Jinja2 for static HTML, PyYAML for configuration, and Pillow for
resizing. Browsers use bundled CSS, vanilla JavaScript, and their own system
fonts. CookCLI is a build dependency.

## Architecture and Cooklang integration

The generator calls `cook recipe --format json FILE` and adapts the result
into template data. Ingredients are indexed by occurrence so each quantity
in a step can be scaled from its base value. CookCLI's documented JSON uses
`metadata.map`, `ingredients`, `cookware`, `timers`, and `sections`.
Quantity values carry a type and the quantity records carry a `scalable`
flag. The Python bindings considered for this project use canonical parser
mode and cannot enable the fixed-quantity extension. CookCLI provides the
needed mode through a single executable. See the [CookCLI recipe command](https://cooklang.org/cli/commands/recipe/)
and the [published JSON example](https://cooklang.org/blog/29-building-recipe-api-with-cooklang/).

- `recipes/` contains content grouped by stable URL slug.
- `generator/` validates translations, renders pages, processes photographs,
  and creates a cache manifest from the generated files.
- `website/` contains templates, UI translations, styles, scripts, and icons.
- `tests/` exercises the adapter, build, and the generated website.
- `dist/` is the generated deployable directory.

## Write or translate a recipe

Create a folder such as `recipes/lemon-dressing/`. Copy these templates into
`it.cook` and `en.cook`. Write the translations manually. A missing file
triggers a build warning and shows the available version with a language
notice at the requested URL.

**it.cook**

```cooklang
---
title: Condimento al limone
locale: it_IT
servings: 4
description: Un condimento fresco per le verdure.
category: Condimenti
tags: [limone, veloce]
prep time: 5min
cook time: 0min
---

Mescola il @succo di limone{30%ml}, l’@olio extravergine d’oliva{60%ml}
e il @sale{a piacere} in una #ciotola{}.

Sbatti fino a ottenere un’emulsione. Fai riposare per ~{2%min}.

> Assaggia il condimento sulle verdure e regola il sale.
```

**en.cook**

```cooklang
---
title: Lemon dressing
locale: en_GB
servings: 4
description: A fresh dressing for vegetables.
category: Dressings
tags: [lemon, quick]
prep time: 5min
cook time: 0min
---

Stir the @lemon juice{30%ml}, @extra virgin olive oil{60%ml}
and @salt{to taste} together in a #bowl{}.

Whisk until emulsified. Leave to stand for ~{2%min}.

> Taste the dressing on the vegetables and adjust the seasoning.
```

Validation compares servings and numeric ingredient amounts across locales.
It normalises g/kg and ml/L and ignores names and order. Check translated
names, text amounts and the association between each ingredient and its
quantity manually. Only the Cooklang files are required.

Use `@eggs{3}` for a count, `@garlic cloves{1-2}` for a range,
`@oil{1/2%tbsp}` for a fraction, `@salt` for an unquantified ingredient,
and `@water{=2%L}` for a fixed amount using CookCLI's fixed quantity
syntax. Apps with canonical-only parsers may display the fixed marker as
text. Separate steps with a blank line and write temperatures in the prose.
Use metric units for quantities and `s`, `min`, or `h` for timers. See
the [Cooklang specification](https://cooklang.org/docs/spec/) and
[metadata conventions](https://cooklang.org/docs/conventions/).

## Add photographs

Place your own `cover.jpg` and optional `step-1.jpg`, `step-2.jpg`, etc.
beside the recipe files. Step numbers count cooking steps starting at one.
Keep the step order aligned across the translations to share step photos.
JPEG, PNG, WebP and TIFF inputs are supported. The build respects EXIF
orientation and produces metadata-free WebP variants up to 480, 960 and 1440
pixels wide, with no upscaling. The source files stay intact.

## Customise a fork

During preview, `noindex: true` in `config.yaml` asks search engines
to exclude every HTML page from their results. The site remains public.
Set `noindex: false` and rebuild when ready for indexing.

Edit `config.yaml` to set the author, titles, languages, default language,
theme, base path and licence labels. UI strings live in
`website/locales/<language>.yaml`. For a new locale, copy a locale file and
translate all its values. Set the recipe metadata locale to the corresponding
language and region, for example `en_GB` for the configured `en-GB`.
Metric is the supported measurement system.

Keep the demo in `recipes/bruschetta-prova/` for the timer and photo tests.
The browser suite combines it with test cases from
`tests/fixtures/recipes/` in a temporary directory. These test cases are
excluded from the published site and its offline cache.

## Run tests

```sh
uv run playwright install chromium firefox webkit
uv run pytest --browser chromium --browser firefox --browser webkit
```

Run `uv run playwright install --with-deps chromium firefox webkit` on
Linux CI to install browser system dependencies as well. Use one
`--browser` flag if you only have one engine available. Chromium, Firefox
and WebKit runs exercise browser engines and viewport sizes, with device
coverage requiring separate physical testing.

## Publish on GitHub Pages

Create or fork a public repository and enable **Settings → Pages → Build and
deployment → Source → GitHub Actions**. Push the project to `main` when
you are ready to publish. The workflow derives the path from the repository
name, validates, builds, runs the test suite, then deploys the Pages artifact.
For a root Pages site with a `.github.io` repository name the workflow uses
`/`. For a different deployment path, change the build's `--base-path`.
Pull requests validate and test. Failed build and test jobs leave the existing
deployment in place.

## Offline use and scaling limits

The footer shows the build time in Europe/Rome (CET or CEST). Hover over
the timestamp for the short Git commit when available. Rebuilding can
change the offline cache even when the recipes have not changed.

The speaker button remembers the timer sound preference for this site path.
Muting stops current and scheduled sounds and keeps visual alerts enabled.

Wait for the footer to say that the cookbook is available offline before
disconnecting. The service worker downloads all pages, embedded search data
and assets and verifies their checksums. A successful update waits for old
tabs to close before activating. A failed download leaves the existing
version in use. HTTPS or localhost is required for service workers.
Browsers can block or evict offline storage, and site data can be cleared.
With JavaScript disabled, the recipes, original quantities and navigation
remain readable.

At the site root, a saved language takes priority. Otherwise the primary
browser language selects Italian for it and its regional variants, and
English for all other locales. Direct links keep their own language.
The sun and moon button overrides the system theme. Both preferences
are stored locally per site path.

Direct serving entry accepts up to two decimal places. The stepper moves
to the next whole serving in either direction. Reference scaling keeps
full precision for calculations. The current yield is carried
in the language switch link. Reference scaling accepts one positive numeric,
scalable amount in a compatible unit for an unambiguous ingredient. Ranges,
fixed and textual amounts, and repeated occurrences are excluded from
reference selection. Timers use absolute deadlines and remain accurate
across background tabs while the page is open. Screen wake lock depends
on browser support and device settings.

## Licences

The generator and website code are [MIT](LICENSE), copyright 2026 Simone Parisi.
Recipes, translations and images are [CC BY 4.0](recipes/LICENSE)
where copyright applies and the author holds the relevant rights.
Some images were generated using AI. The timer sound
(`website/audio/timer.wav`) was generated entirely with ChatGPT.
Dependencies retain their own licences. The site uses system fonts and distributes
no font files.
