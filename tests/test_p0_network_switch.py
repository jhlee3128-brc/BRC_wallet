import threading
import time
from unittest.mock import patch

import requests

import backend.db as db
import backend.rpc as rpc
from tests.helpers import IsolatedVaultTestCase, LiveServerContext


class TestP0NetworkSwitch(IsolatedVaultTestCase):
    def setUp(self):
        super().setUp()
        rpc.update_node_config(
            local_host="192.168.1.50",
            vpn_host="100.64.0.99",
            rpc_port=8332,
            electrs_port=50001,
            rpc_user="umbrel",
            rpc_pass="secret_pass",
        )

    def test_rejects_auto_and_empty_vpn_host(self):
        with LiveServerContext() as srv:
            r_auto = requests.post(f"{srv.base_url}/api/node/network", json={"mode": "auto"}, timeout=3.0)
            self.assertEqual(r_auto.status_code, 400)

            rpc.update_node_config(
                local_host="192.168.1.50",
                vpn_host="",
                rpc_port=8332,
                electrs_port=50001,
                rpc_user="umbrel",
                rpc_pass="secret_pass",
            )
            r_vpn = requests.post(f"{srv.base_url}/api/node/network", json={"mode": "vpn"}, timeout=3.0)
            self.assertEqual(r_vpn.status_code, 400)

            snap = rpc.get_network_snapshot()
            self.assertEqual(snap["mode"], "local")
            self.assertEqual(snap["host"], "192.168.1.50")

    def test_sync_rpc_from_vault_respects_empty_vpn_host(self):
        rpc.NODE_HOST_VPN = "stale.vpn.from.env"
        db.set_app_setting("node_host_vpn", "")
        db.set_app_setting("network_mode", "vpn")
        rpc.sync_rpc_from_vault()
        self.assertEqual(rpc.NODE_HOST_VPN, "")
        snap = rpc.get_network_snapshot()
        self.assertEqual(snap["mode"], "local")
        self.assertEqual(snap["host"], "192.168.1.50")

    def test_concurrent_rapid_local_vpn_switching_no_torn_state(self):
        def fake_rpc_call(method, params=None, wallet=None, timeout=25.0, host_override=None, port_override=None, auth_override=None):
            h = host_override or rpc.rpc_client.host
            if method == "getblockchaininfo":
                time.sleep(0.02)
                return {
                    "chain": "main",
                    "blocks": 850000 if h == "192.168.1.50" else 850001,
                    "headers": 850001,
                    "verificationprogress": 1.0,
                }
            if method == "estimatesmartfee":
                return {"feerate": 0.0001}
            if method == "listwallets":
                return []
            if method == "listwalletdir":
                return {"wallets": []}
            return {}

        def fake_electrs_status(host_override=None, port_override=None):
            h = host_override or rpc.electrs_client.host
            p = port_override or rpc.electrs_client.port
            time.sleep(0.015)
            return {"connected": True, "height": 850000 if h == "192.168.1.50" else 850001, "host": f"{h}:{p}"}

        errors = []
        torn_responses = []

        with (
            patch.object(rpc.rpc_client, "call", side_effect=fake_rpc_call),
            patch.object(rpc.electrs_client, "get_status", side_effect=fake_electrs_status),
            LiveServerContext() as srv,
        ):
            def switcher(worker_id):
                try:
                    for i in range(15):
                        mode = "vpn" if (i + worker_id) % 2 == 0 else "local"
                        r = requests.post(f"{srv.base_url}/api/node/network", json={"mode": mode}, timeout=5.0)
                        if r.status_code != 200:
                            errors.append(f"switch status {r.status_code}: {r.text}")
                            continue
                        body = r.json()
                        expected_host = "100.64.0.99" if mode == "vpn" else "192.168.1.50"
                        if body["mode"] != mode or body["host"] != expected_host:
                            torn_responses.append(("switch", body))
                except Exception as exc:
                    errors.append(f"switcher exc: {exc}")

            def poller():
                try:
                    for _ in range(25):
                        r = requests.get(f"{srv.base_url}/api/node/status", timeout=5.0)
                        if r.status_code != 200:
                            errors.append(f"poll status {r.status_code}")
                            continue
                        d = r.json()
                        net = d["network"]
                        core_host = d["core"]["host"].split(":")[0]
                        electrs_host = d["electrs"]["host"].split(":")[0]
                        expected_host = "100.64.0.99" if net["mode"] == "vpn" else "192.168.1.50"
                        # Core, Electrs, and network.host in a single status response must all match!
                        if not (net["host"] == expected_host == core_host == electrs_host):
                            torn_responses.append(("poll", d))
                        time.sleep(0.005)
                except Exception as exc:
                    errors.append(f"poller exc: {exc}")

            def wallet_lister():
                try:
                    for _ in range(20):
                        r = requests.get(f"{srv.base_url}/api/wallets", timeout=5.0)
                        if r.status_code != 200:
                            errors.append(f"wallets status {r.status_code}")
                        time.sleep(0.004)
                except Exception as exc:
                    errors.append(f"wallets exc: {exc}")

            threads = [
                threading.Thread(target=switcher, args=(0,)),
                threading.Thread(target=switcher, args=(1,)),
                threading.Thread(target=switcher, args=(2,)),
                threading.Thread(target=switcher, args=(3,)),
                threading.Thread(target=poller),
                threading.Thread(target=poller),
                threading.Thread(target=wallet_lister),
                threading.Thread(target=wallet_lister),
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=20.0)

            self.assertEqual(errors, [])
            self.assertEqual(torn_responses, [])

            # Final consistency check: DB mode, rpc_client.host, electrs_client.host MUST agree
            persisted_mode = db.get_app_setting("network_mode", "local")
            expected_final_host = "100.64.0.99" if persisted_mode == "vpn" else "192.168.1.50"
            snap = rpc.get_network_snapshot()
            self.assertEqual(snap["mode"], persisted_mode)
            self.assertEqual(snap["host"], expected_final_host)
            self.assertEqual(rpc.rpc_client.host, expected_final_host)
            self.assertEqual(rpc.electrs_client.host, expected_final_host)

    def test_get_wallets_does_not_delete_metadata_on_partial_rpc_failure(self):
        db.upsert_wallet_meta(
            name="vault_test123",
            script_type="bip84_native_segwit",
            address_type="bech32",
            label_badge="BIP84 Native SegWit",
        )
        db.upsert_utxo_meta(
            wallet="vault_test123",
            outpoint="abcd" * 16 + ":0",
            address="bc1qtest",
            amount_sats=50000,
            source_tag="Non-KYC",
            explicit_tag=True,
            memo="cold stash",
        )

        def partial_fail_rpc(method, params=None, wallet=None, timeout=25.0, **kwargs):
            if method == "listwallets":
                return []
            if method == "listwalletdir":
                raise rpc.BitcoinRPCError("timeout during network switch")
            return {}

        with patch.object(rpc.rpc_client, "call", side_effect=partial_fail_rpc), LiveServerContext() as srv:
            r = requests.get(f"{srv.base_url}/api/wallets", timeout=3.0)
            self.assertEqual(r.status_code, 200)
            wallets = r.json()["wallets"]
            self.assertEqual(len(wallets), 1)
            self.assertEqual(wallets[0]["name"], "vault_test123")

        # Verify DB metadata & UTXO tags remain intact even if node returns empty dir later
        def empty_node_rpc(method, params=None, wallet=None, timeout=25.0, **kwargs):
            if method == "listwallets":
                return []
            if method == "listwalletdir":
                return {"wallets": []}
            return {}

        with patch.object(rpc.rpc_client, "call", side_effect=empty_node_rpc), LiveServerContext() as srv:
            r = requests.get(f"{srv.base_url}/api/wallets", timeout=3.0)
            self.assertEqual(r.status_code, 200)

        self.assertIsNotNone(db.get_wallet_meta("vault_test123"))
        utxos = db.get_utxo_meta_map("vault_test123")
        self.assertEqual(utxos["abcd" * 16 + ":0"]["source_tag"], "Non-KYC")
        self.assertEqual(utxos["abcd" * 16 + ":0"]["memo"], "cold stash")
