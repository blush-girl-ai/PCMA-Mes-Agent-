# 控制层专用 Java 基础镜像
#
# 为什么需要它：
#   仓库 6 个 Java 服务的 Dockerfile 都基于 openjdk:17-jdk-slim，
#   并在构建期执行 apt-get install curl（给 HEALTHCHECK 用）。
#   该镜像当前解析到 Debian bullseye，而 bullseye 的 security 仓库
#   （security.debian.org 与各国内镜像同步源）均已归档：
#     apt-get update 能拿到索引，但 pool 里的 .deb 全部 404
#     → 构建报 exit code 100（Failed to fetch .../curl_7.74.0-1.3+deb11u16_amd64.deb）
#
#   这里的做法：在基础镜像里先把 security 源摘掉（curl 从 bullseye 主仓安装即可），
#   装好 curl 后再打回 openjdk:17-jdk-slim 这个标准标签。
#   仓库 Dockerfile 的 sed 变成空操作、apt 也不再需要下载任何包（curl 已装好），
#   因此**仓库内的 6 个 Dockerfile 无需任何改动**即可正常构建。
#
# 构建：
#   docker build -t openjdk:17-jdk-slim -f deploy/docker/java-base.Dockerfile deploy/docker
FROM openjdk:17-jdk-slim

# bullseye-security 已归档，包池 404，直接摘掉安全源；curl 从主仓装
RUN sed -i -e 's|deb.debian.org|mirrors.aliyun.com|g' -e '/security.debian.org/d' /etc/apt/sources.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*
