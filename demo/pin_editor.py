import json
from pathlib import Path
from PyQt6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QComboBox,QMessageBox,QScrollArea,QWidget
from PyQt6.QtGui import QPixmap
from PyQt6.QtCore import Qt
from hardware_config import CONFIG,DEFAULT,validate,load
HEADER=[None,None,2,None,3,None,4,14,None,15,17,18,27,None,22,23,None,24,10,None,9,25,11,8,None,7,0,1,5,None,6,12,13,None,19,16,26,20,None,21]
POWER={1:'3V3',2:'5V',4:'5V',17:'3V3'}
SIGNALS={}
for m,color in [('17','#9333ea'),('23','#2563eb')]:
    for s in ('ena','dir','pul'): SIGNALS[s+m+'_pin']=(f'N{m} '+('EN' if s=='ena' else s.upper()),color)
SIGNALS.update(forward_limit_pin=('FWD limit','#eab308'),backward_limit_pin=('BACK limit','#eab308'),dut_alignment_pin=('DUT photo','#f97316'),home_position_pin=('HOME photo','#f97316'))
class PinEditor(QDialog):
    def __init__(self,parent=None,editable=True):
        super().__init__(parent); self.setWindowTitle('Hardware configuration — BCM GPIO'); self.resize(850,900)
        self.data=load(); self.editable=editable; self.buttons={}
        root=QVBoxLayout(self); root.addWidget(QLabel('Select a signal, then click its GPIO pin. Save before connecting.'))
        self.choice=QComboBox(); self.choice.addItem('Clear assignment',None)
        for key,(name,color) in SIGNALS.items(): self.choice.addItem(name,key)
        self.choice.setEnabled(editable); root.addWidget(self.choice)
        row=QHBoxLayout(); root.addLayout(row)
        pic=QLabel(); pix=QPixmap(str(Path(__file__).with_name('pi_pinout.webp'))); pic.setPixmap(pix.scaled(510,510,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)); row.addWidget(pic)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); panel=QWidget(); grid=QGridLayout(panel); grid.setSpacing(3); grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter); scroll.setWidget(panel); row.addWidget(scroll,1)
        for i,gpio in enumerate(HEADER,1):
            b=QPushButton(); b.setFixedSize(58,58); grid.addWidget(b,(i-1)//2,(i-1)%2); self.buttons[i]=b
            b.setEnabled(editable and gpio is not None and gpio>=2)
            b.clicked.connect(lambda checked=False,g=gpio:self.assign(g))
        self.note=QLabel(); root.addWidget(self.note)
        save=QPushButton('Save configuration' if editable else 'Close'); save.clicked.connect(self.save if editable else self.accept); root.addWidget(save)
        self.refresh()
    def assign(self,gpio):
        key=self.choice.currentData()
        for k,v in list(self.data.items()):
            if v==gpio: self.data.pop(k)
        if key: self.data[key]=gpio
        self.refresh()
    def refresh(self):
        for i,b in self.buttons.items():
            g=HEADER[i-1]; key=next((k for k,v in self.data.items() if v==g),None)
            name,color=SIGNALS[key] if key else ('','#526174')
            label=POWER.get(i,'GND') if g is None else f'GPIO {g}'
            b.setToolTip(f'Physical pin {i} | {label} | {name}'); b.setText(f'{i}\n'+(name.replace('N17 ','').replace('N23 ','').replace(' limit','').replace(' photo','') if name else label)); b.setStyleSheet(f'QPushButton {{background:{color};color:{"#111111" if color=="#eab308" else "white"};padding:0px;font-size:10px;border-radius:4px;}}')
        self.note.setText('Unassigned: '+', '.join(SIGNALS[k][0] for k in SIGNALS if k not in self.data) if len(self.data)<len(SIGNALS) else 'All signals assigned.')
    def save(self):
        try: validate(self.data); CONFIG.write_text(json.dumps(self.data,indent=2)+'\n')
        except (ValueError,OSError) as e: QMessageBox.warning(self,'Invalid configuration',str(e)); return
        self.accept()
