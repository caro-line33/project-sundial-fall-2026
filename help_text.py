PAGE_0_HELP = """Connect to the Raspberry Pi

This page opens the SSH connection the app uses to send motor commands to the Raspberry Pi.

1. Enter the Raspberry Pi's IP address in the IP Address field.
2. Enter the username and password for the Pi's SSH account.
3. Leave SSH Port set to 22 unless the Pi uses a different port.
4. Click Connect. When the connection succeeds, the status log displays “Connected to Raspberry Pi” and the app opens Initialize Motors.

If the connection fails, read the error in the status log. Check that the Pi is powered on and reachable from your computer, then verify the IP address, port, username, and password. After a successful connection, you can return to this page and use Reconnect to open a new SSH session."""


PAGE_1_HELP = """Initialize the motor GPIO connections

Enter the Raspberry Pi GPIO number wired to each motor driver input. Use BCM GPIO numbers, which identify the GPIO signals by name on a Pi pinout. For example, a wire connected to GPIO 17 goes in the field as 17. Each field must contain a different whole number from 0 through 27.

The NEMA 23 controls linear travel, and the NEMA 17 rotates the DUT board. Both drivers use EN to enable the driver, DIR to set the direction, and STEP to receive movement pulses. The NEMA 17 also uses M0, M1, and M2 to select the microstep size.

Compare the entered values with the actual wiring, then click Set Pins. The app saves the settings to motor_pin_config.json and enables Next: Select DUTs. If the status log reports an invalid configuration, check for blank fields, repeated GPIO numbers, or values outside the allowed range. If you move a wire to a different GPIO, update the corresponding field and click Set Pins again."""


PAGE_2_HELP = """Select DUT positions and test motor movement

The numbered buttons represent the 12 positions on the DUT board. Click the position of each device under test (DUT) you want to include. Click a selected position again to remove it. The Selected devices line updates as you make changes, and the queue follows the order in which you add positions.

Once you have selected at least one position, click Review Selected DUTs to display the queue in the status log. This step is for reviewing your selection. Automated DUT testing is currently unavailable.

Click Test Motors to open the manual controls. For either motor, enter the number of steps and the speed in pulses per second, choose a direction, then click Run Command on that motor's panel. Use the NEMA 23 panel for forward or backward linear travel. Use the NEMA 17 panel for clockwise or counterclockwise rotation and choose a step size from the microstepping menu. The angle shown beside each setting is the rotation per pulse.

When both axes are aligned at your reference position, click Set Current Position as Origin. This records the reference for the current session without moving either motor. Return to Origin moves the NEMA 23 first, then the NEMA 17. The return button is available when an origin is set, both positions are known, and the motors are idle."""