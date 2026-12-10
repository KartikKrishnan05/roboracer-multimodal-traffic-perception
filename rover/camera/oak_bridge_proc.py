#!/usr/bin/env python3.9
"""OAK-D Pro W 97 camera process for the ROS bridge (runs under Python 3.9 with depthai 2.34).

Why a separate process: depthai <= 2.30 does not detect this camera's sensors, depthai >= 2.31 has no Python 3.8
wheels, and ROS 2 Foxy's rclpy only exists for Python 3.8 (thesis repo DECISIONS.md 2026-12-09, option A).
This process talks to the camera and writes every frame to stdout in a simple binary format; oak_bridge_node.py
(Python 3.8, rclpy) starts it, reads stdout and publishes ROS messages.

Wire format per message: <uint32 header_len><uint32 payload_len><JSON header><payload bytes>  (little endian)
Header "type": "calib" (once at start), "frame" (image), "jpeg" (MJPEG-encoded RGB), "imu", "error".
Timestamps: depthai's host-synced device timestamps (CLOCK_MONOTONIC) converted to wall-clock ns, i.e. the same
clock ROS uses, so camera and LiDAR stamps are comparable.

Claude, 2026-12-09. Normally started by oak_bridge_node.py; for a standalone check:
  PYTHONPATH=~/kartik/tmp/dai234 python3.9 oak_bridge_proc.py --fps 15 > /dev/null
"""
import argparse
import json
import signal
import struct
import sys
import time

import depthai as dai

p = argparse.ArgumentParser()
p.add_argument("--fps", type=float, default=15.0)
p.add_argument("--no-raw-rgb", action="store_true", help="don't send raw BGR RGB frames")
p.add_argument("--mjpeg", action="store_true", help="also send on-device MJPEG-encoded RGB (small, for drives)")
p.add_argument("--mjpeg-quality", type=int, default=90)
p.add_argument("--no-lr", action="store_true", help="don't send the raw left/right mono images")
p.add_argument("--no-depth", action="store_true", help="no on-device stereo depth")
p.add_argument("--align", choices=["rgb", "right"], default="rgb", help="depth aligned to the RGB camera or the (rectified) right camera")
p.add_argument("--imu-rate", type=int, default=100, help="Hz, 0 = off")
p.add_argument("--laser", type=float, default=0.0, help="IR dot projector intensity 0..1 (0 = off)")
p.add_argument("--flood", type=float, default=0.0, help="IR flood light intensity 0..1 (0 = off)")
p.add_argument("--calib-out", default="", help="write the full factory calibration (EEPROM JSON) to this file")
args = p.parse_args()

OUT = sys.stdout.buffer
running = True


def stop(*_):
    global running
    running = False


signal.signal(signal.SIGINT, stop)
signal.signal(signal.SIGTERM, stop)


def log(msg):
    print(f"[oak_bridge_proc] {msg}", file=sys.stderr, flush=True)


def send(header, payload=b""):
    h = json.dumps(header).encode()
    OUT.write(struct.pack("<II", len(h), len(payload)))
    OUT.write(h)
    if payload:
        OUT.write(payload)
    OUT.flush()


def stamp_ns(td):
    """depthai timestamp (timedelta on the host's monotonic clock) -> wall-clock nanoseconds."""
    return int((td.total_seconds() + time.time() - time.monotonic()) * 1e9)


A, B, C = dai.CameraBoardSocket.CAM_A, dai.CameraBoardSocket.CAM_B, dai.CameraBoardSocket.CAM_C
W, H = 1280, 800

# ---------------------------------------------------------------- pipeline
pipeline = dai.Pipeline()


def xout(name, src):
    x = pipeline.create(dai.node.XLinkOut)
    x.setStreamName(name)
    src.link(x.input)


rgb = pipeline.create(dai.node.ColorCamera)
rgb.setBoardSocket(A)
rgb.setResolution(dai.ColorCameraProperties.SensorResolution.THE_800_P)
rgb.setFps(args.fps)
rgb.setInterleaved(False)
rgb.setVideoSize(W, H)
if not args.no_raw_rgb:
    xout("rgb", rgb.isp)
if args.mjpeg:
    enc = pipeline.create(dai.node.VideoEncoder)
    enc.setDefaultProfilePreset(args.fps, dai.VideoEncoderProperties.Profile.MJPEG)
    enc.setQuality(args.mjpeg_quality)
    rgb.video.link(enc.input)
    xout("rgb_jpeg", enc.bitstream)

need_mono = not (args.no_lr and args.no_depth)
if need_mono:
    left = pipeline.create(dai.node.MonoCamera)
    left.setBoardSocket(B)
    left.setResolution(dai.MonoCameraProperties.SensorResolution.THE_800_P)
    left.setFps(args.fps)
    right = pipeline.create(dai.node.MonoCamera)
    right.setBoardSocket(C)
    right.setResolution(dai.MonoCameraProperties.SensorResolution.THE_800_P)
    right.setFps(args.fps)
    if not args.no_lr:
        xout("left", left.out)
        xout("right", right.out)
    if not args.no_depth:
        stereo = pipeline.create(dai.node.StereoDepth)
        preset = getattr(dai.node.StereoDepth.PresetMode, "DEFAULT", None) or dai.node.StereoDepth.PresetMode.HIGH_DENSITY
        stereo.setDefaultProfilePreset(preset)
        stereo.setLeftRightCheck(True)
        if args.align == "rgb":
            stereo.setDepthAlign(A)
            stereo.setOutputSize(W, H)
        left.out.link(stereo.left)
        right.out.link(stereo.right)
        xout("depth", stereo.depth)              # uint16, millimetres

if args.imu_rate > 0:
    imu = pipeline.create(dai.node.IMU)
    imu.enableIMUSensor([dai.IMUSensor.ACCELEROMETER_RAW, dai.IMUSensor.GYROSCOPE_RAW], args.imu_rate)
    imu.setBatchReportThreshold(1)
    imu.setMaxBatchReports(10)
    xout("imu", imu.out)

# ---------------------------------------------------------------- run
with dai.Device(pipeline) as dev:
    sensors = dev.getCameraSensorNames()
    if not sensors:
        send({"type": "error", "msg": "camera reports no image sensors (depthai too old?)"})
        sys.exit(2)
    log(f"device {dev.getDeviceName()} {dev.getMxId()} USB {dev.getUsbSpeed().name} sensors "
        f"{ {str(k): v for k, v in sensors.items()} } depthai {dai.__version__}")
    for fn, val in (("setIrLaserDotProjectorIntensity", args.laser), ("setIrFloodLightIntensity", args.flood)):
        try:
            getattr(dev, fn)(val)
        except Exception as e:
            log(f"{fn} failed: {e}")
    log(f"IR dot projector {args.laser}, flood light {args.flood}")

    calib = dev.readCalibration()
    if args.calib_out:
        try:
            calib.eepromToJsonFile(args.calib_out)
            log(f"factory calibration written to {args.calib_out}")
        except Exception as e:
            log(f"calibration dump failed: {e}")

    def cam_info(sock):
        K = calib.getCameraIntrinsics(sock, W, H)
        D = list(calib.getDistortionCoefficients(sock))
        return {"width": W, "height": H, "K": [v for row in K for v in row], "D": D}

    info = {"rgb": cam_info(A), "left": cam_info(B), "right": cam_info(C)}
    info["depth"] = info["rgb"] if args.align == "rgb" else info["right"]
    send({"type": "calib", "info": info, "depth_frame": args.align, "baseline_cm": calib.getBaselineDistance(),
          "device": dev.getDeviceName(), "mxid": dev.getMxId(), "depthai": dai.__version__})

    queues = {n: dev.getOutputQueue(n, maxSize=8, blocking=False) for n in dev.getOutputQueueNames()}
    log(f"streams: {sorted(queues)}  fps {args.fps}")
    try:
        while running:
            got = False
            for name, q in queues.items():
                msg = q.tryGet()
                if msg is None:
                    continue
                got = True
                if name == "imu":
                    for pk in msg.packets:
                        a, g = pk.acceleroMeter, pk.gyroscope
                        send({"type": "imu", "stamp": stamp_ns(a.getTimestamp()),
                              "acc": [a.x, a.y, a.z], "gyro": [g.x, g.y, g.z]})
                elif name == "rgb_jpeg":
                    send({"type": "jpeg", "stream": "rgb", "stamp": stamp_ns(msg.getTimestamp()),
                          "seq": msg.getSequenceNum()}, msg.getData().tobytes())
                else:
                    if name == "rgb":
                        img, enc = msg.getCvFrame(), "bgr8"          # ISP YUV420 -> BGR
                    elif name == "depth":
                        img, enc = msg.getFrame(), "16UC1"
                    else:
                        img, enc = msg.getFrame(), "mono8"
                    h, w = img.shape[:2]
                    send({"type": "frame", "stream": name, "stamp": stamp_ns(msg.getTimestamp()),
                          "seq": msg.getSequenceNum(), "width": w, "height": h, "encoding": enc,
                          "step": int(img.strides[0])}, img.tobytes())
            if not got:
                time.sleep(0.001)
    except BrokenPipeError:
        pass
log("stopped")
