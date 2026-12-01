# SPDX-License-Identifier: GPL-3.0-or-later
"""
Gene-In Dashboard Server Launcher Module
Inicialização do servidor HTTP multithreaded e tratamento de argumentos CLI.
"""

import argparse
import errno
import logging
import os
import shutil
import sys
import subprocess
from http.server import ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "evidence"))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "pipeline"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from dashboard.config import (
    get_config_env_path,
    parse_env_file, is_loopback_host,
)
from dashboard import session
from dashboard.handler import DashboardHandler, ensure_dashboard_logging, logger


def _ensure_config_env():
    """Bootstrap the user config file. Read the config module at call time."""
    from dashboard import config as dashboard_config
    if dashboard_config.ensure_user_config_env():
        logger.info("Configuração gravada fora da fonte: %s", dashboard_config.CONFIG_ENV_PRIMARY)
    elif not dashboard_config.CONFIG_ENV_EXAMPLE.exists() and not dashboard_config.get_config_env_path().is_file():
        logger.warning(
            "picornavirus.env não encontrado e nenhum .example disponível; "
            "usando config.env como fallback."
        )


PORT_ATTEMPTS = 20


def _windows_listener_ports():
    """WSL can bind a port already occupied on the Windows browser host."""
    if not (os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP")):
        return set()
    powershell = shutil.which("powershell.exe")
    if not powershell:
        candidate = Path("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
        powershell = str(candidate) if candidate.is_file() else None
    if powershell:
        try:
            result = subprocess.run(
                [powershell, "-NoProfile", "-NonInteractive", "-Command",
                 "[System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties()"
                 ".GetActiveTcpListeners() | ForEach-Object { $_.Port }"],
                capture_output=True, text=True, timeout=10, check=True,
            )
            return {int(line.strip()) for line in result.stdout.splitlines() if line.strip()}
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    print("[AVISO] Não foi possível verificar portas no Windows; verificando somente o WSL.", flush=True)
    return set()


def _bind_server(host, port, strict_port=False):
    windows_ports = _windows_listener_ports()
    attempts = 1 if strict_port else PORT_ATTEMPTS
    last_port = min(65535, port + attempts - 1)
    retry_errors = {errno.EADDRINUSE, errno.EACCES, errno.EPERM, 10048, 10013}
    for candidate in range(port, last_port + 1):
        if candidate in windows_ports:
            reason = "ocupada no Windows"
        else:
            try:
                return ThreadingHTTPServer((host, candidate), DashboardHandler)
            except OSError as exc:
                if exc.errno not in retry_errors and getattr(exc, "winerror", None) not in retry_errors:
                    raise
                reason = "ocupada ou sem permissão de uso"
        print(f"[AVISO] Porta {candidate} {reason}.", flush=True)
    print(f"[ERRO] Nenhuma porta disponível entre {port} e {last_port}. "
          "Escolha outra com --port (ou make ux PORT=8765).", flush=True)
    raise SystemExit(1)


def run_server(args_list=None):
    config_defaults = parse_env_file(get_config_env_path())
    default_host = os.environ.get("BIND_HOST") or config_defaults.get("BIND_HOST") or "127.0.0.1"
    try:
        default_port = int(os.environ.get("PORT") or config_defaults.get("PORT") or "8000")
    except ValueError:
        default_port = 8000

    parser = argparse.ArgumentParser(description="Painel local do Gene-In")
    parser.add_argument(
        "--host", default=default_host,
        help="Endereço de escuta. Padrão vem de BIND_HOST no config. "
             "Somente localhost e endereços loopback são aceitos."
    )
    parser.add_argument("--port", default=default_port, type=int)
    parser.add_argument("--ready-file", help="Arquivo novo que recebe a URL efetivamente aberta pelo servidor.")
    parser.add_argument(
        "--strict-port", action="store_true",
        help="Usar somente a porta solicitada, sem tentar as próximas 19 portas.",
    )
    args = parser.parse_args(args_list)

    if not is_loopback_host(args.host):
        print("[ERRO] O dashboard aceita somente enderecos loopback (127.0.0.1/localhost).")
        print("       A exposicao na rede exige uma modalidade autenticada futura.")
        raise SystemExit(2)
    if not 1 <= args.port <= 65535:
        print("[ERRO] A porta deve estar entre 1 e 65535.")
        raise SystemExit(2)

    ensure_dashboard_logging()
    _ensure_config_env()

    ThreadingHTTPServer.allow_reuse_address = True
    server = _bind_server(args.host, args.port, args.strict_port)
    server.dashboard_token = session.new_token()
    actual_port = server.server_address[1]
    if actual_port != args.port:
        print(f"[INFO] Porta solicitada: {args.port}; porta escolhida: {actual_port}.", flush=True)
    url_host = "127.0.0.1" if args.host in ("localhost", "0:0:0:0:0:0:0:1", "::1") else args.host
    session_url = f"http://{url_host}:{actual_port}/?{session.TOKEN_PARAMETER}={server.dashboard_token}"
    print("Painel ativo. Abra este endereço no navegador (ele vale só para esta sessão):", flush=True)
    print(f"  {session_url}", flush=True)
    ready_file = Path(args.ready_file) if args.ready_file else None
    if ready_file:
        ready_file.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation prevents a stale launcher receipt from being reused, and mode
        # 0600 keeps the session token away from other users of the machine.
        try:
            fd = os.open(ready_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as receipt:
                receipt.write(session_url + "\n")
        except OSError:
            server.server_close()
            raise
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando painel...")
    finally:
        server.server_close()
