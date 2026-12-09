import subprocess
import sys
import tempfile
from pathlib import Path
import unittest


class TestDriftGuardCI(unittest.TestCase):
    def test_diff_and_frontend_impact(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            before = root / "before.json"
            after = root / "after.json"
            breaking = root / "breaking.json"
            src = root / "src"
            src.mkdir()

            before.write_text('{"id": 1, "email": "dev@example.com"}', encoding="utf-8")
            after.write_text('{"id": 1, "email": "dev@example.com", "active": true}', encoding="utf-8")
            breaking.write_text('{"id": "1"}', encoding="utf-8")
            (src / "UserCard.tsx").write_text("export const UserCard = ({ email }: { email: string }) => <span>{email}</span>;\n", encoding="utf-8")

            ok_res = subprocess.run([sys.executable, "driftguard.py", str(before), str(after)], capture_output=True, text=True)
            self.assertEqual(ok_res.returncode, 0)

            bad_res = subprocess.run(
                [sys.executable, "driftguard.py", str(before), str(breaking), "--frontend", str(src)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(bad_res.returncode, 1)
            self.assertIn("UserCard.tsx:1", bad_res.stdout)


if __name__ == "__main__":
    unittest.main()
