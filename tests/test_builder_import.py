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

    # Zero unmapped reads entering in Builder mode produces explicit warning/count in receipt.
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
        fastqs=[bdir / "nao_montadas_R1.fq.gz", bdir / "nao_montadas_R2.fq.gz"],
    )
    um_manifest_path = tmp_path / "collector.json"
    um_manifest_path.write_text(json.dumps(um_manifest), encoding="utf-8")
    updated = importer.update_receipt_with_collector(receipt_path, um_manifest_path)
    assert updated["nao_montadas"]["pares_nao_montados"] == 2
    assert updated["nao_montadas"]["leituras_entradas_como_consulta"] == 0
    assert updated["nao_montadas"]["leituras_descartadas_por_comprimento"] == 4
    assert "Nenhuma" in updated["nao_montadas"]["nota"]


# ---------------------------------------------------------------------------
# Requirement 5: assembly-consensus rejected; builder not in assembler lists
# ---------------------------------------------------------------------------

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
        'HOST_FILTER_REASON="filtro externo do Builder"',
    ):
        assert expected in meta_text

    import_receipt = json.loads((out_ok / "results/reports/S_OK_builder_import.json").read_text(encoding="utf-8"))
    assert import_receipt["builder_status"] == "ok"
    assert import_receipt["fragmentos_restritos"]["rotulo"] == "ESPECIFICIDADE_NAO_VALIDADA"
    assert import_receipt["fragmentos_restritos"]["registros_fasta"] == 1
    assert import_receipt["fragmentos_restritos"]["ingeridos"] == 0
    assert import_receipt["nao_montadas"]["pares_nao_montados"] == 1
    assert import_receipt["nao_montadas"]["leituras_entradas_como_consulta"] == 0
    assert import_receipt["nao_montadas"]["leituras_descartadas_por_comprimento"] == 2
    assert "contigs.fasta" in import_receipt["hashes_nao_conferidos"]

    cq_manifest = json.loads((out_ok / "results/short_fragments/S_OK_candidate_queries.json").read_text(encoding="utf-8"))
    for meta in cq_manifest["queries"].values():
        assert not ({"contig", "assembled_short"} <= set(meta["source_counts"]))
    assert cq_manifest["discarded_reads_by_length"]["min_length_bp"] == 20
    assert cq_manifest["discarded_reads_by_length"]["max_length_bp"] == 100
    assert cq_manifest["discarded_reads_by_length"]["discarded_reads"] == 2
    cq_fa = (out_ok / "results/short_fragments/S_OK_candidate_queries.fa").read_text(encoding="utf-8")
    assert restr_seq not in cq_fa

    summary_ok = (out_ok / "results/reports/S_OK_summary.md").read_text(encoding="utf-8")
    assert "filtro externo do Builder" in summary_ok
    assert "Filtro de hospedeiro desligado" not in summary_ok
    assert "ESPECIFICIDADE_NAO_VALIDADA" in summary_ok
    assert "Nenhuma leitura não montada entrou como consulta" in summary_ok

    # Case B: status == "sem_registros" finishes with technical state, never claiming viral absence
    bdir_empty = _make_builder_dir(
        tmp_path / "b_empty",
        status="sem_registros",
        contigs=[],
        fragments=[],
        restricted=[],
        restricted_label="ESPECIFICIDADE_NAO_VALIDADA",
        unmapped_r1=None,
        unmapped_r2=None,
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

