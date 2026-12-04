import sys
import time
import threading
from gpiozero import DigitalInputDevice, DigitalOutputDevice
from gpiozero.pins.lgpio import LGPIOFactory

factory = LGPIOFactory()
sensor7 = DigitalInputDevice(7, pull_up=True, bounce_time=0.01, pin_factory=factory)
sensor8 = DigitalInputDevice(8, pull_up=True, bounce_time=0.01, pin_factory=factory)
switch20 = DigitalInputDevice(20, pull_up=True, bounce_time=0.01, pin_factory=factory)
switch21 = DigitalInputDevice(21, pull_up=True, bounce_time=0.01, pin_factory=factory)
PUL23 = DigitalOutputDevice(23, pin_factory=factory)
DIR23 = DigitalOutputDevice(22, pin_factory=factory)
ENA23 = DigitalOutputDevice(24, active_high=False, initial_value=False, pin_factory=factory)
PUL17 = DigitalOutputDevice(26, pin_factory=factory)
DIR17 = DigitalOutputDevice(6, pin_factory=factory)
ENA17 = DigitalOutputDevice(5, active_high=False, initial_value=False, pin_factory=factory)
# Verify sensor and driver polarities before enabling motor power.
OPTICAL_ENGAGED_WHEN_ACTIVE = True
LIMIT_ENGAGED_WHEN_ACTIVE = True
STEP_HIGH_S = 0.001
STEP_LOW_S = 0.005
state_lock = threading.RLock()
shutdown = threading.Event()
moving = {m: threading.Event() for m in ('17', '23')}
direction = {'17': 1, '23': 1}
remaining = {'17': None, '23': None}
position = {'17': 0, '23': 0}
pulses = {'17': PUL17, '23': PUL23}
dirs = {'17': DIR17, '23': DIR23}
enables = {'17': ENA17, '23': ENA23}

def engaged(device, polarity):
    return device.is_active == polarity

def sensor7_engaged():
    return engaged(sensor7, OPTICAL_ENGAGED_WHEN_ACTIVE)

def sensor8_engaged():
    return engaged(sensor8, OPTICAL_ENGAGED_WHEN_ACTIVE)

def forward_limit():
    return engaged(switch20, LIMIT_ENGAGED_WHEN_ACTIVE)

def backward_limit():
    return engaged(switch21, LIMIT_ENGAGED_WHEN_ACTIVE)

def home_position():
    return sensor7_engaged() and sensor8_engaged()

def dut_aligned():
    return sensor7_engaged()

def can_move(motor, d):
    if motor == '17':
        return backward_limit() and not forward_limit() and not moving['23'].is_set()
    if moving['17'].is_set() or (forward_limit() and backward_limit()):
        return False
    return (not forward_limit() and dut_aligned()) if d == 1 else not backward_limit()

def print_status():
    with state_lock:
        fields = dict(SENSOR7=sensor7_engaged(), SENSOR8=sensor8_engaged(),
                      HOME=home_position(), DUT_ALIGNED=dut_aligned(),
                      FORWARD_LIMIT=forward_limit(), BACKWARD_LIMIT=backward_limit())
        for m in ('17', '23'):
            fields['MOVING'+m] = moving[m].is_set()
            fields['REMAINING'+m] = (remaining[m] if remaining[m] is not None else
                                     'CONTINUOUS' if moving[m].is_set() else 0)
            fields['POSITION'+m] = position[m]
        print('STATUS ' + ' '.join(f'{k}={v}' for k,v in fields.items()), flush=True)
        
def stop_locked(motor):

    motors = (
        ('17', '23')
        if motor == 'ALL'
        else (motor,)
    )

    for m in motors:

        moving[m].clear()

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

                if not can_move(motor, direction[motor]):
                    stop_locked(motor)
                    print(
                        f'NEMA{motor}_STOPPED_INTERLOCK',
                        flush=True
                    )
                    print_status()
                    continue

                # Ensure driver is enabled
                if not enables[motor].is_active:
                    enables[motor].on()
                    time.sleep(0.005)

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

                        stop_locked(motor)

                        print(
                            f'NEMA{motor}_COMPLETE',
                            flush=True
                        )

                        print_status()

            time.sleep(STEP_LOW_S)

    except Exception as exc:

        print(
            f'ERROR_MOTOR{motor}: {type(exc).__name__}: {exc}',
            flush=True
        )

        shutdown.set()

    finally:

        with state_lock:
            stop_locked('ALL')

def start_motor(motor, d, steps=None):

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

        # Ensure STEP starts LOW
        pulses[motor].off()

        # Set direction
        direction[motor] = d

        if d == 1:
            dirs[motor].on()
        else:
            dirs[motor].off()

        # Set number of steps
        remaining[motor] = steps

        # Enable motor driver
        enables[motor].on()

        # Allow driver and direction signals to settle
        time.sleep(0.005)

        # Start movement only after hardware is configured
        moving[motor].set()

        mode = (
            'CONTINUOUS'
            if steps is None
            else f'STEPS={steps}'
        )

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
    for device in (sensor7,sensor8):
        device.when_activated = device.when_deactivated = sensor_changed
    for device in (switch20,switch21):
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
        for device in (sensor7,sensor8,switch20,switch21,PUL17,DIR17,ENA17,PUL23,DIR23,ENA23):
            device.close()
        factory.close()
        print('SHUTDOWN_COMPLETE', flush=True)

if __name__ == '__main__':
    main()
