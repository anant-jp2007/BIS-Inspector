"""Filter contract tests using constructor doubles, without a live Qdrant service."""

import importlib.util
import itertools
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


def record_model(**fields):
    return fields


def load_module():
    package = types.ModuleType("qdrant_client")
    models = types.ModuleType("qdrant_client.models")
    for name in ("FieldCondition", "Filter", "MatchValue"):
        setattr(models, name, record_model)
    spec = importlib.util.spec_from_file_location(
        "search_filters_test_target", Path(__file__).resolve().parents[1] / "retrieval" / "filters.py"
    )
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"qdrant_client": package, "qdrant_client.models": models}):
        spec.loader.exec_module(module)
    return module


class SearchFilterTests(unittest.TestCase):
    def test_filter_combinations(self):
        build = load_module()._qdrant_filter
        samples = {"standard_id": "IS 456:2000", "dept": "CED", "kind": "clause"}
        for enabled in itertools.product((False, True), repeat=3):
            options = {key: val for (key, val), use in zip(samples.items(), enabled) if use}
            expected = {"must": [{"key": k, "match": {"value": v}} for k, v in options.items()]} if options else None
            with self.subTest(options=options):
                self.assertEqual(build(**options), expected)

    def test_empty_input_does_not_add_conditions(self):
        self.assertIsNone(load_module()._qdrant_filter(standard_id="", dept="", kind=""))
