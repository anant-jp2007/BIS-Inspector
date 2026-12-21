"""Regression tests for the modules extracted from the API entrypoint."""

import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

try:
    from bis_api.llm.providers import _chat_endpoint, _detect_provider
    from bis_api.schemas.requests import ChatReq, SearchReq, TenderGenerateReq
    from bis_api.tenders.coverage import _tender_clause
    from bis_api.tenders.extraction import extract_mentioned_is, extract_pdf_text, pymupdf
    from bis_api.tenders.rendering import _fallback_tender, _render_latex
except ModuleNotFoundError as exc:
    if exc.name != "bis_api":
        raise
    from llm.providers import _chat_endpoint, _detect_provider
    from schemas.requests import ChatReq, SearchReq, TenderGenerateReq
    from tenders.coverage import _tender_clause
    from tenders.extraction import extract_mentioned_is, extract_pdf_text, pymupdf
    from tenders.rendering import _fallback_tender, _render_latex


class RequestSchemaTests(unittest.TestCase):
    def test_search_limit_validates_bounds(self):
        self.assertEqual(SearchReq(query="cement").limit, 10)
        for limit in (0, 51):
            with self.subTest(limit=limit), self.assertRaises(ValidationError):
                SearchReq(query="cement", limit=limit)

    def test_nested_chat_messages_and_defaults(self):
        request = ChatReq(messages=[{"role": "user", "content": "cement"}])
        self.assertEqual(request.messages[0].role, "user")
        self.assertEqual(request.selected_standards, [])
        self.assertEqual(request.language, "auto")


class TenderTests(unittest.TestCase):
    def test_reads_a_local_pdf_and_finds_repeated_references(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tender.pdf"
            with pymupdf.open() as document:
                page = document.new_page()
                page.insert_text((72, 72), "Use IS 456:2000. Confirm IS 456:2000 for testing.")
                document.save(path)
            content, pages = extract_pdf_text(path)

        self.assertEqual(pages, 1)
        references = extract_mentioned_is(content)
        self.assertEqual([(item["is_number"], item["occurrences"]) for item in references], [("IS 456:2000", 2)])

    def test_prefers_vague_clause_for_coverage_review(self):
        text = "Inspect every lot. Inspect when necessary. Inspection is adequate."
        self.assertEqual(_tender_clause(text, r"inspect"), "Inspection is adequate.")

    def test_renders_fallback_with_latex_escaping(self):
        request = TenderGenerateReq(title="Steel & bolts", organization="Stores")
        standards = [{"is_number": "IS 456:2000", "title": "Concrete"}]
        latex = _render_latex(request, _fallback_tender(request, standards), standards, "abc")
        self.assertIn(r"Steel \& bolts", latex)
        self.assertIn("IS 456:2000", latex)
        self.assertIn(r"\section{Technical Requirements}", latex)


class ProviderTests(unittest.TestCase):
    def test_recognizes_provider_and_preserves_endpoint_shape(self):
        self.assertEqual(_detect_provider("", "openrouter.ai"), ("openrouter", "https://openrouter.ai/api/v1"))
        self.assertEqual(_chat_endpoint("https://example.com/v1/chat/completions/"),
                         "https://example.com/v1/chat/completions")
