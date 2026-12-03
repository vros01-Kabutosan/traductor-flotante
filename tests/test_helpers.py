"""Unit tests for the pure helpers of Traductor Flotante.

The GUI parts of the application need a Windows desktop session, so only the pure
helpers are exercised here. Run with:

    python -m unittest discover -s tests -v
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import traductor  # noqa: E402


class TestRecortarEnPalabra(unittest.TestCase):
    def test_short_text_is_untouched(self):
        text, truncated = traductor._recortar_en_palabra("hola", 50)
        self.assertEqual(text, "hola")
        self.assertFalse(truncated)

    def test_long_text_is_truncated_on_a_word_boundary(self):
        text, truncated = traductor._recortar_en_palabra("palabra " * 40, 20)
        self.assertTrue(truncated)
        self.assertLessEqual(len(text), 20)
        self.assertFalse(text.endswith("palabra "))

    def test_text_without_spaces_is_cut_hard(self):
        text, truncated = traductor._recortar_en_palabra("a" * 100, 10)
        self.assertTrue(truncated)
        self.assertEqual(text, "a" * 10)


class TestMmCode(unittest.TestCase):
    def test_known_code_is_mapped(self):
        self.assertEqual(traductor._mm_code("en"), "en-GB")
        self.assertEqual(traductor._mm_code("es"), "es-ES")

    def test_regional_code_is_preserved(self):
        self.assertEqual(traductor._mm_code("pt-BR"), "pt-BR")

    def test_unknown_code_gets_a_generic_region(self):
        self.assertEqual(traductor._mm_code("xx"), "xx-XX")


class TestLanguageDetection(unittest.TestCase):
    def test_spanish_is_detected_from_accents(self):
        self.assertEqual(traductor._obtener_idioma("¿Cómo estás?"), "es")

    def test_english_is_detected_from_common_words(self):
        self.assertEqual(traductor._obtener_idioma("this is the way"), "en")


class TestConfigRoundTrip(unittest.TestCase):
    def test_config_file_is_written_and_read_back(self):
        original_path = traductor.CONFIG_PATH
        with tempfile.TemporaryDirectory() as tmp:
            traductor.CONFIG_PATH = os.path.join(tmp, "traductor_config.json")
            try:
                traductor._guardar_config("<f9>", "<f8>")
                with open(traductor.CONFIG_PATH, encoding="utf-8") as handle:
                    raw = json.load(handle)
                f9, f8 = traductor._cargar_config()
            finally:
                traductor.CONFIG_PATH = original_path
        self.assertEqual(raw["hotkey_f9"], "<f9>")
        self.assertEqual(raw["hotkey_f8"], "<f8>")
        self.assertEqual((f9, f8), ("<f9>", "<f8>"))


if __name__ == "__main__":
    unittest.main()
