#!/usr/bin/env bash
# install_linux.sh — Instalador do Gene-In para Linux nativo
set -euo pipefail

# 1. Exigir execucao como root/sudo
if [ "$EUID" -ne 0 ]; then
    echo "Erro: Este instalador precisa ser executado como root (sudo)." >&2
    exit 1
fi

# Conferir pré-requisitos antes de criar ou copiar a instalação.
for required_command in python3 rsync curl tar bzip2 install getent; do
    command -v "$required_command" >/dev/null 2>&1 || {
        echo "[ERRO] Comando necessário ausente: $required_command" >&2
        echo "Instale os pré-requisitos descritos em docs/installation-reproducibility.md." >&2
        exit 2
    }
done

# Detectar usuario real depois da conferência dos pré-requisitos.
REAL_USER="${SUDO_USER:-$USER}"
REAL_HOME=$(getent passwd "$REAL_USER" | cut -d: -f6)

# 2. Criar diretorio de instalacao e preparar log
INSTALL_DIR="/opt/genein"
mkdir -p "$INSTALL_DIR"
LOG_FILE="$INSTALL_DIR/install.log"

# Redirecionar stdout e stderr para o log e manter na tela
exec > >(tee -i "$LOG_FILE") 2>&1

echo "====================================================================="
echo "  Gene-In — Instalador para Linux Nativo"
echo "====================================================================="
echo "Data: $(date)"
echo "Usuario instalador: $REAL_USER"
echo "Diretorio de destino: $INSTALL_DIR"
echo "Log de instalacao: $LOG_FILE"
echo "====================================================================="
echo ""

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# 3. Validar dependencias minimas (python3)
echo "[INFO] Validando dependencias minimas do sistema..."
if ! command -v python3 > /dev/null 2>&1; then
    echo "[ERRO] python3 nao encontrado no sistema."
    echo "       Por favor, instale o Python 3 antes de continuar."
    exit 1
fi
echo "  [OK] python3 encontrado."

# 4. Copiar arquivos para /opt/genein/
echo "[INFO] Copiando arquivos do software para $INSTALL_DIR..."
# Copia apenas os artefatos necessarios para execucao em producao.
# Isso evita levar arquivos de desenvolvimento, dados locais e launchers Windows.
rsync -a \
  --include '/Makefile' \
  --include '/README.md' \
  --include '/README.pt-BR.md' \
  --include '/LEIA_PRIMEIRO.md' \
  --include '/THIRD_PARTY_NOTICES.md' \
  --include '/RELEASE.json' \
  --include '/CHANGELOG.md' \
  --include '/LICENSE' \
  --include '/CITATION.cff' \
  --include '/SOURCE_COMMIT' \
  --include '/environment.yml' \
  --include '/environment.lock.yml' \
  --include '/environment.linux-64.explicit.txt' \
  --include '/requirements.lock.txt' \
  --include '/pyproject.toml' \
  --include '/VERSION' \
  --include '/src/***' \
  --include '/install_linux.sh' \
  --include '/run_linux.sh' \
  --include '/uninstall_linux.sh' \
  --include '/config.env.example' \
  --include '/install.log' \
  --include '/bundle/***' \
  --include '/config/***' \
  --include '/dashboard/***' \
  --include '/docs/***' \
  --include '/scripts/***' \
  --include '/ref/***' \
  --include '/genein.ico' \
  --include '/genein_dark.ico' \
  --exclude '*' \
  "$ROOT/" "$INSTALL_DIR/"

# /opt/genein has no .git, so genein --version reads SOURCE_COMMIT. In a checkout that
# file still holds the git-archive placeholder: record the real commit instead.
if ! grep -Eq '^[0-9a-f]{40}$' "$INSTALL_DIR/SOURCE_COMMIT" 2>/dev/null; then
  # Under sudo the checkout belongs to another user and git refuses it ("dubious ownership")
  # unless this one read is allowed explicitly.
  if commit="$(git -c safe.directory="$ROOT" -C "$ROOT" rev-parse HEAD 2>/dev/null)" && [[ "$commit" =~ ^[0-9a-f]{40}$ ]]; then
    printf '%s\n' "$commit" > "$INSTALL_DIR/SOURCE_COMMIT"
  else
    echo "[AVISO] Commit da fonte desconhecido: 'genein --version' vai mostrar 'commit unavailable'." >&2
  fi
fi

# 5. Criar diretorio de dados do usuario
USER_DATA_DIR="$REAL_HOME/genein-dados"
echo "[INFO] Configurando diretorio de dados do usuario em $USER_DATA_DIR..."
mkdir -p "$USER_DATA_DIR/data"
mkdir -p "$USER_DATA_DIR/results"
mkdir -p "$USER_DATA_DIR/logs"

# Garantir que a pasta de dados pertence ao usuario comum
chown -R "$REAL_USER:$REAL_USER" "$USER_DATA_DIR"

# 6. Criar links simbolicos sob /opt/genein/
echo "[INFO] Criando links simbolicos de dados..."
for name in data results logs; do
    target="$INSTALL_DIR/$name"
    if [[ -L "$target" && "$(readlink "$target")" == "$USER_DATA_DIR/$name" ]]; then
        continue
    fi
    if [[ -e "$target" || -L "$target" ]]; then
        echo "[ERROR] Existing $target preserved. Move it explicitly before installing." >&2
        exit 2
    fi
    ln -s "$USER_DATA_DIR/$name" "$target"
done

# 7. Configurar micromamba e ambiente isolado
BUNDLE_DIR="$INSTALL_DIR/bundle"
BIN_DIR="$BUNDLE_DIR/bin"
ENV_DIR="$BUNDLE_DIR/env"
MAMBA_ROOT="$BUNDLE_DIR/mamba"
MICRO="$BIN_DIR/micromamba"

echo "[INFO] Configurando ambiente virtual micromamba em $BUNDLE_DIR..."
mkdir -p "$BIN_DIR" "$MAMBA_ROOT"

# Mesmo pin de bundle/install_wsl.sh: tar.bz2 linux-64 com bin/micromamba.
MICROMAMBA_VERSION="2.9.0"
MICROMAMBA_SHA256="8761c382127e6363bd9e0a2451aa3ef90d071a79133f736e2f759a3bf13040dd"
MICROMAMBA_URL="https://micro.mamba.pm/api/micromamba/linux-64/${MICROMAMBA_VERSION}"
LOCAL_MAMBA="$INSTALL_DIR/bundle/cache/micromamba.tar.bz2"
tmp="$(mktemp -d)"
archive="$tmp/micromamba.tar.bz2"
if [[ -f "$LOCAL_MAMBA" ]]; then
    echo "  [INFO] Instalando micromamba ${MICROMAMBA_VERSION} a partir de cache local..."
    cp "$LOCAL_MAMBA" "$archive"
else
    echo "  [INFO] Baixando micromamba ${MICROMAMBA_VERSION}..."
    curl --fail --location --silent --show-error --output "$archive" "$MICROMAMBA_URL"
fi
got="$(sha256sum "$archive" | awk '{print $1}')"
if [[ "$got" != "$MICROMAMBA_SHA256" ]]; then
    echo "[ERRO] Hash do micromamba ${MICROMAMBA_VERSION} não confere: $archive" >&2
    echo "esperado ${MICROMAMBA_SHA256}" >&2
    echo "obtido   ${got}" >&2
    rm -rf "$tmp"
    exit 2
fi
tar -xjf "$archive" -C "$tmp" bin/micromamba
install -m 0755 "$tmp/bin/micromamba" "$MICRO"
rm -rf "$tmp"

export MAMBA_ROOT_PREFIX="$MAMBA_ROOT"
unset CONDA_PREFIX 2>/dev/null || true
unset CONDA_DEFAULT_ENV 2>/dev/null || true
unset CONDA_SHLVL 2>/dev/null || true

echo "[INFO] Criando/atualizando ambiente bioconda a partir de environment.yml..."
bash "$INSTALL_DIR/bundle/install_environment.sh" "$MICRO" "$ENV_DIR"

# 8. Configurar script de desinstalacao e permissoes
echo "[INFO] Configurando script de desinstalacao..."
cp "$INSTALL_DIR/uninstall_linux.sh" "$INSTALL_DIR/uninstall.sh"
chmod +x "$INSTALL_DIR/uninstall.sh"
rm -f "$INSTALL_DIR/uninstall_linux.sh"

# Ajustar permissoes de execucao
chmod +x "$INSTALL_DIR/run_linux.sh"
chmod +x "$INSTALL_DIR/scripts"/*.sh 2>/dev/null || true
chmod +x "$INSTALL_DIR/scripts"/*.py 2>/dev/null || true

# Configurar propriedade da instalacao para o usuario real.
# O Gene-In possui configuracoes locais editaveis (ex.: config/picornavirus.env).
chown -R "$REAL_USER:$REAL_USER" "$INSTALL_DIR"
chmod -R u+rwX,go+rX "$INSTALL_DIR"

echo ""
echo "====================================================================="
echo "  [OK] Instalacao do Gene-In concluida com sucesso!"
echo "====================================================================="
echo ""
echo "  Para iniciar o painel do Gene-In, execute:"
echo "    $INSTALL_DIR/run_linux.sh"
echo ""
echo "  Acesse o dashboard em: http://localhost:8000"
echo "  Sua pasta de dados locais esta em: $USER_DATA_DIR"
echo "====================================================================="
echo ""
