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

from workers import ConnectWorker, Nema17Worker, Nema23Worker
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

from help_text import PAGE_0_HELP, PAGE_1_HELP, PAGE_2_HELP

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

        board_angle = math.radians(self.angle_deg - 90)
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
        spacing = 360 / len(self.buttons)
        # Positions increase clockwise, so clockwise board motion brings lower IDs to the top.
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

        # Center label
        painter.setPen(QColor(label_color))
        painter.drawText(
            QRectF(center_x - 30, center_y - 15, 60, 30),
            Qt.AlignmentFlag.AlignCenter,
            "DUT"
        )


class MotorTestWindow(QWidget):
    def __init__(self, ssh, parent: "MainWindow"):
        super().__init__()
        self.ssh = ssh
        self.setWindowTitle("Motor Test Window")
        self.setGeometry(150, 150, 800, 450)
        self.main_window: "MainWindow" = parent

        layout = QHBoxLayout()

        self.read_motor_params()

        # NEMA 17 STUFF
        self.nema17_microstep_mode = 1
        self.nema17_direction = 0

        self.nema17_info = InfoBox(title="Nema 17", description="Motor Movement Parameters for Nema 17 (Rotation)",
                                   button_text="Run Command")
        self.nema17_number_of_steps = EntryLine(prompt="Number of steps", default_value=" ")
        self.nema17_speed = EntryLine(prompt="Pulses per second:", default_value=200)
        self.nema17_direction_box = QComboBox(self.nema17_info)
        self.nema17_direction_box.addItems(["Counterclockwise", "Clockwise"])
        self.nema17_direction_box.currentIndexChanged.connect(self.update_direction_17)

        self.nema17_microstep = QComboBox(self.nema17_info)
        self.nema17_microstep.addItems([
            f"{label} ({self.main_window.nema17_full_step_deg / factor:g} deg)"
            for label, factor in (("Full Step", 1), ("1/2 Step", 2),
                                  ("1/4 Step", 4), ("1/8 Step", 8),
                                  ("1/16 Step", 16), ("1/32 Step", 32))
        ])
        self.nema17_microstep.currentIndexChanged.connect(self.update_microstep_17)
        self.test_nema17_button = self.nema17_info.button
        self.test_nema17_button.clicked.connect(self.test_nema17_motor)

        self.nema17_position_label = QLabel()
        self.nema17_position_label.setWordWrap(True)
        self.nema17_info.add_item(self.nema17_position_label)
        self.nema17_info.add_item(self.nema17_number_of_steps)
        self.nema17_info.add_item(self.nema17_speed)
        self.nema17_info.add_item(self.nema17_direction_box)
        self.nema17_info.add_item(self.nema17_microstep)
        layout.addWidget(self.nema17_info)

        # NEMA 23 STUFF
        self.nema23_direction = 0
        self.nema23_steps = 10

        self.nema23_info = InfoBox(title="Nema 23", description="Motor Movement Parameters for Nema 23 (Linear)",
                                   button_text="Run Command")
        self.nema23_number_of_steps = EntryLine(prompt="Number of steps", default_value=" ")
        self.nema23_speed = EntryLine(prompt="Pulses per second:", default_value=200)
        self.nema23_direction_box = QComboBox(self.nema23_info)
        self.nema23_direction_box.addItems(["Backwards", "Forwards"])
        self.nema23_direction_box.currentIndexChanged.connect(self.update_direction_23)
        self.test_nema23_button = self.nema23_info.button
        self.test_nema23_button.clicked.connect(self.test_nema23_motor)

        self.nema23_position_label = QLabel()
        self.nema23_position_label.setWordWrap(True)
        self.nema23_info.add_item(self.nema23_position_label)
        self.nema23_info.add_item(self.nema23_number_of_steps)
        self.nema23_info.add_item(self.nema23_speed)
        self.nema23_info.add_item(self.nema23_direction_box)
        layout.addWidget(self.nema23_info)
        # Shared origin controls sit beneath the two motor panels.
        outer_layout = QVBoxLayout(self)
        outer_layout.addLayout(layout)
        self.origin_status = QLabel()
        self.origin_status.setWordWrap(True)
        outer_layout.addWidget(self.origin_status)
        origin_buttons = QHBoxLayout()
        self.set_origin_button = QPushButton("Set Current Position as Origin")
        self.set_origin_button.clicked.connect(self.main_window.set_current_position_as_origin)
        self.return_origin_button = QPushButton("Return to Origin")
        self.return_origin_button.clicked.connect(self.main_window.return_to_origin)
        origin_buttons.addWidget(self.set_origin_button)
        origin_buttons.addWidget(self.return_origin_button)
        outer_layout.addLayout(origin_buttons)
        self.update_position_labels()

    def update_position_labels(self):
        busy = self.main_window.returning_to_origin or self.main_window.motor_command_pending
        self.set_origin_button.setEnabled(not busy)
        self.return_origin_button.setEnabled(
            not busy and self.main_window.origin_set and all(self.main_window.position_known.values()))
        self.nema17_info.setEnabled(not self.main_window.returning_to_origin)
        self.nema23_info.setEnabled(not self.main_window.returning_to_origin)
        if self.main_window.returning_to_origin:
            status = "Returning to origin: NEMA 23 first, then NEMA 17."
        elif self.main_window.origin_set:
            status = "Origin set for this session. Return order: NEMA 23, then NEMA 17."
        else:
            status = "Align the motors, then set the current position as origin. No movement is made when setting origin."
        self.origin_status.setText(status)
        self.nema17_position_label.setText(
            f"Current commanded angle: {self.main_window.nema17_position_deg % 360:.6f} deg\n"
            f"Total rotation: {self.main_window.nema17_position_deg:+.6f} deg")
        self.nema23_position_label.setText(
            f"Horizontal position: {self.main_window.nema23_position_steps:+d} steps")
        for motor, label in (("nema17", self.nema17_position_label),
                             ("nema23", self.nema23_position_label)):
            if not self.main_window.position_known[motor]:
                label.setText("POSITION UNKNOWN — last successful-command total:\n" + label.text())

    def read_motor_params(self):
        motor_data = (self.main_window.motor_config
                      if hasattr(self, "main_window") else self.motor_config)

        self.nema17_dir_pin = motor_data["nema17"]["dir"]
        self.nema17_en_pin = motor_data["nema17"]["enable"]
        self.nema17_step_pin = motor_data["nema17"]["step"]
        self.nema17_m0_pin = motor_data["nema17"]["m0"]
        self.nema17_m1_pin = motor_data["nema17"]["m1"]
        self.nema17_m2_pin = motor_data["nema17"]["m2"]

        self.nema23_dir_pin = motor_data["nema23"]["dir"]
        self.nema23_step_pin = motor_data["nema23"]["step"]
        self.nema23_en_pin = motor_data["nema23"]["enable"]
        self.main_window.log("Loaded motor pin settings")

    def test_nema17_motor(self):
        try:
            num_steps = int(self.nema17_number_of_steps.text().strip())
            speed = int(self.nema17_speed.text().strip())

            if num_steps < 0 or speed <= 0:
                raise ValueError()

        except ValueError:
            self.main_window.log(
                "Enter a nonnegative pulse count and a positive speed.",
                "error"
            )
            return

        self.main_window.move_nema17(
            dir=self.nema17_direction,
            step_count=num_steps,
            microsteps=self.nema17_microstep_mode,
            pulses_per_second=speed
        )

    def test_nema23_motor(self):
        try:
            num_steps = int(self.nema23_number_of_steps.text().strip())
            speed = int(self.nema23_speed.text().strip())

            if num_steps < 0 or speed <= 0:
                raise ValueError()

        except ValueError:
            self.main_window.log(
                "Enter a nonnegative pulse count and a positive speed.",
                "error"
            )
            return

        self.main_window.move_nema23(
            dir=self.nema23_direction,
            step_count=num_steps,
            pulses_per_second=speed
        )

    def update_microstep_17(self):
        self.nema17_microstep_mode = 2 ** int(self.nema17_microstep.currentIndex())
        self.main_window.log(f"Nema 17 microstep mode set to {self.nema17_microstep.currentText()}")

    def update_direction_17(self):
        self.nema17_direction = int(self.nema17_direction_box.currentIndex())
        self.main_window.log(f"Nema 17 direction set to {self.nema17_direction_box.currentText()}")

    def update_direction_23(self):
        self.nema23_direction = int(self.nema23_direction_box.currentIndex())
        self.main_window.log(f"Nema 23 direction set to {self.nema23_direction_box.currentText()}")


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
        self.position_known = {"nema17": True, "nema23": True}
        self.origin_set = False
        self.returning_to_origin = False
        self.origin_queue = []
        self._origin_dispatch = False

        # DUT testing state
        self.device_locations_q = []
        self.total_device_locations = 12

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

        self.theme_select = QPushButton("Switch Color Theme")
        self.theme_select.clicked.connect(self.apply_theme)
        self.title_layout = QVBoxLayout()
        self.title_layout.addWidget(self.header_text)
        self.title_layout.addWidget(self.subheader_text)
        self.frame_layout.addLayout(self.title_layout, 10)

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
            default_value="35.12.214.74"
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
        self.password_box.entry.setEchoMode(QLineEdit.EchoMode.Normal)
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

        # NEMA 23
        self.nema23_info = QGroupBox("NEMA 23 Connections")

        self.en_23 = EntryLine("EN Pin:", 24)
        self.dir_23 = EntryLine("DIR Pin:", 22)
        self.step_23 = EntryLine("STEP Pin:", 23)

        self.nema23_layout = QVBoxLayout(self.nema23_info)

        self.nema23_layout.addWidget(self.en_23)
        self.nema23_layout.addWidget(self.dir_23)
        self.nema23_layout.addWidget(self.step_23)

        # NEMA 17
        self.nema17_info = QGroupBox("NEMA 17 Connections")

        self.en_17 = EntryLine("EN Pin:", 5)
        self.dir_17 = EntryLine("DIR Pin:", 6)
        self.step_17 = EntryLine("STEP Pin:", 26)

        self.M0_17 = EntryLine("M0:", 14)
        self.M1_17 = EntryLine("M1:", 15)
        self.M2_17 = EntryLine("M2:", 18)

        self.nema17_layout = QHBoxLayout(self.nema17_info)

        self.nema17_general_params_layout = QVBoxLayout()
        self.nema17_microstepping_layout = QVBoxLayout()

        self.nema17_general_params_layout.addWidget(self.en_17)
        self.nema17_general_params_layout.addWidget(self.dir_17)
        self.nema17_general_params_layout.addWidget(self.step_17)

        self.nema17_microstepping_layout.addWidget(self.M0_17)
        self.nema17_microstepping_layout.addWidget(self.M1_17)
        self.nema17_microstepping_layout.addWidget(self.M2_17)

        self.nema17_layout.addLayout(self.nema17_general_params_layout)
        self.nema17_layout.addLayout(self.nema17_microstepping_layout)

        # Put both motors side by side
        self.motor_info = QHBoxLayout()

        self.motor_info.addWidget(self.nema23_info)
        self.motor_info.addWidget(self.nema17_info)

        self.set_motor_pin_info_button = QPushButton("Set Pins")
        self.set_motor_pin_info_button.clicked.connect(self.save_motor_pins)

        self.test_motors_button = self.motor_pin_setup.button
        self.test_motors_button.clicked.connect(self.open_motor_test_window)
        self.test_motors_button.setEnabled(self.rp_connected and self.motor_pins)

        self.motor_help = QuestionBox(PAGE_1_HELP)


        # Add motor layout into InfoBox
        self.motor_pin_setup.description_row.addWidget(
            self.motor_help,
            0,
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight
        )
        self.motor_pin_setup.add_layout(self.motor_info)
        self.motor_pin_setup.add_item(self.set_motor_pin_info_button)
        self.motor_pin_setup.setEnabled(self.rp_connected)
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

    def connect_rp_function(self):
        if self.returning_to_origin or self.motors_busy() or (
                getattr(self, "worker", None) is not None and self.worker.isRunning()):
            self.log("Wait for the active command or connection.", "warning")
            return
        ip = self.ip_address_box.text().strip()
        username = self.username_box.text().strip()
        password = self.password_box.text()
        try:
            port = int(self.ssh_port_box.text().strip())
            if not ip or not username or not password or not 1 <= port <= 65535:
                raise ValueError()
        except ValueError:
            self.log("Enter host, username, password, and a port between 1 and 65535.", "error")
            return
        self.worker = ConnectWorker(ip, port, username, password)
        self.worker.success.connect(self.rp_connection_success)
        self.worker.error.connect(self.rp_connection_error)
        self.worker.finished.connect(lambda: self.rp_connect_button.setEnabled(True))
        self.rp_connect_button.setEnabled(False)
        self.log("Connecting to Raspberry Pi over SSH...")
        self.worker.start()

    def rp_connection_success(self, ssh):
        if self.ssh is not None:
            self.ssh.close()
        self.ssh = ssh
        self.rp_connected = True
        self.rp_connect_button.setText("Reconnect")
        self.motor_pin_setup.setEnabled(True)
        self.testing_setup.setEnabled(self.motor_pins)
        self.log("Connected to Raspberry Pi.", "success")
        self.update_navigation()
        #self.pages.setCurrentIndex(1)

    def rp_connection_error(self, message):
        # A failed replacement connection leaves a previous live session intact.
        self.log(f"Connection failed: {message}", "error")

    def save_motor_pins(self):
        if self.returning_to_origin or self.motor_command_pending:
            self.log("Wait until movement finishes before changing pins.", "warning")
            return
        self.log("Saving motor pin settings")

        try:
            en17 = int(self.en_17.text())
            dir17 = int(self.dir_17.text())
            step17 = int(self.step_17.text())
            self.log(f"Nema 17 Connections: enable pin: {en17}, dir pin: {dir17}, step pin: {step17}")
            m0 = int(self.M0_17.text())
            m1 = int(self.M1_17.text())
            m2 = int(self.M2_17.text())
            self.log(f"Nema 17 Microstep Connections: M0 pin: {m0}, M1 pin: {m1}, M2 pin: {m2}")
            en23 = int(self.en_23.text())
            step23 = int(self.step_23.text())
            dir23 = int(self.dir_23.text())
            self.log(f"Nema 23 Connections: enable pin: {en23}, dir pin: {dir23}, step pin: {step23}")

            config = {
                "nema17": {
                    "dir": dir17,
                    "step": step17,
                    "enable": en17,
                    "m0": m0,
                    "m1": m1,
                    "m2": m2
                },
                "nema23": {
                    "dir": dir23,
                    "step": step23,
                    "enable": en23
                }
            }

            pins = [en17, dir17, step17, m0, m1, m2, en23, dir23, step23]
            if any(pin < 0 or pin > 27 for pin in pins) or len(set(pins)) != len(pins):
                raise ValueError("Use distinct BCM GPIO numbers from 0 through 27")
            config_path = Path(__file__).resolve().with_name("motor_pin_config.json")
            config_path.write_text(json.dumps(config, indent=4), encoding="utf-8")
            self.motor_config = config

        except ValueError as e:
            self.log(f"Invalid pin configuration: {e}", "error")
            return

        except OSError as e:
            self.log(f"Could not save file: {e}", "error")
            return

        self.log("Motor pin settings saved!", "success")
        self.motor_pins = True
        self.test_motors_button.setEnabled(self.rp_connected and self.motor_pins)
        self.read_motor_params()
        self.update_navigation()

    def read_motor_params(self):
        motor_data = (self.main_window.motor_config
                      if hasattr(self, "main_window") else self.motor_config)

        self.nema17_dir_pin = motor_data["nema17"]["dir"]
        self.nema17_en_pin = motor_data["nema17"]["enable"]
        self.nema17_step_pin = motor_data["nema17"]["step"]
        self.nema17_m0_pin = motor_data["nema17"]["m0"]
        self.nema17_m1_pin = motor_data["nema17"]["m1"]
        self.nema17_m2_pin = motor_data["nema17"]["m2"]

        self.nema23_dir_pin = motor_data["nema23"]["dir"]
        self.nema23_step_pin = motor_data["nema23"]["step"]
        self.nema23_en_pin = motor_data["nema23"]["enable"]

        self.motor_pins = True
        self.testing_setup.setEnabled(self.rp_connected and self.motor_pins)

    def open_motor_test_window(self):
        if getattr(self, "motor_window", None) is not None:
            self.motor_window.show()
            self.motor_window.raise_()
            return
        self.motor_window = MotorTestWindow(self.ssh, parent=self)
        self.motor_window.show()

    def move_nema17(self, dir=1, step_count=200, microsteps=4, pulses_per_second=200):
        if self.returning_to_origin and not self._origin_dispatch:
            self.log("Return to origin is in progress.", "warning")
            return
        if self.ssh is None:
            self.log("Not connected to Raspberry Pi", "error")
            return

        if self.motor_command_pending or (self.motor_worker is not None and self.motor_worker.isRunning()):
            self.log("Motor command already running", "warning")
            return

        self.motor_worker = Nema17Worker(ssh=self.ssh,
                                         en_pin=self.nema17_en_pin, dir_pin=self.nema17_dir_pin,
                                         step_pin=self.nema17_step_pin, m0_pin=self.nema17_m0_pin,
                                         m1_pin=self.nema17_m1_pin, m2_pin=self.nema17_m2_pin,
                                         direction=dir, steps=step_count, microstepping_mode=microsteps,
                                         pps=pulses_per_second)

        if dir == 1:
            direction_label = "clockwise"
        else:
            direction_label = "counterclockwise"
        deg = self.nema17_full_step_deg / microsteps
        self.log(
            f"Moving NEMA17 {direction_label} by {step_count} steps, microstep = {microsteps} = {deg:.3f} degrees per step")

        self.motor_worker.success.connect(
            lambda msg, delta=(1 if dir == 1 else -1) * step_count * deg:
            self.motor_move_completed("nema17", delta, msg)
        )

        self.motor_worker.error.connect(
            lambda msg: self.motor_move_failed("nema17", msg)
        )

        self.motor_worker.finished.connect(
            lambda: self.log("NEMA 17 worker finished", "info")
        )

        self.motor_worker.finished.connect(self.motor_thread_finished)
        self.motor_command_pending = True
        self.refresh_position_displays()
        self.motor_worker.start()

    def move_nema23(self, dir=1, step_count=200, pulses_per_second=200):
        if self.returning_to_origin and not self._origin_dispatch:
            self.log("Return to origin is in progress.", "warning")
            return
        if self.ssh is None:
            self.log("Not connected to Raspberry Pi", "error")
            return

        if self.motor_command_pending or (self.motor_worker is not None and self.motor_worker.isRunning()):
            self.log("Motor command already running", "warning")
            return

        self.motor_worker = Nema23Worker(ssh=self.ssh,
                                         en_pin=self.nema23_en_pin, dir_pin=self.nema23_dir_pin,
                                         step_pin=self.nema23_step_pin,
                                         direction=dir, steps=step_count, pps=pulses_per_second)

        if dir == 1:
            direction_label = "forwards"
        else:
            direction_label = "backwards"
        self.log(f"Moving NEMA23 {direction_label} by {step_count} steps")

        self.motor_worker.success.connect(
            lambda msg, delta=(1 if dir == 1 else -1) * step_count:
            self.motor_move_completed("nema23", delta, msg)
        )

        self.motor_worker.error.connect(
            lambda msg: self.motor_move_failed("nema23", msg)
        )

        self.motor_worker.finished.connect(
            lambda: self.log("NEMA 23 worker finished", "info")
        )

        self.motor_worker.finished.connect(self.motor_thread_finished)
        self.motor_command_pending = True
        self.refresh_position_displays()
        self.motor_worker.start()

    def motors_busy(self):
        return self.motor_command_pending or (
                self.motor_worker is not None and self.motor_worker.isRunning())

    def set_current_position_as_origin(self):
        if self.returning_to_origin or self.motors_busy():
            self.log("Wait until movement finishes before setting origin.", "warning")
            return
        # This defines a new software reference; it does not move or home hardware.
        self.nema17_position_deg = 0.0
        self.nema23_position_steps = 0
        self.position_known = {"nema17": True, "nema23": True}
        self.origin_set = True
        self.dut_selector.set_angle(0.0)
        self.refresh_current_device_label()
        self.log("Origin set: NEMA 17 = 0 deg; NEMA 23 = 0 steps. DUT 1 is at the top of the visualizer.", "success")
        self.refresh_position_displays()
        self.log_motor_positions()

    def return_to_origin(self):
        if self.returning_to_origin or self.motors_busy():
            self.log("Wait until movement finishes before returning to origin.", "warning")
            return
        if not self.origin_set:
            self.log("Set the current position as origin first.", "warning")
            return
        if not all(self.position_known.values()):
            self.log("Cannot return automatically while a motor position is unknown. Establish a new origin first.",
                     "error")
            return
        if self.ssh is None or not self.rp_connected or not self.motor_pins:
            self.log("Connect the Pi and set the motor pins first.", "error")
            return
        # Return linear axis first, then unwind the accumulated rotation.
        self.origin_queue = []
        linear_delta = -self.nema23_position_steps
        if linear_delta:
            self.origin_queue.append(("nema23", int(linear_delta)))
        # Finest supported microstep preserves positions reached in any available mode.
        rotation_tick = self.nema17_full_step_deg / 32
        rotation_pulses = round(-self.nema17_position_deg / rotation_tick)
        if rotation_pulses:
            self.origin_queue.append(("nema17", rotation_pulses))
        self.returning_to_origin = True
        self.log("Returning to origin: NEMA 23 first, then NEMA 17 (1/32 step).", "info")
        self.refresh_position_displays()
        self.dispatch_origin_move()

    def dispatch_origin_move(self):
        if not self.returning_to_origin:
            return
        if self.motors_busy():
            return
        if not self.origin_queue:
            self.returning_to_origin = False
            self.log("Return to origin complete (commanded positions).", "success")
            self.refresh_position_displays()
            self.log_motor_positions()
            return
        motor, delta = self.origin_queue.pop(0)
        self._origin_dispatch = True
        try:
            if motor == "nema23":
                self.move_nema23(dir=1 if delta > 0 else 0, step_count=abs(delta))
            else:
                self.move_nema17(dir=1 if delta > 0 else 0, step_count=abs(delta), microsteps=32)
        finally:
            self._origin_dispatch = False
        if not self.motor_command_pending:
            self.origin_queue.clear()
            self.returning_to_origin = False
            self.log("Return to origin stopped: movement could not be started.", "error")
            self.refresh_position_displays()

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

    def motor_thread_finished(self):
        self.refresh_position_displays()
        if self.returning_to_origin:
            QTimer.singleShot(0, self.dispatch_origin_move)

    def motor_move_completed(self, motor, delta, message):
        def finish_move():
            self.motor_command_pending = False
            self.log(message, "success")
            self.refresh_position_displays()
            self.log_motor_positions()

            if self.returning_to_origin:
                QTimer.singleShot(0, self.dispatch_origin_move)

        if motor == "nema17":
            self.nema17_position_deg += delta

            start_angle = self.dut_selector.angle_deg
            animation = QVariantAnimation(self)
            animation.setStartValue(start_angle)
            animation.setEndValue(start_angle + delta)
            animation.setDuration(360)
            animation.valueChanged.connect(self.dut_selector.set_angle)
            animation.finished.connect(finish_move)
            animation.finished.connect(animation.deleteLater)
            animation.start()
        else:
            self.nema23_position_steps += delta
            finish_move()

    def log_motor_positions(self):
        for motor, known in self.position_known.items():
            if not known:
                self.log(
                    f"{motor.upper()}: POSITION UNKNOWN after command failure; retained total below is not current position.",
                    "warning")
        self.log(
            f"[COMMANDED POSITION] NEMA 17: {self.nema17_position_deg:+.6f} deg "
            f"(orientation {self.nema17_position_deg % 360:.6f} deg); "
            f"NEMA 23 horizontal position: {self.nema23_position_steps:+d} steps. "
            "Relative to current origin (startup zero until set); CW/forwards are positive.",
            "info"
        )

    def motor_move_failed(self, motor, message):
        if self.returning_to_origin:
            self.origin_queue.clear()
            self.returning_to_origin = False
            self.log("Return to origin stopped because a movement failed.", "error")
        self.motor_command_pending = False
        self.position_known[motor] = False
        self.refresh_current_device_label()
        self.log(message, "error")
        self.log(
            f"{motor.upper()} position is now UNKNOWN: a failed command may have moved partway. "
            "The number retained is the last successful-command total, not a reliable current position.",
            "warning")
        self.refresh_position_displays()
        self.log_motor_positions()

    def closeEvent(self, event):
        workers = (getattr(self, "worker", None), self.motor_worker)
        if self.returning_to_origin or self.motor_command_pending or any(
                w is not None and w.isRunning() for w in workers):
            self.log("Wait for the active connection or motor command before closing.", "warning")
            event.ignore()
            return
        if getattr(self, "motor_window", None) is not None:
            self.motor_window.close()
        if self.ssh is not None:
            self.ssh.close()
        super().closeEvent(event)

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
