import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("jagoan", str(Path(__file__).resolve().parents[1] / "scripts" / "deploy-jagoan.py"))
jagoan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jagoan)

class DeployTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.root = self.home / "public_html"
        self.root.mkdir()
        self.state = self.home / "rhamaa-deploy"
        (self.state / "backups").mkdir(parents=True)
        (self.root / ".htaccess").write_text("preserve")
        (self.root / ".well-known").mkdir()
        (self.root / ".well-known" / "acme").write_text("preserve")
        (self.root / "index.html").write_text("Selamat Datang di Jagoan Hosting")
    def tearDown(self):
        self.tmp.cleanup()
    def test_deploy_upgrade_and_idempotence(self):
        one = {"index.html": b"<html>one</html>", "_astro/a.js": b"one"}
        self.assertTrue(jagoan.deploy(self.root, self.state, "1"*40, "2"*40, one))
        self.assertFalse(jagoan.deploy(self.root, self.state, "1"*40, "2"*40, one))
        two = {"index.html": b"<html>two</html>", "blog/post/index.html": b"<html>post</html>"}
        self.assertTrue(jagoan.deploy(self.root, self.state, "3"*40, "4"*40, two))
        self.assertFalse((self.root / "_astro/a.js").exists())
        self.assertEqual((self.root / "index.html").read_bytes(), two["index.html"])
        self.assertEqual((self.root / ".htaccess").read_text(), "preserve")
        self.assertEqual((self.root / ".well-known" / "acme").read_text(), "preserve")
        self.assertTrue(list((self.state / "backups").glob("*/_astro/a.js")))
    def test_reject_unmanaged_collision(self):
        (self.root / "logo.svg").write_text("unmanaged")
        with self.assertRaises(ValueError):
            jagoan.deploy(self.root, self.state, "3"*40, "4"*40, {"index.html": b"<html/>", "logo.svg": b"other"})
        self.assertEqual((self.root / "logo.svg").read_text(), "unmanaged")
    def test_reject_unsafe_paths(self):
        for path in (".htaccess", ".well-known/acme.txt", "../index.html", "/index.html", "mail/index.html", "cgi-bin/file.js", "test.php"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                jagoan.safe_name(path)

if __name__ == "__main__":
    unittest.main()
