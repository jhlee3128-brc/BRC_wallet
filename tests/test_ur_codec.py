import base64
import unittest

import backend.main as main_mod
import backend.rpc as rpc
import backend.ur_codec as ur_codec

_RAW_TEST_XPUB = rpc.base58_decode(
    "xpub661MyMwAqRbcFtXgS5sYJABqqG9YLmC4Q1Rdap9gSE8NqtwybGhePY2gZ29ESFjqJoCu1Rupje8YtGqsefD265TMg7usUDFdp6W1EGMcet8"
)
# Depth 3, hardened child_num 0x80000000 matching [73c5da0a/84h/0h/0h]
TEST_XPUB = rpc.base58_encode_check(
    _RAW_TEST_XPUB[:4] + b"\x03" + _RAW_TEST_XPUB[5:9] + (0x80000000).to_bytes(4, "big") + _RAW_TEST_XPUB[13:]
)


class TestUrCodec(unittest.TestCase):
    def test_psbt_ur_encode_decode_multipart_roundtrip(self):
        # Large enough PSBT bytes to force multi-part UR frames
        raw_psbt = b"psbt\xff" + bytes(range(256))
        frames = ur_codec.encode_psbt_to_ur_frames(raw_psbt, max_fragment_len=45, extra_fountain_frames=1)
        self.assertGreater(len(frames), 1)

        dec = ur_codec.URPsbtDecoder()
        last_res = None
        for fr in frames:
            last_res = dec.receive_part(fr)
            if last_res["complete"]:
                break

        self.assertIsNotNone(last_res)
        self.assertTrue(last_res["complete"])
        self.assertEqual(base64.b64decode(last_res["psbt_base64"]), raw_psbt)

    def test_descriptor_ur_preserves_child_path_and_mfp(self):
        desc = f"wpkh([73c5da0a/84h/0h/0h]{TEST_XPUB}/0/*)"
        frames = ur_codec.encode_descriptor_to_ur_frames(desc, ur_kind="crypto-account", max_fragment_len=200)
        self.assertEqual(len(frames), 1)

        dec = ur_codec.URKeyPayloadDecoder()
        res = dec.receive_part(frames[0])
        self.assertTrue(res["complete"])
        decoded_text = res["decoded_text"]
        self.assertIn("73c5da0a", decoded_text)
        self.assertIn("/0/*", decoded_text)

        parsed = main_mod.parse_hw_xpub_payload(frames[0])
        self.assertTrue(parsed["valid"])
        self.assertEqual(parsed["fingerprint"], "73c5da0a")
        self.assertEqual(parsed["key"], TEST_XPUB)

    def test_malformed_ur_raises_value_error(self):
        dec = ur_codec.URPsbtDecoder()
        with self.assertRaises(ValueError):
            dec.receive_part("ur:crypto-psbt/invalid-payload")
