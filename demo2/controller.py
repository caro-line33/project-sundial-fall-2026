import sys
import os
import time
import queue
import threading
import paramiko
from PyQt6.QtCore import QThread, pyqtSignal, QTimer
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QLabel, QPushButton, QGroupBox,
                             QTextEdit, QComboBox, QSpinBox)

HOST = '35.9.42.197'
USERNAME = 'ece489'
PASSWORD = os.environ.get('SUNDIAL_SSH_PASSWORD')
REMOTE_SCRIPT = '/home/ece489/ece480fall2026/demo2/motor_controller.py'

class SSHWorker(QThread):
    received = pyqtSignal(str)
    connection_changed = pyqtSignal(bool)

    def __init__(self):
        super().__init__()
        self.commands = queue.Queue()
        self.closing = threading.Event()

    def send(self, command):
        if not self.closing.is_set():
            self.commands.put(command)

    def stop(self):
        self.closing.set()

    def run(self):
        ssh = paramiko.SSHClient()
        ssh.load_system_host_keys()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            ssh.connect(HOST, username=USERNAME, password='Sundial', port=22,
                        timeout=8, auth_timeout=8, banner_timeout=8)
            stdin, stdout, stderr = ssh.exec_command(f'python3 -u {REMOTE_SCRIPT}')
            channel = stdout.channel
            channel.settimeout(1)
            pending = ''
            deadline = None
            confirmed = False
            while True:
                if self.closing.is_set():
                    if deadline is None:
                        stdin.write('STOP ALL\nQUIT\n')
                        stdin.flush()
                        channel.shutdown_write()
                        deadline = time.monotonic() + 3
                else:
                    for _ in range(32):
                        if self.closing.is_set():
                            break
                        try:
                            command = self.commands.get_nowait()
                        except queue.Empty:
                            break
                        stdin.write(command + '\n')
                        stdin.flush()
                while channel.recv_ready():
                    pending += channel.recv(4096).decode('utf-8', errors='replace')
                    while '\n' in pending:
                        line, pending = pending.split('\n',1)
                        line = line.rstrip('\r')
                        if line == 'READY' and not self.closing.is_set():
                            self.connection_changed.emit(True)
                        if line == 'SHUTDOWN_COMPLETE':
                            confirmed = True
                        self.received.emit(line)
                if channel.recv_stderr_ready():
                    self.received.emit('STDERR: ' + channel.recv_stderr(4096).decode('utf-8', errors='replace'))
                if channel.exit_status_ready() and not channel.recv_ready():
                    if pending.strip():
                        self.received.emit(pending.strip())
                    break
                if deadline is not None and time.monotonic() >= deadline:
                    break
                self.msleep(20)
            if self.closing.is_set() and not confirmed:
                self.received.emit('WARNING: Pi shutdown was not confirmed.')
        except Exception as exc:
            self.received.emit(f'SSH ERROR: {exc}')
        finally:
            ssh.close()
            self.connection_changed.emit(False)

class ControlWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Project Sundial Motor Control')
        self.resize(650,750)
        self.connected = False
        self.closing = False
        self.controls = []
        self.labels = {}
        self.zero_buttons = {}
        self.worker = SSHWorker()
        self.worker.received.connect(self.handle_message)
        self.worker.connection_changed.connect(self.set_connected)
        self.worker.finished.connect(self.worker_finished)
        self.status_timer = QTimer(self)
        self.status_timer.timeout.connect(lambda: self.send('STATUS'))
        self.setup_ui()
        self.worker.start()

    def setup_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        self.connection_label = QLabel('Connecting...')
        layout.addWidget(self.connection_label)
        for motor,name in [('23','NEMA 23 — Linear'),('17','NEMA 17 — Rotary')]:
            group = QGroupBox(name)
            inner = QVBoxLayout(group)
            manual = QHBoxLayout()
            for label,direction in [('Forward / CW','FORWARD'),('Backward / CCW','BACKWARD')]:
                button = QPushButton(label + ' (hold)')
                button.pressed.connect(lambda m=motor,d=direction: self.send(f'MOVE {m} {d}'))
                button.released.connect(lambda m=motor: self.send(f'STOP {m}'))
                manual.addWidget(button)
                self.controls.append(button)
            inner.addLayout(manual)
            fixed = QHBoxLayout()
            direction_box = QComboBox()
            direction_box.addItems(['FORWARD','BACKWARD'])
            count = QSpinBox()
            count.setRange(1,1_000_000)
            count.setValue(100)
            go = QPushButton('Move steps')
            go.clicked.connect(lambda checked=False,m=motor,d=direction_box,n=count: self.send(f'MOVE {m} {d.currentText()} {n.value()}'))
            stop = QPushButton('STOP')
            stop.clicked.connect(lambda checked=False,m=motor: self.send(f'STOP {m}'))
            for widget in (direction_box,count,go,stop):
                fixed.addWidget(widget)
                self.controls.append(widget)
            inner.addLayout(fixed)
            position_row = QHBoxLayout()
            label = QLabel('Position: Unknown')
            label.setStyleSheet('font-size: 16px; font-weight: bold;')
            self.labels[f'POSITION{motor}'] = label
            zero = QPushButton('Zero Position')
            zero.clicked.connect(lambda checked=False,m=motor: self.send(f'ZERO {m}'))
            self.zero_buttons[motor] = zero
            self.controls.append(zero)
            position_row.addWidget(label)
            position_row.addStretch()
            position_row.addWidget(zero)
            inner.addLayout(position_row)
            layout.addWidget(group)
        stop_all = QPushButton('STOP ALL')
        stop_all.clicked.connect(lambda: self.send('STOP ALL'))
        layout.addWidget(stop_all)
        self.controls.append(stop_all)
        status = QGroupBox('Sensors / Status')
        status_layout = QVBoxLayout(status)
        for key in ('SENSOR7','SENSOR8','HOME','DUT_ALIGNED','FORWARD_LIMIT','BACKWARD_LIMIT','MOVING17','MOVING23','REMAINING17','REMAINING23'):
            label = QLabel(f'{key}: Unknown')
            self.labels[key] = label
            status_layout.addWidget(label)
        layout.addWidget(status)
        refresh = QPushButton('Refresh status')
        refresh.clicked.connect(lambda: self.send('STATUS'))
        layout.addWidget(refresh)
        self.controls.append(refresh)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(self.log)
        self.set_connected(False)
        self.connection_label.setText('Connecting...')

    def set_connected(self, connected):
        self.connected = connected and not self.closing
        self.connection_label.setText('Connected' if self.connected else 'Disconnected')
        for control in self.controls:
            control.setEnabled(self.connected)
        for button in self.zero_buttons.values():
            button.setEnabled(False)
        if self.connected:
            self.send('STATUS')
            self.status_timer.start(200)
        else:
            self.status_timer.stop()
            for key,label in self.labels.items():
                label.setText('Position: Unknown' if key.startswith('POSITION') else f'{key}: Unknown')

    def send(self, command):
        if self.connected and not self.closing:
            self.worker.send(command)
            if command != 'STATUS':
                self.log.append('PC: ' + command)

    def handle_message(self, message):
        if not message.startswith('STATUS '):
            self.log.append('PI: ' + message)
            return
        if not self.connected:
            return
        values = dict(item.split('=',1) for item in message.split()[1:] if '=' in item)
        for key,value in values.items():
            if key in self.labels and not key.startswith('POSITION'):
                self.labels[key].setText(f'{key}: {value}')
        for motor in ('17','23'):
            key = f'POSITION{motor}'
            try:
                steps = int(values[key])
            except (KeyError,ValueError):
                self.labels[key].setText('Position: Unknown')
                self.zero_buttons[motor].setEnabled(False)
            else:
                self.labels[key].setText(f'Position: {steps:,} steps')
                self.zero_buttons[motor].setEnabled(values.get(f'MOVING{motor}','').lower() == 'false')
        if not hasattr(self,'first_status'):
            self.first_status = True
            self.log.append('PI: ' + message)
            if not all(k in values for k in ('POSITION17','POSITION23')):
                self.log.append('ERROR: Remote controller is missing position fields. Check the deployed file.')

    def worker_finished(self):
        if self.closing:
            self.close()

    def closeEvent(self,event):
        if self.worker.isRunning():
            self.closing = True
            self.set_connected(False)
            self.worker.stop()
            event.ignore()
        else:
            event.accept()

if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = ControlWindow()
    window.show()
    sys.exit(app.exec())
