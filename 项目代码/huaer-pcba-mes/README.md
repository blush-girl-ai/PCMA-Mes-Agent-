# 华耳 PCBA MES（huaer-pcba-mes）

面向 PCBA 制造执行场景的 MES 系统：工单、工艺、质量、设备遥测、看板与 AI 助手一体化。

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Java 17 + Spring Boot 3 + Spring Cloud Gateway + MyBatis-Plus |
| 前端 | Vue 3 + Vite（`mes-frontend`），uni-app 移动端（`mes-mobile`） |
| AI 服务 | Python 3.11 + FastAPI + LangGraph（多 Agent、RAG、SSE 流式输出） |
| 中间件 | MySQL 8、Redis 7、Kafka、InfluxDB 2、EMQX 5、MinIO、Milvus、PostgreSQL |

## 环境要求

- **Docker Desktop**（Windows，已开启 WSL2 后端）
- **PowerShell 7+**（部署脚本为 `.ps1`）
- 可选：JDK 17 + Maven（本地编译 Java 模块）、Node 18+（前端开发）

服务本身全部容器化，**只需要 Docker 就能跑起来**，不必在本机装 JDK / Node / Python。

## 快速开始

```powershell
# 0. 进入代码目录
cd 项目代码\huaer-pcba-mes

# 1. 生成 .env —— 必做，会随机生成 JWT 及各中间件口令
.\deploy\control.ps1 init-env

# 2. 预拉基础镜像（可选，但建议先跑，避免启动阶段反复超时）
powershell -File .\deploy\pull-images.ps1

# 3. 一键启动全栈（按健康检查分阶段推进，首次构建约 10~20 分钟）
.\deploy\control.ps1 up
```

> **必须先执行 `init-env`。** 仓库里的 compose 文件没有任何硬编码凭据，
> 所有密码位都是 `${VAR:?...}` 形式，`.env` 缺失时会直接报错退出 —— 这是刻意设计，
> 避免有人用默认弱口令把服务暴露到公网。

常用命令：

```powershell
.\deploy\control.ps1 status              # 容器状态与端口
.\deploy\control.ps1 health              # 各端口探活
.\deploy\control.ps1 test                # 22 项接口冒烟测试
.\deploy\control.ps1 logs -Follow -Service mes-dashboard
.\deploy\control.ps1 down                # 停止（保留数据卷）
.\deploy\control.ps1 down -Confirm       # 停止并删除数据卷（数据不可恢复）
```

完整命令清单、故障排查、数据卷说明见 **[deploy/README.md](deploy/README.md)**。

## 访问地址

| 服务 | 地址 | 账号 |
|---|---|---|
| 前端 | http://localhost:3000 | `admin` / `admin123` |
| API 网关 | http://localhost:9090 | — |
| AI 服务文档 | http://localhost:8087/docs | — |
| Knife4j 接口文档 | http://localhost:8081~8085/doc.html | — |
| EMQX 控制台 | http://localhost:18083 | 见 `.env` 的 `EMQX_DEFAULT_PASSWORD` |
| InfluxDB | http://localhost:8086 | 见 `.env` 的 `INFLUXDB_ADMIN_PASSWORD` |

## 目录结构

```
项目代码/
├── huaer-pcba-mes/
│   ├── mes-common/          # 公共模块（统一响应、异常、工具）
│   ├── mes-gateway/         # 网关（鉴权、路由、限流）
│   ├── mes-auth/            # 认证与用户权限
│   ├── mes-workorder/       # 工单
│   ├── mes-process/         # 工艺路线
│   ├── mes-quality/         # 质量与检验
│   ├── mes-dashboard/       # 看板与统计
│   ├── mes-ai-service/      # AI 助手（LangGraph 多 Agent + RAG）
│   ├── mes-frontend/        # Web 前端
│   ├── mes-mobile/          # 移动端
│   ├── sql/                 # 数据库基线 + V2→V23 增量迁移
│   └── deploy/              # 控制层：编排文件与运维脚本
└── _shared/                 # 跨模块共享资源
```

## 环境变量与安全

- `.env` 包含全部凭据，已被 `.gitignore` 排除，**永远不要提交**
- 所有配置项集中在 `.env`，模板见 [`.env.example`](.env.example)
- 已泄露过的旧默认口令（`123455`、`minioadmin`、`public`）已在代码中彻底移除
- 若部署到公网，请重新执行 `init-env` 生成全新口令，并确认中间件数据卷也是新建的（旧卷里的口令不会随 `.env` 更新而改变）

## 许可与致谢

本项目基于 [Virtual Path MES](https://github.com/Virtual-Path/virtual-path-mes)（MIT License）二次开发，
原始许可与署名见 [LICENSE](LICENSE) 与 [README.original.md](README.original.md)。
