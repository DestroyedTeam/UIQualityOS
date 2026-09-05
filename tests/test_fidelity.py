from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import zlib
from pathlib import Path


PLUGIN = Path(__file__).resolve().parents[1]
CLI = PLUGIN / "scripts" / "fidelity.py"
DESIGN_CLI = PLUGIN / "scripts" / "design_delivery.py"


def canonical(value: object) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        + "\n"
    ).encode()


def sha_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha_file(path: Path) -> str:
    return sha_bytes(path.read_bytes())


def png(
    width: int, height: int, pixels: list[tuple[int, int, int, int]], *, level: int = 6
) -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            len(payload).to_bytes(4, "big")
            + kind
            + payload
            + (zlib.crc32(kind + payload) & 0xFFFFFFFF).to_bytes(4, "big")
        )

    rows = [
        b"\x00" + b"".join(bytes(p) for p in pixels[y * width : (y + 1) * width])
        for y in range(height)
    ]
    ihdr = width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes([8, 6, 0, 0, 0])
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(b"".join(rows), level))
        + chunk(b"IEND", b"")
    )


def design_artifacts_sha(artifacts: list[dict[str, object]]) -> str:
    keys = (
        "id",
        "group",
        "kind",
        "path",
        "sha256",
        "size_bytes",
        "media_type",
        "source_name",
        "editable",
        "executable",
        "targets",
        "surfaces",
        "states",
        "flows",
        "prototype_manifest",
    )
    projection = [
        {key: item.get(key) for key in keys}
        for item in artifacts
        if item.get("kind") != "fidelity_contract"
    ]
    projection.sort(key=lambda item: str(item.get("id", "")))
    return sha_bytes(canonical(projection))


def openssl(*args: str, data: bytes | None = None) -> bytes:
    result = subprocess.run(["openssl", *args], input=data, capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace"))
    return result.stdout


def rsa_info(private: Path) -> dict[str, object]:
    modulus_line = (
        openssl("rsa", "-in", str(private), "-noout", "-modulus").decode().strip()
    )
    modulus = modulus_line.split("=", 1)[1].lower()
    public_der = openssl("pkey", "-in", str(private), "-pubout", "-outform", "DER")
    return {
        "key_id": sha_bytes(public_der)[:16],
        "modulus_hex": modulus,
        "exponent": 65537,
    }


def rsa_attest(
    payload: dict[str, object], purpose: str, private: Path, key_id: str
) -> dict[str, object]:
    result = dict(payload)
    signature = openssl(
        "dgst",
        "-sha256",
        "-sign",
        str(private),
        data=canonical({"purpose": purpose, "payload": payload}),
    ).hex()
    result["attestation"] = {
        "scheme": "rsa-pkcs1v15-sha256",
        "key_id": key_id,
        "signature": signature,
    }
    return result


class FidelityCLITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.keys_tmp = Path(tempfile.mkdtemp(prefix="uios-fidelity-rsa-"))
        cls.keys: dict[str, Path] = {}
        cls.key_info: dict[str, dict[str, object]] = {}
        for name in ("root", "adapter", "implementer", "reviewer", "human"):
            path = cls.keys_tmp / f"{name}.pem"
            openssl(
                "genpkey",
                "-algorithm",
                "RSA",
                "-pkeyopt",
                "rsa_keygen_bits:2048",
                "-out",
                str(path),
            )
            cls.keys[name] = path
            cls.key_info[name] = rsa_info(path)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.keys_tmp)

    def setUp(self) -> None:
        self._owns_class_keys = not hasattr(type(self), "keys")
        if self._owns_class_keys:
            type(self).setUpClass()
        self.tmp = Path(tempfile.mkdtemp(prefix="uios-fidelity-test-"))
        self.repo = self.tmp / "repo"
        self.data = self.tmp / "data"
        self.repo.mkdir()
        (self.repo / "source.txt").write_text("real implementation source\n")
        self.design_run_id = "design-v1"
        self.run_id = "fidelity-v1"
        self._provision_trust()
        self._bootstrap_uios_and_design()
        self.reference = self.tmp / "reference.png"
        self.reference.write_bytes(png(2, 2, [(20, 30, 40, 255)] * 4))
        self.runtime_screenshot = self.tmp / "runtime.png"
        self.runtime_screenshot.write_bytes(png(2, 2, [(20, 30, 40, 255)] * 4, level=0))
        self.package = json.loads((self.design_run / "package.json").read_text())
        self.reference_ref = self._design_cas(self.reference.read_bytes())
        self.package["artifacts"] = [
            self._artifact(
                "reference-main", "rendered_preview", self.reference_ref, "image/png"
            )
        ]
        self.package["coverage"] = {
            "key_flows": [],
            "prototype_flows": [],
            "target_state_matrix": [
                {"target": "macos", "surface": "main", "states": ["ready"]}
            ],
        }
        self.contract = self._contract()
        contract_ref = self._design_cas(canonical(self.contract))
        self.package["artifacts"].append(
            self._artifact(
                "fidelity-contract",
                "fidelity_contract",
                contract_ref,
                "application/json",
            )
        )
        (self.design_run / "package.json").write_text(
            json.dumps(self.package, indent=2) + "\n"
        )
        self._design("sync", str(self.repo), "--run", self.design_run_id)
        self._design("freeze", str(self.repo), "--run", self.design_run_id)
        self._design("activate", str(self.repo), "--run", self.design_run_id)
        launcher = Path(
            subprocess.check_output(
                [
                    "python3",
                    "-c",
                    "import pathlib,sys;print(pathlib.Path(sys.executable).resolve())",
                ],
                text=True,
            ).strip()
        )
        app_interpreter = (
            launcher.parent.parent
            / "Resources"
            / "Python.app"
            / "Contents"
            / "MacOS"
            / "Python"
        )
        self.build = (
            app_interpreter.resolve() if app_interpreter.is_file() else launcher
        )
        self._provision_adapter()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp)
        if getattr(self, "_owns_class_keys", False):
            type(self).tearDownClass()
            for name in ("keys_tmp", "keys", "key_info"):
                try:
                    delattr(type(self), name)
                except AttributeError:
                    pass

    def _provision_trust(self) -> None:
        attestation = self.data / "attestation"
        attestation.mkdir(parents=True)
        root_info = self.key_info["root"]
        self.trust_root = {
            "schema_version": "uios.trust-root/v0.5",
            "key_id": root_info["key_id"],
            "algorithm": "rsa-pkcs1v15-sha256",
            "modulus_hex": root_info["modulus_hex"],
            "exponent": root_info["exponent"],
        }
        self.trust_root_path = attestation / "trust-root.json"
        self.trust_root_path.write_bytes(canonical(self.trust_root))
        for role, identity, key_name in (
            ("implementers", "implementation-agent:builder", "implementer"),
            ("reviewers", "independent-agent:reviewer", "reviewer"),
            ("humans", "human-user:owner", "human"),
        ):
            info = self.key_info[key_name]
            unsigned = {
                "schema_version": "uios.identity-enrollment/v0.5",
                "identity": identity,
                "role": {
                    "implementers": "implementer",
                    "reviewers": "reviewer",
                    "humans": "human",
                }[role],
                "trust_level": "root_attested",
                "verification": {
                    "scheme": "rsa-pkcs1v15-sha256",
                    "key_id": info["key_id"],
                    "modulus_hex": info["modulus_hex"],
                    "exponent": info["exponent"],
                },
            }
            signed = dict(unsigned)
            signed["trust_attestation"] = rsa_attest(
                unsigned,
                "identity-enrollment",
                self.keys["root"],
                str(self.key_info["root"]["key_id"]),
            )["attestation"]
            directory = attestation / role / identity.split(":", 1)[1]
            directory.mkdir(parents=True)
            (directory / "enrollment.json").write_bytes(canonical(signed))

    def _bootstrap_uios_and_design(self) -> None:
        uios = self.repo / ".ui-os"
        (uios / "evidence").mkdir(parents=True)
        project = {
            "schema_version": "uios.project/v0.2",
            "product": {
                "id": "fixture",
                "name": "Fixture",
                "primary_users": ["operator"],
                "critical_jobs": ["save"],
            },
            "targets": ["macos"],
            "status": {"agent_proposed_status": "draft", "verifier_status": "pending"},
            "gates": {
                "required_lanes": ["machine", "independent_ai", "human"],
                "human_task_evidence": "required_for_release",
            },
            "design": {"requirement": "mechanical", "active": None},
        }
        (uios / "project.json").write_text(json.dumps(project, indent=2) + "\n")
        (uios / "flows.json").write_text(
            '{"schema_version":"uios.flows/v0.1","flows":[],"states":[]}\n'
        )
        (uios / "tokens.json").write_text(
            '{"schema_version":"uios.tokens/v0.1","semantic":{"primary":"#141e28"},"platform_aliases":{}}\n'
        )
        evidence = {
            "schema_version": "uios.evidence/v0.1",
            "project": {"id": "fixture", "revision": None, "dirty": None},
            "inputs": {
                "contract_sha256": sha_file(uios / "project.json"),
                "flows_sha256": sha_file(uios / "flows.json"),
                "tokens_sha256": sha_file(uios / "tokens.json"),
            },
            "cells": [],
            "verdicts": {
                "machine": "pending",
                "independent_ai": "pending",
                "human": "pending",
                "release": "blocked",
            },
        }
        (uios / "evidence" / "manifest.json").write_text(
            json.dumps(evidence, indent=2) + "\n"
        )
        self._design(
            "init",
            str(self.repo),
            "--run-id",
            self.design_run_id,
            "--mode",
            "mechanical",
        )
        self.design_run = self.repo / ".ui-os" / "design" / "runs" / self.design_run_id
        self.context = json.loads((self.design_run / "context.json").read_text())

    def _design(self, *args: str, ok: bool = True) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            ["python3", str(DESIGN_CLI), *args], text=True, capture_output=True
        )
        if ok and result.returncode:
            self.fail(
                f"design command failed: {' '.join(args)}\n{result.stdout}\n{result.stderr}"
            )
        return result

    def _design_cas(self, payload: bytes) -> dict[str, object]:
        digest = sha_bytes(payload)
        path = self.design_run / "objects" / digest[:2] / digest
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        return {
            "path": f"objects/{digest[:2]}/{digest}",
            "sha256": digest,
            "size_bytes": len(payload),
        }

    @staticmethod
    def _artifact(
        artifact_id: str, kind: str, ref: dict[str, object], media_type: str
    ) -> dict[str, object]:
        scoped = kind != "fidelity_contract"
        return {
            "id": artifact_id,
            "group": "visual" if scoped else "handoff",
            "kind": kind,
            **ref,
            "media_type": media_type,
            "source_name": artifact_id,
            "editable": False,
            "executable": False,
            "targets": ["macos"],
            "surfaces": ["main"] if scoped else [],
            "states": ["ready"] if scoped else [],
            "flows": [],
            "prototype_manifest": None,
        }

    def _contract(self) -> dict[str, object]:
        assertions = {
            "semantic_nodes": [
                {
                    "id": "primary-action",
                    "role": "button",
                    "parent": None,
                    "order": 0,
                    "bounds": {"x": 0, "y": 0, "width": 1, "height": 1},
                    "name": "Save",
                    "enabled": True,
                    "visible": True,
                    "focusable": True,
                    "actions": ["save"],
                    "component_id": "primary-action",
                }
            ],
            "tokens": [{"id": "action.primary.background", "value": "#141e28"}],
            "content": [
                {"node_id": "primary-action", "text": "Save", "locale": "en-US"}
            ],
            "assets": [
                {
                    "node_id": "primary-action",
                    "asset_id": "reference-main",
                    "sha256": self.reference_ref["sha256"],
                }
            ],
            "focus_order": ["primary-action"],
            "interactions": [
                {
                    "action_id": "save",
                    "node_id": "primary-action",
                    "trigger": "activate",
                    "result_state": "ready",
                }
            ],
            "motion": [
                {
                    "id": "press",
                    "node_id": "primary-action",
                    "property": "scale",
                    "duration_ms": 120,
                    "frame_count": 8,
                    "easing": "ease-out",
                    "reduced_motion": "opacity-only",
                }
            ],
            "accessibility": [
                {
                    "node_id": "primary-action",
                    "standard": "WCAG 2.2",
                    "criterion": "4.1.2",
                    "expected": "button name and state exposed",
                }
            ],
        }
        self.expected_lanes = {
            "geometry": [
                {
                    "id": "primary-action",
                    "bounds": assertions["semantic_nodes"][0]["bounds"],
                }
            ],
            "semantic": [
                {
                    key: value
                    for key, value in assertions["semantic_nodes"][0].items()
                    if key != "bounds"
                }
            ],
            "tokens": assertions["tokens"],
            "content": assertions["content"],
            "assets": assertions["assets"],
            "focus": assertions["focus_order"],
            "interaction": assertions["interactions"],
            "motion": assertions["motion"],
            "accessibility": assertions["accessibility"],
        }
        return {
            "schema_version": "uios.fidelity-contract/v0.5",
            "design_run_id": self.design_run_id,
            "environments": [
                {
                    "id": "desktop",
                    "target": "macos",
                    "viewport": {"width": 2, "height": 2},
                    "scale": 1,
                    "theme": "dark",
                    "locale": "en-US",
                    "text_scale": 1,
                    "input": "pointer-keyboard",
                    "renderer": {
                        "name": "fixture",
                        "version": "1.0",
                        "backend": "software",
                    },
                    "font_hash": "a" * 64,
                    "capture_fps": 60,
                }
            ],
            "comparison_policies": [
                {
                    "id": "exact",
                    "mode": "exact",
                    "thresholds": {
                        "changed_pixel_ratio": 0,
                        "max_channel_delta": 0,
                        "geometry_delta_logical_units": 0,
                        "motion_duration_delta_ms": 0,
                        "motion_frame_delta": 0,
                    },
                    "masks": [],
                }
            ],
            "components": [
                {
                    "target": "macos",
                    "design_node_id": "design:macos:primary",
                    "semantic_id": "primary-action",
                    "expected_code_symbol": "macos.Main.PrimaryAction",
                    "runtime_locator": "accessibility-id=main.primary",
                }
            ],
            "cells": [
                {
                    "target": "macos",
                    "surface": "main",
                    "state": "ready",
                    "environment_id": "desktop",
                    "criticality": "critical",
                    "reference_artifact_id": "reference-main",
                    "required_lanes": ["visual", *self.expected_lanes],
                    "assertions": assertions,
                    "comparison_policy_id": "exact",
                }
            ],
            "release_policy": {
                "scope": "focused",
                "context_sha256": sha_bytes(canonical(self.context)),
                "design_artifacts_sha256": design_artifacts_sha(
                    self.package["artifacts"]
                ),
                "attestation_trust_root_sha256": sha_file(self.trust_root_path),
                "require_all_cells": True,
                "allow_unsupported": False,
                "require_independent_review": True,
                "require_human_acceptance": True,
            },
        }

    def _provision_adapter(
        self, *, policy: str = "macos-executable-within-build"
    ) -> None:
        self.adapter_config_path = self.tmp / "adapter-config.json"
        self.adapter_script = self.tmp / "trusted-adapter.py"
        adapter_private = self.keys["adapter"]
        adapter_key_id = self.key_info["adapter"]["key_id"]
        self.adapter_script.write_text(
            textwrap.dedent(f"""\
            #!/usr/bin/env python3
            import hashlib,json,os,subprocess
            from pathlib import Path
            def canonical(v): return (json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\\n').encode()
            config=json.loads(Path({str(self.adapter_config_path)!r}).read_text())
            env=json.loads(os.environ['UIOS_FIDELITY_ENVIRONMENT_JSON'])
            build=Path(os.environ['UIOS_FIDELITY_BUILD_PATH']).resolve()
            product=subprocess.Popen([str(build),'-c','import time;time.sleep(30)'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
            payload={{
              'schema_version':'uios.adapter-capture/v0.5','run_id':os.environ['UIOS_FIDELITY_RUN_ID'],'cell_id':os.environ['UIOS_FIDELITY_CELL_ID'],
              'target':os.environ['UIOS_FIDELITY_TARGET'],'surface':os.environ['UIOS_FIDELITY_SURFACE'],'state':os.environ['UIOS_FIDELITY_STATE'],'environment_id':os.environ['UIOS_FIDELITY_ENVIRONMENT_ID'],
              'build_sha256':os.environ['UIOS_FIDELITY_BUILD_SHA256'],
              'process':{{'app_id':os.environ['UIOS_FIDELITY_APP_ID'],'pid':product.pid,'launch_nonce':os.environ['UIOS_FIDELITY_PROCESS_NONCE'],'executable_sha256':hashlib.sha256(build.read_bytes()).hexdigest()}},
              'adapter':{{'id':'native-test-broker','version':'1.0.0','capabilities':config['capabilities']}},
              'environment_observed':env,'locator_hits':config['locator_hits'],'symbol_receipts':config['symbol_receipts'],
              'screenshot_path':config['screenshot_path'],'screenshot_sha256':hashlib.sha256(Path(config['screenshot_path']).read_bytes()).hexdigest(),'lanes':config['lanes'],
            }}
            for key,value in config.get('overrides',{{}}).items():
              if value is None: payload.pop(key,None)
              else: payload[key]=value
            message=canonical({{'purpose':'adapter-capture','payload':payload}})
            sig=subprocess.run(['openssl','dgst','-sha256','-sign',{str(adapter_private)!r}],input=message,capture_output=True,check=True).stdout.hex()
            payload['attestation']={{'scheme':'rsa-pkcs1v15-sha256','key_id':{str(adapter_key_id)!r},'signature':sig}}
            print(canonical(payload).decode(),end='')
        """)
        )
        self.adapter_script.chmod(0o700)
        info = self.key_info["adapter"]
        unsigned = {
            "schema_version": "uios.adapter-enrollment/v0.5",
            "adapter": "native-test-broker",
            "version": "1.0.0",
            "argv": [str(self.adapter_script)],
            "timeout_seconds": 10,
            "executable_sha256": sha_file(self.adapter_script),
            "process_policy": policy,
            "product_executable_relative_path": "."
            if policy == "macos-executable-within-build"
            else None,
            "trust_level": "root_attested",
            "verification": {
                "scheme": "rsa-pkcs1v15-sha256",
                "key_id": info["key_id"],
                "modulus_hex": info["modulus_hex"],
                "exponent": info["exponent"],
            },
        }
        signed = dict(unsigned)
        signed["trust_attestation"] = rsa_attest(
            unsigned,
            "adapter-enrollment",
            self.keys["root"],
            str(self.key_info["root"]["key_id"]),
        )["attestation"]
        directory = self.data / "attestation" / "adapters" / "native-test-broker"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "enrollment.json").write_bytes(canonical(signed))

    def cli(self, *args: str, ok: bool = True) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["UIOS_DATA_HOME"] = str(self.data)
        env["UIOS_TEST_MODE"] = "1"
        result = subprocess.run(
            ["python3", str(CLI), *args], text=True, capture_output=True, env=env
        )
        if ok and result.returncode:
            self.fail(
                f"command failed ({result.returncode}): {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}"
            )
        if not ok and result.returncode == 0:
            self.fail(f"command unexpectedly passed: {' '.join(args)}\n{result.stdout}")
        return result

    def _implementation_receipt(
        self, build: Path, *, implementer: str = "implementation-agent:builder"
    ) -> Path:
        spec = importlib.util.spec_from_file_location("fidelity_fixture_module", CLI)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        source = module.source_state(self.repo)
        payload = {
            "schema_version": "uios.implementation-principal/v0.5",
            "run_id": self.run_id,
            "implementer": implementer,
            "challenge": sha_bytes(os.urandom(32)),
            "contract_sha256": sha_file(
                self.repo
                / ".ui-os"
                / "fidelity"
                / "runs"
                / self.run_id
                / "contract.json"
            ),
            "source_tree_sha256": source["tree_sha256"],
            "targets": [
                {
                    "target": "macos",
                    "build_sha256": sha_file(build),
                    "app_id": "org.example.converter",
                    "adapter": "native-test-broker",
                }
            ],
            "issued_at": "2026-08-18T00:00:00Z",
        }
        signed = rsa_attest(
            payload,
            "implementation-principal",
            self.keys["implementer"],
            str(self.key_info["implementer"]["key_id"]),
        )
        path = self.tmp / "implementer-receipt.json"
        path.write_bytes(canonical(signed))
        return path

    def bootstrap(self, *, build: Path | None = None) -> dict[str, object]:
        self.cli("init", str(self.repo), "--run-id", self.run_id)
        build = build or self.build
        receipt = self._implementation_receipt(build)
        self.cli(
            "register-candidate",
            str(self.repo),
            "--run",
            self.run_id,
            "--implementer",
            "implementation-agent:builder",
            "--implementer-attestation",
            str(receipt),
            "--build",
            f"macos={build}",
            "--app-id",
            "macos=org.example.converter",
            "--adapter",
            "macos=native-test-broker",
        )
        return json.loads(
            (
                self.repo
                / ".ui-os"
                / "fidelity"
                / "runs"
                / self.run_id
                / "candidate.json"
            ).read_text()
        )

    def request(self) -> Path:
        path = self.tmp / "capture-request.json"
        path.write_bytes(
            canonical(
                {
                    "schema_version": "uios.adapter-invocation/v0.5",
                    "cell_id": "macos.main.ready.desktop",
                }
            )
        )
        return path

    def adapter_config(
        self,
        candidate: dict[str, object],
        *,
        screenshot: Path | None = None,
        lanes: dict[str, object] | None = None,
        capabilities: list[str] | None = None,
        overrides: dict[str, object] | None = None,
    ) -> None:
        target = candidate["targets"][0]  # type: ignore[index]
        config = {
            "capabilities": capabilities or ["visual", *self.expected_lanes],
            "locator_hits": {"accessibility-id=main.primary": ["primary-action"]},
            "symbol_receipts": [
                {
                    "component_id": "primary-action",
                    "expected_code_symbol": "macos.Main.PrimaryAction",
                    "indexer": "fixture-compiled-index/v1",
                    "artifact_sha256": target["build"]["sha256"],
                    "matches": 1,
                }
            ],
            "screenshot_path": str(screenshot or self.runtime_screenshot),
            "lanes": lanes if lanes is not None else self.expected_lanes,
            "overrides": overrides or {},
        }
        self.adapter_config_path.write_bytes(canonical(config))

    def capture_and_verify(
        self,
        candidate: dict[str, object],
        *,
        screenshot: Path | None = None,
        lanes: dict[str, object] | None = None,
        capabilities: list[str] | None = None,
        overrides: dict[str, object] | None = None,
        ok: bool = False,
    ) -> dict[str, object]:
        self.adapter_config(
            candidate,
            screenshot=screenshot,
            lanes=lanes,
            capabilities=capabilities,
            overrides=overrides,
        )
        self.cli(
            "capture",
            str(self.repo),
            "--run",
            self.run_id,
            "--bundle",
            str(self.request()),
        )
        result = self.cli(
            "verify", str(self.repo), "--run", self.run_id, "--json", ok=ok
        )
        return json.loads(result.stdout)

    def review_receipt(self) -> str:
        evidence_path = (
            self.repo / ".ui-os" / "fidelity" / "runs" / self.run_id / "evidence.json"
        )
        evidence = json.loads(evidence_path.read_text())
        roots = {
            "contract_sha256": evidence["contract_sha256"],
            "candidate_sha256": evidence["candidate_sha256"],
            "evidence_sha256": sha_file(evidence_path),
        }
        review_payload = {
            "schema_version": "uios.fidelity-review/v0.5",
            "run_id": self.run_id,
            "reviewer": "independent-agent:reviewer",
            "implementer": "implementation-agent:builder",
            "verdict": "unverified",
            "issued_at": "2026-08-18T00:01:00Z",
            "roots": roots,
            "expected_cell_ids": evidence["expected_cell_ids"],
            "observed_cell_ids": evidence["observed_cell_ids"],
            "findings": [],
        }
        review_signed = rsa_attest(
            review_payload,
            "fidelity-review",
            self.keys["reviewer"],
            str(self.key_info["reviewer"]["key_id"]),
        )
        review_input = self.tmp / "review.json"
        review_input.write_bytes(canonical(review_signed))
        review = json.loads(
            self.cli(
                "review-receipt",
                str(self.repo),
                "--run",
                self.run_id,
                "--reviewer",
                "independent-agent:reviewer",
                "--verdict",
                "unverified",
                "--attestation",
                str(review_input),
                "--json",
            ).stdout
        )
        return review["path"]

    @unittest.skipUnless(
        sys.platform == "darwin", "release-authoritative test broker is macOS-only"
    )
    def test_exact_comparison_is_provisional_and_cannot_activate(self) -> None:
        self.assertTrue(
            json.loads(self.cli("verify-contract", str(self.repo), "--json").stdout)[
                "valid"
            ]
        )
        candidate = self.bootstrap()
        verified = self.capture_and_verify(candidate)
        self.assertTrue(verified["comparison_passed"])
        self.assertFalse(verified["release_authoritative"])
        self.assertFalse(verified["machine_parity_passed"])
        review = self.review_receipt()
        self.cli(
            "verify-review",
            str(self.repo),
            "--run",
            self.run_id,
            "--receipt",
            review,
            "--json",
        )
        self.cli(
            "verify-review",
            str(self.repo),
            "--run",
            self.run_id,
            "--receipt",
            review,
            "--require-pass",
            "--json",
            ok=False,
        )
        blocked = self.cli(
            "activate",
            str(self.repo),
            "--run",
            self.run_id,
            "--review-receipt",
            review,
            ok=False,
        )
        self.assertIn("machine parity has not passed", blocked.stderr)
        self.assertFalse((self.repo / ".ui-os" / "fidelity" / "active.json").exists())
        evidence = json.loads(
            (self.repo / ".ui-os" / "evidence" / "manifest.json").read_text()
        )
        self.assertEqual(evidence["schema_version"], "uios.evidence/v0.2")
        self.assertEqual(
            evidence["verdicts"],
            {
                "machine": "pending",
                "independent_ai": "pending",
                "human": "pending",
                "release": "blocked",
            },
        )

    @unittest.skipUnless(
        sys.platform == "darwin", "kernel process binding is macOS-only"
    )
    def test_one_pixel_visual_drift_and_wrong_dimensions_fail(self) -> None:
        candidate = self.bootstrap()
        drift = self.tmp / "drift.png"
        drift.write_bytes(png(2, 2, [(21, 30, 40, 255), *([(20, 30, 40, 255)] * 3)]))
        result = self.capture_and_verify(candidate, screenshot=drift, ok=False)
        self.assertFalse(result["cells"][0]["lanes"]["visual"]["pass"])
        tiny = self.tmp / "tiny.png"
        tiny.write_bytes(png(1, 1, [(20, 30, 40, 255)]))
        result = self.capture_and_verify(candidate, screenshot=tiny, ok=False)
        self.assertIn(
            "dimension", json.dumps(result["cells"][0]["lanes"]["visual"]).lower()
        )

    @unittest.skipUnless(
        sys.platform == "darwin", "kernel process binding is macOS-only"
    )
    def test_token_match_cannot_hide_geometry_drift(self) -> None:
        candidate = self.bootstrap()
        lanes = json.loads(json.dumps(self.expected_lanes))
        lanes["geometry"][0]["bounds"]["x"] = 1
        result = self.capture_and_verify(candidate, lanes=lanes, ok=False)
        self.assertTrue(result["cells"][0]["lanes"]["tokens"]["pass"])
        self.assertFalse(result["cells"][0]["lanes"]["geometry"]["pass"])

    def test_manual_capture_and_bad_attested_bindings_are_rejected(self) -> None:
        candidate = self.bootstrap()
        manual = self.tmp / "manual.json"
        manual.write_text(
            json.dumps(
                {
                    "schema_version": "uios.adapter-capture/v0.5",
                    "cell_id": "macos.main.ready.desktop",
                    "screenshot_path": str(self.reference),
                    "process": {"app_id": "org.example.converter"},
                    "lanes": self.expected_lanes,
                }
            )
        )
        self.cli(
            "capture",
            str(self.repo),
            "--run",
            self.run_id,
            "--bundle",
            str(manual),
            ok=False,
        )
        if sys.platform == "darwin":
            for name, overrides in (
                ("build", {"build_sha256": "f" * 64}),
                ("environment", {"environment_id": "other"}),
                (
                    "nonce",
                    {
                        "process": {
                            "app_id": "org.example.converter",
                            "pid": os.getpid(),
                            "executable_sha256": sha_file(self.build),
                        }
                    },
                ),
            ):
                self.adapter_config(candidate, overrides=overrides)
                self.cli(
                    "capture",
                    str(self.repo),
                    "--run",
                    self.run_id,
                    "--bundle",
                    str(self.request()),
                    ok=False,
                )

    def test_missing_cell_and_unknown_schema_fail_closed(self) -> None:
        self.bootstrap()
        result = json.loads(
            self.cli(
                "verify", str(self.repo), "--run", self.run_id, "--json", ok=False
            ).stdout
        )
        self.assertEqual(result["missing_cell_ids"], ["macos.main.ready.desktop"])
        contract_path = self.design_run / self.package["artifacts"][-1]["path"]
        bad = json.loads(contract_path.read_text())
        bad["release_policy"]["surprise"] = True
        contract_path.write_bytes(canonical(bad))
        self.cli("verify-contract", str(self.repo), "--json", ok=False)

    @unittest.skipUnless(
        sys.platform == "darwin", "kernel process binding is macOS-only"
    )
    def test_unknown_unsupported_interaction_and_motion_fail(self) -> None:
        candidate = self.bootstrap()
        capabilities = [
            "visual",
            *[lane for lane in self.expected_lanes if lane != "focus"],
            "future-lane",
        ]
        result = self.capture_and_verify(candidate, capabilities=capabilities, ok=False)
        self.assertEqual(result["cells"][0]["lanes"]["focus"]["status"], "unsupported")
        lanes = json.loads(json.dumps(self.expected_lanes))
        del lanes["interaction"]
        result = self.capture_and_verify(candidate, lanes=lanes, ok=False)
        self.assertEqual(
            result["cells"][0]["lanes"]["interaction"]["status"], "missing"
        )
        lanes = json.loads(json.dumps(self.expected_lanes))
        del lanes["motion"][0]["reduced_motion"]
        result = self.capture_and_verify(candidate, lanes=lanes, ok=False)
        self.assertFalse(result["cells"][0]["lanes"]["motion"]["pass"])

    @unittest.skipUnless(
        sys.platform == "darwin", "kernel process binding is macOS-only"
    )
    def test_tamper_self_review_and_stale_roots_fail(self) -> None:
        candidate = self.bootstrap()
        self.capture_and_verify(candidate)
        self.cli(
            "review-receipt",
            str(self.repo),
            "--run",
            self.run_id,
            "--reviewer",
            "independent-agent:builder",
            "--verdict",
            "pass",
            "--attestation",
            str(self.tmp / "missing.json"),
            ok=False,
        )
        review = self.review_receipt()
        index_path = (
            self.repo
            / ".ui-os"
            / "fidelity"
            / "runs"
            / self.run_id
            / "captures"
            / "macos.main.ready.desktop.json"
        )
        index = json.loads(index_path.read_text())
        record_path = self.repo / ".ui-os" / "fidelity" / index["record_ref"]["path"]
        record = json.loads(record_path.read_text())
        record["lanes"]["tokens"][0]["value"] = "#fff"
        record_path.write_bytes(canonical(record))
        result = json.loads(
            self.cli(
                "verify", str(self.repo), "--run", self.run_id, "--json", ok=False
            ).stdout
        )
        self.assertIn("cas bytes do not match", " ".join(result["errors"]).lower())
        stale = self.cli(
            "verify-review",
            str(self.repo),
            "--run",
            self.run_id,
            "--receipt",
            review,
            "--json",
            ok=False,
        )
        self.assertIn("roots do not match", stale.stdout)

    def test_fake_active_design_without_freeze_review_is_rejected(self) -> None:
        lock = self.design_run / "direction-lock.json"
        lock.unlink()
        self.cli("verify-contract", str(self.repo), "--json", ok=False)

    def plan(self, *, check: bool = False, ok: bool = True) -> dict[str, object]:
        flags = ["--check"] if check else []
        return json.loads(
            self.cli(
                "implementation-plan",
                str(self.repo),
                "--run",
                self.run_id,
                *flags,
                "--json",
                ok=ok,
            ).stdout
        )

    def register_missing_receipt(self) -> subprocess.CompletedProcess[str]:
        return self.cli(
            "register-candidate",
            str(self.repo),
            "--run",
            self.run_id,
            "--implementer",
            "implementation-agent:builder",
            "--implementer-attestation",
            str(self.tmp / "missing-receipt.json"),
            "--build",
            f"macos={self.build}",
            "--app-id",
            "macos=org.example.converter",
            "--adapter",
            "macos=native-test-broker",
            ok=False,
        )

    def test_implementation_plan_projects_exact_reference_and_all_lanes(self) -> None:
        output = self.plan()
        plan = output["plan"]
        order = plan["work_orders"][0]
        self.assertEqual(order["cell_id"], "macos.main.ready.desktop")
        self.assertEqual(order["reference"]["sha256"], self.reference_ref["sha256"])
        self.assertEqual(
            (self.repo / order["reference"]["path"]).read_bytes(),
            self.reference.read_bytes(),
        )
        self.assertEqual(order["environment"], self.contract["environments"][0])
        self.assertEqual(order["components"], self.contract["components"])
        self.assertEqual(order["reference"]["targets"], ["macos"])
        self.assertEqual(order["reference"]["states"], ["ready"])
        self.assertIn("flows", order["supporting_artifacts"][0])
        self.assertEqual(order["assertions"], self.contract["cells"][0]["assertions"])
        self.assertEqual(set(order["required_lanes"]), {"visual", *self.expected_lanes})
        self.assertFalse(output["release_eligible"])
        before = Path(output["path"]).read_bytes()
        self.assertEqual(
            self.plan(check=True)["implementation_plan_sha256"], sha_bytes(before)
        )
        self.assertEqual(Path(output["path"]).read_bytes(), before)
        self.assertFalse((Path(output["path"]).parent / "candidate.json").exists())
        try:
            import jsonschema
        except ImportError:
            return  # exact projection checks above run without third-party packages
        jsonschema.Draft202012Validator(
            json.loads((PLUGIN / "schemas/implementation-plan.schema.json").read_text())
        ).validate(plan)

    def test_coding_plan_does_not_create_or_bypass_runtime_authority(self) -> None:
        self.trust_root_path.unlink()
        self.assertTrue(self.plan()["valid"])
        result = self.cli("init", str(self.repo), "--run-id", self.run_id, ok=False)
        self.assertIn("trust root", result.stderr.lower())
        self.assertFalse((self.repo / ".ui-os/fidelity/active.json").exists())

    def test_missing_tampered_or_partial_plan_blocks_registration(self) -> None:
        self.cli("init", str(self.repo), "--run-id", self.run_id)
        path = (
            self.repo
            / ".ui-os/fidelity/runs"
            / self.run_id
            / "implementation-plan.json"
        )
        original = path.read_bytes()
        for mutation in (
            "missing",
            "removed-cell",
            "duplicate-cell",
            "wrong-reference",
            "extra-field",
        ):
            with self.subTest(mutation=mutation):
                value = json.loads(original)
                if mutation == "missing":
                    path.unlink()
                else:
                    if mutation == "removed-cell":
                        value["work_orders"] = []
                    elif mutation == "duplicate-cell":
                        value["work_orders"] *= 2
                    elif mutation == "wrong-reference":
                        value["work_orders"][0]["reference"]["sha256"] = "0" * 64
                    else:
                        value["pass"] = True
                    path.write_bytes(canonical(value))
                result = self.register_missing_receipt()
                self.assertIn("implementation plan", result.stderr)
                self.assertFalse((path.parent / "candidate.json").exists())
                path.write_bytes(original)

    def test_all_protected_design_bytes_are_checked_without_rewriting(self) -> None:
        output = self.plan()
        for ref in output["plan"]["protected_files"]:
            with self.subTest(path=ref["path"]):
                path = self.repo / ref["path"]
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                self.assertFalse(self.plan(check=True, ok=False)["valid"])
                self.assertEqual(path.read_bytes(), original + b"\n")
                path.write_bytes(original)

    def test_candidate_is_plan_bound_and_cannot_be_replaced(self) -> None:
        candidate = self.bootstrap()
        plan = self.plan(check=True)
        self.assertEqual(
            candidate["implementation_plan_sha256"], plan["implementation_plan_sha256"]
        )
        self.assertEqual(
            candidate["design_asset_root_sha256"],
            plan["plan"]["bindings"]["design_asset_root_sha256"],
        )
        path = self.repo / ".ui-os/fidelity/runs" / self.run_id / "candidate.json"
        before = path.read_bytes()
        result = self.register_missing_receipt()
        self.assertIn("immutable", result.stderr)
        self.assertEqual(path.read_bytes(), before)
        candidate["implementation_plan_sha256"] = "0" * 64
        path.write_bytes(canonical(candidate))
        result = self.cli(
            "verify", str(self.repo), "--run", self.run_id, "--json", ok=False
        )
        self.assertIn("candidate plan root is stale", result.stdout)

    def test_reapproved_same_contract_invalidates_old_implementation_plan(self) -> None:
        self.bootstrap()
        before = self.plan(check=True)["implementation_plan_sha256"]
        # Test-only new freeze. Valid design, same fidelity bytes, different approval root.
        (self.design_run / "direction-lock.json").unlink()
        self._design("freeze", str(self.repo), "--run", self.design_run_id)
        self._design(
            "activate", str(self.repo), "--run", self.design_run_id, "--replace"
        )
        self.cli("verify-contract", str(self.repo), "--json")
        result = self.plan(check=True, ok=False)
        self.assertIn("drifted", " ".join(result["errors"]))
        path = (
            self.repo
            / ".ui-os/fidelity/runs"
            / self.run_id
            / "implementation-plan.json"
        )
        self.assertEqual(sha_file(path), before)
        self.cli("verify", str(self.repo), "--run", self.run_id, "--json", ok=False)

    def test_legacy_candidate_plan_is_not_silently_backfilled(self) -> None:
        candidate = self.bootstrap()
        run = self.repo / ".ui-os/fidelity/runs" / self.run_id
        candidate["schema_version"] = "uios.implementation-candidate/v0.5"
        candidate.pop("implementation_plan_sha256")
        candidate.pop("design_asset_root_sha256")
        (run / "candidate.json").write_bytes(canonical(candidate))
        (run / "implementation-plan.json").unlink()
        self.assertIn("legacy", " ".join(self.plan(ok=False)["errors"]))
        self.assertFalse((run / "implementation-plan.json").exists())
        self.cli("verify", str(self.repo), "--run", self.run_id, "--json", ok=False)

    @unittest.skipUnless(
        sys.platform == "darwin", "kernel process binding is macOS-only"
    )
    def test_drift_report_contains_precise_deltas_and_raw_pairs_never_release(
        self,
    ) -> None:
        candidate = self.bootstrap()
        self.runtime_screenshot.write_bytes(
            png(2, 2, [(20, 30, 40, 255)] * 3 + [(255, 0, 0, 255)])
        )
        lanes = json.loads(json.dumps(self.expected_lanes))
        lanes["tokens"][0]["value"] = "#ffffff"
        self.capture_and_verify(candidate, lanes=lanes)
        design_bytes = {
            str(path): path.read_bytes()
            for path in self.design_run.rglob("*")
            if path.is_file()
        }
        output = json.loads(
            self.cli(
                "drift-report", str(self.repo), "--run", self.run_id, "--json", ok=False
            ).stdout
        )
        self.assertFalse(output["release_eligible"])
        self.assertFalse(output["comparison_passed"])
        self.assertFalse(output["release_authoritative"])
        self.assertTrue(output["comparison_deviations_evaluated"])
        self.assertEqual(
            set(output["unapproved_deviations"]),
            {"macos.main.ready.desktop:visual", "macos.main.ready.desktop:tokens"},
        )
        by_lane = {item["lane"]: item for item in output["failed_cells"]}
        self.assertEqual(
            by_lane["visual"]["details"]["changed_bounds_inclusive_px"], [1, 1, 1, 1]
        )
        self.assertEqual(
            by_lane["tokens"]["details"]["differences"][0]["pointer"], "/0/value"
        )
        pair = output["pairs"][0]
        self.assertTrue(Path(pair["difference"]["diagnostic_path"]).is_file())
        self.assertEqual(
            Path(pair["reference"]["diagnostic_path"]).read_bytes(),
            self.reference.read_bytes(),
        )
        self.assertEqual(
            Path(pair["observed"]["diagnostic_path"]).read_bytes(),
            self.runtime_screenshot.read_bytes(),
        )
        page = Path(output["report_path"]).read_text()
        self.assertIn("NOT delivery acceptance", page)
        self.assertEqual(sha_file(Path(output["report_path"])), output["report_sha256"])
        self.assertFalse((self.repo / ".ui-os/fidelity/active.json").exists())
        self.assertEqual(
            design_bytes,
            {
                str(path): path.read_bytes()
                for path in self.design_run.rglob("*")
                if path.is_file()
            },
        )
        env = {**os.environ, "UIOS_DATA_HOME": str(self.data), "UIOS_TEST_MODE": "1"}
        result = subprocess.run(
            [
                sys.executable,
                str(PLUGIN / "scripts/ui_os.py"),
                "fidelity-check",
                str(self.repo),
                "--run",
                self.run_id,
                "--json",
            ],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(
            json.loads(result.stdout)["failed_cells"], output["failed_cells"]
        )

    def test_plan_and_report_missing_capture_do_not_imply_progress(self) -> None:
        self.bootstrap()
        output = json.loads(
            self.cli(
                "drift-report", str(self.repo), "--run", self.run_id, "--json", ok=False
            ).stdout
        )
        self.assertFalse(output["comparison_passed"])
        self.assertFalse(output["release_eligible"])
        self.assertEqual(len(output["failed_cells"]), 10)
        self.assertFalse(output["comparison_deviations_evaluated"])
        self.assertIsNone(output["pairs"][0]["observed"])

    def test_cross_platform_multistate_work_orders_cannot_be_narrowed(self) -> None:
        project_path = self.repo / ".ui-os/project.json"
        project = json.loads(project_path.read_text())
        project["targets"] = ["macos", "windows"]
        project["design"]["active"] = None
        project_path.write_bytes(canonical(project))
        self.design_run_id = "cross-platform-design"
        self._design(
            "init",
            str(self.repo),
            "--run-id",
            self.design_run_id,
            "--mode",
            "mechanical",
        )
        self.design_run = self.repo / ".ui-os/design/runs" / self.design_run_id
        package = json.loads((self.design_run / "package.json").read_text())
        context = json.loads((self.design_run / "context.json").read_text())
        contract = json.loads(json.dumps(self.contract))
        base_cell = contract["cells"][0]
        base_env = contract["environments"][0]
        base_component = contract["components"][0]
        contract.update(
            design_run_id=self.design_run_id, cells=[], components=[], environments=[]
        )
        package["artifacts"] = []
        package["coverage"] = {
            "key_flows": [],
            "prototype_flows": [],
            "target_state_matrix": [],
        }
        for number, target in enumerate(project["targets"]):
            environment = {**base_env, "id": f"desktop-{target}", "target": target}
            contract["environments"].append(environment)
            contract["components"].append(
                {
                    **base_component,
                    "target": target,
                    "expected_code_symbol": f"{target}.Main.PrimaryAction",
                }
            )
            package["coverage"]["target_state_matrix"].append(
                {"target": target, "surface": "main", "states": ["ready", "loading"]}
            )
            for index, state in enumerate(("ready", "loading")):
                ref = self._design_cas(
                    png(2, 2, [(20 + number, 30 + index, 40, 255)] * 4)
                )
                artifact = self._artifact(
                    f"reference-{target}-{state}", "rendered_preview", ref, "image/png"
                )
                artifact.update(targets=[target], states=[state])
                package["artifacts"].append(artifact)
                cell = json.loads(json.dumps(base_cell))
                cell.update(
                    target=target,
                    state=state,
                    environment_id=environment["id"],
                    reference_artifact_id=artifact["id"],
                )
                cell["assertions"]["assets"][0].update(
                    asset_id=artifact["id"], sha256=ref["sha256"]
                )
                contract["cells"].append(cell)
        contract["release_policy"].update(
            context_sha256=sha_bytes(canonical(context)),
            design_artifacts_sha256=design_artifacts_sha(package["artifacts"]),
        )
        artifact = self._artifact(
            "fidelity-contract",
            "fidelity_contract",
            self._design_cas(canonical(contract)),
            "application/json",
        )
        artifact["targets"] = project["targets"]
        package["artifacts"].append(artifact)
        (self.design_run / "package.json").write_bytes(canonical(package))
        self._design("sync", str(self.repo), "--run", self.design_run_id)
        self._design("freeze", str(self.repo), "--run", self.design_run_id)
        self._design(
            "activate", str(self.repo), "--run", self.design_run_id, "--replace"
        )
        output = self.plan()
        orders = output["plan"]["work_orders"]
        self.assertEqual(len(orders), 4)
        self.assertEqual(
            {(item["target"], item["state"]) for item in orders},
            {
                (target, state)
                for target in project["targets"]
                for state in ("ready", "loading")
            },
        )
        self.assertEqual(len({item["reference"]["sha256"] for item in orders}), 4)
        self.assertIn(
            "target sets must each equal", self.register_missing_receipt().stderr
        )
        output["plan"]["work_orders"] = [
            item for item in orders if item["target"] == "macos"
        ]
        Path(output["path"]).write_bytes(canonical(output["plan"]))
        self.assertFalse(self.plan(check=True, ok=False)["valid"])

    def test_value_diagnostics_bound_output_and_escape_json_pointers(self) -> None:
        spec = importlib.util.spec_from_file_location("fidelity_delta_module", CLI)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        result = module.value_differences({"a/b~c": [1, None]}, {"a/b~c": [2]}, limit=1)
        self.assertEqual(result["differences"][0]["pointer"], "/a~1b~0c/0")
        self.assertTrue(result["differences_truncated"])
        self.assertEqual(len(result["differences"]), 1)

    def test_contract_pinned_trust_root_and_cell_scoped_components(self) -> None:
        spec = importlib.util.spec_from_file_location("fidelity_cell_scope_module", CLI)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        contract = json.loads(json.dumps(self.contract))
        contract["components"].append(
            {
                "target": "macos",
                "design_node_id": "design:macos:saved-only",
                "semantic_id": "saved-only",
                "expected_code_symbol": "macos.Saved.Only",
                "runtime_locator": "accessibility-id=saved.only",
            }
        )
        scoped = module.cell_components(contract, contract["cells"][0])
        self.assertEqual([item["semantic_id"] for item in scoped], ["primary-action"])

        wrong_size = json.loads(json.dumps(self.contract))
        wrong_size["environments"][0]["viewport"] = {"width": 3, "height": 3}
        artifacts = {item["id"]: item for item in self.package["artifacts"]}
        errors = module.validate_contract(
            wrong_size,
            self.design_run_id,
            artifacts,
            self.design_run.resolve(),
            self.package,
        )
        self.assertTrue(
            any("reference PNG dimensions" in error for error in errors), errors
        )

        self.bootstrap()
        self.trust_root_path.write_text('{"tampered":true}\n')
        result = self.cli(
            "verify", str(self.repo), "--run", self.run_id, "--json", ok=False
        )
        self.assertIn("trust root", result.stdout.lower())

    def test_generic_runtime_adapter_is_never_release_authoritative(self) -> None:
        self._provision_adapter(policy="root-attested-runtime")
        candidate = self.bootstrap()
        if sys.platform == "darwin":
            verified = self.capture_and_verify(candidate)
            self.assertTrue(verified["comparison_passed"])
            self.assertFalse(verified["release_authoritative"])
            self.assertFalse(verified["machine_parity_passed"])
            review = self.review_receipt()
            self.cli(
                "activate",
                str(self.repo),
                "--run",
                self.run_id,
                "--review-receipt",
                review,
                ok=False,
            )
            self.assertFalse(
                (self.repo / ".ui-os" / "fidelity" / "active.json").exists()
            )

    def test_activate_rejects_unknown_uios_property_without_writes(self) -> None:
        self.bootstrap()
        project_path = self.repo / ".ui-os" / "project.json"
        project = json.loads(project_path.read_text())
        project["unknown_property"] = True
        project_path.write_bytes(canonical(project))
        blocked = self.cli(
            "activate",
            str(self.repo),
            "--run",
            self.run_id,
            "--review-receipt",
            "missing.json",
            ok=False,
        )
        self.assertIn("invalid UIOS project", blocked.stderr)
        self.assertFalse((self.repo / ".ui-os" / "fidelity" / "active.json").exists())


if __name__ == "__main__":
    unittest.main()
