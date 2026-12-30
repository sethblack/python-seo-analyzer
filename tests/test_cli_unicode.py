"""Offline tests verifying CLI output does not raise UnicodeEncodeError on ASCII terminals."""
import io, sys, unittest
from unittest.mock import patch
from pyseoanalyzer.__main__ import _safe_print
class TestSafePrintUnicode(unittest.TestCase):
    SAMPLE_HTML = "<html><head><title>Besto SEO — لاہور Café Résumé</title></head><body><h1>Urdu: لاہور | French: naïve café | Symbol: —</h1></body></html>"
    def test_ascii_strict_stdout_does_not_crash(self):
        raw=io.BytesIO(); st=io.TextIOWrapper(raw,encoding="ascii",errors="strict")
        _safe_print(self.SAMPLE_HTML,stream=st); st.flush()
        r=raw.getvalue().decode("ascii"); self.assertIn("Besto SEO",r); self.assertIn("?",r)
    def test_utf8_stream_preserves_unicode_verbatim(self):
        raw=io.BytesIO(); st=io.TextIOWrapper(raw,encoding="utf-8",errors="strict")
        _safe_print(self.SAMPLE_HTML,stream=st); st.flush()
        r=raw.getvalue().decode("utf-8"); self.assertIn("لاہور",r); self.assertIn("Café",r)
if __name__=="__main__": unittest.main()
