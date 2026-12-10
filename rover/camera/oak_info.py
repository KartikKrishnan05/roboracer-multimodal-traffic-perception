#!/usr/bin/env python3
"""Print what the OAK reports about itself: name, USB speed, sensors per socket, factory calibration, IMU.
No ROS needed. Uses the depthai v2 Python API (pip3 install --user "depthai<3").
Claude, 2026-12-09. Usage: python3 oak_info.py [--usb2]
"""
import sys
import depthai as dai

USB2 = "--usb2" in sys.argv   # force USB 2 (HIGH speed): less power/bandwidth, to test power problems

print("depthai version:", dai.__version__)
devices = dai.Device.getAllAvailableDevices()
print("devices found:", len(devices))
for d in devices:
    print("  ", d.getMxId(), d.name, d.state)
if not devices:
    raise SystemExit("No OAK found. Check lsusb | grep 03e7 and that no other program uses the camera.")

def open_device():
    if not USB2:
        return dai.Device()
    try:
        return dai.Device(dai.OpenVINO.VERSION_UNIVERSAL, dai.UsbSpeed.HIGH)
    except Exception:
        return dai.Device(dai.Pipeline(), dai.UsbSpeed.HIGH)

with open_device() as dev:
    print("device name:", dev.getDeviceName())
    print("MXID:", dev.getMxId())
    print("USB speed:", dev.getUsbSpeed().name, "(SUPER/SUPER_PLUS = USB 3)")
    sensors = dev.getCameraSensorNames()
    print("sensors per socket:")
    for sock, name in sensors.items():
        print("   ", sock, "->", name)
    print("camera features:")
    for f in dev.getConnectedCameraFeatures():
        print("   ", f)
    try:
        print("IMU:", dev.getConnectedIMU())
    except Exception as e:
        print("IMU: n/a", e)

    calib = dev.readCalibration()
    try:
        eeprom = calib.getEepromData()
        print("EEPROM product/board:", eeprom.productName, "/", eeprom.boardName)
    except Exception as e:
        print("EEPROM: n/a", e)
    for sock in sensors.keys():
        try:
            w, h = 1280, 800
            K = calib.getCameraIntrinsics(sock, w, h)
            D = calib.getDistortionCoefficients(sock)
            hfov = calib.getFov(sock)
            print(f"calibration {sock} at {w}x{h}: fx={K[0][0]:.1f} fy={K[1][1]:.1f} cx={K[0][2]:.1f} cy={K[1][2]:.1f} "
                  f"HFOV={hfov:.1f} deg, distortion model={calib.getDistortionModel(sock)}, D[:5]={[round(x, 4) for x in D[:5]]}")
        except Exception as e:
            print(f"calibration {sock}: n/a ({e})")
    try:
        print("stereo baseline [cm]:", round(calib.getBaselineDistance(), 2))
    except Exception as e:
        print("baseline: n/a", e)
