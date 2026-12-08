"""
Node-load reduction helpers (keeps the Bitcoin Core watch-only wallet as the single source of truth).

1. find_first_use_height(): Electrs address history -> earliest block the wallet was used,
   so importdescriptors / rescanblockchain start there instead of genesis.
2. cached_wallet_response(): returns the previous response while the wallet fingerprint
   (best block, txcount, scan state, app write version, network epoch) is unchanged.
3. ensure-wallet / fee-estimate short-lived caches.
"""
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from backend.rpc import electrs_client, get_network_epoch, rpc_client

PROBE_GAP = 50
PROBE_BATCH = 50
PROBE_MAX_INDEX = 1000  # matches importdescriptors range [0, 1000]
TIMESTAMP_MARGIN_SEC = 7200

_LOCK = threading.RLock()
_META_VERSION = 0
_RESP_CACHE: Dict[Tuple[Any, ...], Tuple[Tuple[Any, ...], float, Any]] = {}
_RESP_TTL_SEC = 120.0
_FEE_CACHE: Dict[Tuple[str, int], Tuple[float, Dict[str, Any]]] = {}
_FEE_TTL_SEC = 60.0
_WALLET_READY: Dict[str, Tuple[int, int, float]] = {}
_WALLET_READY_TTL_SEC = 30.0


# -----------------------------
# 1. Smart scan start point
# -----------------------------
def _with_checksum(desc: str) -> str:
    if "#" in desc:
        return desc
    return rpc_client.call("getdescriptorinfo", [desc])["descriptor"]


def _expand_multipath(desc: str) -> List[str]:
    base = desc.split("#")[0]
    if "<0;1>" in base:
        return [base.replace("<0;1>", "0"), base.replace("<0;1>", "1")]
    return [desc]


def _probe_descriptor(desc: str, tip_height: int) -> Optional[int]:
    """Returns earliest confirmed height for one descriptor (tip for mempool-only), None if unused."""
    desc = _with_checksum(desc)
    is_range = "*" in desc.split("#")[0]
    earliest: Optional[int] = None
    idx = 0
    unused_run = 0
    while True:
        if is_range:
            end = min(idx + PROBE_BATCH - 1, PROBE_MAX_INDEX)
            addrs = rpc_client.call("deriveaddresses", [desc, [idx, end]]) or []
        else:
            end = idx
            addrs = rpc_client.call("deriveaddresses", [desc]) or []
        if not isinstance(addrs, list) or not addrs:
            raise RuntimeError("deriveaddresses returned no addresses")
        infos = rpc_client.call_batch("validateaddress", [[a] for a in addrs])
        if len(infos) != len(addrs):
            raise RuntimeError("validateaddress batch size mismatch")
        scripthashes = []
        for info in infos:
            spk = (info or {}).get("scriptPubKey")
            if not spk:
                raise RuntimeError("validateaddress returned no scriptPubKey")
            scripthashes.append(electrs_client.script_hex_to_scripthash(spk))
        histories = electrs_client.call_many("blockchain.scripthash.get_history", [[sh] for sh in scripthashes])
        for hist in histories:
            if hist is None:
                raise RuntimeError("electrs get_history failed")
            if not hist:
                unused_run += 1
                continue
            unused_run = 0
            for item in hist:
                h = int(item.get("height") or 0)
                cand = h if h > 0 else tip_height
                if earliest is None or cand < earliest:
                    earliest = cand
        if not is_range or unused_run >= PROBE_GAP or end >= PROBE_MAX_INDEX:
            return earliest
        idx = end + 1


def find_first_use_height(descriptors: List[str]) -> Dict[str, Any]:
    """
    {"ok": False}                      -> probe failed (caller keeps original behaviour)
    {"ok": True, "height": None}       -> no on-chain history at all
    {"ok": True, "height": int}        -> earliest block height touching the wallet
    """
    try:
        tip = int(rpc_client.call("getblockcount", timeout=5.0) or 0)
        earliest: Optional[int] = None
        expanded: List[str] = []
        for d in descriptors:
            if d:
                expanded.extend(_expand_multipath(d))
        if not expanded:
            return {"ok": False, "error": "no descriptors"}
        for d in expanded:
            h = _probe_descriptor(d, tip)
            if h is not None and (earliest is None or h < earliest):
                earliest = h
        return {"ok": True, "height": earliest, "tip": tip}
    except Exception as e:
        print(f"[first_use_probe] fallback: {e}")
        return {"ok": False, "error": str(e)}


def height_to_scan_timestamp(height: int) -> int:
    bhash = rpc_client.call("getblockhash", [int(height)])
    header = rpc_client.call("getblockheader", [bhash])
    anchor = int(header.get("mediantime") or header.get("time", 0))
    return max(0, anchor - TIMESTAMP_MARGIN_SEC)


def timestamp_to_height(target_ts: int) -> int:
    """Binary-searches the earliest block height whose mediantime/time >= target_ts. Falls back to 0."""
    ts = int(target_ts or 0)
    if ts <= 0:
        return 0
    try:
        hi = int(rpc_client.call("getblockcount", timeout=5.0) or 0)
        lo = 0
        ans = hi
        while lo <= hi:
            mid = (lo + hi) // 2
            bhash = rpc_client.call("getblockhash", [mid])
            header = rpc_client.call("getblockheader", [bhash])
            blk_ts = int(header.get("mediantime") or header.get("time", 0))
            if blk_ts >= ts:
                ans = mid
                hi = mid - 1
            else:
                lo = mid + 1
        return max(0, ans)
    except Exception:
        return 0


def optimize_import_timestamp(scan_ts: Any, descriptors: List[str]) -> Tuple[Any, Dict[str, Any]]:
    """Raises the importdescriptors timestamp to the wallet's first use. 'now' is left untouched."""
    if scan_ts == "now":
        return scan_ts, {"optimized": False}
    probe = find_first_use_height(descriptors)
    if not probe.get("ok"):
        return scan_ts, {"optimized": False, "reason": probe.get("error")}
    if probe["height"] is None:
        return "now", {"optimized": True, "first_use_height": None}
    try:
        ts = height_to_scan_timestamp(probe["height"])
    except Exception as e:
        return scan_ts, {"optimized": False, "reason": str(e)}
    return max(int(scan_ts), ts), {"optimized": True, "first_use_height": probe["height"]}


# -----------------------------
# 2. Change-detection response cache
# -----------------------------
def bump_meta_version():
    global _META_VERSION
    with _LOCK:
        _META_VERSION += 1
        _RESP_CACHE.clear()


def wallet_fingerprint(wallet: str, winfo: Optional[Dict[str, Any]] = None) -> Tuple[Any, ...]:
    if winfo is None:
        winfo = rpc_client.call("getwalletinfo", wallet=wallet, timeout=5.0) or {}
    best = rpc_client.call("getbestblockhash", timeout=5.0)
    scanning = winfo.get("scanning")
    scan_key = round(float(scanning.get("progress", 0)), 3) if isinstance(scanning, dict) else bool(scanning)
    with _LOCK:
        ver = _META_VERSION
    return (get_network_epoch(), ver, best, winfo.get("txcount"), scan_key)


def cached_wallet_response(
    wallet: str,
    endpoint: str,
    params: Tuple[Any, ...],
    builder: Callable[[], Any],
    winfo: Optional[Dict[str, Any]] = None,
) -> Any:
    key = (wallet, endpoint, params)
    try:
        fp = wallet_fingerprint(wallet, winfo)
    except Exception:
        return builder()
    now = time.time()
    with _LOCK:
        hit = _RESP_CACHE.get(key)
        if hit and hit[0] == fp and now - hit[1] < _RESP_TTL_SEC:
            return hit[2]
    value = builder()
    with _LOCK:
        _RESP_CACHE[key] = (fp, now, value)
    return value


# -----------------------------
# 3. Small TTL caches
# -----------------------------
def wallet_ready_cached(wallet: str) -> bool:
    with _LOCK:
        hit = _WALLET_READY.get(wallet)
        ver = _META_VERSION
    return bool(hit and hit[0] == get_network_epoch() and hit[1] == ver and time.time() - hit[2] < _WALLET_READY_TTL_SEC)


def mark_wallet_ready(wallet: str):
    with _LOCK:
        _WALLET_READY[wallet] = (get_network_epoch(), _META_VERSION, time.time())


def get_cached_fees(host: str, port: int) -> Optional[Dict[str, Any]]:
    with _LOCK:
        hit = _FEE_CACHE.get((host, port))
    if hit and time.time() - hit[0] < _FEE_TTL_SEC:
        return dict(hit[1])
    return None


def set_cached_fees(host: str, port: int, fees: Dict[str, Any]):
    with _LOCK:
        _FEE_CACHE[(host, port)] = (time.time(), dict(fees))
