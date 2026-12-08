import json
import socket
import threading
import unittest
from unittest.mock import patch

import requests
import backend.node_opt as node_opt
from backend.rpc import BitcoinRPC, BitcoinRPCError, ElectrsClient


def _fake_core(histories_by_addr, header_time=1_600_000_000, calls=None):
    """Builds fake rpc_client.call / call_batch and electrs call_many over address index space."""
    calls = calls if calls is not None else []

    def call(method, params=None, wallet=None, timeout=25.0, **kw):
        calls.append(method)
        if method == "getblockcount":
            return 900_000
        if method == "deriveaddresses":
            desc, rng = params[0], params[1]
            branch = "r" if "/0/*" in desc else "c"
            return [f"{branch}{i}" for i in range(rng[0], rng[1] + 1)]
        if method == "getblockhash":
            return f"hash{params[0]}"
        if method == "getblockheader":
            return {"time": header_time}
        if method == "getbestblockhash":
            return "best"
        if method == "getwalletinfo":
            return {"txcount": 1}
        raise AssertionError(method)

    def call_batch(method, params_list, wallet=None, timeout=25.0):
        return [{"scriptPubKey": p[0].encode().hex()} for p in params_list]

    sh_to_addr = {}

    def to_sh(spk):
        addr = bytes.fromhex(spk).decode()
        sh_to_addr[addr] = addr
        return addr

    def call_many(method, params_list, timeout=15.0):
        return [histories_by_addr.get(p[0], []) for p in params_list]

    return call, call_batch, to_sh, call_many


DESCS = ["wpkh(xpub/0/*)#aaaa", "wpkh(xpub/1/*)#bbbb"]


class FirstUseProbeTests(unittest.TestCase):
    def _patch(self, histories, calls=None, header_time=1_600_000_000):
        call, call_batch, to_sh, call_many = _fake_core(histories, header_time, calls)
        return [
            patch.object(node_opt.rpc_client, "call", side_effect=call),
            patch.object(node_opt.rpc_client, "call_batch", side_effect=call_batch),
            patch.object(node_opt.electrs_client, "script_hex_to_scripthash", side_effect=to_sh),
            patch.object(node_opt.electrs_client, "call_many", side_effect=call_many),
        ]

    def _run(self, histories, fn, *args, calls=None, header_time=1_600_000_000):
        ps = self._patch(histories, calls, header_time)
        for p in ps:
            p.start()
        try:
            return fn(*args)
        finally:
            for p in ps:
                p.stop()

    def test_earliest_height_across_branches(self):
        hist = {
            "r0": [{"height": 700_000}],
            "r3": [{"height": 650_000}],
            "c0": [{"height": 660_000}],
        }
        res = self._run(hist, node_opt.find_first_use_height, DESCS)
        self.assertTrue(res["ok"])
        self.assertEqual(res["height"], 650_000)

    def test_gap_limit_stops_probe(self):
        calls = []
        res = self._run({"r99": [{"height": 1}]}, node_opt.find_first_use_height, DESCS, calls=calls)
        # 50 consecutive unused addresses in the first batch -> stop (r99 is beyond the gap)
        self.assertEqual(calls.count("deriveaddresses"), 2)
        self.assertIsNone(res["height"])

    def test_used_address_extends_probe(self):
        calls = []
        res = self._run({"r30": [{"height": 800_000}]}, node_opt.find_first_use_height, DESCS, calls=calls)
        self.assertEqual(res["height"], 800_000)
        self.assertEqual(calls.count("deriveaddresses"), 3)

    def test_mempool_only_uses_tip(self):
        res = self._run({"r0": [{"height": 0}]}, node_opt.find_first_use_height, DESCS)
        self.assertEqual(res["height"], 900_000)

    def test_no_history_imports_now(self):
        ts, info = self._run({}, node_opt.optimize_import_timestamp, 0, DESCS)
        self.assertEqual(ts, "now")
        self.assertTrue(info["optimized"])

    def test_history_raises_timestamp_with_margin(self):
        ts, info = self._run(
            {"r0": [{"height": 700_000}]}, node_opt.optimize_import_timestamp, 0, DESCS, header_time=1_600_000_000
        )
        self.assertEqual(ts, 1_600_000_000 - node_opt.TIMESTAMP_MARGIN_SEC)
        self.assertEqual(info["first_use_height"], 700_000)

    def test_height_to_scan_timestamp_prefers_mediantime(self):
        def fake_call(method, params=None, **kw):
            if method == "getblockhash":
                return "bh"
            if method == "getblockheader":
                return {"time": 1_600_005_000, "mediantime": 1_600_000_000}
            raise AssertionError(method)

        with patch.object(node_opt.rpc_client, "call", side_effect=fake_call):
            ts = node_opt.height_to_scan_timestamp(700_000)
        self.assertEqual(ts, 1_600_000_000 - node_opt.TIMESTAMP_MARGIN_SEC)

    def test_timestamp_to_height_binary_search(self):
        def fake_call(method, params=None, **kw):
            if method == "getblockcount":
                return 100
            if method == "getblockhash":
                return f"bh_{params[0]}"
            if method == "getblockheader":
                h = int(params[0].split("_")[1])
                return {"mediantime": 1_600_000_000 + h * 600}
            raise AssertionError(method)

        with patch.object(node_opt.rpc_client, "call", side_effect=fake_call):
            self.assertEqual(node_opt.timestamp_to_height(1_600_000_000 + 25 * 600 - 10), 25)
            self.assertEqual(node_opt.timestamp_to_height(0), 0)

    def test_user_timestamp_later_than_first_use_is_kept(self):
        ts, _ = self._run({"r0": [{"height": 700_000}]}, node_opt.optimize_import_timestamp, 1_700_000_000, DESCS)
        self.assertEqual(ts, 1_700_000_000)

    def test_now_is_untouched(self):
        ts, info = node_opt.optimize_import_timestamp("now", DESCS)
        self.assertEqual(ts, "now")
        self.assertFalse(info["optimized"])

    def test_electrs_failure_falls_back(self):
        ps = self._patch({})
        for p in ps:
            p.start()
        try:
            with patch.object(node_opt.electrs_client, "call_many", side_effect=OSError("down")):
                ts, info = node_opt.optimize_import_timestamp(0, DESCS)
        finally:
            for p in ps:
                p.stop()
        self.assertEqual(ts, 0)
        self.assertFalse(info["optimized"])


class ResponseCacheTests(unittest.TestCase):
    def setUp(self):
        node_opt.bump_meta_version()
        self.state = {"best": "b1", "txcount": 1}

        def call(method, params=None, wallet=None, timeout=25.0, **kw):
            if method == "getbestblockhash":
                return self.state["best"]
            if method == "getwalletinfo":
                return {"txcount": self.state["txcount"]}
            raise AssertionError(method)

        self.p = patch.object(node_opt.rpc_client, "call", side_effect=call)
        self.p.start()
        self.builds = 0

    def tearDown(self):
        self.p.stop()

    def _get(self):
        def builder():
            self.builds += 1
            return {"n": self.builds}

        return node_opt.cached_wallet_response("w", "overview", (), builder)

    def test_hit_when_unchanged(self):
        self._get()
        self._get()
        self.assertEqual(self.builds, 1)

    def test_new_block_invalidates(self):
        self._get()
        self.state["best"] = "b2"
        self._get()
        self.assertEqual(self.builds, 2)

    def test_mempool_tx_invalidates(self):
        self._get()
        self.state["txcount"] = 2
        self._get()
        self.assertEqual(self.builds, 2)

    def test_app_write_invalidates(self):
        self._get()
        node_opt.bump_meta_version()
        self._get()
        self.assertEqual(self.builds, 2)


class ElectrsPipelineTests(unittest.TestCase):
    def test_call_many_out_of_order(self):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        def serve():
            conn, _ = srv.accept()
            buf = b""
            while buf.count(b"\n") < 3:
                buf += conn.recv(4096)
            reqs = [json.loads(l) for l in buf.decode().splitlines() if l.strip()]
            for r in reversed(reqs):
                if r["id"] == 1:
                    resp = {"id": 1, "error": {"message": "bad"}}
                else:
                    resp = {"id": r["id"], "result": r["params"][0]}
                conn.sendall((json.dumps(resp) + "\n").encode())
            conn.close()

        t = threading.Thread(target=serve, daemon=True)
        t.start()
        client = ElectrsClient()
        with patch.object(client, "get_connection_params", return_value=("127.0.0.1", port)):
            out = client.call_many("m", [["a"], ["b"], ["c"]], timeout=5.0)
        srv.close()
        self.assertEqual(out, ["a", None, "c"])

    def test_call_many_sequential_fallback(self):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(2)
        port = srv.getsockname()[1]

        def serve():
            # 1st connection: simulates server rejecting pipelined batch (answers only 1 then closes)
            c1, _ = srv.accept()
            c1.recv(4096)
            c1.sendall((json.dumps({"id": 0, "result": "only_one"}) + "\n").encode())
            c1.close()

            # 2nd connection: sequential request/response per line
            c2, _ = srv.accept()
            buf = b""
            for _ in range(3):
                while b"\n" not in buf:
                    chunk = c2.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                line, buf = buf.split(b"\n", 1)
                req = json.loads(line.decode())
                resp = {"id": req["id"], "result": f"seq:{req['params'][0]}"}
                c2.sendall((json.dumps(resp) + "\n").encode())
            c2.close()

        t = threading.Thread(target=serve, daemon=True)
        t.start()
        client = ElectrsClient()
        with patch.object(client, "get_connection_params", return_value=("127.0.0.1", port)):
            out = client.call_many("m", [["a"], ["b"], ["c"]], timeout=5.0)
        srv.close()
        self.assertEqual(out, ["seq:a", "seq:b", "seq:c"])


class RpcStaleSocketRetryTests(unittest.TestCase):
    def test_read_rpc_retries_once_on_stale_connection_error(self):
        client = BitcoinRPC()
        client.host = "100.64.0.1"
        attempts = {"n": 0}

        class FakeResp:
            def json(self):
                return {"result": {"blocks": 900_000}, "error": None}

        def fake_post(*args, **kwargs):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise requests.exceptions.ConnectionError("RemoteDisconnected")
            return FakeResp()

        with patch.object(requests.Session, "post", side_effect=fake_post):
            res = client.call("getblockchaininfo", timeout=5.0)
        self.assertEqual(res["blocks"], 900_000)
        self.assertEqual(attempts["n"], 2)

    def test_write_rpc_does_not_retry_on_connection_error(self):
        client = BitcoinRPC()
        client.host = "100.64.0.1"
        attempts = {"n": 0}

        def fake_post(*args, **kwargs):
            attempts["n"] += 1
            raise requests.exceptions.ConnectionError("reset")

        with patch.object(requests.Session, "post", side_effect=fake_post):
            with self.assertRaises(BitcoinRPCError):
                client.call("sendrawtransaction", ["00"], timeout=5.0)
        self.assertEqual(attempts["n"], 1)


if __name__ == "__main__":
    unittest.main()
