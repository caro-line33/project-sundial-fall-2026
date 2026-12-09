# Sundial fixture GUI

## Run the demo (no Pi, no network)

    pip install PyQt6
    python main_menu.py

It opens in **Simulated rig** mode. Press *Start simulated rig*. On *Set up*, press *Calibrate system*: the slide retracts, the board turns to home, and the slide runs to the front limit while the pulses are counted. Then go to *Run*, click a few board positions and press *Start positioning*. Tested DUTs turn a muted brass. *Restart test* clears those marks and starts again from the first queued DUT, re-homing first if needed.

The measured slide travel plus 15 % (at least 40 pulses) replaces the old hard-coded 7000-pulse limit. If a slide move runs that far without reaching its limit switch, the move stops and the GUI reports a possible stall or jam.

Simulated mode runs the real `motor_controller.py` on this computer. `sim_rig.py` replaces the GPIO pins with a model of the fixture: a 12-slot board with alignment and home flags, and a slide with rear and front limit switches. All interlocks, sensor searches and error messages come from the real controller code. *Rig speed* compresses the timing: 1× matches the Pi.

You can run the simulator by hand and type commands such as `STATUS`, `MOVE 23 BACKWARD 7000` or `SEEK 17 HOME CW 3333`:

    python sim_rig.py hardware_config.json

## Run against the real fixture

    pip install PyQt6 paramiko
    python main_menu.py --pi

Or switch to *Raspberry Pi over SSH* on the Connect step. Nothing about the SSH path has changed.

## Files

| File | Purpose |
|---|---|
| `main_menu.py` | The GUI |
| `workers.py` | SSH worker, plus the local simulated-rig worker |
| `sim_rig.py` | Fake GPIO and the fixture physics model |
| `motor_controller.py` | Controller that runs on the Pi (unchanged) |
| `hardware_config.py/.json` | Pin assignments |
| `pin_editor.py` | Pin assignment dialog |
