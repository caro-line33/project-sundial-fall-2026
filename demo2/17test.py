import time
from gpiozero import DigitalOutputDevice
from gpiozero.pins.lgpio import LGPIOFactory

factory = LGPIOFactory()

STEP = DigitalOutputDevice(26, pin_factory=factory)
DIR = DigitalOutputDevice(6, pin_factory=factory)
ENA = DigitalOutputDevice(5, active_high=False,
                          initial_value=False, pin_factory=factory)

try:
    DIR.on()
    ENA.on()
    time.sleep(0.1)

    for i in range(1000):
        STEP.on()
        time.sleep(0.001)
        STEP.off()
        time.sleep(0.005)

finally:
    STEP.off()
    ENA.off()

    STEP.close()
    DIR.close()
    ENA.close()
    factory.close()