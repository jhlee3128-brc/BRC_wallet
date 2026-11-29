import json
import os
import sqlite3
import sys
import time
from contextlib import contextmanager
from typing import Any, Dict, List, Optional


def _resolve_data_dir() -> str:
    if os.environ.get("BRC_DATA_DIR"):
        return os.environ["BRC_DATA_DIR"]
    if getattr(sys, "frozen", False):
        cwd = os.getcwd()
        if os.path.exists(os.path.join(cwd, "wallet_meta.db")) or os.path.exists(os.path.join(cwd, ".env")):
            return cwd
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


BASE_DIR = _resolve_data_dir()
DB_PATH = os.path.join(BASE_DIR, "wallet_meta.db")

VALID_TAGS = {"KYC", "Non-KYC", "P2P", "Mining", "Mixed", "Unknown"}


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS wallets (
                name TEXT PRIMARY KEY,
                script_type TEXT NOT NULL,
                address_type TEXT NOT NULL,
                label_badge TEXT NOT NULL,
                is_multisig INTEGER DEFAULT 0,
                m_required INTEGER DEFAULT 1,
                n_total INTEGER DEFAULT 1,
                descriptors_json TEXT DEFAULT '[]',
                display_name TEXT DEFAULT '',
                sort_order INTEGER DEFAULT 0,
                deleted INTEGER DEFAULT 0,
                created_at INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS address_meta (
                wallet TEXT NOT NULL,
                address TEXT NOT NULL,
                is_change INTEGER DEFAULT 0,
                source_tag TEXT DEFAULT 'Unknown',
                memo TEXT DEFAULT '',
                created_at INTEGER DEFAULT 0,
                PRIMARY KEY (wallet, address)
            );

            CREATE TABLE IF NOT EXISTS utxo_meta (
                wallet TEXT NOT NULL,
                outpoint TEXT NOT NULL,
                address TEXT DEFAULT '',
                amount_sats INTEGER DEFAULT 0,
                frozen INTEGER DEFAULT 0,
                source_tag TEXT DEFAULT 'Unknown',
                explicit_tag INTEGER DEFAULT 0,
                inherited_from TEXT DEFAULT '',
                is_mixed INTEGER DEFAULT 0,
                memo TEXT DEFAULT '',
                updated_at INTEGER DEFAULT 0,
                PRIMARY KEY (wallet, outpoint)
            );

            CREATE TABLE IF NOT EXISTS tx_meta (
                wallet TEXT NOT NULL,
                txid TEXT NOT NULL,
                source_tag TEXT DEFAULT 'Unknown',
                explicit_tag INTEGER DEFAULT 0,
                is_mixed INTEGER DEFAULT 0,
                memo TEXT DEFAULT '',
                updated_at INTEGER DEFAULT 0,
                PRIMARY KEY (wallet, txid)
            );

            CREATE TABLE IF NOT EXISTS tx_cache (
                cache_key TEXT PRIMARY KEY,
                data_json TEXT NOT NULL,
                updated_at INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at INTEGER DEFAULT 0
            );
            """
        )
        for col_sql in (
            "ALTER TABLE wallets ADD COLUMN display_name TEXT DEFAULT ''",
            "ALTER TABLE wallets ADD COLUMN sort_order INTEGER DEFAULT 0",
            "ALTER TABLE wallets ADD COLUMN deleted INTEGER DEFAULT 0",
        ):
            try:
                conn.execute(col_sql)
            except sqlite3.OperationalError:
                pass


def upsert_wallet_meta(
    name: str,
    script_type: str,
    address_type: str,
    label_badge: str,
    is_multisig: bool = False,
    m_required: int = 1,
    n_total: int = 1,
    descriptors: Optional[List[str]] = None,
):
    now = int(time.time())
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO wallets (name, script_type, address_type, label_badge, is_multisig, m_required, n_total, descriptors_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                script_type=excluded.script_type,
                address_type=excluded.address_type,
                label_badge=excluded.label_badge,
                is_multisig=excluded.is_multisig,
                m_required=excluded.m_required,
                n_total=excluded.n_total,
                descriptors_json=CASE WHEN excluded.descriptors_json != '[]' THEN excluded.descriptors_json ELSE wallets.descriptors_json END,
                deleted=0
            """,
            (
                name,
                script_type,
                address_type,
                label_badge,
                1 if is_multisig else 0,
                m_required,
                n_total,
                json.dumps(descriptors or []),
                now,
            ),
        )


def get_wallet_meta(name: str) -> Optional[Dict[str, Any]]:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM wallets WHERE name = ?", (name,)).fetchone()
        return dict(row) if row else None


def get_all_wallets_meta() -> Dict[str, Dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM wallets").fetchall()
        return {r["name"]: dict(r) for r in rows}


def rename_wallet_display(name: str, display_name: str):
    with get_db() as conn:
        conn.execute("UPDATE wallets SET display_name = ? WHERE name = ?", (display_name.strip(), name))


def save_wallet_order(ordered_names: List[str]):
    with get_db() as conn:
        for idx, wname in enumerate(ordered_names):
            conn.execute("UPDATE wallets SET sort_order = ? WHERE name = ?", (idx, wname))


def mark_wallet_deleted(name: str):
    with get_db() as conn:
        conn.execute(
            "UPDATE wallets SET deleted = 1, descriptors_json = '[]', display_name = '' WHERE name = ?",
            (name,),
        )
        conn.execute("DELETE FROM address_meta WHERE wallet = ?", (name,))
        conn.execute("DELETE FROM utxo_meta WHERE wallet = ?", (name,))
        conn.execute("DELETE FROM tx_meta WHERE wallet = ?", (name,))


def upsert_address_meta(
    wallet: str,
    address: str,
    is_change: Optional[bool] = None,
    source_tag: Optional[str] = None,
    memo: Optional[str] = None,
):
    now = int(time.time())
    with get_db() as conn:
        existing = conn.execute(
            "SELECT * FROM address_meta WHERE wallet = ? AND address = ?", (wallet, address)
        ).fetchone()
        if existing:
            new_change = (1 if is_change else 0) if is_change is not None else existing["is_change"]
            new_tag = source_tag if source_tag is not None else existing["source_tag"]
            new_memo = memo if memo is not None else existing["memo"]
            conn.execute(
                """
                UPDATE address_meta
                SET is_change = ?, source_tag = ?, memo = ?
                WHERE wallet = ? AND address = ?
                """,
                (new_change, new_tag, new_memo, wallet, address),
            )
        else:
            conn.execute(
                """
                INSERT INTO address_meta (wallet, address, is_change, source_tag, memo, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    wallet,
                    address,
                    1 if is_change else 0,
                    source_tag or "Unknown",
                    memo or "",
                    now,
                ),
            )


def get_address_meta_map(wallet: str) -> Dict[str, Dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM address_meta WHERE wallet = ? ORDER BY created_at DESC", (wallet,)
        ).fetchall()
        return {r["address"]: dict(r) for r in rows}


def upsert_utxo_meta(
    wallet: str,
    outpoint: str,
    address: Optional[str] = None,
    amount_sats: Optional[int] = None,
    frozen: Optional[bool] = None,
    source_tag: Optional[str] = None,
    explicit_tag: Optional[bool] = None,
    inherited_from: Optional[str] = None,
    is_mixed: Optional[bool] = None,
    memo: Optional[str] = None,
):
    now = int(time.time())
    with get_db() as conn:
        existing = conn.execute(
            "SELECT * FROM utxo_meta WHERE wallet = ? AND outpoint = ?", (wallet, outpoint)
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE utxo_meta SET
                    address = ?,
                    amount_sats = ?,
                    frozen = ?,
                    source_tag = ?,
                    explicit_tag = ?,
                    inherited_from = ?,
                    is_mixed = ?,
                    memo = ?,
                    updated_at = ?
                WHERE wallet = ? AND outpoint = ?
                """,
                (
                    address if address is not None else existing["address"],
                    amount_sats if amount_sats is not None else existing["amount_sats"],
                    (1 if frozen else 0) if frozen is not None else existing["frozen"],
                    source_tag if source_tag is not None else existing["source_tag"],
                    (1 if explicit_tag else 0) if explicit_tag is not None else existing["explicit_tag"],
                    inherited_from if inherited_from is not None else existing["inherited_from"],
                    (1 if is_mixed else 0) if is_mixed is not None else existing["is_mixed"],
                    memo if memo is not None else existing["memo"],
                    now,
                    wallet,
                    outpoint,
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO utxo_meta (
                    wallet, outpoint, address, amount_sats, frozen,
                    source_tag, explicit_tag, inherited_from, is_mixed, memo, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    wallet,
                    outpoint,
                    address or "",
                    amount_sats or 0,
                    1 if frozen else 0,
                    source_tag or "Unknown",
                    1 if explicit_tag else 0,
                    inherited_from or "",
                    1 if is_mixed else 0,
                    memo or "",
                    now,
                ),
            )


def get_utxo_meta_map(wallet: str) -> Dict[str, Dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM utxo_meta WHERE wallet = ?", (wallet,)).fetchall()
        return {r["outpoint"]: dict(r) for r in rows}


def upsert_tx_meta(
    wallet: str,
    txid: str,
    source_tag: Optional[str] = None,
    explicit_tag: Optional[bool] = None,
    is_mixed: Optional[bool] = None,
    memo: Optional[str] = None,
):
    now = int(time.time())
    with get_db() as conn:
        existing = conn.execute(
            "SELECT * FROM tx_meta WHERE wallet = ? AND txid = ?", (wallet, txid)
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE tx_meta SET
                    source_tag = ?,
                    explicit_tag = ?,
                    is_mixed = ?,
                    memo = ?,
                    updated_at = ?
                WHERE wallet = ? AND txid = ?
                """,
                (
                    source_tag if source_tag is not None else existing["source_tag"],
                    (1 if explicit_tag else 0) if explicit_tag is not None else existing["explicit_tag"],
                    (1 if is_mixed else 0) if is_mixed is not None else existing["is_mixed"],
                    memo if memo is not None else existing["memo"],
                    now,
                    wallet,
                    txid,
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO tx_meta (wallet, txid, source_tag, explicit_tag, is_mixed, memo, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    wallet,
                    txid,
                    source_tag or "Unknown",
                    1 if explicit_tag else 0,
                    1 if is_mixed else 0,
                    memo or "",
                    now,
                ),
            )


def get_tx_meta_map(wallet: str) -> Dict[str, Dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM tx_meta WHERE wallet = ?", (wallet,)).fetchall()
        return {r["txid"]: dict(r) for r in rows}


def get_cache(cache_key: str, max_age_sec: Optional[int] = None) -> Optional[Any]:
    with get_db() as conn:
        row = conn.execute(
            "SELECT data_json, updated_at FROM tx_cache WHERE cache_key = ?", (cache_key,)
        ).fetchone()
        if not row:
            return None
        if max_age_sec is not None and (int(time.time()) - row["updated_at"]) > max_age_sec:
            return None
        try:
            return json.loads(row["data_json"])
        except Exception:
            return None


def set_cache(cache_key: str, data: Any):
    now = int(time.time())
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO tx_cache (cache_key, data_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                data_json = excluded.data_json,
                updated_at = excluded.updated_at
            """,
            (cache_key, json.dumps(data), now),
        )


def sync_and_propagate_labels(wallet: str, decoded_txs: Dict[str, Dict[str, Any]], live_utxos: List[Dict[str, Any]]):
    """
    1. Syncs pre-assigned address_meta tags/memos to newly arrived UTXOs or outputs.
    2. Propagates KYC / Non-KYC / P2P / Mining tags across the transaction DAG (vin -> vout).
    3. Flags conflicting input tags (e.g. KYC + Non-KYC) as 'Mixed' (is_mixed=1) on resulting outputs.
    """
    addr_map = get_address_meta_map(wallet)
    utxo_map = get_utxo_meta_map(wallet)
    tx_map = get_tx_meta_map(wallet)

    # Step 1: Ensure all live UTXOs exist in utxo_meta and inherit pre-assigned address tags
    for u in live_utxos:
        outpoint = f"{u['txid']}:{u['vout']}"
        addr = u.get("address", "")
        sats = int(round(u.get("amount", 0) * 100_000_000))
        addr_info = addr_map.get(addr, {})
        pre_tag = addr_info.get("source_tag", "Unknown")
        pre_memo = addr_info.get("memo", "")

        cur = utxo_map.get(outpoint)
        if not cur:
            tag = pre_tag if pre_tag != "Unknown" else "Unknown"
            inh = f"addr:{addr[:10]}" if pre_tag != "Unknown" else ""
            upsert_utxo_meta(
                wallet=wallet,
                outpoint=outpoint,
                address=addr,
                amount_sats=sats,
                source_tag=tag,
                explicit_tag=(pre_tag != "Unknown"),
                inherited_from=inh,
                is_mixed=(tag == "Mixed"),
                memo=pre_memo,
            )
        else:
            new_tag = cur["source_tag"]
            inh = cur["inherited_from"]
            if new_tag == "Unknown" and pre_tag != "Unknown":
                new_tag = pre_tag
                inh = f"addr:{addr[:10]}"
            new_memo = cur["memo"] or pre_memo
            if new_tag != cur["source_tag"] or new_memo != cur["memo"] or cur["amount_sats"] != sats:
                upsert_utxo_meta(
                    wallet=wallet,
                    outpoint=outpoint,
                    address=addr,
                    amount_sats=sats,
                    source_tag=new_tag,
                    inherited_from=inh,
                    is_mixed=(new_tag == "Mixed" or bool(cur["is_mixed"])),
                    memo=new_memo,
                )

    utxo_map = get_utxo_meta_map(wallet)

    # Step 2: Also seed outputs of all decoded_txs that match pre-tagged addresses
    for txid, tx in decoded_txs.items():
        for vout in tx.get("vout", []):
            n = vout.get("n")
            outpoint = f"{txid}:{n}"
            spk = vout.get("scriptPubKey", {})
            addr = spk.get("address") or (spk.get("addresses") or [""])[0]
            sats = int(round(vout.get("value", 0) * 100_000_000))
            if addr and addr in addr_map:
                pre_tag = addr_map[addr].get("source_tag", "Unknown")
                pre_memo = addr_map[addr].get("memo", "")
                cur = utxo_map.get(outpoint)
                if not cur and pre_tag != "Unknown":
                    upsert_utxo_meta(
                        wallet=wallet,
                        outpoint=outpoint,
                        address=addr,
                        amount_sats=sats,
                        source_tag=pre_tag,
                        explicit_tag=True,
                        inherited_from=f"addr:{addr[:10]}",
                        is_mixed=(pre_tag == "Mixed"),
                        memo=pre_memo,
                    )

    utxo_map = get_utxo_meta_map(wallet)
    tx_map = get_tx_meta_map(wallet)

    # Step 3: Iterative topological propagation across decoded_txs
    # Sort transactions chronologically if blocktime/time available
    sorted_txids = sorted(
        decoded_txs.keys(),
        key=lambda tid: decoded_txs[tid].get("time") or decoded_txs[tid].get("blocktime") or 0,
    )

    for _ in range(4):
        changed = False
        for txid in sorted_txids:
            tx = decoded_txs[txid]
            tx_m = tx_map.get(txid, {})
            tx_explicit_tag = tx_m.get("source_tag", "Unknown") if tx_m.get("explicit_tag") else "Unknown"

            input_tags = set()
            input_sources = []
            has_mixed_input = False

            for vin in tx.get("vin", []):
                p_txid = vin.get("txid")
                p_vout = vin.get("vout")
                if not p_txid or p_vout is None:
                    continue
                p_outpoint = f"{p_txid}:{p_vout}"
                p_meta = utxo_map.get(p_outpoint)
                if p_meta:
                    ptag = p_meta.get("source_tag", "Unknown")
                    if p_meta.get("is_mixed") or ptag == "Mixed":
                        has_mixed_input = True
                        input_tags.add("Mixed")
                        input_sources.append(f"{p_txid[:8]}:{p_vout}(Mixed)")
                    elif ptag and ptag != "Unknown":
                        input_tags.add(ptag)
                        input_sources.append(f"{p_txid[:8]}:{p_vout}({ptag})")
                else:
                    # Fallback to parent transaction tag if parent output wasn't tracked
                    ptx_meta = tx_map.get(p_txid)
                    if ptx_meta:
                        ptag = ptx_meta.get("source_tag", "Unknown")
                        if ptx_meta.get("is_mixed") or ptag == "Mixed":
                            has_mixed_input = True
                            input_tags.add("Mixed")
                            input_sources.append(f"{p_txid[:8]}(Mixed)")
                        elif ptag and ptag != "Unknown":
                            input_tags.add(ptag)
                            input_sources.append(f"{p_txid[:8]}({ptag})")

            concrete_tags = {t for t in input_tags if t not in ("Unknown", "Mixed")}
            derived_mixed = has_mixed_input or (len(concrete_tags) > 1)
            derived_tag = "Unknown"
            if derived_mixed:
                derived_tag = "Mixed"
            elif len(concrete_tags) == 1:
                derived_tag = next(iter(concrete_tags))
            elif tx_explicit_tag != "Unknown":
                derived_tag = tx_explicit_tag
                derived_mixed = (tx_explicit_tag == "Mixed")
            elif tx_m.get("source_tag", "Unknown") != "Unknown":
                derived_tag = tx_m["source_tag"]
                derived_mixed = (derived_tag == "Mixed" or bool(tx_m.get("is_mixed")))

            # Update tx_meta if newly derived
            if derived_tag != "Unknown":
                cur_tx_tag = tx_m.get("source_tag", "Unknown")
                cur_tx_mixed = bool(tx_m.get("is_mixed", 0))
                if (not tx_m.get("explicit_tag") and cur_tx_tag != derived_tag) or (derived_mixed and not cur_tx_mixed):
                    final_tx_tag = "Mixed" if derived_mixed else derived_tag
                    upsert_tx_meta(
                        wallet=wallet,
                        txid=txid,
                        source_tag=final_tx_tag,
                        is_mixed=derived_mixed,
                    )
                    tx_map[txid] = {
                        **(tx_m or {}),
                        "wallet": wallet,
                        "txid": txid,
                        "source_tag": final_tx_tag,
                        "is_mixed": 1 if derived_mixed else 0,
                    }
                    changed = True

                # Propagate to outputs of this transaction
                inh_label = ", ".join(input_sources[:3]) if input_sources else f"tx:{txid[:8]}"
                for vout in tx.get("vout", []):
                    n = vout.get("n")
                    outpoint = f"{txid}:{n}"
                    spk = vout.get("scriptPubKey", {})
                    addr = spk.get("address") or (spk.get("addresses") or [""])[0]
                    sats = int(round(vout.get("value", 0) * 100_000_000))
                    cur_u = utxo_map.get(outpoint)

                    # Propagate to any output known in utxo_meta or belonging to wallet addresses
                    if cur_u is not None or (addr and addr in addr_map):
                        cur_u_tag = cur_u.get("source_tag", "Unknown") if cur_u else "Unknown"
                        cur_u_mixed = bool(cur_u.get("is_mixed", 0)) if cur_u else False
                        cur_u_explicit = bool(cur_u.get("explicit_tag", 0)) if cur_u else False

                        # Mixed contamination always overrides, or propagate if output has no explicit tag
                        if derived_mixed and (cur_u_tag != "Mixed" or not cur_u_mixed):
                            upsert_utxo_meta(
                                wallet=wallet,
                                outpoint=outpoint,
                                address=addr,
                                amount_sats=sats,
                                source_tag="Mixed",
                                inherited_from=inh_label,
                                is_mixed=True,
                            )
                            utxo_map[outpoint] = {
                                **(cur_u or {}),
                                "wallet": wallet,
                                "outpoint": outpoint,
                                "address": addr,
                                "amount_sats": sats,
                                "source_tag": "Mixed",
                                "inherited_from": inh_label,
                                "is_mixed": 1,
                            }
                            changed = True
                        elif not cur_u_explicit and cur_u_tag == "Unknown" and derived_tag != "Unknown":
                            upsert_utxo_meta(
                                wallet=wallet,
                                outpoint=outpoint,
                                address=addr,
                                amount_sats=sats,
                                source_tag=derived_tag,
                                inherited_from=inh_label,
                                is_mixed=False,
                            )
                            utxo_map[outpoint] = {
                                **(cur_u or {}),
                                "wallet": wallet,
                                "outpoint": outpoint,
                                "address": addr,
                                "amount_sats": sats,
                                "source_tag": derived_tag,
                                "inherited_from": inh_label,
                                "is_mixed": 0,
                            }
                            changed = True
        if not changed:
            break


def get_app_setting(key: str, default: Optional[str] = None) -> Optional[str]:
    try:
        with get_db() as conn:
            row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default
    except sqlite3.OperationalError:
        return default


def set_app_setting(key: str, value: str):
    now = int(time.time())
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO app_settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, now),
        )
