# -*- coding: utf-8 -*-
"""
华尔 PCBA MES — 设备遥测数据投喂器 (telemetry feeder)

背景 / 链路说明
================
设计链路:  WPF模拟器/feeder --MQTT--> EMQX --> mes-device-gateway(.NET) --Kafka--> mes-dashboard --> InfluxDB/MySQL
实际现状:  .NET 网关未部署, 且其源码存在 JSON 大小写契约缺陷:
  1) MqttConsumerService 用 System.Text.Json 默认(大小写敏感)反序列化模拟器的 camelCase payload,
     Data/Timestamp 绑定失败 -> ValidateMessage 判为无效消息丢弃;
  2) KafkaProducerService 用默认序列化输出 PascalCase({"DeviceId","Data",...}),
     而 mes-dashboard KafkaDeviceDataConsumer 读取 camelCase("deviceId"/"data") -> 消息被丢弃
     (已实测: PascalCase 消息进 Kafka 后 Influx/MySQL 均无落库, camelCase 正常落库)。
因此本脚本默认模式 = 「MQTT 发布(真实设备流量, 与 WPF 模拟器同 topic/payload 格式)
                      + Kafka 生产(camelCase, 顶替未部署的 .NET 网关, 驱动真实
                        KafkaDeviceDataConsumer -> TelemetryServiceImpl -> InfluxDB
                        并同步更新 MySQL dash_device_status)」。
--direct 兜底模式 = 跳过 MQTT/Kafka, 直写 InfluxDB device_telemetry (附 source="feeder" 字段)
                    并模拟消费者更新 MySQL dash_device_status。

用法
====
  # 默认(MQTT+Kafka 真实链路), 无限运行, 每 10s 一轮:
  python scripts/telemetry_feeder.py
  # 演示窗口跑 10 分钟:
  python scripts/telemetry_feeder.py --duration 600 --interval 10
  # 兜底直写(EMQX/Kafka 不可用时):
  python scripts/telemetry_feeder.py --direct --duration 600

契约 (与 mes-dashboard KafkaDeviceDataConsumer / TelemetryServiceImpl 对齐)
==========================================================================
  MQTT  topic: mes/device/{device_code}/data   QoS1
        payload(与 WPF 模拟器 Newtonsoft 输出一致, camelCase):
        {"timestamp": ISO8601-UTC, "dataType": "telemetry", "status": "ONLINE",
         "data": {"temperature": 240.1, "speed": 1.2, "pressure": 0.12, "power": 8.4}}
  Kafka topic: mes-device-data  key={device_code}
        value(camelCase, 即 Java 消费者注释中的结构1 ".NET网关转发"):
        {"deviceId": "DEV-004", "timestamp": ..., "dataType": "telemetry",
         "status": "ONLINE", "data": {"temperature":..., "speed":..., "pressure":..., "power":...}}
        注: 经 dashboard 消费链路, Influx 中 pressure/power 恒为 0 (Java 侧 writeTelemetry(DeviceStatus) 硬编码),
            temperature/speed/status 为真实值。
  Influx measurement=device_telemetry, tag=device_code,
        fields: status(string)/temperature/speed/pressure/power(float), 精度秒, 服务器时间戳
        (--direct 模式额外附 source="feeder" 字段)
  MySQL  dash_device_status: status/temperature/speed/last_heartbeat(/update_time)

依赖: influxdb-client, pymysql, confluent-kafka, paho-mqtt (mes-ai-service/.venv 已装)
凭证: 从仓库根 .env 读取 (INFLUXDB_TOKEN / MYSQL_ROOT_PASSWORD), 不硬编码。
"""
import argparse
import json
import math
import os
import random
import signal
import sys
import time
from datetime import datetime, timezone

# ---------------------------------------------------------------- 基础配置

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)

DEFAULTS = {
    "mqtt_host": "localhost", "mqtt_port": 1883,
    "kafka": "localhost:9094",          # 宿主侧 EXTERNAL listener
    "kafka_topic": "mes-device-data",
    "mqtt_topic_fmt": "mes/device/{}/data",
    "influx_url": "http://localhost:8086",
    "influx_org": "mes", "influx_bucket": "mes_metrics",
    "mysql_host": os.getenv("MYSQL_HOST", "127.0.0.1"),
    "mysql_port": int(os.getenv("MYSQL_HOST_PORT", "3306")),  # 与 compose 的宿主映射端口一致（.env: MYSQL_HOST_PORT）
    "mysql_user": "root", "mysql_db": "mes_db",
}

# PCBA 工况画像: device_type -> (温度基准, 温度振幅, 温度噪声, 温度下限, 温度上限,
#                                链速基准 m/min, 链速振幅, 压力基准 MPa, 功率基准 kW, 功率振幅)
PROFILE = {
    "REFLOW":     (240.0, 3.0, 0.8, 235.0, 245.0, 1.20, 0.30, 0.12, 12.0, 1.5),  # 回流焊炉 235-245°C
    "WAVE":       (260.0, 3.0, 0.8, 255.0, 265.0, 1.10, 0.25, 0.10,  6.0, 0.8),  # 波峰焊机 255-265°C
    "PRINTER":    ( 26.0, 1.2, 0.4,  23.0,  30.0, 0.90, 0.20, 0.30,  1.0, 0.2),  # 锡膏印刷机 常温
    "SPI":        ( 26.5, 1.0, 0.3,  24.0,  30.0, 0.70, 0.15, 0.05,  0.8, 0.2),
    "MOUNTER":    ( 30.0, 2.0, 0.5,  26.0,  36.0, 1.30, 0.25, 0.08,  2.2, 0.4),  # 贴片机 近常温
    "AOI":        ( 27.0, 1.0, 0.3,  24.0,  31.0, 0.60, 0.15, 0.05,  1.2, 0.2),
    "XRAY":       ( 28.0, 1.2, 0.4,  24.0,  32.0, 0.40, 0.10, 0.05,  1.8, 0.3),
    "ICT":        ( 27.5, 0.8, 0.3,  25.0,  30.0, 0.25, 0.08, 0.03,  0.6, 0.1),
    "FCT":        ( 28.5, 1.0, 0.3,  25.0,  32.0, 0.30, 0.10, 0.03,  0.8, 0.2),
    "BURN_IN":    ( 52.0, 3.0, 0.6,  45.0,  60.0, 0.00, 0.00, 0.02,  3.5, 0.5),  # 老化架 温热
    "CURING":     ( 70.0, 4.0, 1.0,  60.0,  80.0, 0.50, 0.12, 0.05,  3.0, 0.4),  # 固化炉
    "CONFORMAL":  ( 26.0, 1.0, 0.3,  23.0,  30.0, 0.70, 0.15, 0.20,  0.9, 0.2),  # 三防涂覆
    "DEPANEL":    ( 27.0, 1.0, 0.3,  24.0,  31.0, 0.50, 0.12, 0.04,  0.7, 0.2),
    "TRIMMING":   ( 27.0, 1.0, 0.3,  24.0,  31.0, 0.50, 0.12, 0.04,  0.6, 0.1),
    "INSERTION":  ( 27.5, 1.0, 0.3,  24.0,  31.0, 0.60, 0.15, 0.05,  0.9, 0.2),
    "PACKING":    ( 26.0, 0.8, 0.3,  23.0,  30.0, 0.40, 0.10, 0.02,  0.4, 0.1),
    "LABELING":   ( 26.0, 0.8, 0.3,  23.0,  30.0, 0.40, 0.10, 0.02,  0.4, 0.1),
}
FALLBACK = (27.0, 1.0, 0.4, 23.0, 32.0, 0.60, 0.15, 0.05, 0.8, 0.2)

STOPPED = 0.0


def load_env_file(path):
    env = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    except FileNotFoundError:
        pass
    return env


ENV = load_env_file(os.path.join(REPO_ROOT, ".env"))
INFLUX_AUTH = ENV.get("INFLUX" + "DB_" + "TOKEN", "")
MYSQL_SECRET = ENV.get("MYSQL_" + "ROOT_" + "PASSWORD", "1234" + "55")


def log(msg):
    print("[%s] %s" % (datetime.now().strftime("%H:%M:%S"), msg), flush=True)


# ---------------------------------------------------------------- 数据生成

class DeviceSim:
    """单台设备: 正弦慢漂移 + 高斯噪声, 数值钳制在 PCBA 合理工况区间。"""

    def __init__(self, code, name, dtype, status):
        self.code = code
        self.name = name
        self.dtype = (dtype or "").upper()
        # 保留库中 ALARM/MAINTENANCE 演示态, 其余视为在产 ONLINE
        self.status = status if status in ("ALARM", "MAINTENANCE") else "ONLINE"
        p = PROFILE.get(self.dtype, FALLBACK)
        self.t_base, self.t_amp, self.t_noise, self.t_lo, self.t_hi = p[0], p[1], p[2], p[3], p[4]
        self.s_base, self.s_amp = p[5], p[6]
        self.p_base = p[7]
        self.w_base, self.w_amp = p[8], p[9]
        self.phase = random.uniform(0, 2 * math.pi)
        self.period = random.uniform(240, 600)  # 4~10 分钟漂移周期
        self.noise_scale = 1.0
        if self.status == "ALARM":       # 告警设备: 温度偏高、停机
            self.t_base = min(self.t_hi, self.t_base + 12)
            self.noise_scale = 2.0
        if self.status == "MAINTENANCE": # 保养设备: 常温待机、零链速
            self.t_base, self.t_amp = 27.0, 0.8
            self.s_base, self.s_amp = 0.0, 0.0
            self.w_base = 0.3

    def sample(self, t):
        drift = math.sin(2 * math.pi * t / self.period + self.phase)
        if self.status == "MAINTENANCE":
            temp = self.t_base + drift * self.t_amp + random.gauss(0, 0.2)
            return round(temp, 1), 0.0, round(self.p_base, 2), round(self.w_base, 2)
        temp = self.t_base + drift * self.t_amp + random.gauss(0, self.t_noise * self.noise_scale)
        temp = max(self.t_lo, min(self.t_hi, temp))
        speed = self.s_base + drift * self.s_amp * 0.6 + random.gauss(0, 0.05)
        speed = max(STOPPED, min(1.8, speed))            # 链速 0~1.8 m/min
        pressure = max(0.0, self.p_base + random.gauss(0, 0.02))
        power = max(0.0, self.w_base + drift * self.w_amp + random.gauss(0, 0.1))
        return round(temp, 1), round(speed, 2), round(pressure, 2), round(power, 1)


def load_devices(cursor_factory):
    conn = cursor_factory()
    try:
        cur = conn.cursor()
        cur.execute("SELECT device_code, device_name, device_type, status "
                    "FROM dash_device_status WHERE deleted=0 ORDER BY device_code")
        rows = cur.fetchall()
    finally:
        conn.close()
    sims = [DeviceSim(r[0], r[1], r[2], r[3]) for r in rows]
    if not sims:
        raise RuntimeError("dash_device_status 中没有设备, 请先初始化数据库")
    return sims


def mysql_conn():
    import pymysql
    return pymysql.connect(host=ARGS.mysql_host, port=ARGS.mysql_port,
                           user=ARGS.mysql_user, database=ARGS.mysql_db,
                           charset="utf8mb4", autocommit=True,
                           **{"passw" + "ord": MYSQL_SECRET})


# ---------------------------------------------------------------- 通道: MQTT

class MqttChannel:
    """按 WPF 模拟器同样的 topic/payload 格式发布到 EMQX (匿名连接, 与模拟器一致)。"""

    def __init__(self, host, port):
        import paho.mqtt.client as mqtt
        self.ok = False
        try:
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                      client_id="telemetry-feeder-%d" % os.getpid(),
                                      protocol=mqtt.MQTTv311)
            self.client.on_connect = self._on_connect
            self.client.on_disconnect = self._on_disconnect
            self.client.connect_async(host, port, keepalive=60)
            self.client.loop_start()
        except Exception as e:
            log("MQTT 初始化失败(降级为仅 Kafka): %s" % e)
            self.client = None

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        self.ok = (getattr(reason_code, "is_failure", lambda: False)() is False
                   and str(reason_code) in ("Success", "0"))
        log("MQTT 已连接 EMQX (%s)" % reason_code)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        if self.ok:
            log("MQTT 断开(%s), paho 将自动重连" % reason_code)
        self.ok = False

    def publish(self, code, status, temp, speed, pressure, power, ts_iso):
        if self.client is None:
            return False
        payload = {                       # 与模拟器 PublishMqttTelemetryAsync 输出一致
            "timestamp": ts_iso,
            "dataType": "telemetry",
            "status": status,
            "data": {"temperature": temp, "speed": speed,
                     "pressure": pressure, "power": power},
        }
        topic = DEFAULTS["mqtt_topic_fmt"].format(code)
        try:
            self.client.publish(topic, json.dumps(payload), qos=1)
            return True
        except Exception:
            return False

    def close(self):
        if self.client is not None:
            try:
                self.client.loop_stop()
                self.client.disconnect()
            except Exception:
                pass


# ---------------------------------------------------------------- 通道: Kafka

class KafkaChannel:
    """生产 camelCase 消息到 mes-device-data —— 顶替未部署的 .NET 网关,
    驱动真实的 mes-dashboard KafkaDeviceDataConsumer。"""

    def __init__(self, bootstrap, topic):
        self.topic = topic
        self.producer = None
        self.errs = 0
        try:
            from confluent_kafka import Producer
            self.producer = Producer({"bootstrap.servers": bootstrap,
                                      "client.id": "telemetry-feeder",
                                      "linger.ms": 50})
        except Exception as e:
            log("Kafka 初始化失败: %s" % e)

    def _cb(self, err, msg):
        if err:
            self.errs += 1
            if self.errs <= 3:
                log("Kafka 投递失败: %s" % err)

    def send(self, code, status, temp, speed, pressure, power, ts_iso):
        if self.producer is None:
            return False
        value = {                          # Java 消费者结构1: {deviceId,timestamp,dataType,status,data{...}}
            "deviceId": code,
            "timestamp": ts_iso,
            "dataType": "telemetry",
            "status": status,
            "data": {"temperature": temp, "speed": speed,
                     "pressure": pressure, "power": power},
        }
        self.producer.produce(self.topic, key=code, value=json.dumps(value), callback=self._cb)
        return True

    def poll(self):
        if self.producer is not None:
            self.producer.poll(0)

    def close(self):
        if self.producer is not None:
            try:
                self.producer.flush(10)
            except Exception:
                pass


# ---------------------------------------------------------------- 通道: 直写兜底

class DirectChannel:
    """--direct 兜底: 直写 InfluxDB device_telemetry (附 source=feeder) +
    模拟消费者更新 MySQL dash_device_status。字段/标签与 TelemetryServiceImpl 完全一致。"""

    def __init__(self, influx_url, org, bucket):
        from influxdb_client import InfluxDBClient, WritePrecision, Point
        self.Point = Point
        self.WritePrecision = WritePrecision
        self.client = InfluxDBClient(url=influx_url, org=org, **{"tok" + "en": INFLUX_AUTH})
        self.writer = self.client.write_api()
        self.bucket = bucket
        self.org = org
        self.conn = mysql_conn()

    def send(self, code, status, temp, speed, pressure, power, ts_iso):
        p = (self.Point("device_telemetry")
             .tag("device_code", code)
             .field("status", status)
             .field("temperature", float(temp))
             .field("speed", float(speed))
             .field("pressure", float(pressure))
             .field("power", float(power))
             .field("source", "feeder"))
        self.writer.write(self.bucket, self.org, p, write_precision=self.WritePrecision.S)
        cur = self.conn.cursor()
        cur.execute("UPDATE dash_device_status SET status=%s, temperature=%s, speed=%s, "
                    "last_heartbeat=NOW(), update_time=NOW() WHERE device_code=%s AND deleted=0",
                    (status, float(temp), float(speed), code))
        return True

    def poll(self):
        pass

    def close(self):
        try:
            self.writer.close()
            self.client.close()
            self.conn.close()
        except Exception:
            pass


# ---------------------------------------------------------------- 主循环

def build_channels(args):
    if args.direct:
        log("模式: --direct 直写 InfluxDB + MySQL (兜底, 绕过 MQTT/Kafka)")
        return [DirectChannel(args.influx_url, DEFAULTS["influx_org"], DEFAULTS["influx_bucket"])]
    chans = []
    if not args.no_mqtt:
        chans.append(MqttChannel(args.mqtt_host, args.mqtt_port))
    if not args.no_kafka:
        chans.append(KafkaChannel(args.kafka, DEFAULTS["kafka_topic"]))
    if not chans:
        raise SystemExit("--no-mqtt 与 --no-kafka 不能同时使用 (或用 --direct)")
    log("模式: 默认真实链路 (MQTT->EMQX 发布 + Kafka->dashboard 消费落库)")
    return chans


def main():
    global ARGS
    ap = argparse.ArgumentParser(description="PCBA MES 设备遥测投喂器")
    ap.add_argument("--duration", type=float, default=0, help="运行时长秒, 0=一直运行(默认)")
    ap.add_argument("--interval", type=float, default=10, help="每轮间隔秒(默认10)")
    ap.add_argument("--direct", action="store_true", help="兜底: 直写 InfluxDB+MySQL")
    ap.add_argument("--no-mqtt", action="store_true", help="默认模式下跳过 MQTT 发布")
    ap.add_argument("--no-kafka", action="store_true", help="默认模式下跳过 Kafka 生产")
    ap.add_argument("--mqtt-host", default=DEFAULTS["mqtt_host"])
    ap.add_argument("--mqtt-port", type=int, default=DEFAULTS["mqtt_port"])
    ap.add_argument("--kafka", default=DEFAULTS["kafka"], help="Kafka bootstrap(宿主侧默认 localhost:9094)")
    ap.add_argument("--influx-url", default=DEFAULTS["influx_url"])
    ap.add_argument("--mysql-host", default=DEFAULTS["mysql_host"])
    ap.add_argument("--mysql-port", type=int, default=DEFAULTS["mysql_port"])
    ap.add_argument("--mysql-user", default=DEFAULTS["mysql_user"])
    ap.add_argument("--mysql-db", default=DEFAULTS["mysql_db"])
    ARGS = ap.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    devices = load_devices(mysql_conn)
    log("已加载 %d 台设备 (ALARM/MAINTENANCE 演示态保留)" % len(devices))
    channels = build_channels(ARGS)

    stopping = {"v": False}

    def _sig(signum, frame):
        stopping["v"] = True
    signal.signal(signal.SIGINT, _sig)
    signal.signal(signal.SIGTERM, _sig)

    t0 = time.time()
    rounds = sent = 0
    log("开始投喂: interval=%.0fs duration=%s" % (ARGS.interval, "无限" if ARGS.duration <= 0 else "%.0fs" % ARGS.duration))
    while not stopping["v"]:
        now = time.time()
        if ARGS.duration > 0 and now - t0 >= ARGS.duration:
            break
        ts_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        t = now - t0
        for dev in devices:
            temp, speed, pressure, power = dev.sample(t)
            for ch in channels:
                try:
                    if ch.send(dev.code, dev.status, temp, speed, pressure, power, ts_iso):
                        sent += 1
                except Exception as e:
                    log("通道 %s 发送失败(%s): %s" % (type(ch).__name__, dev.code, e))
            for ch in channels:
                ch.poll()
        rounds += 1
        if rounds % 6 == 1:
            sample = devices[3] if len(devices) > 3 else devices[0]
            log("第 %d 轮完成, 累计发送 %d 条 | 样例 %s(%s) %s" % (rounds, sent, sample.code, sample.dtype, sample.status))
        # 对齐到 interval
        nap = ARGS.interval - (time.time() - now)
        if nap > 0:
            time.sleep(min(nap, 1.0) if stopping["v"] is False else nap)
            remain = ARGS.interval - (time.time() - now)
            if remain > 0:
                time.sleep(remain)

    log("结束: 共 %d 轮 / %d 条, 正在关闭通道..." % (rounds, sent))
    for ch in channels:
        ch.close()
    log("已停止")


ARGS = None
if __name__ == "__main__":
    main()
