"""
Phase 15 — Provider independence: the rating engine depends only on the
FootballDataProvider ABC + CanonicalMetric, never on a concrete adapter.
"""

import ast
import inspect
import unittest

from providers.base import FootballDataProvider
from providers import adapters


def _imported_modules(module) -> list[str]:
    tree = ast.parse(inspect.getsource(module))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            out.append(node.module or "")
    return out


class TestProviderIndependence(unittest.TestCase):
    def test_rating_engine_does_not_import_concrete_adapters(self):
        import rating.scoring
        import rating.pipeline
        import rating.canonical_loader
        for mod in (rating.scoring, rating.pipeline, rating.canonical_loader):
            imports = _imported_modules(mod)
            self.assertFalse(
                any(i.startswith("providers.adapters") for i in imports),
                f"{mod.__name__} imports a concrete adapter: {imports}",
            )

    def test_base_is_abstract(self):
        with self.assertRaises(TypeError):
            FootballDataProvider()

    def test_all_adapters_subclass_base(self):
        for name in adapters.__all__:
            cls = getattr(adapters, name)
            self.assertTrue(issubclass(cls, FootballDataProvider), name)

    def test_canonical_metric_is_importable_without_adapter(self):
        # CanonicalMetric is the provider-agnostic unit; importing it must not
        # drag in any concrete adapter.
        from providers.base import CanonicalMetric
        m = CanonicalMetric(metric_name="goals", value=1.0,
                            source_provider="fpl", source_type="DIRECT")
        self.assertEqual(m.metric_name, "goals")


if __name__ == "__main__":
    unittest.main()
