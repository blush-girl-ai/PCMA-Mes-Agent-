#!/bin/sh
# Kafka 3.9 KRaft 单节点启动脚本
#
# 职责：
#   1. 按环境变量生成 server.properties（官方 tar 包不像 Confluent 镜像那样自动映射 KAFKA_* 变量）
#   2. 首次启动生成 cluster.id 并格式化 KRaft 存储目录，重启沿用同一 cluster.id
#   3. 前台启动 broker（exec 让 java 成为 PID 1 的直接子进程，配合 compose 的 init: true）
#
# 监听器设计（解决"容器内走服务名、宿主机走 localhost"的冲突）：
#   PLAINTEXT  0.0.0.0:9092  advertised kafka:9092     → 容器内客户端（看板用）
#   EXTERNAL   0.0.0.0:9094  advertised localhost:9092 → 宿主机客户端
#   INTERNAL   0.0.0.0:19092 advertised kafka:19092    → broker 间通信
#   CONTROLLER 0.0.0.0:9093                            → 控制器（仅集群内）
#   compose 里用 ports: "9092:9094" 把宿主机 9092 转到容器 9094，
#   这样宿主机和容器都能用各自该用的地址连同一个 broker。
set -e

KAFKA_HOME=${KAFKA_HOME:-/opt/kafka}
DATA_DIR=${KAFKA_DATA_DIR:-/var/lib/kafka/data}
CONF_DIR=${KAFKA_CONF_DIR:-/etc/kafka}
CONF_FILE="$CONF_DIR/server.properties"

mkdir -p "$DATA_DIR" "$CONF_DIR"

NODE_ID=${KAFKA_NODE_ID:-1}
QUORUM_VOTERS=${KAFKA_CONTROLLER_QUORUM_VOTERS:-1@kafka:9093}
LISTENERS=${KAFKA_LISTENERS:-PLAINTEXT://0.0.0.0:9092,EXTERNAL://0.0.0.0:9094,CONTROLLER://0.0.0.0:9093,INTERNAL://0.0.0.0:19092}
# 注意 advertised.listeners 必须显式写出 CONTROLLER：
#   KafkaConfig.validateValues() 会校验 effectiveAdvertisedControllerListeners 不含 0.0.0.0，
#   而当 advertised.listeners 里没有 CONTROLLER 时，Kafka 会回退取 listeners 里的
#   CONTROLLER://0.0.0.0:9093 → 直接抛
#   "advertised.listeners cannot use the nonroutable meta-address 0.0.0.0" 启动失败。
ADVERTISED=${KAFKA_ADVERTISED_LISTENERS:-PLAINTEXT://kafka:9092,EXTERNAL://localhost:9094,INTERNAL://kafka:19092,CONTROLLER://kafka:9093}
PROTO_MAP=${KAFKA_LISTENER_SECURITY_PROTOCOL_MAP:-PLAINTEXT:PLAINTEXT,EXTERNAL:PLAINTEXT,CONTROLLER:PLAINTEXT,INTERNAL:PLAINTEXT}
INTER_BROKER=${KAFKA_INTER_BROKER_LISTENER_NAME:-INTERNAL}
CONTROLLER_NAMES=${KAFKA_CONTROLLER_LISTENER_NAMES:-CONTROLLER}

cat > "$CONF_FILE" <<EOF
process.roles=broker,controller
node.id=$NODE_ID
controller.quorum.voters=$QUORUM_VOTERS
listeners=$LISTENERS
advertised.listeners=$ADVERTISED
listener.security.protocol.map=$PROTO_MAP
inter.broker.listener.name=$INTER_BROKER
controller.listener.names=$CONTROLLER_NAMES
log.dirs=$DATA_DIR
num.partitions=${KAFKA_NUM_PARTITIONS:-3}
default.replication.factor=1
offsets.topic.replication.factor=${KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR:-1}
transaction.state.log.replication.factor=${KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR:-1}
transaction.state.log.min.isr=${KAFKA_TRANSACTION_STATE_LOG_MIN_ISR:-1}
group.initial.rebalance.delay.ms=${KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS:-0}
auto.create.topics.enable=${KAFKA_AUTO_CREATE_TOPICS_ENABLE:-true}
num.network.threads=3
num.io.threads=8
socket.send.buffer.bytes=102400
socket.receive.buffer.bytes=102400
socket.request.max.bytes=104857600
log.retention.hours=${KAFKA_LOG_RETENTION_HOURS:-168}
log.segment.bytes=1073741824
log.retention.check.interval.ms=300000
EOF

# cluster.id 落盘复用，避免重启后 broker 认不出自己的元数据。
# 若存储目录已经格式化过（存在 meta.properties），以 meta.properties 里的 cluster.id 为准；
# 否则用 cluster.id 文件里的值；都没有才随机生成一个。
CID_FILE="$DATA_DIR/cluster.id"
if [ -f "$DATA_DIR/meta.properties" ]; then
    CLUSTER_ID=$(sed -n 's/^cluster.id=//p' "$DATA_DIR/meta.properties" | head -1)
    [ -n "$CLUSTER_ID" ] && echo "$CLUSTER_ID" > "$CID_FILE"
elif [ -s "$CID_FILE" ]; then
    CLUSTER_ID=$(cat "$CID_FILE")
else
    CLUSTER_ID=$("$KAFKA_HOME/bin/kafka-storage.sh" random-uuid)
    echo "$CLUSTER_ID" > "$CID_FILE"
fi

if [ ! -f "$DATA_DIR/meta.properties" ]; then
    echo "[entrypoint] 格式化 KRaft 存储目录: cluster.id=$CLUSTER_ID"
    "$KAFKA_HOME/bin/kafka-storage.sh" format -t "$CLUSTER_ID" -c "$CONF_FILE" --ignore-formatted \
        || "$KAFKA_HOME/bin/kafka-storage.sh" format -t "$CLUSTER_ID" -c "$CONF_FILE" --ignore-formatted --standalone
fi

echo "[entrypoint] 启动 Kafka $KAFKA_VERSION (cluster.id=$CLUSTER_ID)"
exec "$KAFKA_HOME/bin/kafka-server-start.sh" "$CONF_FILE"
