"""Human-readable diagnostics derived from recomputed fidelity evidence, never authority."""

from __future__ import annotations

import base64
import html
import json
import zlib
from pathlib import Path
from typing import Any


def rgba_png(width: int, height: int, pixels: list[tuple[int, ...]]) -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            len(payload).to_bytes(4, "big")
            + kind
            + payload
            + (zlib.crc32(kind + payload) & 0xFFFFFFFF).to_bytes(4, "big")
        )

    rows = [
        b"\x00"
        + b"".join(bytes(pixel) for pixel in pixels[y * width : (y + 1) * width])
        for y in range(height)
    ]
    header = (
        width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes([8, 6, 0, 0, 0])
    )
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"".join(rows)))
        + chunk(b"IEND", b"")
    )


def difference_image(
    core: Any, reference: bytes, observed: bytes, masks: list[dict[str, Any]]
) -> bytes | None:
    rw, rh, rp = core.decode_png(reference)
    ow, oh, op = core.decode_png(observed)
    if (rw, rh) != (ow, oh):
        return None  # never resize a mismatched runtime to manufacture similarity
    pixels = []
    for index, (left, right) in enumerate(zip(rp, op)):
        if core.masked(index % rw, index // rw, rw, rh, masks):
            pixels.append((128, 128, 128, 255))
        elif left != right:
            pixels.append((255, 0, 160, 255))
        else:
            pixels.append((0, 0, 0, 255))
    return rgba_png(rw, rh, pixels)


def render_report(
    core: Any, repo: Path, run_id: str, evidence: dict[str, Any], evidence_sha: str
) -> dict[str, Any]:
    run = core.run_path(repo, run_id)
    out = run / "diagnostics" / evidence_sha
    errors = list(evidence.get("errors", []))
    pairs = []
    orders = []
    plan_sha = None
    try:
        plan, plan_sha = core.ensure_implementation_plan(repo, run_id, check_only=True)
        orders = plan["work_orders"]
    except core.FidelityError as exc:
        errors.append(str(exc))
    results = {item["id"]: item for item in evidence.get("cells", [])}
    for order in orders:
        cell_id = order["cell_id"]
        result = results.get(cell_id)
        pair = {
            "cell_id": cell_id,
            "reference": order["reference"],
            "observed": None,
            "difference": None,
            "lanes": result.get("lanes", {}) if result else {},
            "errors": [],
        }
        try:
            reference = core.assert_regular(
                repo / order["reference"]["path"], label="report reference", anchor=repo
            ).read_bytes()
            if core.sha_bytes(reference) != order["reference"]["sha256"]:
                raise core.FidelityError(
                    "report reference changed after plan validation"
                )
            core.write_bytes(out / cell_id / "reference.png", reference, anchor=repo)
            pair["reference"] = {
                **pair["reference"],
                "diagnostic_path": str(out / cell_id / "reference.png"),
            }
            if not result or not result.get("capture_sha256"):
                raise core.FidelityError(
                    "no verified capture record for this cell; implementation is not demonstrated"
                )
            record, capture_sha = core.read_capture(repo, run, cell_id)
            if capture_sha != result["capture_sha256"]:
                raise core.FidelityError(
                    "capture changed after evidence computation; re-run diagnostics"
                )
            observed = core.cas_read(
                core.fidelity_root(repo),
                record.get("screenshot_ref"),
                "diagnostic adapter screenshot",
            )
            core.decode_png(observed)
            core.write_bytes(out / cell_id / "observed.png", observed, anchor=repo)
            pair["observed"] = {
                **record["screenshot_ref"],
                "diagnostic_path": str(out / cell_id / "observed.png"),
            }
            diff = difference_image(
                core, reference, observed, order["comparison_policy"]["masks"]
            )
            if diff is not None:
                path = out / cell_id / "difference.png"
                core.write_bytes(path, diff, anchor=repo)
                pair["difference"] = {
                    "diagnostic_path": str(path),
                    "sha256": core.sha_bytes(diff),
                }
        except (core.FidelityError, OSError, KeyError, TypeError) as exc:
            pair["errors"].append(str(exc))
        pairs.append(pair)
    payload = {
        "schema_version": "uios.fidelity-diagnostics/v0.5.1",
        **core.verification_output(evidence, evidence_sha),
        "diagnostics_only": True,
        "release_eligible": False,
        "implementation_plan_sha256": plan_sha,
        "planned_cell_ids": [order["cell_id"] for order in orders],
        "pairs": pairs,
        "errors": list(dict.fromkeys(errors)),
    }
    # A diagnostic report is not a verifier receipt and cannot advance readiness.
    payload["schema_version"] = "uios.fidelity-diagnostics/v0.5.1"
    esc = html.escape

    def figure(label: str, ref: dict[str, Any] | None) -> str:
        if not ref or not ref.get("diagnostic_path"):
            return f"<figure><figcaption>{esc(label)}</figcaption><p>Unavailable — not pass</p></figure>"
        path = core.assert_regular(
            Path(ref["diagnostic_path"]), label="diagnostic image", anchor=repo
        )
        data = path.read_bytes()
        if core.sha_bytes(data) != ref["sha256"]:
            raise core.FidelityError("diagnostic image changed while rendering")
        encoded = base64.b64encode(data).decode("ascii")
        return f'<figure><figcaption>{esc(label)}</figcaption><img src="data:image/png;base64,{encoded}" alt="{esc(label)}"><code>{ref["sha256"]}</code></figure>'

    sections = []
    for pair in pairs:
        figures = (
            figure("Approved reference", pair["reference"])
            + figure("Adapter capture — provisional", pair["observed"])
            + figure(
                "Difference: pink = changed, gray = pre-approved mask",
                pair["difference"],
            )
        )
        detail = esc(
            json.dumps(
                {"errors": pair["errors"], "lanes": pair["lanes"]},
                ensure_ascii=False,
                indent=2,
            )
        )
        failed = sum(not lane["pass"] for lane in pair["lanes"].values())
        sections.append(
            f'<section><h2>{esc(pair["cell_id"])}</h2><div class="pair">{figures}</div><details><summary>Exact lane results · {failed} failed of {len(pair["lanes"])} observed lane results</summary><pre>{detail}</pre></details></section>'
        )
    page = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>UIOS fidelity diagnostics</title>
<style>body{{font:15px system-ui;margin:32px;color:#17212b;background:#f5f7fa}}h1{{margin-bottom:8px}}section{{background:white;padding:24px;margin:24px 0;border:1px solid #ccd3dc;border-radius:12px}}.pair{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px}}figure{{margin:0;min-width:0}}img{{display:block;width:100%;height:auto;margin:12px 0;image-rendering:auto}}code,pre{{white-space:pre-wrap;overflow-wrap:anywhere}}code{{font-size:11px}}pre{{background:#eef1f5;padding:16px}}.status{{padding:16px;background:#fff0cd;border:1px solid #a87000}}@media(max-width:850px){{.pair{{grid-template-columns:1fr}}body{{margin:16px}}}}</style>
<h1>Approved design → implementation diagnostics</h1><p class="status">NOT delivery acceptance. Adapter comparisons remain provisional without release-authoritative capture, independent review and required human acceptance. No image is resized for comparison; display scaling is presentation only.</p>
<p>Run: {esc(run_id)} · evidence SHA-256: <code>{evidence_sha}</code></p>
<p>Comparison passed: {str(evidence.get("comparison_passed") is True).lower()} · release authoritative: {str(evidence.get("release_authoritative") is True).lower()} · release eligible: false</p>
<pre>{esc(json.dumps(payload["errors"], ensure_ascii=False, indent=2))}</pre>{"".join(sections)}</html>"""
    report = out / "report.html"
    core.write_bytes(report, page.encode("utf-8"), anchor=repo)
    payload["report_path"] = str(report)
    payload["report_sha256"] = core.sha_file(report)
    core.write_json(out / "report.json", payload, anchor=repo)
    return payload
