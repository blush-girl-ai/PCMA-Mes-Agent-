# 控制层专用 AI 服务镜像
#
# 与仓库 mes-ai-service/Dockerfile 的差异：末尾追加 libgomp1（OpenMP 运行时）。
# 原因：python:3.12-slim 不含 libgomp1，而 requirements.txt 里的
#   scikit-learn / lightgbm / xgboost / numpy 均依赖 OpenMP，
#   直接跑会抛 "OSError: libgomp.so.1: cannot open shared object file"，
#   服务起不来（/api/v1/health 无响应）。
#
# 为什么把 apt 放在最后：前 5 层与仓库 Dockerfile 完全一致（含 PIP_INDEX 默认值），
# Docker 构建缓存可直接命中，不用重新下载 1.5GB 的 pip 依赖。
#
# 构建：
#   docker compose -f deploy/docker-compose.control.yml build mes-ai-service

FROM python:3.12-slim

# pip 镜像源（国内服务器默认清华源，海外可用 --build-arg PIP_INDEX=https://pypi.org/simple 覆盖）
ARG PIP_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip -i ${PIP_INDEX} && \
    pip install --no-cache-dir -r requirements.txt -i ${PIP_INDEX}

# ---- RAG 嵌入/精排依赖（bge-m3 稠密+稀疏 / BGE-Reranker，CPU 推理）----
# INSTALL_RAG=false 可构建轻量镜像：检索链自动降级为哈希向量 + TF-IDF
# torch 从 CPU 专用源装（约 190MB），其余走国内镜像源
ARG INSTALL_RAG=true
ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu
COPY requirements-rag.txt .
RUN if [ "$INSTALL_RAG" = "true" ]; then \
      pip install --no-cache-dir torch --index-url ${TORCH_INDEX} && \
      pip install --no-cache-dir -r requirements-rag.txt -i ${PIP_INDEX} ; \
    fi

COPY src/ ./src/
COPY knowledge/ ./knowledge/
COPY scripts/ ./scripts/
COPY config.yaml ./config.yaml

# 知识库上传原文与 Milvus Lite 本地库落盘目录
# 生产部署请挂卷：-v ./data/knowledge:/app/data
RUN mkdir -p /app/data/knowledge_uploads
ENV KB_DATA_DIR=/app/data

# OpenMP 运行时：scikit-learn / lightgbm / xgboost 需要 libgomp.so.1
# （python:3.12-slim 为 Debian trix系，deb822 源格式，deb.debian.org 换阿里云）
RUN sed -i 's|deb.debian.org|mirrors.aliyun.com|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# slim 镜像无 curl，用标准库 urllib 做健康检查（/api/v1/health 无需鉴权）
HEALTHCHECK --interval=30s --timeout=5s --retries=3 --start-period=30s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8087/api/v1/health', timeout=3)" || exit 1

CMD ["python", "-m", "src.main"]
