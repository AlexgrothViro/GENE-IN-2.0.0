# SPDX-License-Identifier: GPL-3.0-or-later
"""The panel stores picornavirus.env outside the source tree."""
import os
import sys
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def test_shell_and_python_choose_the_same_user_file(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.delenv("GENEIN_CONFIG_FILE", raising=False)
    monkeypatch.setenv("GENEIN_WORK_ROOT", str(work))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    from genein.paths import user_config_env_path
    result = subprocess.run(
        ["bash", "-c", 'source "$1"; genein_user_config_file', "test",
         str(ROOT / "scripts/lib/genein_config_path.sh")],
        env=os.environ.copy(), text=True, capture_output=True, check=True,
    )
    assert result.stdout.strip() == str(user_config_env_path())


def _resolve_shell(env):
    helper = str(ROOT / "scripts/lib/genein_config_path.sh")
    return subprocess.run(
        ["bash", "-c", 'source "$1"; genein_resolve_config_file', "test", helper],
        env=env, text=True, capture_output=True, check=False,
    )


def test_shell_prefers_the_user_file_and_otherwise_keeps_the_checkout_copy(tmp_path):
    repo = tmp_path / "repo"
    (repo / "config").mkdir(parents=True)
    (repo / "config/picornavirus.env").write_text("THREADS=6\n", encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    env = os.environ.copy()
    env.update(REPO_ROOT=str(repo), GENEIN_WORK_ROOT=str(work), HOME=str(home))
    env.pop("GENEIN_CONFIG_FILE", None)
    checkout = _resolve_shell(env)
    assert checkout.returncode == 0, checkout.stderr
    assert checkout.stdout.strip() == str(repo / "config/picornavirus.env")
    user = work / "config"
    user.mkdir()
    (user / "picornavirus.env").write_text("THREADS=3\n", encoding="utf-8")
    (user / "picornavirus.env").chmod(0o644)
    chosen = _resolve_shell(env)
    assert chosen.returncode == 0, chosen.stderr
    assert chosen.stdout.strip() == str(user / "picornavirus.env")


def test_home_config_wins_over_the_source_when_the_work_file_is_missing(tmp_path):
    repo = tmp_path / "repo"
    (repo / "config").mkdir(parents=True)
    (repo / "config/picornavirus.env").write_text("DB=ptv\n", encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    home = tmp_path / "home"
    home_file = home / ".gene-in" / "config" / "picornavirus.env"
    home_file.parent.mkdir(parents=True)
    home_file.write_text("DB=fmdv\n", encoding="utf-8")
    env = os.environ.copy()
    env.update(REPO_ROOT=str(repo), GENEIN_WORK_ROOT=str(work), HOME=str(home))
    env.pop("GENEIN_CONFIG_FILE", None)
    chosen = _resolve_shell(env)
    assert chosen.returncode == 0, chosen.stderr
    assert chosen.stdout.strip() == str(home_file)
    from genein.paths import resolve_config_file
    assert resolve_config_file(env, home, repo) == home_file


def test_explicit_config_file_is_exclusive_and_other_writable_work_file_is_refused(tmp_path):
    repo = tmp_path / "repo"
    (repo / "config").mkdir(parents=True)
    (repo / "config/picornavirus.env").write_text("DB=ptv\n", encoding="utf-8")
    work = tmp_path / "work"
    cfg = work / "config" / "picornavirus.env"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("DB=evg\n", encoding="utf-8")
    cfg.chmod(0o664)
    explicit = tmp_path / "explicit.env"
    explicit.write_text("DB=custom\n", encoding="utf-8")
    env = os.environ.copy()
    env.update(
        REPO_ROOT=str(repo), GENEIN_WORK_ROOT=str(work), HOME=str(tmp_path / "home"),
        GENEIN_CONFIG_FILE=str(explicit),
    )
    chosen = _resolve_shell(env)
    assert chosen.returncode == 0, chosen.stderr
    assert chosen.stdout.strip() == str(explicit)
    env.pop("GENEIN_CONFIG_FILE")
    group_write = _resolve_shell(env)
    assert group_write.returncode == 0, group_write.stderr
    assert group_write.stdout.strip() == str(cfg)
    cfg.chmod(0o606)
    refused = _resolve_shell(env)
    assert refused.returncode == 2
    assert "outros" in refused.stderr
    assert refused.stdout.strip() == ""
    from genein.paths import ConfigPermissionError, resolve_config_file
    try:
        resolve_config_file(env, tmp_path / "home", repo)
    except ConfigPermissionError as exc:
        assert "outros" in str(exc)
    else:
        raise AssertionError("config gravável por outros deveria ser recusada")


def test_umask_002_saves_mode_0600_and_the_resolver_accepts_it(tmp_path, monkeypatch):
    import stat
    import dashboard.config as config
    work = tmp_path / "work"
    work.mkdir()
    target = work / "config" / "picornavirus.env"
    monkeypatch.setattr(config, "CONFIG_ENV_PRIMARY", target)
    monkeypatch.setattr(config, "REPO_CONFIG_ENV", tmp_path / "absent-repo.env")
    monkeypatch.setattr(config, "CONFIG_ENV_LEGACY", tmp_path / "absent-legacy.env")
    monkeypatch.setenv("GENEIN_WORK_ROOT", str(work))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("GENEIN_CONFIG_FILE", raising=False)
    previous = os.umask(0o002)
    try:
        saved = config.save_config_env({"THREADS": "5"})
        assert stat.S_IMODE(target.stat().st_mode) == 0o600
        assert saved["THREADS"] == "5"
        target.chmod(0o664)
        config.save_config_env({"THREADS": "6"})
        assert stat.S_IMODE(target.stat().st_mode) == 0o600
        from genein.paths import resolve_config_file
        assert resolve_config_file(os.environ, tmp_path / "home", ROOT) == target
        env = os.environ.copy()
        env.update(REPO_ROOT=str(ROOT), GENEIN_WORK_ROOT=str(work), HOME=str(tmp_path / "home"))
        env.pop("GENEIN_CONFIG_FILE", None)
        shell = _resolve_shell(env)
        assert shell.returncode == 0, shell.stderr
        assert shell.stdout.strip() == str(target)
        copied = tmp_path / "copied" / "picornavirus.env"
        monkeypatch.setattr(config, "CONFIG_ENV_PRIMARY", copied)
        assert config.ensure_user_config_env() is True
        assert stat.S_IMODE(copied.stat().st_mode) == 0o600
    finally:
        os.umask(previous)


def test_panel_writes_the_example_outside_the_source(tmp_path, monkeypatch):
    import dashboard.config as config
    from dashboard.server import _ensure_config_env
    source_file = ROOT / "config" / "picornavirus.env"
    before = source_file.exists()
    target = tmp_path / "home" / ".gene-in" / "config" / "picornavirus.env"
    monkeypatch.setattr(config, "CONFIG_ENV_PRIMARY", target)
    monkeypatch.setattr(config, "REPO_CONFIG_ENV", tmp_path / "absent-repo.env")
    monkeypatch.setattr(config, "CONFIG_ENV_LEGACY", tmp_path / "absent-legacy.env")
    _ensure_config_env()
    assert target.is_file()
    assert target.read_text(encoding="utf-8") == (ROOT / "config/picornavirus.env.example").read_text(encoding="utf-8")
    assert source_file.exists() is before
    assert config.ensure_user_config_env() is False


def test_save_copies_an_existing_source_config_without_rewriting_it(tmp_path, monkeypatch):
    import dashboard.config as config
    repo = tmp_path / "picornavirus.env"
    repo.write_text("THREADS=7\n# keep\n", encoding="utf-8")
    user = tmp_path / "user" / "picornavirus.env"
    monkeypatch.setattr(config, "REPO_CONFIG_ENV", repo)
    monkeypatch.setattr(config, "CONFIG_ENV_LEGACY", tmp_path / "missing.env")
    monkeypatch.setattr(config, "CONFIG_ENV_PRIMARY", user)
    saved = config.save_config_env({"THREADS": "9"})
    assert repo.read_text(encoding="utf-8") == "THREADS=7\n# keep\n"
    text = user.read_text(encoding="utf-8")
    assert "THREADS=9" in text
    assert "# keep" in text
    assert saved["THREADS"] == "9"


def test_dashboard_job_keeps_the_user_config_when_the_work_root_becomes_per_run(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    (work / "config").mkdir()
    (work / "config/picornavirus.env").write_text("THREADS=4\n", encoding="utf-8")
    monkeypatch.setenv("GENEIN_WORK_ROOT", str(work))
    monkeypatch.delenv("GENEIN_CONFIG_FILE", raising=False)
    from scripts.dashboard.jobs import build_command
    _cmd, env = build_command(
        "evidence_pipeline",
        {"sample": "SAMPLE", "db": "ptv", "assembler": "consensus",
         "host_filter_mode": "none", "run_id": "first-run-00001"},
    )
    assert env["GENEIN_CONFIG_FILE"] == str(work / "config" / "picornavirus.env")
    assert Path(env["GENEIN_WORK_ROOT"]) != work


def test_shell_and_python_choose_the_same_log_directory(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.delenv("GENEIN_WORK_ROOT", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    from genein.paths import user_log_dir
    result = subprocess.run(
        ["bash", "-c", 'source "$1"; genein_user_log_dir', "test",
         str(ROOT / "scripts/lib/genein_config_path.sh")],
        env=os.environ.copy(), text=True, capture_output=True, check=True,
    )
    assert result.stdout.strip() == str(user_log_dir())
    assert result.stdout.strip() == str(tmp_path / "home" / ".gene-in" / "logs")
    monkeypatch.setenv("GENEIN_WORK_ROOT", str(work))
    result = subprocess.run(
        ["bash", "-c", 'source "$1"; genein_user_log_dir', "test",
         str(ROOT / "scripts/lib/genein_config_path.sh")],
        env=os.environ.copy(), text=True, capture_output=True, check=True,
    )
    assert result.stdout.strip() == str(work / "logs")
    assert result.stdout.strip() == str(user_log_dir())


def test_check_env_records_versions_outside_the_source():
    text = (ROOT / "scripts/ops/check_env.sh").read_text(encoding="utf-8")
    assert 'VERSIONS_DIR="$(genein_user_log_dir)"' in text
    assert 'VERSIONS_DIR="logs"' not in text


def test_dashboard_import_does_not_create_logs_in_the_source(tmp_path):
    env = os.environ.copy()
    env.pop("GENEIN_WORK_ROOT", None)
    env["HOME"] = str(tmp_path / "home")
    env["GENEIN_SOURCE"] = str(ROOT)
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT), str(ROOT / "src"), str(ROOT / "scripts")])
    code = r"""
import os
from pathlib import Path
root = Path(os.environ["GENEIN_SOURCE"])
home = Path(os.environ["HOME"])
logs = root / "logs"
before = sorted(path.relative_to(logs).as_posix() for path in logs.rglob("*")) if logs.exists() else None
import dashboard.handler
import dashboard.config as config
expected = home / ".gene-in" / "logs"
assert config.LOG_DIR == expected, config.LOG_DIR
assert not expected.exists()
after = sorted(path.relative_to(logs).as_posix() for path in logs.rglob("*")) if logs.exists() else None
assert before == after
"""
    result = subprocess.run([sys.executable, "-c", code], env=env, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
