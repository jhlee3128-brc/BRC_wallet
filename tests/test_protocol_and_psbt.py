import base64
import json
import math
import socket
import threading
from unittest.mock import patch

from fastapi import HTTPException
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

    def test_derivation_path_inference_base58_len_and_testnet_slip132(self):
        # Account #86 on BIP84 must NOT misclassify as BIP86 Taproot
        self.assertEqual(
            rpc.infer_script_type_from_key("xpub", "m/84h/0h/86h", 1),
            "bip84_native_segwit",
        )
        # Account #84 on BIP48 must stay BIP48 P2WSH multisig
        self.assertEqual(
            rpc.infer_script_type_from_key("xpub", "m/48h/0h/84h/2h", 3),
            "bip48_p2wsh_multisig",
        )
        # Short base58 string must be rejected rather than zero-padded to 82 bytes
        with self.assertRaises(ValueError):
            rpc.base58_decode("12345")
        # Testnet vpub converts to standard tpub (0x043587cf)
        raw = rpc.base58_decode(TEST_XPUB)
        vpub = rpc.base58_encode_check(bytes.fromhex("045f1cf6") + raw[4:])
        self.assertTrue(vpub.startswith("vpub"))
        conv, prefix = rpc.convert_to_xpub(vpub)
        self.assertEqual(prefix, "vpub")
        self.assertTrue(conv.startswith("tpub"))

    def test_taproot_psbt_inspect_counts_tap_key_sig(self):
        db.upsert_wallet_meta("vault_tr", "bip86_taproot", "bech32m", "BIP86 Taproot", m_required=1, n_total=1)

        def fake_rpc(method, params=None, wallet=None, timeout=25.0, **kwargs):
            if method == "listwallets":
                return ["vault_tr"]
            if method == "getwalletinfo":
                return {"private_keys_enabled": False}
            if method == "decodepsbt":
                return {
                    "tx": {"txid": "ab" * 32, "vsize": 111, "vin": [{"txid": "11" * 32, "vout": 0}], "vout": []},
                    "inputs": [{"tap_key_sig": "aa" * 64, "witness_utxo": {"amount": 0.001}}],
                    "fee": 0.000002,
                }
            if method == "analyzepsbt":
                return {"estimated_vsize": 111, "next": "updater"}
            if method == "finalizepsbt":
                return {"complete": False}
            return {}

        with patch.object(rpc.rpc_client, "call", side_effect=fake_rpc), LiveServerContext() as srv:
            r = requests.post(
                f"{srv.base_url}/api/wallets/vault_tr/psbt/inspect",
                json={"psbts": [VALID_PSBT_B64]},
                timeout=5.0,
            )
            self.assertEqual(r.status_code, 200)
            body = r.json()
            self.assertEqual(body["signatures_collected"], 1)
            self.assertTrue(body["ready_to_broadcast"])

    def test_reshape_equal_uses_subtract_fee_from_all_outputs(self):
        db.upsert_wallet_meta("vault_rsh", "bip48_p2wsh_multisig", "bech32", "2-of-3 Multisig", is_multisig=True, m_required=2, n_total=3)
        captured = {}

        def fake_rpc(method, params=None, wallet=None, timeout=25.0, **kwargs):
            if method == "listwallets":
                return ["vault_rsh"]
            if method == "getwalletinfo":
                return {"private_keys_enabled": False}
            if method == "listunspent":
                return [{"txid": "22" * 32, "vout": 0, "address": "bc1qsrc", "amount": 0.0009, "confirmations": 3}]
            if method == "listlockunspent":
                return []
            if method == "listreceivedbyaddress":
                return []
            if method == "listdescriptors":
                return {"descriptors": [{"desc": "wsh(sortedmulti(2,x1/0/*,x2/0/*))#abcd", "active": True, "internal": False, "range": [0, 1000]}]}
            if method == "deriveaddresses":
                return ["bc1qout0", "bc1qout1", "bc1qout2"]
            if method == "walletcreatefundedpsbt":
                captured["params"] = params
                return {"psbt": VALID_PSBT_B64, "fee": 0.000006, "changepos": -1}
            if method == "decodepsbt":
                return {"tx": {"vsize": 250, "vin": [{"txid": "22" * 32, "vout": 0}], "vout": []}, "inputs": []}
            if method == "analyzepsbt":
                return {"estimated_vsize": 250}
            return {}

        with patch.object(rpc.rpc_client, "call", side_effect=fake_rpc), LiveServerContext() as srv:
            r = requests.post(
                f"{srv.base_url}/api/wallets/vault_rsh/utxos/reshape",
                json={
                    "selected_outpoints": [f"{'22'*32}:0"],
                    "mode": "equal",
                    "split_count": 3,
                    "fee_rate_sat_vb": 2.0,
                },
                timeout=5.0,
            )
            self.assertEqual(r.status_code, 200)
            outputs_arg = captured["params"][1]
            options_arg = captured["params"][3]
            total_out_sats = sum(int(round(list(o.values())[0] * 100_000_000)) for o in outputs_arg)
            self.assertEqual(total_out_sats, 90000)
            self.assertEqual(options_arg["subtractFeeFromOutputs"], [0, 1, 2])

    def test_create_wallet_rejects_duplicate_signers_and_p2sh_limit(self):
        with LiveServerContext() as srv:
            r_dup = requests.post(
                f"{srv.base_url}/api/wallets/create",
                json={
                    "name": "DupMulti",
                    "mode": "easy",
                    "script_type": "bip48_p2wsh_multisig",
                    "m_required": 2,
                    "signers": [{"key": TEST_XPUB}, {"key": TEST_XPUB}],
                },
                timeout=5.0,
            )
            self.assertEqual(r_dup.status_code, 400)
            self.assertIn("중복", r_dup.json()["detail"])

            r_lim = requests.post(
                f"{srv.base_url}/api/wallets/create",
                json={
                    "name": "TooManyP2sh",
                    "mode": "easy",
                    "script_type": "legacy_p2sh_multisig",
                    "m_required": 2,
                    "signers": [{"key": TEST_XPUB} for _ in range(16)],
                },
                timeout=5.0,
            )
            self.assertEqual(r_lim.status_code, 400)
            self.assertIn("15", r_lim.json()["detail"])

    def test_bumpfee_rejects_non_replaceable_tx(self):
        db.upsert_wallet_meta("vault_rbf", "bip84_native_segwit", "bech32", "BIP84 Native SegWit")

        def fake_rpc(method, params=None, wallet=None, timeout=25.0, **kwargs):
            if method == "listwallets":
                return ["vault_rbf"]
            if method == "getwalletinfo":
                return {"private_keys_enabled": False}
            if method == "gettransaction":
                return {"confirmations": 0, "bip125-replaceable": "no"}
            return {}

        with patch.object(rpc.rpc_client, "call", side_effect=fake_rpc), LiveServerContext() as srv:
            r = requests.post(
                f"{srv.base_url}/api/wallets/vault_rbf/psbt/bumpfee",
                json={"txid": "cc" * 32, "fee_rate_sat_vb": 10.0},
                timeout=5.0,
            )
            self.assertEqual(r.status_code, 400)
            self.assertIn("BIP-125", r.json()["detail"])

    def test_broadcast_empty_psbt_returns_400_and_security_headers_present(self):
        db.upsert_wallet_meta("vault_bc", "bip84_native_segwit", "bech32", "BIP84 Native SegWit")

        def fake_rpc(method, params=None, wallet=None, timeout=25.0, **kwargs):
            if method == "listwallets":
                return ["vault_bc"]
            if method == "getwalletinfo":
                return {"private_keys_enabled": False}
            return {}

        with patch.object(rpc.rpc_client, "call", side_effect=fake_rpc), LiveServerContext() as srv:
            r = requests.post(
                f"{srv.base_url}/api/wallets/vault_bc/psbt/broadcast",
                json={"psbt": "   "},
                timeout=5.0,
            )
            self.assertEqual(r.status_code, 400)
            self.assertIn("Content-Security-Policy", r.headers)
            self.assertEqual(r.headers.get("X-Frame-Options"), "DENY")
            self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff")

    def test_validate_fee_rate_rejects_invalid_values(self):
        for bad in (float("nan"), float("inf"), 0.5, 5001.0):
            with self.assertRaises(HTTPException):
                main_mod._validate_fee_rate(bad)
        self.assertEqual(main_mod._validate_fee_rate(12.5), 12.5)

    def test_parse_hw_xpub_payload_rejects_xprv_and_accepts_testnet_vpub(self):
        xprv_like = "xprv" + ("1" * 107)
        res_prv = main_mod.parse_hw_xpub_payload(xprv_like)
        self.assertFalse(res_prv["valid"])
        self.assertIn("개인키", res_prv["warning"])

        raw = rpc.base58_decode(TEST_XPUB)
        vpub = rpc.base58_encode_check(bytes.fromhex("045f1cf6") + raw[4:])
        res_vpub = main_mod.parse_hw_xpub_payload(f"[73c5da0a/84h/1h/0h]{vpub}")
        self.assertTrue(res_vpub["valid"])
        self.assertEqual(res_vpub["detected_script_type"], "bip84_native_segwit")

    def test_receive_enforces_bip44_gap_limit_20(self):
        db.upsert_wallet_meta("vault_gap", "bip84_native_segwit", "bech32", "BIP84 Native SegWit")
        for i in range(20):
            db.upsert_address_meta("vault_gap", f"bc1qunused{i:02d}", is_change=False)

        def fake_rpc(method, params=None, wallet=None, timeout=25.0, **kwargs):
            if method == "listwallets":
                return ["vault_gap"]
            if method == "getwalletinfo":
                return {"private_keys_enabled": False}
            if method == "listreceivedbyaddress":
                return []
            if method == "getaddressinfo":
                return {"ismine": True, "iswatchonly": True, "ischange": False, "hdkeypath": "m/84h/0h/0h/0/0"}
            return {}

        with patch.object(rpc.rpc_client, "call", side_effect=fake_rpc), LiveServerContext() as srv:
            r = requests.post(
                f"{srv.base_url}/api/wallets/vault_gap/receive",
                json={"force_new": True, "source_tag": "Non-KYC"},
                timeout=5.0,
            )
            self.assertEqual(r.status_code, 400)
            self.assertIn("Gap Limit", r.json()["detail"])

    def test_format_transactions_list_ignores_orphan_coinbase(self):
        db.upsert_wallet_meta("vault_orp", "bip84_native_segwit", "bech32", "BIP84 Native SegWit")
        raw_txs = [
            {"txid": "aa" * 32, "category": "orphan", "amount": 50.0, "confirmations": -1, "time": 1700000000},
            {"txid": "bb" * 32, "category": "receive", "amount": 0.01, "confirmations": 3, "time": 1700000100},
        ]
        txs = main_mod._format_transactions_list("vault_orp", raw_txs, {}, {})
        self.assertEqual([t["txid"] for t in txs], ["bb" * 32])
