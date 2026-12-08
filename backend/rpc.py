import hashlib
import json
import os
import re
import socket
import sys
import threading
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple
import requests
from dotenv import load_dotenv

from backend.db import (
    BASE_DIR as _DATA_DIR,
    get_app_setting,
    get_cache,
    is_vault_unlocked,
    set_app_setting,
    set_cache,
)

if getattr(sys, "frozen", False):
    load_dotenv(os.path.join(_DATA_DIR, ".env"))
else:
    load_dotenv()

NODE_HOST = os.getenv("NODE_HOST", "umbrel.local")
NODE_HOST_LOCAL = os.getenv("NODE_HOST_LOCAL", "umbrel.local").strip()
NODE_HOST_VPN = os.getenv("NODE_HOST_VPN", "").strip() or (NODE_HOST if NODE_HOST != NODE_HOST_LOCAL else "")
RPC_PORT = int(os.getenv("RPC_PORT", "8332"))
RPC_USER = os.getenv("RPC_USER", "umbrel")
_BOOT_ENV_RPC_PASS = os.getenv("RPC_PASS", "").strip()
RPC_PASS = ""
ELECTRS_PORT = int(os.getenv("ELECTRS_PORT", "50001"))

ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"

# SLIP-132 version magic bytes
XPUB_VERSION = b"\x04\x88\xb2\x1e"
TPUB_VERSION = b"\x04\x35\x87\xcf"
SLIP132_MAINNET_PREFIXES = {"xpub", "ypub", "zpub", "Ypub", "Zpub"}
SLIP132_TESTNET_PREFIXES = {"tpub", "upub", "vpub", "Upub", "Vpub"}
SLIP132_PREFIXES = {p: p for p in (SLIP132_MAINNET_PREFIXES | SLIP132_TESTNET_PREFIXES)}

WALLET_SPECS = {
    "bip44_legacy": {
        "label": "레거시 (BIP44)",
        "badge": "BIP44 Legacy",
        "address_type": "legacy",
        "allowed_prefixes": ["xpub", "tpub"],
        "is_multisig": False,
        "template_recv": "pkh({key}/0/*)",
        "template_change": "pkh({key}/1/*)",
    },
    "bip49_nested_segwit": {
        "label": "네스티드 세그윗 (BIP49)",
        "badge": "BIP49 Nested SegWit",
        "address_type": "p2sh-segwit",
        "allowed_prefixes": ["ypub", "xpub", "upub", "tpub"],
        "is_multisig": False,
        "template_recv": "sh(wpkh({key}/0/*))",
        "template_change": "sh(wpkh({key}/1/*))",
    },
    "bip84_native_segwit": {
        "label": "네이티브 세그윗 (BIP84)",
        "badge": "BIP84 Native SegWit",
        "address_type": "bech32",
        "allowed_prefixes": ["zpub", "xpub", "vpub", "tpub"],
        "is_multisig": False,
        "template_recv": "wpkh({key}/0/*)",
        "template_change": "wpkh({key}/1/*)",
    },
    "bip86_taproot": {
        "label": "탭루트 (BIP86)",
        "badge": "BIP86 Taproot",
        "address_type": "bech32m",
        "allowed_prefixes": ["xpub", "tpub"],
        "is_multisig": False,
        "template_recv": "tr({key}/0/*)",
        "template_change": "tr({key}/1/*)",
    },
    "bip48_p2wsh_multisig": {
        "label": "다중서명 - 네이티브 세그윗 (BIP48 P2WSH)",
        "badge": "BIP48 P2WSH Multisig",
        "address_type": "bech32",
        "allowed_prefixes": ["Zpub", "xpub", "Vpub", "tpub"],
        "is_multisig": True,
        "template_recv": "wsh(sortedmulti({m},{keys_0}))",
        "template_change": "wsh(sortedmulti({m},{keys_1}))",
    },
    "bip48_p2sh_p2wsh_multisig": {
        "label": "다중서명 - 네스티드 세그윗 (BIP48 P2SH-P2WSH)",
        "badge": "BIP48 P2SH-P2WSH Multisig",
        "address_type": "p2sh-segwit",
        "allowed_prefixes": ["Ypub", "xpub", "Upub", "tpub"],
        "is_multisig": True,
        "template_recv": "sh(wsh(sortedmulti({m},{keys_0})))",
        "template_change": "sh(wsh(sortedmulti({m},{keys_1})))",
    },
    "legacy_p2sh_multisig": {
        "label": "다중서명 - 레거시 (P2SH)",
        "badge": "P2SH Legacy Multisig",
        "address_type": "legacy",
        "allowed_prefixes": ["xpub", "tpub"],
        "is_multisig": True,
        "template_recv": "sh(sortedmulti({m},{keys_0}))",
        "template_change": "sh(sortedmulti({m},{keys_1}))",
    },
}


def base58_decode(s: str) -> bytes:
    num = 0
    for char in s:
        if char not in ALPHABET:
            raise ValueError(f"유효하지 않은 Base58 문자입니다: {char}")
        num = num * 58 + ALPHABET.index(char)
    raw_body = num.to_bytes((num.bit_length() + 7) // 8, "big") if num else b""
    pad = len(s) - len(s.lstrip("1"))
    raw = (b"\x00" * pad) + raw_body
    if len(raw) != 82:
        raise ValueError("확장 공개키 길이가 올바르지 않습니다.")
    payload, checksum = raw[:-4], raw[-4:]
    expected = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    if checksum != expected:
        raise ValueError("확장 공개키 체크섬이 올바르지 않습니다.")
    return payload


def base58_encode_check(payload: bytes) -> str:
    checksum = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    full = payload + checksum
    n = int.from_bytes(full, "big")
    res = ""
    while n > 0:
        n, r = divmod(n, 58)
        res = ALPHABET[r] + res
    pad = len(full) - len(full.lstrip(b"\x00"))
    return ("1" * pad) + res


def convert_to_xpub(ext_key: str) -> Tuple[str, str]:
    """
    Converts ypub / zpub / Ypub / Zpub / xpub to standard xpub (0x0488b21e),
    and upub / vpub / Upub / Vpub / tpub to standard tpub (0x043587cf).
    Returns (converted_key_str, original_prefix).
    """
    key = ext_key.strip()
    prefix = key[:4]
    if prefix not in SLIP132_PREFIXES:
        raise ValueError(
            f"지원하지 않는 공개키 접두사입니다 ({prefix}). "
            "xpub/ypub/zpub/Ypub/Zpub 또는 tpub/upub/vpub/Upub/Vpub만 허용됩니다."
        )
    payload = base58_decode(key)
    if prefix in ("xpub", "tpub"):
        return key, prefix
    target_version = TPUB_VERSION if prefix in SLIP132_TESTNET_PREFIXES else XPUB_VERSION
    new_payload = target_version + payload[4:]
    return base58_encode_check(new_payload), prefix


def format_origin_and_key(xpub: str, fingerprint: str = "", derivation_path: str = "") -> str:
    fp = (fingerprint or "").strip().lower()
    path = (derivation_path or "").strip()
    if not fp and not path:
        return xpub
    if fp and not re.fullmatch(r"[0-9a-f]{8}", fp):
        raise ValueError("마스터 핑거프린트는 8자리 16진수(예: 73c5da0a)여야 합니다.")
    if path and not fp:
        raise ValueError("파생 경로를 지정할 때는 8자리 마스터 핑거프린트가 필요합니다.")
    path = path.lstrip("m/").lstrip("/").replace("'", "h")
    if fp and path:
        return f"[{fp}/{path}]{xpub}"
    return f"[{fp}]{xpub}"


def infer_script_type_from_key(prefix: str, derivation_path: str = "", signer_count: int = 1) -> str:
    """
    Infers the most likely script_type from SLIP-132 prefix, derivation path, and signer count.
    """
    if prefix in ("zpub", "vpub"):
        return "bip84_native_segwit"
    if prefix in ("ypub", "upub"):
        return "bip49_nested_segwit"
    if prefix in ("Zpub", "Vpub"):
        return "bip48_p2wsh_multisig"
    if prefix in ("Ypub", "Upub"):
        return "bip48_p2sh_p2wsh_multisig"

    p = (derivation_path or "").strip().lower().replace("'", "h").rstrip("/")
    segs = [s for s in p.split("/") if s and s != "m"]
    purpose = segs[0] if segs else ""
    if purpose == "86h":
        return "bip86_taproot"
    if purpose == "84h":
        return "bip84_native_segwit"
    if purpose == "49h":
        return "bip49_nested_segwit"
    if purpose == "44h":
        return "bip44_legacy"
    if purpose == "45h":
        return "legacy_p2sh_multisig"
    if purpose == "48h":
        if (len(segs) >= 4 and segs[3] == "1h") or (len(segs) < 4 and p.endswith("/1h")):
            return "bip48_p2sh_p2wsh_multisig"
        return "bip48_p2wsh_multisig"

    return "bip48_p2wsh_multisig" if signer_count >= 2 else "bip84_native_segwit"


def extract_mfp_from_descriptors(descriptors: List[str]) -> str:
    """
    Extracts unique Master Fingerprints (8-char hex) from descriptor origin blocks, e.g. [73c5da0a/84h/0h/0h].
    """
    found = []
    for d in descriptors or []:
        for m in re.findall(r"\[([0-9a-fA-F]{8})(?:/|\])", d):
            up = m.upper()
            if up not in found:
                found.append(up)
    return ", ".join(found)


_NET_LOCK = threading.RLock()
_NET_EPOCH = 1
_TXINDEX_STATE: Dict[int, bool] = {}
_IDEMPOTENT_READ_RPCS = frozenset(
    {
        "getblockchaininfo",
        "getbestblockhash",
        "getblockcount",
        "getblockhash",
        "getblockheader",
        "getindexinfo",
        "estimatesmartfee",
        "listwallets",
        "listwalletdir",
        "getwalletinfo",
        "getbalances",
        "listunspent",
        "listlockunspent",
        "listtransactions",
        "gettransaction",
        "getrawtransaction",
        "decoderawtransaction",
        "listdescriptors",
        "getdescriptorinfo",
        "deriveaddresses",
        "validateaddress",
        "getaddressinfo",
        "listreceivedbyaddress",
        "gettxout",
    }
)
_VALID_HOST_RE = re.compile(r"^[A-Za-z0-9.\-:\[\]]+$")


def get_network_epoch() -> int:
    with _NET_LOCK:
        return _NET_EPOCH


def _validate_host_str(host: str, field_name: str, allow_empty: bool = False) -> str:
    if "\r" in host or "\n" in host or "\x00" in host:
        raise ValueError(f"{field_name}에 허용되지 않는 제어 문자가 포함되어 있습니다.")
    cleaned = host.strip()
    if not cleaned:
        if allow_empty:
            return ""
        raise ValueError(f"{field_name}을(를) 입력하세요.")
    if not _VALID_HOST_RE.fullmatch(cleaned):
        raise ValueError(f"유효하지 않은 {field_name} 형식입니다: {cleaned}")
    return cleaned


class BitcoinRPCError(RuntimeError):
    def __init__(self, message: str, code: int = -1):
        super().__init__(message)
        self.code = code


class BitcoinRPC:
    def __init__(self):
        self.host = NODE_HOST
        self.port = RPC_PORT
        self.user = RPC_USER
        self.password = RPC_PASS
        self._local = threading.local()

    def get_connection_params(self) -> Tuple[str, int, str, str, int]:
        with _NET_LOCK:
            return self.host, self.port, self.user, self.password, _NET_EPOCH

    def _reset_thread_session(self):
        cur_sess = getattr(self._local, "session", None)
        if cur_sess is not None:
            try:
                cur_sess.close()
            except Exception:
                pass
        self._local.session = None
        self._local.session_key = None

    def _get_thread_session(self, key: Tuple[int, str, int]) -> requests.Session:
        cur_key = getattr(self._local, "session_key", None)
        cur_sess = getattr(self._local, "session", None)
        if cur_sess is not None and cur_key == key:
            return cur_sess
        if cur_sess is not None:
            try:
                cur_sess.close()
            except Exception:
                pass
        new_sess = requests.Session()
        self._local.session = new_sess
        self._local.session_key = key
        return new_sess

    def call(
        self,
        method: str,
        params: Optional[List[Any]] = None,
        wallet: Optional[str] = None,
        timeout: float = 25.0,
        host_override: Optional[str] = None,
        port_override: Optional[int] = None,
        auth_override: Optional[Tuple[str, str]] = None,
    ) -> Any:
        snap_host, snap_port, snap_user, snap_pass, snap_epoch = self.get_connection_params()
        host = host_override if host_override is not None else snap_host
        port = port_override if port_override is not None else snap_port
        user, password = auth_override if auth_override is not None else (snap_user, snap_pass)

        if not host:
            raise BitcoinRPCError("노드 호스트가 설정되어 있지 않습니다.")

        url = f"http://{host}:{port}/"
        if wallet:
            url += f"wallet/{urllib.parse.quote(wallet, safe='')}"
        payload = {
            "jsonrpc": "1.0",
            "id": "cyber_watchonly",
            "method": method,
            "params": params if params is not None else [],
        }
        attempts = 2 if method in _IDEMPOTENT_READ_RPCS else 1
        res = None
        for attempt in range(attempts):
            sess = self._get_thread_session((snap_epoch, host, port))
            try:
                res = sess.post(url, json=payload, auth=(user, password), timeout=timeout)
                break
            except requests.exceptions.ConnectionError as e:
                # Stale keep-alive sockets over Tailscale/VPN fail with ConnectionError; reset & retry once
                self._reset_thread_session()
                if attempt + 1 < attempts:
                    continue
                raise BitcoinRPCError(f"Bitcoin Core RPC 연결 실패 ({host}:{port}): {e}")
            except requests.RequestException as e:
                self._reset_thread_session()
                raise BitcoinRPCError(f"Bitcoin Core RPC 연결 실패 ({host}:{port}): {e}")
        try:
            data = res.json()
        except Exception:
            try:
                res.raise_for_status()
            except requests.RequestException as e:
                raise BitcoinRPCError(f"Bitcoin Core RPC HTTP 오류 ({host}:{port}): {e}")
            raise BitcoinRPCError("Bitcoin Core RPC 응답 파싱 실패")
        if data.get("error"):
            err = data["error"]
            raise BitcoinRPCError(err.get("message", str(err)), err.get("code", -1))
        return data.get("result")

    def call_batch(
        self,
        method: str,
        params_list: List[List[Any]],
        wallet: Optional[str] = None,
        timeout: float = 25.0,
    ) -> List[Any]:
        """JSON-RPC batch: one HTTP round-trip for many calls of the same method. Per-item errors -> None."""
        if not params_list:
            return []
        snap_host, snap_port, snap_user, snap_pass, snap_epoch = self.get_connection_params()
        if not snap_host:
            raise BitcoinRPCError("노드 호스트가 설정되어 있지 않습니다.")
        url = f"http://{snap_host}:{snap_port}/"
        if wallet:
            url += f"wallet/{urllib.parse.quote(wallet, safe='')}"
        payload = [
            {"jsonrpc": "1.0", "id": i, "method": method, "params": p}
            for i, p in enumerate(params_list)
        ]
        attempts = 2 if method in _IDEMPOTENT_READ_RPCS else 1
        data = None
        for attempt in range(attempts):
            sess = self._get_thread_session((snap_epoch, snap_host, snap_port))
            try:
                res = sess.post(url, json=payload, auth=(snap_user, snap_pass), timeout=timeout)
                data = res.json()
                break
            except requests.exceptions.ConnectionError as e:
                self._reset_thread_session()
                if attempt + 1 < attempts:
                    continue
                raise BitcoinRPCError(f"Bitcoin Core RPC batch 실패 ({snap_host}:{snap_port}): {e}")
            except Exception as e:
                self._reset_thread_session()
                raise BitcoinRPCError(f"Bitcoin Core RPC batch 실패 ({snap_host}:{snap_port}): {e}")
        if not isinstance(data, list):
            raise BitcoinRPCError("Bitcoin Core RPC batch 응답 형식 오류")
        out: List[Any] = [None] * len(params_list)
        for item in data:
            idx = item.get("id")
            if isinstance(idx, int) and 0 <= idx < len(out) and not item.get("error"):
                out[idx] = item.get("result")
        return out

    def has_txindex(self) -> bool:
        """Checks `getindexinfo` once per network epoch. Unknown -> True (keeps previous behaviour)."""
        epoch = get_network_epoch()
        cached = _TXINDEX_STATE.get(epoch)
        if cached is not None:
            return cached
        try:
            info = self.call("getindexinfo", timeout=5.0) or {}
            val = "txindex" in info
        except Exception:
            return True
        _TXINDEX_STATE.clear()
        _TXINDEX_STATE[epoch] = val
        return val

    def detect_wallet_meta_from_node(self, wallet_name: str) -> Dict[str, Any]:
        """
        Inspects `listdescriptors` on an existing node wallet to auto-detect script_type, address_type, and M-of-N.
        """
        try:
            res = self.call("listdescriptors", [], wallet=wallet_name)
            descs = [d.get("desc", "") for d in res.get("descriptors", [])]
        except Exception:
            descs = []

        script_type = "bip84_native_segwit"
        address_type = "bech32"
        label_badge = "BIP84 Native SegWit"
        is_multisig = False
        m_req = 1
        n_tot = 1

        primary = next((d for d in descs if "/0/*" in d or "<0;1>/*" in d), descs[0] if descs else "")
        if primary:
            multi_match = re.search(r"(?:sortedmulti|multi)\((\d+),([^)]+)\)", primary)
            if multi_match:
                is_multisig = True
                m_req = int(multi_match.group(1))
                n_tot = len(multi_match.group(2).split(","))
                if primary.startswith(("sh(wsh(sortedmulti(", "sh(wsh(multi(")):
                    script_type = "bip48_p2sh_p2wsh_multisig"
                    address_type = "p2sh-segwit"
                    label_badge = f"{m_req}-of-{n_tot} Nested Multisig"
                elif primary.startswith(("wsh(sortedmulti(", "wsh(multi(")):
                    script_type = "bip48_p2wsh_multisig"
                    address_type = "bech32"
                    label_badge = f"{m_req}-of-{n_tot} Native Multisig"
                else:
                    script_type = "legacy_p2sh_multisig"
                    address_type = "legacy"
                    label_badge = f"{m_req}-of-{n_tot} Legacy Multisig"
            elif primary.startswith("tr("):
                script_type = "bip86_taproot"
                address_type = "bech32m"
                label_badge = "BIP86 Taproot"
            elif primary.startswith("sh(wpkh("):
                script_type = "bip49_nested_segwit"
                address_type = "p2sh-segwit"
                label_badge = "BIP49 Nested SegWit"
            elif primary.startswith("pkh("):
                script_type = "bip44_legacy"
                address_type = "legacy"
                label_badge = "BIP44 Legacy"
            elif primary.startswith("wpkh("):
                script_type = "bip84_native_segwit"
                address_type = "bech32"
                label_badge = "BIP84 Native SegWit"

        return {
            "name": wallet_name,
            "script_type": script_type,
            "address_type": address_type,
            "label_badge": label_badge,
            "is_multisig": is_multisig,
            "m_required": m_req,
            "n_total": n_tot,
            "descriptors": descs[:4],
        }


class ElectrsClient:
    def __init__(self):
        self.host = NODE_HOST
        self.port = ELECTRS_PORT

    def get_connection_params(self) -> Tuple[str, int]:
        with _NET_LOCK:
            return self.host, self.port

    def call(
        self,
        method: str,
        params: Optional[List[Any]] = None,
        timeout: float = 8.0,
        host_override: Optional[str] = None,
        port_override: Optional[int] = None,
    ) -> Any:
        snap_host, snap_port = self.get_connection_params()
        host = host_override if host_override is not None else snap_host
        port = port_override if port_override is not None else snap_port
        if not host:
            raise RuntimeError("Electrs 호스트가 설정되어 있지 않습니다.")

        payload = (
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": "cyber_electrs",
                    "method": method,
                    "params": params if params is not None else [],
                }
            )
            + "\n"
        )
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.sendall(payload.encode("utf-8"))
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = sock.recv(65536)
                if not chunk:
                    break
                buf += chunk
        if not buf.strip():
            raise RuntimeError(f"Electrs 연결이 응답 없이 종료되었습니다 ({host}:{port})")
        line = buf.decode("utf-8", errors="replace").splitlines()[0]
        data = json.loads(line)
        if data.get("error"):
            raise RuntimeError(str(data["error"]))
        return data.get("result")

    def call_many(self, method: str, params_list: List[List[Any]], timeout: float = 25.0) -> List[Any]:
        """Pipelines requests over a single TCP connection in chunks of 20, with sequential fallback."""
        if not params_list:
            return []
        host, port = self.get_connection_params()
        if not host:
            raise RuntimeError("Electrs 호스트가 설정되어 있지 않습니다.")

        def _send_chunk(chunk_params: List[List[Any]]) -> List[Any]:
            payload = "".join(
                json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": p}) + "\n"
                for i, p in enumerate(chunk_params)
            )
            out: List[Any] = [None] * len(chunk_params)
            received = 0
            with socket.create_connection((host, port), timeout=timeout) as sock:
                sock.sendall(payload.encode("utf-8"))
                buf = b""
                while received < len(chunk_params):
                    chunk = sock.recv(65536)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        if not line.strip():
                            continue
                        data = json.loads(line.decode("utf-8", errors="replace"))
                        received += 1
                        idx = data.get("id")
                        if isinstance(idx, int) and 0 <= idx < len(out) and not data.get("error"):
                            out[idx] = data.get("result")
            if received < len(chunk_params):
                raise RuntimeError(f"Electrs 응답 누락 ({received}/{len(chunk_params)})")
            return out

        results: List[Any] = []
        chunk_size = 20
        for start in range(0, len(params_list), chunk_size):
            sub = params_list[start : start + chunk_size]
            try:
                results.extend(_send_chunk(sub))
            except Exception:
                # Fallback: sequential requests on one connection in case the server rejects pipelining
                sub_out: List[Any] = []
                with socket.create_connection((host, port), timeout=timeout) as sock:
                    buf = b""
                    for i, p in enumerate(sub):
                        req_line = json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": p}) + "\n"
                        sock.sendall(req_line.encode("utf-8"))
                        while b"\n" not in buf:
                            chunk = sock.recv(65536)
                            if not chunk:
                                raise RuntimeError("Electrs 연결이 응답 없이 종료되었습니다.")
                            buf += chunk
                        line, buf = buf.split(b"\n", 1)
                        data = json.loads(line.decode("utf-8", errors="replace"))
                        sub_out.append(None if data.get("error") else data.get("result"))
                results.extend(sub_out)
        return results

    def get_status(
        self,
        host_override: Optional[str] = None,
        port_override: Optional[int] = None,
    ) -> Dict[str, Any]:
        snap_host, snap_port = self.get_connection_params()
        host = host_override if host_override is not None else snap_host
        port = port_override if port_override is not None else snap_port
        try:
            header = self.call(
                "blockchain.headers.subscribe",
                timeout=8.0,
                host_override=host,
                port_override=port,
            )
            return {
                "connected": True,
                "height": header.get("height", 0),
                "host": f"{host}:{port}",
            }
        except Exception as e:
            return {
                "connected": False,
                "height": 0,
                "host": f"{host}:{port}",
                "error": str(e),
            }

    def script_hex_to_scripthash(self, script_hex: str) -> str:
        raw = bytes.fromhex(script_hex)
        return hashlib.sha256(raw).digest()[::-1].hex()

    def address_to_scripthash(self, address: str, rpc: BitcoinRPC, script_hex: Optional[str] = None) -> str:
        if not script_hex:
            val = rpc.call("validateaddress", [address])
            if not val.get("isvalid"):
                raise ValueError(f"유효하지 않은 비트코인 주소입니다: {address}")
            script_hex = val.get("scriptPubKey", "")
        if not script_hex:
            raise ValueError(f"주소에서 scriptPubKey를 추출할 수 없습니다: {address}")
        return self.script_hex_to_scripthash(script_hex)

    def get_scripthash_history(self, scripthash: str, use_cache: bool = True) -> List[Dict[str, Any]]:
        ckey = f"sh_hist:{scripthash}"
        if use_cache:
            cached = get_cache(ckey, max_age_sec=30)
            if cached is not None:
                return cached
        res = self.call("blockchain.scripthash.get_history", [scripthash], timeout=10.0) or []
        set_cache(ckey, res)
        return res

    def get_decoded_tx(self, txid: str, rpc: BitcoinRPC, wallet: Optional[str] = None) -> Dict[str, Any]:
        """
        Fetches a decoded transaction with <0.1s SQLite cache hit.
        Tries Bitcoin Core `getrawtransaction(txid, True)` first;
        falls back to Electrs `blockchain.transaction.get(txid)` + Core `decoderawtransaction(raw_hex)`,
        and enriches confirmations/blocktime if needed.
        """
        ckey = f"tx_dec:{txid}"
        cached = get_cache(ckey)
        if cached is not None and cached.get("confirmations", 0) >= 1:
            return cached

        # 1. Try Core getrawtransaction (skipped when txindex is off: it would fail for confirmed txs)
        if rpc.has_txindex():
            try:
                decoded = rpc.call("getrawtransaction", [txid, True])
                if decoded and decoded.get("confirmations", 0) >= 1:
                    set_cache(ckey, decoded)
                return decoded
            except Exception:
                pass

        # 2. Try wallet gettransaction if it's an in-wallet transaction
        if wallet:
            try:
                wtx = rpc.call("gettransaction", [txid, True, True], wallet=wallet)
                if wtx and wtx.get("decoded"):
                    dec = wtx["decoded"]
                    dec["confirmations"] = wtx.get("confirmations", 0)
                    dec["time"] = wtx.get("time") or wtx.get("timereceived")
                    dec["blocktime"] = wtx.get("blocktime")
                    if dec.get("confirmations", 0) >= 1:
                        set_cache(ckey, dec)
                    return dec
            except Exception:
                pass

        # 3. Fallback to Electrs verbose tx or raw hex + Core decoderawtransaction
        try:
            verbose_tx = self.call("blockchain.transaction.get", [txid, True], timeout=10.0)
            if isinstance(verbose_tx, dict) and ("vout" in verbose_tx or "vin" in verbose_tx):
                if int(verbose_tx.get("confirmations") or 0) >= 1:
                    set_cache(ckey, verbose_tx)
                return verbose_tx
        except Exception:
            pass

        raw_hex = self.call("blockchain.transaction.get", [txid], timeout=10.0)
        decoded = rpc.call("decoderawtransaction", [raw_hex])
        decoded.setdefault("confirmations", 0)
        if int(decoded.get("confirmations") or 0) >= 1:
            set_cache(ckey, decoded)
        return decoded


rpc_client = BitcoinRPC()
electrs_client = ElectrsClient()


def resolve_network_host(mode: Optional[str] = None) -> Tuple[str, str, str]:
    with _NET_LOCK:
        chosen = (mode or get_app_setting("network_mode", "local") or "local").strip().lower()
        if chosen not in ("local", "vpn"):
            chosen = "local"

        local_host = NODE_HOST_LOCAL or NODE_HOST
        vpn_host = NODE_HOST_VPN

        if chosen == "vpn":
            if mode is None and not vpn_host:
                return "local", "local", local_host
            return "vpn", "vpn", vpn_host
        return "local", "local", local_host


def get_network_snapshot() -> Dict[str, Any]:
    with _NET_LOCK:
        chosen, active, host = resolve_network_host(None)
        has_pw = bool(RPC_PASS and RPC_PASS != "your_rpc_password_here")
        return {
            "mode": chosen,
            "active": active,
            "host": host,
            "local_host": NODE_HOST_LOCAL or NODE_HOST,
            "vpn_host": NODE_HOST_VPN or "",
            "rpc_port": RPC_PORT,
            "electrs_port": ELECTRS_PORT,
            "rpc_user": RPC_USER,
            "rpc_pass": RPC_PASS,
            "epoch": _NET_EPOCH,
            "needs_setup": not has_pw,
        }


def apply_network_mode(mode: Optional[str] = None, persist: bool = False) -> Dict[str, Any]:
    global _NET_EPOCH
    with _NET_LOCK:
        chosen, active, host = resolve_network_host(mode)
        if persist:
            set_app_setting("network_mode", chosen)
        if rpc_client.host != host or electrs_client.host != host or persist:
            _NET_EPOCH += 1
        rpc_client.host = host
        electrs_client.host = host
        has_pw = bool(RPC_PASS and RPC_PASS != "your_rpc_password_here")
        return {
            "mode": chosen,
            "active": active,
            "host": host,
            "local_host": NODE_HOST_LOCAL or NODE_HOST,
            "vpn_host": NODE_HOST_VPN or "",
            "epoch": _NET_EPOCH,
            "needs_setup": not has_pw,
        }


def get_node_config() -> Dict[str, Any]:
    with _NET_LOCK:
        has_pw = bool(RPC_PASS and RPC_PASS != "your_rpc_password_here")
        return {
            "local_host": NODE_HOST_LOCAL or "umbrel.local",
            "vpn_host": NODE_HOST_VPN or "",
            "rpc_port": RPC_PORT,
            "electrs_port": ELECTRS_PORT,
            "rpc_user": RPC_USER,
            "has_password": has_pw,
            "needs_setup": not has_pw,
        }


def _write_sanitized_env():
    env_path = os.path.join(_DATA_DIR, ".env") if getattr(sys, "frozen", False) else os.path.join(os.getcwd(), ".env")
    with _NET_LOCK:
        env_lines = [
            f"NODE_HOST={NODE_HOST}",
            f"NODE_HOST_LOCAL={NODE_HOST_LOCAL}",
            f"NODE_HOST_VPN={NODE_HOST_VPN}",
            f"RPC_PORT={RPC_PORT}",
            f"RPC_USER={RPC_USER}",
            "RPC_PASS=",
            f"ELECTRS_PORT={ELECTRS_PORT}",
        ]
    try:
        with open(env_path, "w", encoding="utf-8") as f:
            f.write("\n".join(env_lines) + "\n")
    except OSError:
        pass


def sync_rpc_from_vault():
    global NODE_HOST, NODE_HOST_LOCAL, NODE_HOST_VPN, RPC_PORT, ELECTRS_PORT, RPC_USER, RPC_PASS, _BOOT_ENV_RPC_PASS, _NET_EPOCH
    if not is_vault_unlocked():
        return

    with _NET_LOCK:
        vault_pw = get_app_setting("rpc_pass", "") or ""
        if not vault_pw and _BOOT_ENV_RPC_PASS and _BOOT_ENV_RPC_PASS != "your_rpc_password_here":
            vault_pw = _BOOT_ENV_RPC_PASS
            set_app_setting("rpc_pass", vault_pw)
            set_app_setting("node_host_local", NODE_HOST_LOCAL)
            set_app_setting("node_host_vpn", NODE_HOST_VPN)
            set_app_setting("rpc_port", str(RPC_PORT))
            set_app_setting("electrs_port", str(ELECTRS_PORT))
            set_app_setting("rpc_user", RPC_USER)
            _BOOT_ENV_RPC_PASS = ""
            _write_sanitized_env()

        raw_local = get_app_setting("node_host_local", None)
        if raw_local is not None and raw_local.strip():
            NODE_HOST_LOCAL = raw_local.strip()
        raw_vpn = get_app_setting("node_host_vpn", None)
        if raw_vpn is not None:
            NODE_HOST_VPN = raw_vpn.strip()
        NODE_HOST = NODE_HOST_VPN or NODE_HOST_LOCAL
        RPC_PORT = int(get_app_setting("rpc_port", str(RPC_PORT)) or RPC_PORT)
        ELECTRS_PORT = int(get_app_setting("electrs_port", str(ELECTRS_PORT)) or ELECTRS_PORT)
        raw_user = get_app_setting("rpc_user", None)
        if raw_user is not None and raw_user.strip():
            RPC_USER = raw_user.strip()
        RPC_PASS = vault_pw

        rpc_client.port = RPC_PORT
        rpc_client.user = RPC_USER
        rpc_client.password = RPC_PASS
        electrs_client.port = ELECTRS_PORT
        _NET_EPOCH += 1
        apply_network_mode()


def clear_rpc_in_memory():
    global RPC_PASS, _NET_EPOCH
    with _NET_LOCK:
        RPC_PASS = ""
        rpc_client.password = ""
        _NET_EPOCH += 1


def update_node_config(
    local_host: str,
    vpn_host: str,
    rpc_port: int,
    electrs_port: int,
    rpc_user: str,
    rpc_pass: Optional[str] = None,
) -> Dict[str, Any]:
    global NODE_HOST, NODE_HOST_LOCAL, NODE_HOST_VPN, RPC_PORT, ELECTRS_PORT, RPC_USER, RPC_PASS, _NET_EPOCH

    clean_local = _validate_host_str(local_host or "umbrel.local", "로컬 호스트", allow_empty=False)
    clean_vpn = _validate_host_str(vpn_host or "", "VPN 호스트", allow_empty=True)
    if "\r" in (rpc_user or "") or "\n" in (rpc_user or ""):
        raise ValueError("RPC 사용자 이름에 허용되지 않는 문자가 포함되어 있습니다.")
    clean_user = (rpc_user or "umbrel").strip()
    clean_rpc_port = int(rpc_port or 8332)
    clean_electrs_port = int(electrs_port or 50001)
    if not (1 <= clean_rpc_port <= 65535) or not (1 <= clean_electrs_port <= 65535):
        raise ValueError("포트 번호는 1~65535 범위여야 합니다.")

    with _NET_LOCK:
        NODE_HOST_LOCAL = clean_local
        NODE_HOST_VPN = clean_vpn
        NODE_HOST = NODE_HOST_VPN or NODE_HOST_LOCAL
        RPC_PORT = clean_rpc_port
        ELECTRS_PORT = clean_electrs_port
        RPC_USER = clean_user
        if rpc_pass is not None and rpc_pass.strip() != "":
            RPC_PASS = rpc_pass.strip()

        if is_vault_unlocked():
            set_app_setting("node_host_local", NODE_HOST_LOCAL)
            set_app_setting("node_host_vpn", NODE_HOST_VPN)
            set_app_setting("rpc_port", str(RPC_PORT))
            set_app_setting("electrs_port", str(ELECTRS_PORT))
            set_app_setting("rpc_user", RPC_USER)
            if RPC_PASS:
                set_app_setting("rpc_pass", RPC_PASS)

        rpc_client.port = RPC_PORT
        rpc_client.user = RPC_USER
        rpc_client.password = RPC_PASS
        electrs_client.port = ELECTRS_PORT
        _NET_EPOCH += 1

        _write_sanitized_env()

        net = apply_network_mode()
        return {**get_node_config(), "network": net}


apply_network_mode()
