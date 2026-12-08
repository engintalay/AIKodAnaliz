"""GELIS29 — harici/bağımlılık fonksiyon çözümleyici testleri."""

import os
import tempfile
import unittest

from backend.external_resolver import (
    ImportIndex,
    ImportRef,
    parse_imports,
    resolve_external_call,
    _java_stub,
)


class FakeDB:
    """execute_query için basit sahte veritabanı."""

    def __init__(self, rows=None):
        self.rows = rows or []

    def execute_query(self, query, params=None):
        return self.rows


class TestParseImports(unittest.TestCase):
    def test_python_from_import(self):
        index = parse_imports("from requests import get, post as p\n", "python")
        self.assertIn("get", index.symbols)
        self.assertEqual(index.symbols["get"].module, "requests")
        self.assertEqual(index.symbols["get"].symbol, "get")
        self.assertIn("p", index.symbols)
        self.assertEqual(index.symbols["p"].symbol, "post")

    def test_python_direct_import(self):
        index = parse_imports("import os\nimport numpy as np\n", "python")
        self.assertEqual(index.modules["os"], "os")
        self.assertEqual(index.modules["np"], "numpy")

    def test_js_named_import(self):
        index = parse_imports(
            "import { useState, useEffect as ue } from 'react';\n", "javascript"
        )
        self.assertIn("useState", index.symbols)
        self.assertEqual(index.symbols["useState"].module, "react")
        self.assertIn("ue", index.symbols)
        self.assertEqual(index.symbols["ue"].symbol, "useEffect")

    def test_js_default_import(self):
        index = parse_imports("import axios from 'axios';\n", "javascript")
        self.assertIn("axios", index.symbols)
        self.assertEqual(index.symbols["axios"].symbol, "default")

    def test_java_import(self):
        index = parse_imports(
            "import java.util.List;\nimport static java.util.Collections.emptyList;\n",
            "java",
        )
        self.assertIn("List", index.symbols)
        self.assertEqual(index.symbols["List"].module, "java.util.List")
        self.assertIn("emptyList", index.symbols)
        self.assertEqual(index.symbols["emptyList"].kind, "java_static")

    def test_unknown_language_returns_empty(self):
        index = parse_imports("whatever", "ruby")
        self.assertEqual(index.symbols, {})
        self.assertEqual(index.modules, {})

    def test_short_language_codes_are_normalized(self):
        # DB'de dil 'py' olarak saklanır; çözümleyici 'python' bekler.
        index = parse_imports("import os\nfrom requests import get\n", "py")
        self.assertEqual(index.modules.get("os"), "os")
        self.assertIn("get", index.symbols)

        js_index = parse_imports("import axios from 'axios';\n", "js")
        self.assertIn("axios", js_index.symbols)


class TestResolveExternalCall(unittest.TestCase):
    def test_cross_project_match(self):
        rows = [{
            "id": 42,
            "function_name": "get",
            "class_name": None,
            "package_name": "requests",
            "signature": "get(url)",
            "function_type": "function",
            "ai_summary": "HTTP GET isteği yapar.",
            "project_id": 7,
        }]
        db = FakeDB(rows)
        index = ImportIndex(symbols={"get": ImportRef("requests", "get", "from")})
        descriptor = resolve_external_call(
            1, "python", index, None, "get", None, db
        )
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor["external_kind"], "project")
        self.assertEqual(descriptor["external_source"], "project:7")
        self.assertEqual(descriptor["summary_pending"], 0)
        self.assertIn("HTTP GET", descriptor["ai_summary"])

    def test_cross_project_without_summary_is_pending(self):
        rows = [{
            "id": 43,
            "function_name": "get",
            "class_name": None,
            "package_name": "requests",
            "signature": "get(url)",
            "function_type": "function",
            "ai_summary": None,
            "project_id": 7,
        }]
        db = FakeDB(rows)
        index = ImportIndex(symbols={"get": ImportRef("requests", "get", "from")})
        descriptor = resolve_external_call(
            1, "python", index, None, "get", None, db
        )
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor["summary_pending"], 1)
        self.assertIsNone(descriptor["ai_summary"])

    def test_java_stub_when_no_source(self):
        index = ImportIndex(
            symbols={"List": ImportRef("java.util.List", "List", "java")}
        )
        descriptor = resolve_external_call(
            1, "java", index, None, "List", None, FakeDB()
        )
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor["external_kind"], "stub")
        self.assertEqual(descriptor["class_name"], "List")
        self.assertIn("java.util.List", descriptor["signature"])

    def test_unresolved_returns_none(self):
        index = ImportIndex()
        descriptor = resolve_external_call(
            1, "python", index, None, "unknown_fn", None, FakeDB()
        )
        self.assertIsNone(descriptor)

    def test_java_source_resolution(self):
        with tempfile.TemporaryDirectory() as root:
            src_dir = os.path.join(root, "src", "main", "java", "com", "example")
            os.makedirs(src_dir)
            with open(os.path.join(src_dir, "Util.java"), "w", encoding="utf-8") as fh:
                fh.write(
                    "package com.example;\n"
                    "public class Util {\n"
                    "    public static String greet(String name) {\n"
                    "        return \"hi \" + name;\n"
                    "    }\n"
                    "}\n"
                )
            index = ImportIndex(
                symbols={"Util": ImportRef("com.example.Util", "Util", "java")}
            )
            descriptor = resolve_external_call(
                1, "java", index, "Util", "greet", root, FakeDB()
            )
            self.assertIsNotNone(descriptor)
            self.assertEqual(descriptor["external_kind"], "source")
            self.assertEqual(descriptor["class_name"], "Util")
            self.assertIn("greet", descriptor["signature"])

    def test_python_source_resolution(self):
        index = ImportIndex(
            symbols={"dumps": ImportRef("json", "dumps", "from")}
        )
        descriptor = resolve_external_call(
            1, "python", index, None, "dumps", None, FakeDB()
        )
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor["external_kind"], "source")
        self.assertEqual(descriptor["function_name"], "dumps")
        self.assertEqual(descriptor["package_name"], "json")

    def test_python_dotted_receiver_resolution(self):
        # os.path.join(...) → alıcı 'os.path', modül 'os'
        index = ImportIndex(modules={"os": "os"})
        descriptor = resolve_external_call(
            1, "py", index, "os.path", "join", None, FakeDB()
        )
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor["external_kind"], "source")
        self.assertEqual(descriptor["function_name"], "join")
        self.assertEqual(descriptor["package_name"], "os.path")

    def test_python_reexport_following(self):
        # requests.get, requests/__init__.py'den requests.api.get'e re-export edilir.
        index = ImportIndex(modules={"requests": "requests"})
        descriptor = resolve_external_call(
            1, "py", index, "requests", "get", None, FakeDB()
        )
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor["external_kind"], "source")
        self.assertEqual(descriptor["package_name"], "requests.api")
        self.assertIn("get", descriptor["signature"])

    def test_java_stub_helper(self):
        stub = _java_stub(ImportRef("java.util.List", "List", "java"), "add")
        self.assertEqual(stub["external_kind"], "stub")
        self.assertEqual(stub["function_name"], "add")
        self.assertEqual(stub["class_name"], "List")

    def test_js_source_resolution(self):
        with tempfile.TemporaryDirectory() as root:
            pkg_dir = os.path.join(root, "node_modules", "leftpad")
            os.makedirs(pkg_dir)
            with open(os.path.join(pkg_dir, "package.json"), "w", encoding="utf-8") as fh:
                fh.write('{"name": "leftpad", "main": "index.js"}')
            with open(os.path.join(pkg_dir, "index.js"), "w", encoding="utf-8") as fh:
                fh.write("export function pad(str, len) {\n  return str;\n}\n")
            index = ImportIndex(
                symbols={"pad": ImportRef("leftpad", "pad", "js")}
            )
            descriptor = resolve_external_call(
                1, "javascript", index, None, "pad", root, FakeDB()
            )
            self.assertIsNotNone(descriptor)
            self.assertEqual(descriptor["external_kind"], "source")
            self.assertEqual(descriptor["package_name"], "leftpad")
            self.assertIn("pad", descriptor["signature"])


if __name__ == "__main__":
    unittest.main()
