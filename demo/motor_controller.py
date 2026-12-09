import sys
import time
import threading
from gpiozero import DigitalInputDevice, DigitalOutputDevice
from gpiozero.pins.lgpio import LGPIOFactory

from hardware_config import load, DEFAULT
config = load(sys.argv[1]) if len(sys.argv)>1 else load()
for key in DEFAULT:
    globals()[key] = config[key]
factory = LGPIOFactory()

# PHOTO INTERRUPTER SENSORS
dut_alignment_sensor = DigitalInputDevice(dut_alignment_pin, pull_up=True, bounce_time=0.01, pin_factory=factory)
home_position_sensor = DigitalInputDevice(home_position_pin, pull_up=True, bounce_time=0.01, pin_factory=factory)

# LIMIT SWITCH SENSORS
forward_limit_sensor = DigitalInputDevice(forward_limit_pin, pull_up=True, bounce_time=0.01, pin_factory=factory)
backward_limit_sensor = DigitalInputDevice(backward_limit_pin, pull_up=True, bounce_time=0.01, pin_factory=factory)

# NEMA 23 MOTOR CONTROL PINS
PUL23 = DigitalOutputDevice(pul23_pin, pin_factory=factory)
DIR23 = DigitalOutputDevice(dir23_pin, pin_factory=factory)
ENA23 = DigitalOutputDevice(ena23_pin, active_high=False, initial_value=False, pin_factory=factory)

# NEMA 17 MOTOR CONTROL PINS
PUL17 = DigitalOutputDevice(pul17_pin, pin_factory=factory)
DIR17 = DigitalOutputDevice(dir17_pin, pin_factory=factory)
ENA17 = DigitalOutputDevice(ena17_pin, active_high=False, initial_value=False, pin_factory=factory)

# SENSOR POLARITIES (this does not need to change unless you change the wiring of the sensors)
OPTICAL_ENGAGED_WHEN_ACTIVE = True
LIMIT_ENGAGED_WHEN_ACTIVE = True

# MOTOR CONTROL PARAMETERS
STEP_HIGH_S = 0.001
STEP_LOW_S = 0.005
SEEK_STEP_LOW_S = 0.012  # slower stepping while searching for a photo sensor so a narrow slot is not stepped over
ENABLE_SETTLE_S = 0.5
DIR_SETTLE_S = 0.005

# STATE VARIABLES
state_lock = threading.RLock()
shutdown = threading.Event()
moving = {m: threading.Event() for m in ('17', '23')}
direction = {'17': 1, '23': 1}
remaining = {'17': None, '23': None}
position = {'17': 0, '23': 0}
jog_deadline = {'17': None, '23': None}
seek = {'17': None, '23': None}  # None, 'ALIGN' or 'HOME': stop pulsing when that photo sensor condition is met
pulses = {'17': PUL17, '23': PUL23}
dirs = {'17': DIR17, '23': DIR23}
enables = {'17': ENA17, '23': ENA23}

# CHECK IF SENSOR IS ENGAGED BASED ON POLARITY
def engaged(device, polarity):
    return device.is_active == polarity

# SENSOR STATE CHECK FUNCTIONS
def dut_alignment_sensor_engaged():
    return engaged(dut_alignment_sensor, OPTICAL_ENGAGED_WHEN_ACTIVE)

def home_position_sensor_engaged():
    return engaged(home_position_sensor, OPTICAL_ENGAGED_WHEN_ACTIVE)

def forward_limit():
    return engaged(forward_limit_sensor, LIMIT_ENGAGED_WHEN_ACTIVE)

def backward_limit():
    return engaged(backward_limit_sensor, LIMIT_ENGAGED_WHEN_ACTIVE)

def home_position():
    return dut_alignment_sensor_engaged() and home_position_sensor_engaged()

def dut_aligned():
    return engaged(dut_alignment_sensor, OPTICAL_ENGAGED_WHEN_ACTIVE)

# PHOTO SENSOR SEEK TARGETS (used by the SEEK command)
SEEK_TARGETS = {'ALIGN': dut_aligned, 'HOME': home_position, 'FWD_LIMIT': forward_limit}
SEEK_DONE_MSG = {'ALIGN': 'NEMA17_ALIGNED', 'HOME': 'NEMA17_HOME_REACHED', 'FWD_LIMIT': 'NEMA23_FORWARD_LIMIT_REACHED'}

# SENSOR MOVEMENT POLICIES
def can_move(motor, d):
    if motor == '17':
        return backward_limit() and not forward_limit() and not moving['23'].is_set()
    if moving['17'].is_set() or (forward_limit() and backward_limit()):
        return False
    return (not forward_limit() and dut_aligned()) if d == 1 else not backward_limit()

# PRINT STATUS OF ALL SENSORS AND MOTORS
def print_status():
    with state_lock:
        fields = dict(SENSOR7=dut_alignment_sensor_engaged(), SENSOR8=home_position_sensor_engaged(),
                      HOME=home_position(), DUT_ALIGNED=dut_aligned(),
                      FORWARD_LIMIT=forward_limit(), BACKWARD_LIMIT=backward_limit())
        for m in ('17', '23'):
            fields['MOVING'+m] = moving[m].is_set()
            fields['REMAINING'+m] = (remaining[m] if remaining[m] is not None else
                                     'CONTINUOUS' if moving[m].is_set() else 0)
            fields['POSITION'+m] = position[m]
        print('STATUS ' + ' '.join(f'{k}={v}' for k,v in fields.items()), flush=True)

# STOP MOTOR FUNCTION
def stop_locked(motor):

    motors = (
        ('17', '23')
        if motor == 'ALL'
        else (motor,)
    )

    for m in motors:

        moving[m].clear()
        jog_deadline[m] = None
        seek[m] = None

        pulses[m].off()

        remaining[m] = None

        enables[m].off()

def stop_motor(motor):
    with state_lock:
        stop_locked(motor)
        print(f'STOPPED MOTOR={motor}', flush=True)
        print_status()

def sensor_changed():
    with state_lock:
        if shutdown.is_set():
            return
        if moving['23'].is_set() and direction['23'] == 1 and not dut_aligned():
            stop_locked('23')
            print('NEMA23_STOPPED_ALIGNMENT_LOST', flush=True)
        print('DUT_HOME_POSITION' if home_position() else 'DUT_ALIGNED' if dut_aligned() else 'DUT_NOT_ALIGNED', flush=True)
        print_status()

def limits_changed():
    with state_lock:
        if shutdown.is_set():
            return
        if moving['23'].is_set() and seek['23'] == 'FWD_LIMIT' and forward_limit():
            stop_locked('23')
            print(SEEK_DONE_MSG['FWD_LIMIT'], flush=True)
            print_status()
            return
        for m in ('23','17'):
            if moving[m].is_set() and not can_move(m, direction[m]):
                stop_locked(m)
                print(f'NEMA{m}_STOPPED_INTERLOCK', flush=True)
        print_status()

def motor_worker(motor):

    event = moving[motor]
    pulse = pulses[motor]

    try:
        while not shutdown.is_set():

            if not event.wait(timeout=0.1):
                continue

            with state_lock:

                if shutdown.is_set() or not event.is_set():
                    continue

                if jog_deadline[motor] is not None and time.monotonic() >= jog_deadline[motor]:
                    stop_locked(motor)
                    print(f'NEMA{motor}_STOPPED_JOG_TIMEOUT', flush=True)
                    print_status()
                    continue

                # Seek: stop as soon as the target sensor / limit is engaged (NEMA 17 keeps holding torque)
                if seek[motor] is not None and SEEK_TARGETS[seek[motor]]():
                    kind = seek[motor]
                    if motor == '17':
                        event.clear()
                        seek[motor] = None
                        remaining[motor] = None
                        pulse.off()
                    else:
                        stop_locked(motor)
                    print(SEEK_DONE_MSG[kind], flush=True)
                    print_status()
                    continue

                if not can_move(motor, direction[motor]):
                    stop_locked(motor)
                    print(
                        f'NEMA{motor}_STOPPED_INTERLOCK',
                        flush=True
                    )
                    print_status()
                    continue

                # Stop if driver is unexpectedly disabled
                if not enables[motor].is_active:
                    stop_locked(motor)
                    print(f'ERROR_NEMA{motor}_DISABLED', flush=True)
                    print_status()
                    continue

                # Generate one complete step pulse
                pulse.on()
                time.sleep(STEP_HIGH_S)
                pulse.off()

                # Update position counter
                position[motor] += direction[motor]

                # Fixed-step movement
                if remaining[motor] is not None:

                    remaining[motor] -= 1

                    if remaining[motor] <= 0:

                        if motor == '17':
                            # Stop sending pulses but maintain holding torque
                            kind = seek[motor]
                            event.clear()
                            remaining[motor] = None
                            seek[motor] = None
                            pulse.off()

                        else:
                            kind = seek[motor]
                            stop_locked(motor)

                        if kind is None:
                            print(
                                f'NEMA{motor}_COMPLETE',
                                flush=True
                            )
                        elif SEEK_TARGETS[kind]():
                            # Sensor engaged on the very last step
                            print(SEEK_DONE_MSG[kind], flush=True)
                        else:
                            print(f'NEMA{motor}_SEEK_FAILED {kind}', flush=True)

                        print_status()

            time.sleep(SEEK_STEP_LOW_S if seek[motor] in ('ALIGN', 'HOME') else STEP_LOW_S)

    except Exception as exc:

        print(
            f'ERROR_MOTOR{motor}: {type(exc).__name__}: {exc}',
            flush=True
        )

        shutdown.set()

    finally:

        with state_lock:
            stop_locked('ALL')

def start_motor(motor, d, steps=None, jog=False, seek_kind=None):

    if d not in (-1, 1):
        print('ERROR_INVALID_DIRECTION', flush=True)
        return

    if steps is not None and steps <= 0:
        print('ERROR_INVALID_STEPS', flush=True)
        return

    with state_lock:

        if shutdown.is_set():
            return

        if moving[motor].is_set():
            print(
                f'ERROR_NEMA{motor}_BUSY_STOP_FIRST',
                flush=True
            )
            return

        if not can_move(motor, d):
            print(
                f'ERROR_NEMA{motor}_INTERLOCK',
                flush=True
            )
            print_status()
            return

        # Already at the sensor target: nothing to do
        if seek_kind is not None and SEEK_TARGETS[seek_kind]():
            print(SEEK_DONE_MSG[seek_kind], flush=True)
            print_status()
            return

        # Ensure STEP starts LOW
        pulses[motor].off()

        # Enable driver only if not already enabled
        if not enables[motor].is_active:
            enables[motor].on()
            time.sleep(ENABLE_SETTLE_S)

        # Set direction after enabling driver
        direction[motor] = d

        if d == 1:
            dirs[motor].on()
        else:
            dirs[motor].off()

        time.sleep(DIR_SETTLE_S)

        # Recheck safety conditions after settling
        if shutdown.is_set() or not can_move(motor, d):
            stop_locked(motor)
            print(
                f'ERROR_NEMA{motor}_INTERLOCK',
                flush=True
            )
            print_status()
            return

        # Set number of steps
        remaining[motor] = steps
        seek[motor] = seek_kind

        # Start movement
        jog_deadline[motor] = time.monotonic() + 0.75 if jog else None
        moving[motor].set()

        mode = (
            'CONTINUOUS'
            if steps is None
            else f'STEPS={steps}'
        )
        if seek_kind is not None:
            mode += f' SEEK={seek_kind}'

        print(
            f'NEMA{motor}_STARTED DIRECTION={d} {mode}',
            flush=True
        )

        print_status()

def process_command(line):
    parts = line.strip().upper().split()
    if not parts:
        return True
    command = parts[0]
    if command == 'QUIT':
        return False
    if command == 'STATUS' and len(parts) == 1:
        print_status()
    elif command == 'STOP' and len(parts) == 2 and parts[1] in ('17','23','ALL'):
        stop_motor(parts[1])
    elif command == 'ZERO' and len(parts) == 2 and parts[1] in position:
        m = parts[1]
        with state_lock:
            if moving[m].is_set():
                print(f'ERROR_NEMA{m}_BUSY_STOP_FIRST', flush=True)
            else:
                position[m] = 0
                print(f'ZEROED {m}', flush=True)
            print_status()
    elif command == 'JOG' and len(parts) == 3 and parts[1] in position and parts[2] in ('CW','CCW','FORWARD','BACKWARD'):
        start_motor(parts[1], 1 if parts[2] in ('CW','FORWARD') else -1, jog=True)
    elif command == 'JOG_KEEP' and len(parts) == 2 and parts[1] in position:
        with state_lock:
            m = parts[1]
            if moving[m].is_set() and jog_deadline[m] is not None and time.monotonic() < jog_deadline[m]:
                jog_deadline[m] = time.monotonic() + 0.75
    elif command == 'SEEK' and len(parts) == 5:
        # SEEK 17 <ALIGN|HOME> <CW|CCW> <max_steps>: rotate until the photo sensor condition is met
        kind = parts[2]
        d = {'CW':1,'CCW':-1}.get(parts[3])
        if parts[1] != '17' or kind not in SEEK_TARGETS or d is None:
            print('ERROR_INVALID_SEEK', flush=True)
            return True
        try:
            steps = int(parts[4])
        except ValueError:
            print('ERROR_INVALID_STEPS', flush=True)
            return True
        start_motor('17', d, steps, seek_kind=kind)
    elif command == 'ADVANCE' and len(parts) == 3 and parts[1] == '23':
        # ADVANCE 23 <max_steps>: move NEMA 23 forward until the forward limit switch is reached
        try:
            steps = int(parts[2])
        except ValueError:
            print('ERROR_INVALID_STEPS', flush=True)
            return True
        start_motor('23', 1, steps, seek_kind='FWD_LIMIT')
    elif command == 'MOVE' and len(parts) in (3,4):
        m = parts[1]
        d = {'FORWARD':1,'BACKWARD':-1,'CW':1,'CCW':-1}.get(parts[2])
        if m not in position or d is None:
            print('ERROR_INVALID_MOVE', flush=True)
            return True
        try:
            steps = int(parts[3]) if len(parts) == 4 else None
        except ValueError:
            print('ERROR_INVALID_STEPS', flush=True)
            return True
        start_motor(m,d,steps)
    else:
        print('ERROR_UNKNOWN_COMMAND', flush=True)
    return True

def main():
    for device in (dut_alignment_sensor,home_position_sensor):
        device.when_activated = device.when_deactivated = sensor_changed
    for device in (forward_limit_sensor,backward_limit_sensor):
        device.when_activated = device.when_deactivated = limits_changed
    threads = [threading.Thread(target=motor_worker,args=(m,)) for m in position]
    for thread in threads:
        thread.start()
    print('READY', flush=True)
    print_status()
    try:
        for line in sys.stdin:
            if shutdown.is_set() or not process_command(line):
                break
    except KeyboardInterrupt:
        pass
    finally:
        shutdown.set()
        with state_lock:
            stop_locked('ALL')
        for thread in threads:
            thread.join()
        for device in (dut_alignment_sensor,home_position_sensor,forward_limit_sensor,backward_limit_sensor,PUL17,DIR17,ENA17,PUL23,DIR23,ENA23):
            device.close()
        factory.close()
        print('SHUTDOWN_COMPLETE', flush=True)

if __name__ == '__main__':
    main()
