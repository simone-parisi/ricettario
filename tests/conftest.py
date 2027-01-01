import shutil

import pytest

from generator.__main__ import ROOT


@pytest.fixture(scope="session")
def sample_root(tmp_path_factory):
    """Build a predictable collection without including personal recipes."""
    root = tmp_path_factory.mktemp("samples")
    recipes = root / "recipes"
    shutil.copytree(ROOT / "tests/fixtures/recipes", recipes)
    for path in ("LICENSE", "recipes/LICENSE", "config.yaml"):
        shutil.copyfile(ROOT / path, root / path)
    demo = ROOT / "recipes/bruschetta-prova"
    shutil.copytree(demo, recipes / demo.name)
    return root
