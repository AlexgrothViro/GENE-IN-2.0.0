#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Memory ceiling for the SPAdes family of assemblers.
#
# SPAdes stops with an error when it passes its -m limit, but without -m it assumes
# 250 GB and a WSL virtual machine (by default 50% of the Windows host RAM) can run out
# of memory in the middle of an assembly. These helpers derive -m from what this
# machine can give right now: the lower of MemAvailable and the cgroup limit, minus a
# reserve for the rest of the pipeline.
#
# Test hooks: GENEIN_MEMINFO_PATH and GENEIN_CGROUP_MEMORY_MAX replace /proc/meminfo and
# the cgroup memory.max file. GENEIN_MEMORY_RESERVE_GIB (default 1) and
# GENEIN_MIN_ASSEMBLY_GIB (default 2) tune the reserve and the refusal threshold.

genein_cgroup_memory_max_bytes() {
  local file="${GENEIN_CGROUP_MEMORY_MAX:-}" relative
  if [[ -z "$file" ]]; then
    relative="$(awk -F: '$1 == "0" {print $3}' /proc/self/cgroup 2>/dev/null | head -n 1)"
    file="/sys/fs/cgroup${relative}/memory.max"
    [[ -r "$file" ]] || file="/sys/fs/cgroup/memory.max"
  fi
  [[ -r "$file" ]] || return 0
  local value
  value="$(tr -d '[:space:]' < "$file")"
  [[ "$value" =~ ^[0-9]+$ ]] && printf '%s\n' "$value"
}

# Usable GiB (integer, rounded down) for an assembler; empty when nothing can be measured.
genein_usable_memory_gib() {
  local meminfo="${GENEIN_MEMINFO_PATH:-/proc/meminfo}" reserve="${GENEIN_MEMORY_RESERVE_GIB:-1}"
  local available_kib="" limit_bytes available_bytes
  if [[ -r "$meminfo" ]]; then
    available_kib="$(awk '/^MemAvailable:/ {print $2}' "$meminfo")"
    [[ -n "$available_kib" ]] || available_kib="$(awk '/^MemFree:/ {print $2}' "$meminfo")"
  fi
  limit_bytes="$(genein_cgroup_memory_max_bytes)"
  if [[ -z "$available_kib" && -z "$limit_bytes" ]]; then
    return 0
  fi
  if [[ -n "$available_kib" ]]; then
    available_bytes=$(( available_kib * 1024 ))
  else
    available_bytes="$limit_bytes"
  fi
  if [[ -n "$limit_bytes" ]] && (( limit_bytes < available_bytes )); then
    available_bytes="$limit_bytes"
  fi
  local gib=$(( available_bytes / 1073741824 - reserve ))
  (( gib < 0 )) && gib=0
  printf '%s\n' "$gib"
}

# Print the SPAdes parameters with a -m that fits this machine, or return 1 with a
# message when even the minimum does not fit. The requested -m (if any) is kept when
# it already fits; a larger one is lowered.
genein_spades_params_with_memory() {
  local params="$1" label="${2:-SPAdes}" minimum="${GENEIN_MIN_ASSEMBLY_GIB:-2}" usable requested=""
  usable="$(genein_usable_memory_gib)"
  if [[ " ${params} " =~ [[:space:]](-m|--memory)([[:space:]]+|=)([0-9]+) ]]; then
    requested="${BASH_REMATCH[3]}"
  fi
  if [[ -z "$usable" ]]; then
    echo "[AVISO] [${label}] Não foi possível medir a memória disponível; -m não foi ajustado." >&2
    printf '%s\n' "$params"
    return 0
  fi
  if (( usable < minimum )); then
    echo "[ERRO] [${label}] Memória insuficiente para montar: ${usable} GiB utilizáveis (memória disponível menos 1 GiB de reserva); o mínimo é ${minimum} GiB." >&2
    echo "       Feche outros programas, reduza a amostra ou, no WSL, aumente 'memory=' em .wslconfig (o padrão é metade da RAM do Windows)." >&2
    return 1
  fi
  if [[ -z "$requested" ]]; then
    echo "[INFO] [${label}] Limite de memória: -m ${usable} (GiB utilizáveis nesta máquina)." >&2
    printf '%s\n' "${params:+$params }-m ${usable}"
  elif (( requested > usable )); then
    echo "[AVISO] [${label}] -m ${requested} excede a memória utilizável (${usable} GiB); usando -m ${usable}." >&2
    printf '%s\n' "$(printf '%s' "$params" | sed -E "s/(^|[[:space:]])(-m|--memory)([[:space:]]+|=)${requested}([[:space:]]|$)/\1\2\3${usable}\4/")"
  else
    printf '%s\n' "$params"
  fi
}
