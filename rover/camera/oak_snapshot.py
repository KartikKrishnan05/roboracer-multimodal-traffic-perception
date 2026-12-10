#!/usr/bin/env python3
"""Grab frames from the OAK (RGB, left, right, on-device stereo depth) WITHOUT ROS, measure FPS, save one image per stream.
Picks ColorCamera or MonoCamera per socket from the sensor name the device reports, so it also works if the W 97 uses
colour sensors on the stereo sockets. IR dot projector is switched OFF.
depthai v2 API (pip3 install --user "depthai<3"). Needs python3 opencv (cv2) and numpy.
Claude, 2026-12-09. Usage: python3 oak_snapshot.py [--fps 15] [--seconds 5] [--out ~/kartik/camera_test] [--no-depth]
"""
import argparse, os, time
import cv2
import numpy as np
import depthai as dai

MONO_SENSORS = {"OV9282", "OV7251"}          # grayscale sensors -> MonoCamera; everything else -> ColorCamera

p = argparse.ArgumentParser()
p.add_argument("--fps", type=float, default=15.0)
p.add_argument("--seconds", type=float, default=5.0)
p.add_argument("--out", default=os.path.expanduser("~/kartik/camera_test"))
p.add_argument("--usb2", action="store_true", help="force USB 2 (HIGH speed), e.g. to test power problems")
p.add_argument("--no-depth", action="store_true", help="skip on-device stereo depth")
args = p.parse_args()
os.makedirs(args.out, exist_ok=True)

A, B, C = dai.CameraBoardSocket.CAM_A, dai.CameraBoardSocket.CAM_B, dai.CameraBoardSocket.CAM_C

# 1) ask the device which sensors it has (opens and closes it once)
with (dai.Device(dai.Pipeline(), dai.UsbSpeed.HIGH) if args.usb2 else dai.Device()) as probe:
    sensors = probe.getCameraSensorNames()
    print("device:", probe.getDeviceName(), "| USB:", probe.getUsbSpeed().name, "| sensors:", {str(k): v for k, v in sensors.items()})
if not sensors:
    raise SystemExit("The device reports NO camera sensors on any socket (hardware/connection/power problem, not software). "
                     "Power-cycle the camera, try another USB port/cable or a powered hub, and test it on another computer.")

# 2) build the pipeline
pipeline = dai.Pipeline()
mono_out = {}

def add_cam(sock, stream):
    name = sensors.get(sock, "")
    xout = pipeline.create(dai.node.XLinkOut)
    xout.setStreamName(stream)
    if name in MONO_SENSORS:
        cam = pipeline.create(dai.node.MonoCamera)
        cam.setBoardSocket(sock)
        cam.setResolution(dai.MonoCameraProperties.SensorResolution.THE_800_P)
        cam.setFps(args.fps)
        cam.out.link(xout.input)
        mono_out[sock] = cam.out
        kind = "mono"
    else:
        cam = pipeline.create(dai.node.ColorCamera)
        cam.setBoardSocket(sock)
        cam.setResolution(dai.ColorCameraProperties.SensorResolution.THE_800_P)
        cam.setFps(args.fps)
        cam.setInterleaved(False)
        cam.isp.link(xout.input)                      # full 1280x800 ISP output
        kind = "color"
    print(f"  {stream:6s} socket {sock} sensor {name or '?'} -> {kind}")

print("pipeline:")
add_cam(A, "rgb")
if B in sensors: add_cam(B, "left")
if C in sensors: add_cam(C, "right")

if not args.no_depth and B in mono_out and C in mono_out:
    stereo = pipeline.create(dai.node.StereoDepth)
    stereo.setDefaultProfilePreset(dai.node.StereoDepth.PresetMode.HIGH_DENSITY)
    stereo.setLeftRightCheck(True)
    mono_out[B].link(stereo.left)
    mono_out[C].link(stereo.right)
    xd = pipeline.create(dai.node.XLinkOut)
    xd.setStreamName("depth")
    stereo.depth.link(xd.input)                       # uint16, millimetres, in the rectified right/left frame
    print("  depth  on-device StereoDepth (HIGH_DENSITY, LR-check)")
elif not args.no_depth:
    print("  depth  skipped: stereo sockets are not mono sensors (needs a different stereo input setup)")

# 3) run it
with (dai.Device(pipeline, dai.UsbSpeed.HIGH) if args.usb2 else dai.Device(pipeline)) as dev:
    for setter in ("setIrLaserDotProjectorIntensity", "setIrLaserDotProjectorBrightness"):
        try:
            getattr(dev, setter)(0)
            print("IR dot projector: off")
            break
        except Exception:
            pass
    names = dev.getOutputQueueNames()
    queues = {n: dev.getOutputQueue(n, maxSize=4, blocking=False) for n in names}
    counts = {n: 0 for n in names}
    last = {}
    lat = {n: [] for n in names}
    print(f"warming up 2 s, then measuring {args.seconds:.0f} s ...")
    t_end_warm = time.time() + 2.0
    while time.time() < t_end_warm:
        for q in queues.values():
            q.tryGet()
    t0 = time.time()
    while time.time() - t0 < args.seconds:
        for n, q in queues.items():
            msg = q.tryGet()
            if msg is not None:
                counts[n] += 1
                last[n] = msg
                lat[n].append((dai.Clock.now() - msg.getTimestamp()).total_seconds() * 1000)
        time.sleep(0.001)
    dt = time.time() - t0

    print("\nresults:")
    for n in names:
        fps = counts[n] / dt
        l = f"{np.median(lat[n]):.0f} ms" if lat[n] else "-"
        if n in last:
            frame = last[n].getFrame() if n == "depth" else last[n].getCvFrame()
            path = os.path.join(args.out, f"{n}.png")
            if n == "depth":
                valid = frame[frame > 0]
                info = f"{frame.shape[1]}x{frame.shape[0]} uint16 mm, valid {100 * valid.size / frame.size:.0f} %, " \
                       f"median {np.median(valid) / 1000:.2f} m" if valid.size else "no valid depth"
                cv2.imwrite(path, frame)                                     # 16-bit PNG, raw mm
                vis = cv2.applyColorMap(cv2.convertScaleAbs(frame, alpha=255.0 / 3000), cv2.COLORMAP_JET)  # 0-3 m
                cv2.imwrite(os.path.join(args.out, "depth_vis.png"), vis)
            else:
                info = f"{frame.shape[1]}x{frame.shape[0]}"
                cv2.imwrite(path, frame)
            print(f"  {n:6s} {fps:5.1f} fps (asked {args.fps:.0f}), latency {l}, {info} -> {path}")
        else:
            print(f"  {n:6s} NO FRAMES")
print(f"\ncopy to the Mac: scp -r f1tenth@<car IP>:{args.out} ~/Desktop/")
