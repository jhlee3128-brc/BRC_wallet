import base64
import json
import socket
import threading
from unittest.mock import patch

import requests

import backend.db as db
import backend.main as main_mod
import backend.rpc as rpc
from tests.helpers import IsolatedVaultTestCase, LiveServerContext

# Valid BIP32 mainnet xpub (standard test vector from BIP32)
TEST_XPUB = "xpub661MyMwAqRbcFtXgS5sYJABqqG9YLmC4Q1Rdap9gSE8NqtwybGhePY2gZ29ESFjqJoCu1Rupje8YtGqsefD265TMg7usUDFdp6W1EGMcet8"
VALID_PSBT_B64 = base64.b64encode(b"psbt\xff\x00").decode("ascii")


class TestProtocolAndPsbt(IsolatedVaultTestCase):
    def test_slip132_conversion_and_base58_overflow(self):
        # Convert xpub -> zpub -> back to xpub
        raw = rpc.base58_decode(TEST_XPUB)
        zpub_payload = bytes.fromhex("04b24746") + raw[4:]
        zpub = rpc.base58_encode_check(zpub_payload)
        self.assertTrue(zpub.startswith("zpub"))

        converted, prefix = rpc.convert_to_xpub(zpub)
        self.assertEqual(prefix, "zpub")
        self.assertEqual(converted, TEST_XPUB)

        # Oversized base58 input raises ValueError instead of OverflowError
        with self.assertRaises(ValueError):
            rpc.base58_decode("1" + "z" * 200)

    def test_format_origin_and_key_and_bip48_inference(self):
        with self.assertRaises(ValueError):
            rpc.format_origin_and_key(TEST_XPUB, fingerprint="", derivation_path="84h/0h/0h")

        self.assertEqual(
            rpc.format_origin_and_key(TEST_XPUB, fingerprint="73c5da0a", derivation_path="m/84'/0'/0'"),
            f"[73c5da0a/84h/0h/0h]{TEST_XPUB}",
        )
        # Account #1 native P2WSH (48h/0h/1h/2h) must NOT misclassify as P2SH-P2WSH
        self.assertEqual(
            rpc.infer_script_type_from_key("xpub", "48h/0h/1h/2h", 3),
            "bip48_p2wsh_multisig",
        )
        self.assertEqual(
            rpc.infer_script_type_from_key("xpub", "48h/0h/0h/1h", 3),
            "bip48_p2sh_p2wsh_multisig",
        )
        self.assertEqual(
            rpc.infer_script_type_from_key("xpub", "45h", 3),
            "legacy_p2sh_multisig",
        )

    def test_overview_uses_getbalances_not_getwalletinfo_balance(self):
        db.upsert_wallet_meta("vault_bal", "bip84_native_segwit", "bech32", "BIP84 Native SegWit")
        called_methods = []

        def fake_rpc(method, params=None, wallet=None, timeout=25.0, **kwargs):
            called_methods.append(method)
            if method == "listwallets":
                return ["vault_bal"]
            if method == "listwalletdir":
                return {"wallets": [{"name": "vault_bal"}]}
            if method == "getwalletinfo":
                # Deliberately provide a misleading balance field; code must ignore it and use getbalances
                return {"private_keys_enabled": False, "balance": 999.0}
            if method == "getbalances":
                return {"watchonly": {"trusted": 0.12345678, "untrusted_pending": 0.0, "immature": 0.0}}
            if method == "listunspent":
                return []
            if method == "listlockunspent":
                return []
            if method == "listtransactions":
                return []
            return {}

        with patch.object(rpc.rpc_client, "call", side_effect=fake_rpc), LiveServerContext() as srv:
            r = requests.get(f"{srv.base_url}/api/wallets/vault_bal/overview", timeout=5.0)
            self.assertEqual(r.status_code, 200)
            self.assertIn("getbalances", called_methods)
            self.assertEqual(r.json()["balances"]["trusted_sats"], 12345678)

    def test_importdescriptors_omits_watchonly_and_checks_success_flag(self):
        captured = {}

        def fake_rpc(method, params=None, wallet=None, timeout=25.0, **kwargs):
            if method == "getdescriptorinfo":
                d = params[0]
                return {"descriptor": f"{d}#deadbeef", "isrange": True}
            if method == "createwallet":
                return {"name": wallet}
            if method == "importdescriptors":
                captured["payload"] = params[0]
                return [{"success": False, "error": {"message": "bad descriptor"}}]
            return {}

        with patch.object(rpc.rpc_client, "call", side_effect=fake_rpc), LiveServerContext() as srv:
            r = requests.post(
                f"{srv.base_url}/api/wallets/create",
                json={
                    "name": "TestVault",
                    "mode": "easy",
                    "script_type": "bip84_native_segwit",
                    "signers": [{"key": TEST_XPUB, "fingerprint": "73c5da0a", "derivation_path": "84h/0h/0h"}],
                    "scan_mode": "zero",
                },
                timeout=5.0,
            )
            self.assertEqual(r.status_code, 400)
            self.assertIn("bad descriptor", r.json()["detail"])
            for item in captured["payload"]:
                self.assertNotIn("watchonly", item)
                self.assertEqual(item["timestamp"], 0)

    def test_walletcreatefundedpsbt_args_and_coin_control_add_inputs_false(self):
        db.upsert_wallet_meta("vault_psbt", "bip84_native_segwit", "bech32", "BIP84 Native SegWit")
        captured = {}

        def fake_rpc(method, params=None, wallet=None, timeout=25.0, **kwargs):
            if method == "listwallets":
                return ["vault_psbt"]
            if method == "getwalletinfo":
                return {"private_keys_enabled": False}
            if method == "validateaddress":
                return {"isvalid": True}
            if method == "listunspent":
                return [
                    {"txid": "11" * 32, "vout": 0, "address": "bc1qaaa", "amount": 0.001, "confirmations": 3},
                    {"txid": "22" * 32, "vout": 1, "address": "bc1qbbb", "amount": 0.002, "confirmations": 3},
                ]
            if method == "listlockunspent":
                return []
            if method == "walletcreatefundedpsbt":
                captured["params"] = params
                return {"psbt": VALID_PSBT_B64, "fee": 0.00000200, "changepos": -1}
            if method == "decodepsbt":
                return {
                    "tx": {
                        "vsize": 140,
                        "vin": [{"txid": "11" * 32, "vout": 0}],
                        "vout": [{"value": 0.0005, "scriptPubKey": {"address": "bc1qdest"}}],
                    },
                    "inputs": [{"witness_utxo": {"amount": 0.001}}],
                }
            if method == "analyzepsbt":
                return {"estimated_vsize": 110}
            return {}

        with patch.object(rpc.rpc_client, "call", side_effect=fake_rpc), LiveServerContext() as srv:
            r = requests.post(
                f"{srv.base_url}/api/wallets/vault_psbt/psbt/create",
                json={
                    "recipient_address": "bc1qdest",
                    "amount_sats": 50000,
                    "fee_rate_sat_vb": 5.0,
                    "selected_outpoints": [f"{'11'*32}:0"],
                },
                timeout=5.0,
            )
            self.assertEqual(r.status_code, 200)
            p = captured["params"]
            # Rule 4: fee_rate in options (idx 3) and bip32derivs=True as 5th positional arg (idx 4)
            self.assertEqual(p[3]["fee_rate"], 5.0)
            self.assertFalse(p[3]["add_inputs"])
            self.assertTrue(p[3]["replaceable"])
            self.assertIs(p[4], True)
            # Uses analyzepsbt estimated_vsize (110) instead of unsigned tx vsize (140)
            self.assertEqual(r.json()["vsize"], 110)

    def test_electrs_tcp_framing_eof_and_decoded_tx_fallback(self):
        # Test real TCP socket server simulating Electrs protocol
        srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv_sock.bind(("127.0.0.1", 0))
        srv_sock.listen(5)
        port = srv_sock.getsockname()[1]

        def serve():
            for mode in ("verbose_err", "raw_hex", "eof"):
                conn, _ = srv_sock.accept()
                with conn:
                    conn.recv(4096)
                    if mode == "verbose_err":
                        conn.sendall((json.dumps({"error": "verbose unsupported"}) + "\n").encode())
                    elif mode == "raw_hex":
                        conn.sendall((json.dumps({"result": "020000000001deadbeef"}) + "\n").encode())
                    else:
                        pass  # immediate EOF

        t = threading.Thread(target=serve, daemon=True)
        t.start()
        try:
            client = rpc.ElectrsClient()
            client.host = "127.0.0.1"
            client.port = port

            def fake_core_call(method, params=None, wallet=None, timeout=25.0, **kwargs):
                if method == "getrawtransaction":
                    raise rpc.BitcoinRPCError("No such mempool transaction (txindex=0)")
                if method == "decoderawtransaction":
                    return {"txid": "aa" * 32, "vin": [], "vout": []}
                return {}

            fake_rpc = rpc.BitcoinRPC()
            with patch.object(fake_rpc, "call", side_effect=fake_core_call):
                dec = client.get_decoded_tx("aa" * 32, fake_rpc)
                # Raw-hex fallback must NOT fabricate confirmations=1
                self.assertEqual(dec["confirmations"], 0)
                self.assertIsNone(db.get_cache(f"tx_dec:{'aa'*32}"))

            with self.assertRaises(RuntimeError):
                client.call("blockchain.headers.subscribe")
        finally:
            t.join(timeout=3.0)
            srv_sock.close()
