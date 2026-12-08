import base64
import hashlib
import io
import json
import math
import os
import re
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import qrcode
import zxingcpp
from PIL import Image, ImageOps
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.db import (
    VALID_TAGS,
    change_vault_password,
    get_address_meta_map,
    get_all_wallets_meta,
    get_cache,
    get_db,
    get_tx_meta_map,
    get_utxo_meta_map,
    get_wallet_meta,
    is_vault_initialized,
    is_vault_unlocked,
    lock_vault,
    mark_wallet_deleted,
    rename_wallet_display,
    save_wallet_order,
    set_cache,
    sync_and_propagate_labels,
    unlock_or_setup_vault,
    upsert_address_meta,
    upsert_tx_meta,
    upsert_utxo_meta,
    upsert_wallet_meta,
)
from backend.rpc import (
    WALLET_SPECS,
    BitcoinRPCError,
    apply_network_mode,
    clear_rpc_in_memory,
    convert_to_xpub,
    electrs_client,
    extract_mfp_from_descriptors,
    format_origin_and_key,
    get_network_epoch,
    get_network_snapshot,
    get_node_config,
    infer_script_type_from_key,
    rpc_client,
    sync_rpc_from_vault,
    update_node_config,
)
from backend.node_opt import (
    bump_meta_version,
    cached_wallet_response,
    find_first_use_height,
    get_cached_fees,
    mark_wallet_ready,
    optimize_import_timestamp,
    set_cached_fees,
    timestamp_to_height,
    wallet_ready_cached,
)
from backend.ur_codec import (
    URKeyPayloadDecoder,
    URPsbtDecoder,
    build_coconut_vault_multisig_json,
    encode_descriptor_to_ur_frames,
    encode_psbt_to_ur_frames,
    encode_text_to_ur_frames,
)

if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    BASE_DIR = sys._MEIPASS
else:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")

app = FastAPI(title="BRC wallet - Personal Watch-Only Bitcoin Deck", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _apply_security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; "
        "base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    return resp


@app.middleware("http")
async def vault_lock_guard(request: Request, call_next):
    path = request.url.path
    public_paths = {"/api/auth/status", "/api/auth/unlock", "/api/auth/lock", "/api/node/status"}
    if path.startswith("/api/") and path not in public_paths:
        if not is_vault_unlocked():
            return _apply_security_headers(
                JSONResponse(
                    status_code=423,
                    content={
                        "detail": "볼트가 잠겨 있습니다. 마스터 비밀번호를 입력하세요.",
                        "locked": True,
                        "initialized": is_vault_initialized(),
                    },
                )
            )
    # Any state-changing API call invalidates the change-detection response caches
    mutating = (
        path.startswith("/api/")
        and request.method not in ("GET", "HEAD", "OPTIONS")
        and not path.startswith(_NON_MUTATING_POST_PREFIXES)
    )
    if mutating:
        bump_meta_version()
    response = await call_next(request)
    if mutating:
        bump_meta_version()
    return _apply_security_headers(response)


_NON_MUTATING_POST_PREFIXES = (
    "/api/qr/",
    "/api/psbt/ur-",
    "/api/wallets/validate-key",
)


# -----------------------------
# Helper Utilities
# -----------------------------
def sats_from_btc(val: float) -> int:
    return int(round(float(val or 0.0) * 100_000_000))


def btc_from_sats(sats: int) -> float:
    return round(float(sats or 0) / 100_000_000.0, 8)


def ensure_wallet_loaded_and_registered(wallet_name: str) -> Dict[str, Any]:
    meta = get_wallet_meta(wallet_name)
    if not meta:
        raise HTTPException(status_code=404, detail=f"등록되지 않은 지갑입니다: {wallet_name}")

    if wallet_ready_cached(wallet_name):
        try:
            descs = json.loads(meta.get("descriptors_json") or "[]")
        except Exception:
            descs = []
        meta["mfp"] = extract_mfp_from_descriptors(descs)
        return meta

    try:
        loaded = rpc_client.call("listwallets") or []
    except BitcoinRPCError as e:
        raise HTTPException(status_code=502, detail=str(e))

    if wallet_name not in loaded:
        try:
            rpc_client.call("loadwallet", [wallet_name])
        except BitcoinRPCError as e:
            if "already loaded" not in str(e).lower():
                raise HTTPException(status_code=400, detail=f"지갑 로드 실패 ({wallet_name}): {e}")

    try:
        winfo = rpc_client.call("getwalletinfo", wallet=wallet_name, timeout=5.0) or {}
        if winfo.get("private_keys_enabled", False):
            raise HTTPException(
                status_code=400,
                detail="보안 경고: 개인키가 포함된 지갑(private_keys_enabled=True)은 워치온리 앱에서 사용할 수 없습니다.",
            )
    except HTTPException:
        raise
    except Exception:
        pass

    try:
        rpc_client.call("setwalletflag", ["avoid_reuse", True], wallet=wallet_name)
    except Exception:
        pass
    mark_wallet_ready(wallet_name)

    try:
        descs = json.loads(meta.get("descriptors_json") or "[]")
    except Exception:
        descs = []
    meta["mfp"] = extract_mfp_from_descriptors(descs)
    return meta


def classify_wallet_address(wallet: str, address: str, addr_map: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """
    Uses cached address_meta or Bitcoin Core `getaddressinfo` to determine ismine/iswatchonly, ischange, and HD index.
    """
    if not address:
        return {"is_mine": False, "is_change": False, "derivation_index": None, "hdkeypath": ""}
    ckey = f"addr_info_v3:{wallet}:{address}"
    cached = get_cache(ckey, max_age_sec=3600)
    if cached is not None:
        return cached

    try:
        info = rpc_client.call("getaddressinfo", [address], wallet=wallet)
        is_mine = bool(info.get("ismine") or info.get("iswatchonly"))
        is_change = bool(info.get("ischange"))
        hdkeypath = info.get("hdkeypath") or ""
        desc_str = info.get("desc") or ""
        derivation_index = None
        if hdkeypath:
            m_idx = re.search(r"/(\d+)$", hdkeypath)
            if m_idx:
                derivation_index = int(m_idx.group(1))
        if derivation_index is None and desc_str:
            m_desc = re.search(r"/[01]/(\d+)(?:\]|\)?#)", desc_str)
            if m_desc:
                derivation_index = int(m_desc.group(1))
                if not hdkeypath:
                    hdkeypath = f".../{1 if is_change else 0}/{derivation_index}"

        res = {
            "is_mine": is_mine,
            "is_change": is_change,
            "derivation_index": derivation_index,
            "hdkeypath": hdkeypath,
        }
        set_cache(ckey, res)
        if is_mine and address not in addr_map:
            upsert_address_meta(wallet=wallet, address=address, is_change=is_change)
        elif is_mine and address in addr_map and bool(addr_map[address].get("is_change")) != is_change:
            upsert_address_meta(wallet=wallet, address=address, is_change=is_change)
        return res
    except Exception:
        in_db = address in addr_map
        return {
            "is_mine": in_db,
            "is_change": bool(addr_map.get(address, {}).get("is_change", 0)),
            "derivation_index": None,
            "hdkeypath": "",
        }


def get_all_wallet_utxos(wallet: str) -> List[Dict[str, Any]]:
    """
    Returns both unlocked UTXOs (`listunspent`) and locked/frozen UTXOs (`listlockunspent`).
    """
    unspent = rpc_client.call("listunspent", [0, 9999999], wallet=wallet) or []
    locked_list = rpc_client.call("listlockunspent", [], wallet=wallet) or []
    locked_set = {f"{item['txid']}:{item['vout']}" for item in locked_list}
    seen_outpoints = set()

    result = []
    for u in unspent:
        op = f"{u['txid']}:{u['vout']}"
        seen_outpoints.add(op)
        u["is_locked_core"] = op in locked_set
        result.append(u)

    # Also include locked UTXOs that listunspent omits
    utxo_meta_map = get_utxo_meta_map(wallet)
    for item in locked_list:
        txid = item["txid"]
        vout = item["vout"]
        op = f"{txid}:{vout}"
        if op in seen_outpoints:
            continue
        meta = utxo_meta_map.get(op, {})
        addr = meta.get("address", "")
        amount_btc = btc_from_sats(meta.get("amount_sats", 0))
        confs = 1
        try:
            txout = rpc_client.call("gettxout", [txid, vout, True])
            if not txout:
                continue
            amount_btc = float(txout.get("value", amount_btc))
            confs = int(txout.get("confirmations", 1))
            spk = txout.get("scriptPubKey", {})
            addr = spk.get("address") or (spk.get("addresses") or [addr])[0]
        except Exception:
            pass
        result.append(
            {
                "txid": txid,
                "vout": vout,
                "address": addr,
                "amount": amount_btc,
                "confirmations": confs,
                "spendable": False,
                "solvable": True,
                "is_locked_core": True,
            }
        )
    return result


def collect_wallet_decoded_txs(wallet: str, limit: int = 80) -> Dict[str, Dict[str, Any]]:
    txs_raw = rpc_client.call("listtransactions", ["*", limit, 0, True], wallet=wallet) or []
    txids = []
    seen = set()
    for t in reversed(txs_raw):
        tid = t.get("txid")
        if tid and tid not in seen:
            seen.add(tid)
            txids.append(tid)

    decoded_map: Dict[str, Dict[str, Any]] = {}
    for tid in txids:
        try:
            dec = electrs_client.get_decoded_tx(tid, rpc_client, wallet=wallet)
            if dec:
                decoded_map[tid] = dec
        except Exception:
            continue
    return decoded_map


def make_qr_data_url(data: str) -> Dict[str, Any]:
    raw_bytes = data.encode("utf-8")
    if len(raw_bytes) > 2800:
        return {
            "too_large": True,
            "byte_length": len(raw_bytes),
            "data_url": None,
            "message": "PSBT 데이터가 단일 QR 코드 최대 용량(2.8KB)을 초과합니다. .psbt 파일 다운로드 또는 Base64 복사를 사용하세요.",
        }
    ecc = qrcode.constants.ERROR_CORRECT_L if len(raw_bytes) > 500 else qrcode.constants.ERROR_CORRECT_M
    qr = qrcode.QRCode(
        version=None,
        error_correction=ecc,
        box_size=7,
        border=3,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#000000", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {
        "too_large": False,
        "byte_length": len(raw_bytes),
        "data_url": f"data:image/png;base64,{b64}",
    }


# -----------------------------
# Pydantic Request Models
# -----------------------------
class KeySignerInput(BaseModel):
    key: str
    fingerprint: str = ""
    derivation_path: str = ""


class ValidateKeyRequest(BaseModel):
    script_type: str
    key: str
    derivation_path: str = ""
    signer_count: int = 1


class CreateWalletRequest(BaseModel):
    name: str
    mode: str = Field(default="easy", description="'easy' or 'advanced'")
    script_type: str = "bip84_native_segwit"
    m_required: int = 1
    signers: List[KeySignerInput] = []
    receive_descriptor: str = ""
    change_descriptor: str = ""
    multipath_descriptor: str = ""
    scan_mode: str = Field(default="now", description="'now', 'zero', or 'timestamp'")
    scan_timestamp: int = 0


class SelectWalletRequest(BaseModel):
    name: str


class RenameWalletRequest(BaseModel):
    display_name: str


class ReorderWalletsRequest(BaseModel):
    order: List[str]


class NewAddressRequest(BaseModel):
    source_tag: str = "Unknown"
    memo: str = ""
    force_new: bool = False


class UpdateUtxoMetaRequest(BaseModel):
    outpoint: str
    source_tag: Optional[str] = None
    memo: Optional[str] = None
    frozen: Optional[bool] = None


class UpdateTxMetaRequest(BaseModel):
    txid: str
    source_tag: Optional[str] = None
    memo: Optional[str] = None


class CreatePsbtRequest(BaseModel):
    recipient_address: str
    amount_sats: int
    send_max: bool = False
    fee_rate_sat_vb: float = 5.0
    selected_outpoints: List[str] = []
    op_return_text: str = ""


class ReshapeUtxosRequest(BaseModel):
    selected_outpoints: List[str]
    mode: str = Field(default="equal", description="'consolidate', 'equal', or 'custom'")
    split_count: int = 2
    custom_amounts_sats: List[int] = []
    fee_rate_sat_vb: float = 5.0


class InspectOrCombinePsbtRequest(BaseModel):
    psbts: List[str]
    unsigned_psbt: Optional[str] = None


class BroadcastPsbtRequest(BaseModel):
    psbt: str


class BumpFeeRequest(BaseModel):
    txid: str
    fee_rate_sat_vb: float = 10.0


class UrEncodePsbtRequest(BaseModel):
    psbt_base64: str
    max_fragment_len: int = 120


class UrDecodeStepRequest(BaseModel):
    session_id: str
    image_base64: str


class RescanWalletRequest(BaseModel):
    start_height: int = 0
    optimize: bool = Field(default=True, description="Start from the wallet's first-use height found via Electrs")


class TraceBackwardRequest(BaseModel):
    txid: str
    vout: Optional[int] = None


class TraceForwardRequest(BaseModel):
    txid: str
    vout: int
    address: str = ""
    script_hex: str = ""


class DecodeQrBase64Request(BaseModel):
    image_base64: str
    session_id: str = ""


# -----------------------------
# API Endpoints
# -----------------------------
class VaultUnlockRequest(BaseModel):
    password: str = ""


class ChangePasswordRequest(BaseModel):
    current_password: str = ""
    new_password: str = ""


class NetworkModeRequest(BaseModel):
    mode: str = "local"


@app.get("/api/auth/status")
def api_auth_status():
    return {
        "initialized": is_vault_initialized(),
        "unlocked": is_vault_unlocked(),
    }


@app.post("/api/auth/unlock")
def api_auth_unlock(req: VaultUnlockRequest):
    try:
        unlock_or_setup_vault(req.password)
        sync_rpc_from_vault()
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
    return {
        "ok": True,
        "initialized": is_vault_initialized(),
        "unlocked": is_vault_unlocked(),
    }


@app.post("/api/auth/lock")
def api_auth_lock():
    lock_vault()
    clear_rpc_in_memory()
    return {
        "ok": True,
        "initialized": is_vault_initialized(),
        "unlocked": False,
    }


@app.post("/api/auth/change-password")
def api_auth_change_password(req: ChangePasswordRequest):
    try:
        change_vault_password(req.current_password, req.new_password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True}


class NodeConfigRequest(BaseModel):
    local_host: str = "umbrel.local"
    vpn_host: str = ""
    rpc_port: int = 8332
    electrs_port: int = 50001
    rpc_user: str = "umbrel"
    rpc_pass: Optional[str] = None


@app.get("/api/node/config")
def api_get_node_config():
    return get_node_config()


@app.post("/api/node/config")
def api_set_node_config(req: NodeConfigRequest):
    try:
        return update_node_config(
            local_host=req.local_host,
            vpn_host=req.vpn_host,
            rpc_port=req.rpc_port,
            electrs_port=req.electrs_port,
            rpc_user=req.rpc_user,
            rpc_pass=req.rpc_pass,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/node/network")
def api_get_network_mode():
    snap = get_network_snapshot()
    return {
        "mode": snap["mode"],
        "active": snap["active"],
        "host": snap["host"],
        "local_host": snap["local_host"],
        "vpn_host": snap["vpn_host"],
        "epoch": snap["epoch"],
        "needs_setup": snap["needs_setup"],
    }


@app.post("/api/node/network")
def api_set_network_mode(req: NetworkModeRequest):
    mode = (req.mode or "").strip().lower()
    if mode not in ("local", "vpn"):
        raise HTTPException(status_code=400, detail="지원하지 않는 네트워크 모드입니다. (local, vpn)")
    if mode == "vpn" and not get_network_snapshot().get("vpn_host"):
        raise HTTPException(
            status_code=400,
            detail="VPN 호스트가 설정되어 있지 않습니다. 노드 연결 설정에서 VPN 호스트를 먼저 입력하세요.",
        )
    return apply_network_mode(mode=mode, persist=True)


@app.get("/api/node/status")
def api_node_status():
    if not is_vault_unlocked():
        return {
            "locked": True,
            "initialized": is_vault_initialized(),
            "core": {"connected": False, "blocks": 0, "headers": 0, "progress": 0.0, "host": ""},
            "electrs": {"connected": False, "height": 0},
            "fees": {"fast": 12.0, "medium": 6.0, "slow": 2.0, "fallback": True},
            "specs": WALLET_SPECS,
            "network": {"mode": "local", "active": "local", "host": "", "epoch": 0, "needs_setup": False},
        }
    snap = get_network_snapshot()
    snap_host = snap["host"]
    snap_rpc_port = snap["rpc_port"]
    snap_electrs_port = snap["electrs_port"]
    snap_auth = (snap["rpc_user"], snap["rpc_pass"])
    snap_epoch = snap["epoch"]

    net_info = {
        "mode": snap["mode"],
        "active": snap["active"],
        "host": snap_host,
        "local_host": snap["local_host"],
        "vpn_host": snap["vpn_host"],
        "epoch": snap_epoch,
        "needs_setup": snap["needs_setup"],
        "stale": False,
    }
    core_status = {
        "connected": False,
        "chain": "main",
        "blocks": 0,
        "headers": 0,
        "progress": 0.0,
        "host": f"{snap_host}:{snap_rpc_port}",
    }
    try:
        info = rpc_client.call(
            "getblockchaininfo",
            timeout=10.0,
            host_override=snap_host,
            port_override=snap_rpc_port,
            auth_override=snap_auth,
        )
        core_status.update(
            {
                "connected": True,
                "chain": info.get("chain", "main"),
                "blocks": info.get("blocks", 0),
                "headers": info.get("headers", 0),
                "progress": round(float(info.get("verificationprogress", 0.0)) * 100, 2),
                "ibd": bool(info.get("initialblockdownload", False)),
            }
        )
    except Exception as e:
        core_status["error"] = str(e)

    electrs_status = electrs_client.get_status(
        host_override=snap_host,
        port_override=snap_electrs_port,
    )

    fees = {"fast": 12.0, "medium": 6.0, "slow": 2.0, "fallback": False}
    cached_fees = get_cached_fees(snap_host, snap_rpc_port) if core_status["connected"] else None
    if cached_fees is not None:
        fees = cached_fees
    elif core_status["connected"] and snap_epoch == get_network_epoch():
        try:
            f_fast = rpc_client.call(
                "estimatesmartfee", [2], timeout=4.0,
                host_override=snap_host, port_override=snap_rpc_port, auth_override=snap_auth,
            )
            f_med = rpc_client.call(
                "estimatesmartfee", [6], timeout=4.0,
                host_override=snap_host, port_override=snap_rpc_port, auth_override=snap_auth,
            )
            f_slow = rpc_client.call(
                "estimatesmartfee", [24], timeout=4.0,
                host_override=snap_host, port_override=snap_rpc_port, auth_override=snap_auth,
            )
            # BTC/kvB -> sat/vB = * 100,000
            if f_fast.get("feerate"):
                fees["fast"] = max(1.0, round(float(f_fast["feerate"]) * 100_000, 1))
            if f_med.get("feerate"):
                fees["medium"] = max(1.0, round(float(f_med["feerate"]) * 100_000, 1))
            if f_slow.get("feerate"):
                fees["slow"] = max(1.0, round(float(f_slow["feerate"]) * 100_000, 1))
            if not f_med.get("feerate"):
                fees["fallback"] = True
            set_cached_fees(snap_host, snap_rpc_port, fees)
        except Exception:
            fees["fallback"] = True

    net_info["stale"] = snap_epoch != get_network_epoch()
    return {
        "core": core_status,
        "electrs": electrs_status,
        "fees": fees,
        "specs": WALLET_SPECS,
        "network": net_info,
    }


@app.get("/api/wallets")
def api_list_wallets():
    loaded = []
    in_dir = []
    loaded_ok = False
    dir_ok = False
    try:
        loaded = rpc_client.call("listwallets") or []
        loaded_ok = True
    except Exception:
        pass
    try:
        wdir = rpc_client.call("listwalletdir") or {}
        in_dir = [w.get("name") for w in wdir.get("wallets", []) if w.get("name")]
        dir_ok = True
    except Exception:
        pass

    db_meta = get_all_wallets_meta()
    node_set = set(loaded) | set(in_dir)
    node_fully_queried = loaded_ok and dir_ok
    all_names = [
        n for n, m in db_meta.items()
        if int(m.get("deleted") or 0) == 0 and (not node_fully_queried or n in node_set)
    ]

    wallets_out = []

    for wname in all_names:
        is_loaded = wname in loaded
        meta = db_meta.get(wname)

        scanning = None
        if is_loaded:
            try:
                winfo = rpc_client.call("getwalletinfo", wallet=wname, timeout=4.0)
                if winfo.get("scanning"):
                    scanning = winfo["scanning"]
            except Exception:
                pass

        try:
            descs = json.loads((meta or {}).get("descriptors_json") or "[]")
        except Exception:
            descs = []

        wallets_out.append(
            {
                "name": wname,
                "display_name": (meta or {}).get("display_name") or wname,
                "loaded": is_loaded,
                "script_type": (meta or {}).get("script_type", "bip84_native_segwit"),
                "address_type": (meta or {}).get("address_type", "bech32"),
                "label_badge": (meta or {}).get("label_badge", "BIP84 Native SegWit"),
                "mfp": extract_mfp_from_descriptors(descs),
                "sort_order": int((meta or {}).get("sort_order") or 0),
                "created_at": int((meta or {}).get("created_at") or 0),
                "is_multisig": bool((meta or {}).get("is_multisig", 0)),
                "m_required": (meta or {}).get("m_required", 1),
                "n_total": (meta or {}).get("n_total", 1),
                "scanning": scanning,
            }
        )

    wallets_out.sort(key=lambda w: (w["sort_order"], w["created_at"], w["name"]))
    visible_names = [w["name"] for w in wallets_out]
    active_default = visible_names[0] if visible_names else ""
    return {"wallets": wallets_out, "default_wallet": active_default}


@app.post("/api/wallets/select")
def api_select_wallet(req: SelectWalletRequest):
    meta = ensure_wallet_loaded_and_registered(req.name)
    scanning = None
    try:
        winfo = rpc_client.call("getwalletinfo", wallet=req.name, timeout=5.0)
        if winfo.get("scanning"):
            scanning = winfo["scanning"]
    except Exception:
        pass
    return {"wallet": meta, "scanning": scanning}


@app.post("/api/wallets/{wallet}/rename")
def api_rename_wallet(wallet: str, req: RenameWalletRequest):
    ensure_wallet_loaded_and_registered(wallet)
    new_name = req.display_name.strip()
    if not new_name:
        raise HTTPException(status_code=400, detail="지갑 이름을 입력하세요.")
    rename_wallet_display(wallet, new_name)
    return {"ok": True, "wallet": get_wallet_meta(wallet)}


@app.post("/api/wallets/reorder")
def api_reorder_wallets(req: ReorderWalletsRequest):
    save_wallet_order(req.order)
    return {"ok": True}


@app.delete("/api/wallets/{wallet}")
def api_delete_wallet(wallet: str):
    mark_wallet_deleted(wallet)
    try:
        rpc_client.call("unloadwallet", [wallet, False], timeout=5.0)
    except Exception:
        pass
    return {"ok": True, "deleted": wallet}


@app.get("/api/wallets/{wallet}/export-descriptor")
def api_export_wallet_descriptor(wallet: str):
    meta = ensure_wallet_loaded_and_registered(wallet)
    try:
        res = rpc_client.call("listdescriptors", [], wallet=wallet)
    except BitcoinRPCError as e:
        raise HTTPException(status_code=400, detail=f"디스크립터 조회 실패: {e}")

    descs = res.get("descriptors", [])
    recv_desc = next((d.get("desc", "") for d in descs if not d.get("internal")), "")
    if not recv_desc and descs:
        recv_desc = descs[0].get("desc", "")

    multipath_desc = recv_desc
    if recv_desc and "/0/*" in recv_desc:
        candidate = recv_desc.split("#")[0].replace("/0/*", "/<0;1>/*")
        try:
            d_info = rpc_client.call("getdescriptorinfo", [candidate])
            csum = d_info.get("checksum")
            multipath_desc = f"{candidate}#{csum}" if csum else (d_info.get("descriptor") or candidate)
        except Exception:
            multipath_desc = candidate

    qr_payload = multipath_desc or recv_desc
    qr_static = make_qr_data_url(qr_payload).get("data_url") if qr_payload else None

    def _pack_frames(raw_frames: List[str]) -> List[Dict[str, Any]]:
        out = []
        total = len(raw_frames)
        for idx, f_text in enumerate(raw_frames):
            out.append(
                {
                    "index": idx + 1,
                    "total": total,
                    "text": f_text,
                    "qr_data_url": make_qr_data_url(f_text).get("data_url"),
                }
            )
        return out

    ur_frames = _pack_frames(encode_text_to_ur_frames(qr_payload, max_fragment_len=80)) if qr_payload else []
    ur_account_frames: List[Dict[str, Any]] = []
    ur_output_frames: List[Dict[str, Any]] = []
    bsms_text = ""
    qr_bsms = None
    ur_bsms_frames: List[Dict[str, Any]] = []
    coconut_json = None
    qr_coconut = None
    if recv_desc:
        try:
            coconut_json = build_coconut_vault_multisig_json(recv_desc, meta.get("display_name") or wallet)
            if coconut_json:
                qr_coconut = make_qr_data_url(coconut_json).get("data_url")
        except Exception:
            pass
        try:
            ur_account_frames = _pack_frames(
                encode_descriptor_to_ur_frames(recv_desc, ur_kind="crypto-account", max_fragment_len=80)
            )
        except Exception:
            pass
        try:
            ur_output_frames = _pack_frames(
                encode_descriptor_to_ur_frames(recv_desc, ur_kind="crypto-output", max_fragment_len=80)
            )
        except Exception:
            pass
        if "/0/*" in recv_desc:
            try:
                first_addr_list = rpc_client.call("deriveaddresses", [recv_desc, [0, 0]])
                first_addr = first_addr_list[0] if first_addr_list else ""
                bsms_desc = recv_desc.split("#")[0].replace("/0/*", "/**")
                if first_addr:
                    bsms_text = f"BSMS 1.0\n{bsms_desc}\n/0/*,/1/*\n{first_addr}"
                    qr_bsms = make_qr_data_url(bsms_text).get("data_url")
                    ur_bsms_frames = _pack_frames(encode_text_to_ur_frames(bsms_text, max_fragment_len=80))
            except Exception:
                pass

    return {
        "wallet": wallet,
        "display_name": meta.get("display_name") or wallet,
        "script_type": meta.get("script_type", ""),
        "address_type": meta.get("address_type", ""),
        "mfp": meta.get("mfp") or extract_mfp_from_descriptors([d.get("desc", "") for d in descs]),
        "descriptors": descs,
        "receive_descriptor": recv_desc,
        "multipath_descriptor": multipath_desc,
        "bsms": bsms_text,
        "coconut_json": coconut_json,
        "qr_static": qr_static,
        "qr_bsms": qr_bsms,
        "qr_coconut": qr_coconut,
        "ur_frames": ur_frames,
        "ur_account_frames": ur_account_frames,
        "ur_output_frames": ur_output_frames,
        "ur_bsms_frames": ur_bsms_frames,
    }


@app.post("/api/wallets/{wallet}/rescan")
def api_rescan_wallet(wallet: str, req: RescanWalletRequest):
    ensure_wallet_loaded_and_registered(wallet)
    info = rpc_client.call("getwalletinfo", [], wallet=wallet)
    if info.get("scanning"):
        raise HTTPException(status_code=409, detail="이미 블록체인 스캔이 진행 중입니다.")

    start_h = max(0, int(req.start_height))
    probe_info: Dict[str, Any] = {"optimized": False}
    if req.optimize:
        try:
            descs = json.loads((get_wallet_meta(wallet) or {}).get("descriptors_json") or "[]")
        except Exception:
            descs = []
        if not descs:
            try:
                ld = rpc_client.call("listdescriptors", [], wallet=wallet, timeout=10.0) or {}
                descs = [d.get("desc", "") for d in ld.get("descriptors", []) if d.get("desc")]
            except Exception:
                descs = []
        probe = find_first_use_height(descs)
        if probe.get("ok"):
            if probe["height"] is None:
                return {
                    "ok": True, "wallet": wallet, "start_height": None, "skipped": True,
                    "reason": "no_history", "optimized": True,
                }
            probe_info = {"optimized": start_h < probe["height"], "first_use_height": probe["height"]}
            start_h = max(start_h, int(probe["height"]))

    def _bg_rescan():
        try:
            rpc_client.call("rescanblockchain", [start_h], wallet=wallet, timeout=3600.0)
        except Exception as e:
            print(f"[rescanblockchain:{wallet}] error: {e}")
        finally:
            bump_meta_version()

    threading.Thread(target=_bg_rescan, daemon=True).start()
    return {"ok": True, "wallet": wallet, "start_height": start_h, "skipped": False, **probe_info}


@app.post("/api/wallets/validate-key")
def api_validate_key(req: ValidateKeyRequest):
    key = req.key.strip()
    if not key:
        return {"valid": False, "warning": "확장 공개키를 입력하세요."}
    try:
        xpub, prefix = convert_to_xpub(key)
    except ValueError as e:
        return {"valid": False, "warning": str(e)}

    if req.script_type == "auto":
        detected = infer_script_type_from_key(prefix, req.derivation_path, req.signer_count)
        d_spec = WALLET_SPECS[detected]
        return {
            "valid": True,
            "original_prefix": prefix,
            "converted_xpub": xpub,
            "prefix_matched": True,
            "detected_script_type": detected,
            "detected_label": d_spec["label"],
            "is_multisig": bool(d_spec["is_multisig"]),
            "warning": None,
        }

    spec = WALLET_SPECS.get(req.script_type)
    if not spec:
        raise HTTPException(status_code=400, detail="알 수 없는 지갑 유형입니다.")

    allowed = spec["allowed_prefixes"]
    warning = None
    if prefix not in allowed:
        warning = (
            f"접두사 주의: 선택한 '{spec['label']}' 지갑의 권장 접두사는 {', '.join(allowed)} 입니다 "
            f"(입력됨: {prefix}). 등록 시 SLIP-132를 통해 xpub으로 자동 변환됩니다."
        )
    return {
        "valid": True,
        "original_prefix": prefix,
        "converted_xpub": xpub,
        "prefix_matched": prefix in allowed,
        "warning": warning,
    }


@app.post("/api/wallets/create")
def api_create_wallet(req: CreateWalletRequest):
    display_name = req.name.strip()
    if not display_name or len(display_name) > 60:
        raise HTTPException(
            status_code=400,
            detail="지갑 이름을 입력하세요 (1~60자).",
        )

    # Reject any accidental private keys
    raw_joined = " ".join(
        [s.key for s in req.signers] + [req.receive_descriptor, req.change_descriptor, req.multipath_descriptor]
    )
    if any(priv in raw_joined for priv in ("xprv", "yprv", "zprv", "Yprv", "Zprv", "tprv", "uprv", "vprv", "Uprv", "Vprv")):
        raise HTTPException(
            status_code=400,
            detail="보안 경고: 개인키(xprv/zprv 등)는 절대 입력할 수 없습니다. 워치온리 공개키만 허용됩니다.",
        )

    # Determine timestamp
    if req.scan_mode == "now":
        scan_ts: Any = "now"
    elif req.scan_mode == "zero":
        scan_ts = 0
    else:
        scan_ts = max(0, int(req.scan_timestamp))

    resolved_script_type = req.script_type
    if resolved_script_type == "auto":
        if not req.signers:
            raise HTTPException(status_code=400, detail="최소 1개 이상의 확장 공개키를 입력해야 합니다.")
        try:
            _, first_prefix = convert_to_xpub(req.signers[0].key)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"공개키 오류: {e}")
        resolved_script_type = infer_script_type_from_key(
            first_prefix, req.signers[0].derivation_path, len(req.signers)
        )

    spec = WALLET_SPECS.get(resolved_script_type, WALLET_SPECS["bip84_native_segwit"])
    address_type = spec["address_type"]
    label_badge = spec["badge"]
    is_multisig = bool(spec["is_multisig"])
    m_req = 1
    n_tot = 1

    if req.mode == "easy":
        if not req.signers:
            raise HTTPException(status_code=400, detail="최소 1개 이상의 확장 공개키를 입력해야 합니다.")

        formatted_keys_0 = []
        formatted_keys_1 = []
        converted_xpubs = []
        for idx, signer in enumerate(req.signers, start=1):
            try:
                xpub, _prefix = convert_to_xpub(signer.key)
                converted_xpubs.append(xpub)
                fk = format_origin_and_key(xpub, signer.fingerprint, signer.derivation_path)
                formatted_keys_0.append(f"{fk}/0/*")
                formatted_keys_1.append(f"{fk}/1/*")
            except ValueError as e:
                raise HTTPException(status_code=400, detail=f"서명자 #{idx} 키 오류: {e}")

        if not is_multisig:
            fk = format_origin_and_key(
                convert_to_xpub(req.signers[0].key)[0],
                req.signers[0].fingerprint,
                req.signers[0].derivation_path,
            )
            raw_recv_desc = spec["template_recv"].format(key=fk)
            raw_change_desc = spec["template_change"].format(key=fk)
        else:
            n_tot = len(req.signers)
            m_req = int(req.m_required)
            max_n = 15 if resolved_script_type == "legacy_p2sh_multisig" else 20
            if n_tot < 2 or n_tot > max_n or m_req < 1 or m_req > n_tot:
                raise HTTPException(
                    status_code=400,
                    detail=f"다중서명 M-of-N 설정이 올바르지 않습니다 ({m_req}-of-{n_tot}, 최대 {max_n}명).",
                )
            if len(set(converted_xpubs)) != len(converted_xpubs):
                raise HTTPException(
                    status_code=400,
                    detail="동일한 서명자 확장 공개키가 중복 입력되었습니다.",
                )
            raw_recv_desc = spec["template_recv"].format(m=m_req, keys_0=",".join(formatted_keys_0))
            raw_change_desc = spec["template_change"].format(m=m_req, keys_1=",".join(formatted_keys_1))
            label_badge = f"{m_req}-of-{n_tot} {spec['badge'].replace(' Multisig', '')} Multisig"
    else:
        # Advanced mode: direct descriptors or multipath <0;1>/*
        mp = req.multipath_descriptor.strip()
        if mp:
            mp_clean = mp.split("#")[0]
            if "<0;1>" in mp_clean:
                raw_recv_desc = mp_clean.replace("<0;1>", "0")
                raw_change_desc = mp_clean.replace("<0;1>", "1")
            else:
                raise HTTPException(
                    status_code=400,
                    detail="멀티패스 디스크립터에는 '<0;1>/*' 경로가 포함되어야 합니다.",
                )
        else:
            raw_recv_desc = req.receive_descriptor.strip().split("#")[0]
            raw_change_desc = req.change_descriptor.strip().split("#")[0]
            if not raw_recv_desc:
                raise HTTPException(status_code=400, detail="입금 디스크립터(/0/*)를 입력해야 합니다.")
            if not raw_change_desc:
                raw_change_desc = raw_recv_desc.replace("/0/*", "/1/*")

        try:
            raw_recv_desc = re.sub(
                r"\b([yzYZuvUV]pub[1-9A-HJ-NP-Za-km-z]{60,})\b",
                lambda m: convert_to_xpub(m.group(1))[0],
                raw_recv_desc,
            )
            raw_change_desc = re.sub(
                r"\b([yzYZuvUV]pub[1-9A-HJ-NP-Za-km-z]{60,})\b",
                lambda m: convert_to_xpub(m.group(1))[0],
                raw_change_desc,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"디스크립터 확장 공개키 오류: {e}")

    # Compute checksums via getdescriptorinfo
    try:
        recv_info = rpc_client.call("getdescriptorinfo", [raw_recv_desc])
        change_info = rpc_client.call("getdescriptorinfo", [raw_change_desc])
        checked_recv = recv_info["descriptor"]
        checked_change = change_info["descriptor"]
    except BitcoinRPCError as e:
        raise HTTPException(status_code=400, detail=f"디스크립터 검증 실패 (getdescriptorinfo): {e}")

    # Deterministic node wallet name from receive descriptor to prevent duplicate folders or hijacking
    wname = f"vault_{hashlib.sha256(checked_recv.encode('utf-8')).hexdigest()[:12]}"

    # Create or load Watch-Only wallet (disable_private_keys=True, blank=True, descriptors=True)
    wallet_already_existed = False
    try:
        rpc_client.call(
            "createwallet",
            [wname, True, True, "", False, True],
            timeout=15.0,
        )
    except BitcoinRPCError as e:
        msg = str(e).lower()
        if "already exists" in msg or "database already exists" in msg:
            wallet_already_existed = True
            try:
                loaded = rpc_client.call("listwallets") or []
                if wname not in loaded:
                    rpc_client.call("loadwallet", [wname])
            except Exception:
                pass
        else:
            raise HTTPException(status_code=400, detail=f"워치온리 지갑 생성 실패: {e}")

    if wallet_already_existed:
        try:
            winfo = rpc_client.call("getwalletinfo", wallet=wname, timeout=5.0) or {}
            if winfo.get("private_keys_enabled", False):
                raise HTTPException(
                    status_code=400,
                    detail="보안 경고: 개인키가 활성화된 지갑에는 연결할 수 없습니다.",
                )
        except HTTPException:
            raise
        except Exception:
            pass

    # Check if the existing node wallet already contains the exact same descriptors (multi-PC attach without rescan)
    attached_existing = False
    if wallet_already_existed:
        try:
            existing_res = rpc_client.call("listdescriptors", [], wallet=wname, timeout=10.0) or {}
            existing_descs = {
                d.get("desc", "").split("#")[0]
                for d in existing_res.get("descriptors", [])
                if d.get("desc")
            }
            if (
                checked_recv.split("#")[0] in existing_descs
                and checked_change.split("#")[0] in existing_descs
            ):
                attached_existing = True
        except Exception:
            pass

    # Historical scan: start from the wallet's first on-chain use (Electrs) instead of genesis/user timestamp
    scan_probe: Dict[str, Any] = {"optimized": False}
    if not attached_existing:
        scan_ts, scan_probe = optimize_import_timestamp(scan_ts, [checked_recv, checked_change])

    recv_entry: Dict[str, Any] = {
        "desc": checked_recv,
        "timestamp": scan_ts,
        "active": True,
        "internal": False,
    }
    if recv_info.get("isrange", True):
        recv_entry["range"] = [0, 1000]

    change_entry: Dict[str, Any] = {
        "desc": checked_change,
        "timestamp": scan_ts,
        "active": True,
        "internal": True,
    }
    if change_info.get("isrange", True):
        change_entry["range"] = [0, 1000]

    import_payload = [recv_entry, change_entry]

    # Save metadata first
    upsert_wallet_meta(
        name=wname,
        script_type=resolved_script_type,
        address_type=address_type,
        label_badge=label_badge,
        is_multisig=is_multisig,
        m_required=m_req,
        n_total=n_tot,
        descriptors=[checked_recv, checked_change],
    )
    rename_wallet_display(wname, display_name)

    if attached_existing:
        if req.mode != "easy":
            try:
                det = rpc_client.detect_wallet_meta_from_node(wname)
                upsert_wallet_meta(
                    name=wname,
                    script_type=det["script_type"],
                    address_type=det["address_type"],
                    label_badge=det["label_badge"],
                    is_multisig=det["is_multisig"],
                    m_required=det["m_required"],
                    n_total=det["n_total"],
                    descriptors=[checked_recv, checked_change],
                )
            except Exception:
                pass
        # If previously imported with "now" (txcount==0) and user requests historical scan, rescan from first use / user timestamp
        attach_scanning = False
        attach_probe: Dict[str, Any] = {"optimized": False}
        if scan_ts != "now":
            try:
                winfo_att = rpc_client.call("getwalletinfo", wallet=wname, timeout=5.0) or {}
                if not winfo_att.get("scanning") and int(winfo_att.get("txcount") or 0) == 0:
                    user_min_h = timestamp_to_height(int(scan_ts)) if isinstance(scan_ts, int) and scan_ts > 0 else 0
                    probe = find_first_use_height([checked_recv, checked_change])
                    if probe.get("ok"):
                        if probe["height"] is None:
                            attach_probe = {"optimized": True, "first_use_height": None}
                        else:
                            start_h = max(user_min_h, int(probe["height"]))
                            attach_probe = {"optimized": True, "first_use_height": start_h}
                            attach_scanning = True

                            def _bg_attach_rescan(h=start_h):
                                try:
                                    rpc_client.call("rescanblockchain", [h], wallet=wname, timeout=3600.0)
                                except Exception as e:
                                    print(f"[rescanblockchain:{wname}] attach error: {e}")
                                finally:
                                    bump_meta_version()

                            threading.Thread(target=_bg_attach_rescan, daemon=True).start()
                    else:
                        attach_scanning = True

                        def _bg_attach_rescan_full(h=user_min_h):
                            try:
                                rpc_client.call("rescanblockchain", [h], wallet=wname, timeout=3600.0)
                            except Exception as e:
                                print(f"[rescanblockchain:{wname}] attach error: {e}")
                            finally:
                                bump_meta_version()

                        threading.Thread(target=_bg_attach_rescan_full, daemon=True).start()
            except Exception:
                pass
        return {
            "wallet": get_wallet_meta(wname),
            "receive_descriptor": checked_recv,
            "change_descriptor": checked_change,
            "attached_existing": True,
            "scanning_in_background": attach_scanning,
            "import_result": None,
            "scan_optimization": attach_probe,
        }

    # If scan_ts == "now", import synchronously; if historical scan (0 or timestamp), run in background thread if it takes > 3s
    state_lock = threading.Lock()
    import_result_holder: Dict[str, Any] = {"done": False, "error": None, "result": None, "caller_returned": False}

    def _run_import():
        try:
            res = rpc_client.call("importdescriptors", [import_payload], wallet=wname, timeout=300.0)
            import_result_holder["result"] = res
            if isinstance(res, list):
                failed = [item for item in res if isinstance(item, dict) and not item.get("success", False)]
                if failed:
                    err_msgs = [
                        (f.get("error") or {}).get("message") or str(f.get("error") or "importdescriptors failed")
                        for f in failed
                    ]
                    import_result_holder["error"] = "; ".join(err_msgs)
                    return
            # Refresh detected metadata if advanced mode
            if req.mode != "easy":
                det = rpc_client.detect_wallet_meta_from_node(wname)
                upsert_wallet_meta(
                    name=wname,
                    script_type=det["script_type"],
                    address_type=det["address_type"],
                    label_badge=det["label_badge"],
                    is_multisig=det["is_multisig"],
                    m_required=det["m_required"],
                    n_total=det["n_total"],
                    descriptors=[checked_recv, checked_change],
                )
        except Exception as err:
            import_result_holder["error"] = str(err)
        finally:
            with state_lock:
                import_result_holder["done"] = True
                if import_result_holder["error"] and import_result_holder["caller_returned"]:
                    print(f"[importdescriptors:{wname}] background error: {import_result_holder['error']}")
                    mark_wallet_deleted(wname)
            bump_meta_version()

    t = threading.Thread(target=_run_import, daemon=True)
    t.start()
    t.join(timeout=3.5)

    with state_lock:
        done_now = import_result_holder["done"]
        err_now = import_result_holder["error"]
        if not done_now:
            import_result_holder["caller_returned"] = True

    if done_now and err_now:
        mark_wallet_deleted(wname)
        raise HTTPException(status_code=400, detail=f"디스크립터 등록 실패: {err_now}")

    return {
        "wallet": get_wallet_meta(wname),
        "receive_descriptor": checked_recv,
        "change_descriptor": checked_change,
        "attached_existing": False,
        "scanning_in_background": not done_now,
        "import_result": import_result_holder["result"],
        "scan_optimization": scan_probe,
    }


@app.get("/api/wallets/{wallet}/status")
def api_wallet_status(wallet: str):
    meta = ensure_wallet_loaded_and_registered(wallet)
    try:
        winfo = rpc_client.call("getwalletinfo", wallet=wallet, timeout=6.0)
    except BitcoinRPCError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return {
        "wallet": meta,
        "scanning": winfo.get("scanning"),
        "txcount": winfo.get("txcount", 0),
    }


@app.get("/api/wallets/{wallet}/overview")
def api_wallet_overview(wallet: str):
    ensure_wallet_loaded_and_registered(wallet)
    return cached_wallet_response(wallet, "overview", (), lambda: _build_wallet_overview(wallet))


def _portfolio_row_from_node(wallet: str) -> Tuple[int, int, int]:
    """(trusted_sats, pending_sats, utxo_count) for a non-active wallet. Raises on RPC error (never cached)."""
    b_all = rpc_client.call("getbalances", wallet=wallet, timeout=4.0)
    m = b_all.get("mine", b_all.get("watchonly", {}))
    w_utxos = rpc_client.call("listunspent", [0, 9999999], wallet=wallet, timeout=4.0) or []
    w_locked = rpc_client.call("listlockunspent", [], wallet=wallet, timeout=4.0) or []
    return (
        sats_from_btc(float(m.get("trusted", 0.0))),
        sats_from_btc(float(m.get("untrusted_pending", 0.0))),
        len(w_utxos) + len(w_locked),
    )


def _build_wallet_overview(wallet: str):
    meta = ensure_wallet_loaded_and_registered(wallet)
    try:
        balances_all = rpc_client.call("getbalances", wallet=wallet)
        mine = balances_all.get("mine", balances_all.get("watchonly", {}))
        if not mine and "watchonly" in balances_all:
            mine = balances_all["watchonly"]
        trusted_btc = float(mine.get("trusted", 0.0))
        pending_btc = float(mine.get("untrusted_pending", 0.0))
        immature_btc = float(mine.get("immature", 0.0))
    except BitcoinRPCError as e:
        raise HTTPException(status_code=502, detail=str(e))

    scanning = None
    try:
        winfo = rpc_client.call("getwalletinfo", wallet=wallet, timeout=5.0)
        if winfo.get("scanning"):
            scanning = winfo["scanning"]
    except Exception:
        pass

    live_utxos = get_all_wallet_utxos(wallet)
    decoded_txs = collect_wallet_decoded_txs(wallet, limit=40)
    sync_and_propagate_labels(wallet, decoded_txs, live_utxos)

    utxo_meta_map = get_utxo_meta_map(wallet)
    tx_meta_map = get_tx_meta_map(wallet)

    # Calculate source tag distribution across current UTXOs
    tag_totals_sats = {"KYC": 0, "Non-KYC": 0, "P2P": 0, "Mining": 0, "Mixed": 0, "Unknown": 0}
    tag_counts = {"KYC": 0, "Non-KYC": 0, "P2P": 0, "Mining": 0, "Mixed": 0, "Unknown": 0}
    total_utxo_sats = 0
    frozen_sats = 0
    frozen_count = 0

    for u in live_utxos:
        op = f"{u['txid']}:{u['vout']}"
        sats = sats_from_btc(u.get("amount", 0.0))
        um = utxo_meta_map.get(op, {})
        tag = um.get("source_tag", "Unknown")
        if um.get("is_mixed") or tag == "Mixed":
            tag = "Mixed"
        elif tag not in tag_totals_sats:
            tag = "Unknown"
        tag_totals_sats[tag] += sats
        tag_counts[tag] += 1
        total_utxo_sats += sats
        if um.get("frozen") or u.get("is_locked_core"):
            frozen_sats += sats
            frozen_count += 1

    distribution = []
    for t_name in ["Non-KYC", "KYC", "P2P", "Mining", "Mixed", "Unknown"]:
        s_val = tag_totals_sats[t_name]
        pct = round((s_val / total_utxo_sats) * 100, 1) if total_utxo_sats > 0 else 0.0
        distribution.append(
            {
                "tag": t_name,
                "sats": s_val,
                "btc": btc_from_sats(s_val),
                "count": tag_counts[t_name],
                "percent": pct,
            }
        )

    # Recent 5 transactions
    raw_txs = rpc_client.call("listtransactions", ["*", 25, 0, True], wallet=wallet) or []
    recent_txs = _format_transactions_list(wallet, raw_txs, utxo_meta_map, tx_meta_map)[:5]

    # Build All-Wallet Portfolio Summary Table
    db_meta = get_all_wallets_meta()
    total_all_sats = 0
    counted_wallets = 0
    node_queried = False
    try:
        loaded_list = rpc_client.call("listwallets") or []
        node_queried = True
    except Exception:
        loaded_list = [wallet]
    try:
        wdir = rpc_client.call("listwalletdir") or {}
        dir_names = [w.get("name") for w in wdir.get("wallets", []) if w.get("name")]
        node_queried = True
    except Exception:
        dir_names = []

    node_set = set(loaded_list) | set(dir_names)
    all_visible = [
        n for n, wm in db_meta.items()
        if int(wm.get("deleted") or 0) == 0 and (not node_queried or n in node_set)
    ]

    portfolio = []
    for lw in all_visible:
        wm = db_meta.get(lw)
        is_loaded = lw in loaded_list

        try:
            descs = json.loads((wm or {}).get("descriptors_json") or "[]")
        except Exception:
            descs = []

        w_trusted_sats = 0
        w_pending_sats = 0
        w_utxo_count = 0
        w_scanning = None

        if lw == wallet:
            w_trusted_sats = sats_from_btc(trusted_btc)
            w_pending_sats = sats_from_btc(pending_btc)
            w_utxo_count = len(live_utxos)
            w_scanning = scanning
        elif is_loaded:
            winfo_lw: Optional[Dict[str, Any]] = None
            try:
                winfo_lw = rpc_client.call("getwalletinfo", wallet=lw, timeout=4.0) or {}
                w_scanning = winfo_lw.get("scanning")
            except Exception:
                pass
            # Re-query balances/UTXO count only when this wallet's fingerprint changed
            try:
                row = cached_wallet_response(
                    lw, "portfolio_row", (), lambda lw=lw: _portfolio_row_from_node(lw), winfo=winfo_lw
                ) if winfo_lw is not None else _portfolio_row_from_node(lw)
                w_trusted_sats, w_pending_sats, w_utxo_count = row
            except Exception:
                pass

        total_all_sats += w_trusted_sats
        counted_wallets += 1
        portfolio.append(
            {
                "name": lw,
                "display_name": (wm or {}).get("display_name") or lw,
                "label_badge": (wm or {}).get("label_badge", "BIP84 Native SegWit"),
                "mfp": extract_mfp_from_descriptors(descs),
                "loaded": is_loaded,
                "trusted_sats": w_trusted_sats,
                "trusted_btc": btc_from_sats(w_trusted_sats),
                "pending_sats": w_pending_sats,
                "utxo_count": w_utxo_count,
                "scanning": w_scanning,
                "sort_order": int((wm or {}).get("sort_order") or 0),
                "created_at": int((wm or {}).get("created_at") or 0),
            }
        )

    portfolio.sort(key=lambda w: (w["sort_order"], w["created_at"], w["name"]))
    for pw in portfolio:
        pw["percent"] = round((pw["trusted_sats"] / total_all_sats) * 100, 1) if total_all_sats > 0 else 0.0

    return {
        "wallet": meta,
        "scanning": scanning,
        "total_all_wallets": {
            "trusted_sats": total_all_sats,
            "trusted_btc": btc_from_sats(total_all_sats),
            "wallet_count": counted_wallets,
        },
        "portfolio": portfolio,
        "balances": {
            "trusted_btc": trusted_btc,
            "trusted_sats": sats_from_btc(trusted_btc),
            "pending_btc": pending_btc,
            "pending_sats": sats_from_btc(pending_btc),
            "immature_btc": immature_btc,
            "immature_sats": sats_from_btc(immature_btc),
            "frozen_sats": frozen_sats,
            "frozen_count": frozen_count,
            "utxo_count": len(live_utxos),
        },
        "distribution": distribution,
        "recent_transactions": recent_txs,
    }


def _format_transactions_list(
    wallet: str,
    raw_txs: List[Dict[str, Any]],
    utxo_meta_map: Dict[str, Dict[str, Any]],
    tx_meta_map: Dict[str, Dict[str, Any]],
    tip_height: int = 0,
    decoded_txs: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    addr_map = get_address_meta_map(wallet)
    grouped: Dict[str, Dict[str, Any]] = {}

    for item in raw_txs:
        txid = item.get("txid")
        if not txid:
            continue
        cat = item.get("category", "receive")
        if cat == "orphan":
            continue
        amt_sats = sats_from_btc(item.get("amount", 0.0))
        fee_sats = abs(sats_from_btc(item.get("fee", 0.0))) if item.get("fee") is not None else 0
        vout = item.get("vout", 0)
        addr = item.get("address", "")
        ts = item.get("time") or item.get("blocktime") or 0
        confs = item.get("confirmations", 0)

        if txid not in grouped:
            grouped[txid] = {
                "txid": txid,
                "net_sats": 0,
                "send_sats": 0,
                "recv_sats": 0,
                "fee_sats": fee_sats,
                "confirmations": confs,
                "timestamp": ts,
                "addresses": [],
                "categories": set(),
                "outpoints": [],
            }
        g = grouped[txid]
        g["net_sats"] += amt_sats
        if amt_sats < 0:
            g["send_sats"] += abs(amt_sats)
        elif amt_sats > 0:
            g["recv_sats"] += amt_sats
        if fee_sats > g["fee_sats"]:
            g["fee_sats"] = fee_sats
        g["confirmations"] = max(g["confirmations"], confs) if confs >= 0 else confs
        if ts and (not g["timestamp"] or ts < g["timestamp"]):
            g["timestamp"] = ts
        if addr and addr not in g["addresses"]:
            g["addresses"].append(addr)
        g["categories"].add(cat)
        g["outpoints"].append(f"{txid}:{vout}")

    out_list = []
    for txid, g in grouped.items():
        tm = tx_meta_map.get(txid, {})
        tag = tm.get("source_tag", "Unknown")
        is_mixed = bool(tm.get("is_mixed", 0))
        memo = tm.get("memo", "")

        # Check outpoint tags or address tags if tx tag is Unknown
        if tag == "Unknown":
            for op in g["outpoints"]:
                um = utxo_meta_map.get(op)
                if um and um.get("source_tag", "Unknown") != "Unknown":
                    tag = um["source_tag"]
                    is_mixed = is_mixed or bool(um.get("is_mixed", 0))
                    if not memo and um.get("memo"):
                        memo = um["memo"]
                    break
        if tag == "Unknown":
            for addr in g["addresses"]:
                am = addr_map.get(addr)
                if am and am.get("source_tag", "Unknown") != "Unknown":
                    tag = am["source_tag"]
                    if not memo and am.get("memo"):
                        memo = am["memo"]
                    break

        is_self = ("send" in g["categories"] and "receive" in g["categories"]) or (
            g["net_sats"] == 0 and g["fee_sats"] > 0
        )
        if is_self:
            direction = "self"
            display_abs_sats = g["send_sats"] or g["recv_sats"]
        elif g["net_sats"] < 0 or "send" in g["categories"]:
            direction = "send"
            display_abs_sats = abs(g["net_sats"])
        else:
            direction = "receive"
            display_abs_sats = abs(g["net_sats"])

        confs_val = g["confirmations"]
        blk_height = (tip_height - confs_val + 1) if (tip_height > 0 and confs_val >= 1) else None
        self_info = None
        if direction == "self" and decoded_txs and txid in decoded_txs:
            dec = decoded_txs[txid]
            vin_cnt = len(dec.get("vin", []))
            vout_cnt = len(dec.get("vout", []))
            subtype = "내부"
            dests = []
            ext_out_sats = 0
            for vo in dec.get("vout", []):
                spk = vo.get("scriptPubKey", {})
                v_addr = spk.get("address") or (spk.get("addresses") or [""])[0]
                v_sats = sats_from_btc(vo.get("value", 0.0))
                if v_addr:
                    v_cls = classify_wallet_address(wallet, v_addr, addr_map)
                    if v_cls["is_mine"]:
                        dests.append(
                            {
                                "address": v_addr,
                                "index": v_cls.get("derivation_index"),
                                "is_change": v_cls["is_change"],
                                "sats": v_sats,
                            }
                        )
                    else:
                        ext_out_sats += v_sats
            self_info = {
                "subtype": subtype,
                "vin_count": vin_cnt,
                "vout_count": vout_cnt,
                "dests": dests[:6],
                "external_out_sats": ext_out_sats,
            }
            if dests:
                display_abs_sats = sum(d["sats"] for d in dests)

        out_list.append(
            {
                "txid": txid,
                "direction": direction,
                "self_info": self_info,
                "net_sats": g["net_sats"] - (g["fee_sats"] if direction in ("send", "self") else 0),
                "net_btc": btc_from_sats(g["net_sats"] - (g["fee_sats"] if direction in ("send", "self") else 0)),
                "abs_sats": display_abs_sats,
                "abs_btc": btc_from_sats(display_abs_sats),
                "fee_sats": g["fee_sats"],
                "total_spent_sats": (display_abs_sats + g["fee_sats"]) if direction == "send" else g["fee_sats"],
                "confirmations": confs_val,
                "block_height": blk_height,
                "timestamp": g["timestamp"],
                "primary_address": g["addresses"][0] if g["addresses"] else "",
                "addresses": g["addresses"],
                "source_tag": "Mixed" if is_mixed else tag,
                "is_mixed": is_mixed or (tag == "Mixed"),
                "memo": memo,
            }
        )

    out_list.sort(key=lambda x: (x["timestamp"] or 0, x["txid"]), reverse=True)
    return out_list


@app.get("/api/wallets/{wallet}/transactions")
def api_wallet_transactions(wallet: str):
    ensure_wallet_loaded_and_registered(wallet)
    return cached_wallet_response(wallet, "transactions", (), lambda: _build_wallet_transactions(wallet))


def _build_wallet_transactions(wallet: str):
    live_utxos = get_all_wallet_utxos(wallet)
    decoded_txs = collect_wallet_decoded_txs(wallet, limit=80)
    sync_and_propagate_labels(wallet, decoded_txs, live_utxos)

    raw_txs = rpc_client.call("listtransactions", ["*", 200, 0, True], wallet=wallet) or []
    utxo_meta_map = get_utxo_meta_map(wallet)
    tx_meta_map = get_tx_meta_map(wallet)
    try:
        tip_height = int(rpc_client.call("getblockcount") or 0)
    except Exception:
        tip_height = 0
    tx_list = _format_transactions_list(
        wallet, raw_txs, utxo_meta_map, tx_meta_map, tip_height=tip_height, decoded_txs=decoded_txs
    )
    return {"transactions": tx_list}


@app.get("/api/wallets/{wallet}/transactions/{txid}")
def api_transaction_detail(wallet: str, txid: str):
    ensure_wallet_loaded_and_registered(wallet)
    try:
        dec = electrs_client.get_decoded_tx(txid, rpc_client, wallet=wallet)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"트랜잭션 상세 조회 실패 ({txid}): {e}")

    addr_map = get_address_meta_map(wallet)
    utxo_map = get_utxo_meta_map(wallet)
    tx_map = get_tx_meta_map(wallet)
    tm = tx_map.get(txid, {})

    inputs_out = []
    total_in_sats = 0
    has_coinbase = False
    all_inputs_resolved = True
    for vin in dec.get("vin", []):
        if "coinbase" in vin:
            has_coinbase = True
            inputs_out.append(
                {
                    "txid": "coinbase",
                    "vout": 0,
                    "address": "COINBASE (신규 채굴 보상)",
                    "sats": 0,
                    "is_mine": False,
                    "source_tag": "Mining",
                }
            )
            continue
        p_txid = vin.get("txid")
        p_vout = vin.get("vout", 0)
        p_op = f"{p_txid}:{p_vout}"
        p_addr = ""
        p_sats = 0
        in_resolved = False
        try:
            p_dec = electrs_client.get_decoded_tx(p_txid, rpc_client, wallet=wallet)
            if p_dec and p_vout < len(p_dec.get("vout", [])):
                pv = p_dec["vout"][p_vout]
                p_sats = sats_from_btc(pv.get("value", 0.0))
                spk = pv.get("scriptPubKey", {})
                p_addr = spk.get("address") or (spk.get("addresses") or [""])[0]
                in_resolved = True
        except Exception:
            pass
        if not in_resolved:
            all_inputs_resolved = False

        cls = classify_wallet_address(wallet, p_addr, addr_map) if p_addr else {"is_mine": False, "is_change": False}
        um = utxo_map.get(p_op, {})
        total_in_sats += p_sats
        inputs_out.append(
            {
                "txid": p_txid,
                "vout": p_vout,
                "outpoint": p_op,
                "address": p_addr,
                "sats": p_sats,
                "btc": btc_from_sats(p_sats),
                "is_mine": cls["is_mine"],
                "is_change": cls["is_change"],
                "source_tag": um.get("source_tag", addr_map.get(p_addr, {}).get("source_tag", "Unknown")),
                "is_mixed": bool(um.get("is_mixed", 0)),
            }
        )

    outputs_out = []
    total_out_sats = 0
    for vout in dec.get("vout", []):
        n = vout.get("n", 0)
        op = f"{txid}:{n}"
        sats = sats_from_btc(vout.get("value", 0.0))
        spk = vout.get("scriptPubKey", {})
        addr = spk.get("address") or (spk.get("addresses") or [""])[0]
        cls = classify_wallet_address(wallet, addr, addr_map) if addr else {"is_mine": False, "is_change": False}
        op_ret = _decode_op_return_from_spk(spk)
        um = utxo_map.get(op, {})
        total_out_sats += sats
        outputs_out.append(
            {
                "vout": n,
                "outpoint": op,
                "address": addr,
                "sats": sats,
                "btc": btc_from_sats(sats),
                "is_mine": cls["is_mine"],
                "is_change": cls["is_change"],
                "is_op_return": bool(op_ret),
                "op_return_text": op_ret["op_return_text"] if op_ret else "",
                "op_return_hex": op_ret["op_return_hex"] if op_ret else "",
                "source_tag": um.get("source_tag", addr_map.get(addr, {}).get("source_tag", "Unknown")),
                "is_mixed": bool(um.get("is_mixed", 0)),
                "memo": um.get("memo", ""),
            }
        )

    vsize = dec.get("vsize") or dec.get("size") or 1
    if not has_coinbase and all_inputs_resolved and total_in_sats >= total_out_sats:
        fee_sats = total_in_sats - total_out_sats
    else:
        fee_sats = 0
        try:
            wtx = rpc_client.call("gettransaction", [txid], wallet=wallet)
            if wtx and wtx.get("fee") is not None:
                fee_sats = abs(sats_from_btc(wtx["fee"]))
        except Exception:
            pass
    fee_rate = round(fee_sats / vsize, 2) if fee_sats > 0 and vsize > 0 else 0.0

    return {
        "txid": txid,
        "confirmations": dec.get("confirmations", 0),
        "timestamp": dec.get("time") or dec.get("blocktime") or 0,
        "vsize": vsize,
        "weight": dec.get("weight", vsize * 4),
        "total_in_sats": total_in_sats,
        "total_out_sats": total_out_sats,
        "fee_sats": fee_sats,
        "fee_rate_sat_vb": fee_rate,
        "source_tag": tm.get("source_tag", "Unknown"),
        "is_mixed": bool(tm.get("is_mixed", 0)),
        "memo": tm.get("memo", ""),
        "inputs": inputs_out,
        "outputs": outputs_out,
    }


@app.post("/api/wallets/{wallet}/receive")
def api_generate_receive_address(wallet: str, req: NewAddressRequest):
    meta = ensure_wallet_loaded_and_registered(wallet)
    address_type = meta.get("address_type", "bech32")
    tag = req.source_tag if req.source_tag in VALID_TAGS else "Unknown"
    memo = req.memo.strip()

    addr_map = get_address_meta_map(wallet)
    target_addr = None

    try:
        received_list = rpc_client.call("listreceivedbyaddress", [0, True, True], wallet=wallet) or []
    except Exception:
        received_list = []
    used_addrs = {r.get("address") for r in received_list if r.get("address") and len(r.get("txids", [])) > 0}
    unused_candidates = []
    for a, am in addr_map.items():
        if not am.get("is_change") and a not in used_addrs:
            cls = classify_wallet_address(wallet, a, addr_map)
            if not cls["is_change"]:
                idx = cls.get("derivation_index")
                unused_candidates.append((idx if idx is not None else 999999, a))

    # Prefer lowest-index unused receive address unless force_new is requested; enforce BIP-44 gap limit (20)
    if not req.force_new:
        if unused_candidates:
            unused_candidates.sort(key=lambda x: x[0])
            target_addr = unused_candidates[0][1]
    elif len(unused_candidates) >= 20:
        raise HTTPException(
            status_code=400,
            detail="BIP-44 Gap Limit(미사용 입금 주소 20개)에 도달했습니다. 기존 미사용 주소를 먼저 사용하세요.",
        )

    if not target_addr:
        try:
            target_addr = rpc_client.call("getnewaddress", [memo or "", address_type], wallet=wallet)
        except BitcoinRPCError as e:
            raise HTTPException(status_code=400, detail=f"새 입금 주소 발급 실패: {e}")

    upsert_address_meta(
        wallet=wallet,
        address=target_addr,
        is_change=False,
        source_tag=tag,
        memo=memo,
    )
    cls = classify_wallet_address(wallet, target_addr, get_address_meta_map(wallet))
    qr_info = make_qr_data_url(f"bitcoin:{target_addr}")
    return {
        "address": target_addr,
        "address_type": address_type,
        "source_tag": tag,
        "memo": memo,
        "derivation_index": cls.get("derivation_index"),
        "hdkeypath": cls.get("hdkeypath", ""),
        "qr": qr_info,
    }


@app.get("/api/wallets/{wallet}/addresses")
def api_list_wallet_addresses(wallet: str):
    meta = ensure_wallet_loaded_and_registered(wallet)
    addr_map = get_address_meta_map(wallet)

    received_list = []
    try:
        received_list = rpc_client.call("listreceivedbyaddress", [0, True, True], wallet=wallet) or []
    except Exception:
        pass

    rec_by_addr = {r.get("address"): r for r in received_list if r.get("address")}
    # Clean up any stale unused address_meta rows left over from unbroadcast UTXO reshape previews
    stale_reshape_addrs = [
        addr for addr, am in addr_map.items()
        if am.get("memo") == "UTXO 재구성" and len(rec_by_addr.get(addr, {}).get("txids", [])) == 0
    ]
    if stale_reshape_addrs:
        with get_db() as conn:
            conn.executemany(
                "DELETE FROM address_meta WHERE wallet = ? AND address = ?",
                [(wallet, a) for a in stale_reshape_addrs],
            )
        for a in stale_reshape_addrs:
            addr_map.pop(a, None)

    all_addrs = list(addr_map.keys())
    for a in rec_by_addr:
        if a not in all_addrs:
            all_addrs.append(a)

    items = []
    for addr in all_addrs:
        am = addr_map.get(addr, {})
        rec = rec_by_addr.get(addr, {})
        cls = classify_wallet_address(wallet, addr, addr_map)
        amt_sats = sats_from_btc(rec.get("amount", 0.0))
        txids = rec.get("txids", [])
        raw_label = rec.get("label", "")
        clean_label = "" if raw_label == "UTXO_Reshape" else raw_label
        items.append(
            {
                "address": addr,
                "is_change": cls["is_change"],
                "derivation_index": cls.get("derivation_index"),
                "hdkeypath": cls.get("hdkeypath", ""),
                "source_tag": am.get("source_tag", "Unknown"),
                "memo": am.get("memo") or clean_label,
                "received_sats": amt_sats,
                "received_btc": btc_from_sats(amt_sats),
                "tx_count": len(txids),
                "created_at": am.get("created_at", 0),
            }
        )

    # Find lowest-index unused receive address; auto-issue one if all existing are used
    unused_recv = [it for it in items if not it["is_change"] and it["tx_count"] == 0]
    unused_recv.sort(key=lambda x: (x["derivation_index"] if x["derivation_index"] is not None else 999999))
    next_unused = unused_recv[0] if unused_recv else None

    # Keep at most 1 unused change address (lowest index)
    unused_change = [it for it in items if it["is_change"] and it["tx_count"] == 0]
    unused_change.sort(key=lambda x: (x["derivation_index"] if x["derivation_index"] is not None else 999999))
    next_unused_change = unused_change[0] if unused_change else None

    if not next_unused:
        try:
            new_addr = rpc_client.call("getnewaddress", ["", meta.get("address_type", "bech32")], wallet=wallet)
            upsert_address_meta(wallet=wallet, address=new_addr, is_change=False, source_tag="Unknown", memo="")
            cls = classify_wallet_address(wallet, new_addr, get_address_meta_map(wallet))
            next_unused = {
                "address": new_addr,
                "is_change": False,
                "derivation_index": cls.get("derivation_index"),
                "hdkeypath": cls.get("hdkeypath", ""),
                "source_tag": "Unknown",
                "memo": "",
                "received_sats": 0,
                "received_btc": 0.0,
                "tx_count": 0,
                "created_at": int(time.time()),
            }
        except Exception:
            pass

    # Filter items: all used addresses + at most 1 unused receive + at most 1 unused change
    used_items = [it for it in items if it["tx_count"] > 0]
    if next_unused:
        used_items.append(next_unused)
    if next_unused_change:
        used_items.append(next_unused_change)
    items = used_items

    items.sort(
        key=lambda x: (
            1 if x["is_change"] else 0,
            -(x["derivation_index"] if x["derivation_index"] is not None else -1),
            -x["created_at"],
        )
    )
    return {"wallet": meta, "addresses": items, "next_unused_receive": next_unused}


@app.get("/api/qr")
def api_generate_qr(data: str = Query(..., min_length=1)):
    return make_qr_data_url(data)


def parse_hw_xpub_payload(raw_text: str) -> Dict[str, Any]:
    """
    Parses hardware wallet QR payloads:
    - Raw xpub/ypub/zpub/Ypub/Zpub
    - [fingerprint/path]xpub
    - Full descriptor wpkh([fp/path]xpub/0/*)
    - Coldcard / SeedSigner / Passport / Specter JSON exports
    """
    text = (raw_text or "").strip()
    if text.lower().startswith("ur:"):
        try:
            ur_res = URKeyPayloadDecoder().receive_part(text)
            if not ur_res.get("complete") or not ur_res.get("decoded_text"):
                return {
                    "found": True,
                    "raw_text": text,
                    "valid": False,
                    "key": "",
                    "fingerprint": "",
                    "derivation_path": "",
                    "detected_script_type": None,
                    "detected_label": None,
                    "is_multisig": False,
                    "warning": "다중 프레임 UR QR의 일부입니다. 'QR 스캔'(웹캠)으로 전체 프레임을 스캔하세요.",
                }
            text = str(ur_res["decoded_text"]).strip()
        except Exception as e:
            return {
                "found": True,
                "raw_text": text,
                "valid": False,
                "key": "",
                "fingerprint": "",
                "derivation_path": "",
                "detected_script_type": None,
                "detected_label": None,
                "is_multisig": False,
                "warning": str(e),
            }

    key = ""
    fp = ""
    path = ""
    multi_signers: List[Dict[str, str]] = []
    m_required: Optional[int] = None

    # 0. Reject private keys in QR payloads immediately
    if re.search(r"\b[xyzYZtuvUV]prv[1-9A-HJ-NP-Za-km-z]{60,}\b", text):
        return {
            "found": True,
            "raw_text": text,
            "valid": False,
            "key": "",
            "fingerprint": "",
            "derivation_path": "",
            "detected_script_type": None,
            "detected_label": None,
            "is_multisig": False,
            "warning": "보안 경고: 개인키(xprv/zprv 등)는 절대 입력할 수 없습니다. 워치온리 공개키만 허용됩니다.",
        }

    # 1. Try JSON payload (Coldcard / Passport / SeedSigner / Coconut Vault)
    if text.startswith("{"):
        try:
            obj = json.loads(text)
            if isinstance(obj.get("descriptor"), str):
                text = obj["descriptor"].strip()
            else:
                fp = str(obj.get("xfp") or obj.get("fingerprint") or "").strip().lower()
                for candidate_section in ("bip84", "bip86", "bip49", "bip44", "p2wsh", "p2sh_p2wsh"):
                    sec = obj.get(candidate_section)
                    if isinstance(sec, dict):
                        k = (
                            sec.get("xpub") or sec.get("zpub") or sec.get("ypub") or sec.get("Zpub") or sec.get("Ypub")
                            or sec.get("tpub") or sec.get("vpub") or sec.get("upub") or sec.get("Vpub") or sec.get("Upub")
                        )
                        if k:
                            key = str(k).strip()
                            path = str(sec.get("deriv") or sec.get("path") or "").strip()
                            if not fp and sec.get("xfp"):
                                fp = str(sec["xfp"]).strip().lower()
                            break
                if not key:
                    key = str(
                        obj.get("xpub") or obj.get("zpub") or obj.get("ypub") or obj.get("Zpub") or obj.get("Ypub")
                        or obj.get("tpub") or obj.get("vpub") or obj.get("upub") or obj.get("Vpub") or obj.get("Upub") or ""
                    ).strip()
                    path = str(obj.get("path") or obj.get("deriv") or obj.get("derivation") or "").strip()
        except Exception:
            pass

    # 2. Try [fingerprint/path]ext_key or multi-key descriptor
    if not key:
        all_origins = re.findall(r"\[([0-9a-fA-F]{8})([^\]]*)\]([xyYzZtuvUV]pub[1-9A-HJ-NP-Za-km-z]+)", text)
        if len(all_origins) >= 2:
            m_match = re.search(r"(?:sortedmulti|multi)\((\d+)\s*,", text)
            if m_match:
                m_required = int(m_match.group(1))
            seen_keys = set()
            for o_fp, o_path, o_key in all_origins:
                if o_key in seen_keys:
                    continue
                seen_keys.add(o_key)
                clean_p = o_path.lstrip("m/").lstrip("/").replace("'", "h")
                multi_signers.append(
                    {
                        "key": o_key,
                        "fingerprint": o_fp.lower(),
                        "derivation_path": clean_p,
                    }
                )
            if multi_signers:
                fp = multi_signers[0]["fingerprint"]
                path = multi_signers[0]["derivation_path"]
                key = multi_signers[0]["key"]
        elif len(all_origins) == 1:
            fp = all_origins[0][0].lower()
            path = all_origins[0][1].lstrip("/")
            key = all_origins[0][2]
        else:
            key_match = re.search(r"([xyYzZtuvUV]pub[1-9A-HJ-NP-Za-km-z]{60,})", text)
            if key_match:
                key = key_match.group(1)
            fp_match = re.search(r"\[([0-9a-fA-F]{8})(?:/|\])", text)
            if fp_match and not fp:
                fp = fp_match.group(1).lower()

    path = path.lstrip("m/").lstrip("/").replace("'", "h")
    detected_type = None
    detected_label = None
    is_multisig = False
    valid = False
    warning = None

    if key:
        try:
            _xpub, prefix = convert_to_xpub(key)
            valid = True
            detected_type = infer_script_type_from_key(prefix, path, max(1, len(multi_signers)))
            d_spec = WALLET_SPECS[detected_type]
            detected_label = d_spec["label"]
            is_multisig = bool(d_spec["is_multisig"])
        except Exception as e:
            warning = str(e)

    return {
        "found": True,
        "raw_text": text,
        "valid": valid,
        "key": key,
        "fingerprint": fp,
        "derivation_path": path,
        "signers": multi_signers if len(multi_signers) >= 2 else None,
        "m_required": m_required,
        "detected_script_type": detected_type,
        "detected_label": detected_label,
        "is_multisig": is_multisig,
        "warning": warning,
    }


def _decode_qr_from_pil(img: Image.Image) -> Optional[str]:
    barcodes = zxingcpp.read_barcodes(
        img,
        formats=zxingcpp.BarcodeFormat.QRCode,
        try_invert=True,
        try_rotate=True,
        try_downscale=True,
    )
    for bc in barcodes:
        if bc.text:
            return bc.text
    # Fallback: grayscale autocontrast for bright/glare hardware-wallet screens
    try:
        gray = ImageOps.autocontrast(img.convert("L"), cutoff=2)
        barcodes2 = zxingcpp.read_barcodes(
            gray,
            formats=zxingcpp.BarcodeFormat.QRCode,
            try_invert=True,
            try_rotate=True,
            try_downscale=True,
        )
        for bc in barcodes2:
            if bc.text:
                return bc.text
    except Exception:
        pass
    return None


MAX_QR_UPLOAD_BYTES = 5 * 1024 * 1024
_UR_SESSION_TTL_SEC = 600
_UR_SESSIONS_LOCK = threading.Lock()
ur_qr_key_sessions: Dict[str, Tuple[URKeyPayloadDecoder, float]] = {}


def _get_or_create_ur_session(sessions: Dict[str, Any], sid: str, factory: Any) -> Any:
    now = time.time()
    with _UR_SESSIONS_LOCK:
        expired = [k for k, (_dec, ts) in sessions.items() if (now - ts) > _UR_SESSION_TTL_SEC]
        for k in expired:
            sessions.pop(k, None)
        entry = sessions.get(sid)
        if entry is None:
            dec = factory()
            sessions[sid] = (dec, now)
            return dec
        dec, _ts = entry
        sessions[sid] = (dec, now)
        return dec


def _pop_ur_session(sessions: Dict[str, Any], sid: str) -> None:
    with _UR_SESSIONS_LOCK:
        sessions.pop(sid, None)


def _decode_base64_image(image_base64: str) -> Image.Image:
    b64 = image_base64.strip()
    if "," in b64:
        b64 = b64.split(",", 1)[1]
    if len(b64) > (MAX_QR_UPLOAD_BYTES * 4 // 3 + 64):
        raise HTTPException(status_code=413, detail="이미지 크기가 5MB 제한을 초과했습니다.")
    try:
        raw = base64.b64decode(b64)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"이미지 디코딩 실패: {e}")
    if len(raw) > MAX_QR_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="이미지 크기가 5MB 제한을 초과했습니다.")
    try:
        return Image.open(io.BytesIO(raw))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"이미지 디코딩 실패: {e}")


@app.post("/api/qr/decode-base64")
def api_decode_qr_base64(req: DecodeQrBase64Request):
    img = _decode_base64_image(req.image_base64)
    text = _decode_qr_from_pil(img)
    if not text:
        return {"found": False}

    clean = text.strip()
    if clean.lower().startswith("ur:"):
        sid = req.session_id or "qr_default"
        dec = _get_or_create_ur_session(ur_qr_key_sessions, sid, URKeyPayloadDecoder)
        try:
            with _UR_SESSIONS_LOCK:
                ur_res = dec.receive_part(clean)
        except Exception as e:
            _pop_ur_session(ur_qr_key_sessions, sid)
            raise HTTPException(status_code=400, detail=f"UR QR 디코딩 오류: {e}")
        if not ur_res["complete"]:
            return {"found": True, "is_ur": True, **ur_res}
        _pop_ur_session(ur_qr_key_sessions, sid)
        parsed = parse_hw_xpub_payload(str(ur_res["decoded_text"] or ""))
        parsed["is_ur"] = True
        parsed["complete"] = True
        return parsed

    parsed = parse_hw_xpub_payload(clean)
    parsed["is_ur"] = False
    parsed["complete"] = True
    return parsed


@app.post("/api/qr/decode-file")
async def api_decode_qr_file(file: UploadFile = File(...)):
    raw = await file.read(MAX_QR_UPLOAD_BYTES + 1)
    if len(raw) > MAX_QR_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="업로드된 이미지 크기가 5MB 제한을 초과했습니다.")
    try:
        img = Image.open(io.BytesIO(raw))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"이미지 파일을 열 수 없습니다: {e}")
    text = _decode_qr_from_pil(img)
    if not text:
        raise HTTPException(status_code=400, detail="이미지에서 QR 코드를 인식하지 못했습니다.")
    return parse_hw_xpub_payload(text)


@app.get("/api/wallets/{wallet}/utxos")
def api_list_utxos(wallet: str):
    ensure_wallet_loaded_and_registered(wallet)
    return cached_wallet_response(wallet, "utxos", (), lambda: _build_utxo_list(wallet))


def _build_utxo_list(wallet: str):
    meta = ensure_wallet_loaded_and_registered(wallet)
    live_utxos = get_all_wallet_utxos(wallet)
    decoded_txs = collect_wallet_decoded_txs(wallet, limit=60)
    sync_and_propagate_labels(wallet, decoded_txs, live_utxos)

    utxo_meta_map = get_utxo_meta_map(wallet)
    addr_map = get_address_meta_map(wallet)
    try:
        tip_height = int(rpc_client.call("getblockcount") or 0)
    except Exception:
        tip_height = 0

    utxos_out = []
    for u in live_utxos:
        txid = u["txid"]
        vout = u["vout"]
        op = f"{txid}:{vout}"
        addr = u.get("address", "")
        sats = sats_from_btc(u.get("amount", 0.0))
        confs = u.get("confirmations", 0)
        dec_tx = decoded_txs.get(txid)
        if not dec_tx:
            try:
                dec_tx = electrs_client.get_decoded_tx(txid, rpc_client, wallet=wallet)
            except Exception:
                dec_tx = None
        ts = (dec_tx or {}).get("time") or (dec_tx or {}).get("blocktime") or 0
        blk_height = (tip_height - confs + 1) if (tip_height > 0 and confs >= 1) else None
        um = utxo_meta_map.get(op, {})
        cls = classify_wallet_address(wallet, addr, addr_map) if addr else {"is_mine": True, "is_change": False}

        frozen = bool(um.get("frozen", 0)) or bool(u.get("is_locked_core", False))
        # Ensure DB and Core lock state match
        if bool(u.get("is_locked_core", False)) and not bool(um.get("frozen", 0)):
            upsert_utxo_meta(wallet=wallet, outpoint=op, frozen=True)

        tag = um.get("source_tag", "Unknown")
        is_mixed = bool(um.get("is_mixed", 0)) or (tag == "Mixed")
        if is_mixed:
            tag = "Mixed"

        utxos_out.append(
            {
                "outpoint": op,
                "txid": txid,
                "vout": vout,
                "address": addr,
                "is_change": cls["is_change"],
                "derivation_index": cls.get("derivation_index"),
                "hdkeypath": cls.get("hdkeypath", ""),
                "sats": sats,
                "btc": btc_from_sats(sats),
                "confirmations": confs,
                "block_height": blk_height,
                "timestamp": ts,
                "source_tag": tag,
                "is_mixed": is_mixed,
                "inherited_from": um.get("inherited_from", ""),
                "memo": um.get("memo", ""),
                "frozen": frozen,
            }
        )

    utxos_out.sort(key=lambda x: (x["frozen"], -x["sats"]))
    return {"wallet": meta, "utxos": utxos_out}


@app.post("/api/wallets/{wallet}/utxos/meta")
def api_update_utxo_meta(wallet: str, req: UpdateUtxoMetaRequest):
    ensure_wallet_loaded_and_registered(wallet)
    parts = req.outpoint.split(":")
    if len(parts) != 2:
        raise HTTPException(status_code=400, detail="유효하지 않은 outpoint 형식입니다 (txid:vout).")
    txid, vout = parts[0], int(parts[1])

    tag = req.source_tag if (req.source_tag in VALID_TAGS) else None
    is_mixed = (tag == "Mixed") if tag is not None else None
    explicit_tag = (tag != "Unknown") if tag is not None else None

    if req.frozen is not None:
        # Sync with Bitcoin Core lockunspent: unlock=True means unfreeze, unlock=False means freeze
        try:
            rpc_client.call(
                "lockunspent",
                [not req.frozen, [{"txid": txid, "vout": vout}]],
                wallet=wallet,
            )
        except Exception:
            pass

    upsert_utxo_meta(
        wallet=wallet,
        outpoint=req.outpoint,
        frozen=req.frozen,
        source_tag=tag,
        explicit_tag=explicit_tag,
        is_mixed=is_mixed,
        memo=req.memo,
    )

    # Trigger label auto-propagation across descendant transactions
    live_utxos = get_all_wallet_utxos(wallet)
    decoded_txs = collect_wallet_decoded_txs(wallet, limit=80)
    sync_and_propagate_labels(wallet, decoded_txs, live_utxos)

    updated = get_utxo_meta_map(wallet).get(req.outpoint, {})
    return {"ok": True, "utxo_meta": updated}


@app.post("/api/wallets/{wallet}/txs/meta")
def api_update_tx_meta(wallet: str, req: UpdateTxMetaRequest):
    ensure_wallet_loaded_and_registered(wallet)
    tag = req.source_tag if (req.source_tag in VALID_TAGS) else None
    is_mixed = (tag == "Mixed") if tag is not None else None
    explicit_tag = (tag != "Unknown") if tag is not None else None

    upsert_tx_meta(
        wallet=wallet,
        txid=req.txid,
        source_tag=tag,
        explicit_tag=explicit_tag,
        is_mixed=is_mixed,
        memo=req.memo,
    )

    live_utxos = get_all_wallet_utxos(wallet)
    decoded_txs = collect_wallet_decoded_txs(wallet, limit=80)
    sync_and_propagate_labels(wallet, decoded_txs, live_utxos)

    updated = get_tx_meta_map(wallet).get(req.txid, {})
    return {"ok": True, "tx_meta": updated}


@app.get("/api/validate-address")
def api_validate_address(address: str = Query(..., min_length=1)):
    try:
        res = rpc_client.call("validateaddress", [address.strip()])
        return {
            "isvalid": bool(res.get("isvalid")),
            "address": res.get("address", address),
            "isscript": bool(res.get("isscript")),
            "iswitness": bool(res.get("iswitness")),
            "error": res.get("error_locations") or None,
        }
    except Exception as e:
        return {"isvalid": False, "error": str(e)}


def _validate_fee_rate(val: float) -> float:
    f = float(val)
    if not math.isfinite(f) or f < 1.0 or f > 5000.0:
        raise HTTPException(status_code=400, detail="수수료율은 1.0 ~ 5,000 sat/vB 범위의 유효한 숫자여야 합니다.")
    return f


def _safe_locktime() -> int:
    """Anti-fee-sniping locktime (current tip height when available, else 0)."""
    try:
        tip = rpc_client.call("getblockcount", timeout=3.0)
        if isinstance(tip, int) and tip > 0:
            return tip
    except Exception:
        pass
    return 0


def _dust_limit_sats(
    address_type: str = "",
    val_info: Optional[Dict[str, Any]] = None,
    is_multisig: bool = False,
) -> int:
    """Bitcoin Core dustRelayFee=3 sat/vB threshold per script type (P2WPKH=294, P2WSH/P2TR=330, P2SH=540, P2PKH=546)."""
    if val_info:
        if val_info.get("iswitness"):
            wver = val_info.get("witness_version")
            wprog = val_info.get("witness_program") or ""
            if wver == 0 and len(wprog) == 40:
                return 294
            return 330
        if val_info.get("isscript"):
            return 540
        return 546
    if address_type == "bech32":
        return 330 if is_multisig else 294
    if address_type == "bech32m":
        return 330
    if address_type == "p2sh-segwit":
        return 540
    return 546


# -----------------------------
# PSBT Create / Combine / Broadcast
# -----------------------------
@app.post("/api/wallets/{wallet}/psbt/create")
def api_create_psbt(wallet: str, req: CreatePsbtRequest):
    meta = ensure_wallet_loaded_and_registered(wallet)
    recipient = req.recipient_address.strip()
    val = rpc_client.call("validateaddress", [recipient])
    if not val.get("isvalid"):
        raise HTTPException(status_code=400, detail="받는 비트코인 주소 형식이 유효하지 않습니다.")

    live_utxos = get_all_wallet_utxos(wallet)
    utxo_meta_map = get_utxo_meta_map(wallet)
    live_by_op = {f"{u['txid']}:{u['vout']}": u for u in live_utxos}

    # Filter out frozen UTXOs and ensure SQLite-frozen UTXOs are also locked in Bitcoin Core memory
    available_ops = []
    to_lock_in_core = []
    for op, u in live_by_op.items():
        um = utxo_meta_map.get(op, {})
        if not um.get("frozen") and not u.get("is_locked_core"):
            available_ops.append(op)
        elif um.get("frozen") and not u.get("is_locked_core"):
            t_id, v_idx = op.split(":")
            to_lock_in_core.append({"txid": t_id, "vout": int(v_idx)})

    if to_lock_in_core:
        try:
            rpc_client.call("lockunspent", [False, to_lock_in_core], wallet=wallet)
        except Exception:
            pass

    if req.selected_outpoints:
        chosen_ops = []
        for op in req.selected_outpoints:
            if op not in live_by_op:
                raise HTTPException(status_code=400, detail=f"선택한 UTXO를 찾을 수 없습니다: {op}")
            um = utxo_meta_map.get(op, {})
            if um.get("frozen") or live_by_op[op].get("is_locked_core"):
                raise HTTPException(status_code=400, detail=f"동결(Frozen)된 UTXO는 송금에 사용할 수 없습니다: {op}")
            chosen_ops.append(op)
    else:
        chosen_ops = available_ops

    if not chosen_ops:
        raise HTTPException(status_code=400, detail="사용 가능한(미동결) UTXO가 없습니다.")

    total_chosen_sats = sum(sats_from_btc(live_by_op[op]["amount"]) for op in chosen_ops)
    target_sats = total_chosen_sats if req.send_max else int(req.amount_sats)
    dust_limit = _dust_limit_sats(val_info=val)
    if target_sats < dust_limit:
        raise HTTPException(status_code=400, detail=f"송금 금액은 최소 더스트 한도({dust_limit} sats) 이상이어야 합니다.")
    if target_sats > total_chosen_sats:
        raise HTTPException(
            status_code=400,
            detail=f"선택된 UTXO 잔액({total_chosen_sats:,} sats)이 송금 금액({target_sats:,} sats)보다 부족합니다.",
        )

    inputs_arg = []
    if req.selected_outpoints or req.send_max:
        for op in chosen_ops:
            t_id, v_idx = op.split(":")
            inputs_arg.append({"txid": t_id, "vout": int(v_idx)})

    outputs_arg: List[Dict[str, Any]] = [{recipient: btc_from_sats(target_sats)}]
    op_return_clean = (req.op_return_text or "").strip()
    if op_return_clean:
        op_bytes = op_return_clean.encode("utf-8")
        if len(op_bytes) > 80:
            raise HTTPException(
                status_code=400,
                detail=f"OP_RETURN 데이터는 UTF-8 기준 80바이트 이하여야 합니다 (현재 {len(op_bytes)}바이트).",
            )
        outputs_arg.append({"data": op_bytes.hex()})
    fee_rate = _validate_fee_rate(req.fee_rate_sat_vb)
    options_arg: Dict[str, Any] = {
        "change_type": meta.get("address_type", "bech32"),
        "includeWatching": True,
        "fee_rate": fee_rate,
        "replaceable": True,
    }
    if req.selected_outpoints or req.send_max:
        options_arg["add_inputs"] = False
    if req.send_max:
        options_arg["subtractFeeFromOutputs"] = [0]

    # Rule 4: walletcreatefundedpsbt 5th positional argument is bip32derivs=True
    try:
        funded = rpc_client.call(
            "walletcreatefundedpsbt",
            [inputs_arg, outputs_arg, _safe_locktime(), options_arg, True],
            wallet=wallet,
        )
    except BitcoinRPCError as e:
        raise HTTPException(status_code=400, detail=f"PSBT 생성 실패 (walletcreatefundedpsbt): {e}")

    psbt_b64 = funded["psbt"]
    fee_sats = sats_from_btc(funded.get("fee", 0.0))
    changepos = funded.get("changepos", -1)
    return _build_psbt_response(
        psbt_b64, fee_sats, changepos, live_by_op, utxo_meta_map, fee_rate
    )


def _derive_unused_receive_addresses(wallet: str, count: int, addr_type: str) -> List[str]:
    """
    Derives `count` fresh unused receive addresses from the wallet's active external descriptor
    without advancing keypool or writing tags/memos to address_meta before broadcast.
    """
    addr_map = get_address_meta_map(wallet)
    received_list = rpc_client.call("listreceivedbyaddress", [0, True, True], wallet=wallet) or []
    known_addrs = set(addr_map.keys()) | {r.get("address") for r in received_list if r.get("address")}

    max_idx = -1
    for a in known_addrs:
        cls = classify_wallet_address(wallet, a, addr_map)
        if not cls.get("is_change") and cls.get("derivation_index") is not None:
            max_idx = max(max_idx, int(cls["derivation_index"]))

    try:
        desc_res = rpc_client.call("listdescriptors", [], wallet=wallet)
        descs = desc_res.get("descriptors", [])
        ext_entry = next(
            (d for d in descs if d.get("active", True) and not d.get("internal", False)),
            None,
        )
        if ext_entry and ext_entry.get("desc"):
            rng = ext_entry.get("range")
            desc_max = int(rng[1]) if isinstance(rng, list) and len(rng) == 2 else 1000
            start_idx = max_idx + 1
            if start_idx + count - 1 <= desc_max:
                derived = rpc_client.call("deriveaddresses", [ext_entry["desc"], [start_idx, start_idx + count - 1]])
                if isinstance(derived, list) and len(derived) == count:
                    return derived
    except Exception:
        pass

    return [rpc_client.call("getnewaddress", ["", addr_type], wallet=wallet) for _ in range(count)]


@app.post("/api/wallets/{wallet}/utxos/reshape")
def api_reshape_utxos(wallet: str, req: ReshapeUtxosRequest):
    meta = ensure_wallet_loaded_and_registered(wallet)
    if not req.selected_outpoints:
        raise HTTPException(status_code=400, detail="재구성할 UTXO를 1개 이상 선택하세요.")

    live_utxos = get_all_wallet_utxos(wallet)
    utxo_meta_map = get_utxo_meta_map(wallet)
    live_by_op = {f"{u['txid']}:{u['vout']}": u for u in live_utxos}

    inputs_arg = []
    total_in_sats = 0
    for op in req.selected_outpoints:
        if op not in live_by_op:
            raise HTTPException(status_code=400, detail=f"선택한 UTXO를 찾을 수 없습니다: {op}")
        um = utxo_meta_map.get(op, {})
        if um.get("frozen") or live_by_op[op].get("is_locked_core"):
            raise HTTPException(status_code=400, detail=f"동결(Frozen)된 UTXO는 사용할 수 없습니다: {op}")
        t_id, v_idx = op.split(":")
        inputs_arg.append({"txid": t_id, "vout": int(v_idx)})
        total_in_sats += sats_from_btc(live_by_op[op]["amount"])

    addr_type = meta.get("address_type", "bech32")
    fee_rate = _validate_fee_rate(req.fee_rate_sat_vb)
    dust_limit = _dust_limit_sats(address_type=addr_type, is_multisig=bool(meta.get("is_multisig")))

    # Determine output amounts
    if req.mode == "consolidate":
        if total_in_sats < dust_limit:
            raise HTTPException(status_code=400, detail=f"선택된 UTXO 금액이 더스트 한도({dust_limit} sats) 미만입니다.")
        out_amounts = [total_in_sats]
        subtract_indices = [0]
    elif req.mode == "equal":
        n_split = int(req.split_count)
        if n_split < 2 or n_split > 20:
            raise HTTPException(status_code=400, detail="균등 분할 개수는 2~20개 사이여야 합니다.")
        each = total_in_sats // n_split
        if each < dust_limit:
            raise HTTPException(status_code=400, detail=f"분할 후 각 UTXO 금액이 더스트 한도({dust_limit} sats) 미만입니다.")
        rem = total_in_sats - each * n_split
        out_amounts = [each + (rem if i == 0 else 0) for i in range(n_split)]
        subtract_indices = list(range(n_split))
    elif req.mode == "custom":
        amts = [int(a) for a in req.custom_amounts_sats if int(a) > 0]
        if not amts:
            raise HTTPException(status_code=400, detail="생성할 출력 수량을 1개 이상 입력하세요.")
        if any(a < dust_limit for a in amts):
            raise HTTPException(status_code=400, detail=f"모든 출력 금액은 더스트 한도({dust_limit} sats) 이상이어야 합니다.")
        if sum(amts) >= total_in_sats:
            raise HTTPException(status_code=400, detail="지정된 출력 합계가 선택된 UTXO 총액(수수료 포함)보다 크거나 같습니다.")
        out_amounts = amts
        subtract_indices = []
    else:
        raise HTTPException(status_code=400, detail="지원하지 않는 재구성 모드입니다.")

    # Derive fresh unused receive addresses without persisting tags/memos until broadcast
    try:
        fresh_addrs = _derive_unused_receive_addresses(wallet, len(out_amounts), addr_type)
    except BitcoinRPCError as e:
        raise HTTPException(status_code=400, detail=f"새 주소 파생 실패: {e}")

    outputs_arg = [{addr: btc_from_sats(amt)} for addr, amt in zip(fresh_addrs, out_amounts)]

    options_arg: Dict[str, Any] = {
        "change_type": addr_type,
        "includeWatching": True,
        "fee_rate": fee_rate,
        "add_inputs": False,
        "replaceable": True,
    }
    if subtract_indices:
        options_arg["subtractFeeFromOutputs"] = subtract_indices

    try:
        funded = rpc_client.call(
            "walletcreatefundedpsbt",
            [inputs_arg, outputs_arg, _safe_locktime(), options_arg, True],
            wallet=wallet,
        )
    except BitcoinRPCError as e:
        raise HTTPException(status_code=400, detail=f"UTXO 재구성 PSBT 생성 실패: {e}")

    return _build_psbt_response(
        funded["psbt"],
        sats_from_btc(funded.get("fee", 0.0)),
        funded.get("changepos", -1),
        live_by_op,
        utxo_meta_map,
        fee_rate,
    )


def _decode_op_return_from_spk(spk: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """Extracts OP_RETURN hex payload and UTF-8 text from a scriptPubKey dict."""
    asm = spk.get("asm") or ""
    if spk.get("type") != "nulldata" and not asm.startswith("OP_RETURN"):
        return None
    parts = asm.split()
    data_hex = parts[1] if len(parts) >= 2 else ""
    text = ""
    if data_hex:
        try:
            text = bytes.fromhex(data_hex).decode("utf-8", errors="replace")
        except Exception:
            text = data_hex
    return {"op_return_hex": data_hex, "op_return_text": text}


def _build_psbt_response(
    psbt_b64: str,
    fee_sats: int,
    changepos: int,
    live_by_op: Dict[str, Dict[str, Any]],
    utxo_meta_map: Dict[str, Dict[str, Any]],
    fallback_fee_rate: float,
) -> Dict[str, Any]:
    decoded = rpc_client.call("decodepsbt", [psbt_b64])
    tx_part = decoded.get("tx", {})
    vsize = tx_part.get("vsize") or tx_part.get("size") or 1
    try:
        analyzed = rpc_client.call("analyzepsbt", [psbt_b64]) or {}
        if analyzed.get("estimated_vsize"):
            vsize = int(analyzed["estimated_vsize"])
    except Exception:
        pass

    decoded_inputs = decoded.get("inputs") or []
    used_inputs = []
    used_tags = set()
    has_mixed_input = False
    for idx, vin in enumerate(tx_part.get("vin", [])):
        op = f"{vin['txid']}:{vin['vout']}"
        u = live_by_op.get(op, {})
        um = utxo_meta_map.get(op, {})
        tag = um.get("source_tag", "Unknown")
        if um.get("is_mixed") or tag == "Mixed":
            has_mixed_input = True
            tag = "Mixed"
        if tag not in ("Unknown", "Mixed"):
            used_tags.add(tag)
        if u and "amount" in u:
            in_sats = sats_from_btc(u.get("amount", 0.0))
        else:
            psbt_in = decoded_inputs[idx] if idx < len(decoded_inputs) and isinstance(decoded_inputs[idx], dict) else {}
            w_utxo = psbt_in.get("witness_utxo") or {}
            if w_utxo.get("amount") is not None:
                in_sats = sats_from_btc(w_utxo["amount"])
            else:
                in_sats = int(um.get("amount_sats") or 0)
        used_inputs.append(
            {
                "outpoint": op,
                "address": u.get("address", um.get("address", "")),
                "sats": in_sats,
                "source_tag": tag,
                "memo": um.get("memo", ""),
            }
        )

    contamination_warning = None
    if has_mixed_input or len(used_tags) > 1:
        tags_str = ", ".join(sorted(used_tags | ({"Mixed"} if has_mixed_input else set())))
        contamination_warning = (
            f"WARNING: 서로 다른 출처({tags_str})의 UTXO가 병합되어 온체인 연결성이 노출됩니다! "
            f"생성되는 거스름돈 UTXO도 'Mixed(혼합 오염)'로 자동 분류됩니다."
        )

    parsed_outputs = []
    for idx, vout in enumerate(tx_part.get("vout", [])):
        spk = vout.get("scriptPubKey", {})
        addr = spk.get("address") or (spk.get("addresses") or [""])[0]
        sats = sats_from_btc(vout.get("value", 0.0))
        op_ret = _decode_op_return_from_spk(spk)
        parsed_outputs.append(
            {
                "n": idx,
                "address": addr,
                "sats": sats,
                "btc": btc_from_sats(sats),
                "is_change": idx == changepos,
                "is_op_return": bool(op_ret),
                "op_return_text": op_ret["op_return_text"] if op_ret else "",
                "op_return_hex": op_ret["op_return_hex"] if op_ret else "",
            }
        )

    raw_bytes = base64.b64decode(psbt_b64)
    return {
        "psbt_base64": psbt_b64,
        "psbt_hex": raw_bytes.hex(),
        "fee_sats": fee_sats,
        "fee_btc": btc_from_sats(fee_sats),
        "vsize": vsize,
        "effective_fee_rate": round(fee_sats / vsize, 2) if vsize > 0 else fallback_fee_rate,
        "changepos": changepos,
        "inputs": used_inputs,
        "outputs": parsed_outputs,
        "contamination_warning": contamination_warning,
        "qr": make_qr_data_url(psbt_b64),
    }


def _normalize_psbt_to_base64(raw_str: str) -> str:
    s = raw_str.strip()
    if not s:
        raise ValueError("빈 PSBT 데이터입니다.")
    # Support single-part UR:CRYPTO-PSBT/... pasted or decoded from static QR image
    if s.lower().startswith("ur:"):
        dec = URPsbtDecoder()
        res = dec.receive_part(s)
        if not res.get("complete") or not res.get("psbt_base64"):
            raise ValueError("다중 프레임 UR QR의 일부만 입력되었습니다. 'QR 스캔'(웹캠)으로 전체 프레임을 스캔하세요.")
        return str(res["psbt_base64"])
    # Check if hex (70736274ff...)
    if re.fullmatch(r"[0-9a-fA-F]+", s) and s.lower().startswith("70736274ff"):
        return base64.b64encode(bytes.fromhex(s)).decode("ascii")
    return s


@app.post("/api/wallets/{wallet}/psbt/inspect")
def api_inspect_or_combine_psbt(wallet: str, req: InspectOrCombinePsbtRequest):
    meta = ensure_wallet_loaded_and_registered(wallet)
    if not req.psbts:
        raise HTTPException(status_code=400, detail="PSBT 데이터를 1개 이상 제공해야 합니다.")

    normalized = []
    for p in req.psbts:
        try:
            normalized.append(_normalize_psbt_to_base64(p))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

    try:
        to_combine = list(normalized)
        if req.unsigned_psbt:
            try:
                unsigned_b64 = _normalize_psbt_to_base64(req.unsigned_psbt)
                u_txid = (rpc_client.call("decodepsbt", [unsigned_b64]).get("tx") or {}).get("txid")
                s_txid = (rpc_client.call("decodepsbt", [normalized[0]]).get("tx") or {}).get("txid")
                if u_txid and u_txid == s_txid and unsigned_b64 not in to_combine:
                    to_combine.insert(0, unsigned_b64)
            except Exception:
                pass

        if len(to_combine) > 1:
            combined_b64 = rpc_client.call("combinepsbt", [to_combine])
        else:
            combined_b64 = to_combine[0]

        decoded = rpc_client.call("decodepsbt", [combined_b64])
        analyzed = rpc_client.call("analyzepsbt", [combined_b64])
    except BitcoinRPCError as e:
        raise HTTPException(status_code=400, detail=f"PSBT 분석/병합 실패: {e}")

    tx_part = decoded.get("tx", {})
    psbt_inputs = decoded.get("inputs", [])
    m_req = int(meta.get("m_required", 1))
    n_tot = int(meta.get("n_total", 1))

    # Count signatures per input (including BIP-371 Taproot key/script-path sigs)
    sig_counts = []
    for pin in psbt_inputs:
        partial_sigs = pin.get("partial_signatures", {})
        tap_sigs = (1 if pin.get("tap_key_sig") else 0) + len(pin.get("tap_script_sigs") or {})
        has_final = bool(pin.get("final_scriptwitness") or pin.get("final_scriptsig"))
        if has_final:
            sig_counts.append(m_req)
        else:
            sig_counts.append(len(partial_sigs) + tap_sigs)

    min_sigs = min(sig_counts) if sig_counts else 0
    addr_map = get_address_meta_map(wallet)
    utxo_map = get_utxo_meta_map(wallet)

    inputs_summary = []
    total_in_sats = 0
    for idx, vin in enumerate(tx_part.get("vin", [])):
        pin = psbt_inputs[idx] if idx < len(psbt_inputs) else {}
        wutxo = pin.get("witness_utxo") or {}
        sats = sats_from_btc(wutxo.get("amount", 0.0))
        addr = ""
        if wutxo.get("scriptPubKey"):
            spk = wutxo["scriptPubKey"]
            addr = spk.get("address") or (spk.get("addresses") or [""])[0]
        if not sats and pin.get("non_witness_utxo"):
            prev_vout_idx = vin.get("vout", 0)
            nw_vouts = pin["non_witness_utxo"].get("vout", [])
            if prev_vout_idx < len(nw_vouts):
                pv = nw_vouts[prev_vout_idx]
                sats = sats_from_btc(pv.get("value", 0.0))
                spk = pv.get("scriptPubKey", {})
                addr = spk.get("address") or (spk.get("addresses") or [""])[0]

        op = f"{vin['txid']}:{vin['vout']}"
        um = utxo_map.get(op, {})
        if not sats and um.get("amount_sats"):
            sats = int(um["amount_sats"])
        total_in_sats += sats
        inputs_summary.append(
            {
                "outpoint": op,
                "address": addr or um.get("address", ""),
                "sats": sats,
                "btc": btc_from_sats(sats),
                "signatures": sig_counts[idx] if idx < len(sig_counts) else 0,
                "required_signatures": m_req,
                "source_tag": um.get("source_tag", "Unknown"),
            }
        )

    outputs_summary = []
    total_out_sats = 0
    for vout in tx_part.get("vout", []):
        sats = sats_from_btc(vout.get("value", 0.0))
        spk = vout.get("scriptPubKey", {})
        addr = spk.get("address") or (spk.get("addresses") or [""])[0]
        cls = classify_wallet_address(wallet, addr, addr_map) if addr else {"is_mine": False, "is_change": False}
        op_ret = _decode_op_return_from_spk(spk)
        total_out_sats += sats
        outputs_summary.append(
            {
                "n": vout.get("n", 0),
                "address": addr,
                "sats": sats,
                "btc": btc_from_sats(sats),
                "is_mine": cls["is_mine"],
                "is_change": cls["is_change"],
                "is_op_return": bool(op_ret),
                "op_return_text": op_ret["op_return_text"] if op_ret else "",
                "op_return_hex": op_ret["op_return_hex"] if op_ret else "",
            }
        )

    fee_sats = sats_from_btc(decoded.get("fee", 0.0)) or max(0, total_in_sats - total_out_sats)
    vsize = analyzed.get("estimated_vsize") or tx_part.get("vsize") or 1
    next_role = analyzed.get("next", "unknown")

    finalized_complete = False
    try:
        fin = rpc_client.call("finalizepsbt", [combined_b64])
        finalized_complete = bool(fin.get("complete"))
    except Exception:
        pass

    if finalized_complete and min_sigs < m_req:
        min_sigs = m_req
    is_ready = finalized_complete or next_role in ("finalizer", "extractor") or min_sigs >= m_req

    return {
        "psbt_base64": combined_b64,
        "txid": tx_part.get("txid", ""),
        "is_multisig": bool(meta.get("is_multisig", 0)),
        "m_required": m_req,
        "n_total": n_tot,
        "signatures_collected": min_sigs,
        "next_role": next_role,
        "ready_to_broadcast": is_ready,
        "total_in_sats": total_in_sats,
        "total_out_sats": total_out_sats,
        "fee_sats": fee_sats,
        "vsize": vsize,
        "fee_rate_sat_vb": round(fee_sats / vsize, 2) if vsize > 0 else 0.0,
        "inputs": inputs_summary,
        "outputs": outputs_summary,
    }


@app.post("/api/wallets/{wallet}/psbt/broadcast")
def api_broadcast_psbt(wallet: str, req: BroadcastPsbtRequest):
    ensure_wallet_loaded_and_registered(wallet)
    try:
        psbt_b64 = _normalize_psbt_to_base64(req.psbt)
        finalized = rpc_client.call("finalizepsbt", [psbt_b64])
        if not finalized.get("complete"):
            raise HTTPException(
                status_code=400,
                detail="PSBT 서명이 아직 완료되지 않았습니다 (finalizepsbt incomplete). 필요한 서명을 모두 병합하세요.",
            )
        raw_hex = finalized["hex"]
        txid = rpc_client.call("sendrawtransaction", [raw_hex])
        return {"ok": True, "txid": txid, "raw_hex": raw_hex}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except BitcoinRPCError as e:
        raise HTTPException(status_code=400, detail=f"트랜잭션 브로드캐스트 실패: {e}")


@app.post("/api/wallets/{wallet}/psbt/bumpfee")
def api_bump_fee_psbt(wallet: str, req: BumpFeeRequest):
    ensure_wallet_loaded_and_registered(wallet)
    try:
        tx_info = rpc_client.call("gettransaction", [req.txid], wallet=wallet)
    except BitcoinRPCError as e:
        raise HTTPException(status_code=404, detail=f"트랜잭션을 찾을 수 없습니다: {e}")

    confs = int(tx_info.get("confirmations", 0))
    if confs > 0:
        raise HTTPException(status_code=400, detail="이미 블록에 확정된 트랜잭션은 RBF 수수료 인상이 불가능합니다.")
    if confs < 0:
        raise HTTPException(status_code=400, detail="충돌(Conflicted) 상태인 트랜잭션은 RBF 수수료 인상이 불가능합니다.")
    if tx_info.get("bip125-replaceable") == "no":
        raise HTTPException(status_code=400, detail="이 트랜잭션은 RBF(BIP-125)가 비활성화되어 수수료 인상이 불가능합니다.")

    fee_rate = _validate_fee_rate(req.fee_rate_sat_vb)
    try:
        bumped = rpc_client.call("psbtbumpfee", [req.txid, {"fee_rate": fee_rate}], wallet=wallet)
    except BitcoinRPCError as e:
        raise HTTPException(status_code=400, detail=f"RBF PSBT 생성 실패 (psbtbumpfee): {e}")

    psbt_b64 = bumped.get("psbt")
    if not psbt_b64:
        errs = bumped.get("errors") or ["psbtbumpfee가 PSBT를 반환하지 않았습니다."]
        raise HTTPException(status_code=400, detail="; ".join(str(x) for x in errs))

    live_utxos = get_all_wallet_utxos(wallet)
    utxo_meta_map = get_utxo_meta_map(wallet)
    live_by_op = {f"{u['txid']}:{u['vout']}": u for u in live_utxos}

    # Detect change output index via classify_wallet_address
    changepos = -1
    try:
        decoded = rpc_client.call("decodepsbt", [psbt_b64])
        addr_map = get_address_meta_map(wallet)
        for idx, vout in enumerate(decoded.get("tx", {}).get("vout", [])):
            spk = vout.get("scriptPubKey", {})
            addr = spk.get("address") or (spk.get("addresses") or [""])[0]
            if addr and classify_wallet_address(wallet, addr, addr_map).get("is_change"):
                changepos = idx
                break
    except Exception:
        pass

    res = _build_psbt_response(
        psbt_b64,
        sats_from_btc(bumped.get("fee", 0.0)),
        changepos,
        live_by_op,
        utxo_meta_map,
        fee_rate,
    )
    res["orig_fee_sats"] = sats_from_btc(bumped.get("origfee", 0.0))
    return res


ur_decoder_sessions: Dict[str, Tuple[URPsbtDecoder, float]] = {}


@app.post("/api/psbt/ur-encode")
def api_ur_encode_psbt(req: UrEncodePsbtRequest):
    try:
        psbt_b64 = _normalize_psbt_to_base64(req.psbt_base64)
        raw_bytes = base64.b64decode(psbt_b64)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"PSBT 디코딩 실패: {e}")

    frames = encode_psbt_to_ur_frames(raw_bytes, max_fragment_len=max(40, min(200, int(req.max_fragment_len))))
    encoded_frames = []
    for idx, f_text in enumerate(frames):
        qr_res = make_qr_data_url(f_text)
        encoded_frames.append(
            {
                "index": idx + 1,
                "total": len(frames),
                "text": f_text,
                "qr_data_url": qr_res.get("data_url"),
            }
        )
    return {"total": len(encoded_frames), "frames": encoded_frames}


@app.post("/api/psbt/ur-decode-step")
def api_ur_decode_step(req: UrDecodeStepRequest):
    img = _decode_base64_image(req.image_base64)

    text = _decode_qr_from_pil(img)
    if not text:
        return {"found": False}

    clean = text.strip()
    if clean.lower().startswith("ur:"):
        sid = req.session_id or "psbt_default"
        dec = _get_or_create_ur_session(ur_decoder_sessions, sid, URPsbtDecoder)
        try:
            with _UR_SESSIONS_LOCK:
                res = dec.receive_part(clean)
        except Exception as e:
            print(f"[ur-decode-step] error: {e} | text={clean[:80]}")
            _pop_ur_session(ur_decoder_sessions, sid)
            raise HTTPException(status_code=400, detail=f"UR QR 디코딩 오류: {e}")
        if res["complete"]:
            _pop_ur_session(ur_decoder_sessions, sid)
        return {"found": True, "is_ur": True, **res}

    return {
        "found": True,
        "is_ur": False,
        "complete": True,
        "progress": 1.0,
        "received": 1,
        "total": 1,
        "psbt_base64": clean,
    }


# -----------------------------
# UTXO Flow (Bi-directional Neural DAG Graph)
# -----------------------------
@app.get("/api/wallets/{wallet}/flow")
def api_wallet_flow_graph(wallet: str, focus_outpoint: Optional[str] = None, focus_txid: Optional[str] = None):
    ensure_wallet_loaded_and_registered(wallet)
    return cached_wallet_response(
        wallet, "flow", (focus_outpoint, focus_txid),
        lambda: _build_flow_graph(wallet, focus_outpoint, focus_txid),
    )


def _build_flow_graph(wallet: str, focus_outpoint: Optional[str] = None, focus_txid: Optional[str] = None):
    meta = ensure_wallet_loaded_and_registered(wallet)
    live_utxos = get_all_wallet_utxos(wallet)
    decoded_txs = collect_wallet_decoded_txs(wallet, limit=60)
    sync_and_propagate_labels(wallet, decoded_txs, live_utxos)

    addr_map = get_address_meta_map(wallet)
    utxo_map = get_utxo_meta_map(wallet)
    tx_map = get_tx_meta_map(wallet)
    live_utxo_set = {f"{u['txid']}:{u['vout']}": u for u in live_utxos}

    nodes: Dict[str, Dict[str, Any]] = {}
    edges: List[Dict[str, Any]] = []
    edge_keys = set()

    def add_edge(src: str, dst: str, sats: int, tag: str = "Unknown", is_mixed: bool = False):
        ek = f"{src}->{dst}"
        if ek not in edge_keys:
            edge_keys.add(ek)
            edges.append(
                {
                    "id": ek,
                    "source": src,
                    "target": dst,
                    "sats": sats,
                    "source_tag": "Mixed" if is_mixed else tag,
                    "is_mixed": is_mixed,
                }
            )

    sorted_txids = sorted(
        decoded_txs.keys(),
        key=lambda tid: decoded_txs[tid].get("time") or decoded_txs[tid].get("blocktime") or 0,
    )
    try:
        tip_height = int(rpc_client.call("getblockcount") or 0)
    except Exception:
        tip_height = 0

    for txid in sorted_txids:
        dec = decoded_txs[txid]
        tm = tx_map.get(txid, {})
        tx_tag = tm.get("source_tag", "Unknown")
        tx_mixed = bool(tm.get("is_mixed", 0)) or (tx_tag == "Mixed")
        tx_node_id = f"tx:{txid}"
        tx_confs = dec.get("confirmations", 0)
        tx_blk = (tip_height - tx_confs + 1) if (tip_height > 0 and tx_confs >= 1) else None

        nodes[tx_node_id] = {
            "id": tx_node_id,
            "kind": "tx",
            "txid": txid,
            "label": f"TX // {txid[:8]}…{txid[-4:]}",
            "confirmations": tx_confs,
            "block_height": tx_blk,
            "timestamp": dec.get("time") or dec.get("blocktime") or 0,
            "vsize": dec.get("vsize", 0),
            "source_tag": "Mixed" if tx_mixed else tx_tag,
            "is_mixed": tx_mixed,
            "memo": tm.get("memo", ""),
        }

        # Process inputs (vin)
        for vin in dec.get("vin", []):
            if "coinbase" in vin:
                cb_id = f"cb:{txid}"
                nodes[cb_id] = {
                    "id": cb_id,
                    "kind": "coinbase",
                    "txid": txid,
                    "label": "COINBASE // MINING",
                    "sats": 0,
                    "source_tag": "Mining",
                    "is_mixed": False,
                    "can_trace_backward": False,
                }
                add_edge(cb_id, tx_node_id, 0, "Mining", False)
                continue

            p_txid = vin.get("txid")
            p_vout = vin.get("vout", 0)
            if not p_txid:
                continue
            p_op = f"{p_txid}:{p_vout}"
            p_node_id = f"out:{p_op}"

            # If parent tx is already in decoded_txs, its output node will be created in vout loop
            if p_txid not in decoded_txs and p_node_id not in nodes:
                # 1-hop external input node
                p_addr = ""
                p_sats = 0
                try:
                    cached_p = electrs_client.get_decoded_tx(p_txid, rpc_client, wallet=wallet)
                except Exception:
                    cached_p = get_cache(f"tx_dec:{p_txid}")
                if cached_p and p_vout < len(cached_p.get("vout", [])):
                    pv = cached_p["vout"][p_vout]
                    p_sats = sats_from_btc(pv.get("value", 0.0))
                    spk = pv.get("scriptPubKey", {})
                    p_addr = spk.get("address") or (spk.get("addresses") or [""])[0]

                um = utxo_map.get(p_op, {})
                p_tag = um.get("source_tag", "Unknown")
                p_mixed = bool(um.get("is_mixed", 0)) or (p_tag == "Mixed")
                p_confs = (cached_p or {}).get("confirmations", 0)
                p_blk = (tip_height - p_confs + 1) if (tip_height > 0 and p_confs >= 1) else None
                nodes[p_node_id] = {
                    "id": p_node_id,
                    "kind": "output",
                    "role": "external_input",
                    "outpoint": p_op,
                    "txid": p_txid,
                    "vout": p_vout,
                    "address": p_addr or um.get("address", ""),
                    "label": p_addr[:14] + "…" if p_addr else f"EXT_IN {p_txid[:8]}:{p_vout}",
                    "sats": p_sats or um.get("amount_sats", 0),
                    "btc": btc_from_sats(p_sats or um.get("amount_sats", 0)),
                    "confirmations": p_confs,
                    "block_height": p_blk,
                    "timestamp": (cached_p or {}).get("time") or (cached_p or {}).get("blocktime") or 0,
                    "is_mine": False,
                    "is_change": False,
                    "is_unspent": False,
                    "frozen": False,
                    "source_tag": "Mixed" if p_mixed else p_tag,
                    "is_mixed": p_mixed,
                    "inherited_from": um.get("inherited_from", ""),
                    "memo": um.get("memo", ""),
                    "can_trace_backward": True,
                    "can_trace_forward": False,
                }

            um_edge = utxo_map.get(p_op, {})
            e_tag = um_edge.get("source_tag", tx_tag)
            e_mixed = bool(um_edge.get("is_mixed", 0)) or (e_tag == "Mixed")
            e_sats = nodes.get(p_node_id, {}).get("sats", 0)
            add_edge(p_node_id, tx_node_id, e_sats, e_tag, e_mixed)

        # Process outputs (vout)
        for vout in dec.get("vout", []):
            n = vout.get("n", 0)
            op = f"{txid}:{n}"
            out_node_id = f"out:{op}"
            sats = sats_from_btc(vout.get("value", 0.0))
            spk = vout.get("scriptPubKey", {})
            addr = spk.get("address") or (spk.get("addresses") or [""])[0]
            script_hex = spk.get("hex", "")

            cls = classify_wallet_address(wallet, addr, addr_map) if addr else {"is_mine": False, "is_change": False}
            um = utxo_map.get(op, {})
            live_u = live_utxo_set.get(op)

            is_unspent = live_u is not None
            frozen = bool(um.get("frozen", 0)) or bool((live_u or {}).get("is_locked_core", False))
            o_tag = um.get("source_tag", addr_map.get(addr, {}).get("source_tag", "Unknown"))
            o_mixed = bool(um.get("is_mixed", 0)) or (o_tag == "Mixed")
            if o_mixed:
                o_tag = "Mixed"

            if cls["is_mine"]:
                role = "wallet_change" if cls["is_change"] else "wallet_receive"
            else:
                role = "external_output"

            nodes[out_node_id] = {
                "id": out_node_id,
                "kind": "output",
                "role": role,
                "outpoint": op,
                "txid": txid,
                "vout": n,
                "address": addr,
                "script_hex": script_hex,
                "label": addr[:14] + "…" if addr else f"OUT #{n}",
                "sats": sats,
                "btc": btc_from_sats(sats),
                "confirmations": tx_confs,
                "block_height": tx_blk,
                "timestamp": dec.get("time") or dec.get("blocktime") or 0,
                "is_mine": cls["is_mine"],
                "is_change": cls["is_change"],
                "is_unspent": is_unspent,
                "frozen": frozen,
                "source_tag": o_tag,
                "is_mixed": o_mixed,
                "inherited_from": um.get("inherited_from", ""),
                "memo": um.get("memo", ""),
                "can_trace_backward": False,
                "can_trace_forward": not is_unspent and (not cls["is_mine"] or op not in live_utxo_set),
            }
            add_edge(tx_node_id, out_node_id, sats, o_tag, o_mixed)

    return {
        "wallet": meta,
        "nodes": list(nodes.values()),
        "edges": edges,
        "focus_outpoint": focus_outpoint,
        "focus_txid": focus_txid,
    }


@app.post("/api/wallets/{wallet}/flow/trace-backward")
def api_flow_trace_backward(wallet: str, req: TraceBackwardRequest):
    """
    Expands 1 hop backward (left) from an external input node (`req.txid`).
    Uses Core `getrawtransaction` or falls back to Electrs `blockchain.transaction.get` + `decoderawtransaction`.
    """
    ensure_wallet_loaded_and_registered(wallet)
    txid = req.txid.strip()
    try:
        dec = electrs_client.get_decoded_tx(txid, rpc_client, wallet=wallet)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"이전 출처 트랜잭션 조회 실패 ({txid}): {e}")

    addr_map = get_address_meta_map(wallet)
    utxo_map = get_utxo_meta_map(wallet)
    tx_map = get_tx_meta_map(wallet)
    tm = tx_map.get(txid, {})

    new_nodes = []
    new_edges = []
    tx_node_id = f"tx:{txid}"

    new_nodes.append(
        {
            "id": tx_node_id,
            "kind": "tx",
            "txid": txid,
            "label": f"TX // {txid[:8]}…{txid[-4:]}",
            "confirmations": dec.get("confirmations", 1),
            "timestamp": dec.get("time") or dec.get("blocktime") or 0,
            "vsize": dec.get("vsize", 0),
            "source_tag": tm.get("source_tag", "Unknown"),
            "is_mixed": bool(tm.get("is_mixed", 0)),
            "memo": tm.get("memo", ""),
        }
    )

    # Parent inputs of this traced tx
    for vin in dec.get("vin", []):
        if "coinbase" in vin:
            cb_id = f"cb:{txid}"
            new_nodes.append(
                {
                    "id": cb_id,
                    "kind": "coinbase",
                    "txid": txid,
                    "label": "COINBASE // MINING",
                    "sats": 0,
                    "source_tag": "Mining",
                    "is_mixed": False,
                    "can_trace_backward": False,
                }
            )
            new_edges.append(
                {"id": f"{cb_id}->{tx_node_id}", "source": cb_id, "target": tx_node_id, "sats": 0, "source_tag": "Mining", "is_mixed": False}
            )
            continue

        p_txid = vin.get("txid")
        p_vout = vin.get("vout", 0)
        if not p_txid:
            continue
        p_op = f"{p_txid}:{p_vout}"
        p_node_id = f"out:{p_op}"
        p_addr = ""
        p_sats = 0
        try:
            p_dec = electrs_client.get_decoded_tx(p_txid, rpc_client, wallet=wallet)
            if p_dec and p_vout < len(p_dec.get("vout", [])):
                pv = p_dec["vout"][p_vout]
                p_sats = sats_from_btc(pv.get("value", 0.0))
                spk = pv.get("scriptPubKey", {})
                p_addr = spk.get("address") or (spk.get("addresses") or [""])[0]
        except Exception:
            pass

        um = utxo_map.get(p_op, {})
        final_sats = p_sats or um.get("amount_sats", 0)
        final_addr = p_addr or um.get("address", "")
        new_nodes.append(
            {
                "id": p_node_id,
                "kind": "output",
                "role": "external_input",
                "outpoint": p_op,
                "txid": p_txid,
                "vout": p_vout,
                "address": final_addr,
                "label": final_addr[:14] + "…" if final_addr else f"EXT_IN {p_txid[:8]}:{p_vout}",
                "sats": final_sats,
                "btc": btc_from_sats(final_sats),
                "is_mine": False,
                "is_change": False,
                "is_unspent": False,
                "frozen": False,
                "source_tag": um.get("source_tag", "Unknown"),
                "is_mixed": bool(um.get("is_mixed", 0)),
                "memo": um.get("memo", ""),
                "can_trace_backward": True,
                "can_trace_forward": False,
            }
        )
        new_edges.append(
            {
                "id": f"{p_node_id}->{tx_node_id}",
                "source": p_node_id,
                "target": tx_node_id,
                "sats": final_sats,
                "source_tag": um.get("source_tag", "Unknown"),
                "is_mixed": bool(um.get("is_mixed", 0)),
            }
        )

    # Outputs of this traced tx (connecting to the existing child node)
    for vout in dec.get("vout", []):
        n = vout.get("n", 0)
        op = f"{txid}:{n}"
        out_node_id = f"out:{op}"
        sats = sats_from_btc(vout.get("value", 0.0))
        spk = vout.get("scriptPubKey", {})
        addr = spk.get("address") or (spk.get("addresses") or [""])[0]
        script_hex = spk.get("hex", "")
        cls = classify_wallet_address(wallet, addr, addr_map) if addr else {"is_mine": False, "is_change": False}
        um = utxo_map.get(op, {})
        tag = um.get("source_tag", "Unknown")
        mixed = bool(um.get("is_mixed", 0)) or (tag == "Mixed")

        new_nodes.append(
            {
                "id": out_node_id,
                "kind": "output",
                "role": ("wallet_change" if cls["is_change"] else "wallet_receive") if cls["is_mine"] else "external_input",
                "outpoint": op,
                "txid": txid,
                "vout": n,
                "address": addr,
                "script_hex": script_hex,
                "label": addr[:14] + "…" if addr else f"OUT #{n}",
                "sats": sats,
                "btc": btc_from_sats(sats),
                "is_mine": cls["is_mine"],
                "is_change": cls["is_change"],
                "is_unspent": False,
                "frozen": False,
                "source_tag": "Mixed" if mixed else tag,
                "is_mixed": mixed,
                "memo": um.get("memo", ""),
                "can_trace_backward": False,
                "can_trace_forward": (req.vout is None or n != req.vout) and not cls["is_mine"],
            }
        )
        new_edges.append(
            {
                "id": f"{tx_node_id}->{out_node_id}",
                "source": tx_node_id,
                "target": out_node_id,
                "sats": sats,
                "source_tag": "Mixed" if mixed else tag,
                "is_mixed": mixed,
            }
        )

    return {"nodes": new_nodes, "edges": new_edges}


@app.post("/api/wallets/{wallet}/flow/trace-forward")
def api_flow_trace_forward(wallet: str, req: TraceForwardRequest):
    """
    Uses local Electrs `blockchain.scripthash.get_history` (SHA-256 reversed bytes of scriptPubKey)
    to find which downstream transaction spent `req.txid:req.vout` and expands 1 hop forward (right).
    """
    ensure_wallet_loaded_and_registered(wallet)
    target_txid = req.txid.strip()
    target_vout = int(req.vout)
    target_op = f"{target_txid}:{target_vout}"
    src_node_id = f"out:{target_op}"

    script_hex = req.script_hex.strip()
    address = req.address.strip()

    if not script_hex and not address:
        try:
            p_dec = electrs_client.get_decoded_tx(target_txid, rpc_client, wallet=wallet)
            if target_vout < len(p_dec.get("vout", [])):
                spk = p_dec["vout"][target_vout].get("scriptPubKey", {})
                script_hex = spk.get("hex", "")
                address = spk.get("address") or (spk.get("addresses") or [""])[0]
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"출력 스크립트 조회 실패: {e}")

    try:
        scripthash = electrs_client.address_to_scripthash(address, rpc_client, script_hex=script_hex)
        history = electrs_client.get_scripthash_history(scripthash, use_cache=False)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Electrs 스크립트 해시 이력 조회 실패: {e}")

    MAX_FORWARD_SCAN = 100
    scan_history = history
    truncated = False
    if len(history) > MAX_FORWARD_SCAN:
        truncated = True
        t_idx = next((i for i, h in enumerate(history) if h.get("tx_hash") == target_txid), 0)
        scan_history = history[t_idx : t_idx + MAX_FORWARD_SCAN]

    spending_dec = None
    spending_txid = None

    for h in scan_history:
        cand_txid = h.get("tx_hash")
        if not cand_txid or cand_txid == target_txid:
            continue
        try:
            cand_dec = electrs_client.get_decoded_tx(cand_txid, rpc_client, wallet=wallet)
            for vin in cand_dec.get("vin", []):
                if vin.get("txid") == target_txid and int(vin.get("vout", -1)) == target_vout:
                    spending_dec = cand_dec
                    spending_txid = cand_txid
                    break
            if spending_dec:
                break
        except Exception:
            continue

    if not spending_dec or not spending_txid:
        msg = (
            f"이 주소의 이력이 많아({len(history)}건) 최근 {MAX_FORWARD_SCAN}건 범위에서 소비 내역을 찾지 못했습니다."
            if truncated
            else "해당 출력은 아직 외부에서 소비(Spend)되지 않은 미사용 상태입니다."
        )
        return {
            "spent": False,
            "nodes": [],
            "edges": [],
            "message": msg,
        }

    addr_map = get_address_meta_map(wallet)
    utxo_map = get_utxo_meta_map(wallet)
    parent_um = utxo_map.get(target_op, {})
    inherited_tag = parent_um.get("source_tag", "Unknown")
    inherited_mixed = bool(parent_um.get("is_mixed", 0)) or (inherited_tag == "Mixed")

    tx_node_id = f"tx:{spending_txid}"
    new_nodes = [
        {
            "id": tx_node_id,
            "kind": "tx",
            "txid": spending_txid,
            "label": f"EXT_TX // {spending_txid[:8]}…{spending_txid[-4:]}",
            "confirmations": spending_dec.get("confirmations", 1),
            "timestamp": spending_dec.get("time") or spending_dec.get("blocktime") or 0,
            "vsize": spending_dec.get("vsize", 0),
            "source_tag": "Mixed" if inherited_mixed else inherited_tag,
            "is_mixed": inherited_mixed,
            "memo": "",
        }
    ]
    new_edges = [
        {
            "id": f"{src_node_id}->{tx_node_id}",
            "source": src_node_id,
            "target": tx_node_id,
            "sats": parent_um.get("amount_sats", 0),
            "source_tag": "Mixed" if inherited_mixed else inherited_tag,
            "is_mixed": inherited_mixed,
        }
    ]

    for vout in spending_dec.get("vout", []):
        n = vout.get("n", 0)
        op = f"{spending_txid}:{n}"
        out_node_id = f"out:{op}"
        sats = sats_from_btc(vout.get("value", 0.0))
        spk = vout.get("scriptPubKey", {})
        addr = spk.get("address") or (spk.get("addresses") or [""])[0]
        s_hex = spk.get("hex", "")
        cls = classify_wallet_address(wallet, addr, addr_map) if addr else {"is_mine": False, "is_change": False}

        new_nodes.append(
            {
                "id": out_node_id,
                "kind": "output",
                "role": ("wallet_change" if cls["is_change"] else "wallet_receive") if cls["is_mine"] else "external_output",
                "outpoint": op,
                "txid": spending_txid,
                "vout": n,
                "address": addr,
                "script_hex": s_hex,
                "label": addr[:14] + "…" if addr else f"EXT_OUT #{n}",
                "sats": sats,
                "btc": btc_from_sats(sats),
                "is_mine": cls["is_mine"],
                "is_change": cls["is_change"],
                "is_unspent": False,
                "frozen": False,
                "source_tag": "Mixed" if inherited_mixed else inherited_tag,
                "is_mixed": inherited_mixed,
                "memo": "",
                "can_trace_backward": False,
                "can_trace_forward": not cls["is_mine"],
            }
        )
        new_edges.append(
            {
                "id": f"{tx_node_id}->{out_node_id}",
                "source": tx_node_id,
                "target": out_node_id,
                "sats": sats,
                "source_tag": "Mixed" if inherited_mixed else inherited_tag,
                "is_mixed": inherited_mixed,
            }
        )

    return {"spent": True, "spending_txid": spending_txid, "nodes": new_nodes, "edges": new_edges}


# -----------------------------
# Static Frontend Serving
# -----------------------------
if os.path.isdir(FRONTEND_DIR):
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/")
def serve_index():
    return FileResponse(
        os.path.join(FRONTEND_DIR, "index.html"),
        headers={"Cache-Control": "no-store"},
    )
