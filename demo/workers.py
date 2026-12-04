import queue
import posixpath
from hardware_config import CONFIG, load
import shlex
import time
import threading
import paramiko
from PyQt6.QtCore import QThread, pyqtSignal

class ControllerWorker(QThread):
    line=pyqtSignal(str)
    error=pyqtSignal(str)
    def __init__(self,host,port,user,password,path):
        super().__init__()
        self.args=(host,port,user,password,path)
        self.commands=queue.Queue()
        self.stopping=threading.Event()
    def send(self,cmd):
        self.commands.put(cmd)
    def request_stop(self):
        self.stopping.set()
    def run(self):
        ssh=paramiko.SSHClient()
        ssh.load_system_host_keys()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        channel=None
        try:
            host,port,user,password,path=self.args
            ssh.connect(host,port=port,username=user,password=password,timeout=8,auth_timeout=8,banner_timeout=8)
            load()
            remote_config=posixpath.join(posixpath.dirname(path), "hardware_config.json")
            with ssh.open_sftp() as sftp:
                sftp.put(str(CONFIG), remote_config)
            transport=ssh.get_transport(); transport.set_keepalive(5)
            channel=transport.open_session(timeout=8)
            channel.set_combine_stderr(True)
            channel.settimeout(2)
            channel.exec_command('python3 -u '+shlex.quote(path))
            buf=b''; last=time.monotonic(); ready=False; started=last
            while not self.stopping.is_set():
                if channel.recv_ready():
                    data=channel.recv(65536)
                    if not data: break
                    buf+=data
                    while b'\n' in buf:
                        line,buf=buf.split(b'\n',1)
                        msg=line.decode(errors='replace').strip()
                        if msg=='READY': ready=True
                        self.line.emit(msg)
                if channel.exit_status_ready() and not channel.recv_ready(): break
                if not ready and time.monotonic()-started>15: raise RuntimeError('Controller did not become ready')
                if ready:
                    try:
                        while True: channel.sendall((self.commands.get_nowait()+'\n').encode())
                    except queue.Empty: pass
                    if time.monotonic()-last>0.5:
                        channel.sendall(b'STATUS\n'); last=time.monotonic()
                time.sleep(.02)
        except Exception as exc: self.error.emit(str(exc))
        finally:
            if channel is not None:
                try: channel.sendall(b'STOP ALL\nQUIT\n')
                except Exception: pass
                channel.close()
            ssh.close()
