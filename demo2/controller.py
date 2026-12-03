import sys
import threading
import queue
import paramiko

from PyQt6.QtCore import QThread, pyqtSignal, QTimer
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QGroupBox,
    QTextEdit,
    QComboBox,
    QSpinBox
)

HOST = '35.12.214.74'
USERNAME = 'ece489'
PASSWORD = 'Sundial'
REMOTE_SCRIPT = '/home/ece489/ece480fall2026/demo2/motor_controller.py'


# ==========================================
# SSH WORKER
# ==========================================

class SSHWorker(QThread):

    received = pyqtSignal(str)
    connection_changed = pyqtSignal(bool)

    def __init__(self):
        super().__init__()

        self.commands = queue.Queue()
        self.closing = threading.Event()
        self.ssh = None

    def send(self, command):
        if not self.closing.is_set():
            self.commands.put(command)

    def stop(self):
        if not self.closing.is_set():
            self.closing.set()
            self.commands.put('STOP ALL')
            self.commands.put('QUIT')

    def run(self):
        ssh = paramiko.SSHClient()
        self.ssh = ssh

        ssh.set_missing_host_key_policy(
            paramiko.AutoAddPolicy()
        )

        try:
            ssh.connect(
                HOST,
                username=USERNAME,
                password=PASSWORD,
                port=22,
                timeout=8,
                auth_timeout=8
            )

            stdin, stdout, stderr = ssh.exec_command(
                f'python3 -u {REMOTE_SCRIPT}'
            )

            channel = stdout.channel

            self.connection_changed.emit(True)
            self.received.emit('CONNECTED')

            channel.settimeout(0.1)

            pending = ''

            while True:

                # Send queued commands to Raspberry Pi
                try:
                    while True:
                        command = self.commands.get_nowait()
                        stdin.write(command + '\n')
                        stdin.flush()

                except queue.Empty:
                    pass

                # Receive messages from Raspberry Pi
                if channel.recv_ready():
                    data = channel.recv(4096).decode(
                        'utf-8',
                        errors='replace'
                    )

                    pending += data

                    while '\n' in pending:
                        line, pending = pending.split('\n', 1)
                        self.received.emit(line.rstrip('\r'))

                # Receive errors
                if channel.recv_stderr_ready():
                    error = channel.recv_stderr(4096).decode(
                        'utf-8',
                        errors='replace'
                    )

                    self.received.emit(
                        'STDERR: ' + error.strip()
                    )

                # Remote program has exited
                if channel.exit_status_ready():
                    if pending.strip():
                        self.received.emit(pending.strip())
                    break

                # Close connection
                if self.closing.is_set() and self.commands.empty():
                    channel.shutdown_write()
                    break

                self.msleep(20)

        except Exception as exc:
            self.received.emit(f'SSH ERROR: {exc}')

        finally:
            ssh.close()
            self.connection_changed.emit(False)


# ==========================================
# MAIN GUI
# ==========================================

class ControlWindow(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle('Project Sundial Motor Control')
        self.resize(650, 750)

        # SSH worker
        self.worker = SSHWorker()

        self.worker.received.connect(
            self.handle_message
        )

        self.worker.connection_changed.connect(
            self.set_connected
        )

        # GUI state
        self.connected = False
        self.controls = []
        self.labels = {}
        self.zero_buttons = {}

        # Automatic status refresh
        self.status_timer = QTimer(self)

        self.status_timer.timeout.connect(
            lambda: self.send('STATUS')
        )

        # Create GUI
        self.setup_ui()

        # Start SSH connection
        self.worker.start()


    # ======================================
    # GUI SETUP
    # ======================================

    def setup_ui(self):

        root = QWidget()
        self.setCentralWidget(root)

        layout = QVBoxLayout(root)

        # Connection status
        self.connection_label = QLabel('Connecting...')
        layout.addWidget(self.connection_label)

        # ==================================
        # MOTOR CONTROLS
        # ==================================

        for motor, name in [
            ('23', 'NEMA 23 — Linear'),
            ('17', 'NEMA 17 — Rotary')
        ]:

            group = QGroupBox(name)
            inner = QVBoxLayout(group)

            # ------------------------------
            # Manual movement
            # ------------------------------

            manual = QHBoxLayout()

            for label, direction in [
                ('Forward / CW', 'FORWARD'),
                ('Backward / CCW', 'BACKWARD')
            ]:

                button = QPushButton(label + ' (hold)')

                button.pressed.connect(
                    lambda m=motor, d=direction:
                    self.send(f'MOVE {m} {d}')
                )

                button.released.connect(
                    lambda m=motor:
                    self.send(f'STOP {m}')
                )

                manual.addWidget(button)
                self.controls.append(button)

            inner.addLayout(manual)

            # ------------------------------
            # Fixed-step movement
            # ------------------------------

            fixed = QHBoxLayout()

            direction_box = QComboBox()

            direction_box.addItems([
                'FORWARD',
                'BACKWARD'
            ])

            count = QSpinBox()
            count.setRange(1, 1_000_000)
            count.setValue(100)

            go = QPushButton('Move steps')

            go.clicked.connect(
                lambda checked=False,
                m=motor,
                d=direction_box,
                n=count:
                self.send(
                    f'MOVE {m} {d.currentText()} {n.value()}'
                )
            )

            stop = QPushButton('STOP')

            stop.clicked.connect(
                lambda checked=False, m=motor:
                self.send(f'STOP {m}')
            )

            fixed.addWidget(direction_box)
            fixed.addWidget(count)
            fixed.addWidget(go)
            fixed.addWidget(stop)

            inner.addLayout(fixed)

            self.controls.extend([
                direction_box,
                count,
                go,
                stop
            ])

            # ------------------------------
            # Position counter
            # ------------------------------

            position_row = QHBoxLayout()

            position_label = QLabel('Position: Unknown')

            position_label.setStyleSheet(
                'font-size: 16px; font-weight: bold;'
            )

            self.labels[f'POSITION{motor}'] = position_label

            # Zero position button
            zero_button = QPushButton('Zero Position')

            zero_button.clicked.connect(
                lambda checked=False, m=motor:
                self.send(f'ZERO {m}')
            )

            self.zero_buttons[motor] = zero_button
            self.controls.append(zero_button)

            position_row.addWidget(position_label)
            position_row.addStretch()
            position_row.addWidget(zero_button)

            inner.addLayout(position_row)

            layout.addWidget(group)

        # ==================================
        # STOP ALL
        # ==================================

        stop_all = QPushButton('STOP ALL')

        stop_all.setStyleSheet(
            'font-weight: bold; padding: 8px;'
        )

        stop_all.clicked.connect(
            lambda: self.send('STOP ALL')
        )

        layout.addWidget(stop_all)
        self.controls.append(stop_all)

        # ==================================
        # SENSORS / STATUS
        # ==================================

        status = QGroupBox('Sensors / Status')
        status_layout = QVBoxLayout(status)

        for key in (
            'SENSOR7',
            'SENSOR8',
            'HOME',
            'DUT_ALIGNED',
            'FORWARD_LIMIT',
            'BACKWARD_LIMIT',
            'MOVING17',
            'MOVING23',
            'REMAINING17',
            'REMAINING23'
        ):

            label = QLabel(f'{key}: Unknown')

            self.labels[key] = label

            status_layout.addWidget(label)

        layout.addWidget(status)

        # ==================================
        # MANUAL STATUS REFRESH
        # ==================================

        refresh = QPushButton('Refresh status')

        refresh.clicked.connect(
            lambda: self.send('STATUS')
        )

        layout.addWidget(refresh)
        self.controls.append(refresh)

        # ==================================
        # ACTIVITY LOG
        # ==================================

        self.log = QTextEdit()
        self.log.setReadOnly(True)

        layout.addWidget(self.log)

        # Disable controls until connected
        self.set_connected(False)

        self.connection_label.setText('Connecting...')


    # ======================================
    # CONNECTION STATUS
    # ======================================

    def set_connected(self, connected):

        self.connected = connected

        self.connection_label.setText(
            'Connected' if connected else 'Disconnected'
        )

        # Enable/disable controls
        for control in self.controls:
            control.setEnabled(connected)

        # Wait for motor status before enabling zero buttons
        for button in self.zero_buttons.values():
            button.setEnabled(False)

        if connected:

            # Request initial status
            self.send('STATUS')

            # Refresh every 200 ms
            self.status_timer.start(200)

        else:

            self.status_timer.stop()

            # Clear stale status information
            for key, label in self.labels.items():

                if key.startswith('POSITION'):
                    label.setText('Position: Unknown')

                else:
                    label.setText(f'{key}: Unknown')


    # ======================================
    # SEND COMMAND
    # ======================================

    def send(self, command):

        if self.connected:

            self.worker.send(command)

            # Do not log automatic status requests
            if command != 'STATUS':
                self.log.append('PC: ' + command)


    # ======================================
    # HANDLE PI MESSAGES
    # ======================================

    def handle_message(self, message):

        if message.startswith('STATUS '):

            values = {}

            # Parse key=value pairs
            for item in message.split()[1:]:

                if '=' in item:
                    key, value = item.split('=', 1)
                    values[key] = value

            # Update status labels
            for key, value in values.items():

                if key not in self.labels:
                    continue

                # Position counters
                if key.startswith('POSITION'):

                    try:
                        steps = int(value)

                        self.labels[key].setText(
                            f'Position: {steps:,} steps'
                        )

                    except ValueError:
                        self.labels[key].setText(
                            'Position: Unknown'
                        )

                # Other sensor/status labels
                else:

                    self.labels[key].setText(
                        f'{key}: {value}'
                    )

            # Only allow zeroing stationary motors
            for motor in ('17', '23'):

                self.zero_buttons[motor].setEnabled(
                    self.connected
                    and values.get(f'MOVING{motor}') == 'False'
                    and f'POSITION{motor}' in values
                )

        else:

            # Log non-status messages
            self.log.append('PI: ' + message)

            # Immediately refresh after zeroing or stopping
            if (
                message.startswith('ZEROED ')
                or message.startswith('STOPPED ')
                or '_COMPLETE' in message
                or '_STOPPED_' in message
            ):
                self.send('STATUS')


    # ======================================
    # CLEANUP
    # ======================================

    def closeEvent(self, event):

        self.status_timer.stop()

        self.worker.stop()

        if self.worker.wait(2000):
            event.accept()

        else:
            event.ignore()


# ==========================================
# MAIN
# ==========================================

if __name__ == '__main__':

    app = QApplication(sys.argv)

    window = ControlWindow()
    window.show()

    sys.exit(app.exec())