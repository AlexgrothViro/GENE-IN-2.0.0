"""Synthetic tests for the --builder-dir input mode (Builder 1.0.0 importer).

Uses small synthetic Builder output folders generated inside pytest tmp_path
only (no host paths, no real biological data, no sensitivity measurements).
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from genein.pipeline import cli as pipeline_cli

ROOT = Path(__file__).resolve().parents[1]
IMPORTER_PATH = ROOT / "scripts/pipeline/import_builder_output.py"
COLLECTOR_PATH = ROOT / "scripts/pipeline/collect_candidate_queries.py"
RESOLVE_CONFIG_PATH = ROOT / "scripts/pipeline/resolve_config.py"

sys.path.insert(0, str(ROOT / "scripts/pipeline"))
sys.path.insert(0, str(ROOT / "scripts/evidence"))
import resolve_config  # noqa: E402


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


importer = _load_module("genein_import_builder_output", IMPORTER_PATH)
collector = _load_module("genein_collect_candidate_queries", COLLECTOR_PATH)


def _sha256_bytes(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_fasta(path: Path, records: list[tuple[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f">{name}\n{seq}\n" for name, seq in records), encoding="utf-8")


def _write_fastq_gz(path: Path, records: list[tuple[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = "".join(f"@{name}\n{seq}\n+\n{'I' * len(seq)}\n" for name, seq in records)
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write(payload)


def _make_builder_dir(
    base: Path,
    *,
    estado: object = "concluido",
    version: object = "1.0.0",
    status: object = "ok",
    commit: str = "5b507f69770945ba0463733b5235c7f09b57210e",
    contigs: list[tuple[str, str]] | None = None,
    fragments: list[tuple[str, str]] | None = None,
    restricted: list[tuple[str, str]] | None = None,
    restricted_label: str | None = "ESPECIFICIDADE_NAO_VALIDADA",
    unmapped_r1: list[tuple[str, str]] | None = None,
    unmapped_r2: list[tuple[str, str]] | None = None,
    write_manifest: bool = True,
    write_resumo: bool = True,
    declare_hashes: bool = False,
    filter_stages: list[dict] | None = None,
    declared_pairs: int | None = None,
) -> Path:
    base.mkdir(parents=True, exist_ok=True)
    if contigs is not None:
        _write_fasta(base / "contigs.fasta", contigs)
    if fragments is not None:
        _write_fasta(base / "fragmentos/fragmentos.fasta", fragments)
    if restricted is not None:
        _write_fasta(base / "fragmentos/fragmentos_restritos.fasta", restricted)
    if unmapped_r1 is not None:
        _write_fastq_gz(base / "nao_montadas_R1.fq.gz", unmapped_r1)
    if unmapped_r2 is not None:
        _write_fastq_gz(base / "nao_montadas_R2.fq.gz", unmapped_r2)

    hashes: dict[str, str] = {}
    if declare_hashes:
        for rel in (
            "contigs.fasta",
            "fragmentos/fragmentos.fasta",
            "nao_montadas_R1.fq.gz",
            "nao_montadas_R2.fq.gz",
            "fragmentos/fragmentos_restritos.fasta",
        ):
            target = base / rel
            if target.is_file():
                hashes[rel] = _sha256_bytes(target)

    if write_manifest:
        manifest: dict = {
            "genein_builder": version,
            "estado": estado,
            "status": status,
            "commit": commit,
            "fragmentos_restritos": {
                "arquivos": ["fragmentos/fragmentos_restritos.fasta"],
                "restricao": restricted_label,
                "comprimento_menor_que_pb": 50,
                "registros": len(restricted) if restricted is not None else 0,
            },
        }
        if declare_hashes:
            manifest["hashes"] = hashes
        (base / "manifesto_execucao.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    if write_resumo:
        resumo = {"versao": version, "status": status}
        if filter_stages is not None:
            resumo.setdefault("leituras", {})["filtro"] = filter_stages
        if declared_pairs is not None:
            resumo.setdefault("leituras", {})["pares_nao_montados"] = declared_pairs
        (base / "resumo.json").write_text(json.dumps(resumo, indent=2) + "\n", encoding="utf-8")

    return base


def _make_blast_db(tmp_path: Path, ref_seq: str) -> Path:
    db_dir = tmp_path / "blastdb"
    db_dir.mkdir(parents=True, exist_ok=True)
    ref_fa = db_dir / "ref.fa"
    _write_fasta(ref_fa, [("SYNTH_REF_1", ref_seq)])
    prefix = db_dir / "synth_panel"
    subprocess.run(
        ["makeblastdb", "-in", str(ref_fa), "-dbtype", "nucl", "-parse_seqids", "-out", str(prefix)],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    produced = sorted(
        path for path in prefix.parent.glob(f"{prefix.name}.*")
        if path.is_file() and not path.name.endswith(".db-manifest.json")
    )
    manifest = {
        "schema_version": "1.0",
        "logical_prefix": str(prefix),
        "generation_id": "synth-builder-test",
        "source_fasta": {"path": str(ref_fa), "size": ref_fa.stat().st_size, "sha256": _sha256_bytes(ref_fa)},
        "produced_files": {
            path.name: {"size": path.stat().st_size, "sha256": _sha256_bytes(path)}
            for path in produced
        },
    }
    Path(f"{prefix}.db-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return prefix


def _cli_args(**overrides):
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    pipeline_cli.register_commands(commands)
    argv = ["run"]
    for key, value in overrides.items():
        flag = "--" + key.replace("_", "-")
        if value is True:
            argv.append(flag)
        elif value is not None:
            argv += [flag, str(value)]
    return parser.parse_args(argv)


def _has_real_tools() -> bool:
    required = ("blastn", "makeblastdb", "blastdbcmd", "velveth", "velvetg", "bowtie2", "samtools")
    return os.name == "posix" and all(shutil.which(cmd) for cmd in required)


# ---------------------------------------------------------------------------
# Requirement 1: Missing manifest, state != concluido, rejected version -> exit 2
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("case_kwargs", "expected_fragments"),
    [
        ({"write_manifest": False}, ("manifesto_execucao.json",)),
        ({"estado": "em_execucao"}, ("em_execucao", "concluido")),
        ({"version": "2.0.0"}, ("2.0.0", "1.0.0")),
        ({"status": "ok", "contigs": None, "fragments": [("f1", "A" * 75)], "unmapped_r1": [], "unmapped_r2": []}, ("contigs.fasta",)),
    ],
)
def test_invalid_builder_dir_refused_with_exit_2_before_writing_outputs(tmp_path, case_kwargs, expected_fragments):
    defaults = dict(
        contigs=[("c1", "ACGT" * 60)],
        fragments=[("c1", "ACGT" * 60), ("s1", "TGCA" * 18)],
        unmapped_r1=[("u1/1", "A" * 150)],
        unmapped_r2=[("u1/2", "T" * 150)],
    )
    defaults.update(case_kwargs)
    bdir = _make_builder_dir(tmp_path / "builder_bad", **defaults)

    out_dir = tmp_path / "staged_should_not_exist"
    result = subprocess.run(
        [
            sys.executable, str(IMPORTER_PATH), "stage",
            "--builder-dir", str(bdir),
            "--sample", "S_BAD",
            "--contigs-out", str(out_dir / "contigs.fa"),
            "--short-out", str(out_dir / "shorts.fa"),
            "--receipt-out", str(out_dir / "receipt.json"),
        ],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 2
    assert not out_dir.exists()
    for token in expected_fragments:
        assert token in result.stderr

    if os.name == "posix":
        blast_prefix = tmp_path / "dummy_db"
        Path(f"{blast_prefix}.db-manifest.json").write_text("{}", encoding="utf-8")
        cli_out = tmp_path / "cli_out_must_not_exist"
        args = _cli_args(builder_dir=bdir, sample="S_BAD", blast_db=blast_prefix, output_root=cli_out)
        assert pipeline_cli.run(args) == 2
        assert not cli_out.exists()


def test_integrity_records_nao_conferido_without_hashes_and_fails_on_mismatch(tmp_path):
    contig_seq = "ACGT" * 60
    short_seq = "TGCA" * 18
    bdir_no_hash = _make_builder_dir(
        tmp_path / "builder_no_hash",
        contigs=[("c1", contig_seq)],
        fragments=[("c1", contig_seq), ("s1", short_seq)],
        restricted=[("r1", "G" * 35)],
        unmapped_r1=[("u1/1", "A" * 150)],
        unmapped_r2=[("u1/2", "T" * 150)],
        declare_hashes=False,
    )
    receipt = importer.stage_builder_output(
        builder_dir=bdir_no_hash,
        sample_name="S_NOHASH",
        contigs_out=tmp_path / "stage1/contigs.fa",
        short_out=tmp_path / "stage1/short.fa",
        receipt_out=tmp_path / "stage1/receipt.json",
    )
    assert receipt["hashes_conferidos"] == []
    assert "contigs.fasta" in receipt["hashes_nao_conferidos"]
    assert receipt["produtos"]["contigs.fasta"]["integridade"] == "nao_conferido"
    assert receipt["produtos"]["contigs.fasta"]["sha256_esperado"] is None

    bdir_with_hash = _make_builder_dir(
        tmp_path / "builder_with_hash",
        contigs=[("c1", contig_seq)],
        fragments=[("c1", contig_seq), ("s1", short_seq)],
        unmapped_r1=[("u1/1", "A" * 150)],
        unmapped_r2=[("u1/2", "T" * 150)],
        declare_hashes=True,
    )
    receipt_ok = importer.stage_builder_output(
        builder_dir=bdir_with_hash,
        sample_name="S_HASH",
        contigs_out=tmp_path / "stage2/contigs.fa",
        short_out=tmp_path / "stage2/short.fa",
        receipt_out=tmp_path / "stage2/receipt.json",
    )
    assert "contigs.fasta" in receipt_ok["hashes_conferidos"]
    assert receipt_ok["produtos"]["contigs.fasta"]["integridade"] == "conferido"

    (bdir_with_hash / "contigs.fasta").write_text(f">c1\n{'TTTT' * 60}\n", encoding="utf-8")
    with pytest.raises(importer.BuilderImportError, match="integridade SHA-256"):
        importer.inspect_builder_dir(bdir_with_hash, sample_name="S_HASH")


# ---------------------------------------------------------------------------
# Requirement 2 & 3: No duplication + restricted fragments excluded & counted
# ---------------------------------------------------------------------------

def test_contigs_and_shorts_not_duplicated_and_restricted_only_counted(tmp_path):
    contig_seq = ("ACGT" * 55) + ("G" * 20)  # 240 bp
    short_seq = "TGCATGCA" * 9 + "AAA"        # 75 bp
    restr_seq = "CGTACGTA" * 4 + "TT"         # 34 bp (< 50 bp)

    bdir = _make_builder_dir(
        tmp_path / "builder_ok",
        contigs=[("contig_alpha", contig_seq)],
        fragments=[("contig_alpha", contig_seq), ("frag_short_75", short_seq)],
        restricted=[("restr_34", restr_seq)],
        restricted_label="ESPECIFICIDADE_NAO_VALIDADA",
        unmapped_r1=[("um1/1", "A" * 150)],
        unmapped_r2=[("um1/2", "C" * 150)],
    )

    stage_dir = tmp_path / "staged"
    contigs_out = stage_dir / "contigs.fa"
    short_out = stage_dir / "short.fa"
    receipt_out = stage_dir / "builder_import.json"
    receipt = importer.stage_builder_output(
        builder_dir=bdir,
        sample_name="S_DEDUP",
        contigs_out=contigs_out,
        short_out=short_out,
        receipt_out=receipt_out,
    )

    sequences, manifest = collector.collect(
        contigs_out,
        short_fasta=short_out,
        fastqs=[bdir / "nao_montadas_R1.fq.gz", bdir / "nao_montadas_R2.fq.gz"],
    )

    # No query has both contig and assembled_short in source_counts.
    for qid, meta in manifest["queries"].items():
        sources = set(meta["source_counts"])
        assert not ({"contig", "assembled_short"} <= sources), f"{qid} duplicated across sources"

    assert manifest["queries"]["contig_alpha"]["source_counts"] == {"contig": 1}
    short_entries = [meta for meta in manifest["queries"].values() if "assembled_short" in meta["source_counts"]]
    assert len(short_entries) == 1
    assert short_entries[0]["length_bp"] == 75

    # Restricted fragments do not enter contigs, shorts, or query sequences.
    assert restr_seq not in contigs_out.read_text(encoding="utf-8")
    assert restr_seq not in short_out.read_text(encoding="utf-8")
    assert restr_seq not in set(sequences.values())
    assert receipt["fragmentos_restritos"]["rotulo"] == "ESPECIFICIDADE_NAO_VALIDADA"
    assert receipt["fragmentos_restritos"]["registros_fasta"] == 1
    assert receipt["fragmentos_restritos"]["registros_manifesto"] == 1
    assert receipt["fragmentos_restritos"]["ingeridos"] == 0
    assert receipt["materiais"]["fragmentos_ge_200_omitidos_para_evitar_duplicacao"] == 1

    # Negative guard: if short slice coincides with a contig sequence, fail loudly.
    bdir_dup = _make_builder_dir(
        tmp_path / "builder_dup",
        contigs=[("wrong_short_contig", short_seq)],
        fragments=[("frag_short_75", short_seq)],
        unmapped_r1=[("um1/1", "A" * 150)],
        unmapped_r2=[("um1/2", "C" * 150)],
    )
    with pytest.raises(importer.BuilderImportError, match="Duplicação detectada"):
        importer.inspect_builder_dir(bdir_dup, sample_name="S_DUP")


# ---------------------------------------------------------------------------
# Requirement 4: Unmapped reads discarded by length counted in manifest & receipt
# ---------------------------------------------------------------------------

def test_collector_and_receipt_count_length_discarded_reads_per_file(tmp_path):
    contigs_fa = tmp_path / "contigs.fa"
    _write_fasta(contigs_fa, [("c1", "A" * 240)])
    fq_a = tmp_path / "reads_A.fq.gz"
    fq_b = tmp_path / "reads_B.fq.gz"
    _write_fastq_gz(fq_a, [("short15", "A" * 15), ("in60", "C" * 60), ("long150", "G" * 150)])
    _write_fastq_gz(fq_b, [("long150b", "T" * 150)])

    sequences, manifest = collector.collect(contigs_fa, fastqs=[fq_a, fq_b])
    assert len(sequences) == 2  # c1 + in60

    length_block = manifest["discarded_reads_by_length"]
    assert length_block["min_length_bp"] == 20
    assert length_block["max_length_bp"] == 100
    assert length_block["total_reads"] == 4
    assert length_block["accepted_reads"] == 1
    assert length_block["discarded_reads"] == 3
    assert length_block["below_min_length"] == 1
    assert length_block["above_max_length"] == 2
    by_path = {entry["path"]: entry for entry in length_block["per_file"]}
    assert by_path[str(fq_a.resolve())]["discarded_reads"] == 2
    assert by_path[str(fq_a.resolve())]["accepted_reads"] == 1
    assert by_path[str(fq_b.resolve())]["discarded_reads"] == 1
    assert by_path[str(fq_b.resolve())]["accepted_reads"] == 0

    # Unassembled 150 bp reads enter whole in Builder mode; identical mates share one query.
    bdir = _make_builder_dir(
        tmp_path / "builder_150",
        contigs=[("c1", "A" * 240)],
        fragments=[("c1", "A" * 240), ("s1", "T" * 75)],
        unmapped_r1=[("u1/1", "A" * 150), ("u2/1", "C" * 150)],
        unmapped_r2=[("u1/2", "G" * 150), ("u2/2", "T" * 150)],
    )
    receipt_path = tmp_path / "builder_import.json"
    importer.stage_builder_output(
        builder_dir=bdir,
        sample_name="S_150",
        contigs_out=tmp_path / "s_contigs.fa",
        short_out=tmp_path / "s_short.fa",
        receipt_out=receipt_path,
    )
    _, um_manifest = collector.collect(
        tmp_path / "s_contigs.fa",
        short_fasta=tmp_path / "s_short.fa",
        unassembled_fastqs=[bdir / "nao_montadas_R1.fq.gz", bdir / "nao_montadas_R2.fq.gz"],
    )
    um_manifest_path = tmp_path / "collector.json"
    um_manifest_path.write_text(json.dumps(um_manifest), encoding="utf-8")
    updated = importer.update_receipt_with_collector(receipt_path, um_manifest_path)
    assert updated["nao_montadas"]["pares_nao_montados"] == 2
    assert updated["nao_montadas"]["leituras_entradas_como_consulta"] == 4
    assert updated["nao_montadas"]["leituras_descartadas_por_comprimento"] == 0
    assert updated["nao_montadas"]["limites_coletor_bp"] == {"min": 20, "max": None}
    assert updated["nao_montadas"]["consultas_unicas_origem_short_read"] == 4
    assert "inteiras" in updated["nao_montadas"]["nota"]
    long_reads = [m for m in um_manifest["queries"].values() if "unassembled_read" in m["source_counts"]]
    assert {m["length_bp"] for m in long_reads} == {150}
    assert updated["search_scope"] == "contigs_only"

    _write_fastq_gz(bdir / "nao_montadas_R2.fq.gz", [("u1/2", "C" * 150), ("u2/2", "T" * 150)])
    _, changed = collector.collect(
        tmp_path / "s_contigs.fa",
        unassembled_fastqs=[bdir / "nao_montadas_R1.fq.gz", bdir / "nao_montadas_R2.fq.gz"],
    )
    um_manifest_path.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(importer.BuilderImportError, match="mudou entre importação e coleta"):
        importer.update_receipt_with_collector(receipt_path, um_manifest_path)

    candidate = tmp_path / "candidate.fa"
    candidate_manifest = tmp_path / "candidate.json"
    supplement = tmp_path / "supplement.fa"
    cmd = [
        sys.executable, str(COLLECTOR_PATH), "--contigs", str(tmp_path / "s_contigs.fa"),
        "--short-fasta", str(tmp_path / "s_short.fa"), "--builder-receipt", str(receipt_path),
        "--unassembled-fastq", str(bdir / "nao_montadas_R1.fq.gz"),
        "--unassembled-fastq", str(bdir / "nao_montadas_R2.fq.gz"),
        "--out", str(candidate), "--manifest", str(candidate_manifest), "--supplement-out", str(supplement),
    ]
    before = receipt_path.read_bytes()
    result = subprocess.run(cmd, capture_output=True, text=True)
    assert result.returncode == 67
    assert "BUILDER_COLLECTION_INVALID" in result.stderr
    assert not any(path.exists() for path in (candidate, candidate_manifest, supplement))
    assert receipt_path.read_bytes() == before

    # Restage the changed but valid pair, then verify that altering a staged FASTA also blocks publication.
    importer.stage_builder_output(
        builder_dir=bdir, sample_name="S_150", contigs_out=tmp_path / "s_contigs.fa",
        short_out=tmp_path / "s_short.fa", receipt_out=receipt_path,
    )
    _write_fasta(tmp_path / "s_short.fa", [("changed", "G" * 75)])
    result = subprocess.run(cmd, capture_output=True, text=True)
    assert result.returncode == 67
    assert "FASTA preparado pelo importador mudou" in result.stderr
    assert not any(path.exists() for path in (candidate, candidate_manifest, supplement))


# ---------------------------------------------------------------------------
# Requirement 5: assembly-consensus rejected; builder not in assembler lists
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "changes, message",
    [
        ({"unmapped_r1": None, "unmapped_r2": None}, "Produto obrigatório"),
        ({"unmapped_r1": [("a/1", "A")], "unmapped_r2": [("b/2", "A")]}, "IDs de reads"),
        ({"unmapped_r1": [("SRR000001.1 1", "A")], "unmapped_r2": [("SRR000001.2 2", "A")]}, "IDs de reads"),
        ({"unmapped_r1": [("read_1", "A")], "unmapped_r2": [("read_2", "A")]}, "IDs de reads"),
        ({"unmapped_r1": [("read.1", "A")], "unmapped_r2": [("read_2", "A")]}, "IDs de reads"),
        ({"unmapped_r1": [("", "A")], "unmapped_r2": [("", "A")]}, "Identificador FASTQ"),
        ({"contigs": [("", "A" * 201)]}, "header FASTA"),
        ({"unmapped_r1": [("a/1", "A")]}, "numero de reads diferente"),
        ({"declared_pairs": 1}, "Contagem de pares"),
        ({"contigs": [("c1", "A" * 200)], "fragments": [("c1", "A" * 200)]}, "Status do Builder"),
        ({"status": "so_fragmentos"}, "Status do Builder"),
    ],
)
def test_inconsistent_builder_products_are_rejected(tmp_path, changes, message):
    options = dict(status="sem_registros", contigs=[], fragments=[], restricted=[],
                   unmapped_r1=[], unmapped_r2=[])
    directory = _make_builder_dir(tmp_path / "builder", **{**options, **changes})
    with pytest.raises(importer.BuilderImportError, match=message):
        importer.inspect_builder_dir(directory)


@pytest.mark.parametrize(
    "filter_stages, applied",
    [(None, None), ([], False), ([{"motivo": "contaminantes"}], False), ([{"motivo": "hospedeiro"}], True)],
)
def test_builder_restricted_only_and_host_filter_provenance(tmp_path, filter_stages, applied):
    directory = _make_builder_dir(
        tmp_path / "builder", status="so_fragmentos", contigs=[], fragments=[],
        restricted=[("restricted_1", "A" * 30)], unmapped_r1=[], unmapped_r2=[],
        filter_stages=filter_stages, declared_pairs=0,
    )
    inspected = importer.inspect_builder_dir(directory)
    assert inspected.short_fragments == []
    assert inspected.receipt_payload["fragmentos_restritos"]["registros_fasta"] == 1
    assert inspected.receipt_payload["host_filter"]["builder_host_filter_applied"] is applied


def test_builder_metadata_check_does_not_read_sequence_data(tmp_path, monkeypatch):
    directory = _make_builder_dir(
        tmp_path / "builder", status="sem_registros", unmapped_r1=[], unmapped_r2=[],
    )
    def unexpected(*args, **kwargs):
        pytest.fail("The metadata check opened a FASTQ.")
    monkeypatch.setattr(importer, "validate_fastq", unexpected)
    assert importer.read_builder_metadata(directory)[0] == directory


def test_builder_dir_rejects_assembly_consensus_and_is_absent_from_assembler_lists(tmp_path):
    assert "builder" not in resolve_config.ASSEMBLER_CHOICES
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    pipeline_cli.register_commands(sub)
    with pytest.raises(SystemExit):
        parser.parse_args(["run", "--assembler", "builder"])

    bdir = _make_builder_dir(
        tmp_path / "builder_cons",
        contigs=[("c1", "A" * 240)],
        fragments=[("c1", "A" * 240)],
        unmapped_r1=[],
        unmapped_r2=[],
    )

    with pytest.raises(resolve_config.ConfigError, match="assembly-consensus"):
        resolve_config.resolve_pipeline_config(
            repo_root=str(ROOT),
            incoming={},
            sourced={},
            cli={"BUILDER_DIR": str(bdir), "ANALYSIS_PROFILE": "assembly-consensus"},
            sample_name="s_cons",
            analysis_profiles_config=str(ROOT / "config/analysis_profiles.json"),
        )

    if os.name == "posix":
        blast_prefix = tmp_path / "db"
        Path(f"{blast_prefix}.db-manifest.json").write_text("{}", encoding="utf-8")
        out_root = tmp_path / "out_cons"
        args = _cli_args(
            builder_dir=bdir,
            sample="s_cons",
            blast_db=blast_prefix,
            output_root=out_root,
            analysis_profile="assembly-consensus",
        )
        with pytest.raises(ValueError, match="assembly-consensus"):
            pipeline_cli.prepare(args, ROOT)
        assert pipeline_cli.run(args) == 2
        assert not out_root.exists()


# ---------------------------------------------------------------------------
# Requirement 6 & E2E: ok & sem_registros via real genein run --builder-dir
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not _has_real_tools(), reason="Requires POSIX and local bioinformatics tools")
def test_end_to_end_builder_ok_and_sem_registros(tmp_path):
    contig_seq = ("ACGTACGTAC" * 25)[:240]
    short_seq = ("TTGGAACCGG" * 8)[:75]
    restr_seq = "CCCCCCCCCCGGGGGGGGGGTTTTTTTTTT"  # 30 bp
    ref_seq = ("NNNNN" + contig_seq + "NNNNN" + short_seq + "NNNNN")
    db_prefix = _make_blast_db(tmp_path, ref_seq)

    # Case A: status == "ok" with contigs >=200, short 75bp, restricted 30bp, unmapped 150bp
    bdir_ok = _make_builder_dir(
        tmp_path / "b_ok",
        status="ok",
        contigs=[("builder_contig_1", contig_seq)],
        fragments=[("builder_contig_1", contig_seq), ("builder_frag_75", short_seq)],
        restricted=[("builder_restr_30", restr_seq)],
        restricted_label="ESPECIFICIDADE_NAO_VALIDADA",
        unmapped_r1=[("u1/1", "A" * 150)],
        unmapped_r2=[("u1/2", "T" * 150)],
        filter_stages=[],
    )
    out_ok = tmp_path / "run_ok"
    code_ok = pipeline_cli.run(
        _cli_args(builder_dir=bdir_ok, sample="S_OK", blast_db=db_prefix, output_root=out_ok, threads=1)
    )
    assert code_ok == 0

    meta_text = (out_ok / "data/assemblies/S_OK_assembly/assembly_metadata.env").read_text(encoding="utf-8")
    for expected in (
        'ASSEMBLER_REQUESTED="builder"',
        'ASSEMBLER_USED="builder:1.0.0"',
        'ASSEMBLY_STRATEGY="imported"',
        "ASSEMBLY_FALLBACK=0",
        'INPUT_MODE="BUILDER"',
        'HOST_FILTER_STATUS="not_applicable"',
        'HOST_FILTER_REASON="Builder executado sem filtro de hospedeiro"',
    ):
        assert expected in meta_text

    import_receipt = json.loads((out_ok / "results/reports/S_OK_builder_import.json").read_text(encoding="utf-8"))
    assert import_receipt["builder_status"] == "ok"
    assert import_receipt["fragmentos_restritos"]["rotulo"] == "ESPECIFICIDADE_NAO_VALIDADA"
    assert import_receipt["fragmentos_restritos"]["registros_fasta"] == 1
    assert import_receipt["fragmentos_restritos"]["ingeridos"] == 0
    assert import_receipt["nao_montadas"]["pares_nao_montados"] == 1
    assert import_receipt["nao_montadas"]["leituras_entradas_como_consulta"] == 2
    assert import_receipt["nao_montadas"]["leituras_descartadas_por_comprimento"] == 0
    assert "contigs.fasta" in import_receipt["hashes_nao_conferidos"]

    cq_manifest = json.loads((out_ok / "results/short_fragments/S_OK_candidate_queries.json").read_text(encoding="utf-8"))
    for meta in cq_manifest["queries"].values():
        assert not ({"contig", "assembled_short"} <= set(meta["source_counts"]))
    assert cq_manifest["unassembled_reads"]["min_length_bp"] == 20
    assert cq_manifest["unassembled_reads"]["max_length_bp"] is None
    assert cq_manifest["unassembled_reads"]["accepted_reads"] == 2
    assert cq_manifest["discarded_reads_by_length"]["total_reads"] == 0
    cq_fa = (out_ok / "results/short_fragments/S_OK_candidate_queries.fa").read_text(encoding="utf-8")
    assert restr_seq not in cq_fa

    summary_ok = (out_ok / "results/reports/S_OK_summary.md").read_text(encoding="utf-8")
    assert "Filtro de hospedeiro no Builder:** desligado" in summary_ok
    assert "Escopo da busca:** somente contigs" in summary_ok
    assert "Filtro de hospedeiro desligado" not in summary_ok
    assert "ESPECIFICIDADE_NAO_VALIDADA" in summary_ok
    assert "Leituras não montadas preparadas como candidatas (inteiras, a partir de 20 pb):** 2" in summary_ok
    assert "Nenhuma leitura não montada foi preparada como candidata" not in summary_ok

    # Case B: status == "sem_registros" finishes with technical state, never claiming viral absence
    bdir_empty = _make_builder_dir(
        tmp_path / "b_empty",
        status="sem_registros",
        contigs=[],
        fragments=[],
        restricted=[],
        restricted_label="ESPECIFICIDADE_NAO_VALIDADA",
        unmapped_r1=[],
        unmapped_r2=[],
    )
    out_empty = tmp_path / "run_sem_registros"
    code_empty = pipeline_cli.run(
        _cli_args(builder_dir=bdir_empty, sample="S_EMPTY", blast_db=db_prefix, output_root=out_empty, threads=1)
    )
    assert code_empty == 0

    exec_receipt = json.loads((out_empty / "results/reports/S_EMPTY_execution.json").read_text(encoding="utf-8"))
    assert exec_receipt["status"] == "completed"
    assert exec_receipt["exit_code"] == 0
    assert exec_receipt["technical_state"] == "COMPLETED"
    assert exec_receipt["scientific_call"] == "builder_sem_registros"
    assert "não afirma ausência biológica de vírus" in exec_receipt["detail"].lower()

    empty_import = json.loads((out_empty / "results/reports/S_EMPTY_builder_import.json").read_text(encoding="utf-8"))
    assert empty_import["builder_status"] == "sem_registros"
    assert empty_import["status_tecnico"]["apenas_estado_tecnico"] is True
    assert empty_import["status_tecnico"]["implica_ausencia_biologica"] is False

    summary_empty = (out_empty / "results/reports/S_EMPTY_summary.md").read_text(encoding="utf-8")
    assert "sem_registros" in summary_empty
    assert "nunca implica ausência biológica de vírus" in summary_empty

    # Case C: status == "so_fragmentos" with absent contigs.fasta and empty unmapped fastqs
    bdir_frag = _make_builder_dir(
        tmp_path / "b_so_frag",
        status="so_fragmentos",
        contigs=None,
        fragments=[("only_frag_75", short_seq)],
        restricted=[],
        unmapped_r1=[],
        unmapped_r2=[],
    )
    out_frag = tmp_path / "run_so_fragmentos"
    code_frag = pipeline_cli.run(
        _cli_args(builder_dir=bdir_frag, sample="S_FRAG", blast_db=db_prefix, output_root=out_frag, threads=1)
    )
    assert code_frag == 0
    frag_import = json.loads((out_frag / "results/reports/S_FRAG_builder_import.json").read_text(encoding="utf-8"))
    assert frag_import["builder_status"] == "so_fragmentos"
    assert frag_import["produtos"]["contigs.fasta"]["estado"] == "ausente_coerente_com_status"
    assert frag_import["materiais"]["fragmentos_curtos_50_199_registros"] == 1
    frag_cq = json.loads((out_frag / "results/short_fragments/S_FRAG_candidate_queries.json").read_text(encoding="utf-8"))
    assert len(frag_cq["queries"]) == 1
    assert next(iter(frag_cq["queries"].values()))["source_counts"] == {"assembled_short": 1}


def test_builder_metadata_requires_restricted_file_if_declared(tmp_path):
    directory = _make_builder_dir(
        tmp_path / "builder", status="sem_registros", unmapped_r1=[], unmapped_r2=[],
    )
    manifest_path = directory / "manifesto_execucao.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["hashes"] = {"fragmentos_restritos.fasta": "a" * 64}
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(importer.BuilderImportError, match="SHA-256 declarado"):
        importer.read_builder_metadata(directory)
    del manifest["hashes"]
    manifest["fragmentos_restritos"]["registros"] = 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(importer.BuilderImportError, match="Produto obrigatório"):
        importer.read_builder_metadata(directory)


def test_builder_config_discards_inapplicable_host_and_search_settings(tmp_path):
    args = dict(
        repo_root=str(ROOT), incoming={}, sample_name="builder_test",
        sourced={
            "HOST_FILTER_ENABLED": "true", "HOST_NAME": "Saved host", "HOST_ACCESSION": "ID",
            "HOST_INDEX_PREFIX": "/saved/index", "SEARCH_PROFILES": "A,C",
            "SHORT_FRAGMENT_MODE": "true", "SHORT_FRAGMENT_BLAST": "true",
        },
    )
    cli = {"BUILDER_DIR": str(tmp_path)}
    resolved = resolve_config.resolve_pipeline_config(**args, cli=cli)
    assert resolved["host_filter_enabled"] == "false"
    assert not any(resolved[key] for key in ("host_name", "host_index_prefix", "host_accession"))
    assert resolved["search_profile"]["selected"] == "A"
    assert resolved["short_fragment"]["mode"] is resolved["short_fragment"]["blast"] is False
    with pytest.raises(resolve_config.ConfigError, match="perfil de busca C"):
        resolve_config.resolve_pipeline_config(**args, cli={**cli, "SEARCH_PROFILES": "A,C"})


@pytest.mark.skipif(os.name != "posix", reason="The sample pipeline uses Bash")
def test_builder_content_failure_precedes_tool_checks_and_is_typed(tmp_path):
    directory = _make_builder_dir(
        tmp_path / "builder", status="sem_registros",
        unmapped_r1=[("sample.1", "ACGT")], unmapped_r2=[("sample.2", "ACGT")],
    )
    prefix = tmp_path / "unused_db"
    Path(f"{prefix}.db-manifest.json").write_text("{}", encoding="utf-8")
    output = tmp_path / "failed_import"
    code = pipeline_cli.run(_cli_args(
        builder_dir=directory, sample="BAD_PAIR", blast_db=prefix, output_root=output, evidence_v2=True,
    ))
    assert code == 2
    receipt = json.loads((output / "execution.json").read_text(encoding="utf-8"))
    assert receipt["failure_type"] == "INPUT_INVALID"
    assert receipt["failed_stage"] == "input_validation"
    assert receipt["exit_code"] == 2
    assert not (output / "results/reports/BAD_PAIR_builder_import.json").exists()
    log = (output / "logs/BAD_PAIR_pipeline.log").read_text(encoding="utf-8")
    assert "BUILDER_INPUT_INVALID" in log
    assert "Verificando ambiente" not in log


@pytest.mark.parametrize("restricted_only", [False, True])
@pytest.mark.skipif(not _has_real_tools(), reason="Requires POSIX and local bioinformatics tools")
def test_end_to_end_empty_builder_candidate_sets_with_evidence(tmp_path, restricted_only):
    prefix = _make_blast_db(tmp_path, "ACGT" * 65)
    directory = _make_builder_dir(
        tmp_path / "builder", status="so_fragmentos" if restricted_only else "sem_registros",
        contigs=[], fragments=[], restricted=[("restricted", "A" * 30)] if restricted_only else [],
        unmapped_r1=[], unmapped_r2=[],
    )
    output = tmp_path / "evidence"
    assert pipeline_cli.run(_cli_args(
        builder_dir=directory, sample="EMPTY", blast_db=prefix, output_root=output, evidence_v2=True, threads=1,
    )) == 0
    receipt = json.loads((output / "results/reports/EMPTY_builder_import.json").read_text(encoding="utf-8"))
    assert receipt["search_scope"] == "evidence_v2"
    candidates = json.loads((output / "results/short_fragments/EMPTY_candidate_queries.json").read_text(encoding="utf-8"))
    assert candidates["queries"] == {}
    assert receipt["fragmentos_restritos"]["registros_fasta"] == int(restricted_only)


@pytest.mark.parametrize(("left", "right"), [
    ("x/1", "x/1"), ("x/2", "x/2"), ("x/2", "x/1"), ("x/1", "x/2"),
    ("SRR000001.1 1", "SRR000001.1 2"),
])
def test_builder_accepts_headers_normalized_like_the_producer(tmp_path, left, right):
    directory = _make_builder_dir(
        tmp_path / "builder", status="sem_registros", contigs=[], fragments=[],
        unmapped_r1=[(left, "ACGT")], unmapped_r2=[(right, "ACGT")],
    )
    result = importer.inspect_builder_dir(directory)
    assert result.receipt_payload["nao_montadas"]["pares_nao_montados"] == 1


def test_builder_receipt_counts_the_hashed_stream_not_later_file_size(tmp_path, monkeypatch):
    directory = _make_builder_dir(
        tmp_path / "builder", status="sem_registros", contigs=[], fragments=[],
        unmapped_r1=[], unmapped_r2=[],
    )
    r1_path = directory / "nao_montadas_R1.fq.gz"
    original = r1_path.read_bytes()
    validate_pair = importer.validate_fastq

    def validate_then_append(*args, **kwargs):
        count = validate_pair(*args, **kwargs)
        with r1_path.open("ab") as handle:
            handle.write(gzip.compress(b""))
        return count

    monkeypatch.setattr(importer, "validate_fastq", validate_then_append)
    item = importer.inspect_builder_dir(directory).receipt_payload["produtos"][r1_path.name]
    assert len(r1_path.read_bytes()) > len(original)
    assert item["tamanho_bytes"] == len(original)
    assert item["sha256_calculado"] == hashlib.sha256(original).hexdigest()


def test_builder_old_receipt_and_missing_collector_inputs_fail_cleanly(tmp_path):
    receipt_path = tmp_path / "old_receipt.json"
    receipt_path.write_text(json.dumps({"nao_montadas": {"leituras_totais": 0}}), encoding="utf-8")
    manifest_path = tmp_path / "collector.json"
    manifest = {"unassembled_reads": {"total_reads": 0, "accepted_reads": 0, "below_min_length": 0}}
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(importer.BuilderImportError, match="sem entradas válidas"):
        importer.update_receipt_with_collector(receipt_path, manifest_path)
    manifest["inputs"] = []
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(importer.BuilderImportError, match="sem inventário de FASTAs preparados"):
        importer.update_receipt_with_collector(receipt_path, manifest_path)
    assert "staged_inputs" not in json.loads(receipt_path.read_text(encoding="utf-8"))


@pytest.mark.parametrize(("flag", "value"), [("spades_params", "extra"), ("advanced_kmers", "21,33")])
@pytest.mark.skipif(os.name != "posix", reason="The sample pipeline uses Bash")
def test_builder_rejects_assembly_arguments_before_reservation(tmp_path, flag, value):
    output = tmp_path / "unused"
    args = _cli_args(
        builder_dir=tmp_path / "unused_builder", sample="fixture", blast_db=tmp_path / "unused_db",
        output_root=output, **{flag: value},
    )
    with pytest.raises(ValueError, match="--" + flag.replace("_", "-")):
        pipeline_cli.prepare(args, ROOT)
    assert not output.exists()


def test_builder_collection_uses_its_own_failure_stage():
    assert pipeline_cli.classify_launcher_failure(
        67, "[FATAL] [BUILDER_COLLECTION_INVALID] FASTQ mudou."
    ) == ("INPUT_INVALID", "candidate_collection", "FASTQ mudou.")
    assert pipeline_cli.classify_launcher_failure(1, "[FATAL] [CANDIDATE_COLLECTION]")[0:2] == (
        "TOOL_FAILURE", "candidate_collection"
    )


def test_builder_1_0_1_accepted_and_restricted_excluded(tmp_path):
    directory = _make_builder_dir(
        tmp_path / "builder101",
        version="1.0.1",
        status="ok",
        contigs=[("contig_1", "ACGT" * 60)],
        fragments=[("contig_1", "ACGT" * 60), ("frag_55", "TGCA" * 15)],
        restricted=[("rest_30", "A" * 30)],
        unmapped_r1=[],
        unmapped_r2=[],
    )
    inspected = importer.inspect_builder_dir(directory)
    assert inspected.version == "1.0.1"
    assert inspected.receipt_payload["fragmentos_restritos"]["registros_fasta"] == 1
    assert len(inspected.contigs) == 1
    assert len(inspected.short_fragments) == 1


def test_unassembled_reads_above_the_limit_are_not_collected(tmp_path):
    bdir = _make_builder_dir(
        tmp_path / "builder_many",
        contigs=[("c1", "A" * 240)],
        fragments=[("c1", "A" * 240)],
        unmapped_r1=[("u1/1", "AC" * 75), ("u2/1", "CA" * 75)],
        unmapped_r2=[("u1/2", "GT" * 75), ("u2/2", "TG" * 75)],
    )
    receipt_path = tmp_path / "builder_import.json"
    importer.stage_builder_output(
        builder_dir=bdir, sample_name="S_MANY", contigs_out=tmp_path / "c.fa",
        short_out=tmp_path / "s.fa", receipt_out=receipt_path,
    )
    sequences, manifest = collector.collect(
        tmp_path / "c.fa", short_fasta=tmp_path / "s.fa",
        unassembled_fastqs=[bdir / "nao_montadas_R1.fq.gz", bdir / "nao_montadas_R2.fq.gz"],
        unassembled_max_reads=3,
    )
    assert set(sequences) == {"c1"}
    assert manifest["unassembled_reads"]["above_read_limit"] is True
    assert manifest["unassembled_reads"]["accepted_reads"] == 0
    assert any(w.startswith("UNASSEMBLED_READS_ABOVE_LIMIT") for w in manifest["warnings"])
    manifest_path = tmp_path / "collector.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    updated = importer.update_receipt_with_collector(receipt_path, manifest_path)
    assert updated["nao_montadas"]["acima_do_limite_de_leituras"] is True
    assert updated["nao_montadas"]["leituras_entradas_como_consulta"] == 0
    assert "UNASSEMBLED_READS_ABOVE_LIMIT" in updated["nao_montadas"]["nota"]


def test_builder_1_0_2_accepted(tmp_path):
    # 1.0.2 only adds a memory gate to `indice`; its outputs are the same as 1.0.1.
    directory = _make_builder_dir(
        tmp_path / "builder102", version="1.0.2", status="ok",
        contigs=[("contig_1", "ACGT" * 60)], fragments=[("contig_1", "ACGT" * 60)],
        unmapped_r1=[], unmapped_r2=[],
    )
    assert importer.inspect_builder_dir(directory).version == "1.0.2"
