import base64
import hashlib
import re
from typing import Dict, List, Optional, Tuple

import urtypes
from urtypes.crypto import (
    SCRIPT_EXPRESSION_TAG_MAP,
    Account,
    CoinInfo,
    HDKey,
    Keypath,
    MultiKey,
    Output,
    PathComponent,
)
from bitcoin_qr_tools.ur.ur import UR
from bitcoin_qr_tools.ur.ur_decoder import URDecoder
from bitcoin_qr_tools.ur.ur_encoder import UREncoder

_B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_EXPR_BY_NAME = {v.expression: v for v in SCRIPT_EXPRESSION_TAG_MAP.values()}


def _b58check_decode(s: str) -> bytes:
    num = 0
    for ch in s:
        idx = _B58_ALPHABET.find(ch)
        if idx < 0:
            raise ValueError(f"Invalid base58 character: {ch}")
        num = num * 58 + idx
    raw = num.to_bytes((num.bit_length() + 7) // 8, "big") if num else b""
    pad = len(s) - len(s.lstrip("1"))
    full = (b"\x00" * pad) + raw
    if len(full) < 5:
        raise ValueError("Base58 payload too short")
    payload, csum = full[:-4], full[-4:]
    if hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4] != csum:
        raise ValueError("Invalid base58 checksum")
    return payload


def _parse_keypath(path_str: str, source_fp: Optional[bytes] = None) -> Keypath:
    comps: List[PathComponent] = []
    for part in (path_str or "").strip("/").split("/"):
        if not part or part in ("m", "*", "<0;1>"):
            continue
        hardened = part.endswith(("h", "H", "'"))
        num_str = part[:-1] if hardened else part
        if not num_str.isdigit():
            continue
        comps.append(PathComponent(int(num_str), hardened))
    return Keypath(comps, source_fp, len(comps) if comps else None)


def _parse_child_keypath(child_str: str) -> Optional[Keypath]:
    parts = [p for p in (child_str or "").strip("/").split("/") if p]
    if not parts:
        return None
    comps: List[PathComponent] = []
    for part in parts:
        if part == "*":
            comps.append(PathComponent(None, False))
        elif part == "*'" or part == "*h" or part == "*H":
            comps.append(PathComponent(None, True))
        else:
            hardened = part.endswith(("h", "H", "'"))
            num_str = part[:-1] if hardened else part
            if not num_str.isdigit():
                return None
            comps.append(PathComponent(int(num_str), hardened))
    return Keypath(comps, None, None) if comps else None


def _descriptor_key_to_hdkey(key_expr: str) -> Tuple[HDKey, Optional[bytes]]:
    s = key_expr.strip()
    fp_bytes: Optional[bytes] = None
    origin_path = ""
    m = re.match(r"^\[([0-9a-fA-F]{8})([^\]]*)\](.+)$", s)
    if m:
        fp_bytes = bytes.fromhex(m.group(1))
        origin_path = m.group(2).lstrip("/")
        s = m.group(3)

    # Split trailing derivation like /0/* or /<0;1>/*
    xpub_part = s.split("/", 1)[0]
    child_path = s[len(xpub_part):] if "/" in s else ""

    raw = _b58check_decode(xpub_part)
    if len(raw) != 78:
        raise ValueError("Invalid BIP32 extended key length")
    # BIP32 serialized: 4B version | 1B depth | 4B parent_fp | 4B child_num | 32B chain_code | 33B pubkey
    parent_fp = raw[5:9]
    chain_code = raw[13:45]
    key_bytes = raw[45:78]

    origin = _parse_keypath(origin_path, fp_bytes) if (fp_bytes or origin_path) else Keypath([], None, 0)
    children = _parse_child_keypath(child_path) if child_path else None
    hd = HDKey(
        {
            "master": False,
            "key": key_bytes,
            "chain_code": chain_code,
            "use_info": CoinInfo(0, 0),
            "origin": origin,
            "children": children,
            "parent_fingerprint": parent_fp,
        }
    )
    return hd, fp_bytes


def _descriptor_to_ur_output(desc: str) -> Tuple[Output, Optional[bytes]]:
    clean = (desc or "").strip().split("#")[0].strip()
    exprs: List[str] = []
    inner = clean
    while True:
        matched = False
        for name in ("sh", "wsh", "wpkh", "pkh", "tr"):
            prefix = f"{name}("
            if inner.startswith(prefix) and inner.endswith(")"):
                exprs.append(name)
                inner = inner[len(prefix) : -1].strip()
                matched = True
                break
        if not matched:
            break

    if not exprs:
        raise ValueError("지원하지 않는 디스크립터 형식입니다.")

    script_objs = [_EXPR_BY_NAME[e] for e in exprs if e in _EXPR_BY_NAME]
    first_fp: Optional[bytes] = None

    multi_m = re.match(r"^(sortedmulti|multi)\((\d+)\s*,(.+)\)$", inner)
    if multi_m:
        multi_kind = multi_m.group(1)
        threshold = int(multi_m.group(2))
        key_strs = [k.strip() for k in multi_m.group(3).split(",") if k.strip()]
        if multi_kind in _EXPR_BY_NAME:
            script_objs.append(_EXPR_BY_NAME[multi_kind])
        hd_keys: List[HDKey] = []
        for ks in key_strs:
            hd, fp = _descriptor_key_to_hdkey(ks)
            if first_fp is None and fp is not None:
                first_fp = fp
            hd_keys.append(hd)
        crypto_key = MultiKey(threshold, [], hd_keys)
    else:
        hd, fp = _descriptor_key_to_hdkey(inner)
        first_fp = fp
        crypto_key = hd

    return Output(script_objs, crypto_key), first_fp


def encode_descriptor_to_ur_frames(
    desc: str,
    ur_kind: str = "crypto-account",
    max_fragment_len: int = 80,
) -> List[str]:
    """Encodes an output descriptor into `UR:CRYPTO-ACCOUNT/...` or `UR:CRYPTO-OUTPUT/...` frames."""
    out_obj, first_fp = _descriptor_to_ur_output(desc)
    if ur_kind == "crypto-account":
        if isinstance(out_obj.crypto_key, MultiKey):
            # Standard BCR-2020-015 crypto-account is single-key; fallback to crypto-output for multisig
            ur_obj = UR("crypto-output", out_obj.to_cbor())
        else:
            acct = Account(first_fp, [out_obj])
            ur_obj = UR("crypto-account", acct.to_cbor())
    else:
        ur_obj = UR("crypto-output", out_obj.to_cbor())

    enc = UREncoder(ur_obj, max_fragment_len=max(20, int(max_fragment_len)))
    if enc.is_single_part():
        return [enc.next_part().upper()]
    total = enc.fountain_encoder.seq_len()
    return [enc.next_part().upper() for _ in range(total)]


def encode_psbt_to_ur_frames(
    psbt_bytes: bytes,
    max_fragment_len: int = 75,
    extra_fountain_frames: int = 0,
) -> List[str]:
    """
    Encodes raw PSBT bytes into `UR:CRYPTO-PSBT/...` frames using official `bitcoin_qr_tools.ur`.
    Emits `seq_len` pure sequential frames (plus optional fountain frames).
    """
    cbor_msg = urtypes.PSBT(psbt_bytes).to_cbor()
    ur_obj = UR("crypto-psbt", cbor_msg)
    enc = UREncoder(ur_obj, max_fragment_len=max(20, int(max_fragment_len)))
    if enc.is_single_part():
        return [enc.next_part().upper()]
    total = enc.fountain_encoder.seq_len() + max(0, int(extra_fountain_frames))
    return [enc.next_part().upper() for _ in range(total)]


def encode_text_to_ur_frames(
    text: str,
    max_fragment_len: int = 80,
) -> List[str]:
    """Encodes UTF-8 descriptor/text payload into `UR:BYTES/...` frames."""
    cbor_msg = urtypes.Bytes(text.encode("utf-8")).to_cbor()
    ur_obj = UR("bytes", cbor_msg)
    enc = UREncoder(ur_obj, max_fragment_len=max(20, int(max_fragment_len)))
    if enc.is_single_part():
        return [enc.next_part().upper()]
    total = enc.fountain_encoder.seq_len()
    return [enc.next_part().upper() for _ in range(total)]


class URPsbtDecoder:
    """Official `bitcoin_qr_tools.ur.URDecoder` wrapper for `ur:crypto-psbt` (and PSBT in `ur:bytes`)."""

    def __init__(self):
        self.decoder = URDecoder()
        self.result_psbt_bytes: Optional[bytes] = None

    @property
    def is_complete(self) -> bool:
        return self.result_psbt_bytes is not None

    def receive_part(self, ur_text: str) -> Dict[str, object]:
        if self.is_complete:
            total = self.decoder.expected_part_count() or 1
            return {
                "complete": True,
                "progress": 1.0,
                "received": total,
                "total": total,
                "psbt_base64": base64.b64encode(self.result_psbt_bytes).decode("ascii"),
            }

        try:
            accepted = self.decoder.receive_part(ur_text.strip())
        except Exception as e:
            raise ValueError(f"UR 디코딩 오류: {e}") from e
        if self.decoder.is_failure():
            err = self.decoder.result_error() or "UR 스트림 디코딩 실패"
            raise ValueError(f"UR 디코딩 실패 ({err})")
        if not accepted and not self.decoder.is_complete() and not self.decoder.received_part_indexes():
            raise ValueError("유효하지 않은 UR 페이로드입니다.")

        if self.decoder.is_complete():
            try:
                msg = self.decoder.result_message()
                if msg is None:
                    raise ValueError("UR 디코딩 결과가 비어 있습니다.")
                ur_type = (msg.type or "").lower()
                if ur_type in ("crypto-psbt", "psbt"):
                    raw_bytes = urtypes.PSBT.from_cbor(msg.cbor).data
                elif ur_type == "bytes":
                    raw_bytes = urtypes.Bytes.from_cbor(msg.cbor).data
                    if not raw_bytes.startswith(b"psbt\xff"):
                        txt = raw_bytes.decode("ascii", errors="ignore").strip()
                        if txt:
                            raw_bytes = base64.b64decode(txt)
                else:
                    raise ValueError(f"지원하지 않는 PSBT UR 타입입니다: {msg.type}")
            except ValueError:
                raise
            except Exception as e:
                raise ValueError(f"UR PSBT 파싱 오류: {e}") from e

            if not raw_bytes.startswith(b"psbt\xff"):
                raise ValueError("디코딩된 UR 데이터가 유효한 PSBT 형식이 아닙니다.")

            self.result_psbt_bytes = raw_bytes
            total = self.decoder.expected_part_count() or 1
            return {
                "complete": True,
                "progress": 1.0,
                "received": total,
                "total": total,
                "psbt_base64": base64.b64encode(self.result_psbt_bytes).decode("ascii"),
            }

        total = self.decoder.expected_part_count() or 0
        received = len(self.decoder.received_part_indexes()) if total else 0
        progress = float(self.decoder.estimated_percent_complete() or 0.0)
        return {
            "complete": False,
            "progress": min(0.99, progress),
            "received": received,
            "total": total or "?",
            "psbt_base64": None,
        }


def _extract_text_from_ur_message(msg: UR) -> str:
    ur_type = (msg.type or "").lower()
    if ur_type == "crypto-hdkey":
        return urtypes.crypto.HDKey.from_cbor(msg.cbor).descriptor_key()
    if ur_type == "crypto-output":
        return urtypes.crypto.Output.from_cbor(msg.cbor).descriptor(False)
    if ur_type == "crypto-account":
        acct = urtypes.crypto.Account.from_cbor(msg.cbor)
        descs = [d.descriptor(False) for d in (acct.output_descriptors or [])]
        chosen = ""
        for prefix in ("wpkh(", "tr(", "sh(wpkh(", "wsh("):
            for d in descs:
                if d.startswith(prefix):
                    chosen = d
                    break
            if chosen:
                break
        if not chosen and descs:
            chosen = descs[0]
        if acct.master_fingerprint and chosen and "[" not in chosen:
            fp_hex = acct.master_fingerprint.hex()
            chosen_with_fp = re.sub(
                r"([xyYzZtuv]pub[1-9A-HJ-NP-Za-km-z]+)",
                rf"[{fp_hex}]\1",
                chosen,
                count=1,
            )
            return chosen_with_fp if "[" in chosen_with_fp else f"[{fp_hex}]{chosen}"
        return chosen
    if ur_type == "bytes":
        raw = urtypes.Bytes.from_cbor(msg.cbor).data
        return raw.decode("utf-8", errors="replace").strip()
    raise ValueError(f"지원하지 않는 하드월렛 UR 타입입니다: {msg.type}")


class URKeyPayloadDecoder:
    """Decodes single-part or multi-part `UR:CRYPTO-HDKEY` / `CRYPTO-ACCOUNT` / `CRYPTO-OUTPUT` / `BYTES`."""

    def __init__(self):
        self.decoder = URDecoder()
        self.result_text: Optional[str] = None

    def receive_part(self, ur_text: str) -> Dict[str, object]:
        if self.result_text is not None:
            total = self.decoder.expected_part_count() or 1
            return {
                "complete": True,
                "progress": 1.0,
                "received": total,
                "total": total,
                "decoded_text": self.result_text,
            }

        try:
            accepted = self.decoder.receive_part(ur_text.strip())
        except Exception as e:
            raise ValueError(f"UR 디코딩 오류: {e}") from e
        if self.decoder.is_failure():
            err = self.decoder.result_error() or "UR 스트림 디코딩 실패"
            raise ValueError(f"UR 디코딩 실패 ({err})")
        if not accepted and not self.decoder.is_complete() and not self.decoder.received_part_indexes():
            raise ValueError("유효하지 않은 UR 페이로드입니다.")

        if self.decoder.is_complete():
            try:
                msg = self.decoder.result_message()
                if msg is None:
                    raise ValueError("UR 디코딩 결과가 비어 있습니다.")
                self.result_text = _extract_text_from_ur_message(msg)
            except ValueError:
                raise
            except Exception as e:
                raise ValueError(f"UR 키 페이로드 파싱 오류: {e}") from e
            total = self.decoder.expected_part_count() or 1
            return {
                "complete": True,
                "progress": 1.0,
                "received": total,
                "total": total,
                "decoded_text": self.result_text,
            }

        total = self.decoder.expected_part_count() or 0
        received = len(self.decoder.received_part_indexes()) if total else 0
        progress = float(self.decoder.estimated_percent_complete() or 0.0)
        return {
            "complete": False,
            "progress": min(0.99, progress),
            "received": received,
            "total": total or "?",
            "decoded_text": None,
        }


# -----------------------------
# Coconut Vault multisig export (WatchOnlyWallet JSON)
# -----------------------------
_SLIP132_MULTI_VERSION = {
    "wsh": bytes.fromhex("02aa7ed3"),  # Zpub (P2WSH multisig, mainnet)
    "sh-wsh": bytes.fromhex("0295b43f"),  # Ypub (P2SH-P2WSH multisig, mainnet)
}


def _xpub_to_slip132(xpub: str, script_kind: str) -> str:
    version = _SLIP132_MULTI_VERSION.get(script_kind)
    if not version or not xpub.startswith("xpub"):
        return xpub
    from urtypes.crypto import encode_check

    raw = _b58check_decode(xpub)
    return encode_check(version + raw[4:])


def build_coconut_vault_multisig_json(receive_desc: str, wallet_name: str) -> Optional[str]:
    """
    Builds Coconut Vault -> Coconut Wallet export JSON for a sortedmulti wallet.
    Mirrors coconut_wallet `WatchOnlyWallet.fromJson` + `MultisigSigner.signerBsms`.
    """
    import json as _json

    from urtypes.crypto import descriptor_checksum

    clean = (receive_desc or "").split("#")[0].strip()
    m = re.match(r"^(sh\(wsh|wsh|sh)\((?:sortedmulti|multi)\((\d+),(.+)\)\)\)?$", clean)
    if not m:
        return None
    wrapper = m.group(1)
    script_kind = {"wsh": "wsh", "sh(wsh": "sh-wsh"}.get(wrapper, "sh")
    threshold = int(m.group(2))

    key_re = re.compile(r"\[([0-9a-fA-F]{8})/([^\]]+)\]([xyzYZtuv]pub[1-9A-HJ-NP-Za-km-z]+)")
    keys = key_re.findall(m.group(3))
    if len(keys) < 2:
        return None

    key_exprs: List[str] = []
    signers: List[Dict[str, object]] = []
    for idx, (fp, path, xpub) in enumerate(keys):
        fp_u = fp.upper()
        path_q = path.replace("h", "'").replace("H", "'")
        ext = _xpub_to_slip132(xpub, script_kind)
        key_exprs.append(f"[{fp_u}/{path_q}]{ext}/<0;1>/*")
        signers.append(
            {
                "name": f"Signer {idx + 1}",
                "iconIndex": idx % 10,
                "colorIndex": idx % 10,
                "signerBsms": f"BSMS 1.0\n00\n[{fp_u}/{path_q}]{ext}",
            }
        )

    inner = f"sortedmulti({threshold},{','.join(key_exprs)})"
    if script_kind == "wsh":
        body = f"wsh({inner})"
    elif script_kind == "sh-wsh":
        body = f"sh(wsh({inner}))"
    else:
        body = f"sh({inner})"
    descriptor = f"{body}#{descriptor_checksum(body)}"

    payload = {
        "name": (wallet_name or "BRC Multisig")[:20],
        "colorIndex": 0,
        "iconIndex": 0,
        "descriptor": descriptor,
        "requiredSignatureCount": threshold,
        "signers": signers,
        "walletImportSource": "coconutVault",
    }
    return _json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
