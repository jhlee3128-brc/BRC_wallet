import os
import re
import threading
import time
import unittest

import requests

import app_launcher
import backend.db as db
import backend.rpc as rpc
from tests.helpers import IsolatedVaultTestCase, LiveServerContext

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestSecurityAndLauncher(IsolatedVaultTestCase):
    def test_change_password_rejected_when_vault_locked(self):
        db.lock_vault()
        with LiveServerContext() as srv:
            r = requests.post(
                f"{srv.base_url}/api/auth/change-password",
                json={"current_password": "testpass123", "new_password": "newpass123"},
                timeout=3.0,
            )
            self.assertEqual(r.status_code, 423)

    def test_node_config_rejects_newline_injection_and_bad_hosts(self):
        with LiveServerContext() as srv:
            r = requests.post(
                f"{srv.base_url}/api/node/config",
                json={
                    "local_host": "umbrel.local\nRPC_PASS=evil",
                    "vpn_host": "",
                    "rpc_port": 8332,
                    "electrs_port": 50001,
                    "rpc_user": "umbrel",
                },
                timeout=3.0,
            )
            self.assertEqual(r.status_code, 400)

            r2 = requests.post(
                f"{srv.base_url}/api/node/config",
                json={
                    "local_host": "http://evil.com/path",
                    "vpn_host": "",
                    "rpc_port": 8332,
                    "electrs_port": 50001,
                    "rpc_user": "umbrel",
                },
                timeout=3.0,
            )
            self.assertEqual(r2.status_code, 400)

    def test_app_launcher_localhost_and_early_dead_thread_exit(self):
        self.assertEqual(app_launcher.HOST, "127.0.0.1")

        # Verify backend.main is not imported at module top-level
        with open(os.path.join(ROOT_DIR, "app_launcher.py"), "r", encoding="utf-8") as f:
            launcher_src = f.read()
        self.assertNotIn("\nfrom backend.main import app", launcher_src.split("def main():")[0])

        dead_thread = threading.Thread(target=lambda: None)
        dead_thread.start()
        dead_thread.join()
        t0 = time.time()
        ok = app_launcher._wait_ready(timeout_sec=5.0, server_thread=dead_thread)
        self.assertFalse(ok)
        self.assertLess(time.time() - t0, 1.0)

    def test_zero_external_urls_and_script_hardening(self):
        for rel in ("frontend/index.html", "frontend/styles.css", "frontend/app.js", "frontend/i18n.js", "run.bat", "run.sh"):
            path = os.path.join(ROOT_DIR, rel)
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            urls = re.findall(r"https?://[^\s'\"`>)]+", content)
            allowed = {"http://www.w3.org/2000/svg", "http://127.0.0.1:8000", "https://www.python.org/", "https://brew.sh"}
            unexpected = [u for u in urls if u not in allowed]
            self.assertEqual(unexpected, [], f"Unexpected external URLs in {rel}: {unexpected}")

        # Verify i18n BROADCAST_SUCCESS TXID pattern precedes generic catch-all
        with open(os.path.join(ROOT_DIR, "frontend", "i18n.js"), "r", encoding="utf-8") as f:
            i18n_src = f.read()
        txid_idx = i18n_src.index(r"\[BROADCAST_SUCCESS\]\s*브로드캐스트 성공!")
        catchall_idx = i18n_src.index(r"\[BROADCAST_SUCCESS\].*$")
        self.assertLess(txid_idx, catchall_idx)

        # Verify escHtml escapes single quotes
        with open(os.path.join(ROOT_DIR, "frontend", "app.js"), "r", encoding="utf-8") as f:
            app_src = f.read()
        self.assertIn(".replace(/'/g, \"&#39;\")", app_src)
