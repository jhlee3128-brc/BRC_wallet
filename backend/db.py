import hmac
import json
import os
import sqlite3
import sys
import threading
import time
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC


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

ENC_MAGIC = b"BRC_ENC1"
_DB_LOCK = threading.RLock()
_MEM_CONN: Optional[sqlite3.Connection] = None
_VAULT_KEY: Optional[bytes] = None
_VAULT_SALT: Optional[bytes] = None


def _derive_key(password: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=200_000,
    )
    return kdf.derive(password.encode("utf-8"))


def is_vault_initialized() -> bool:
    if not os.path.isfile(DB_PATH):
        return False
    try:
        with open(DB_PATH, "rb") as f:
            return f.read(8) == ENC_MAGIC
    except OSError:
        return False


def is_vault_unlocked() -> bool:
    return _MEM_CONN is not None and _VAULT_KEY is not None


def _normalize_sqlite_bytes(raw: bytes) -> bytes:
    if len(raw) >= 20 and raw[:16] == b"SQLite format 3\x00" and (raw[18] == 2 or raw[19] == 2):
        buf = bytearray(raw)
        buf[18] = 1
        buf[19] = 1
        return bytes(buf)
    return raw


def _flush_encrypted_db():
    with _DB_LOCK:
        if _MEM_CONN is None or _VAULT_KEY is None or _VAULT_SALT is None:
            return
        raw_sqlite = _normalize_sqlite_bytes(_MEM_CONN.serialize())
        nonce = os.urandom(12)
        ct = AESGCM(_VAULT_KEY).encrypt(nonce, raw_sqlite, ENC_MAGIC)
        tmp_path = DB_PATH + ".tmp"
        with open(tmp_path, "wb") as f:
            f.write(ENC_MAGIC + _VAULT_SALT + nonce + ct)
            f.flush()
            os.fsync(f.fileno())
        last_err = None
        for attempt in range(5):
            try:
                os.replace(tmp_path, DB_PATH)
                last_err = None
                break
            except PermissionError as e:
                last_err = e
                time.sleep(0.05 * (attempt + 1))
        if last_err is not None:
            raise last_err
        for suffix in ("-wal", "-shm", "-journal"):
            p = DB_PATH + suffix
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass


def unlock_or_setup_vault(password: str) -> bool:
    global _MEM_CONN, _VAULT_KEY, _VAULT_SALT
    pw = (password or "").strip()
    if len(pw) < 4:
        raise ValueError("마스터 비밀번호는 4자 이상이어야 합니다.")

    with _DB_LOCK:
        if is_vault_initialized():
            with open(DB_PATH, "rb") as f:
                blob = f.read()
            if len(blob) < 36:
                raise ValueError("암호화된 DB 파일이 손상되었습니다.")
            salt = blob[8:24]
            nonce = blob[24:36]
            ct = blob[36:]
            key = _derive_key(pw, salt)
            try:
                raw_sqlite = _normalize_sqlite_bytes(AESGCM(key).decrypt(nonce, ct, ENC_MAGIC))
            except InvalidTag:
                raise ValueError("마스터 비밀번호가 올바르지 않습니다.")
            conn = sqlite3.connect(":memory:", check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.deserialize(raw_sqlite)
            if _MEM_CONN is not None:
                try:
                    _MEM_CONN.close()
                except Exception:
                    pass
            _MEM_CONN = conn
            _VAULT_KEY = key
            _VAULT_SALT = salt
            init_db()
            _flush_encrypted_db()
            return True
        else:
            salt = os.urandom(16)
            key = _derive_key(pw, salt)
            conn = sqlite3.connect(":memory:", check_same_thread=False)
            conn.row_factory = sqlite3.Row
            if os.path.isfile(DB_PATH):
                src = None
                try:
                    src = sqlite3.connect(DB_PATH)
                    src.backup(conn)
                    conn.deserialize(_normalize_sqlite_bytes(conn.serialize()))
                except Exception as e:
                    raise ValueError(f"기존 데이터베이스 마이그레이션 실패: {e}") from e
                finally:
                    if src is not None:
                        try:
                            src.close()
                        except Exception:
                            pass
            if _MEM_CONN is not None:
                try:
                    _MEM_CONN.close()
                except Exception:
                    pass
            _MEM_CONN = conn
            _VAULT_KEY = key
            _VAULT_SALT = salt
            init_db()
            _flush_encrypted_db()
            return True


def lock_vault():
    global _MEM_CONN, _VAULT_KEY, _VAULT_SALT
    with _DB_LOCK:
        if _MEM_CONN is not None:
            try:
                _flush_encrypted_db()
                _MEM_CONN.close()
            except Exception:
                pass
        _MEM_CONN = None
        _VAULT_KEY = None
        _VAULT_SALT = None


def change_vault_password(current_password: str, new_password: str) -> bool:
    global _VAULT_KEY, _VAULT_SALT
    cur = (current_password or "").strip()
    nxt = (new_password or "").strip()
    if len(nxt) < 4:
        raise ValueError("마스터 비밀번호는 4자 이상이어야 합니다.")

    with _DB_LOCK:
        if _MEM_CONN is None or _VAULT_KEY is None or _VAULT_SALT is None:
            raise RuntimeError("VAULT_LOCKED")
        if not hmac.compare_digest(_derive_key(cur, _VAULT_SALT), _VAULT_KEY):
            raise ValueError("현재 비밀번호가 올바르지 않습니다.")
        new_salt = os.urandom(16)
        new_key = _derive_key(nxt, new_salt)
        _VAULT_SALT = new_salt
        _VAULT_KEY = new_key
        _flush_encrypted_db()
        return True


_DB_TX_DEPTH = 0
_DB_TX_BEFORE = 0


@contextmanager
def get_db():
    global _DB_TX_DEPTH, _DB_TX_BEFORE
    with _DB_LOCK:
        if _MEM_CONN is None:
            raise RuntimeError("VAULT_LOCKED")
        is_outer = _DB_TX_DEPTH == 0
        if is_outer:
            _DB_TX_BEFORE = _MEM_CONN.total_changes
        _DB_TX_DEPTH += 1
        try:
            yield _MEM_CONN
            if is_outer:
                _MEM_CONN.commit()
                if _MEM_CONN.total_changes > _DB_TX_BEFORE:
                    _flush_encrypted_db()
        except Exception:
            if is_outer:
                _MEM_CONN.rollback()
            raise
        finally:
            _DB_TX_DEPTH -= 1


def init_db():
    if _MEM_CONN is None:
        return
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
    escaped = name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    with get_db() as conn:
        conn.execute("DELETE FROM wallets WHERE name = ? OR deleted = 1", (name,))
        conn.execute("DELETE FROM address_meta WHERE wallet = ?", (name,))
        conn.execute("DELETE FROM utxo_meta WHERE wallet = ?", (name,))
        conn.execute("DELETE FROM tx_meta WHERE wallet = ?", (name,))
        conn.execute("DELETE FROM tx_cache WHERE cache_key LIKE ? ESCAPE '\\'", (f"%:{escaped}:%",))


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
    2. Propagates KYC / Non-KYC / P2P / Mining / Mixed tags across the transaction DAG (vin -> vout).
    3. Flags conflicting input tags (e.g. KYC + Non-KYC) as 'Mixed' (is_mixed=1) on resulting outputs.
    """
    with get_db():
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
        sorted_txids = sorted(
            decoded_txs.keys(),
            key=lambda tid: decoded_txs[tid].get("time") or decoded_txs[tid].get("blocktime") or 0,
        )

        max_passes = max(4, len(sorted_txids) + 1)
        for _ in range(max_passes):
            changed = False
            for txid in sorted_txids:
                tx = decoded_txs[txid]
                tx_m = tx_map.get(txid, {})
                tx_explicit_tag = tx_m.get("source_tag", "Unknown") if tx_m.get("explicit_tag") else "Unknown"

                input_tags = set()
                input_sources = []
                has_mixed_input = False

                for vin in tx.get("vin", []):
                    if "coinbase" in vin or vin.get("coinbase"):
                        input_tags.add("Mining")
                        input_sources.append("coinbase(Mining)")
                        continue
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

                if derived_tag != "Unknown":
                    cur_tx_tag = tx_m.get("source_tag", "Unknown")
                    cur_tx_mixed = bool(tx_m.get("is_mixed", 0))
                    final_tx_tag = "Mixed" if derived_mixed else derived_tag
                    if (
                        (not tx_m.get("explicit_tag") and (cur_tx_tag != final_tx_tag or cur_tx_mixed != derived_mixed))
                        or (derived_mixed and not cur_tx_mixed)
                    ):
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

                    inh_label = ", ".join(input_sources[:3]) if input_sources else f"tx:{txid[:8]}"
                    for vout in tx.get("vout", []):
                        n = vout.get("n")
                        outpoint = f"{txid}:{n}"
                        spk = vout.get("scriptPubKey", {})
                        addr = spk.get("address") or (spk.get("addresses") or [""])[0]
                        sats = int(round(vout.get("value", 0) * 100_000_000))
                        cur_u = utxo_map.get(outpoint)

                        if cur_u is not None or (addr and addr in addr_map):
                            cur_u_tag = cur_u.get("source_tag", "Unknown") if cur_u else "Unknown"
                            cur_u_mixed = bool(cur_u.get("is_mixed", 0)) if cur_u else False
                            cur_u_explicit = bool(cur_u.get("explicit_tag", 0)) if cur_u else False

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
                            elif not derived_mixed and not cur_u_explicit and derived_tag != "Unknown" and (cur_u_tag != derived_tag or cur_u_mixed):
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
    if _MEM_CONN is None:
        return default
    try:
        with get_db() as conn:
            row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default
    except (sqlite3.OperationalError, RuntimeError):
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
