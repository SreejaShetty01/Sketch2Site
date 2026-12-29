from __future__ import annotations

import json
import os
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from backend.app import codegen, fallback, main


def completion(text: str, finish_reason: str = "stop"):
    return SimpleNamespace(choices=[SimpleNamespace(
        finish_reason=finish_reason,
        message=SimpleNamespace(content=text),
    )])


class QueueClient:
    def __init__(self, results):
        self.results = list(results)
        self.calls = []
        self.chat = SimpleNamespace(completions=self)

    def create(self, **kwargs):
        self.calls.append(kwargs)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


HTML = '<!doctype html><html lang="en"><head><title>Test</title><link rel="stylesheet" href="styles.css"></head><body><main><h1>Test</h1></main></body></html>'


class CallModelTruncationTests(unittest.TestCase):
    def run_model(self, fake, **kwargs):
        with patch.object(main, "client", return_value=fake), patch.dict(os.environ, {"SKETCH2SITE_TRUNCATION_RETRIES": "1"}):
            return main.call_model([{"role": "user", "content": "test"}], **kwargs)

    def test_normal_response_succeeds_without_retry(self):
        fake = QueueClient([completion("OK")])
        self.assertEqual(self.run_model(fake, max_tokens=100, truncation_max_tokens=200), "OK")
        self.assertEqual([call["max_tokens"] for call in fake.calls], [100])

    def test_truncation_retries_once_with_higher_budget(self):
        fake = QueueClient([completion("partial", "length"), completion("complete")])
        self.assertEqual(self.run_model(fake, max_tokens=1800, truncation_max_tokens=3600), "complete")
        self.assertEqual([call["max_tokens"] for call in fake.calls], [1800, 3600])

    def test_repeated_truncation_fails_at_ceiling_without_returning_partial_text(self):
        fake = QueueClient([completion("partial", "length"), completion("still partial", "length")])
        with self.assertRaises(HTTPException) as raised:
            self.run_model(fake, max_tokens=1800, truncation_max_tokens=2800)
        self.assertEqual(raised.exception.status_code, 502)
        self.assertIn("remained incomplete", raised.exception.detail)
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(fake.calls[-1]["max_tokens"], 2800)

    def test_retry_count_can_be_disabled(self):
        fake = QueueClient([completion("partial", "length")])
        with patch.object(main, "client", return_value=fake), patch.dict(os.environ, {"SKETCH2SITE_TRUNCATION_RETRIES": "0"}):
            with self.assertRaises(HTTPException):
                main.call_model([{"role": "user", "content": "test"}], max_tokens=100, truncation_max_tokens=200)
        self.assertEqual(len(fake.calls), 1)


class StageValidationTests(unittest.TestCase):
    def generate_twice(self, filename: str, expected: set[str], raw: str, repair_max_tokens: int | None = None):
        calls = []

        def model_call(messages, **kwargs):
            calls.append(kwargs)
            return raw

        with self.assertRaises(HTTPException):
            codegen.generate_stage(filename, "system", "prompt", expected, 100, model_call, main.ROOT,
                                   repair_max_tokens=repair_max_tokens)
        self.assertEqual(len(calls), 2)  # Initial output plus one targeted repair, then stop.
        return calls

    def test_valid_html_stage_succeeds(self):
        result = codegen.generate_stage(
            "index.html", "system", "prompt", {"index.html", "script_required"}, 1800,
            lambda *_args, **_kwargs: json.dumps({"index.html": HTML, "script_required": False}), main.ROOT,
            truncation_max_tokens=3600,
        )
        self.assertEqual(result["index.html"], HTML)
        self.assertEqual(result["script_required"], False)

    def test_malformed_and_incomplete_json_never_passes_stage(self):
        calls = self.generate_twice("index.html", {"index.html", "script_required"}, '{"index.html":', repair_max_tokens=140)
        self.assertEqual([call["max_tokens"] for call in calls], [100, 140])
        with self.assertRaises(ValueError):
            codegen.parse_file_json('{"index.html":"unterminated}')

    def test_incomplete_html_is_rejected_after_targeted_repair(self):
        raw = json.dumps({"index.html": HTML.replace("</main>", "<div>").replace("</body>", ""), "script_required": False})
        self.generate_twice("index.html", {"index.html", "script_required"}, raw)

    def test_incomplete_css_is_rejected_after_targeted_repair(self):
        self.generate_twice("styles.css", {"styles.css"}, json.dumps({"styles.css": "body { color: red;"}))

    def test_incomplete_javascript_is_rejected_after_targeted_repair(self):
        self.generate_twice("script.js", {"script.js"}, json.dumps({"script.js": "function init() {"}))


@contextmanager
def temporary_project(existing_files: dict[str, str] | None = None):
    with tempfile.TemporaryDirectory(prefix="sketch2site-test-") as directory:
        temp_root = Path(directory)
        data_dir = temp_root / "projects"
        data_dir.mkdir()
        db_path = temp_root / "projects.sqlite3"
        pid = "ab12cd34-1234-4234-8234-123456789abc"
        folder = data_dir / pid
        folder.mkdir()
        original_db = main.db

        @contextmanager
        def closing_db():
            connection = original_db()
            try:
                with connection as managed:
                    yield managed
            finally:
                connection.close()

        with patch.object(main, "DATA", data_dir), patch.object(main, "DB", db_path), patch.object(main, "db", closing_db):
            now = "2026-01-01T00:00:00+00:00"
            spec = main.DesignSpec(
                title="Test site",
                sections=[main.Section(name="Hero", purpose="A single hero heading", visible_text=["A test site"])],
            )
            with main.db() as connection:
                connection.execute(
                    "INSERT INTO projects(id,name,created_at,updated_at,spec,generation_source) VALUES(?,?,?,?,?,?)",
                    (pid, spec.title, now, now, spec.model_dump_json(), "qwen-visual-analysis"),
                )
            for name, content in (existing_files or {}).items():
                (folder / name).write_text(content, encoding="utf-8")
            yield pid, folder


class ProjectFallbackTests(unittest.TestCase):
    def test_provider_failure_uses_validated_fallback(self):
        with temporary_project() as (pid, folder), patch.object(
            main, "call_model", side_effect=HTTPException(504, "controlled timeout")
        ):
            result = main.build(pid, main.GenerateRequest())
            self.assertTrue(result["automatic_fallback"])
            self.assertEqual(result["generation_source"], fallback.FALLBACK_SOURCE)
            self.assertTrue((folder / "index.html").is_file())
            self.assertTrue((folder / "styles.css").is_file())
            self.assertEqual(main.project(pid)["generation_source"], fallback.FALLBACK_SOURCE)

    def test_failed_qwen_and_fallback_preserve_existing_files(self):
        old_files = {"index.html": HTML, "styles.css": "body { color: #34443a; }"}
        with temporary_project(old_files) as (pid, folder), patch.object(
            main, "call_model", side_effect=HTTPException(504, "controlled timeout")
        ), patch.object(fallback, "generate_fallback", side_effect=ValueError("controlled fallback failure")):
            before = {name: (folder / name).read_text(encoding="utf-8") for name in old_files}
            with self.assertRaises(HTTPException) as raised:
                main.build(pid, main.GenerateRequest(instructions="replace the hero section"))
            self.assertEqual(raised.exception.status_code, 502)
            after = {name: (folder / name).read_text(encoding="utf-8") for name in old_files}
            self.assertEqual(after, before)
            self.assertEqual(main.project(pid)["generation_source"], "qwen-visual-analysis")


if __name__ == "__main__":
    unittest.main()
