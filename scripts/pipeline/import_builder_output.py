#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate and stage Gene-In Builder outputs into the Gene-In pipeline.

This module is an input importer only: it never registers Builder as an
assembler and never modifies scientific thresholds. Unassembled reads enter the
collector whole from 20 bp, as in the Gene-In Desktop. Restricted fragments (<50 bp)
are counted and their manifest label is preserved verbatim, without ingestion
in v1. Integrity hashes are verified against manifest/summary metadata when
declared; files without declared hashes are explicitly recorded as
"nao_conferido".
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evidence"))
from common import sha256_file, write_json_atomic, write_text_atomic  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from input_validation import StreamDigest, iter_fasta, validate_fastq  # noqa: E402

SCHEMA_VERSION = "1.0"
ACCEPTED_BUILDER_VERSIONS = ("1.0.0", "1.0.1", "1.0.2")
VALID_BUILDER_STATUSES = ("ok", "so_fragmentos", "sem_registros")

CONTIG_MIN_LEN = 200
SHORT_MIN_LEN = 50
COLLECTOR_READ_MIN_LEN = 20

EXPECTED_PRODUCTS = (
    "contigs.fasta",
    "fragmentos/fragmentos.fasta",
    "nao_montadas_R1.fq.gz",
    "nao_montadas_R2.fq.gz",
)
RESTRICTED_FASTA = "fragmentos/fragmentos_restritos.fasta"
SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")


class BuilderImportError(ValueError):
    """Raised when a Builder output directory fails contract validation."""


@dataclass(frozen=True)
class InspectedBuilderOutput:
    builder_dir: Path
    version: str
    commit: str
    estado: str
    status: str
    contigs: list[tuple[str, str]]
    short_fragments: list[tuple[str, str]]
    receipt_payload: dict


def _read_json_dict(path: Path, label: str) -> dict:
    try:
        raw = path.read_text(encoding="utf-8", errors="strict")
    except OSError as exc:
        raise BuilderImportError(f"Não foi possível ler {label} em {path}: {exc}") from exc
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise BuilderImportError(f"{label} inválido (JSON malformado) em {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise BuilderImportError(f"{label} deve conter um objeto JSON em {path}.")
    return data


def _read_fasta_records(path: Path, digest) -> list[tuple[str, str]]:
    try:
        return [(name, seq.upper()) for name, seq in iter_fasta(path, allow_empty=True, digest=digest)]
    except (ValueError, OSError) as exc:
        raise BuilderImportError(f"FASTA inválido do Builder em {path}: {exc}") from exc


def _normalize_rel(rel: str) -> str:
    cleaned = rel.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def _extract_hashes_from_mapping(mapping: object, declared: dict[str, str]) -> None:
    if not isinstance(mapping, dict):
        return
    for raw_key, raw_value in mapping.items():
        if not isinstance(raw_key, str):
            continue
        key = _normalize_rel(raw_key)
        if isinstance(raw_value, str) and SHA256_HEX_RE.fullmatch(raw_value.strip()):
            declared.setdefault(key, raw_value.strip().lower())
        elif isinstance(raw_value, dict):
            digest = raw_value.get("sha256")
            target = raw_value.get("path") or raw_value.get("arquivo") or key
            if isinstance(target, str) and isinstance(digest, str) and SHA256_HEX_RE.fullmatch(digest.strip()):
                declared.setdefault(_normalize_rel(target), digest.strip().lower())


def _collect_declared_hashes(manifest: dict, resumo: dict | None) -> dict[str, str]:
    """Read optional declared SHA-256 digests without inventing any missing ones."""
    declared: dict[str, str] = {}
    for source in (manifest, resumo):
        if not isinstance(source, dict):
            continue
        for key in ("hashes", "sha256", "arquivos_sha256", "integridade", "checksums"):
            _extract_hashes_from_mapping(source.get(key), declared)
        _extract_hashes_from_mapping(source.get("arquivos"), declared)
    return declared


def _status_technical_block(status: str) -> dict:
    if status == "sem_registros":
        return {
            "codigo": "sem_registros",
            "apenas_estado_tecnico": True,
            "implica_ausencia_biologica": False,
            "descricao": (
                "Estado técnico do Gene-In Builder: 'sem_registros' indica ausência de "
                "contigs ou fragmentos montados. A saída ainda pode conter leituras não montadas. "
                "O estado não implica ausência biológica de vírus na amostra."
            ),
        }
    if status == "so_fragmentos":
        return {
            "codigo": "so_fragmentos",
            "apenas_estado_tecnico": False,
            "implica_ausencia_biologica": False,
            "descricao": (
                "Estado técnico do Gene-In Builder: fragmentos curtos ou restritos, sem contigs."
            ),
        }
    return {
        "codigo": "ok",
        "apenas_estado_tecnico": False,
        "implica_ausencia_biologica": False,
        "descricao": "Saída do Gene-In Builder concluída com contigs >= 200 pb.",
    }


def _check_integrity(
    *,
    rel_path: str,
    declared_hashes: dict[str, str],
    hashes_conferidos: list[str],
    hashes_nao_conferidos: list[str],
    digest: StreamDigest | None,
) -> tuple[str, str | None, str | None, int]:
    if digest is None:
        if rel_path in declared_hashes or Path(rel_path).name in declared_hashes:
            raise BuilderImportError(f"Produto com SHA-256 declarado está ausente: {rel_path}.")
        return "nao_aplicavel_ausente", None, None, 0
    actual_sha256 = digest.hexdigest()
    size_bytes = digest.size_bytes
    expected_sha256 = declared_hashes.get(rel_path) or declared_hashes.get(Path(rel_path).name)
    if expected_sha256 is not None:
        if actual_sha256.lower() != expected_sha256.lower():
            raise BuilderImportError(
                f"Falha de integridade SHA-256 em {rel_path}: "
                f"esperado {expected_sha256}, obtido {actual_sha256}."
            )
        hashes_conferidos.append(rel_path)
        return "conferido", actual_sha256, expected_sha256, size_bytes
    hashes_nao_conferidos.append(rel_path)
    return "nao_conferido", actual_sha256, None, size_bytes


def read_builder_metadata(builder_dir: Path) -> tuple[Path, dict, dict | None]:
    """Check manifest and product paths without reading sequence data."""
    resolved_dir = Path(builder_dir).expanduser().resolve()
    if not resolved_dir.is_dir():
        raise BuilderImportError(
            f"Pasta do Gene-In Builder não encontrada ou inválida: {resolved_dir}. "
            "Informe o diretório gerado pelo Gene-In Builder em --builder-dir."
        )

    manifest_path = resolved_dir / "manifesto_execucao.json"
    if not manifest_path.resolve().is_relative_to(resolved_dir) or not manifest_path.is_file():
        raise BuilderImportError(
            f"manifesto_execucao.json ausente em {resolved_dir}. "
            "Execute o Gene-In Builder até a conclusão ou aponte para a pasta raiz de saída do Builder."
        )
    manifest = _read_json_dict(manifest_path, "manifesto_execucao.json")

    estado = manifest.get("estado")
    if estado != "concluido":
        raise BuilderImportError(
            f"Execução do Gene-In Builder não concluída em {resolved_dir} "
            f"(estado={estado!r}; exigido 'concluido'). "
            "Aguarde o término ou execute novamente o Gene-In Builder antes de importar."
        )

    version = manifest.get("genein_builder")
    if not isinstance(version, str) or version not in ACCEPTED_BUILDER_VERSIONS:
        found = version if version is not None else "<ausente>"
        raise BuilderImportError(
            f"Versão do Gene-In Builder não aceita: encontrada {found!r}; "
            f"versões aceitas: {', '.join(ACCEPTED_BUILDER_VERSIONS)}."
        )

    status = manifest.get("status")
    if not isinstance(status, str) or status not in VALID_BUILDER_STATUSES:
        raise BuilderImportError(
            f"Status inválido em manifesto_execucao.json: {status!r}; "
            f"valores aceitos: {', '.join(VALID_BUILDER_STATUSES)}."
        )

    resumo: dict | None = None
    resumo_path = resolved_dir / "resumo.json"
    if resumo_path.exists():
        if not resumo_path.resolve().is_relative_to(resolved_dir) or not resumo_path.is_file():
            raise BuilderImportError(f"resumo.json inválido em {resumo_path}.")
        resumo = _read_json_dict(resumo_path, "resumo.json")
        resumo_status = resumo.get("status")
        if resumo_status is not None and resumo_status != status:
            raise BuilderImportError(
                f"Inconsistência entre manifesto_execucao.json (status={status!r}) "
                f"e resumo.json (status={resumo_status!r}) em {resolved_dir}."
            )
        resumo_version = resumo.get("versao")
        if resumo_version is not None and resumo_version != version:
            raise BuilderImportError(
                f"Inconsistência de versão entre manifesto_execucao.json ({version!r}) "
                f"e resumo.json ({resumo_version!r}) em {resolved_dir}."
            )

    required = set(EXPECTED_PRODUCTS[2:])
    if status in {"ok", "so_fragmentos"}:
        required.add(EXPECTED_PRODUCTS[1])
    if status == "ok":
        required.add(EXPECTED_PRODUCTS[0])
    restricted = manifest.get("fragmentos_restritos")
    if isinstance(restricted, dict) and type(restricted.get("registros")) is int and restricted["registros"] > 0:
        required.add(RESTRICTED_FASTA)
    declared = _collect_declared_hashes(manifest, resumo)
    for relative in (*EXPECTED_PRODUCTS, RESTRICTED_FASTA):
        path = resolved_dir / relative
        if not path.resolve().is_relative_to(resolved_dir) or (path.exists() and not path.is_file()):
            raise BuilderImportError(f"Produto inválido do Builder: {path}.")
        if not path.is_file():
            if relative in required:
                raise BuilderImportError(f"Produto obrigatório do Builder ausente: {relative}.")
            if relative in declared or path.name in declared:
                raise BuilderImportError(f"Produto com SHA-256 declarado está ausente: {relative}.")
    return resolved_dir, manifest, resumo


def inspect_builder_dir(builder_dir: Path, sample_name: str = "") -> InspectedBuilderOutput:
    """Validate products once during staging, including paired FASTQ in bounded memory."""
    resolved_dir, manifest, resumo = read_builder_metadata(builder_dir)
    version, estado, status = (manifest[key] for key in ("genein_builder", "estado", "status"))
    declared_hashes = _collect_declared_hashes(manifest, resumo)
    hashes_conferidos: list[str] = []
    hashes_nao_conferidos: list[str] = []

    contigs_path, fragments_path, r1_path, r2_path = (resolved_dir / rel for rel in EXPECTED_PRODUCTS)
    digests = {rel: StreamDigest() for rel in (*EXPECTED_PRODUCTS, RESTRICTED_FASTA)
               if rel in EXPECTED_PRODUCTS[2:] or (resolved_dir / rel).is_file()}
    contigs = _read_fasta_records(contigs_path, digests[EXPECTED_PRODUCTS[0]]) if EXPECTED_PRODUCTS[0] in digests else []
    fragments = _read_fasta_records(fragments_path, digests[EXPECTED_PRODUCTS[1]]) if EXPECTED_PRODUCTS[1] in digests else []
    try:
        pair_count = validate_fastq(
            r1_path, r2_path, allow_empty=True, builder_pairing=True,
            digests=(digests[EXPECTED_PRODUCTS[2]], digests[EXPECTED_PRODUCTS[3]]),
        )
    except ValueError as exc:
        raise BuilderImportError(f"FASTQs não montados inválidos: {exc}") from exc

    readings = (resumo or {}).get("leituras")
    readings = readings if isinstance(readings, dict) else {}
    if "pares_nao_montados" in readings:
        declared_count = readings["pares_nao_montados"]
        if type(declared_count) is not int or declared_count != pair_count:
            raise BuilderImportError(
                f"Contagem de pares não montados divergente: resumo.json={declared_count!r}, FASTQs={pair_count}."
            )

    # Separate contigs vs 50-199 bp short subset without duplicating contigs.
    short_fragments: list[tuple[str, str]] = []
    omitted_ge_200 = 0
    ignored_lt_50 = 0
    for frag_id, seq in fragments:
        seq_len = len(seq)
        if seq_len >= CONTIG_MIN_LEN:
            omitted_ge_200 += 1
        elif SHORT_MIN_LEN <= seq_len < CONTIG_MIN_LEN:
            short_fragments.append((frag_id, seq))
        else:
            ignored_lt_50 += 1

    contig_sequences = {seq for _, seq in contigs}
    for frag_id, frag_seq in short_fragments:
        if frag_seq in contig_sequences:
            raise BuilderImportError(
                f"Duplicação detectada ao recortar fragmentos curtos: '{frag_id}' "
                f"({len(frag_seq)} pb) tem sequência idêntica a um registro de contigs.fasta. "
                "Interrompendo importação para não inflar source_counts."
            )

    if any(len(seq) < CONTIG_MIN_LEN for _, seq in contigs):
        raise BuilderImportError("contigs.fasta contém um registro abaixo do comprimento mínimo de contig.")
    if ignored_lt_50:
        raise BuilderImportError("fragmentos.fasta contém registros reservados ao arquivo de fragmentos restritos.")
    produtos: dict[str, dict] = {}
    record_counts = {
        "contigs.fasta": len(contigs),
        "fragmentos/fragmentos.fasta": len(fragments),
        "nao_montadas_R1.fq.gz": pair_count,
        "nao_montadas_R2.fq.gz": pair_count,
    }
    for rel in EXPECTED_PRODUCTS:
        file_path = resolved_dir / rel
        if not file_path.is_file():
            state = "ausente_coerente_com_status"
        elif record_counts[rel] == 0:
            state = "vazio_coerente_com_status" if status != "ok" or rel.startswith("nao_montadas_") else "vazio"
        else:
            state = "presente_com_registros"
        integrity, actual_sha256, expected_sha256, size_bytes = _check_integrity(
            rel_path=rel,
            declared_hashes=declared_hashes,
            hashes_conferidos=hashes_conferidos,
            hashes_nao_conferidos=hashes_nao_conferidos,
            digest=digests.get(rel),
        )
        produtos[rel] = {
            "presente": file_path.is_file(),
            "estado": state,
            "registros": record_counts[rel],
            "tamanho_bytes": size_bytes,
            "integridade": integrity,
            "sha256_calculado": actual_sha256,
            "sha256_esperado": expected_sha256,
        }

    long_fragments = {(name, seq) for name, seq in fragments if len(seq) >= CONTIG_MIN_LEN}
    if long_fragments != set(contigs):
        raise BuilderImportError("Os contigs de fragmentos.fasta divergem dos registros de contigs.fasta.")

    # Restricted fragments (< 50 bp): count only, preserve label verbatim.
    raw_restr = manifest.get("fragmentos_restritos")
    restr_block = raw_restr if isinstance(raw_restr, dict) else {}
    raw_label = restr_block.get("restricao") if "restricao" in restr_block else restr_block.get("rotulo")
    preserved_label = raw_label if isinstance(raw_label, str) and raw_label else None
    restr_files = restr_block.get("arquivos")
    restr_file_list = [str(item) for item in restr_files] if isinstance(restr_files, list) else []
    restr_fasta_rel = RESTRICTED_FASTA
    restr_fasta_path = resolved_dir / restr_fasta_rel
    restr_digest = digests.get(restr_fasta_rel)
    restr_records = _read_fasta_records(restr_fasta_path, restr_digest) if restr_digest is not None else []
    if any(not 0 < len(seq) < SHORT_MIN_LEN for _, seq in restr_records):
        raise BuilderImportError("O FASTA de fragmentos restritos contém um registro fora da faixa restrita.")
    if "registros" in restr_block and (
        type(restr_block["registros"]) is not int or restr_block["registros"] != len(restr_records)
    ):
        raise BuilderImportError("Contagem de fragmentos restritos divergente entre manifesto e FASTA.")
    status_found = "ok" if contigs else "so_fragmentos" if short_fragments or restr_records else "sem_registros"
    if status != status_found:
        raise BuilderImportError(
            f"Status do Builder inconsistente com os produtos: manifesto={status!r}, arquivos={status_found!r}."
        )
    for section, count in (("contigs", len(contigs)), ("fragmentos", len(fragments)),
                           ("contigs_restritos", len(restr_records))):
        summary = (resumo or {}).get(section)
        if isinstance(summary, dict) and "total" in summary:
            declared_count = summary["total"]
            if type(declared_count) is not int or declared_count != count:
                raise BuilderImportError(f"Contagem de {section} divergente entre resumo.json e FASTA.")

    if restr_digest is not None:
        restr_integrity, restr_sha, restr_expected, restr_size = _check_integrity(
            rel_path=restr_fasta_rel,
            declared_hashes=declared_hashes,
            hashes_conferidos=hashes_conferidos,
            hashes_nao_conferidos=hashes_nao_conferidos,
            digest=restr_digest,
        )
        produtos[restr_fasta_rel] = {
            "presente": True,
            "estado": "presente_com_registros" if restr_records else "vazio_coerente_com_status",
            "registros": len(restr_records),
            "tamanho_bytes": restr_size,
            "integridade": restr_integrity,
            "sha256_calculado": restr_sha,
            "sha256_esperado": restr_expected,
            "ingerido": False,
        }

    total_reads = pair_count * 2
    filter_stages = readings.get("filtro")
    builder_host_filter = None
    if isinstance(filter_stages, list) and all(
        isinstance(item, dict) and isinstance(item.get("motivo"), str) for item in filter_stages
    ):
        builder_host_filter = any(item["motivo"] == "hospedeiro" for item in filter_stages)
    filter_reason = "entrada importada do Builder"
    if builder_host_filter is True:
        filter_reason = "filtro de hospedeiro registrado pelo Builder"
    elif builder_host_filter is False:
        filter_reason = "Builder executado sem filtro de hospedeiro"
    if total_reads == 0:
        unmapped_note = "Nenhuma leitura não montada presente nos arquivos de saída do Builder."
    else:
        unmapped_note = (
            "Leituras não montadas aguardam o coletor: entram inteiras a partir de "
            f"{COLLECTOR_READ_MIN_LEN} pb."
        )

    receipt = {
        "schema_version": SCHEMA_VERSION,
        "sample": sample_name,
        "builder_dir": str(resolved_dir),
        "builder_version": version,
        "builder_commit": str(manifest.get("commit") or ""),
        "builder_estado": estado,
        "builder_status": status,
        "status_tecnico": _status_technical_block(status),
        "host_filter": {
            "status": "not_applicable",
            "reason": filter_reason,
            "builder_host_filter_applied": builder_host_filter,
        },
        "hashes_conferidos": sorted(hashes_conferidos),
        "hashes_nao_conferidos": sorted(hashes_nao_conferidos),
        "produtos": produtos,
        "materiais": {
            "contigs_ge_200_registros": len(contigs),
            "fragmentos_fasta_total_registros": len(fragments),
            "fragmentos_curtos_50_199_registros": len(short_fragments),
            "fragmentos_ge_200_omitidos_para_evitar_duplicacao": omitted_ge_200,
            "fragmentos_lt_50_em_fragmentos_fasta": ignored_lt_50,
        },
        "fragmentos_restritos": {
            "presente_no_manifesto": isinstance(raw_restr, dict),
            "rotulo": preserved_label,
            "comprimento_menor_que_pb": restr_block.get("comprimento_menor_que_pb", SHORT_MIN_LEN),
            "registros_manifesto": restr_block.get("registros"),
            "registros_fasta": len(restr_records),
            "ingeridos": 0,
            "arquivos": restr_file_list,
            "manifesto_bruto": restr_block,
        },
        "nao_montadas": {
            "pares_nao_montados": pair_count,
            "leituras_r1": pair_count,
            "leituras_r2": pair_count,
            "leituras_totais": total_reads,
            "leituras_entradas_como_consulta": 0 if total_reads == 0 else None,
            "consultas_unicas_origem_short_read": 0 if total_reads == 0 else None,
            "leituras_descartadas_por_comprimento": 0 if total_reads == 0 else None,
            "limites_coletor_bp": {
                "min": COLLECTOR_READ_MIN_LEN,
                "max": None,
            },
            "coletor_executado": False,
            "manifesto_coletor": "",
            "por_arquivo": [],
            "nota": unmapped_note,
        },
    }

    return InspectedBuilderOutput(
        builder_dir=resolved_dir,
        version=version,
        commit=str(manifest.get("commit") or ""),
        estado=estado,
        status=status,
        contigs=contigs,
        short_fragments=short_fragments,
        receipt_payload=receipt,
    )


def _format_fasta(records: list[tuple[str, str]]) -> str:
    return "".join(f">{name}\n{seq}\n" for name, seq in records)


def _shell_escape_double(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("$", "\\$")
        .replace("`", "\\`")
    )


def stage_builder_output(
    *,
    builder_dir: Path,
    sample_name: str,
    contigs_out: Path,
    short_out: Path,
    receipt_out: Path,
    metadata_out: Path | None = None,
    analysis_profile: str = "default",
) -> dict:
    """Validate Builder output and stage non-duplicated FASTAs, metadata and receipt."""
    inspected = inspect_builder_dir(builder_dir, sample_name=sample_name)
    write_text_atomic(contigs_out, _format_fasta(inspected.contigs))
    write_text_atomic(short_out, _format_fasta(inspected.short_fragments))

    if metadata_out is not None:
        metadata_lines = [
            'ASSEMBLER_REQUESTED="builder"',
            f'ASSEMBLER_USED="builder:{_shell_escape_double(inspected.version)}"',
            'ASSEMBLY_STRATEGY="imported"',
            "ASSEMBLY_FALLBACK=0",
            'ASSEMBLY_FAILURE_TYPE="NONE"',
            f'ANALYSIS_PROFILE="{_shell_escape_double(analysis_profile)}"',
            "RESCUE_TRIGGERED=0",
            'INPUT_MODE="BUILDER"',
            'HOST_FILTER_STATUS="not_applicable"',
            'HOST_FILTER_REASON="' + _shell_escape_double(inspected.receipt_payload["host_filter"]["reason"]) + '"',
            f'BUILDER_VERSION="{_shell_escape_double(inspected.version)}"',
            f'BUILDER_COMMIT="{_shell_escape_double(inspected.commit)}"',
            f'BUILDER_STATUS="{_shell_escape_double(inspected.status)}"',
        ]
        write_text_atomic(metadata_out, "\n".join(metadata_lines) + "\n")

    inspected.receipt_payload["staged_inputs"] = {
        "contig": {"path": str(contigs_out.resolve()), "sha256": sha256_file(contigs_out)},
        "assembled_short": {"path": str(short_out.resolve()), "sha256": sha256_file(short_out)},
    }
    write_json_atomic(receipt_out, inspected.receipt_payload)
    return inspected.receipt_payload


def builder_receipt_after_collection(
    receipt_path: Path, manifest: dict, collector_manifest_path: Path, *, evidence_v2: bool = False
) -> dict:
    """Verify the collector inputs before preparing the final receipt."""
    receipt = _read_json_dict(receipt_path, "recibo de importação do Builder")

    discarded_block = manifest.get("unassembled_reads")
    if not isinstance(discarded_block, dict):
        raise BuilderImportError(
            f"Manifesto do coletor sem bloco unassembled_reads: {collector_manifest_path}"
        )

    queries = manifest.get("queries") if isinstance(manifest.get("queries"), dict) else {}
    unique_short_read_queries = sum(
        1
        for meta in queries.values()
        if isinstance(meta, dict)
        and isinstance(meta.get("source_counts"), dict)
        and meta["source_counts"].get("unassembled_read", 0) > 0
    )

    unmapped = receipt.get("nao_montadas")
    if not isinstance(unmapped, dict):
        unmapped = {}
        receipt["nao_montadas"] = unmapped

    total_reads = int(unmapped.get("leituras_totais", 0) or 0)
    entered_reads = int(discarded_block.get("accepted_reads", 0) or 0)
    discarded_reads = int(discarded_block.get("below_min_length", 0) or 0)
    above_limit = bool(discarded_block.get("above_read_limit"))
    max_reads = discarded_block.get("max_reads")
    if int(discarded_block.get("total_reads", -1)) != total_reads or (
        not above_limit and total_reads != entered_reads + discarded_reads
    ):
        raise BuilderImportError("Os totais do coletor divergem dos FASTQs conferidos na importação.")
    inputs = manifest.get("inputs")
    if not isinstance(inputs, list) or any(
        not isinstance(item, dict) or not all(isinstance(item.get(key), str) for key in ("path", "kind", "sha256"))
        for item in inputs
    ):
        raise BuilderImportError(f"Manifesto do coletor sem entradas válidas: {collector_manifest_path}.")
    expected_staged = receipt.get("staged_inputs")
    if not isinstance(expected_staged, dict) or expected_staged.keys() != {"contig", "assembled_short"}:
        raise BuilderImportError("Recibo do Builder sem inventário de FASTAs preparados. Importe a pasta novamente.")
    fastq_inputs = {item["path"]: item["sha256"] for item in inputs if item["kind"] == "unassembled_read"}
    try:
        builder_dir = Path(receipt["builder_dir"])
        expected_fastqs = {rel: receipt["produtos"][rel]["sha256_calculado"] for rel in EXPECTED_PRODUCTS[2:]}
    except (KeyError, TypeError) as exc:
        raise BuilderImportError("Recibo do Builder sem inventário de FASTQs. Importe a pasta novamente.") from exc
    for relative, expected in expected_fastqs.items():
        if not isinstance(expected, str) or fastq_inputs.get(str((builder_dir / relative).resolve())) != expected:
            raise BuilderImportError(f"FASTQ do Builder mudou entre importação e coleta: {relative}.")
    staged = {item["kind"]: {"path": item["path"], "sha256": item["sha256"]}
              for item in inputs if item["kind"] in {"contig", "assembled_short"}}
    if staged != expected_staged:
        raise BuilderImportError("FASTA preparado pelo importador mudou entre importação e coleta.")
    min_len = int(discarded_block.get("min_length_bp", COLLECTOR_READ_MIN_LEN))

    if total_reads == 0:
        note = "Nenhuma leitura não montada existia nos arquivos R1/R2 do Builder (0 pares)."
    elif above_limit:
        note = (
            f"Nenhuma das {total_reads} leituras não montadas foi coletada: o total passa do limite de "
            f"{max_reads} (UNASSEMBLED_READS_ABOVE_LIMIT). Ligue o filtro de hospedeiro no Builder ou ajuste "
            "UNASSEMBLED_MAX_READS."
        )
    elif entered_reads == 0:
        note = (
            f"Nenhuma das {total_reads} leituras não montadas foi preparada como candidata: "
            f"todas têm menos de {min_len} pb."
        )
    else:
        note = (
            f"{entered_reads} de {total_reads} leituras não montadas foram preparadas como candidatas, inteiras, "
            f"a partir de {min_len} pb ({discarded_reads} com menos de {min_len} pb)."
        )

    unmapped.update(
        {
            "leituras_entradas_como_consulta": entered_reads,
            "consultas_unicas_origem_short_read": unique_short_read_queries,
            "leituras_descartadas_por_comprimento": discarded_reads,
            "abaixo_minimo_pb": discarded_reads,
            "acima_maximo_pb": 0,
            "limites_coletor_bp": {"min": min_len, "max": None},
            "limite_leituras": max_reads,
            "acima_do_limite_de_leituras": above_limit,
            "coletor_executado": True,
            "manifesto_coletor": str(collector_manifest_path),
            "por_arquivo": discarded_block.get("per_file", []),
            "nota": note,
        }
    )

    receipt["search_scope"] = "evidence_v2" if evidence_v2 else "contigs_only"
    return receipt


def update_receipt_with_collector(
    receipt_path: Path, collector_manifest_path: Path, *, evidence_v2: bool = False
) -> dict:
    manifest = _read_json_dict(collector_manifest_path, "manifesto do coletor de consultas")
    receipt = builder_receipt_after_collection(
        receipt_path, manifest, collector_manifest_path, evidence_v2=evidence_v2
    )
    write_json_atomic(receipt_path, receipt)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate_p = subparsers.add_parser("validate", help="Validate Builder output directory without writing.")
    validate_p.add_argument("--builder-dir", type=Path, required=True)
    validate_p.add_argument("--sample", default="")
    validate_p.add_argument("--metadata-only", action="store_true",
                            help="Check the manifest and file presence without reading sequence data.")

    stage_p = subparsers.add_parser("stage", help="Validate and stage Builder outputs.")
    stage_p.add_argument("--builder-dir", type=Path, required=True)
    stage_p.add_argument("--sample", required=True)
    stage_p.add_argument("--contigs-out", type=Path, required=True)
    stage_p.add_argument("--short-out", type=Path, required=True)
    stage_p.add_argument("--receipt-out", type=Path, required=True)
    stage_p.add_argument("--metadata-out", type=Path)
    stage_p.add_argument("--analysis-profile", default="default")
    stage_p.add_argument("--pipeline", action="store_true", help=argparse.SUPPRESS)

    update_p = subparsers.add_parser("update-receipt", help="Update receipt with collector read counts.")
    update_p.add_argument("--receipt", type=Path, required=True)
    update_p.add_argument("--collector-manifest", type=Path, required=True)
    update_p.add_argument("--evidence-v2", action="store_true")

    args = parser.parse_args()
    try:
        if args.command == "validate":
            if args.metadata_only:
                read_builder_metadata(args.builder_dir)
                return 0
            inspected = inspect_builder_dir(args.builder_dir, sample_name=args.sample)
            print(
                json.dumps(
                    {
                        "builder_dir": str(inspected.builder_dir),
                        "builder_version": inspected.version,
                        "builder_commit": inspected.commit,
                        "builder_estado": inspected.estado,
                        "builder_status": inspected.status,
                        "materiais": inspected.receipt_payload["materiais"],
                    },
                    ensure_ascii=False,
                )
            )
            return 0
        if args.command == "stage":
            payload = stage_builder_output(
                builder_dir=args.builder_dir,
                sample_name=args.sample,
                contigs_out=args.contigs_out,
                short_out=args.short_out,
                receipt_out=args.receipt_out,
                metadata_out=args.metadata_out,
                analysis_profile=args.analysis_profile,
            )
            print(json.dumps({"receipt": str(args.receipt_out), "status": payload["builder_status"]}, ensure_ascii=False))
            return 0
        update_receipt_with_collector(
            args.receipt, args.collector_manifest, evidence_v2=args.evidence_v2
        )
        return 0
    except BuilderImportError as exc:
        print(f"[FATAL] [BUILDER_INPUT_INVALID] {exc}", file=sys.stderr)
        return 66 if getattr(args, "pipeline", False) else 2
    except (OSError, ValueError) as exc:
        print(f"[FATAL] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
