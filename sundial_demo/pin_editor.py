import json
from pathlib import Path
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QMessageBox,QScrollArea,QWidget,QButtonGroup)
from PyQt6.QtGui import QPixmap
from PyQt6.QtCore import Qt
from hardware_config import CONFIG, DEFAULT, validate, load

HEADER=[None,None,2,None,3,None,4,14,None,15,17,18,27,None,22,23,None,24,10,None,9,25,11,8,None,7,0,1,5,None,6,12,13,None,19,16,26,20,None,21]
POWER={1:'3V3',2:'5V',4:'5V',17:'3V3'}
GROUPS=[('NEMA 17','#3F7FB5',[('ena17_pin','EN17'),('dir17_pin','DIR17'),('pul17_pin','PUL17')]),('NEMA 23','#8C6BB1',[('ena23_pin','EN23'),('dir23_pin','DIR23'),('pul23_pin','PUL23')]),('Linear sensors','#C9A227',[('forward_limit_pin','FWD'),('backward_limit_pin','BACK')]),('Photo detectors','#C96F3B',[('dut_alignment_pin','DUT'),('home_position_pin','HOME')])]
SIGNALS={k:(label,color) for _,color,items in GROUPS for k,label in items}

class PinEditor(QDialog):
    def __init__(self,parent=None,editable=True):
        super().__init__(parent)
        self.setWindowTitle('Pin assignments (BCM GPIO)')
        self.resize(1000,780)
        self.editable=editable
        self.buttons={}; self.signal_buttons={}; self.selected='pul17_pin'
        self.data={}; self.load_error=None
        try: self.data=load().copy()
        except (ValueError,OSError) as e: self.load_error=str(e)
        root=QVBoxLayout(self)
        root.addWidget(QLabel('Pick a signal on the left, then click the header pin it is wired to. Right-click a pin to clear it.' if editable else 'Read-only while connected. Disconnect to change pins.'))
        row=QHBoxLayout(); root.addLayout(row,1)
        left=QVBoxLayout(); row.addLayout(left)
        self.group=QButtonGroup(self); self.group.setExclusive(True)
        for title,color,items in GROUPS:
            left.addWidget(QLabel(title))
            for key,label in items:
                b=QPushButton(); b.setCheckable(True); b.setEnabled(editable); b.setMinimumWidth(145)
                self.group.addButton(b); self.signal_buttons[key]=b; left.addWidget(b)
                b.clicked.connect(lambda checked=False,k=key:self.select(k))
        left.addStretch()
        self.signal_buttons[self.selected].setChecked(True)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setMinimumWidth(190)
        panel=QWidget(); grid=QGridLayout(panel); grid.setSpacing(3); grid.setAlignment(Qt.AlignmentFlag.AlignTop|Qt.AlignmentFlag.AlignHCenter); scroll.setWidget(panel); row.addWidget(scroll)
        for i,g in enumerate(HEADER,1):
            b=QPushButton(); b.setFixedSize(72,46); grid.addWidget(b,(i-1)//2,(i-1)%2); self.buttons[i]=b
            b.setEnabled(editable and g is not None and g>=2)
            b.clicked.connect(lambda checked=False,gpio=g:self.assign(gpio))
            b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda pos,gpio=g:self.clear(gpio))
        pic=QLabel(); pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pix=QPixmap(str(Path(__file__).with_name('pi_pinout.webp')))
        if pix.isNull(): pic.setText('Reference image not found: pi_pinout.webp')
        else: pic.setPixmap(pix.scaled(480,620,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
        row.addWidget(pic,1)
        self.note=QLabel(); self.note.setWordWrap(True); root.addWidget(self.note)
        footer=QHBoxLayout(); root.addLayout(footer)
        reset=QPushButton('Reset to defaults'); reset.setEnabled(editable); reset.clicked.connect(self.reset); footer.addWidget(reset)
        footer.addStretch()
        cancel=QPushButton('Cancel' if editable else 'Close'); cancel.clicked.connect(self.reject); footer.addWidget(cancel)
        self.save_button=QPushButton('Save configuration'); self.save_button.clicked.connect(self.save); footer.addWidget(self.save_button)
        self.refresh()
    def select(self,key):
        self.selected=key; self.refresh()
    def assign(self,gpio):
        if not self.editable or gpio is None or gpio<2: return
        for k,v in list(self.data.items()):
            if v==gpio: self.data.pop(k)
        self.data[self.selected]=gpio; self.load_error=None; self.refresh()
    def clear(self,gpio):
        if not self.editable or gpio is None or gpio<2: return
        for k,v in list(self.data.items()):
            if v==gpio: self.data.pop(k)
        self.refresh()
    def reset(self):
        if QMessageBox.question(self,'Reset pins','Replace assignments with default GPIO values?')==QMessageBox.StandardButton.Yes:
            self.data=DEFAULT.copy(); self.load_error=None; self.refresh()
    def refresh(self):
        for key,b in self.signal_buttons.items():
            label,color=SIGNALS[key]; g=self.data.get(key); active=key==self.selected
            b.setText(f'{label}  |  '+(f'GPIO {g}' if g is not None else 'Unassigned'))
            b.setStyleSheet(f'QPushButton {{background:{color};color:{"#1C252E" if color=="#C9A227" else "white"};padding:7px;border:3px solid {"#1C252E" if active else color};border-radius:5px;font-weight:{"bold" if active else "normal"};}}')
        for i,b in self.buttons.items():
            g=HEADER[i-1]; key=next((k for k,v in self.data.items() if v==g),None)
            name,color=SIGNALS[key] if key else ('','#3A4651')
            label=POWER.get(i,'GND') if g is None else f'GPIO {g}'
            b.setText(f'{label}\n{name}' if name else label); b.setToolTip(f'{label} (physical pin {i}): {name or "unassigned"}')
            b.setStyleSheet(f'QPushButton {{background:{color};color:{"#1C252E" if color=="#C9A227" else "white"};padding:0;font-size:10px;border-radius:4px;border:2px solid {"white" if key==self.selected else color};}} QPushButton:hover {{border:2px solid #D4A24C;}}')
        missing=[SIGNALS[k][0] for k in SIGNALS if k not in self.data]
        self.note.setText(('Could not load config: '+self.load_error+'\n' if self.load_error else '')+'Selected: '+SIGNALS[self.selected][0]+' | '+('Unassigned: '+', '.join(missing) if missing else 'All signals assigned.'))
        try: validate(self.data); valid=True
        except ValueError: valid=False
        self.save_button.setEnabled(self.editable and valid)
    def save(self):
        if not self.editable: return
        try:
            validate(self.data)
            path=Path(CONFIG); temp=path.with_suffix('.tmp')
            temp.write_text(json.dumps(self.data,indent=4)+'\n',encoding='utf-8'); temp.replace(path)
        except (ValueError,OSError) as e:
            QMessageBox.warning(self,'Invalid configuration',str(e)); return
        self.accept()