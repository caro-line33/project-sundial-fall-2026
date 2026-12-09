import os
import queue
import posixpath
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from hardware_config import CONFIG, load


class ControllerWorker(QThread):
    """Runs motor_controller.py on the Raspberry Pi over SSH."""
    line = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(self, host, port, user, password, path):
        super().__init__()
        self.args = (host, port, user, password, path)
        self.commands = queue.Queue()
        self.stopping = threading.Event()

    def send(self, cmd):
        self.commands.put(cmd)

    def request_stop(self):
        self.stopping.set()

    def run(self):
        try:
            import paramiko  # only needed for a real Pi
        except ImportError:
            self.error.emit("Paramiko is not installed. Install it with: pip install paramiko")
            return
        ssh = paramiko.SSHClient()
        ssh.load_system_host_keys()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        channel = None
        try:
            host, port, user, password, path = self.args
            ssh.connect(host, port=port, username=user, password=password, timeout=8, auth_timeout=8, banner_timeout=8)
            load()  # validate the local file first; refuse to upload anything invalid
            local_bytes = Path(CONFIG).read_bytes()
            if not local_bytes.strip():
                raise RuntimeError(f'Local hardware config is empty: {CONFIG}')
            with ssh.open_sftp() as sftp:
                if not posixpath.isabs(path):
                    path = posixpath.join(sftp.normalize('.'), path)
                try:
                    sftp.stat(path)
                except IOError:
                    raise RuntimeError(f'Controller script not found on the Pi: {path}')
                remote_config = posixpath.join(posixpath.dirname(path), 'hardware_config.json')
                tmp = remote_config + '.tmp'
                # Write to a temp file and rename, so the controller can never read a half-written or empty config
                with sftp.open(tmp, 'wb') as f:
                    f.write(local_bytes)
                try:
                    sftp.posix_rename(tmp, remote_config)
                except IOError:
                    try:
                        sftp.remove(remote_config)
                    except IOError:
                        pass
                    sftp.rename(tmp, remote_config)
                with sftp.open(remote_config, 'rb') as f:
                    uploaded = f.read()
                if uploaded != local_bytes:
                    raise RuntimeError(f'Hardware config upload to {remote_config} did not verify')
            self.line.emit(f'Uploaded hardware config to {remote_config}')
            transport = ssh.get_transport()
            transport.set_keepalive(5)
            channel = transport.open_session(timeout=8)
            channel.set_combine_stderr(True)
            channel.settimeout(2)
            channel.exec_command('python3 -u ' + shlex.quote(path) + ' ' + shlex.quote(remote_config))
            buf = b''
            last = time.monotonic()
            ready = False
            started = last
            while not self.stopping.is_set():
                if channel.recv_ready():
                    data = channel.recv(65536)
                    if not data:
                        break
                    buf += data
                    while b'\n' in buf:
                        line, buf = buf.split(b'\n', 1)
                        msg = line.decode(errors='replace').strip()
                        if msg == 'READY':
                            ready = True
                        self.line.emit(msg)
                if channel.exit_status_ready() and not channel.recv_ready():
                    break
                if not ready and time.monotonic() - started > 15:
                    raise RuntimeError('Controller did not become ready')
                if ready:
                    try:
                        while True:
                            channel.sendall((self.commands.get_nowait() + '\n').encode())
                    except queue.Empty:
                        pass
                    if time.monotonic() - last > 0.5:
                        channel.sendall(b'STATUS\n')
                        last = time.monotonic()
                time.sleep(.02)
        except Exception as exc:
            self.error.emit(str(exc))
        finally:
            if channel is not None:
                try:
                    channel.sendall(b'STOP ALL\nQUIT\n')
                except Exception:
                    pass
                channel.close()
            ssh.close()


class SimulatedControllerWorker(QThread):
    """Same interface as ControllerWorker, but runs the controller locally
    against the simulated fixture in sim_rig.py. Nothing leaves this computer."""
    line = pyqtSignal(str)
    error = pyqtSignal(str)

    STATUS_INTERVAL = 0.1  # poll faster than over SSH so the board animates smoothly

    def __init__(self, speed=3.0):
        super().__init__()
        self.speed = speed
        self.commands = queue.Queue()
        self.stopping = threading.Event()

    def send(self, cmd):
        self.commands.put(cmd)

    def request_stop(self):
        self.stopping.set()

    def run(self):
        proc = None
        try:
            load()  # same validation as the real path
            script = Path(__file__).resolve().with_name('sim_rig.py')
            env = dict(os.environ, SUNDIAL_SIM_SPEED=str(self.speed), PYTHONUNBUFFERED='1')
            proc = subprocess.Popen(
                [sys.executable, '-u', str(script), str(CONFIG)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, env=env, cwd=str(script.parent),
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            lines = queue.Queue()

            def reader():
                for raw in proc.stdout:
                    lines.put(raw.strip())
                lines.put(None)

            threading.Thread(target=reader, daemon=True).start()
            ready = False
            started = last = time.monotonic()
            while not self.stopping.is_set():
                try:
                    while True:
                        msg = lines.get_nowait()
                        if msg is None:
                            return
                        if msg == 'READY':
                            ready = True
                        self.line.emit(msg)
                except queue.Empty:
                    pass
                if not ready and time.monotonic() - started > 15:
                    raise RuntimeError('Simulated controller did not become ready')
                if ready:
                    try:
                        while True:
                            proc.stdin.write(self.commands.get_nowait() + '\n')
                    except queue.Empty:
                        pass
                    if time.monotonic() - last > self.STATUS_INTERVAL:
                        proc.stdin.write('STATUS\n')
                        last = time.monotonic()
                    proc.stdin.flush()
                time.sleep(.02)
        except Exception as exc:
            self.error.emit(str(exc))
        finally:
            if proc is not None:
                try:
                    proc.stdin.write('STOP ALL\nQUIT\n')
                    proc.stdin.flush()
                    proc.wait(timeout=3)
                except Exception:
                    proc.kill()
