#!/usr/bin/env python3
"""Generate a synthetic artifact pack for crosscheck (SPEC_V01 §6).

Everything in the pack is produced by this script from one integer seed: no real
samples, no real measurements. Running it twice with the same seed writes
byte-identical directories.

Usage:
    python3 examples/synth_omics/make_pack.py --seed 7 --out pack_dir
"""

import argparse
import csv
import hashlib
import json
import math
import random
import statistics
from pathlib import Path

SCHEMA_MANIFEST = "crosscheck.manifest/0.1"
SCHEMA_CLAIMS = "crosscheck.claims/0.1"

N_PER_GROUP = 10
FEATURES = [f"Taxon_{i:02d}" for i in range(1, 13)]
# Intended direction of the B-vs-A shift: +1 up, -1 down, 0 flat, None unconstrained.
DIRECTIONS = {"Taxon_01": 1, "Taxon_02": -1, "Taxon_03": 0}
SHIFT = {1: 0.9, -1: -0.9, 0: 0.0}
SIGMA = 0.35
TOL = 0.005

GROUP_A = [f"S{i:02d}" for i in range(1, N_PER_GROUP + 1)]
GROUP_B = [f"S{i:02d}" for i in range(N_PER_GROUP + 1, 2 * N_PER_GROUP + 1)]
SAMPLES = GROUP_A + GROUP_B


def group_of(sample):
    """Return the group label of a sample id."""
    return "A" if sample in GROUP_A else "B"


def log2_fold_change(values):
    """log2 of the B-group mean over the A-group mean."""
    mean_a = statistics.fmean(v for s, v in values if group_of(s) == "A")
    mean_b = statistics.fmean(v for s, v in values if group_of(s) == "B")
    return math.log2(mean_b / mean_a)


def draw_feature(rng, feature):
    """Draw one feature's 20 abundance values by rejection sampling.

    The draw is repeated until the group fold change has the size and sign the
    report will claim, so the pack never contradicts its own wording. The stream
    is a single ``random.Random(seed)``, so the result is reproducible.
    """
    direction = DIRECTIONS.get(feature)
    base = rng.uniform(1.5, 3.0)
    shift = SHIFT[direction] if direction in SHIFT else rng.uniform(-0.3, 0.3)
    while True:
        values = []
        for sample in SAMPLES:
            mu = base + (shift if group_of(sample) == "B" else 0.0)
            values.append((sample, round(rng.lognormvariate(mu, SIGMA), 4)))
        lfc = log2_fold_change(values)
        if direction is None:
            return values, lfc
        if direction == 1 and lfc >= 0.5:
            return values, lfc
        if direction == -1 and lfc <= -0.5:
            return values, lfc
        if direction == 0 and abs(lfc) <= 0.2:
            return values, lfc


def synthetic_pvalue(rng, lfc):
    """A synthetic p-value: a logistic of |log2FC| plus noise. Not a real test."""
    return round(1.0 / (1.0 + math.exp(3.0 * abs(lfc) + rng.uniform(-0.5, 0.5))), 4)


def write_csv(path, header, rows):
    """Write a CSV file with LF line endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def sha256_file(path):
    """Hex sha256 of a file's bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_report(seed, facts):
    """Return the report lines; sentences sit on lines 4-9."""
    return [
        "# 合成组学示例报告",
        "",
        f"本报告与数据文件全部由脚本生成（种子 {seed}），不含真实样本。",
        f"共 {2 * N_PER_GROUP} 例样本，其中 A 组 {N_PER_GROUP} 例、B 组 {N_PER_GROUP} 例。",
        f"Taxon_01 的 log2FC 为 {facts['lfc01']}，与 B 组丰度上调相关。",
        f"Taxon_02 的 log2FC 为 {facts['lfc02']}，与 B 组丰度下调相关。",
        f"Taxon_03 的 log2FC 为 {facts['lfc03']}，与组别无明显关联。",
        f"Taxon_01 在全部样本中的平均丰度为 {facts['mean01']}。",
        f"Taxon_02 在全部样本中的平均丰度为 {facts['mean02']}。",
    ]


def claim(cid, kind, ctype, text, locator, params, direction=None, note=None, depends_on=None):
    """Build one claim object in the order SPEC_V01 §3 lists the fields."""
    item = {
        "id": cid,
        "kind": kind,
        "type": ctype,
        "text": text,
        "locator": locator,
        "params": params,
    }
    if direction is not None:
        item["asserts_direction"] = direction
    if note is not None:
        item["note"] = note
    if depends_on is not None:
        item["depends_on"] = depends_on
    return item


def build_claims(facts, de_sha256):
    """Twelve sentence claims plus two file-level claims (hash and shape)."""
    lfc01, lfc02, lfc03 = facts["lfc01"], facts["lfc02"], facts["lfc03"]
    mean01, mean02 = facts["mean01"], facts["mean02"]
    return [
        claim(
            "C001", "sample_n", "count", "A 组样本数为 10", "report.md#L4",
            {"file": "data/samples.csv", "where": {"group": "A"}, "expected": N_PER_GROUP},
        ),
        claim(
            "C002", "text_number", "numeric", "样本总数为 20", "report.md#L4",
            {"file": "report.md", "quote": f"共 {2 * N_PER_GROUP} 例样本",
             "value": 2 * N_PER_GROUP, "tol": TOL},
        ),
        claim(
            "C003", "csv_cell", "numeric", f"Taxon_01 的 log2FC 为 {lfc01}", "report.md#L5",
            {"file": "data/de.csv", "where": {"feature": "Taxon_01"}, "column": "log2fc",
             "expected": float(lfc01), "tol": TOL},
            direction="up",
        ),
        claim(
            "C004", "text_number", "numeric", f"报告写明 Taxon_01 的 log2FC 为 {lfc01}", "report.md#L5",
            {"file": "report.md", "quote": f"log2FC 为 {lfc01}", "value": float(lfc01), "tol": TOL},
        ),
        claim(
            "C005", "csv_cell", "numeric", f"Taxon_02 的 log2FC 为 {lfc02}", "report.md#L6",
            {"file": "data/de.csv", "where": {"feature": "Taxon_02"}, "column": "log2fc",
             "expected": float(lfc02), "tol": TOL},
            direction="down",
        ),
        claim(
            "C006", "text_number", "numeric", f"报告写明 Taxon_02 的 log2FC 为 {lfc02}", "report.md#L6",
            {"file": "report.md", "quote": f"log2FC 为 {lfc02}", "value": float(lfc02), "tol": TOL},
        ),
        claim(
            "C007", "csv_cell", "numeric", f"Taxon_03 的 log2FC 为 {lfc03}", "report.md#L7",
            {"file": "data/de.csv", "where": {"feature": "Taxon_03"}, "column": "log2fc",
             "expected": float(lfc03), "tol": TOL},
        ),
        claim(
            "C008", "text_number", "numeric", f"报告写明 Taxon_03 的 log2FC 为 {lfc03}", "report.md#L7",
            {"file": "report.md", "quote": f"log2FC 为 {lfc03}", "value": float(lfc03), "tol": TOL},
        ),
        claim(
            "C009", "csv_column_mean", "numeric", f"Taxon_01 的平均丰度为 {mean01}", "report.md#L8",
            {"file": "data/abundance.csv", "column": "value", "where": {"feature": "Taxon_01"},
             "expected": float(mean01), "tol": TOL},
            depends_on=["C001"],
        ),
        claim(
            "C010", "text_number", "numeric", f"报告写明 Taxon_01 的平均丰度为 {mean01}", "report.md#L8",
            {"file": "report.md", "quote": f"平均丰度为 {mean01}", "value": float(mean01), "tol": TOL},
        ),
        claim(
            "C011", "csv_column_mean", "numeric", f"Taxon_02 的平均丰度为 {mean02}", "report.md#L9",
            {"file": "data/abundance.csv", "column": "value", "where": {"feature": "Taxon_02"},
             "expected": float(mean02), "tol": TOL},
            depends_on=["C001"],
        ),
        claim(
            "C012", "text_number", "numeric", f"报告写明 Taxon_02 的平均丰度为 {mean02}", "report.md#L9",
            {"file": "report.md", "quote": f"平均丰度为 {mean02}", "value": float(mean02), "tol": TOL},
        ),
        claim(
            "C013", "file_hash", "hash", "data/de.csv 的 sha256 与清单一致", "report.md#L3",
            {"file": "data/de.csv", "sha256": de_sha256},
        ),
        claim(
            "C014", "csv_shape", "count", "data/samples.csv 为 20 行 2 列", "report.md#L3",
            {"file": "data/samples.csv", "rows": 2 * N_PER_GROUP, "cols": 2},
        ),
    ]


def build_pack(seed, out_dir):
    """Write a complete pack into ``out_dir`` and return a small summary dict."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)

    abundance_rows = []
    de_rows = []
    means = {}
    lfcs = {}
    for feature in FEATURES:
        values, lfc = draw_feature(rng, feature)
        for sample, value in values:
            abundance_rows.append([feature, sample, f"{value:.4f}"])
        pvalue = synthetic_pvalue(rng, lfc)
        de_rows.append([feature, f"{lfc:.3f}", f"{pvalue:.4f}"])
        lfcs[feature] = f"{lfc:.3f}"
        means[feature] = f"{statistics.fmean(v for _, v in values):.3f}"

    write_csv(out / "data" / "samples.csv", ["sample", "group"],
              [[s, group_of(s)] for s in SAMPLES])
    write_csv(out / "data" / "abundance.csv", ["feature", "sample", "value"], abundance_rows)
    write_csv(out / "data" / "de.csv", ["feature", "log2fc", "pvalue"], de_rows)

    facts = {
        "lfc01": lfcs["Taxon_01"],
        "lfc02": lfcs["Taxon_02"],
        "lfc03": lfcs["Taxon_03"],
        "mean01": means["Taxon_01"],
        "mean02": means["Taxon_02"],
    }
    report = build_report(seed, facts)
    (out / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")

    claims = build_claims(facts, sha256_file(out / "data" / "de.csv"))
    (out / "claims.json").write_text(
        json.dumps({"schema": SCHEMA_CLAIMS, "claims": claims}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    files = ["report.md", "data/samples.csv", "data/abundance.csv", "data/de.csv"]
    manifest = {
        "schema": SCHEMA_MANIFEST,
        "files": {name: sha256_file(out / name) for name in files},
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {"seed": seed, "out": str(out), "claims": len(claims), "files": len(files) + 2}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate a synthetic crosscheck pack.")
    parser.add_argument("--seed", type=int, default=7, help="RNG seed (default 7)")
    parser.add_argument("--out", required=True, help="output directory")
    args = parser.parse_args(argv)
    summary = build_pack(args.seed, args.out)
    print(f"wrote pack seed={summary['seed']} -> {summary['out']} "
          f"({summary['claims']} claims, {summary['files']} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
