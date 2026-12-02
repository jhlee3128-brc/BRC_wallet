import os
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import requests
import uvicorn

import backend.db as db
import backend.rpc as rpc
from backend.main import app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class IsolatedVaultTestCase(unittest.TestCase):
    """Isolates SQLite vault DB to a temp dir and prevents writing real .env."""

    def setUp(self):
        super().setUp()
        self._tmpdir = tempfile.TemporaryDirectory()
        self._orig_db_path = db.DB_PATH
        self._orig_mem_conn = db._MEM_CONN
        self._orig_vault_key = db._VAULT_KEY
        self._orig_vault_salt = db._VAULT_SALT
        self._orig_tx_depth = db._DB_TX_DEPTH
        self._orig_tx_before = db._DB_TX_BEFORE

        self._orig_net_state = (
            rpc.NODE_HOST,
            rpc.NODE_HOST_LOCAL,
            rpc.NODE_HOST_VPN,
            rpc.RPC_PORT,
            rpc.ELECTRS_PORT,
            rpc.RPC_USER,
            rpc.RPC_PASS,
            rpc.rpc_client.host,
            rpc.rpc_client.port,
            rpc.rpc_client.user,
            rpc.rpc_client.password,
            rpc.electrs_client.host,
            rpc.electrs_client.port,
        )

        db._MEM_CONN = None
        db._VAULT_KEY = None
        db._VAULT_SALT = None
        db._DB_TX_DEPTH = 0
        db._DB_TX_BEFORE = 0
        db.DB_PATH = os.path.join(self._tmpdir.name, "test_wallet_meta.db")

        self._env_patcher = patch("backend.rpc._write_sanitized_env", return_value=None)
        self._env_patcher.start()

        db.unlock_or_setup_vault("testpass123")

    def tearDown(self):
        try:
            db.lock_vault()
        finally:
            self._env_patcher.stop()
            db.DB_PATH = self._orig_db_path
            db._MEM_CONN = self._orig_mem_conn
            db._VAULT_KEY = self._orig_vault_key
            db._VAULT_SALT = self._orig_vault_salt
            db._DB_TX_DEPTH = self._orig_tx_depth
            db._DB_TX_BEFORE = self._orig_tx_before
            (
                rpc.NODE_HOST,
                rpc.NODE_HOST_LOCAL,
                rpc.NODE_HOST_VPN,
                rpc.RPC_PORT,
                rpc.ELECTRS_PORT,
                rpc.RPC_USER,
                rpc.RPC_PASS,
                rpc.rpc_client.host,
                rpc.rpc_client.port,
                rpc.rpc_client.user,
                rpc.rpc_client.password,
                rpc.electrs_client.host,
                rpc.electrs_client.port,
            ) = self._orig_net_state
            self._tmpdir.cleanup()
        super().tearDown()


class LiveServerContext:
    """Runs the FastAPI app on 127.0.0.1:<free_port> for real HTTP tests."""

    def __enter__(self):
        self.port = _find_free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        config = uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="critical", log_config=None)
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()

        deadline = time.time() + 8.0
        while time.time() < deadline:
            try:
                r = requests.get(f"{self.base_url}/api/auth/status", timeout=0.5)
                if r.status_code == 200:
                    return self
            except Exception:
                time.sleep(0.05)
        raise RuntimeError("Test uvicorn server did not start in time")

    def __exit__(self, exc_type, exc, tb):
        self.server.should_exit = True
        self.thread.join(timeout=5.0)
