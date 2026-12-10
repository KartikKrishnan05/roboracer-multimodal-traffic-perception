#!/usr/bin/env python3
"""ROS 2 Foxy node (Python 3.8) that publishes the OAK-D Pro W 97 camera via oak_bridge_proc.py (Python 3.9, depthai 2.34).

Topics (match rover/config/topics.env):
  /oak/rgb/image_raw (bgr8)            /oak/rgb/camera_info        /oak/rgb/image_raw/compressed (jpeg, if mjpeg:=true)
  /oak/left/image_raw (mono8, raw)     /oak/left/camera_info
  /oak/right/image_raw (mono8, raw)    /oak/right/camera_info
  /oak/stereo/image_raw (16UC1, mm)    /oak/stereo/camera_info     (aligned to the RGB camera by default)
  /oak/imu/data (accel + gyro, no orientation)
CameraInfo: factory calibration, 1280x800, distortion_model rational_polynomial with the first 8 of depthai's 14
coefficients (the full EEPROM JSON is written next to it, see calib_dir). Left/right are NOT rectified.

Parameters (ros2 run-style: --ros-args -p name:=value):
  fps 15.0 | raw_rgb true | mjpeg false | lr true | depth true | align rgb|right | imu_rate 100 | laser 0.0 | flood 0.0
  python39 /usr/bin/python3.9 | dai_path ~/kartik/tmp/dai234 | calib_dir ~/kartik/rover/<date>/meta ('' = no dump)

Claude, 2026-12-09. Start with rover/scripts/oak.sh.
"""
import array
import json
import os
import struct
import subprocess
import sys
import threading
import time

import rclpy
from rclpy.node import Node
from builtin_interfaces.msg import Time
from sensor_msgs.msg import CameraInfo, CompressedImage, Image, Imu

HERE = os.path.dirname(os.path.abspath(__file__))
FRAMES = {"rgb": "oak_rgb_camera_optical_frame", "left": "oak_left_camera_optical_frame",
          "right": "oak_right_camera_optical_frame", "imu": "oak_imu_frame"}


def to_time(ns):
    return Time(sec=ns // 1_000_000_000, nanosec=ns % 1_000_000_000)


def read_exact(f, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = f.read(n - len(buf))
        if not chunk:
            raise EOFError
        buf += chunk
    return bytes(buf)


class OakBridge(Node):
    def __init__(self):
        super().__init__("oak")
        P = lambda name, default: self.declare_parameter(name, default).value
        self.fps = float(P("fps", 15.0))
        raw_rgb, mjpeg, lr, depth = P("raw_rgb", True), P("mjpeg", False), P("lr", True), P("depth", True)
        self.align = P("align", "rgb")
        imu_rate = int(P("imu_rate", 100))
        laser, flood = float(P("laser", 0.0)), float(P("flood", 0.0))
        py39 = P("python39", "/usr/bin/python3.9")
        dai_path = os.path.expanduser(P("dai_path", "~/kartik/tmp/dai234"))
        calib_dir = os.path.expanduser(P("calib_dir", f"~/kartik/rover/{time.strftime('%Y-%m-%d')}/meta"))

        self.pub_img = {s: self.create_publisher(Image, f"/oak/{t}/image_raw", 10)
                        for s, t in (("rgb", "rgb"), ("left", "left"), ("right", "right"), ("depth", "stereo"))}
        self.pub_info = {s: self.create_publisher(CameraInfo, f"/oak/{t}/camera_info", 10)
                         for s, t in (("rgb", "rgb"), ("left", "left"), ("right", "right"), ("depth", "stereo"))}
        self.pub_jpeg = self.create_publisher(CompressedImage, "/oak/rgb/image_raw/compressed", 10)
        self.pub_imu = self.create_publisher(Imu, "/oak/imu/data", 50)
        self.info = {}
        self.counts = {}

        cmd = [py39, os.path.join(HERE, "oak_bridge_proc.py"), "--fps", str(self.fps), "--align", self.align,
               "--imu-rate", str(imu_rate), "--laser", str(laser), "--flood", str(flood)]
        if not raw_rgb: cmd.append("--no-raw-rgb")
        if mjpeg: cmd.append("--mjpeg")
        if not lr: cmd.append("--no-lr")
        if not depth: cmd.append("--no-depth")
        if calib_dir:
            os.makedirs(calib_dir, exist_ok=True)
            cmd += ["--calib-out", os.path.join(calib_dir, f"oak_calib_{time.strftime('%Y%m%d_%H%M%S')}.json")]
        env = dict(os.environ, PYTHONPATH=dai_path)
        self.get_logger().info("starting: " + " ".join(cmd))
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, env=env, bufsize=0)   # stderr -> our terminal
        self.reader = threading.Thread(target=self.read_loop, daemon=True)
        self.reader.start()
        self.create_timer(5.0, self.report)
        self.t_last = time.time()

    # ------------------------------------------------------------------ messages
    def camera_info(self, stream, header):
        i = self.info[stream]
        m = CameraInfo()
        m.header = header
        m.width, m.height = i["width"], i["height"]
        K = i["K"]
        m.distortion_model = "rational_polynomial"
        m.d = [float(x) for x in (i["D"] + [0.0] * 8)[:8]]
        m.k = [float(x) for x in K]
        m.r = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
        m.p = [K[0], 0.0, K[2], 0.0, 0.0, K[4], K[5], 0.0, 0.0, 0.0, 1.0, 0.0]
        return m

    def on_message(self, h, payload):
        t = h["type"]
        if t == "calib":
            self.info = h["info"]
            self.get_logger().info(f"camera {h['device']} {h['mxid']} depthai {h['depthai']} baseline {h['baseline_cm']:.2f} cm, "
                                   f"depth aligned to {h['depth_frame']}")
            return
        if t == "error":
            self.get_logger().error(h["msg"])
            return
        stamp = to_time(h["stamp"])
        if t == "imu":
            m = Imu()
            m.header.stamp, m.header.frame_id = stamp, FRAMES["imu"]
            m.linear_acceleration.x, m.linear_acceleration.y, m.linear_acceleration.z = h["acc"]
            m.angular_velocity.x, m.angular_velocity.y, m.angular_velocity.z = h["gyro"]
            m.orientation_covariance[0] = -1.0          # no orientation estimate
            self.pub_imu.publish(m)
            self.counts["imu"] = self.counts.get("imu", 0) + 1
            return
        if t == "jpeg":
            m = CompressedImage()
            m.header.stamp, m.header.frame_id = stamp, FRAMES["rgb"]
            m.format = "jpeg"
            m.data = array.array("B", payload)
            self.pub_jpeg.publish(m)
            self.counts["rgb_jpeg"] = self.counts.get("rgb_jpeg", 0) + 1
            return
        s = h["stream"]
        m = Image()
        m.header.stamp = stamp
        m.header.frame_id = FRAMES["rgb"] if (s == "depth" and self.align == "rgb") else \
            FRAMES["right"] if s == "depth" else FRAMES[s]
        m.height, m.width, m.encoding, m.step = h["height"], h["width"], h["encoding"], h["step"]
        m.is_bigendian = 0
        m.data = array.array("B", payload)
        self.pub_img[s].publish(m)
        if s in self.info:
            self.pub_info[s].publish(self.camera_info(s, m.header))
        self.counts[s] = self.counts.get(s, 0) + 1

    def read_loop(self):
        f = self.proc.stdout
        try:
            while rclpy.ok():
                hl, pl = struct.unpack("<II", read_exact(f, 8))
                header = json.loads(read_exact(f, hl))
                payload = read_exact(f, pl) if pl else b""
                self.on_message(header, payload)
        except EOFError:
            self.get_logger().error(f"camera process ended (exit code {self.proc.poll()})")
        except Exception as e:
            self.get_logger().error(f"bridge error: {e!r}")

    def report(self):
        dt = time.time() - self.t_last
        self.t_last = time.time()
        rates = ", ".join(f"{k} {v / dt:.1f}" for k, v in sorted(self.counts.items()))
        self.get_logger().info(f"published Hz: {rates or 'nothing yet'}")
        self.counts = {}

    def shutdown(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def main():
    rclpy.init(args=sys.argv)
    node = OakBridge()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.shutdown()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
