#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Free-space gate used before large downloads and index builds.
# Usage: genein_require_free_gib <directory> <GiB> <what is about to be written>
# The directory may not exist yet: the nearest existing parent is measured.
# GENEIN_SKIP_SPACE_CHECK=1 skips the gate (for example on file systems where df lies).

genein_free_gib() {
  local target="$1"
  while [[ -n "$target" && ! -e "$target" ]]; do
    target="$(dirname "$target")"
  done
  df -Pk -- "${target:-.}" 2>/dev/null | awk 'NR == 2 {printf "%d\n", $4 / 1048576}'
}

genein_require_free_gib() {
  local directory="$1" needed="$2" what="$3" free
  if [[ "${GENEIN_SKIP_SPACE_CHECK:-0}" == "1" ]]; then
    return 0
  fi
  free="$(genein_free_gib "$directory")"
  if [[ -z "$free" ]]; then
    echo "[AVISO] Não foi possível medir o espaço livre em ${directory}; seguindo sem a checagem." >&2
    return 0
  fi
  if (( free < needed )); then
    echo "[ERRO] Espaço insuficiente para ${what}: ${free} GiB livres em ${directory}, são necessários cerca de ${needed} GiB." >&2
    echo "       Libere espaço ou escolha outra pasta. Para pular esta checagem: GENEIN_SKIP_SPACE_CHECK=1." >&2
    return 1
  fi
}
