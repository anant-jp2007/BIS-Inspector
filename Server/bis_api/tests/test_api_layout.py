"""Check the public API entry points without connecting to external services."""

import importlib
import importlib.util
import sys
import types
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient


class ApiLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        neo4j = types.ModuleType("neo4j")
        neo4j.GraphDatabase = types.SimpleNamespace(driver=lambda *args, **kwargs: object())
        qdrant = types.ModuleType("qdrant_client")
        qdrant.QdrantClient = lambda **kwargs: object()
        models = types.ModuleType("qdrant_client.models")
        for name in ("FieldCondition", "Filter", "Fusion", "FusionQuery", "MatchValue", "Prefetch", "SparseVector"):
            setattr(models, name, type(name, (), {}))
        qdrant.models = models
        module_name = "bis_api.main" if importlib.util.find_spec("bis_api") else "main"
        with patch.dict(sys.modules, {
            "neo4j": neo4j, "qdrant_client": qdrant, "qdrant_client.models": models,
        }):
            cls.entry = importlib.import_module(module_name)
        # Starting the lifespan would download embedding models.
        cls.client = TestClient(cls.entry.app)

    def test_service_info_and_feature_routes(self):
        self.assertEqual(self.client.get("/").json(), {"service": "bis-api", "version": "2.0.0", "docs": "/docs"})
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertEqual(sum(map(len, paths.values())), 46)
        for path, method in (
            ("/search", "post"), ("/recommend", "post"), ("/chat", "post"),
            ("/standards/{is_number}/revision", "get"), ("/standards/{is_number}", "get"),
            ("/auth/me", "get"), ("/projects", "get"), ("/tender/generate", "post"),
        ):
            with self.subTest(path=path, method=method):
                self.assertIn(method, paths[path])
        self.assertLess(list(paths).index("/standards/{is_number}/revision"), list(paths).index("/standards/{is_number}"))

    def test_preserves_request_validation(self):
        self.assertEqual(self.client.post("/search", json={"query": "steel", "limit": 0}).status_code, 422)
        response = self.client.post("/tender/generate", json={})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"detail": "Select at least one Indian Standard before generating the tender."})
