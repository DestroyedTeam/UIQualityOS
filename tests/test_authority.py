from __future__ import annotations
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(
        "test_" + name, ROOT / "scripts" / f"{name}.py"
    )
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


T = load("trust_store")
A = load("authority")
F = load("fidelity")


class TrustACLTests(unittest.TestCase):
    def ace(self, sid="S-1-5-32-545", mask=0x120089, flags=0, type=0):
        return dict(sid=sid, mask=mask, flags=flags, type=type)

    def test_read_only_public_anchor_is_allowed(self):
        T.check_acl("S-1-5-32-544", [self.ace(), self.ace("S-1-5-18", 0x1F01FF)])

    def test_nonprivileged_owner_null_dacl_or_unknown_ace_rejected(self):
        for owner, aces in [
            ("S-1-5-21-1000", []),
            ("S-1-5-32-544", None),
            ("S-1-5-18", [self.ace(type=5)]),
        ]:
            with self.subTest(owner=owner, aces=aces), self.assertRaises(ValueError):
                T.check_acl(owner, aces)

    def test_every_dangerous_mutation_bit_is_rejected(self):
        for bit in [
            0x2,
            0x4,
            0x10,
            0x40,
            0x100,
            0x10000,
            0x40000,
            0x80000,
            0x10000000,
            0x40000000,
        ]:
            with self.subTest(bit=bit), self.assertRaises(ValueError):
                T.check_acl("S-1-5-18", [self.ace(mask=bit)])

    def test_parent_creation_does_not_mean_child_replacement(self):
        T.check_acl("S-1-5-18", [self.ace(mask=0x6)], ancestor=True)
        for bit in [0x40, 0x10000, 0x40000, 0x80000]:
            with self.subTest(bit=bit), self.assertRaises(ValueError):
                T.check_acl("S-1-5-18", [self.ace(mask=bit)], ancestor=True)

    def test_inherit_only_and_denies_are_not_grants(self):
        T.check_acl(
            "S-1-5-18",
            [self.ace(mask=0x1F01FF, flags=8), self.ace(mask=0x1F01FF, type=1)],
        )

    def test_windows_loader_uses_native_reader_and_exact_pin(self):
        value = {
            "schema_version": "uios.trust-root/v0.5",
            "algorithm": "rsa-pkcs1v15-sha256",
            "key_id": "fixture",
            "modulus_hex": "f" * 512,
            "exponent": 65537,
        }
        raw = F.canonical_bytes(value)
        with (
            patch.object(T, "system_directory", return_value=Path("/fixture")),
            patch.object(T.sys, "platform", "win32"),
            patch.object(T, "windows_standard_token"),
            patch.object(T, "windows_read_protected", return_value=raw) as reader,
        ):
            self.assertEqual(T.read_root(F.sha_bytes(raw))[0], value)
            reader.assert_called_once()
            with self.assertRaisesRegex(ValueError, "pin"):
                T.read_root("0" * 64)

    def test_elevated_windows_verifier_cannot_trust_its_own_anchor(self):
        with (
            patch.object(T, "system_directory", return_value=Path("/fixture")),
            patch.object(T.sys, "platform", "win32"),
            patch.object(
                T, "windows_standard_token", side_effect=ValueError("elevated token")
            ),
            patch.object(T, "windows_read_protected") as reader,
        ):
            with self.assertRaisesRegex(ValueError, "elevated"):
                T.read_root("a" * 64)
            reader.assert_not_called()

    def test_fidelity_windows_branch_does_not_fall_back_to_home_root(self):
        with (
            patch.object(F.sys, "platform", "win32"),
            patch.dict(
                os.environ, {"UIOS_TEST_MODE": "", "UIOS_DATA_HOME": "/tmp/not-a-root"}
            ),
        ):
            # On this non-Windows host the native API is unavailable, and MUST
            # fail rather than trust a user-writable file or shell output.
            with self.assertRaises(Exception):
                F.pinned_trust_root("a" * 64)

    def test_private_material_and_weak_keys_rejected(self):
        value = {
            "schema_version": "uios.trust-root/v0.5",
            "algorithm": "rsa-pkcs1v15-sha256",
            "key_id": "fixture",
            "modulus_hex": "f" * 512,
            "exponent": 65537,
        }
        for change in [
            {"private_key": "NO"},
            {"modulus_hex": "f" * 256},
            {"exponent": 3},
            {"modulus_hex": "z" * 512},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                T.validate_root({**value, **change})


class AuthorityIOTests(unittest.TestCase):
    def test_no_key_or_privileged_install_from_unattended_cli(self):
        with tempfile.TemporaryDirectory() as td:
            public = Path(td) / "public.json"
            value = {
                "schema_version": "uios.trust-root/v0.5",
                "algorithm": "rsa-pkcs1v15-sha256",
                "key_id": "fixture",
                "modulus_hex": "f" * 512,
                "exponent": 65537,
            }
            public.write_bytes(F.canonical_bytes(value))
            args = SimpleNamespace(
                public_root=public,
                expected_sha256=F.sha_file(public),
                replace_expected_sha256=None,
            )
            with (
                patch("os.geteuid", return_value=501),
                self.assertRaisesRegex(ValueError, "owner-operated"),
            ):
                A.install_root(args)
            self.assertEqual(list(Path(td).iterdir()), [public])

    def test_new_root_cannot_satisfy_old_pin(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "root.json"
            p.write_text(
                json.dumps(
                    {
                        "schema_version": "uios.trust-root/v0.5",
                        "algorithm": "rsa-pkcs1v15-sha256",
                        "key_id": "fixture",
                        "modulus_hex": "f" * 512,
                        "exponent": 65537,
                    }
                )
            )
            with self.assertRaisesRegex(ValueError, "frozen pin"):
                A.root_info(p, "0" * 64)

    def test_unsigned_request_cannot_overwrite_earlier_request(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "request.json"
            A.new_json(p, {"signed": False})
            with self.assertRaises(FileExistsError):
                A.new_json(p, {"signed": True})
            self.assertEqual(json.loads(p.read_text()), {"signed": False})

    def test_no_pass_request_when_machine_evidence_incomplete(self):
        for command in ["prepare-human", "prepare-review"]:
            with self.subTest(command=command), tempfile.TemporaryDirectory() as td:
                args = SimpleNamespace(repo=td, run="r1", command=command)
                fake = SimpleNamespace(
                    repo_path=lambda _: Path(td),
                    compute_verification=lambda *_: (
                        {"machine_parity_passed": False},
                        "a" * 64,
                    ),
                )
                with (
                    patch.object(A, "module", return_value=fake),
                    self.assertRaisesRegex(ValueError, "all authoritative"),
                ):
                    A.signing_request(args)


class NativeSignatureTests(unittest.TestCase):
    def test_signature_and_exact_artifacts_are_checked_without_promoting_lanes(self):
        import test_fidelity as fx

        with tempfile.TemporaryDirectory() as td:
            folder = Path(td).resolve()
            keys = []
            for name in ["root", "capture"]:
                p = folder / (name + ".pem")
                fx.openssl(
                    "genpkey",
                    "-algorithm",
                    "RSA",
                    "-pkeyopt",
                    "rsa_keygen_bits:2048",
                    "-out",
                    str(p),
                )
                keys.append((p, fx.rsa_info(p)))
            (rootkey, rootinfo), (capturekey, info) = keys
            root = {
                "schema_version": "uios.trust-root/v0.5",
                "algorithm": "rsa-pkcs1v15-sha256",
                **rootinfo,
            }
            verifier = {"scheme": "rsa-pkcs1v15-sha256", **info}
            enrollment = {
                "schema_version": "uios.native-enrollment/v0.9",
                "identity": "native-capture:fixture",
                "role": "capture",
                "trust_level": "root_attested",
                "verification": verifier,
            }
            signed = fx.rsa_attest(
                enrollment, "native-enrollment", rootkey, rootinfo["key_id"]
            )
            signed["trust_attestation"] = signed.pop("attestation")
            enrollment_path = folder / "enrollment.json"
            enrollment_path.write_bytes(F.canonical_bytes(signed))
            request = {
                "nonce": "e" * 64,
                "cell_id": "windows.fixture.ready",
                "expected_file_set_sha256": "a" * 64,
            }
            rp = folder / "request.json"
            rp.write_bytes(F.canonical_bytes(request))
            (folder / "frame.png").write_bytes(b"fixture-only pixel bytes")
            (folder / "uia.json").write_bytes(b"{}")
            observation = {
                "schema_version": "uios.windows-native-observation/v0.9",
                "request": request,
                "request_sha256": F.sha_json(request),
                "measured_file_set_sha256": "a" * 64,
                "screenshot_sha256": F.sha_file(folder / "frame.png"),
                "uia_sha256": F.sha_file(folder / "uia.json"),
                "release_authoritative": False,
                "machine_parity_passed": False,
                "release_eligible": False,
                "uia_status": "observed",
                "unverified_lanes": ["JAB"],
            }
            signed = fx.rsa_attest(
                observation, "native-capture", capturekey, info["key_id"]
            )
            cp = folder / "capture.json"
            cp.write_bytes(F.canonical_bytes(signed))
            args = SimpleNamespace(
                capture=cp,
                request=rp,
                enrollment=enrollment_path,
                trust_root_sha256="f" * 64,
            )
            real = A.module
            with (
                patch.object(
                    F, "pinned_trust_root", return_value=(root, folder / "public.json")
                ),
                patch.object(
                    A,
                    "module",
                    side_effect=lambda name: F if name == "fidelity" else real(name),
                ),
            ):
                result = A.verify_native(args)
                self.assertTrue(result["native_observation_signature_valid"])
                self.assertFalse(result["release_authoritative"])
                self.assertFalse(result["cell_state_semantics_verified"])
                (folder / "frame.png").write_bytes(b"different bytes")
                with self.assertRaisesRegex(ValueError, "artifact hash"):
                    A.verify_native(args)
                (folder / "frame.png").write_bytes(b"fixture-only pixel bytes")
                changed = dict(request, nonce="f" * 64)
                rp.write_bytes(F.canonical_bytes(changed))
                with self.assertRaisesRegex(ValueError, "nonce"):
                    A.verify_native(args)
                rp.write_bytes(F.canonical_bytes(request))
                signed["release_authoritative"] = True
                cp.write_bytes(F.canonical_bytes(signed))
                with self.assertRaisesRegex(ValueError, "formal release"):
                    A.verify_native(args)


if __name__ == "__main__":
    unittest.main()
