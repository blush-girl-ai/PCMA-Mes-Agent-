# 华耳 PCBA MES

PCBA 制造执行系统（MES）：工单、工艺、质量、设备遥测、看板与 AI 助手一体化。

**工程代码全部位于 [`项目代码/huaer-pcba-mes/`](项目代码/huaer-pcba-mes/)。**

## 从这里开始

```powershell
cd 项目代码\huaer-pcba-mes

# 1. 生成 .env —— 必做，会随机生成 JWT 及所有中间件口令
.\deploy\control.ps1 init-env

# 2. 一键启动全栈（首次构建约 10~20 分钟）
.\deploy\control.ps1 up
```

启动完成后访问 http://localhost:3000 （`admin` / `admin123`）。

## 文档

| 文档 | 内容 |
|---|---|
| [项目代码/huaer-pcba-mes/README.md](项目代码/huaer-pcba-mes/README.md) | 技术栈、环境要求、目录结构 |
| [deploy/README.md](项目代码/huaer-pcba-mes/deploy/README.md) | 部署命令全集、端口、故障排查 |
| [.env.example](项目代码/huaer-pcba-mes/.env.example) | 全部环境变量模板 |

## 目录

```
├── 项目代码/
│   ├── huaer-pcba-mes/     # MES 主工程（Java + AI + 前端 + 部署）
│   └── _shared/            # 跨模块共享资源
└── .gitignore
```

## 安全说明

仓库内**不含任何凭据**。所有口令通过 `deploy/control.ps1 init-env` 随机生成后写入
`.env`（已被 `.gitignore` 排除）。缺少 `.env` 时 compose 会直接报错，不会回落到默认弱口令。

## 许可

基于 [Virtual Path MES](https://github.com/Virtual-Path/virtual-path-mes)（MIT License）二次开发，
原始许可见 [LICENSE](项目代码/huaer-pcba-mes/LICENSE)。
