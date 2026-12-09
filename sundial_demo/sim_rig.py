"""Simulated Sundial fixture.

Runs the real motor_controller.py unchanged, but swaps gpiozero for fake
GPIO devices wired to a small physics model of the rig:

  * a rotary board (NEMA 17) with 12 DUT slots; the alignment photo sensor
    sees a flag at every slot, the home sensor sees one flag at DUT 1
  * a linear slide (NEMA 23) with a rear and a front limit switch

Speak to it exactly like the controller on the Pi: one command per line on
stdin, controller messages on stdout.

    python3 -u sim_rig.py hardware_config.json

Environment knobs (all optional):
    SUNDIAL_SIM_SPEED   time compression, default 3 (1 = real Pi timing)
    SUNDIAL_SIM_START   "rotary,linear" start position in pulses,
                        default "-300,150" (off home, slide half out)
"""
import os
import sys
import queue
import threading
import types
from pathlib import Path

PPR = 1600                 # rotary pulses per board revolution (matches the GUI)
SLOTS = 12
SLOT_PITCH = PPR / SLOTS   # 133.33 pulses between DUTs
FLAG_HALF_WIDTH = 4        # pulses either side of a slot centre where a flag blocks the beam
SLIDE_TRAVEL = 420         # pulses from rear limit to front limit


# ---------------------------------------------------------------- fake GPIO
_outputs = {}
_inputs = {}
_pulse_hook = None
_callbacks = queue.Queue()


def _dispatch():
    # gpiozero calls edge callbacks from its own thread; do the same.
    while True:
        fn = _callbacks.get()
        try:
            fn()
        except Exception as exc:  # keep the rig alive, report like the Pi would
            print(f"SIM_CALLBACK_ERROR {type(exc).__name__}: {exc}", flush=True)


threading.Thread(target=_dispatch, daemon=True).start()


class DigitalOutputDevice:
    def __init__(self, pin, active_high=True, initial_value=False, pin_factory=None):
        self.pin = pin
        self._active = bool(initial_value)
        _outputs[pin] = self

    @property
    def is_active(self):
        return self._active

    def on(self):
        rising = not self._active
        self._active = True
        if rising and _pulse_hook is not None:
            _pulse_hook(self.pin)

    def off(self):
        self._active = False

    def close(self):
        pass


class DigitalInputDevice:
    def __init__(self, pin, pull_up=False, bounce_time=None, pin_factory=None):
        self.pin = pin
        self._active = False
        self.when_activated = None
        self.when_deactivated = None
        _inputs[pin] = self

    @property
    def is_active(self):
        return self._active

    def _set(self, value):
        if value == self._active:
            return
        self._active = value
        fn = self.when_activated if value else self.when_deactivated
        if fn is not None:
            _callbacks.put(fn)

    def close(self):
        pass


class LGPIOFactory:
    def close(self):
        pass


def _install_fake_gpiozero():
    gz = types.ModuleType("gpiozero")
    gz.DigitalInputDevice = DigitalInputDevice
    gz.DigitalOutputDevice = DigitalOutputDevice
    pins = types.ModuleType("gpiozero.pins")
    lg = types.ModuleType("gpiozero.pins.lgpio")
    lg.LGPIOFactory = LGPIOFactory
    gz.pins = pins
    pins.lgpio = lg
    sys.modules.update({"gpiozero": gz, "gpiozero.pins": pins, "gpiozero.pins.lgpio": lg})


# ------------------------------------------------------------------ physics
class Rig:
    def __init__(self, mc, rotary, linear):
        self.mc = mc
        self.lock = threading.Lock()
        self.rotary = rotary   # pulses; 0 = DUT 1 at the station with the home flag in the beam
        self.linear = linear   # pulses; 0 = rear limit, SLIDE_TRAVEL = front limit
        self.motor_of = {mc.pul17_pin: "17", mc.pul23_pin: "23"}
        self.update_sensors()

    def pulse(self, pin):
        motor = self.motor_of.get(pin)
        if motor is None:
            return
        mc = self.mc
        enable, direction = (mc.ENA17, mc.DIR17) if motor == "17" else (mc.ENA23, mc.DIR23)
        if not enable.is_active:
            return  # driver off: pulses do nothing
        step = 1 if direction.is_active else -1
        with self.lock:
            if motor == "17":
                if self.linear > 0:
                    return  # slide is out: the board is mechanically locked
                self.rotary += step
            else:
                # hard stops a little past each switch
                self.linear = max(-3, min(SLIDE_TRAVEL + 3, self.linear + step))
            self.update_sensors()

    def update_sensors(self):
        mc = self.mc
        offset = self.rotary % PPR
        nearest_slot = round(offset / SLOT_PITCH)
        aligned = abs(offset - nearest_slot * SLOT_PITCH) <= FLAG_HALF_WIDTH
        home = min(offset, PPR - offset) <= FLAG_HALF_WIDTH
        mc.dut_alignment_sensor._set(aligned)
        mc.home_position_sensor._set(home)
        mc.backward_limit_sensor._set(self.linear <= 0)
        mc.forward_limit_sensor._set(self.linear >= SLIDE_TRAVEL)


def main():
    global _pulse_hook
    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here))
    _install_fake_gpiozero()

    import motor_controller as mc  # loads the config named in sys.argv[1]

    speed = max(0.1, float(os.environ.get("SUNDIAL_SIM_SPEED", "3")))
    for name in ("STEP_HIGH_S", "STEP_LOW_S", "SEEK_STEP_LOW_S", "ENABLE_SETTLE_S", "DIR_SETTLE_S"):
        setattr(mc, name, getattr(mc, name) / speed)

    rotary, linear = (int(v) for v in os.environ.get("SUNDIAL_SIM_START", "-300,150").split(","))
    rig = Rig(mc, rotary, linear)
    _pulse_hook = rig.pulse
    print(f"Simulated fixture: board {rotary} pulses from home, slide {linear} pulses out, "
          f"{speed:g}x speed", flush=True)
    mc.main()


if __name__ == "__main__":
    main()
