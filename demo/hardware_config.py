import json
from pathlib import Path
DEFAULT = dict(pul17_pin=26,dir17_pin=6,ena17_pin=5,pul23_pin=23,dir23_pin=22,ena23_pin=24,forward_limit_pin=20,backward_limit_pin=21,dut_alignment_pin=7,home_position_pin=8)
CONFIG = Path(__file__).with_name('hardware_config.json')
def validate(data):
    if set(data)!=set(DEFAULT) or any(type(v) is not int or not 2<=v<=27 for v in data.values()) or len(set(data.values()))!=len(data):
        raise ValueError('Assign every signal a unique BCM GPIO from 2 to 27.')
    return data
def load(path=CONFIG):
    return validate(json.loads(Path(path).read_text()))
