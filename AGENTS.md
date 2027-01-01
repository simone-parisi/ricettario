# Ricettario

- Source recipes are independent UTF-8 Cooklang files in `recipes/<slug>/`.
  Preserve standard locale and servings metadata. Translate content by hand.
- `generator/recipes.py` adapts CookCLI 0.42.0 JSON. Use the external parser
  and verify compatibility through real CLI tests for parser upgrades.
- `generator/__main__.py` validates content and builds Jinja templates,
  WebP photographs, and the service worker asset manifest. Keep personal
  and deployment settings in `config.yaml`.
- Frontend code in `website/` uses semantic HTML, CSS and native JavaScript.
  Update both locale files for UI changes. Maintain keyboard, mobile, print,
  dark mode and no-JavaScript readability.
- Use `uv sync`, `uv run python -m generator validate`, and
  `uv run python -m generator build --base-path /`. For local preview run
  `uv run python -m http.server 8000 --bind 127.0.0.1 --directory dist`.
- Install Playwright browsers with `uv run playwright install chromium firefox webkit`.
  Run `uv run pytest --browser chromium --browser firefox --browser webkit`.
- Verify project subpaths and offline navigation against actual generated
  pages. Maintain atomic cache installation and scope-specific cleanup.
  Keep runtime assets local and build outputs out of version control.
- Preserve original photo files and the distinct software and content
  licences. Commit, push or publish only with explicit permission.
