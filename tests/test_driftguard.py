import subprocess, sys, tempfile, unittest
from pathlib import Path

class TestDriftGuard(unittest.TestCase):
    def test_diff_and_frontend(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "a.json").write_text('{"id": 1, "email": "x@y.com"}')
            (root / "b.json").write_text('{"id": "1"}')
            src = root / "src"; src.mkdir()
            (src / "App.tsx").write_text("const v = email;\n")
            r = subprocess.run([sys.executable, "driftguard.py", str(root / "a.json"), str(root / "b.json"), "--frontend", str(src)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("App.tsx:1", r.stdout)

if __name__ == "__main__":
    unittest.main()
