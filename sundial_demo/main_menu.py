"""Sundial fixture GUI.

Run it with:   python main_menu.py          (starts in simulated-rig mode)
               python main_menu.py --pi     (starts in Raspberry Pi mode)

Simulated mode needs only PyQt6. Raspberry Pi mode also needs Paramiko and
motor_controller.py installed on the Pi.
"""
import math
import sys
import time
from html import escape

from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton,
    QSizePolicy, QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem,
    QTextEdit, QVBoxLayout, QWidget,
)

from hardware_config import load
from pin_editor import GROUPS, PinEditor
from workers import ControllerWorker, SimulatedControllerWorker

try:
    from help_text import PAGE_0_HELP, PAGE_1_HELP, PAGE_2_HELP
except ImportError:
    PAGE_0_HELP = ("Simulated rig runs motor_controller.py on this computer against a model of the "
                   "fixture, so you can try every step without hardware.\n\n"
                   "Raspberry Pi mode uploads hardware_config.json over SSH and starts the "
                   "controller on the Pi.")
    PAGE_1_HELP = ("Pin assignments live in hardware_config.json and are sent to the controller "
                   "each time you connect. Disconnect before editing them.\n\n"
                   "Calibrate system retracts the slide to the rear limit, turns the board until "
                   "DUT 1 is home, moves the slide to the front limit while counting pulses, then "
                   "retracts again. The measured travel plus a margin becomes the limit for every "
                   "slide move, so a stalled or jammed slide is caught instead of running on.")
    PAGE_2_HELP = ("1. Calibrate home (only needed again after a stop): the slide retracts and the "
                   "board turns until DUT 1 is at the station.\n2. Click board positions to queue them, in the order you want "
                   "them tested.\n3. Start positioning. After each test, press Next DUT.")


# ---------------------------------------------------------------- theme
THEMES = {
    "dark": {
        "bg": "#1B222A", "surface": "#232C36", "raised": "#2C3743", "line": "#3A4651",
        "text": "#E6E9EC", "muted": "#94A1AD", "faint": "#5D6A76",
        "brass": "#D4A24C", "brass_hover": "#E2B562", "on_brass": "#1B222A", "brass_text": "#E0B15E",
        "ok": "#5DB386", "fault": "#E0614E", "fault_hover": "#EA7462", "warn": "#E3C25B",
        "sense": "#7DB0D9", "log_bg": "#161C22", "select": "#3B4957",
        "tested": "#5E5442", "on_tested": "#D6CDB8",
    },
    "light": {
        "bg": "#E3E7EA", "surface": "#F4F6F7", "raised": "#FFFFFF", "line": "#C5CDD4",
        "text": "#1C252E", "muted": "#566370", "faint": "#9AA5AF",
        "brass": "#D4A24C", "brass_hover": "#C8933A", "on_brass": "#1C252E", "brass_text": "#8A5F14",
        "ok": "#2E8A5C", "fault": "#C8412E", "fault_hover": "#B23624", "warn": "#9C7A10",
        "sense": "#2F6E9F", "log_bg": "#1E262E", "select": "#D9E1E7",
        "tested": "#DCCFB2", "on_tested": "#6B5528",
    },
}
THEME = dict(THEMES["dark"])
FONTS = {"ui": "Sans Serif", "mono": "Monospace"}


def pick_fonts():
    available = set(QFontDatabase.families())

    def first(*names):
        return next((n for n in names if n in available), names[-1])

    FONTS["ui"] = first("Bahnschrift", "DIN Alternate", "Barlow", "Segoe UI", "Helvetica Neue",
                        "Ubuntu", "DejaVu Sans", "Sans Serif")
    FONTS["mono"] = first("Cascadia Mono", "Consolas", "SF Mono", "Menlo", "JetBrains Mono",
                          "DejaVu Sans Mono", "Monospace")


def make_button(text, kind=None):
    button = QPushButton(text)
    if kind:
        button.setProperty("kind", kind)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def stylesheet(c):
    ui, mono = FONTS["ui"], FONTS["mono"]
    return f"""
    QWidget {{ color: {c['text']}; font-family: "{ui}"; font-size: 13px; }}
    QMainWindow, QDialog, QWidget#motorWindow {{ background: {c['bg']}; }}
    QWidget#body, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}

    QFrame#topBar {{ background: {c['surface']}; border-bottom: 1px solid {c['line']}; }}
    QLabel#wordmark {{ font-size: 21px; font-weight: 600; letter-spacing: 2px; }}
    QLabel#tagline {{ color: {c['muted']}; font-size: 12px; }}
    QLabel#modeBadge {{ color: {c['brass_text']}; border: 1px solid {c['brass']};
        border-radius: 3px; padding: 2px 8px; font-size: 12px; }}

    QFrame#card {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 6px; }}
    QFrame#card:disabled {{ background: transparent; border: 1px dashed {c['line']}; }}
    QLabel#cardTitle {{ font-size: 17px; font-weight: 600; }}
    QLabel#cardText {{ color: {c['muted']}; }}
    QLabel#panelTitle {{ font-size: 15px; font-weight: 600; }}
    QLabel#sectionTitle {{ font-size: 14px; font-weight: 600; }}
    QLabel#readoutName {{ color: {c['muted']}; }}
    QLabel#readout {{ font-size: 16px; }}
    QLabel#fieldLabel {{ color: {c['muted']}; }}
    QLabel:disabled {{ color: {c['faint']}; }}
    QFrame#rule {{ background: {c['line']}; max-height: 1px; min-height: 1px; border: none; }}

    QPushButton {{ background: {c['raised']}; border: 1px solid {c['line']}; border-radius: 4px;
        padding: 7px 14px; }}
    QPushButton:hover {{ border-color: {c['muted']}; }}
    QPushButton:pressed {{ background: {c['select']}; }}
    QPushButton:focus {{ border-color: {c['brass']}; }}
    QPushButton:disabled {{ color: {c['faint']}; background: transparent; border-color: {c['line']}; }}
    QPushButton[kind="primary"] {{ background: {c['brass']}; border-color: {c['brass']};
        color: {c['on_brass']}; font-weight: 600; }}
    QPushButton[kind="primary"]:hover {{ background: {c['brass_hover']}; border-color: {c['brass_hover']}; }}
    QPushButton[kind="primary"]:disabled {{ background: transparent; color: {c['faint']}; border-color: {c['line']}; }}
    QPushButton[kind="outline"] {{ background: transparent; border-color: {c['brass']}; color: {c['brass_text']}; font-weight: 600; }}
    QPushButton[kind="outline"]:hover {{ background: {c['select']}; }}
    QPushButton[kind="outline"]:disabled {{ color: {c['faint']}; border-color: {c['line']}; }}
    QPushButton[kind="danger"] {{ background: {c['fault']}; border-color: {c['fault']}; color: #FFFFFF;
        font-weight: 600; padding: 7px 18px; }}
    QPushButton[kind="danger"]:hover {{ background: {c['fault_hover']}; border-color: {c['fault_hover']}; }}
    QPushButton[kind="quiet"] {{ background: transparent; border: 1px solid transparent; color: {c['muted']}; }}
    QPushButton[kind="quiet"]:hover {{ color: {c['text']}; border-color: {c['line']}; }}
    QPushButton[kind="help"] {{ background: transparent; border: 1px solid {c['line']}; border-radius: 11px;
        color: {c['muted']}; padding: 0; min-width: 22px; max-width: 22px; min-height: 22px; max-height: 22px; }}
    QPushButton[kind="help"]:hover {{ color: {c['text']}; border-color: {c['muted']}; }}
    QPushButton[kind="segment"] {{ background: transparent; border: 1px solid {c['line']}; border-radius: 0;
        padding: 8px 16px; color: {c['muted']}; }}
    QPushButton[kind="segment"]:checked {{ background: {c['raised']}; color: {c['text']};
        border-color: {c['brass']}; font-weight: 600; }}
    QPushButton[kind="segment"]:disabled {{ color: {c['faint']}; }}

    QPushButton#dutPosition {{ background: {c['raised']}; border: 1px solid {c['line']}; border-radius: 16px;
        padding: 0; font-weight: 600; }}
    QPushButton#dutPosition:hover {{ border-color: {c['brass']}; }}
    QPushButton#dutPosition:checked {{ background: {c['brass']}; border-color: {c['brass']}; color: {c['on_brass']}; }}
    QPushButton#dutPosition[state="tested"] {{ background: {c['tested']}; border-color: {c['tested']};
        color: {c['on_tested']}; }}
    QPushButton#dutPosition[state="active"] {{ background: {c['brass']}; border: 2px solid {c['text']};
        color: {c['on_brass']}; }}
    QPushButton#dutPosition:disabled {{ background: {c['surface']}; color: {c['faint']}; border-color: {c['line']}; }}

    QLineEdit, QComboBox {{ background: {c['raised']}; border: 1px solid {c['line']}; border-radius: 4px;
        padding: 6px 8px; selection-background-color: {c['brass']}; selection-color: {c['on_brass']}; }}
    QLineEdit:focus, QComboBox:focus {{ border-color: {c['brass']}; }}
    QLineEdit:disabled, QComboBox:disabled {{ color: {c['faint']}; background: transparent; }}
    QComboBox QAbstractItemView {{ background: {c['raised']}; border: 1px solid {c['line']};
        selection-background-color: {c['select']}; selection-color: {c['text']}; }}

    QTableWidget {{ background: {c['raised']}; alternate-background-color: {c['surface']};
        border: 1px solid {c['line']}; border-radius: 4px; gridline-color: {c['line']};
        selection-background-color: {c['select']}; selection-color: {c['text']}; }}
    QTableWidget:disabled {{ color: {c['faint']}; background: transparent; }}
    QHeaderView::section {{ background: {c['surface']}; color: {c['muted']}; border: none;
        border-bottom: 1px solid {c['line']}; padding: 6px 8px; }}

    QTextEdit#logOutput {{ background: {c['log_bg']}; color: #D8DEE3; border: 1px solid {c['line']};
        border-radius: 6px; padding: 8px 10px; font-family: "{mono}"; font-size: 12px; }}
    QSplitter::handle {{ background: transparent; height: 10px; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {c['line']}; border-radius: 3px; min-height: 24px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QMessageBox QLabel {{ color: {c['text']}; }}
    QToolTip {{ background: {c['raised']}; color: {c['text']}; border: 1px solid {c['line']}; padding: 4px; }}
    """


# ---------------------------------------------------------------- small widgets
class QuestionBox(QPushButton):
    def __init__(self, info="", title="How this step works"):
        super().__init__("?")
        self.info, self.title = info, title
        self.setProperty("kind", "help")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(title)
        self.clicked.connect(lambda: QMessageBox.information(self, self.title, self.info))


def rule():
    line = QFrame()
    line.setObjectName("rule")
    return line


class EntryLine(QWidget):
    def __init__(self, prompt="", default_value=""):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(prompt)
        self.label.setObjectName("fieldLabel")
        self.label.setFixedWidth(150)
        self.entry = QLineEdit(str(default_value))
        layout.addWidget(self.label)
        layout.addWidget(self.entry, 1)

    def text(self):
        return self.entry.text()


class InfoBox(QFrame):
    """A step card: title, short explanation, content area and an optional main button."""

    def __init__(self, title="", description="", button_text=None, opacity=None):
        super().__init__()
        self.setObjectName("card")
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(22, 18, 22, 18)
        self.main_layout.setSpacing(12)

        self.description_row = QHBoxLayout()
        text_col = QVBoxLayout()
        text_col.setSpacing(4)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("cardTitle")
        self.description_label = QLabel(description)
        self.description_label.setObjectName("cardText")
        self.description_label.setWordWrap(True)
        text_col.addWidget(self.title_label)
        text_col.addWidget(self.description_label)
        self.description_row.addLayout(text_col, 1)
        self.main_layout.addLayout(self.description_row)

        self.entry_boxes = QVBoxLayout()
        self.entry_boxes.setSpacing(8)
        self.main_layout.addLayout(self.entry_boxes, 1)
        self.button = None
        if button_text is not None:
            self.button = make_button(button_text, "primary")
            row = QHBoxLayout()
            row.addStretch()
            row.addWidget(self.button)
            self.main_layout.addLayout(row)

    # kept for compatibility with older callers
    def set_opacity(self, opacity):
        pass

    def apply_panel_colors(self, normal, disabled):
        pass

    def add_item(self, widget):
        self.entry_boxes.addWidget(widget)

    def add_layout(self, layout):
        self.entry_boxes.addLayout(layout)


class StepRail(QWidget):
    """Numbered progress through the three setup steps; unlocked steps are clickable."""
    stepClicked = pyqtSignal(int)

    def __init__(self, labels):
        super().__init__()
        self.labels = labels
        self.current = 0
        self.unlocked = 1
        self.hit = []
        self.setFixedHeight(44)
        self.setMouseTracking(True)

    def set_state(self, current, unlocked):
        self.current, self.unlocked = current, unlocked
        self.update()

    def mousePressEvent(self, event):
        p = event.position()
        for i, rect in enumerate(self.hit):
            if rect.contains(p) and i < self.unlocked:
                self.stepClicked.emit(i)

    def paintEvent(self, event):
        c = THEME
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(self.font())
        x, cy, r = 4.0, self.height() / 2, 11
        self.hit = []
        for i, label in enumerate(self.labels):
            done, here, open_ = i < self.current, i == self.current, i < self.unlocked
            ring = c["brass"] if (done or here) else (c["muted"] if open_ else c["line"])
            painter.setPen(QPen(QColor(ring), 1.5))
            painter.setBrush(QColor(c["brass"]) if here else Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(x + r, cy), r, r)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor(c["on_brass"] if here else (c["brass_text"] if done else
                                                              (c["muted"] if open_ else c["faint"]))))
            painter.drawText(QRectF(x, cy - r, 2 * r, 2 * r), Qt.AlignmentFlag.AlignCenter, str(i + 1))
            font.setWeight(QFont.Weight.DemiBold if here else QFont.Weight.Normal)
            painter.setFont(font)
            painter.setPen(QColor(c["text"] if here else (c["muted"] if open_ else c["faint"])))
            tx = x + 2 * r + 8
            width = painter.fontMetrics().horizontalAdvance(label)
            painter.drawText(QRectF(tx, cy - 12, width + 4, 24),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
            self.hit.append(QRectF(x, cy - r - 4, tx + width - x + 4, 2 * r + 8))
            x = tx + width + 16
            if i < len(self.labels) - 1:
                painter.setPen(QPen(QColor(c["brass"] if done else c["line"]), 1.5))
                painter.drawLine(QPointF(x, cy), QPointF(x + 40, cy))
                x += 56


class Lamp(QWidget):
    """One sensor row: a lamp, its name, and its state in words."""

    def __init__(self, name, on_text, off_text, on_role="ok", off_role=None):
        super().__init__()
        self.name, self.on_text, self.off_text = name, on_text, off_text
        self.on_role, self.off_role = on_role, off_role
        self.state = None
        self.setFixedHeight(26)
        self.setMinimumWidth(200)

    def set_state(self, state):
        if state != self.state:
            self.state = state
            self.update()

    def paintEvent(self, event):
        c = THEME
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cy = self.height() / 2
        if self.state is None:
            painter.setPen(QPen(QColor(c["faint"]), 1.2, Qt.PenStyle.DotLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
        else:
            role = self.on_role if self.state else self.off_role
            if role:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(c[role]))
            else:
                painter.setPen(QPen(QColor(c["muted"]), 1.2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(7, cy), 5, 5)
        painter.setPen(QColor(c["text"] if self.isEnabled() else c["faint"]))
        painter.drawText(QRectF(22, 0, self.width() - 22, self.height()),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.name)
        words = "No reading" if self.state is None else (self.on_text if self.state else self.off_text)
        painter.setPen(QColor(c["muted"]))
        painter.drawText(QRectF(0, 0, self.width() - 2, self.height()),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, words)


class SensorPanel(QWidget):
    """Derived states first (what the operator cares about), then each raw sensor."""
    RAW = [("SENSOR7", "Alignment sensor", "Beam blocked", "Clear"),
           ("SENSOR8", "Home sensor", "Beam blocked", "Clear"),
           ("FORWARD_LIMIT", "Front limit", "Pressed", "Open"),
           ("BACKWARD_LIMIT", "Rear limit", "Pressed", "Open")]

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.align = Lamp("DUT at station", "Aligned", "Not aligned", "ok", "fault")
        self.home = Lamp("Home position", "Reached", "Away", "ok", None)
        layout.addWidget(self.align)
        layout.addWidget(self.home)
        layout.addSpacing(6)
        layout.addWidget(rule())
        layout.addSpacing(6)
        self.raw = {}
        for key, name, on, off in self.RAW:
            self.raw[key] = Lamp(name, on, off, "sense", None)
            layout.addWidget(self.raw[key])

    def update_from(self, fields):
        def flag(key):
            return None if key not in fields else fields[key] == "True"
        self.align.set_state(flag("DUT_ALIGNED"))
        self.home.set_state(flag("HOME"))
        for key, lamp in self.raw.items():
            lamp.set_state(flag(key))


class SlideDiagram(QWidget):
    """Side view of the linear axis: the NEMA 23 at the back drives the carriage
    (NEMA 17 + DUT board) along the rail toward the pogo interface board."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(118)
        self.setMinimumWidth(240)
        self.fraction, self.rear, self.front, self.aligned, self.moving = None, None, None, None, False
        self.setToolTip("Slide position. Rear limit at the motor, front limit at the pogo interface board.")

    def set_state(self, fraction, rear, front, aligned, moving):
        state = (fraction, rear, front, aligned, moving)
        if state != (self.fraction, self.rear, self.front, self.aligned, self.moving):
            self.fraction, self.rear, self.front, self.aligned, self.moving = state
            self.update()

    def paintEvent(self, event):
        c = THEME
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        rail_y = h - 30
        small = QFont(self.font())
        small.setPixelSize(11)

        # rail
        p.setPen(QPen(QColor(c["muted"]), 3))
        p.drawLine(QPointF(10, rail_y), QPointF(w - 10, rail_y))

        # NEMA 23 at the back
        p.setPen(QPen(QColor(c["line"]), 1))
        p.setBrush(QColor(c["raised"]))
        p.drawRect(QRectF(4, rail_y - 26, 24, 26))

        # pogo interface board at the front: post, plate and pins facing the DUT
        px = w - 20
        p.drawRect(QRectF(px, rail_y - 74, 12, 74))
        p.setBrush(QColor(c["ok"]))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRect(QRectF(px - 5, rail_y - 70, 5, 44))
        p.setPen(QPen(QColor(c["brass"]), 2))
        for k in range(4):
            y = rail_y - 64 + k * 11
            p.drawLine(QPointF(px - 12, y), QPointF(px - 5, y))

        # limit switches; filled when pressed
        rear_x, front_x = 36, px - 22

        def switch(x, pressed):
            p.setPen(QPen(QColor(c["sense"] if pressed else c["muted"]), 1.4))
            p.setBrush(QColor(c["sense"]) if pressed else Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(x - 4, rail_y - 12, 8, 10))
        switch(rear_x, self.rear)
        switch(front_x, self.front)

        # carriage travels between the switches
        cw = 30
        lo, hi = rear_x + 6, front_x - 6 - cw
        known = self.fraction is not None
        x = lo + (hi - lo) * (min(1.0, max(0.0, self.fraction)) if known else 0.5)
        outline = QPen(QColor(c["text"] if known else c["faint"]), 1.2,
                       Qt.PenStyle.SolidLine if known else Qt.PenStyle.DashLine)
        p.setPen(outline)
        p.setBrush(QColor(c["raised"]) if known else Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(x, rail_y - 8, cw, 10))            # sled
        p.drawRect(QRectF(x + 4, rail_y - 40, 14, 32))       # NEMA 17 tower
        # DUT board seen edge-on, facing the PIB
        p.setBrush(QColor(c["brass"]) if known else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(x + 20, rail_y - 78, 5, 70), 2, 2)
        # photointerrupter on the sled
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["ok"] if self.aligned else c["fault"]) if self.aligned is not None
                   else QColor(c["faint"]))
        p.drawEllipse(QPointF(x + 25, rail_y - 3), 3, 3)

        if self.moving and known:
            p.setPen(QPen(QColor(c["brass"]), 1.6))
            for dx in (0, 6):
                ax = x + cw + 8 + dx
                p.drawLine(QPointF(ax, rail_y - 44), QPointF(ax + 4, rail_y - 40))
                p.drawLine(QPointF(ax + 4, rail_y - 40), QPointF(ax, rail_y - 36))

        p.setFont(small)
        p.setPen(QColor(c["muted"]))
        for label, cx in (("Rear limit", rear_x + 8), ("Front limit", front_x - 14)):
            p.drawText(QRectF(cx - 40, rail_y + 6, 80, 18), Qt.AlignmentFlag.AlignCenter, label)
        p.drawText(QRectF(px - 30, 0, 48, 14), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "PIB")


class StatusPanel(QFrame):
    """Right-hand column: live sensor lamps and position readouts."""

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self.setFixedWidth(310)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)
        title = QLabel("Fixture")
        title.setObjectName("panelTitle")
        layout.addWidget(title)
        self.slide = SlideDiagram()
        layout.addWidget(self.slide)
        layout.addSpacing(4)
        self.sensors = SensorPanel()
        layout.addWidget(self.sensors)
        layout.addSpacing(6)
        layout.addWidget(rule())
        layout.addSpacing(4)
        grid = QGridLayout()
        grid.setVerticalSpacing(8)
        self.values = {}
        for row, (key, name) in enumerate([("station", "At station"), ("rotary", "Board angle"),
                                           ("linear", "Slide"), ("home", "Home reference")]):
            label = QLabel(name)
            label.setObjectName("readoutName")
            value = QLabel("–")
            value.setObjectName("readout")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(label, row, 0)
            grid.addWidget(value, row, 1)
            self.values[key] = value
        layout.addLayout(grid)
        layout.addSpacing(6)
        layout.addWidget(rule())
        layout.addSpacing(4)
        system = QLabel("System")
        system.setObjectName("panelTitle")
        layout.addWidget(system)
        sys_grid = QGridLayout()
        sys_grid.setVerticalSpacing(8)
        for row, (key, name) in enumerate([("travel", "Slide travel"), ("cap", "Slide move limit"),
                                           ("calibrated", "Calibrated")]):
            label = QLabel(name)
            label.setObjectName("readoutName")
            value = QLabel("–")
            value.setObjectName("readout")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            sys_grid.addWidget(label, row, 0)
            sys_grid.addWidget(value, row, 1)
            self.values[key] = value
        self.values["cap"].setToolTip("A slide move that runs this many pulses without reaching its "
                                      "limit switch stops with an error (stall or jam).")
        layout.addLayout(sys_grid)
        layout.addStretch()

    def set_readouts(self, station, rotary_deg, linear_pulses, home_set, live):
        self.values["station"].setText(station)
        self.values["rotary"].setText(f"{rotary_deg:+.1f}°" if live else "–")
        self.values["linear"].setText(f"{linear_pulses} pulses" if live else "–")
        self.values["home"].setText("Set" if home_set else "Not set")

    def set_system(self, travel, cap, calibrated, measured_at):
        self.values["travel"].setText(f"{travel} pulses" if travel else "Not measured")
        self.values["cap"].setText(f"{cap} pulses")
        self.values["calibrated"].setText(f"Yes, {measured_at}" if calibrated else "No")


class DUTSelector(QWidget):
    """The board drawn as a dial. Positions rotate with the board; the gnomon and
    station bracket stay fixed at the bottom, where DUTs mate with the tester."""
    positionSelected = pyqtSignal(int)
    topPositionChanged = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(300, 300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.buttons = []
        self.angle_deg = 0.0
        self.button_group = QButtonGroup(self)
        self.button_group.setExclusive(False)
        for i in range(12):
            button = QPushButton(str(i + 1), self)
            button.setFixedSize(32, 32)
            button.setCheckable(True)
            button.setObjectName("dutPosition")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(f"Queue DUT {i + 1}")
            self.buttons.append(button)
            self.button_group.addButton(button, i + 1)
        self.button_group.idClicked.connect(self.positionSelected.emit)
        self.position_buttons()

    def set_draw_colors(self, colors):  # colours now come from THEME
        self.update()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            self.update()

    def geometry_(self):
        side = min(self.width(), self.height())
        return self.width() / 2, self.height() / 2, side

    def position_buttons(self):
        cx, cy, side = self.geometry_()
        radius = side * 0.35
        # DUT 1 is at the bottom (test station) when the angle is 0; positions increase clockwise.
        board_angle = math.radians(self.angle_deg + 90)
        for i, button in enumerate(self.buttons):
            angle = board_angle + i * (2 * math.pi / len(self.buttons))
            x = cx + radius * math.cos(angle)
            y = cy + radius * math.sin(angle)
            button.move(int(x - button.width() / 2), int(y - button.height() / 2))

    @property
    def top_position(self):
        # Kept under its old name: this is the position currently at the test station (bottom middle).
        spacing = 360 / len(self.buttons)
        slot = math.floor(0.5 - self.angle_deg / spacing)
        return slot % len(self.buttons) + 1

    def set_angle(self, degrees):
        previous_position = self.top_position
        self.angle_deg = degrees % 360
        self.position_buttons()
        self.update()
        if self.top_position != previous_position:
            self.topPositionChanged.emit()

    def resizeEvent(self, event):
        self.position_buttons()
        super().resizeEvent(event)

    def paintEvent(self, event):
        c = THEME
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.45)
        cx, cy, side = self.geometry_()
        centre = QPointF(cx, cy)
        outer = side * 0.47

        # face
        painter.setPen(QPen(QColor(c["line"]), 1.5))
        painter.setBrush(QColor(c["raised"]))
        painter.drawEllipse(centre, outer, outer)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(centre, side * 0.43, side * 0.43)

        # hour ticks between the two rings; they turn with the board
        for k in range(60):
            a = math.radians(self.angle_deg + 90 + k * 6)
            major = k % 5 == 0
            r1, r2 = side * (0.43 if major else 0.445), side * 0.465
            painter.setPen(QPen(QColor(c["muted"] if major else c["faint"]), 1.6 if major else 1))
            painter.drawLine(QPointF(cx + r1 * math.cos(a), cy + r1 * math.sin(a)),
                             QPointF(cx + r2 * math.cos(a), cy + r2 * math.sin(a)))

        # gnomon shadow: fixed, points at the station
        tip = side * 0.27
        shadow = QColor(c["brass"])
        shadow.setAlphaF(0.85)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shadow)
        painter.drawPolygon(QPolygonF([QPointF(cx - 7, cy), QPointF(cx + 7, cy), QPointF(cx, cy + tip)]))
        painter.setBrush(QColor(c["surface"]))
        painter.setPen(QPen(QColor(c["brass"]), 2))
        painter.drawEllipse(centre, 9, 9)

        # station bracket around the bottom position
        sy = cy + side * 0.35
        painter.setPen(QPen(QColor(c["brass"]), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(cx - 23, sy - 23, 46, 46), 23, 23)


# ---------------------------------------------------------------- manual controls
class MotorTestWindow(QWidget):
    def __init__(self, ssh, parent):
        super().__init__()
        self.main_window = parent
        self.setObjectName("motorWindow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowTitle("Manual motor controls")
        self.resize(760, 640)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        cards = QHBoxLayout()
        cards.setSpacing(14)
        for m, title, text in (("17", "Board (NEMA 17)", "Turns the DUT board. Only moves with the slide at the rear limit."),
                               ("23", "Slide (NEMA 23)", "Moves the DUT board toward the pogo interface board. Forward needs a DUT aligned.")):
            panel = InfoBox(title, text, "Move")
            panel.button.setProperty("kind", "")
            count = EntryLine("Pulses", 160 if m == "17" else 100)
            count.label.setFixedWidth(90)
            direction = QComboBox()
            direction.addItems(["CW", "CCW"] if m == "17" else ["FORWARD", "BACKWARD"])
            dir_row = QHBoxLayout()
            dir_label = QLabel("Direction")
            dir_label.setObjectName("fieldLabel")
            dir_label.setFixedWidth(90)
            dir_row.addWidget(dir_label)
            dir_row.addWidget(direction, 1)
            panel.add_item(count)
            panel.add_layout(dir_row)
            panel.button.clicked.connect(
                lambda _, m=m, c=count, d=direction: parent.manual_move(m, c.text(), d.currentText()))
            jog_row = QHBoxLayout()
            for label in (("CW", "CCW") if m == "17" else ("FORWARD", "BACKWARD")):
                jog = make_button("Hold to jog " + label.lower())
                jog.setAutoRepeat(False)
                jog.pressed.connect(lambda m=m, d=label: parent.start_jog(m, d))
                jog.released.connect(parent.end_jog)
                jog_row.addWidget(jog)
            panel.add_layout(jog_row)
            cards.addWidget(panel)
        root.addLayout(cards)

        status_card = QFrame()
        status_card.setObjectName("card")
        status_layout = QVBoxLayout(status_card)
        status_layout.setContentsMargins(18, 14, 18, 14)
        self.status = QLabel()
        self.status.setObjectName("cardText")
        self.status.setWordWrap(True)
        self.sensor_panel = SensorPanel()
        status_layout.addWidget(self.sensor_panel)
        status_layout.addWidget(self.status)
        root.addWidget(status_card)

        actions = QHBoxLayout()
        calibrate = make_button("Calibrate home", "outline")
        calibrate.setObjectName("calibrateButton")
        calibrate.clicked.connect(parent.calibrate_home)
        actions.addWidget(calibrate)
        for label, fn in [("Align DUT", parent.align_dut),
                          ("Advance to front limit", parent.advance_to_limit),
                          ("Return to origin", parent.return_to_origin)]:
            button = make_button(label)
            button.clicked.connect(fn)
            actions.addWidget(button)
        actions.addStretch()
        stop = make_button("Stop all", "danger")
        stop.clicked.connect(parent.stop_all)
        actions.addWidget(stop)
        root.addLayout(actions)
        root.addStretch()
        self.update_position_labels()

    def event(self, event):
        if event.type() in (QEvent.Type.WindowDeactivate, QEvent.Type.Hide, QEvent.Type.Close):
            self.main_window.end_jog()
        return super().event(event)

    def update_position_labels(self):
        self.status.setText(self.main_window.position_text())
        self.sensor_panel.update_from(self.main_window.status_fields)


# ---------------------------------------------------------------- main window
# Slide moves stop with an error if they run this far without reaching their limit switch.
# Until the travel is measured, a generous fallback is used (and for the measuring move itself).
FALLBACK_MAX_STEPS = 7000
TRAVEL_MARGIN = 0.15        # measured travel + 15 %
TRAVEL_MARGIN_MIN = 40      # but at least 40 pulses of slack
CAL_STAGES = ["Retract to the rear limit", "Turn the board to home",
              "Move to the front limit and count pulses", "Return to the rear limit"]


class MainWindow(QMainWindow):
    def __init__(self, sim_mode=True):
        super().__init__()
        self.setWindowTitle("Sundial")
        self.setGeometry(100, 100, 1280, 820)
        self.sim_mode = sim_mode
        self.theme_name = "dark"
        THEME.update(THEMES[self.theme_name])

        self.central_widget = QWidget()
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
        self.dut_queue = []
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
        self.slide_travel = None          # measured pulses, rear limit to front limit
        self.travel_measured_at = None
        self.system_calibrated = False    # calibration done during this connection
        self.calibrating = False
        self.cal_stage, self.cal_failed = None, False
        self.tested = set()
        self._dut_states = {}
        self.jog_timer = QTimer(self)
        self.jog_timer.setInterval(150)
        self.jog_timer.timeout.connect(self.keep_jog)
        self.ppr = 1600
        self.command_timer = QTimer(self)
        self.command_timer.setSingleShot(True)
        self.command_timer.timeout.connect(self.command_timeout)

        self.init_ui()
        self.apply_theme(self.theme_name)
        self.set_mode(self.sim_mode)
        self.log("Ready. Choose simulated rig or Raspberry Pi, then connect.")

    # ------------------------------------------------------------ theme
    def apply_theme(self, name=None):
        if not isinstance(name, str):  # toggled from the button
            name = "light" if self.theme_name == "dark" else "dark"
        self.theme_name = name
        THEME.clear()
        THEME.update(THEMES[name])
        app = QApplication.instance()
        app.setStyleSheet(stylesheet(THEME))
        self.theme_select.setText("Light theme" if name == "dark" else "Dark theme")
        self.set_connection_state(self.rp_connected)
        self.render_cal_stages()
        for widget in app.allWidgets():
            widget.update()

    # ------------------------------------------------------------ layout
    def init_ui(self):
        outer = QVBoxLayout(self.central_widget)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # top bar
        bar = QFrame()
        bar.setObjectName("topBar")
        self.header_frame = bar
        self.frame_layout = QHBoxLayout(bar)
        self.frame_layout.setContentsMargins(22, 12, 18, 12)
        self.frame_layout.setSpacing(12)
        self.header_text = QLabel("SUNDIAL")
        self.header_text.setObjectName("wordmark")
        self.subheader_text = QLabel("Rotary DUT fixture")
        self.subheader_text.setObjectName("tagline")
        self.mode_badge = QLabel()
        self.mode_badge.setObjectName("modeBadge")
        self.frame_layout.addWidget(self.header_text)
        self.frame_layout.addWidget(self.subheader_text, 0, Qt.AlignmentFlag.AlignBottom)
        self.frame_layout.addSpacing(8)
        self.frame_layout.addWidget(self.mode_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        self.frame_layout.addStretch()
        self.conn_pill = QLabel()
        self.frame_layout.addWidget(self.conn_pill)
        self.frame_layout.addSpacing(6)
        self.toggle_log = make_button("Hide log", "quiet")
        self.toggle_log.clicked.connect(self.show_hide_log)
        self.theme_select = make_button("Light theme", "quiet")
        self.theme_select.clicked.connect(self.apply_theme)
        self.frame_layout.addWidget(self.toggle_log)
        self.frame_layout.addWidget(self.theme_select)
        self.stop_button = make_button("Stop all", "danger")
        self.stop_button.setObjectName("stopButton")
        self.stop_button.setToolTip("Stop both motors now")
        self.stop_button.clicked.connect(self.stop_all)
        self.frame_layout.addWidget(self.stop_button)
        outer.addWidget(bar)

        body = QWidget()
        body.setObjectName("body")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(22, 14, 22, 18)
        body_layout.setSpacing(12)
        outer.addWidget(body, 1)

        self.step_rail = StepRail(["Connect", "Set up", "Run"])
        self.step_rail.stepClicked.connect(self.go_to_step)
        body_layout.addWidget(self.step_rail)

        self.pages = QStackedWidget()
        self.sensor_panel_box = StatusPanel()
        self.sensor_panel = self.sensor_panel_box.sensors

        # ---- 1. connect
        self.connect_RP = InfoBox(
            "Connect to the fixture",
            "Use the simulated rig to try the whole flow on this computer, or connect to the "
            "Raspberry Pi on the real fixture.",
            "Start simulated rig")
        self.RP_help = QuestionBox(PAGE_0_HELP)
        self.connect_RP.description_row.addWidget(self.RP_help, 0, Qt.AlignmentFlag.AlignTop)

        segment = QHBoxLayout()
        segment.setSpacing(0)
        self.mode_sim = make_button("Simulated rig", "segment")
        self.mode_pi = make_button("Raspberry Pi over SSH", "segment")
        self.mode_group = QButtonGroup(self)
        for b in (self.mode_sim, self.mode_pi):
            b.setCheckable(True)
            self.mode_group.addButton(b)
            segment.addWidget(b)
        segment.addStretch()
        self.mode_sim.clicked.connect(lambda: self.set_mode(True))
        self.mode_pi.clicked.connect(lambda: self.set_mode(False))
        self.connect_RP.add_layout(segment)

        self.sim_fields = QWidget()
        sim_layout = QVBoxLayout(self.sim_fields)
        sim_layout.setContentsMargins(0, 6, 0, 0)
        sim_note = QLabel("Runs your motor_controller.py locally against a model of the board, "
                          "slide, photo sensors and limit switches. Nothing connects to the network "
                          "and no motors move.")
        sim_note.setObjectName("cardText")
        sim_note.setWordWrap(True)
        sim_layout.addWidget(sim_note)
        speed_row = QHBoxLayout()
        speed_label = QLabel("Rig speed")
        speed_label.setObjectName("fieldLabel")
        speed_label.setFixedWidth(150)
        self.sim_speed = QComboBox()
        for text, value in (("Real timing (1×)", 1.0), ("3× faster", 3.0), ("6× faster", 6.0)):
            self.sim_speed.addItem(text, value)
        self.sim_speed.setCurrentIndex(1)
        speed_row.addWidget(speed_label)
        speed_row.addWidget(self.sim_speed)
        speed_row.addStretch()
        sim_layout.addLayout(speed_row)

        self.pi_fields = QWidget()
        pi_layout = QVBoxLayout(self.pi_fields)
        pi_layout.setContentsMargins(0, 6, 0, 0)
        pi_layout.setSpacing(8)
        self.ip_address_box = EntryLine("IP address", "35.9.42.197")
        self.username_box = EntryLine("Username", "ece489")
        self.password_box = EntryLine("Password", "Sundial")
        self.password_box.entry.setEchoMode(QLineEdit.EchoMode.Password)
        self.ssh_port_box = EntryLine("SSH port", 22)
        self.remote_path = EntryLine("Controller on the Pi",
                                     "/home/ece489/ece480fall2026/demo_final/motor_controller.py")
        for w in (self.ip_address_box, self.username_box, self.password_box, self.ssh_port_box, self.remote_path):
            pi_layout.addWidget(w)
        self.connect_RP.add_item(self.sim_fields)
        self.connect_RP.add_item(self.pi_fields)
        self.connect_RP.entry_boxes.addStretch()

        config_button = make_button("Edit pin assignments")
        config_button.clicked.connect(self.edit_hardware)
        self.connect_RP.main_layout.itemAt(self.connect_RP.main_layout.count() - 1).layout().insertWidget(0, config_button)
        self.rp_connect_button = self.connect_RP.button
        self.rp_connect_button.clicked.connect(self.connect_rp_function)
        self.pages.addWidget(self.connect_RP)

        # ---- 2. set up: pins + system calibration
        self.motor_pin_setup = InfoBox(
            "Set up the fixture",
            "Check the pin assignments, then calibrate. Calibration homes the board and measures "
            "how far the slide travels, which sets the safety limit for every slide move.",
            "Calibrate system")
        self.motor_help = QuestionBox(PAGE_1_HELP)
        self.motor_pin_setup.description_row.addWidget(self.motor_help, 0, Qt.AlignmentFlag.AlignTop)
        pins_title = QLabel("Pin assignments")
        pins_title.setObjectName("sectionTitle")
        self.motor_pin_setup.add_item(pins_title)
        self.pin_grid = QGridLayout()
        self.pin_grid.setHorizontalSpacing(28)
        self.pin_grid.setVerticalSpacing(6)
        self.motor_pin_setup.add_layout(self.pin_grid)
        self.refresh_pin_summary()
        self.motor_pin_setup.entry_boxes.addSpacing(8)
        self.motor_pin_setup.add_item(rule())
        self.motor_pin_setup.entry_boxes.addSpacing(4)
        cal_title = QLabel("Calibrate system parameters")
        cal_title.setObjectName("sectionTitle")
        self.motor_pin_setup.add_item(cal_title)
        self.cal_rows = []
        for text in CAL_STAGES:
            row = QLabel()
            row.setTextFormat(Qt.TextFormat.RichText)
            self.cal_rows.append(row)
            self.motor_pin_setup.add_item(row)
        self.cal_result = QLabel()
        self.cal_result.setObjectName("cardText")
        self.cal_result.setWordWrap(True)
        self.motor_pin_setup.add_item(self.cal_result)
        self.motor_pin_setup.entry_boxes.addStretch()
        buttons = self.motor_pin_setup.main_layout.itemAt(self.motor_pin_setup.main_layout.count() - 1).layout()
        pin_button = make_button("View pin diagram")
        pin_button.clicked.connect(self.edit_hardware)
        self.test_motors_button = make_button("Open manual controls")
        self.test_motors_button.clicked.connect(self.open_motor_test_window)
        buttons.insertWidget(0, pin_button)
        buttons.insertWidget(1, self.test_motors_button)
        self.calibrate_system_button = self.motor_pin_setup.button
        self.calibrate_system_button.clicked.connect(self.calibrate_system)
        self.pages.addWidget(self.motor_pin_setup)

        # ---- 3. run
        self.testing_setup = InfoBox(
            "Position DUTs",
            "Calibrate home first. Then click board positions in the order you want them "
            "tested, and add names if you like.")
        self.testing_help = QuestionBox(PAGE_2_HELP)
        self.testing_setup.description_row.addWidget(self.testing_help, 0, Qt.AlignmentFlag.AlignTop)

        self.dut_selector = DUTSelector()
        self.dut_selector.positionSelected.connect(self.update_device_locations)
        self.device_name_table = QTableWidget(self.total_device_locations, 3)
        self.device_name_table.setObjectName("deviceNameTable")
        self.device_name_table.setAlternatingRowColors(True)
        self.device_name_table.setHorizontalHeaderLabels(["DUT", "Name", "Status"])
        self.device_name_table.verticalHeader().hide()
        self.device_name_table.setShowGrid(False)
        header = self.device_name_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.device_name_table.setMinimumWidth(260)
        for row in range(self.total_device_locations):
            position = QTableWidgetItem(str(row + 1))
            position.setFlags(position.flags() & ~Qt.ItemFlag.ItemIsEditable)
            position.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.device_name_table.setItem(row, 0, position)
            self.device_name_table.setItem(row, 1, QTableWidgetItem(""))
            status = QTableWidgetItem("")
            status.setFlags(status.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.device_name_table.setItem(row, 2, status)
        self.device_name_table.itemChanged.connect(lambda _: self.refresh_device_locations())

        board_row = QHBoxLayout()
        board_row.setSpacing(18)
        board_row.addWidget(self.dut_selector, 3)
        board_row.addWidget(self.device_name_table, 2)
        self.testing_setup.add_layout(board_row)

        self.device_locations_label = QLabel()
        self.device_locations_label.setTextFormat(Qt.TextFormat.PlainText)
        self.device_locations_label.setWordWrap(True)
        self.current_device_label = QLabel()
        self.current_device_label.setObjectName("cardText")
        self.current_device_label.setTextFormat(Qt.TextFormat.PlainText)
        self.dut_selector.topPositionChanged.connect(self.refresh_current_device_label)
        self.testing_setup.add_item(self.device_locations_label)

        run_row = QHBoxLayout()
        self.calibrate_button = make_button("Calibrate home", "outline")
        self.calibrate_button.setObjectName("calibrateButton")
        self.calibrate_button.clicked.connect(self.calibrate_home)
        self.begin_button = make_button("Start positioning", "primary")
        self.begin_button.clicked.connect(self.begin_duts)
        self.continue_button = make_button("Next DUT", "primary")
        self.continue_button.setToolTip("Press when the test on the current DUT is done")
        self.continue_button.clicked.connect(self.next_dut)
        self.continue_button.setEnabled(False)
        self.restart_button = make_button("Restart test")
        self.restart_button.setToolTip("Clear tested marks and start again from the first queued DUT")
        self.restart_button.clicked.connect(lambda: self.restart_test())
        run_row.addWidget(self.calibrate_button)
        run_row.addStretch()
        run_row.addWidget(self.restart_button)
        run_row.addWidget(self.begin_button)
        run_row.addWidget(self.continue_button)
        self.testing_setup.add_layout(run_row)
        self.testing_setup.setEnabled(self.rp_connected and self.motor_pins)
        self.pages.addWidget(self.testing_setup)

        # page + navigation column, status column
        self.infoboxes_container = QWidget()
        self.infoboxes_container.setObjectName("infoboxesContainer")
        content = QHBoxLayout(self.infoboxes_container)
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(self.pages, 1)
        navigation = QHBoxLayout()
        self.back_button = make_button("Back")
        self.next_button = make_button("Next", "primary")
        self.back_button.clicked.connect(lambda: self.change_step(-1))
        self.next_button.clicked.connect(lambda: self.change_step(1))
        navigation.addWidget(self.back_button)
        navigation.addStretch()
        navigation.addWidget(self.next_button)
        left.addLayout(navigation)
        content.addLayout(left, 1)
        right = QVBoxLayout()
        right.addWidget(self.sensor_panel_box, 1)
        content.addLayout(right)
        self.pages.currentChanged.connect(self.update_navigation)

        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.infoboxes_container)
        self.log_output = QTextEdit()
        self.log_output.setObjectName("logOutput")
        self.log_output.setReadOnly(True)
        self.log_output.setPlaceholderText("Controller messages will appear here.")
        self.splitter.addWidget(self.log_output)
        self.splitter.setSizes([560, 170])
        body_layout.addWidget(self.splitter, 1)

        self.refresh_device_locations()
        self.refresh_position_displays()
        self.render_cal_stages()
        self.update_navigation()

    def refresh_pin_summary(self):
        while self.pin_grid.count():
            item = self.pin_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        try:
            config = load()
        except (ValueError, OSError) as exc:
            msg = QLabel(f"Could not read pin assignments: {exc}")
            msg.setWordWrap(True)
            self.pin_grid.addWidget(msg, 0, 0)
            return
        row = 0
        for col, (title, _color, items) in enumerate(GROUPS):
            r = 0
            heading = QLabel(title)
            heading.setObjectName("fieldLabel")
            self.pin_grid.addWidget(heading, r, col)
            for key, label in items:
                r += 1
                self.pin_grid.addWidget(QLabel(f"{label}   GPIO {config[key]}"), r, col)
            row = max(row, r)

    def set_mode(self, sim):
        if self.controller and self.controller.isRunning():
            sim = self.sim_mode
        self.sim_mode = sim
        self.mode_sim.setChecked(sim)
        self.mode_pi.setChecked(not sim)
        self.sim_fields.setVisible(sim)
        self.pi_fields.setVisible(not sim)
        self.rp_connect_button.setText("Start simulated rig" if sim else "Connect to Pi")
        self.mode_badge.setText("Simulated rig" if sim else "Raspberry Pi")
        self.setWindowTitle("Sundial (simulated rig)" if sim else "Sundial")

    def update_navigation(self, *_):
        index = self.pages.currentIndex()
        unlocked = 1 if not self.rp_connected else (3 if self.system_calibrated else 2)
        self.step_rail.set_state(index, unlocked)
        self.back_button.setEnabled(index > 0)
        self.next_button.setVisible(index < 2)
        self.next_button.setEnabled(unlocked > index + 1)
        self.next_button.setText("Next: set up" if index == 0 else "Next: run")
        if index == 1 and self.rp_connected and not self.system_calibrated:
            self.next_button.setToolTip("Calibrate the system first")
        else:
            self.next_button.setToolTip("")
        self.testing_setup.setEnabled(self.rp_connected and self.system_calibrated)
        self.calibrate_system_button.setEnabled(self.rp_connected and not self.calibrating)

    def go_to_step(self, index):
        self.change_step(index - self.pages.currentIndex())

    def change_step(self, delta):
        index = self.pages.currentIndex()
        target = index + delta
        if not 0 <= target < self.pages.count():
            return
        if delta > 0 and (not self.rp_connected or (target == 2 and not self.system_calibrated)):
            return
        self.pages.setCurrentIndex(target)

    def edit_hardware(self):
        try:
            PinEditor(self, editable=not (self.controller and self.controller.isRunning())).exec()
        except (ValueError, OSError) as exc:
            self.log(str(exc), "error")
        self.refresh_pin_summary()

    # ------------------------------------------------------------ connection
    def connect_rp_function(self):
        if self.controller and self.controller.isRunning():
            self.log("Already connected. Close the window to reconnect.", "warning")
            return
        if self.sim_mode:
            self.controller = SimulatedControllerWorker(self.sim_speed.currentData())
            self.log("Starting the simulated rig on this computer.")
        else:
            try:
                port = int(self.ssh_port_box.text())
            except ValueError:
                self.log("SSH port must be a number.", "error")
                return
            self.controller = ControllerWorker(self.ip_address_box.text(), port, self.username_box.text(),
                                               self.password_box.text(), self.remote_path.text())
            self.log(f"Connecting to {self.ip_address_box.text()}:{port}.")
        self.controller.line.connect(self.controller_line)
        self.controller.error.connect(self.connection_lost)
        self.controller.finished.connect(lambda: self.connection_lost("Controller session ended."))
        self.rp_connect_button.setEnabled(False)
        self.mode_sim.setEnabled(False)
        self.mode_pi.setEnabled(False)
        self.controller.start()

    def connection_lost(self, msg):
        if not self.rp_connect_button.isEnabled() or self.rp_connected:
            self.log(msg, "error")
        self.jog_timer.stop(); self.jog_motor = None
        self.rp_connected = False; self.motor_pins = False; self.origin_set = False; self.set_connection_state(False)
        self.system_calibrated = False; self.calibrating = False
        self.cal_stage, self.cal_failed = None, False; self.render_cal_stages()
        self.position_known = {"nema17": False, "nema23": False}
        self.pending = None; self.sequence = []; self.active_dut = None; self.zero_wait.clear()
        self.seek_legs = []; self.status_fields = {}; self.last_sensor_states = (None, None); self.update_sensor_indicators()
        self.command_timer.stop(); self.continue_button.setEnabled(False)
        self.testing_setup.setEnabled(False); self.rp_connect_button.setEnabled(True)
        self.mode_sim.setEnabled(True); self.mode_pi.setEnabled(True)
        self.update_navigation(); self.refresh_position_displays(); self.refresh_current_device_label()

    def controller_line(self, line):
        if line.startswith("STATUS "):
            self.status_fields = dict(x.split('=', 1) for x in line.split()[1:] if '=' in x)
            try:
                self.nema17_position_deg = int(self.status_fields['POSITION17']) * 360 / self.ppr
                self.nema23_position_steps = int(self.status_fields['POSITION23'])
            except (KeyError, ValueError):
                return
            self.dut_selector.set_angle(self.nema17_position_deg)
            self.update_sensor_indicators()
            self.refresh_position_displays(); self.refresh_current_device_label()
            if self.pending and self.pending[0] == 'advance_done' and self.status_fields.get('MOVING23') == 'False':
                self.pending = None; self.command_timer.stop(); self.after_move()
            if self.pending and self.pending[0] == 'seek_done' and self.status_fields.get('MOVING17') == 'False':
                self.pending = None; self.command_timer.stop(); self.seek_legs = []; self.after_move()
            if self.pending and self.pending[0] == 'jog_idle' and self.status_fields.get('MOVING' + self.pending[1]) == 'False':
                self.pending = None; self.command_timer.stop()
            if self.pending and self.pending[0] == 'rear_check':
                if self.status_fields.get('BACKWARD_LIMIT') == 'True' and self.status_fields.get('FORWARD_LIMIT') == 'False' and self.status_fields.get('MOVING23') == 'False':
                    self.pending = None; self.command_timer.stop(); self.after_move()
                else:
                    self.stop_all(); self.log('Rear limit not confirmed.', 'error')
            if self.pending and self.pending[0] == 'complete':
                _, m, target = self.pending
                if self.status_fields.get('MOVING' + m) == 'False' and int(self.status_fields['POSITION' + m]) == target:
                    self.pending = None; self.command_timer.stop(); self.after_move()
                else:
                    self.fail_move('Unexpected final position.')
            return
        if line in ('DUT_ALIGNED', 'DUT_NOT_ALIGNED', 'DUT_HOME_POSITION'):
            return  # shown by the lamps and the transition messages from the STATUS line
        if line in ('NEMA17_ALIGNED', 'NEMA17_HOME_REACHED') and self.pending and self.pending[0] == 'seek':
            self.log(line, 'success'); self.pending = ('seek_done',); return
        if line == 'NEMA23_FORWARD_LIMIT_REACHED' and self.pending and self.pending[0] == 'advance':
            self.log('Front limit reached.', 'success'); self.pending = ('advance_done',); return
        if line.startswith('NEMA23_SEEK_FAILED') and self.pending and self.pending[0] == 'advance':
            self.send('STOP ALL'); self.fail_move(f'Front limit not reached within {self.pending[1]} pulses. '
                                                  'The slide may be stalled or jammed.'); return
        if line.startswith('NEMA17_SEEK_FAILED') and self.pending and self.pending[0] == 'seek':
            if self.seek_legs:
                self.log('Sensor not found in that direction; searching the other way.', 'warning'); self.seek_leg()
            else:
                self.send('STOP ALL'); self.fail_move(f'Photo sensor ({self.seek_kind}) not found within search range.')
            return
        self.log(line, 'controller')
        if line == 'READY':
            self.rp_connected = True; self.motor_pins = True; self.set_connection_state(True)
            if self.sim_mode:
                self.log('Simulated rig is ready. Nothing here moves real motors.', 'success')
            else:
                self.log('Connected. Commands move real motors; positions are commanded estimates, not encoder readings.', 'success')
            self.render_cal_stages(); self.update_navigation(); self.refresh_position_displays(); return
        if line.startswith('ZEROED '):
            self.zero_wait.discard(line.split()[-1])
            if not self.zero_wait:
                self.origin_set = True; self.position_known = {"nema17": True, "nema23": True}; self.command_timer.stop()
                self.refresh_current_device_label(); self.refresh_position_displays()
                if self.sequence:
                    self.after_move()
                else:
                    self.log('Home calibrated: DUT 1 is at the station and the origin is recorded.', 'success')
            return
        if self.pending and self.pending[0] == 'retract' and line == 'NEMA23_COMPLETE':
            cap = self.pending[1]
            self.stop_all(); self.log(f'Rear limit not reached within {cap} pulses. '
                                      'The slide may be stalled or jammed.', 'error'); return
        if self.pending and self.pending[0] == 'retract' and line == 'NEMA23_STOPPED_INTERLOCK':
            self.pending = ('rear_check',); return
        if self.pending and self.pending[0] == 'move' and line == f'NEMA{self.pending[1]}_COMPLETE':
            self.pending = ('complete', *self.pending[1:]); return
        if self.pending and self.pending[0] == 'jog_stop' and line == f'STOPPED MOTOR={self.pending[1]}':
            self.pending = ('jog_idle', self.pending[1]); return
        if line.startswith('ERROR') or '_STOPPED_' in line or line.startswith('STOPPED'):
            if self.pending or self.active_dut is not None:
                self.send('STOP ALL')
            self.fail_move(line)

    def set_connection_state(self, connected):
        color = THEME["ok"] if connected else THEME["faint"]
        text = ("Rig running" if self.sim_mode else "Connected") if connected else "Not connected"
        self.conn_pill.setText(f'<span style="color:{color}; font-size:15px;">●</span>&nbsp;&nbsp;{text}')

    def sensor_states(self):
        f = self.status_fields
        if 'DUT_ALIGNED' not in f or 'HOME' not in f:
            return None, None
        return f['DUT_ALIGNED'] == 'True', f['HOME'] == 'True'

    def update_sensor_indicators(self):
        aligned, home = self.sensor_states()
        self.sensor_panel.update_from(self.status_fields)
        old_aligned, old_home = self.last_sensor_states
        if aligned is not None and old_aligned is not None:
            if aligned and not old_aligned: self.log('DUT aligned.', 'success')
            elif old_aligned and not aligned: self.log('DUT alignment lost.', 'warning')
        if home is not None and old_home is not None:
            if home and not old_home: self.log('Home position reached.', 'success')
            elif old_home and not home: self.log('Left home position.', 'info')
        self.last_sensor_states = (aligned, home)

    # ------------------------------------------------------------ motion sequences
    def start_seek(self, kind, legs):
        # Rotate NEMA 17 until the photo sensor condition is met. legs = [(direction, max_steps), ...]
        if not self.rp_connected: return False
        if self.status_fields.get('BACKWARD_LIMIT') != 'True' or self.status_fields.get('FORWARD_LIMIT') != 'False':
            self.log('Retract the slide before turning the board.', 'error'); return False
        self.seek_kind = kind; self.seek_legs = list(legs)
        return self.seek_leg()

    def seek_leg(self):
        d, n = self.seek_legs.pop(0)
        self.pending = ('seek',)
        self.send(f'SEEK 17 {self.seek_kind} {d} {n}')
        self.command_timer.start(15000 + n * 30); return True

    def fine_legs(self):
        # Small search around the current spot: half a DUT pitch each way (CW first, then back through to the other side)
        half = self.ppr // 24
        return [('CW', half), ('CCW', 2 * half)]

    def align_dut(self):
        if self.motors_busy() or self.active_dut is not None or self.sequence: return
        self.start_seek('ALIGN', self.fine_legs())

    def travel_cap(self):
        if not self.slide_travel:
            return FALLBACK_MAX_STEPS
        return self.slide_travel + max(TRAVEL_MARGIN_MIN, round(self.slide_travel * TRAVEL_MARGIN))

    def calibrate_system(self):
        # Rear limit -> home (rotate) -> zero -> front limit counting pulses -> back to rear.
        if not self.rp_connected or self.motors_busy() or self.active_dut is not None or self.sequence: return
        self.log('Calibrating system parameters: retract, find home, measure slide travel, retract.')
        self.system_calibrated = False; self.calibrating = True; self.origin_set = False
        self.slide_travel = None; self.cal_failed = False
        self.sequence = [('stage', 0), ('rear', 0),
                         ('stage', 1), ('findhome', 0), ('zero_home', 0),
                         ('stage', 2), ('measure', 0), ('record_travel', 0),
                         ('stage', 3), ('rear', 0), ('zero23', 0),
                         ('stage', len(CAL_STAGES))]
        self.update_navigation(); self.refresh_position_displays()
        self.after_move()

    def render_cal_stages(self):
        if not hasattr(self, 'cal_rows'):
            return
        c = THEME
        for i, (row, text) in enumerate(zip(self.cal_rows, CAL_STAGES)):
            if self.cal_stage is None:
                mark, color, tcolor = '○', c['faint'], c['muted']
            elif i < self.cal_stage:
                mark, color, tcolor = '✓', c['ok'], c['text']
            elif i == self.cal_stage and self.cal_failed:
                mark, color, tcolor = '✕', c['fault'], c['text']
            elif i == self.cal_stage:
                mark, color, tcolor = '●', c['brass'], c['text']
            else:
                mark, color, tcolor = '○', c['faint'], c['muted']
            row.setText(f'<span style="color:{color};">{mark}</span>&nbsp;&nbsp;'
                        f'<span style="color:{tcolor};">{i + 1}. {escape(text)}</span>')
        if self.calibrating:
            result = 'Calibrating. Use Stop all in the top bar to abort.'
        elif self.cal_failed:
            result = 'Calibration stopped. Fix the cause shown in the log, then calibrate again.'
        elif self.system_calibrated:
            result = (f'Slide travel is {self.slide_travel} pulses. Slide moves stop with an error after '
                      f'{self.travel_cap()} pulses without reaching a limit switch.')
        elif not self.rp_connected:
            result = 'Connect first.'
        else:
            result = 'Not calibrated in this session yet. The board and slide will move.'
        self.cal_result.setText(result)

    def calibrate_home(self):
        # One-button home: retract NEMA 23, rotate NEMA 17 until both home-position sensors are engaged, then zero both axes.
        if not self.rp_connected or self.motors_busy() or self.active_dut is not None or self.sequence: return
        self.log('Calibrating home: retracting the slide, then turning the board until DUT 1 reaches the station.')
        self.origin_set = False
        self.sequence = [('rear', 0), ('findhome', 0), ('zero_home', 0)]
        self.after_move()

    def advance_to_limit(self):
        if not self.rp_connected or self.motors_busy() or self.active_dut is not None or self.sequence: return
        self.sequence = [('advance', 0)]; self.after_move()

    def send(self, cmd):
        if not self.rp_connected: return False
        self.controller.send(cmd); return True

    def motors_busy(self):
        return bool(self.pending or self.zero_wait or any(self.status_fields.get('MOVING' + m) == 'True' for m in ('17', '23')))

    def position_text(self):
        home = "set" if self.origin_set else "not set"
        return (f"Board at {self.nema17_position_deg:+.2f}°, slide at {self.nema23_position_steps} pulses, "
                f"home reference {home}. Positions are counted pulses, not encoder readings.")

    def open_motor_test_window(self):
        if not self.rp_connected: return
        if not getattr(self, 'motor_window', None): self.motor_window = MotorTestWindow(None, self)
        self.motor_window.show(); self.motor_window.raise_()

    def start_jog(self, m, d):
        if not self.rp_connected or self.motors_busy() or self.active_dut is not None or self.sequence: return
        self.jog_motor = m; self.pending = ('jog', m)
        self.send(f'JOG {m} {d}'); self.jog_timer.start()

    def keep_jog(self):
        if self.jog_motor: self.send(f'JOG_KEEP {self.jog_motor}')

    def end_jog(self):
        self.jog_timer.stop()
        m = self.jog_motor; self.jog_motor = None
        if m and self.rp_connected:
            self.pending = ('jog_stop', m); self.send(f'STOP {m}'); self.command_timer.start(5000)

    def manual_move(self, m, count, d):
        if self.active_dut is not None or self.sequence: return
        try: n = int(count)
        except ValueError: return
        if n > 0: self.move(m, n if d in ('CW', 'FORWARD') else -n)

    def move(self, m, delta):
        if self.motors_busy() or not self.rp_connected: return False
        if not delta: return False
        if m == '17' and (self.status_fields.get('BACKWARD_LIMIT') != 'True' or self.status_fields.get('FORWARD_LIMIT') != 'False'):
            self.log('Retract the slide before turning the board.', 'error'); return False
        target = int(self.status_fields.get('POSITION' + m, 0)) + delta
        self.pending = ('move', m, target)
        self.send(f"MOVE {m} {'CW' if delta > 0 else 'CCW'} {abs(delta)}")
        self.command_timer.start(int(15000 + abs(delta) * 30)); return True

    def return_to_origin(self):
        if not self.origin_set or self.motors_busy() or self.active_dut is not None: return
        self.sequence = [('rear', 0), ('zero23', 0), ('17', -int(self.status_fields['POSITION17'])), ('home_check', 0)]
        self.after_move()

    def after_move(self):
        while self.sequence:
            m, d = self.sequence.pop(0)
            if m == 'note':
                self.log(d, 'success'); continue
            if m == 'stage':
                self.cal_stage = d
                if d == len(CAL_STAGES):
                    self.calibrating = False; self.system_calibrated = True
                    self.travel_measured_at = time.strftime("%H:%M")
                    self.log(f'System calibrated. Slide travel is {self.slide_travel} pulses; slide moves '
                             f'now stop after {self.travel_cap()} pulses without a limit switch.', 'success')
                    self.update_navigation(); self.refresh_position_displays()
                self.render_cal_stages()
                continue
            if m == 'start_queue':
                self.dut_queue = list(self.device_locations_q); self.next_dut(); return
            if m == 'measure':
                if self.status_fields.get('DUT_ALIGNED') != 'True':
                    self.fail_move('Alignment sensor not triggered at home; cannot move the slide forward.'); return
                self.pending = ('advance', FALLBACK_MAX_STEPS)
                self.send(f'ADVANCE 23 {FALLBACK_MAX_STEPS}')
                self.command_timer.start(20000 + FALLBACK_MAX_STEPS * 20); return
            if m == 'record_travel':
                if self.status_fields.get('FORWARD_LIMIT') != 'True':
                    self.fail_move('Front limit not confirmed; slide travel not recorded.'); return
                self.slide_travel = int(self.status_fields['POSITION23'])
                self.log(f'Slide travel measured: {self.slide_travel} pulses from rear to front limit.', 'success')
                self.refresh_position_displays()
                continue
            if m == 'zero_home':
                f = self.status_fields
                if f.get('HOME') != 'True' or f.get('BACKWARD_LIMIT') != 'True' or f.get('FORWARD_LIMIT') != 'False':
                    self.fail_move('Home position not confirmed by sensors; calibration aborted.'); return
                self.zero_wait = {'17', '23'}; self.send('ZERO 17'); self.send('ZERO 23'); self.command_timer.start(5000); return
            if m == 'zero23':
                # Re-zero the linear counter once fully retracted (rear switch), so pulse counts stay meaningful
                self.zero_wait = {'23'}; self.send('ZERO 23'); self.command_timer.start(5000); return
            if m == 'findhome':
                if not self.start_seek('HOME', [('CW', 2 * self.ppr + self.ppr // 12)]): self.fail_move('Cannot search for home.')
                return
            if m == 'advance':
                if self.status_fields.get('DUT_ALIGNED') != 'True':
                    self.stop_all(); self.log('Alignment sensor not triggered; forward movement blocked.', 'error'); return
                if self.motors_busy() or not self.rp_connected:
                    self.fail_move('Cannot advance.'); return
                cap = self.travel_cap()
                self.pending = ('advance', cap)
                self.send(f'ADVANCE 23 {cap}')
                self.command_timer.start(20000 + cap * 20); return
            if m == 'rear':
                if self.status_fields.get('BACKWARD_LIMIT') == 'True' and self.status_fields.get('FORWARD_LIMIT') == 'False':
                    continue
                if self.motors_busy() or not self.rp_connected:
                    self.fail_move('Cannot retract.'); return
                cap = self.travel_cap()
                self.pending = ('retract', cap)
                self.send(f'MOVE 23 BACKWARD {cap}')
                self.command_timer.start(20000 + cap * 20); return
            if m == 'align':
                if self.status_fields.get('DUT_ALIGNED') == 'True':
                    continue
                self.log('DUT not aligned at the counted position; searching with the alignment sensor.', 'warning')
                if not self.start_seek('ALIGN', self.fine_legs()): self.fail_move('Cannot align DUT.')
                return
            if m == 'home_check':
                if self.status_fields.get('HOME') == 'True':
                    self.log('Back at origin; home position confirmed by sensors.', 'success'); continue
                self.log('Home sensor not engaged after return; searching with the home sensor.', 'warning')
                if not self.start_seek('HOME', self.fine_legs()): self.fail_move('Cannot confirm home.')
                return
            if m == '23' and d > 0 and self.active_dut is not None and self.status_fields.get('DUT_ALIGNED') != 'True':
                self.stop_all(); self.log('Alignment sensor not triggered; forward movement blocked.', 'error'); return
            if d:
                if not self.move(m, d): self.fail_move('Sequence could not start.')
                return
        if self.active_dut is not None:
            self.log(f'DUT {self.device_label(self.active_dut)} is at the station and pressed onto the PIB. '
                     f'Check it is seated, run the test, then press Next DUT.', 'success')
            self.continue_button.setEnabled(True)

    def begin_duts(self):
        if not self.system_calibrated:
            self.log('Calibrate the system on the Set up step first.', 'warning'); return
        if not self.origin_set or self.motors_busy() or self.active_dut is not None or self.sequence or not self.device_locations_q:
            if not self.origin_set:
                self.log('Calibrate home before positioning DUTs.', 'warning')
            elif not self.device_locations_q:
                self.log('Click at least one board position to queue it.', 'warning')
            return
        self.tested.clear()
        self.dut_queue = list(self.device_locations_q); self.next_dut()

    def restart_test(self, confirm=True):
        """Start the queued DUTs again from the top, re-homing first if the reference was lost."""
        if not self.system_calibrated:
            self.log('Calibrate the system on the Set up step first.', 'warning'); return
        if self.motors_busy() or self.sequence:
            self.log('Wait for the current move to finish, or press Stop all first.', 'warning'); return
        if not self.device_locations_q:
            self.log('Click at least one board position to queue it.', 'warning'); return
        if confirm and (self.tested or self.active_dut is not None):
            answer = QMessageBox.question(
                self, "Restart test",
                "Start again from the first queued DUT? Tested marks will be cleared.")
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.tested.clear(); self.active_dut = None; self.dut_queue = []
        self.continue_button.setEnabled(False); self.refresh_dut_states()
        if self.origin_set:
            self.log('Restarting the test from the first queued DUT.')
            self.dut_queue = list(self.device_locations_q); self.next_dut()
        else:
            self.log('Restarting the test. Home was lost, so calibrating home first.')
            self.sequence = [('rear', 0), ('findhome', 0), ('zero_home', 0), ('start_queue', 0)]
            self.after_move()

    def next_dut(self):
        if self.motors_busy() or not self.origin_set: return
        self.continue_button.setEnabled(False)
        if self.active_dut is not None:
            self.tested.add(self.active_dut)
        if not self.dut_queue:
            self.active_dut = None; self.refresh_dut_states()
            self.log('All queued DUTs tested. The last one stays engaged with the PIB.', 'success'); return
        self.active_dut = self.dut_queue.pop(0)
        self.refresh_dut_states()
        current = int(self.status_fields['POSITION17'])
        target = round(-(self.active_dut - 1) * self.ppr / 12)
        delta = (target - current + self.ppr // 2) % self.ppr - self.ppr // 2
        self.sequence = [('rear', 0), ('zero23', 0), ('17', delta), ('align', 0), ('advance', 0)]; self.after_move()

    def fail_move(self, msg):
        if self.calibrating:
            self.calibrating = False; self.cal_failed = True
            self.render_cal_stages(); self.update_navigation()
        self.jog_timer.stop(); self.jog_motor = None
        self.pending = None; self.sequence = []; self.seek_legs = []; self.active_dut = None; self.zero_wait.clear()
        self.origin_set = False; self.position_known = {"nema17": False, "nema23": False}
        self.command_timer.stop(); self.continue_button.setEnabled(False)
        self.refresh_current_device_label(); self.refresh_position_displays(); self.refresh_dut_states()
        self.log(msg, 'error')

    def stop_all(self):
        self.send('STOP ALL'); self.fail_move('Stopped. Calibrate home again before automatic positioning.')

    def command_timeout(self):
        self.stop_all(); self.log('The controller stopped responding.', 'error')

    # ------------------------------------------------------------ DUT selection
    def update_device_locations(self, location):
        """Add or remove a DUT location from the testing queue."""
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
            devices = ", ".join(self.device_label(location) for location in self.device_locations_q)
            self.device_locations_label.setText(f"Test order: {devices}")
        else:
            self.device_locations_label.setText("No DUTs queued yet. Click positions on the board.")
        self.refresh_current_device_label()
        self.refresh_dut_states()

    def refresh_dut_states(self):
        """Colour board positions by state and fill the table's Status column."""
        for pos in range(1, self.total_device_locations + 1):
            if pos == self.active_dut:
                state, words = "active", "At station"
            elif pos in self.tested:
                state, words = "tested", "Tested"
            elif pos in self.device_locations_q:
                state, words = "", f"Queued, #{self.device_locations_q.index(pos) + 1}"
            else:
                state, words = "", ""
            if self._dut_states.get(pos) == (state, words):
                continue
            self._dut_states[pos] = (state, words)
            button = self.dut_selector.buttons[pos - 1]
            button.setProperty("state", state)
            button.style().unpolish(button)
            button.style().polish(button)
            self.device_name_table.blockSignals(True)
            self.device_name_table.item(pos - 1, 2).setText(words)
            self.device_name_table.blockSignals(False)

    def refresh_current_device_label(self):
        device = "Unknown until home is calibrated"
        if self.position_known["nema17"]:
            device = f"DUT {self.device_label(self.dut_selector.top_position)}"
        self.current_device_label.setText(f"At station: {device}")
        self.refresh_position_displays()

    def refresh_position_displays(self):
        station = f"DUT {self.dut_selector.top_position}" if self.position_known["nema17"] else "Unknown"
        self.sensor_panel_box.set_readouts(station, self.nema17_position_deg, self.nema23_position_steps,
                                           self.origin_set, bool(self.status_fields))
        self.sensor_panel_box.set_system(self.slide_travel, self.travel_cap(), self.system_calibrated,
                                         self.travel_measured_at)
        f = self.status_fields
        rear = f.get('BACKWARD_LIMIT') == 'True' if f else None
        front = f.get('FORWARD_LIMIT') == 'True' if f else None
        if not f:
            fraction = None
        elif rear:
            fraction = 0.0
        elif front:
            fraction = 1.0
        elif self.slide_travel and self.position_known["nema23"]:
            fraction = self.nema23_position_steps / self.slide_travel
        else:
            fraction = None
        aligned = f.get('DUT_ALIGNED') == 'True' if f else None
        self.sensor_panel_box.slide.set_state(fraction, rear, front, aligned, f.get('MOVING23') == 'True')
        if getattr(self, "motor_window", None) is not None:
            self.motor_window.update_position_labels()

    def log_motor_positions(self):
        self.log(self.position_text())

    def closeEvent(self, event):
        if self.controller and self.controller.isRunning():
            self.controller.request_stop()
            if not self.controller.wait(5000):
                event.ignore(); return
        if getattr(self, 'motor_window', None): self.motor_window.close()
        event.accept()

    def show_hide_log(self):
        if self.log_output.isVisible():
            self.log_output.hide()
            self.toggle_log.setText("Show log")
        else:
            self.log_output.show()
            self.toggle_log.setText("Hide log")
            self.splitter.setSizes([560, 170])

    def log(self, message, level="info"):
        colors = {"info": "#D8DEE3", "controller": "#9AA7B3", "success": "#6CC296",
                  "warning": "#E3C25B", "error": "#EE7A68"}
        stamp = time.strftime("%H:%M:%S")
        self.log_output.append(
            f'<span style="color:#5D6A76;">{stamp}</span>&nbsp;&nbsp;'
            f'<span style="color:{colors.get(level, "#D8DEE3")};">{escape(str(message))}</span>')


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    pick_fonts()
    app.setFont(QFont(FONTS["ui"], 10))
    window = MainWindow(sim_mode="--pi" not in sys.argv)
    window.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
