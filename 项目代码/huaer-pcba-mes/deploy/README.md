# 控制层（Control Layer）

面向 **Docker Desktop / Windows** 的单一编排入口，把仓库里分散的三段 compose
（`docker-compose.yml` + `docker-compose.dev.yml` + `docker-compose.prod.yml`）和
`Makefile`（GNU Make 语法，`rm -rf`、`&` 后台、`make backend` 在 Windows 上不可用）
收敛成一套可直接执行的控制脚本。

原有 compose 文件与 Makefile **保持原样未改动**，两套并存，随时可切回。

---

## 一、快速开始

```powershell
# 1. 生成 .env（JWT_SECRET 随机生成）
.\deploy\control.ps1 init-env

# 2. 拉取基础镜像（固定镜像源 + 打回标准标签 + 修好的 Java 基础镜像）
powershell -File .\deploy\pull-images.ps1

# 3. 一键启动全栈
.\deploy\control.ps1 up
```

启动按 **基础镜像 → 应用镜像 → 基础设施 → 向量库 → Java 应用 → 网关/AI/前端**
分阶段推进，每阶段等待容器 healthy 再进入下一阶段，失败只告警不中断。

---

## 二、命令清单

| 命令 | 说明 |
|---|---|
| `.\deploy\control.ps1 up` | 启动全栈（按健康检查分阶段等待） |
| `.\deploy\control.ps1 up -Telemetry` | 额外启动设备遥测链路（MQTT + InfluxDB；Kafka 已属核心栈常驻） |
| `.\deploy\control.ps1 up -Vision` | 额外启动视觉质检服务（首次构建约 3~4GB） |
| `.\deploy\control.ps1 down` | 停止全栈，**保留数据卷** |
| `.\deploy\control.ps1 down -Confirm` | 停止并删除数据卷（数据不可恢复） |
| `.\deploy\control.ps1 restart` | 重启全部 |
| `.\deploy\control.ps1 restart -Service mes-auth` | 重启指定服务 |
| `.\deploy\control.ps1 status` | 容器状态 + 对外端口一览 |
| `.\deploy\control.ps1 health` | 逐个探活各对外端口 |
| `.\deploy\control.ps1 test` | 业务接口冒烟测试（22 项，走网关鉴权） |
| `.\deploy\control.ps1 logs -Follow -Service mes-dashboard` | 查看/跟随日志 |
| `.\deploy\control.ps1 build` | 构建镜像（`-NoCache` 不用缓存） |
| `.\deploy\control.ps1 init-env` | 生成 / 补全 `.env` |
| `.\deploy\control.ps1 db-init` | 重建数据库（init.sql + V2→V23） |
| `.\deploy\control.ps1 db-migrate` | 只补跑增量迁移 V2→V23 |
| `.\deploy\control.ps1 doctor` | 环境体检（Docker/JDK/Maven/端口/.env） |
| `.\deploy\control.ps1 reset -Confirm` | 清空数据卷重建（破坏性） |

---

## 三、访问地址

| 服务 | 地址 | 账号 |
|---|---|---|
| 前端 | http://localhost:3000 | `admin` / `admin123` |
| API 网关 | http://localhost:9090 | — |
| Knife4j 接口文档 | http://localhost:8081~8085/doc.html | — |
| AI 服务 Swagger | http://localhost:8087/docs | — |
| Milvus | http://localhost:9091 | — |
| EMQX 控制台 | http://localhost:18083 | `admin` / 见 .env 的 `EMQX_DEFAULT_PASSWORD` |
| InfluxDB | http://localhost:8086 | `admin` / 见 .env 的 INFLUXDB_ADMIN_PASSWORD |
| Kafka（宿主机） | `localhost:9094` | PLAINTEXT，无认证 |
| Kafka（容器内） | `kafka:9092` | PLAINTEXT，无认证 |

---

## 四、目录与文件

```
deploy/
├── docker-compose.control.yml   控制层编排（单一入口，17 个服务 + 2 个 profile）
├── control.ps1                   控制脚本（启停/状态/探活/日志/建库/体检/冒烟）
├── pull-images.ps1               镜像拉取器（固定镜像源 + 打回标准标签 + Java 基础镜像修复）
├── run-migrations.ps1            数据库迁移执行器（V2→V23，数值版本排序，跳过 V3）
├── smoke-test.ps1                业务接口冒烟测试
├── maven-settings.xml            Maven 镜像配置（central → 阿里云，不动全局 settings.xml）
├── docker/
│   ├── java-base.Dockerfile      修复版 openjdk:17-jdk-slim（预装 curl）
│   ├── ai.Dockerfile             AI 服务镜像（追加 libgomp1）
│   └── kafka/
│       ├── Dockerfile             自建 Kafka 3.9 镜像（KRaft，免 ZooKeeper）
│       ├── entrypoint.sh          启动脚本（按环境变量生成 server.properties + 格式化存储）
│       └── kafka_2.13-3.9.0.tgz   Apache 官方二进制包（SHA512 已校验）
├── backup-mes_db-*.sql           旧库备份
└── README.md                     本文件
```

`.env` 位于项目根目录，已被 `.gitignore` 忽略。

---

## 五、关键实现说明

### 1. 镜像源固定（本机最大的坑）

本机 Docker Desktop 的 `registry-mirrors` 顺序是
`docker.m.daocloud.io → docker.1panel.live → hub.rat.dev`：

- daocloud 对 `openjdk` 返回 **403**、对 `tags/list` 返回 **401**
- 守护进程回退时在坏源上长时间重试，`openjdk` / `cp-kafka` / `milvus`
  这类大镜像会**停滞 10 分钟以上**不返回

`pull-images.ps1` 因此显式走 `docker.1panel.live` 拉取，再 `docker tag` 回标准名，
**Dockerfile 与 compose 中的镜像名无需改动**。实测 openjdk 58 秒拉完。

> 想让所有项目的拉取都变快：把 Docker Desktop 设置里的镜像站顺序调整为
> `docker.1panel.live` 优先（需重启 Docker Desktop）。
> 仓库根目录 `docker-daemon.json` 同样是给服务器用的配置。

### 2. 镜像版本选择

优先使用 Docker Desktop 中**已存在**的本地镜像，减少下载量：

| 镜像 | 控制层使用 | 说明 |
|---|---|---|
| mysql | `8.0.39` | 本地已有；仓库原为 8.0.33，同属 8.0 LTS |
| redis | `7-alpine` | 本地已有 |
| milvus | `v2.4.4` | 本地已有；pymilvus 2.5.4 客户端向下兼容 2.4 服务端 |
| etcd | `v3.5.5` | 本地已有 |
| minio | `RELEASE.2025-06-13` | 本地已有 |
| python | `3.12-slim` | 本地已有 |

> 注意：MySQL 8.0.39 已移除 `--default-auth-plugin` 参数（会报
> `unknown variable` 并导致容器反复重启），控制层不再下发该参数。
> 8.0.x 的默认认证插件本就是 `mysql_native_password`。

### 3. openjdk:17-jdk-slim 的 apt 失效（已绕开）

该镜像当前解析到 **Debian bullseye**，而 bullseye 的 security 仓库已归档：
`apt-get update` 能拿到索引，但 pool 里的 `.deb` 全部 404
（`Failed to fetch .../curl_7.74.0-1.3+deb11u16_amd64.deb`），
仓库 Dockerfile 的构建期 `apt-get install curl` 因此报 **exit code 100**。

控制层做法：`deploy/docker/java-base.Dockerfile` 基于同一镜像先摘掉失效安全源、
预装 curl，再打回 `openjdk:17-jdk-slim` 标准标签。仓库 Dockerfile 的 sed 变成空操作、
apt 无需下载任何包，**6 个 Dockerfile 无需改动**即可构建。

### 4. AI 服务需要 OpenMP 运行时

`requirements.txt` 里的 scikit-learn / lightgbm / xgboost 依赖 OpenMP，
而 `python:3.12-slim` 不含 `libgomp.so.1`，直接跑会抛
`OSError: libgomp.so.1: cannot open shared object file` 并起不来。

控制层做法：`deploy/docker/ai.Dockerfile` 在仓库版基础上末尾追加
`apt-get install libgomp1`（Python 3.12 slim 是 Debian trixie，
deb822 源格式，换阿里云后正常）。apt 步骤放在最后，前 5 层与仓库版完全一致，
**构建缓存直接命中**，不必重下 1.5GB 的 pip 依赖。

### 5. 前端 Node 版本

仓库 `mes-frontend/Dockerfile` 固定 `node:18-alpine`，而 Vite 6 要求
Node `^20.19 || >=22.12`（依赖 `crypto.hash()` API），
Node 18 构建会报 `[vite:vue] crypto.hash is not a function`。
已改为 `node:22-alpine`（**这是本次唯一改动的仓库文件**）。

### 6. 环境变量口径

以各服务 `application.yml` 里的占位符为准：

- 变量名是 `REDIS_HOST` / `MYSQL_HOST`，**不是** `SPRING_REDIS_HOST`
- `KAFKA_BOOTSTRAP_SERVERS`（dashboard）、`INFLUXDB_URL` / `INFLUXDB_TOKEN`
- `MQTT_HOST` / `MQTT_PORT` —— 仓库旧 compose 漏了这两项，容器内会连到
  自己的 localhost 而永远连不上 EMQX，控制层已补齐
- `JWT_SECRET` 三个服务共用同一个值，缺失时 compose 直接报错而非用弱默认值

### 7. Kafka 是看板的硬依赖

看板的 `@KafkaListener` 容器在 context refresh 阶段启动，
Kafka 不可达时抛 `No resolvable bootstrap urls given in bootstrap.servers`
→ **整个 Spring 上下文启动失败** → 容器进入重启循环。

控制层已把 **Kafka 纳入核心栈**（`kafka` 服务常驻，KRaft 单节点，不依赖 ZooKeeper），
`SPRING_KAFKA_LISTENER_AUTO_STARTUP` 默认 `true`。
真要停掉 Kafka 时，显式 `KAFKA_LISTENER_AUTO_STARTUP=false` 再重建看板容器。

Kafka 的实现细节见下一节。

### 8. 前端健康检查的 IPv6 陷阱

容器内 `localhost` 先解析到 `::1`，而 nginx 只监听 IPv4 `0.0.0.0:3000`，
busybox wget 不会回退 → 健康检查 `Connection refused`（容器被标 unhealthy，
但页面其实可访问）。健康检查改用 `http://127.0.0.1:3000/health`。

### 9. 数据库安装顺序（重要）

**全新安装：`sql/init.sql` → V2→V23（跳过 V3）**

`V3__init_quality.sql` 会 `DROP TABLE` 并用旧结构重建 `qms_traceability`
（`process_name`/`process_no`/`device_id`/`result`/`parameters`），
而 `init.sql` 与 Java 实体 `Traceability`
（`processStep`/`materialBatchNo`/`equipmentId`/`operatorId`/`paramSnapshot`/`qualityResult`）
用的是新结构，且**全仓库没有任何脚本给旧表补这些列**——
跑 V3 会让质量追溯模块直接查不到字段。`init.sql` 已提供这两张表的正确结构，
故 `run-migrations.ps1` 默认跳过 V3。

`V16`~`V21` 均为「先删后插」或 `INSERT IGNORE`，可重复执行。
`bom_item` 无唯一键，按 `bom_id` 整段先删后插。

---

## 六、宿主机侧未容器化的部分

以下两个模块仓库未提供 Dockerfile，仍在宿主机运行（`.NET SDK 8` 已安装）：

```powershell
# 设备数据网关（MQTT → Kafka）
cd mes-device-gateway\src\MesDeviceGateway; dotnet run
# 设备模拟器（WPF）
cd mes-device-simulator-wpf; dotnet run
```

MQTT 设备数据也可直接由 EMQX 接收（`mqtt://localhost:1883`）。

---

### 10. Kafka 自建镜像（本机唯一可行的拉取路径）

`confluentinc/cp-kafka`、`cp-zookeeper`、`apache/kafka` 三个官方镜像在本机所有可用镜像站
都拉不动：`docker.m.daocloud.io` 403/401，`docker.1panel.live` 与 `hub.rat.dev` 大层超时
（15~25 分钟无进展）。这不是 Docker 守护进程的问题——同站点的 openjdk（450MB）58 秒拉完。

改走 **Apache 官方二进制包自建镜像**：

| 环节 | 做法 |
|---|---|
| 下载源 | `https://mirrors.huaweicloud.com/apache/kafka/3.9.0/kafka_2.13-3.9.0.tgz`（实测 1.8 MB/s；archive.apache.org 只有 19 KB/s） |
| 校验 | SHA512 与 Apache 官方 `kafka_2.13-3.9.0.tgz.sha512` 一致 |
| 底座 | 本地已有的 `openjdk:17-jdk-slim`（Kafka 3.9 要求 Java 17） |
| 模式 | **KRaft 单节点**，broker 与 controller 合一，**不需要 ZooKeeper** |
| 构建 | `docker build -t virtual-path-mes/kafka:3.9.0 -f deploy/docker/kafka/Dockerfile deploy/docker/kafka` |

包体积 116MB，已放在 `deploy/docker/kafka/` 里随仓库走，重建时不必再下载。

**监听器分工**（`deploy/docker/kafka/entrypoint.sh`）：

| 监听器 | 绑定 | advertised | 用途 |
|---|---|---|---|
| PLAINTEXT | `0.0.0.0:9092` | `kafka:9092` | 容器内客户端（看板 `KAFKA_BOOTSTRAP_SERVERS`） |
| EXTERNAL | `0.0.0.0:9094` | `localhost:${KAFKA_HOST_PORT:-9094}` | 宿主机客户端 |
| INTERNAL | `0.0.0.0:19092` | `kafka:19092` | broker 间通信 |
| CONTROLLER | `0.0.0.0:9093` | `kafka:9093` | 控制器 |

> 宿主机端口用 **9094** 而不是 9092：9092 常年是 Milvus 控制台的口径，
> 本机已被另一个 Milvus 容器占用，避开它避免启动失败。
> 需要换端口改 `.env` 里的 `KAFKA_HOST_PORT` 即可。

**踩过的坑：`advertised.listeners` 必须显式写出 `CONTROLLER`**

只写 `PLAINTEXT`/`EXTERNAL`/`INTERNAL` 时，Kafka 启动直接失败：

```
java.lang.IllegalArgumentException: requirement failed: advertised.listeners cannot use
the nonroutable meta-address 0.0.0.0. Use a routable IP address.
	at kafka.server.KafkaConfig.validateValues(KafkaConfig.scala:1022)
```

根因（Kafka 3.9 `core/src/main/scala/kafka/server/KafkaConfig.scala`）：
`effectiveAdvertisedControllerListeners` 在 `advertised.listeners` 里找不到 `CONTROLLER` 时，
会**回退取 `listeners` 里的 `CONTROLLER://0.0.0.0:9093`**，
而校验规则是 `require(!effectiveAdvertisedControllerListeners.exists(_.host == "0.0.0.0"))`
→ 直接抛错。报错文案写的是 `advertised.listeners`，但真正触发的是**控制器监听器**，
所以只改 `advertised.listeners` 的值没用，必须把 `CONTROLLER://kafka:9093` 也写进去。

**存储目录复用**：`virtual-path-mes_kafka-data` 卷里已有历史 KRaft 元数据
（`cluster.id=erm4NQq1Q1qI1sDp3P7QxA`，含 `mes-device-data` / `mes-alarm-event` 的旧分区）。
入口脚本以 `meta.properties` 里的 `cluster.id` 为准（而不是新生成一个），
否则 broker 会因 cluster id 不一致拒绝启动。

---

## 七、已知限制

- `DEEPSEEK_API_KEY` 未配置时，AI 对话降级为规则兜底；填入 `.env` 后执行
  `.\deploy\control.ps1 restart -Service mes-ai-service` 生效。
- 视觉质检服务默认不启动，需要时用 `up -Vision`；首次构建需下载 3~4GB
  torch/anomalib 权重。
- 设备遥测链路（telemetry profile）：
  - **Kafka 已常驻核心栈**（KRaft 单节点，自建镜像）；
  - **EMQX（MQTT）与 InfluxDB 在 telemetry profile**，需要时 `up -Telemetry` 拉起；
    两者对看板都是懒连接，缺失不影响启动。
  - 设备端（.NET 设备网关 / WPF 模拟器）仍未容器化，见上一节。
- Kafka 为单节点、无认证、无副本（`offsets.topic.replication.factor=1`），
  仅适用于本地开发环境。

### 常用 Kafka 命令

```powershell
# 列出 topic
docker exec mes-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server 127.0.0.1:9092 --list

# 查消费组
docker exec mes-kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server 127.0.0.1:9092 --list

# 造一条设备遥测消息（无 BOM 文件投递，避免 PowerShell 管道插入 BOM）
'{"deviceCode":"DEV-001","status":"RUNNING","data":{"temperature":63.5,"speed":118.0}}' |
  Out-File -Encoding utf8NoBOM .\msg.json
docker cp .\msg.json mes-kafka:/tmp/msg.json
docker exec mes-kafka sh -c "/opt/kafka/bin/kafka-console-producer.sh --bootstrap-server 127.0.0.1:9092 --topic mes-device-data < /tmp/msg.json"

# 消费（看最新 10 条）
docker exec mes-kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server 127.0.0.1:9092 --topic mes-device-data --max-messages 10
```

> 注意：Windows PowerShell 5.1 的管道默认会带 BOM，
> 直接 `| docker exec ... kafka-console-producer.sh` 会让看板报
> `Unexpected character ('\ufeff')`——用 `docker cp` 投递文件可避免。
