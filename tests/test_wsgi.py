"""Exercise Render's WSGI entry point over HTTP using SQLite locally."""
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import urllib.request
import unittest
import test_api

ROOT = pathlib.Path(__file__).resolve().parents[1]

class WsgiTests(test_api.ApiTests):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        env = {**os.environ, "WATERLINK_DB": str(pathlib.Path(cls.temp.name) / "wsgi.sqlite3"),
               "WATERLINK_DEMO_PASSWORD": "test-only-strong-password"}
        for key in ("DATABASE_URL", "WATERLINK_ENV", "SESSION_SECRET", "ADMIN_PASSWORD"):
            env.pop(key, None)
        cls.proc = subprocess.Popen(
            [sys.executable, "-c", "from wsgiref.simple_server import make_server; from src.wsgi import application; make_server('127.0.0.1',8765,application).serve_forever()"],
            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                urllib.request.urlopen(test_api.URL+"/api/health", timeout=1).close()
                break
            except Exception:
                time.sleep(.1)
        else:
            cls.proc.terminate()
            cls.proc.wait()
            cls.temp.cleanup()
            raise RuntimeError("WSGI server did not start")

    def test_11_oversize(self):
        self.assertEqual(self.req("/api/login", "POST", {"password": "x"*9000})[0], 413)

class ConfigurationTests(unittest.TestCase):
    def test_render_requires_database(self):
        env = {**os.environ, "WATERLINK_ENV": "render"}
        env.pop("DATABASE_URL", None)
        proc = subprocess.run([sys.executable, "-c", "import src.app"], cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("DATABASE_URL is required", proc.stderr)

    def test_render_requires_secrets(self):
        env = {**os.environ, "WATERLINK_ENV": "render", "DATABASE_URL": "postgresql://invalid"}
        for key in ("ADMIN_PASSWORD", "SESSION_SECRET"):
            env.pop(key, None)
        proc = subprocess.run([sys.executable, "-c", "import src.app"], cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("Set ADMIN_PASSWORD", proc.stderr)

if __name__ == "__main__":
    unittest.main()
