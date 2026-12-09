"""Sundial hardware GUI. Requires workers.py, PyQt6 and Paramiko.
Keep space.jpg beside this file; install supplied motor scripts on the Pi.
"""
import sys
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QGroupBox,
    QPushButton, QMainWindow, QLabel, QLineEdit,
    QHBoxLayout, QFrame, QSplitter, QTextEdit, QComboBox, QStackedWidget, QMessageBox
)
from PyQt6.QtCore import Qt, QEvent, QTimer, QVariantAnimation
from PyQt6.QtCore import QObject, pyqtSignal

from workers import ControllerWorker
from pin_editor import PinEditor
from hardware_config import load
import json
import math
from html import escape

from PyQt6.QtWidgets import (
    QWidget, QPushButton, QButtonGroup,
    QTableWidget, QTableWidgetItem, QHeaderView
)
from PyQt6.QtCore import pyqtSignal, QPointF, QRectF
from PyQt6.QtGui import QPainter, QPen, QColor, QPixmap
from pathlib import Path

try:
    from help_text import PAGE_0_HELP, PAGE_1_HELP, PAGE_2_HELP
except ImportError:
    PAGE_0_HELP = "Connect to the Pi using SSH."
    PAGE_1_HELP = "Pins are configured in motor_controller.py."
    PAGE_2_HELP = "Select DUTs after establishing the physical home reference."

class QuestionBox(QPushButton):

    def __init__(self, info="Default Info"):
        super().__init__("?")

        self.info = info
        self.setFixedSize(100,50)

        self.clicked.connect(self.show_popup)

    def show_popup(self):
        popup = QMessageBox(self)
        popup.setWindowTitle("Information")
        popup.setText(self.info)

        popup.setStyleSheet("""
            QMessageBox {
                background-color: white;
            }
            QLabel {
                color: black;
                background-color: transparent;
            }
            QPushButton {
                color: black;
                background-color: lightgray;
            }
        """)

        popup.exec()



class BackgroundWidget(QWidget):
    """Paint a centered, aspect-preserving image behind child controls."""

    def __init__(self, image_path):
        super().__init__()
        self.background = QPixmap(str(image_path))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0B1320"))
        if not self.background.isNull():
            scaled = self.background.scaled(
                self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap((self.width() - scaled.width()) // 2,
                               (self.height() - scaled.height()) // 2, scaled)


class EntryLine(QWidget):
    def __init__(
            self,
            prompt="Enter Something:",
            default_value="default value"
    ):
        super().__init__()

        layout = QHBoxLayout(self)

        self.label = QLabel(prompt)
        self.entry = QLineEdit(str(default_value))

        layout.addWidget(self.label)
        layout.addWidget(self.entry)

    def text(self):
        return self.entry.text()


class InfoBox(QGroupBox):

    def __init__(
            self,
            title="Group Box Example",
            description="Description Text",
            button_text="Button Text",
            opacity=0.72
    ):
        super().__init__(title)
        self.setObjectName("stepBox")
        self._panel_color = "#1C2A3C"
        self._disabled_panel_color = "#111B29"
        self.set_opacity(opacity)
        self.description = description
        self.button_text = button_text
        self.init_ui()

    def set_opacity(self, opacity):
        """0.0 is transparent; 1.0 is opaque. Text/controls are unaffected."""
        opacity = float(opacity)
        if not 0.0 <= opacity <= 1.0:
            raise ValueError("InfoBox opacity must be between 0.0 and 1.0")
        self.opacity = opacity
        self.apply_panel_colors(self._panel_color, self._disabled_panel_color)

    def apply_panel_colors(self, normal, disabled):
        self._panel_color, self._disabled_panel_color = normal, disabled

        def rgba(value):
            color = QColor(value)
            return f"rgba({color.red()}, {color.green()}, {color.blue()}, {round(self.opacity * 255)})"

        self.setStyleSheet(
            f"QGroupBox#stepBox {{ background-color: {rgba(normal)}; }}"
            f"QGroupBox#stepBox:disabled {{ background-color: {rgba(disabled)}; }}")

    def init_ui(self):
        self.main_layout = QVBoxLayout(self)

        self.description_row = QHBoxLayout()
        self.description_label = QLabel(self.description)
        self.description_label.setObjectName("stepDescription")
        self.description_row.addWidget(self.description_label, 1)

        self.main_layout.addLayout(self.description_row, 2)

        self.entry_boxes = QVBoxLayout()
        self.main_layout.addLayout(self.entry_boxes, 7)
        if self.button_text is not None:
            self.button = QPushButton(self.button_text)
            self.main_layout.addWidget(self.button, 1)

    def add_item(self, widget):
        self.entry_boxes.addWidget(widget)

    def add_layout(self, layout):
        self.entry_boxes.addLayout(layout)


# Safety cap (pulses) for NEMA 23 travel to the forward / rear limit switches
ADVANCE_MAX_STEPS = 7000
RETRACT_MAX_STEPS = 7000


class DUTSelector(QWidget):
    positionSelected = pyqtSignal(int)
    topPositionChanged = pyqtSignal()

    def __init__(self):
        super().__init__()

        self.setMinimumSize(250, 250)

        self.buttons = []
        self.angle_deg = 0.0
        self.draw_colors = {
            "border": "#385775", "board": "#DCE8F4",
            "hub": "#B7CFE6", "text": "#213E5A",
            "disabled_border": "#A9B8C8", "disabled_board": "#D6DEE7",
            "disabled_hub": "#BBC7D4", "disabled_text": "#8A9BAB",
        }

        # Only one position selected at a time
        self.button_group = QButtonGroup(self)
        self.button_group.setExclusive(False)

        # Create 12 buttons
        for i in range(12):
            button = QPushButton(str(i + 1), self)

            button.setFixedSize(36, 36)
            button.setCheckable(True)

            button.setObjectName("dutPosition")

            self.buttons.append(button)
            self.button_group.addButton(button, i + 1)

        # Emit the position number when clicked
        self.button_group.idClicked.connect(
            self.positionSelected.emit
        )

        self.position_buttons()

    def set_draw_colors(self, colors):
        self.draw_colors = colors
        self.update()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            self.update()

    def position_buttons(self):
        """Arrange 12 buttons in a circle."""

        center_x = self.width() / 2
        center_y = self.height() / 2

        radius = min(self.width(), self.height()) * 0.35

        # DUT 1 is at the BOTTOM (test station) when the angle is 0; positions increase clockwise.
        board_angle = math.radians(self.angle_deg + 90)
        for i, button in enumerate(self.buttons):
            angle = board_angle + i * (2 * math.pi / len(self.buttons))

            x = center_x + radius * math.cos(angle)
            y = center_y + radius * math.sin(angle)

            # Center button on calculated position
            button.move(
                int(x - button.width() / 2),
                int(y - button.height() / 2)
            )

    @property
    def top_position(self):
        # Kept under its old name: this is the position currently at the test station (bottom middle).
        spacing = 360 / len(self.buttons)
        # Positions increase clockwise, so clockwise board motion brings lower IDs to the station.
        slot = math.floor(0.5 - self.angle_deg / spacing)
        return slot % len(self.buttons) + 1

    def set_angle(self, degrees):
        previous_position = self.top_position
        self.angle_deg = degrees % 360
        self.position_buttons()
        if self.top_position != previous_position:
            self.topPositionChanged.emit()

    def resizeEvent(self, event):
        """Reposition buttons when resized."""

        self.position_buttons()
        super().resizeEvent(event)

    def paintEvent(self, event):
        """Draw the circular DUT board."""

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        center_x = self.width() / 2
        center_y = self.height() / 2

        radius = min(self.width(), self.height()) * 0.46

        # Use faded colors when the testing section is locked.
        disabled = not self.isEnabled()
        border_color = self.draw_colors["disabled_border" if disabled else "border"]
        board_color = self.draw_colors["disabled_board" if disabled else "board"]
        hub_color = self.draw_colors["disabled_hub" if disabled else "hub"]
        label_color = self.draw_colors["disabled_text" if disabled else "text"]

        painter.setPen(QPen(QColor(border_color), 3))
        painter.setBrush(QColor(board_color))

        painter.drawEllipse(
            QPointF(center_x, center_y),
            radius,
            radius
        )

        # Center circle
        painter.setBrush(QColor(hub_color))
        painter.drawEllipse(
            QPointF(center_x, center_y),
            25,
            25
        )

        # Red square around the bottom-middle test station, where the DUT aligns
        station_y = center_y + min(self.width(), self.height()) * 0.35
        painter.setPen(QPen(QColor("#B0B8C4" if disabled else "#E53935"), 3))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(center_x - 24, station_y - 24, 48, 48), 6, 6)

        # Center label
        painter.setPen(QColor(label_color))
        painter.drawText(
            QRectF(center_x - 30, center_y - 15, 60, 30),
            Qt.AlignmentFlag.AlignCenter,
            "DUT"
        )


class SensorIndicator(QLabel):
    """Coloured pill for a sensor state: True = on_color, False = off_color, None = grey (unknown)."""
    def __init__(self, on_text, off_text, on_color='#2E7D32', off_color='#B71C1C'):
        super().__init__()
        self.on_text, self.off_text = on_text, off_text
        self.on_color, self.off_color = on_color, off_color
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_state(None)

    def set_state(self, state):
        text, color = {True: (self.on_text, self.on_color), False: (self.off_text, self.off_color),
                       None: (self.off_text.split(':')[0] + ': --', '#555555')}[state]
        self.setText(text)
        self.setStyleSheet(f'color: white; background-color: {color}; padding: 4px 10px; '
                           'border-radius: 5px; font-weight: 700;')


class SensorPanel(QWidget):
    """Row 1: derived DUT-aligned / home-reached. Row 2: every raw sensor (engaged / clear)."""
    RAW = [('SENSOR7', 'Alignment sensor'), ('SENSOR8', 'Home sensor'),
           ('FORWARD_LIMIT', 'Front limit'), ('BACKWARD_LIMIT', 'Rear limit')]

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(6)
        top = QHBoxLayout()
        self.align = SensorIndicator('DUT: ALIGNED', 'DUT: NOT ALIGNED')
        self.home = SensorIndicator('HOME: REACHED', 'HOME: NOT AT HOME')
        top.addWidget(self.align); top.addWidget(self.home)
        layout.addLayout(top)
        bottom = QHBoxLayout()
        self.raw = {}
        for key, name in self.RAW:
            self.raw[key] = SensorIndicator(f'{name}: ENGAGED', f'{name}: clear', '#1565C0', '#4B5563')
            bottom.addWidget(self.raw[key])
        layout.addLayout(bottom)

    def update_from(self, fields):
        def flag(key):
            return None if key not in fields else fields[key] == 'True'
        self.align.set_state(flag('DUT_ALIGNED')); self.home.set_state(flag('HOME'))
        for key, indicator in self.raw.items():
            indicator.set_state(flag(key))


class MotorTestWindow(QWidget):
    def __init__(self, ssh, parent):
        super().__init__()
        self.main_window = parent
        self.setWindowTitle("Motor Test Window")
        layout = QVBoxLayout(self)
        for m in ('17','23'):
            panel = InfoBox('NEMA '+m, 'Fixed pulse count; speed set on Pi', 'Move')
            count = EntryLine('Pulses:', 160 if m=='17' else 100)
            direction = QComboBox()
            direction.addItems(['CW','CCW'] if m=='17' else ['FORWARD','BACKWARD'])
            panel.add_item(count)
            panel.add_item(direction)
            panel.button.clicked.connect(lambda _, m=m,c=count,d=direction: parent.manual_move(m,c.text(),d.currentText()))
            jog_row = QHBoxLayout()
            for label in (('CW','CCW') if m=='17' else ('FORWARD','BACKWARD')):
                jog = QPushButton('Hold: '+label)
                jog.setAutoRepeat(False)
                jog.pressed.connect(lambda m=m,d=label: parent.start_jog(m,d))
                jog.released.connect(parent.end_jog)
                jog_row.addWidget(jog)
            panel.add_layout(jog_row)
            layout.addWidget(panel)
        self.status = QLabel()
        layout.addWidget(self.status)
        self.sensor_panel = SensorPanel()
        layout.addWidget(self.sensor_panel)
        calibrate = QPushButton('CALIBRATE HOME')
        calibrate.setObjectName('calibrateButton'); calibrate.setMinimumHeight(56)
        calibrate.clicked.connect(parent.calibrate_home)
        layout.addWidget(calibrate)
        for label, fn in [('Align DUT (use sensor)',parent.align_dut),
                          ('Advance to forward limit',parent.advance_to_limit),
                          ('Return to origin',parent.return_to_origin),('STOP ALL',parent.stop_all)]:
            button=QPushButton(label); button.clicked.connect(fn); layout.addWidget(button)
        self.update_position_labels()

    def event(self,event):
        if event.type() in (QEvent.Type.WindowDeactivate,QEvent.Type.Hide,QEvent.Type.Close):
            self.main_window.end_jog()
        return super().event(event)

    def update_position_labels(self):
        self.status.setText(self.main_window.position_text())
        self.sensor_panel.update_from(self.main_window.status_fields)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Project Sundial")
        self.setGeometry(100, 100, 1000, 700)

        self.central_widget = BackgroundWidget(Path(__file__).resolve().with_name("space.jpg"))
        self.central_widget.setObjectName("centralWidget")
        self.setCentralWidget(self.central_widget)

        # RASPBERRY PI CONNECTION
        self.ssh = None
        self.rp_connected = False
        self.ip_address = None
        self.username = None
        self.password = None
        self.ssh_port = None

        self.motor_config = {}
        self.motor_pins = False
        self.motor_worker = None
        self.motor_command_pending = False
        self.nema17_full_step_deg = 0.9
        self.nema17_position_deg = 0.0
        self.nema23_position_steps = 0
        self.position_known = {"nema17": False, "nema23": False}
        self.origin_set = False
        self.returning_to_origin = False
        self.origin_queue = []
        self._origin_dispatch = False

        # DUT testing state
        self.device_locations_q = []
        self.total_device_locations = 12
        self.controller = None
        self.status_fields = {}
        self.last_sensor_states = (None, None)
        self.seek_kind = None
        self.seek_legs = []
        self.pending = None
        self.sequence = []
        self.active_dut = None
        self.zero_wait = set()
        self.jog_motor = None
        self.jog_timer = QTimer(self)
        self.jog_timer.setInterval(150)
        self.jog_timer.timeout.connect(self.keep_jog)
        self.ppr = 1600
        self.command_timer = QTimer(self)
        self.command_timer.setSingleShot(True)
        self.command_timer.timeout.connect(self.command_timeout)

        self.init_ui()

        # Apply AFTER creating the widgets so it covers the whole window.
        self.color_theme = "Light"
        self.apply_theme()

        self.log("[HARDWARE] Commands move real motors. Positions are commanded estimates, not encoder measurements.")
        self.log_motor_positions()

    def apply_theme(self):
        if self.color_theme == "Light":
            theme = "Dark"
        else:
            theme = "Light"

        if theme == "Dark":
            c = {
                "window": "#0F1726", "card": "#1C2A3C", "border": "#587AA0",
                "text": "#F0F5FC", "muted": "#BAC8D8",
                "locked": "#111B29", "locked_border": "#3C4B5F",
                "locked_text": "#7F93AA", "accent": "#2563C9",
                "accent_hover": "#347AE2", "disabled_button": "#29394D",
                "input": "#27384C", "input_border": "#50647C",
                "disabled_input": "#1A2635", "header": "#152B47",
                "header_edge": "#34516F", "header_button": "#284461",
                "log": "#0B1320", "log_border": "#394D64",
                "ready": "#7EE2B0", "placeholder": "#8C9FB2",
                "board": "#304962", "hub": "#405F7B",
                "board_border": "#8CB1D6", "board_text": "#E4F1FF",
                "board_disabled": "#1B2838", "hub_disabled": "#28394B",
                "board_disabled_border": "#44576B", "board_disabled_text": "#70859C",
            }
        else:
            c = {
                "window": "#EDF2F7", "card": "#FFFFFF", "border": "#6089BD",
                "text": "#1D3049", "muted": "#51657C",
                "locked": "#DDE5EE", "locked_border": "#A5B3C4",
                "locked_text": "#687C91", "accent": "#2362BE",
                "accent_hover": "#174E9F", "disabled_button": "#B8C5D3",
                "input": "#F8FAFD", "input_border": "#BCCBDC",
                "disabled_input": "#CAD5E0", "header": "#17324F",
                "header_edge": "#355876", "header_button": "#2F5274",
                "log": "#142237", "log_border": "#405773",
                "ready": "#087C5E", "placeholder": "#70839B",
                "board": "#D8E7F4", "hub": "#B4D0E6",
                "board_border": "#365F8A", "board_text": "#213E5A",
                "board_disabled": "#C8D4DF", "hub_disabled": "#B3C0CC",
                "board_disabled_border": "#9AAAB9", "board_disabled_text": "#8395A5",
            }

        def translucent(color, alpha):
            red, green, blue, _ = QColor(color).getRgb()
            return f"rgba({red}, {green}, {blue}, {alpha})"

        self.setStyleSheet(f"""
            QMainWindow {{
                background-color: {c['window']};
            }}
            QWidget#infoboxesContainer, QStackedWidget {{ background-color: transparent; }}

            QFrame#headerFrame {{
                background-color: {c['header']};
                border: 1px solid {c['header_edge']};
                border-radius: 10px;
            }}
            QLabel#headerTitle {{ color: #FFFFFF; font-size: 29px; font-weight: 700; }}
            QLabel#headerSubtitle {{ color: #C5D5E5; font-size: 13px; }}
            QLabel#themeLabel {{ color: #DCE9F6; font-size: 12px; }}

            QGroupBox {{
                background-color: {c['card']};
                color: {c['text']};
                border: 2px solid {c['border']};
                border-radius: 9px;
                margin-top: 10px;
                padding: 11px;
                font-size: 15px;
                font-weight: 600;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                subcontrol-position: top center;
            }}
            QGroupBox:disabled {{
                background-color: {c['locked']};
                color: {c['locked_text']};
                border: 2px dashed {c['locked_border']};
            }}

            QLabel {{ color: {c['text']}; font-weight: normal; }}
            QLabel#stepDescription {{ color: {c['muted']}; }}
            QLabel#sectionStatus {{ color: {c['ready']}; font-size: 11px; font-weight: 700; }}
            QLabel:disabled, QLabel#stepDescription:disabled,
            QLabel#sectionStatus:disabled {{ color: {c['locked_text']}; }}

            QPushButton {{
                background-color: {c['accent']};
                color: #FFFFFF;
                border: 1px solid {c['accent']};
                border-radius: 6px;
                padding: 8px 11px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {c['accent_hover']}; }}
            QPushButton:disabled {{
                background-color: {c['disabled_button']};
                border: 1px solid {c['locked_border']};
                color: {c['locked_text']};
            }}
            QPushButton:pressed {{ padding-top: 9px; padding-bottom: 7px; }}
            QPushButton#calibrateButton {{
                background-color: #108A66; border: 1px solid #34D399;
                color: #FFFFFF; font-size: 17px; font-weight: 800; letter-spacing: 1px; padding: 14px;
            }}
            QPushButton#calibrateButton:hover {{ background-color: #14A57A; }}
            QPushButton#calibrateButton:disabled {{
                background-color: {c['disabled_button']}; border: 1px solid {c['locked_border']}; color: {c['locked_text']};
            }}
            QPushButton#stopButton {{
                background-color: #C62828; border: 1px solid #E57373;
                color: #FFFFFF; font-weight: 800; padding: 8px 18px;
            }}
            QPushButton#stopButton:hover {{ background-color: #E53935; }}
            QPushButton#headerButton {{
                background-color: {c['header_button']};
                border: 1px solid {c['header_edge']};
                color: #FFFFFF;
            }}
            QPushButton#headerButton:hover {{ background-color: {c['accent']}; }}

            QLineEdit {{
                background-color: {c['input']};
                color: {c['text']};
                border: 1px solid {c['input_border']};
                border-radius: 5px;
                padding: 5px 7px;
                selection-background-color: {c['accent']};
            }}
            QLineEdit:focus {{ border: 2px solid {c['accent_hover']}; }}
            QLineEdit:disabled {{
                background-color: {c['disabled_input']};
                color: {c['locked_text']};
                border: 1px solid {c['locked_border']};
            }}

            QComboBox {{
                background-color: {c['header_button']};
                color: #FFFFFF;
                border: 1px solid {c['header_edge']};
                border-radius: 6px;
                padding: 6px 14px;
                min-width: 95px;
            }}
            QComboBox QAbstractItemView {{
                background-color: {c['card']};
                color: {c['text']};
                selection-background-color: {c['accent']};
                selection-color: #FFFFFF;
            }}

            QSplitter::handle {{ background: transparent; height: 8px; }}
            QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
            QScrollBar::handle:vertical {{ background: {c['input_border']}; border-radius: 5px; min-height: 24px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QTextEdit#logOutput {{
                background-color: {c['log']};
                color: #F1F5FA;
                border: 1px solid {c['log_border']};
                border-radius: 7px;
                padding: 8px;
                font-family: Consolas, monospace;
                font-size: 12px;
            }}
            QTableWidget#deviceNameTable {{
                background-color: {translucent(c['card'], 36)};
                alternate-background-color: {translucent(c['board'], 36)};
                color: {c['text']};
                border: 1px solid {translucent(c['border'], 130)};
                border-radius: 6px;
                gridline-color: {translucent(c['input_border'], 100)};
                selection-background-color: {c['accent']};
                selection-color: #FFFFFF;
                font-size: 13px;
            }}
            QTableWidget#deviceNameTable QHeaderView {{
                background-color: transparent;
            }}
            QTableWidget#deviceNameTable QHeaderView::section {{
                background-color: {translucent(c['board'], 145)};
                color: {c['text']};
                border: none;
                border-bottom: 1px solid {translucent(c['border'], 110)};
                padding: 5px 8px;
                font-weight: 600;
            }}
            QTableWidget#deviceNameTable:disabled,
            QTableWidget#deviceNameTable QHeaderView::section:disabled {{
                color: {c['locked_text']};
            }}
            QTableWidget#deviceNameTable QLineEdit {{
                padding: 0 5px;
            }}
            QPushButton#dutPosition {{
                background-color: {c['accent']};
                color: #FFFFFF;
                border: 1px solid {c['border']};
                border-radius: 18px;
                padding: 0;
                font-weight: 700;
            }}
            QPushButton#dutPosition:checked {{ background-color: #108A66; }}
            QPushButton#dutPosition:disabled {{
                background-color: {c['disabled_button']};
                border: 1px solid {c['locked_border']};
                color: {c['locked_text']};
            }}
        """)

        # DUTSelector draws its own circles: CSS alone would not recolor them.
        self.dut_selector.set_draw_colors({
            "border": c["board_border"], "board": c["board"],
            "hub": c["hub"], "text": c["board_text"],
            "disabled_border": c["board_disabled_border"],
            "disabled_board": c["board_disabled"],
            "disabled_hub": c["hub_disabled"],
            "disabled_text": c["board_disabled_text"],
        })

        for panel in self.findChildren(InfoBox):
            panel.apply_panel_colors(c["card"], c["locked"])
        self.color_theme = theme

    def init_ui(self):
        self.layout = QVBoxLayout(self.central_widget)
        self.layout.setContentsMargins(18, 14, 18, 14)
        self.layout.setSpacing(10)

        # ====================================
        # HEADER WITH TITLE AND SHOW/HIDE LOG
        # ====================================
        self.header_frame = QFrame()
        self.header_frame.setObjectName("headerFrame")
        self.frame_layout = QHBoxLayout(self.header_frame)
        self.header_text = QLabel("PROJECT SUNDIAL")
        self.header_text.setObjectName("headerTitle")
        self.subheader_text = QLabel("HARDWARE CONTROL • Raspberry Pi over SSH")
        self.subheader_text.setObjectName("headerSubtitle")

        self.toggle_log = QPushButton("Hide Log")
        self.toggle_log.setObjectName("headerButton")
        self.toggle_log.clicked.connect(self.show_hide_log)

        self.conn_pill = QLabel()
        self.set_connection_state(False)

        self.theme_select = QPushButton("Switch Color Theme")
        self.theme_select.clicked.connect(self.apply_theme)
        self.title_layout = QVBoxLayout()
        self.title_layout.addWidget(self.header_text)
        self.title_layout.addWidget(self.subheader_text)
        self.frame_layout.addLayout(self.title_layout, 10)

        self.frame_layout.addWidget(self.conn_pill)
        self.frame_layout.addWidget(self.toggle_log, 1)
        self.frame_layout.addWidget(self.theme_select)
        self.layout.addWidget(self.header_frame, 1)

        # HORIZONTAL LAYOUT FOR THE BOXES
        self.pages = QStackedWidget()
        self.step_label = QLabel()
        self.step_label.setStyleSheet(
            "color: white; background-color: rgba(11, 19, 32, 180); padding: 6px; border-radius: 5px;")
        self.step_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.layout.addWidget(self.step_label)
        self.sensor_panel = SensorPanel()
        self.layout.addWidget(self.sensor_panel)

        # ====================================
        # 1. CONNECT RASPBERRY PI BOX
        # ====================================

        self.connect_RP = InfoBox(
            "1. Connect to Raspberry Pi",
            "Enter the Raspberry Pi SSH connection details",
            "Connect"
        )

        self.ip_address_box = EntryLine(
            prompt="IP Address:",
            default_value="35.9.42.197"
        )

        self.username_box = EntryLine(
            prompt="Username:",
            default_value="ece489"
        )

        self.password_box = EntryLine(
            prompt="Password:",
            default_value="Sundial"
        )

        self.ssh_port_box = EntryLine(
            prompt="SSH Port:",
            default_value=22
        )

        self.RP_help = QuestionBox(PAGE_0_HELP)

        self.connect_RP.description_row.addWidget(
            self.RP_help,
            0,
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight
        )
        self.connect_RP.add_item(self.ip_address_box)
        self.connect_RP.add_item(self.username_box)
        self.connect_RP.add_item(self.password_box)
        self.connect_RP.add_item(self.ssh_port_box)
        self.remote_path = EntryLine("Remote controller path:", "/home/ece489/ece480fall2026/demo_final/motor_controller.py")
        self.connect_RP.add_item(self.remote_path)
        config_button = QPushButton("Edit hardware configuration")
        config_button.clicked.connect(self.edit_hardware)
        self.connect_RP.add_item(config_button)
        self.password_box.entry.setEchoMode(QLineEdit.EchoMode.Password)
        self.connect_RP.description_label.setWordWrap(True)

        self.rp_connect_button = self.connect_RP.button
        self.rp_connect_button.clicked.connect(self.connect_rp_function)
        self.pages.addWidget(self.connect_RP)

        # ====================================
        # 2. INITIALIZE MOTORS BOX
        # ====================================

        self.motor_pin_setup = InfoBox(
            "2. Initialize Motors",
            "Configure Raspberry Pi GPIO connections",
            "Test Motors"
        )

        self.motor_pin_setup.description_label.setText("View the GPIO configuration used by the connected controller. Disconnect before editing.")
        pin_button = QPushButton("View / edit Raspberry Pi pin diagram")
        pin_button.clicked.connect(self.edit_hardware)
        self.motor_pin_setup.add_item(pin_button)
        self.test_motors_button = self.motor_pin_setup.button
        self.test_motors_button.clicked.connect(self.open_motor_test_window)
        self.pages.addWidget(self.motor_pin_setup)

        # ====================================
        # 3. TESTING PARAMETERS BOX
        # ====================================

        self.testing_setup = InfoBox(
            "3. Enter Testing Parameters",
            "Click a board position to select it.",
            button_text=None
        )

        self.testing_setup.description_label.setWordWrap(True)
        self.dut_selector = DUTSelector()

        self.dut_selector.positionSelected.connect(
            self.update_device_locations
        )

        self.device_name_table = QTableWidget(self.total_device_locations, 2)
        self.device_name_table.setObjectName("deviceNameTable")
        self.device_name_table.setAlternatingRowColors(True)
        self.device_name_table.setHorizontalHeaderLabels(["Position", "Device name"])
        self.device_name_table.verticalHeader().hide()
        self.device_name_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.device_name_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.device_name_table.setMinimumWidth(235)
        for row in range(self.total_device_locations):
            position = QTableWidgetItem(str(row + 1))
            position.setFlags(position.flags() & ~Qt.ItemFlag.ItemIsEditable)
            position.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.device_name_table.setItem(row, 0, position)
            self.device_name_table.setItem(row, 1, QTableWidgetItem(""))
        self.device_name_table.itemChanged.connect(
            lambda _: self.refresh_device_locations()
        )

        board_row = QHBoxLayout()
        board_row.addWidget(self.dut_selector, 3)
        board_row.addWidget(self.device_name_table, 2)

        self.device_locations_label = QLabel("No DUTs selected")
        self.device_locations_label.setTextFormat(Qt.TextFormat.PlainText)
        self.device_locations_label.setWordWrap(True)

        self.current_device_label = QLabel("Current device location: 1")
        self.current_device_label.setTextFormat(Qt.TextFormat.PlainText)
        self.current_device_label.setWordWrap(True)
        self.dut_selector.topPositionChanged.connect(self.refresh_current_device_label)

        self.testing_help = QuestionBox(PAGE_2_HELP)

        self.testing_setup.description_row.addWidget(
            self.testing_help,
            0,
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight
        )
        self.testing_setup.add_layout(board_row)
        self.testing_setup.add_item(self.device_locations_label)
        self.testing_setup.add_item(self.current_device_label)

        # Move the existing Test Motors button onto the last page (index 2).
        self.motor_pin_setup.main_layout.removeWidget(self.test_motors_button)
        self.testing_setup.add_item(self.test_motors_button)
        self.calibrate_button = QPushButton("CALIBRATE HOME")
        self.calibrate_button.setObjectName("calibrateButton")
        self.calibrate_button.setMinimumHeight(56)
        self.calibrate_button.clicked.connect(self.calibrate_home)
        self.testing_setup.add_item(self.calibrate_button)
        self.begin_button = QPushButton("Begin DUT positioning")
        self.begin_button.clicked.connect(self.begin_duts)
        self.testing_setup.add_item(self.begin_button)
        self.continue_button = QPushButton("Test finished / next DUT")
        self.continue_button.clicked.connect(self.next_dut)
        self.continue_button.setEnabled(False)
        self.testing_setup.add_item(self.continue_button)
        self.stop_button = QPushButton("STOP ALL")
        self.stop_button.setObjectName("stopButton")
        self.stop_button.clicked.connect(self.stop_all)
        self.frame_layout.addWidget(self.stop_button)

        self.testing_setup.setEnabled(self.rp_connected and self.motor_pins)

        self.pages.addWidget(self.testing_setup)

        # Create a widget to hold all 3 InfoBoxes
        self.infoboxes_container = QWidget()
        self.infoboxes_container.setObjectName("infoboxesContainer")
        page_layout = QVBoxLayout(self.infoboxes_container)
        page_layout.addWidget(self.pages)
        navigation = QHBoxLayout()
        self.back_button = QPushButton("Back")
        self.next_button = QPushButton("Next")
        self.back_button.clicked.connect(lambda: self.change_step(-1))
        self.next_button.clicked.connect(lambda: self.change_step(1))
        navigation.addWidget(self.back_button)
        navigation.addStretch()
        navigation.addWidget(self.next_button)
        page_layout.addLayout(navigation)
        self.pages.currentChanged.connect(self.update_navigation)
        self.update_navigation()

        # Create vertical splitter
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.layout.addWidget(self.splitter, 6)

        # Top section: InfoBoxes
        self.splitter.addWidget(self.infoboxes_container)

        # Bottom section: Log
        self.log_output = QTextEdit()
        self.log_output.setObjectName("logOutput")
        self.log_output.setReadOnly(True)
        self.log_output.setPlaceholderText("Log outputs will appear here...")

        self.splitter.addWidget(self.log_output)

        # Default sizes
        self.splitter.setSizes([450, 200])

        # Hide log initially
        self.log_output.show()

    def update_navigation(self, *_):
        index = self.pages.currentIndex()
        titles = ("Connect to Pi", "Initialize Motors", "Select DUTs")
        self.step_label.setText(f"Step {index + 1} of 3 — {titles[index]}")
        self.back_button.setEnabled(index > 0)
        self.next_button.setVisible(index < 2)
        ready = self.rp_connected if index == 0 else self.rp_connected and self.motor_pins
        self.next_button.setEnabled(ready)
        self.next_button.setText("Next: Initialize Motors" if index == 0 else "Next: Select DUTs")

    def change_step(self, delta):
        index = self.pages.currentIndex()
        target = index + delta
        if not 0 <= target < self.pages.count():
            return
        if delta > 0 and (not self.rp_connected or (target == 2 and not self.motor_pins)):
            return
        self.pages.setCurrentIndex(target)

    def edit_hardware(self):
        try:
            PinEditor(self, editable=not (self.controller and self.controller.isRunning())).exec()
        except (ValueError,OSError) as exc:
            self.log(str(exc), "error")

    def connect_rp_function(self):
        if self.controller and self.controller.isRunning():
            self.log("Controller already running; close the GUI to reconnect.", "warning"); return
        try:
            port=int(self.ssh_port_box.text())
        except ValueError:
            self.log("Invalid port", "error"); return
        self.controller=ControllerWorker(self.ip_address_box.text(),port,self.username_box.text(),self.password_box.text(),self.remote_path.text())
        self.controller.line.connect(self.controller_line)
        self.controller.error.connect(self.connection_lost)
        self.controller.finished.connect(lambda: self.connection_lost("Controller session ended"))
        self.rp_connect_button.setEnabled(False)
        self.controller.start()

    def connection_lost(self, msg):
        self.jog_timer.stop(); self.jog_motor=None
        self.rp_connected=False; self.motor_pins=False; self.origin_set=False; self.set_connection_state(False)
        self.position_known={"nema17":False,"nema23":False}
        self.pending=None; self.sequence=[]; self.active_dut=None; self.zero_wait.clear()
        self.seek_legs=[]; self.status_fields={}; self.last_sensor_states=(None,None); self.update_sensor_indicators()
        self.command_timer.stop(); self.continue_button.setEnabled(False)
        self.testing_setup.setEnabled(False); self.rp_connect_button.setEnabled(True)
        self.update_navigation(); self.refresh_position_displays(); self.refresh_current_device_label()
        self.log(msg,"error")

    def controller_line(self,line):
        if line.startswith("STATUS "):
            self.status_fields=dict(x.split('=',1) for x in line.split()[1:] if '=' in x)
            try:
                self.nema17_position_deg=int(self.status_fields['POSITION17'])*360/self.ppr
                self.nema23_position_steps=int(self.status_fields['POSITION23'])
            except (KeyError,ValueError): return
            self.dut_selector.set_angle(self.nema17_position_deg)
            self.update_sensor_indicators()
            self.refresh_position_displays(); self.refresh_current_device_label()
            if self.pending and self.pending[0]=='advance_done' and self.status_fields.get('MOVING23')=='False':
                self.pending=None; self.command_timer.stop(); self.after_move()
            if self.pending and self.pending[0]=='seek_done' and self.status_fields.get('MOVING17')=='False':
                self.pending=None; self.command_timer.stop(); self.seek_legs=[]; self.after_move()
            if self.pending and self.pending[0]=='jog_idle' and self.status_fields.get('MOVING'+self.pending[1])=='False':
                self.pending=None; self.command_timer.stop()
            if self.pending and self.pending[0]=='rear_check':
                if self.status_fields.get('BACKWARD_LIMIT')=='True' and self.status_fields.get('FORWARD_LIMIT')=='False' and self.status_fields.get('MOVING23')=='False':
                    self.pending=None; self.command_timer.stop(); self.after_move()
                else: self.stop_all(); self.log('Rear limit not confirmed', 'error')
            if self.pending and self.pending[0]=='complete':
                _,m,target=self.pending
                if self.status_fields.get('MOVING'+m)=='False' and int(self.status_fields['POSITION'+m])==target:
                    self.pending=None; self.command_timer.stop(); self.after_move()
                else: self.fail_move('Unexpected final position')
            return
        if line in ('DUT_ALIGNED','DUT_NOT_ALIGNED','DUT_HOME_POSITION'):
            return  # shown via the indicators and the transition messages from the STATUS line
        if line in ('NEMA17_ALIGNED','NEMA17_HOME_REACHED') and self.pending and self.pending[0]=='seek':
            self.log(line,'success'); self.pending=('seek_done',); return
        if line=='NEMA23_FORWARD_LIMIT_REACHED' and self.pending and self.pending[0]=='advance':
            self.log('Forward limit reached.','success'); self.pending=('advance_done',); return
        if line.startswith('NEMA23_SEEK_FAILED') and self.pending and self.pending[0]=='advance':
            self.send('STOP ALL'); self.fail_move(f'Forward limit not reached within {ADVANCE_MAX_STEPS} pulses.'); return
        if line.startswith('NEMA17_SEEK_FAILED') and self.pending and self.pending[0]=='seek':
            if self.seek_legs:
                self.log('Sensor not found in that direction; searching the other way.','warning'); self.seek_leg()
            else:
                self.send('STOP ALL'); self.fail_move(f'Photo sensor ({self.seek_kind}) not found within search range.')
            return
        self.log(line)
        if line=='READY':
            self.rp_connected=True; self.motor_pins=True; self.testing_setup.setEnabled(True); self.set_connection_state(True)
            self.update_navigation(); return
        if line.startswith('ZEROED '):
            self.zero_wait.discard(line.split()[-1])
            if not self.zero_wait:
                self.origin_set=True; self.position_known={"nema17":True,"nema23":True}; self.command_timer.stop()
                if self.sequence: self.after_move()
                else: self.log('Home calibrated: DUT 1 is at the test station and the origin is recorded.','success')
            return
        if self.pending and self.pending[0]=='retract' and line=='NEMA23_COMPLETE':
            self.stop_all(); self.log(f'Rear switch not reached within {RETRACT_MAX_STEPS} pulses.', 'error'); return
        if self.pending and self.pending[0]=='retract' and line=='NEMA23_STOPPED_INTERLOCK':
            self.pending=('rear_check',); return
        if self.pending and self.pending[0]=='move' and line==f'NEMA{self.pending[1]}_COMPLETE':
            self.pending=('complete',*self.pending[1:]); return
        if self.pending and self.pending[0]=='jog_stop' and line==f'STOPPED MOTOR={self.pending[1]}':
            self.pending=('jog_idle',self.pending[1]); return
        if line.startswith('ERROR') or '_STOPPED_' in line or line.startswith('STOPPED'):
            if self.pending or self.active_dut is not None:
                self.send('STOP ALL')
            self.fail_move(line)

    def set_connection_state(self, connected):
        color, text = ('#2E7D32', '●  Connected') if connected else ('#6B7785', '●  Disconnected')
        self.conn_pill.setText(text)
        self.conn_pill.setStyleSheet(f'color: white; background-color: {color}; padding: 5px 12px; '
                                     'border-radius: 12px; font-weight: 700; font-size: 12px;')

    def sensor_states(self):
        f=self.status_fields
        if 'DUT_ALIGNED' not in f or 'HOME' not in f: return None,None
        return f['DUT_ALIGNED']=='True', f['HOME']=='True'

    def update_sensor_indicators(self):
        aligned,home=self.sensor_states()
        self.sensor_panel.update_from(self.status_fields)
        old_aligned,old_home=self.last_sensor_states
        if aligned is not None and old_aligned is not None:
            if aligned and not old_aligned: self.log('DUT aligned.','success')
            elif old_aligned and not aligned: self.log('DUT alignment lost.','warning')
        if home is not None and old_home is not None:
            if home and not old_home: self.log('Home position reached.','success')
            elif old_home and not home: self.log('Left home position.','info')
        self.last_sensor_states=(aligned,home)

    def start_seek(self,kind,legs):
        # Rotate NEMA 17 until the photo sensor condition is met. legs = [(direction, max_steps), ...]
        if not self.rp_connected: return False
        if self.status_fields.get('BACKWARD_LIMIT')!='True' or self.status_fields.get('FORWARD_LIMIT')!='False':
            self.log('Retract NEMA 23 before rotating.','error'); return False
        self.seek_kind=kind; self.seek_legs=list(legs)
        return self.seek_leg()

    def seek_leg(self):
        d,n=self.seek_legs.pop(0)
        self.pending=('seek',)
        self.send(f'SEEK 17 {self.seek_kind} {d} {n}')
        self.command_timer.start(15000+n*30); return True

    def fine_legs(self):
        # Small search around the current spot: half a DUT pitch each way (CW first, then back through to the other side)
        half=self.ppr//24
        return [('CW',half),('CCW',2*half)]

    def align_dut(self):
        if self.motors_busy() or self.active_dut is not None or self.sequence: return
        self.start_seek('ALIGN',self.fine_legs())

    def calibrate_home(self):
        # One-button home: retract NEMA 23, rotate NEMA 17 until both home-position sensors are engaged, then zero both axes.
        if not self.rp_connected or self.motors_busy() or self.active_dut is not None or self.sequence: return
        self.log('Calibrating home: retracting NEMA 23, then rotating NEMA 17 to the home position (both sensors).')
        self.origin_set=False
        self.sequence=[('rear',0),('findhome',0),('zero_home',0)]
        self.after_move()

    def advance_to_limit(self):
        if not self.rp_connected or self.motors_busy() or self.active_dut is not None or self.sequence: return
        self.sequence=[('advance',0)]; self.after_move()

    def send(self,cmd):
        if not self.rp_connected: return False
        self.controller.send(cmd); return True

    def motors_busy(self):
        return bool(self.pending or self.zero_wait or any(self.status_fields.get('MOVING'+m)=='True' for m in ('17','23')))

    def position_text(self):
        return f"Commanded rotary: {self.nema17_position_deg:.3f} deg | Linear: {self.nema23_position_steps} pulses | Home reference: {self.origin_set}"

    def open_motor_test_window(self):
        if not self.rp_connected: return
        if not getattr(self,'motor_window',None): self.motor_window=MotorTestWindow(None,self)
        self.motor_window.show(); self.motor_window.raise_()

    def start_jog(self,m,d):
        if not self.rp_connected or self.motors_busy() or self.active_dut is not None or self.sequence: return
        self.jog_motor=m; self.pending=('jog',m)
        self.send(f'JOG {m} {d}'); self.jog_timer.start()

    def keep_jog(self):
        if self.jog_motor: self.send(f'JOG_KEEP {self.jog_motor}')

    def end_jog(self):
        self.jog_timer.stop()
        m=self.jog_motor; self.jog_motor=None
        if m and self.rp_connected:
            self.pending=('jog_stop',m); self.send(f'STOP {m}'); self.command_timer.start(5000)

    def manual_move(self,m,count,d):
        if self.active_dut is not None or self.sequence: return
        try: n=int(count)
        except ValueError: return
        if n>0: self.move(m,n if d in ('CW','FORWARD') else -n)

    def move(self,m,delta):
        if self.motors_busy() or not self.rp_connected: return False
        if not delta: return False
        if m=='17' and (self.status_fields.get('BACKWARD_LIMIT')!='True' or self.status_fields.get('FORWARD_LIMIT')!='False'):
            self.log('Retract NEMA 23 before rotating.', 'error'); return False
        target=int(self.status_fields.get('POSITION'+m,0))+delta
        self.pending=('move',m,target)
        self.send(f"MOVE {m} {'CW' if delta>0 else 'CCW'} {abs(delta)}")
        self.command_timer.start(int(15000+abs(delta)*30)); return True

    def return_to_origin(self):
        if not self.origin_set or self.motors_busy() or self.active_dut is not None: return
        self.sequence=[('rear',0),('zero23',0),('17',-int(self.status_fields['POSITION17'])),('home_check',0)]
        self.after_move()

    def after_move(self):
        while self.sequence:
            m,d=self.sequence.pop(0)
            if m=='note':
                self.log(d,'success'); continue
            if m=='zero_home':
                f=self.status_fields
                if f.get('HOME')!='True' or f.get('BACKWARD_LIMIT')!='True' or f.get('FORWARD_LIMIT')!='False':
                    self.fail_move('Home position not confirmed by sensors; calibration aborted.'); return
                self.zero_wait={'17','23'}; self.send('ZERO 17'); self.send('ZERO 23'); self.command_timer.start(5000); return
            if m=='zero23':
                # Re-zero the linear counter once fully retracted (rear switch), so pulse counts stay meaningful
                self.zero_wait={'23'}; self.send('ZERO 23'); self.command_timer.start(5000); return
            if m=='findhome':
                if not self.start_seek('HOME',[('CW',2*self.ppr+self.ppr//12)]): self.fail_move('Cannot search for home')
                return
            if m=='advance':
                if self.status_fields.get('DUT_ALIGNED')!='True':
                    self.stop_all(); self.log('DUT alignment sensor not triggered; forward movement blocked.', 'error'); return
                if self.motors_busy() or not self.rp_connected:
                    self.fail_move('Cannot advance'); return
                self.pending=('advance',)
                self.send(f'ADVANCE 23 {ADVANCE_MAX_STEPS}')
                self.command_timer.start(20000+ADVANCE_MAX_STEPS*20); return
            if m=='rear':
                if self.status_fields.get('BACKWARD_LIMIT')=='True' and self.status_fields.get('FORWARD_LIMIT')=='False':
                    continue
                if self.motors_busy() or not self.rp_connected:
                    self.fail_move('Cannot retract'); return
                self.pending=('retract',)
                self.send(f'MOVE 23 BACKWARD {RETRACT_MAX_STEPS}')
                self.command_timer.start(20000+RETRACT_MAX_STEPS*20); return
            if m=='align':
                if self.status_fields.get('DUT_ALIGNED')=='True':
                    continue
                self.log('DUT not aligned by commanded position; searching with the alignment sensor.','warning')
                if not self.start_seek('ALIGN',self.fine_legs()): self.fail_move('Cannot align DUT')
                return
            if m=='home_check':
                if self.status_fields.get('HOME')=='True':
                    self.log('Returned to origin; home position confirmed by sensors.','success'); continue
                self.log('Home sensor not engaged after return; searching with the home sensor.','warning')
                if not self.start_seek('HOME',self.fine_legs()): self.fail_move('Cannot confirm home')
                return
            if m=='23' and d>0 and self.active_dut is not None and self.status_fields.get('DUT_ALIGNED')!='True':
                self.stop_all(); self.log('DUT alignment sensor not triggered; forward movement blocked.', 'error'); return
            if d:
                if not self.move(m,d): self.fail_move('Sequence could not start')
                return
        if self.active_dut is not None:
            self.log(f'DUT {self.active_dut} positioned and advanced to the forward limit. Verify mating before testing.', 'success')
            self.continue_button.setEnabled(True)

    def begin_duts(self):
        if not self.origin_set or self.motors_busy() or self.active_dut is not None or self.sequence or not self.device_locations_q:
            self.log('Set physical home and select DUTs first.', 'warning'); return
        self.dut_queue=list(self.device_locations_q); self.next_dut()

    def next_dut(self):
        if self.motors_busy() or not self.origin_set: return
        self.continue_button.setEnabled(False)
        if not self.dut_queue:
            self.active_dut=None; self.log('DUT positioning sequence complete; final DUT remains advanced.', 'success'); return
        self.active_dut=self.dut_queue.pop(0)
        current=int(self.status_fields['POSITION17'])
        target=round(-(self.active_dut-1)*self.ppr/12)
        delta=(target-current+self.ppr//2)%self.ppr-self.ppr//2
        self.sequence=[('rear',0),('zero23',0),('17',delta),('align',0),('advance',0)]; self.after_move()

    def fail_move(self,msg):
        self.jog_timer.stop(); self.jog_motor=None
        self.pending=None; self.sequence=[]; self.seek_legs=[]; self.active_dut=None; self.zero_wait.clear()
        self.origin_set=False; self.position_known={"nema17":False,"nema23":False}
        self.command_timer.stop(); self.continue_button.setEnabled(False)
        self.refresh_current_device_label(); self.refresh_position_displays(); self.log(msg,'error')

    def stop_all(self):
        self.send('STOP ALL'); self.fail_move('Stopped; re-establish home before automatic positioning.')

    def command_timeout(self):
        self.stop_all(); self.log('Controller response timeout','error')

    def update_device_locations(self, location):
        """
        Add or remove a DUT location from the testing queue.
        """

        if location in self.device_locations_q:
            self.device_locations_q.remove(location)
        else:
            self.device_locations_q.append(location)

        self.refresh_device_locations()

    def device_label(self, position):
        name = self.device_name_table.item(position - 1, 1).text().strip()
        return f"{position} ({name})" if name else str(position)

    def refresh_device_locations(self):
        if self.device_locations_q:
            devices = ", ".join(
                self.device_label(location)
                for location in self.device_locations_q
            )
            self.device_locations_label.setText(f"Selected devices: {devices}")
        else:
            self.device_locations_label.setText("No DUTs selected")

        self.refresh_current_device_label()

    def refresh_current_device_label(self):
        device = "Unknown"
        if self.position_known["nema17"]:
            device = self.device_label(self.dut_selector.top_position)
        self.current_device_label.setText(f"Current device location: {device}")

    def refresh_position_displays(self):
        if getattr(self, "motor_window", None) is not None:
            self.motor_window.update_position_labels()

    def log_motor_positions(self):
        self.log(self.position_text())

    def closeEvent(self,event):
        if self.controller and self.controller.isRunning():
            self.controller.request_stop()
            if not self.controller.wait(3000):
                event.ignore(); return
        if getattr(self,'motor_window',None): self.motor_window.close()
        event.accept()

    def show_hide_log(self):
        # Toggles the visibility of the log output widget.
        if self.log_output.isVisible():
            self.log_output.hide()
            self.toggle_log.setText("Show Log")
        else:
            self.log_output.show()
            self.toggle_log.setText("Hide Log")
            self.splitter.setSizes([450, 200])

    def log(self, message, level="info"):
        colors = {
            "info": "#FFFFFF",
            "success": "#4CAF50",
            "warning": "#FFC107",
            "error": "#F44336"
        }

        color = colors.get(level, "#FFFFFF")

        self.log_output.append(
            f'<span style="color: {color};">{escape(str(message))}</span>'
        )


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")  # More consistent widget rendering across OS themes

    window = MainWindow()
    window.showMaximized()

    sys.exit(app.exec())
