# Setting up DSU motion controls

BOTW Companion includes a Cemuhook/DSU-compatible server. It sends motion data
from a supported controller to Ryujinx or Cemu on `127.0.0.1:26760`.

## Controllers

The engine uses SDL3 and offers only sources that provide both a gyroscope and
an accelerometer. A Joy-Con pair is grouped as one grip-style source. Actual
support depends on the hardware, connection, operating system, and SDL3 driver.

## In BOTW Companion

1. Connect the controller over Bluetooth or USB.
2. Find the gyroscope panel at the top of the page.
3. Select an available source.
4. Choose **Enable**.
5. Keep the controller still during calibration.
6. Wait for **Gyroscope ready**.

Diagnostics include sample rate, jitter, sample age, calibration quality,
anomalies, and network state.

## Linux controller access

On Linux a program may read a controller only when the system allows it. Steam
usually installs that rule already. If the motion page reports that access is
denied, open **Allow controllers** from the BOTW Companion menu entry, or run
the AppImage with `--autoriser-manettes`, confirm with your password, then
reconnect the controller. It writes one rule limited to
Nintendo devices in `/etc/udev/rules.d/70-botw-companion-controllers.rules`;
delete that file to revoke it. Reading Joy-Con motion on Linux has not yet been
checked on real hardware.

If the motion page names **Steam Input**, Steam has taken the controller and
shows a virtual gamepad without motion: turn off Steam Input for that type of
controller in the Controller settings of Steam, or close Steam, then reconnect
the controller. If it names **hid_nintendo**, the kernel driver handles the
controller; allow controllers as above and reconnect it. As a last resort,
unload the driver with `sudo modprobe -r hid_nintendo` to test, and blacklist it
only if nothing else relies on it. Both messages come from community reports and
have not been confirmed with a real controller.

## In the emulator

Configure a Cemuhook/DSU motion source with:

```text
Host: 127.0.0.1
Port: 26760
Slot: 1
```

Menu names vary by emulator version. In Cemu, the source is in the Wii U
GamePad input or motion settings. Ryujinx versions with Cemuhook support expose
it in controller motion settings.

DSU carries motion only. Configure buttons and sticks normally in the emulator.

## Shutdown and local data

The DSU engine is disabled by default and starts only after an action in the
interface. Its log is stored as `joycon-dsu.log` in the BOTW Companion data
directory; the interface shows the exact path.

For controller detection or port errors, see
[DSU motion controls do not work](TROUBLESHOOTING.md#dsu-motion-controls-do-not-work).
