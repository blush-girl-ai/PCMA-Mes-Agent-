# 控制层专用 Kafka 镜像（本地自建，KRaft 单节点，不依赖任何镜像站）
#
# 为什么需要它：
#   confluentinc/cp-kafka、cp-zookeeper、apache/kafka 三个官方镜像在本机所有可用镜像站
#   （docker.m.daocloud.io 403/401、docker.1panel.live 超时、hub.rat.dev 超时）
#   全部拉不动，大镜像层下载会停滞 15~25 分钟。
#
#   替代方案：Apache 官方二进制包可以从华为云镜像高速下载（实测 1.8 MB/s），
#   用本机已有的 openjdk:17-jdk-slim 打底 + 官方 tgz 自建镜像。
#   Kafka 3.9 已内置 KRaft 控制器，不再需要 ZooKeeper。
#
#   下载（已校验 SHA512，与 Apache 官方 .sha512 一致）：
#     https://mirrors.huaweicloud.com/apache/kafka/3.9.0/kafka_2.13-3.9.0.tgz
#     备选：https://archive.apache.org/dist/kafka/3.9.0/kafka_2.13-3.9.0.tgz（很慢）
#
# 构建：
#   docker build -t virtual-path-mes/kafka:3.9.0 -f deploy/docker/kafka/Dockerfile deploy/docker/kafka
FROM openjdk:17-jdk-slim

ARG KAFKA_VERSION=3.9.0
ARG KAFKA_SCALA_VERSION=2.13

ENV KAFKA_HOME=/opt/kafka \
    KAFKA_DATA_DIR=/var/lib/kafka/data \
    KAFKA_CONF_DIR=/etc/kafka \
    PATH=/opt/kafka/bin:$PATH \
    LANG=C.UTF-8

COPY kafka_2.13-3.9.0.tgz /tmp/kafka.tgz

RUN set -eux; \
    tar -xzf /tmp/kafka.tgz -C /opt; \
    mv "/opt/kafka_${KAFKA_SCALA_VERSION}-${KAFKA_VERSION}" /opt/kafka; \
    rm -f /tmp/kafka.tgz; \
    mkdir -p /var/lib/kafka/data /etc/kafka; \
    rm -rf /opt/kafka/site-docs /opt/kafka/docs

COPY entrypoint.sh /usr/local/bin/kafka-entrypoint.sh
RUN chmod +x /usr/local/bin/kafka-entrypoint.sh

EXPOSE 9092 9093 9094 19092

ENTRYPOINT ["/usr/local/bin/kafka-entrypoint.sh"]
