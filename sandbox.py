"""Bounded Linux subprocesses. No automatic unsandboxed fallback."""
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
from tempfile import TemporaryFile


class SandboxError(RuntimeError):
    pass


def base_command(*, online=False):
    executable = shutil.which('bwrap')
    if not executable:
        raise SandboxError('bubblewrap required; use a disposable Linux runner with bwrap')
    # Only the system runtime is exposed, not the host home, workspace, /run,
    # environment or credential-bearing sockets. The offline grader has no net.
    command = [executable, '--unshare-all', '--unshare-user', '--die-with-parent', '--new-session',
               '--disable-userns', '--cap-drop', 'ALL']
    if online:
        command += ['--share-net']
    return command + ['--ro-bind', '/usr', '/usr', '--symlink', 'usr/lib', '/lib',
                      '--symlink', 'usr/lib64', '/lib64', '--symlink', 'usr/bin', '/bin',
                      '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp',
                      '--dir', '/tmp/home', '--setenv', 'HOME', '/tmp/home',
                      '--setenv', 'PATH', '/usr/bin:/bin']


def execute(command, timeout, *, env=None, output_limit=2 * 1024**2, memory_limit=512 * 1024**2):
    """Capture bounded output; terminate the sandbox on a wall-time limit."""
    def limits():
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_FSIZE, (output_limit, output_limit))
        if memory_limit is not None:
            resource.setrlimit(resource.RLIMIT_AS, (memory_limit, memory_limit))

    with TemporaryFile() as stdout, TemporaryFile() as stderr:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                   env={} if env is None else env, start_new_session=True, preexec_fn=limits)
        try:
            code = process.wait(timeout=timeout)
        except BaseException:
            # Timeout or operator interruption must not leave a running trial.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise
        stdout.seek(0)
        stderr.seek(0)
        return subprocess.CompletedProcess([], code, stdout.read(output_limit), stderr.read(output_limit))


def check_command(workspace, checks, check_main, name):
    return base_command() + ['--ro-bind', str(workspace), '/work',
                             '--ro-bind', str(checks), '/judge/checks.py',
                             '--ro-bind', str(check_main), '/judge/check_main.py',
                             '--chdir', '/work', '/usr/bin/python3', '-I', '-B', '-S',
                             '/judge/check_main.py', '/judge/checks.py', name]


def probe():
    command = base_command() + ['--chdir', '/tmp', '/usr/bin/python3', '-I', '-B', '-S', '-c',
                               'import os; assert not os.path.exists("/home"); '
                               'assert not os.path.exists("/run"); '
                               'assert set(os.environ) <= {"HOME", "PATH", "PWD", "LC_CTYPE"}; '
                               'print(os.readlink("/proc/self/ns/net"))']
    result = execute(command, 8)
    namespace = result.stdout.decode().strip()
    if result.returncode or not namespace.startswith('net:[') or namespace == os.readlink('/proc/self/ns/net'):
        raise SandboxError('offline sandbox probe failed; install working bwrap in a disposable Linux runner')
