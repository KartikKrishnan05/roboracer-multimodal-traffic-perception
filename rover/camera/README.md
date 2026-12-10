# OAK-D Pro W 97 camera tests (no ROS, no depthai-ros)

Claude, 2026-12-09. Decision: own camera node with the current `depthai` Python library instead of depthai-ros 2.7.1, which crashes with the W 97 (thesis repo DECISIONS.md 2026-12-09). These two scripts are step 1. The ROS 2 node comes once they work.

## 0. Is the camera detected? (no install needed)
```bash
lsusb | grep 03e7                 # 03e7:2485 = found, not booted (normal when no program uses it); 03e7:f63b = booted/in use
lsusb -t                          # the Movidius device should hang below a 5000M port (USB 3); 480M = USB 2 (too slow for stereo)
ls -l /etc/udev/rules.d/80-movidius.rules   # USB permission rule (needed so non-root can open it)
dev=$(lsusb | awk '/03e7/ {print $2"/"substr($4,1,3)}'); ls -l /dev/bus/usb/$dev   # should be crw-rw-rw-
sudo dmesg | grep -i -E "03e7|movidius" | tail -5
```
If the udev rule is missing:
`echo 'SUBSYSTEM=="usb", ATTRS{idVendor}=="03e7", MODE="0666"' | sudo tee /etc/udev/rules.d/80-movidius.rules && sudo udevadm control --reload-rules && sudo udevadm trigger`, then replug the camera.

## 1. Install the library (needs internet once, e.g. via the Mac's dock LAN, thesis repo docs/car-access.md)
```bash
python3 -c "import cv2, numpy; print('cv2', cv2.__version__, 'numpy', numpy.__version__)"   # should already exist
pip3 install --user "depthai<3"            # v2 API (v3 changed the API); installs into ~/.local only
python3 -c "import depthai; print(depthai.__version__)"
```
Undo: `pip3 uninstall depthai`.

## 2. Copy the scripts to the car (on the Mac)
```bash
ssh f1tenth@192.168.178.171 'mkdir -p ~/kartik'
scp -r ~/roboracer-multimodal-traffic-perception/rover/camera f1tenth@192.168.178.171:~/kartik/
```

## 3. Run (no ROS camera driver may run at the same time)
```bash
cd ~/kartik/camera
python3 oak_info.py                     # name, USB speed, sensor per socket, factory calibration, baseline, IMU
python3 oak_snapshot.py --fps 15        # RGB/left/right/depth: FPS, latency, one PNG each in ~/kartik/camera_test
```
Then on the Mac: `scp -r f1tenth@192.168.178.171:~/kartik/camera_test ~/Desktop/`.
