"""A run stops when its terminal closes (SIGHUP) or when the bundle wrapper dies."""
import os
import signal
import subprocess
import sys
import textwrap
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCRIPT = textwrap.dedent('''
    import os, sys
    sys.path.insert(0, os.path.join(sys.argv[1], "src"))
    from genein.pipeline.sample import BatchCancelled, ProcessRunner
    runner = ProcessRunner(dict(os.environ))
    with runner.signals():
        try:
            runner.run(["sleep", "60"])
        except BatchCancelled:
            print("CANCELLED", flush=True)
            sys.exit(130)
    print("FINISHED", flush=True)
''')


def start(env_extra=None):
    env = {**os.environ, **(env_extra or {})}
    return subprocess.Popen([sys.executable, "-c", SCRIPT, ROOT], env=env, stdout=subprocess.PIPE, text=True)


@pytest.mark.skipif(os.name != "posix", reason="POSIX signals")
def test_sighup_cancels_and_stops_the_child_group():
    process = start()
    time.sleep(1)
    process.send_signal(signal.SIGHUP)
    out, _ = process.communicate(timeout=20)
    assert process.returncode == 130
    assert "CANCELLED" in out


@pytest.mark.skipif(os.name != "posix", reason="POSIX signals")
def test_wrapper_disappearing_cancels_the_run():
    wrapper = subprocess.Popen(["sleep", "1"])
    process = start({"GENEIN_WRAPPER_PID": str(wrapper.pid)})
    wrapper.wait()
    out, _ = process.communicate(timeout=30)
    assert process.returncode == 130
    assert "CANCELLED" in out
