import os
import sqlite3

import backend.db as db
from tests.helpers import IsolatedVaultTestCase


class TestDbAndLineage(IsolatedVaultTestCase):
    def test_vault_encrypt_flush_and_reopen_roundtrip(self):
        db.set_app_setting("network_mode", "vpn")
        db.lock_vault()
        self.assertFalse(db.is_vault_unlocked())
        self.assertTrue(db.is_vault_initialized())

        with self.assertRaises(ValueError):
            db.unlock_or_setup_vault("wrongpass")

        self.assertTrue(db.unlock_or_setup_vault("testpass123"))
        self.assertEqual(db.get_app_setting("network_mode"), "vpn")

    def test_legacy_migration_error_does_not_overwrite_existing_db(self):
        db.lock_vault()
        with open(db.DB_PATH, "wb") as f:
            f.write(b"NOT_A_VALID_SQLITE_OR_ENC_FILE")
        with self.assertRaises(ValueError):
            db.unlock_or_setup_vault("testpass123")
        with open(db.DB_PATH, "rb") as f:
            self.assertEqual(f.read(), b"NOT_A_VALID_SQLITE_OR_ENC_FILE")

    def test_lineage_coinbase_deep_chain_and_parent_correction(self):
        w = "vault_lineage"
        db.upsert_wallet_meta(w, "bip84_native_segwit", "bech32", "BIP84 Native SegWit")
        db.upsert_address_meta(w, "bc1qminer", is_change=False, source_tag="Unknown")
        db.upsert_address_meta(w, "bc1qhop", is_change=True, source_tag="Unknown")
        db.upsert_address_meta(w, "bc1qkyc", is_change=False, source_tag="KYC")

        # 1. Coinbase TX -> 7-hop chain (> old 4-pass limit), all with timestamp=0
        decoded_txs = {
            "tx0": {
                "txid": "tx0",
                "time": 0,
                "vin": [{"coinbase": "03abcdef"}],
                "vout": [{"n": 0, "value": 1.0, "scriptPubKey": {"address": "bc1qminer"}}],
            }
        }
        # Deliberately insert keys in reverse topological order to stress pass propagation
        for i in range(7, 0, -1):
            prev_tx = f"tx{i-1}"
            cur_tx = f"tx{i}"
            decoded_txs[cur_tx] = {
                "txid": cur_tx,
                "time": 0,
                "vin": [{"txid": prev_tx, "vout": 0}],
                "vout": [{"n": 0, "value": 0.9, "scriptPubKey": {"address": "bc1qhop"}}],
            }

        live_utxos = [{"txid": "tx7", "vout": 0, "address": "bc1qhop", "amount": 0.9}]
        db.sync_and_propagate_labels(w, decoded_txs, live_utxos)

        umap = db.get_utxo_meta_map(w)
        self.assertEqual(umap["tx0:0"]["source_tag"], "Mining")
        self.assertEqual(umap["tx7:0"]["source_tag"], "Mining")
        self.assertEqual(umap["tx7:0"]["is_mixed"], 0)

        # 2. Mix tx7:0 (Mining) + kyc_in:0 (KYC) -> Mixed
        db.upsert_utxo_meta(
            wallet=w,
            outpoint="kyc_in:0",
            address="bc1qkyc",
            amount_sats=10000,
            source_tag="KYC",
            explicit_tag=True,
        )
        decoded_txs["tx8"] = {
            "txid": "tx8",
            "time": 0,
            "vin": [{"txid": "tx7", "vout": 0}, {"txid": "kyc_in", "vout": 0}],
            "vout": [{"n": 0, "value": 0.5, "scriptPubKey": {"address": "bc1qhop"}}],
        }
        live_utxos = [{"txid": "tx8", "vout": 0, "address": "bc1qhop", "amount": 0.5}]
        db.sync_and_propagate_labels(w, decoded_txs, live_utxos)
        umap = db.get_utxo_meta_map(w)
        self.assertEqual(umap["tx8:0"]["source_tag"], "Mixed")
        self.assertEqual(umap["tx8:0"]["is_mixed"], 1)

        # 3. Correct kyc_in:0 to Mining -> tx8:0 must clear Mixed and become Mining!
        db.upsert_utxo_meta(wallet=w, outpoint="kyc_in:0", source_tag="Mining", explicit_tag=True, is_mixed=False)
        db.sync_and_propagate_labels(w, decoded_txs, live_utxos)
        umap = db.get_utxo_meta_map(w)
        self.assertEqual(umap["tx8:0"]["source_tag"], "Mining")
        self.assertEqual(umap["tx8:0"]["is_mixed"], 0)
