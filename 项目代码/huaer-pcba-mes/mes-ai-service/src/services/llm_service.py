"""大语言模型服务模块"""
import os
import json
import hashlib
import logging
from typing import Dict, List, Optional, Any
from datetime import datetime

from src.services.redis_store import redis_store

logger = logging.getLogger(__name__)

try:
    from openai import OpenAI
    import httpx
    LLM_SDK_AVAILABLE = True
except ImportError:
    LLM_SDK_AVAILABLE = False
    logger.warning("openai SDK 未安装，大模型功能不可用")

# 大模型供应商（均为 OpenAI 兼容协议，同一套调用代码切换 base_url/key 即可）
# 默认通义千问 Qwen-Max（DashScope compatible-mode）；key 缺失自动回退 DeepSeek；再缺失走规则兜底
PROVIDERS = {
    "dashscope": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "key_env": "DASHSCOPE_API_KEY",
        "default_model": "qwen-max",
        "label": "通义千问 (阿里云百炼)",
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com",
        "key_env": "DEEPSEEK_API_KEY",
        "default_model": "deepseek-chat",
        "label": "DeepSeek (深度求索)",
    },
}
# 回退顺序：LLM_PROVIDER 指定者优先，其余按此顺序补位
PROVIDER_FALLBACK_ORDER = ["dashscope", "deepseek"]

# 用量统计保留 8 天（简历/PRD 口径：Redis 存焦点 1800s 与用量 8 天过期）
USAGE_TTL_SECONDS = 8 * 24 * 3600


def record_usage(session_id: str, prompt_tokens: int = 0, completion_tokens: int = 0) -> None:
    """按会话维度累计 LLM 用量到 Redis（请求数 + token 数），保留 8 天。

    key 形如 agent:usage:{yyyymmdd}:{session_id}:requests|prompt_tokens|completion_tokens；
    Redis 不可用时静默跳过，不影响主链路。
    """
    if not redis_store.enabled:
        return
    try:
        day = datetime.now().strftime("%Y%m%d")
        base = f"agent:usage:{day}:{session_id or 'anonymous'}"
        redis_store.incr(f"{base}:requests", ttl=USAGE_TTL_SECONDS)
        if prompt_tokens:
            redis_store.incrby(f"{base}:prompt_tokens", int(prompt_tokens), ttl=USAGE_TTL_SECONDS)
        if completion_tokens:
            redis_store.incrby(f"{base}:completion_tokens", int(completion_tokens), ttl=USAGE_TTL_SECONDS)
    except Exception:  # 用量统计失败不影响业务
        logger.debug("record_usage failed", exc_info=True)


def get_usage(session_id: str) -> Dict[str, int]:
    """读取当日会话用量（供 done 事件与 /agent/usage 查询）"""
    day = datetime.now().strftime("%Y%m%d")
    base = f"agent:usage:{day}:{session_id or 'anonymous'}"
    def _get(suffix: str) -> int:
        v = redis_store.get(f"{base}:{suffix}")
        try:
            return int(v) if v else 0
        except (TypeError, ValueError):
            return 0
    return {
        "requests": _get("requests"),
        "prompt_tokens": _get("prompt_tokens"),
        "completion_tokens": _get("completion_tokens"),
    }


def _load_api_key(key_env: str) -> Optional[str]:
    """读取指定供应商的 API Key：进程环境变量优先，其次 .env.local 文件"""
    key = os.environ.get(key_env)
    if key:
        return key
    env_path = os.path.join(os.path.dirname(__file__), "..", "..", ".env.local")
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith(key_env + "="):
                    return line.split("=", 1)[1].strip().strip("\"'")
    return None


def _looks_valid_api_key(key: Optional[str]) -> bool:
    """DashScope / DeepSeek key 均为 `sk-...` 格式；占位符/空值/明显无效的值视为未配置"""
    if not key or not isinstance(key, str):
        return False
    k = key.strip()
    if k.startswith("your-") or k.startswith("${") or k in ("", "null", "None"):
        return False
    return k.startswith("sk-") and len(k) >= 20


class LLmService:
    """大语言模型服务 — 通义千问 Qwen-Max（默认）/ DeepSeek，OpenAI 兼容协议"""

    SYSTEM_PROMPT = """你是华尔 PCBA MES 智控平台的AI助手，专门帮助用户分析生产数据、设备状态和质量信息。

你的职责：
1. 分析设备故障原因并提供维护建议
2. 解释质量预测结果和影响因素
3. 提供工艺参数优化建议（SMT 贴片 / 回流焊 / 波峰焊 / 测试）
4. 回答关于生产效率OEE的问题
5. 帮助用户理解AI预测结果

请用中文回复，保持专业但易懂。"""

    def __init__(self, config: dict):
        self.config = config
        self.client = None
        self.langchain_model = None
        self.provider = None
        self.model_name = None
        self._init_client()

    def _resolve_provider(self):
        """按 LLM_PROVIDER → 兜底顺序解析出第一个 key 有效的供应商"""
        preferred = (os.environ.get("LLM_PROVIDER") or "").strip().lower()
        order = []
        if preferred in PROVIDERS:
            order.append(preferred)
        order += [p for p in PROVIDER_FALLBACK_ORDER if p not in order]
        for name in order:
            key = _load_api_key(PROVIDERS[name]["key_env"])
            if _looks_valid_api_key(key):
                return name, key
            logger.warning("供应商 %s 未配置有效 API Key（%s），尝试下一优先级",
                           name, PROVIDERS[name]["key_env"])
        return None, None

    def _init_client(self):
        if not LLM_SDK_AVAILABLE:
            logger.warning("openai SDK 未安装")
            return

        provider, api_key = self._resolve_provider()
        if provider is None:
            logger.warning("未配置任何有效的大模型 API Key（DASHSCOPE_API_KEY / DEEPSEEK_API_KEY），LLM 功能降级为规则兜底")
            return

        spec = PROVIDERS[provider]
        # 模型优先级：env LLM_MODEL > config.yaml llm.model > 供应商默认
        model = (os.environ.get("LLM_MODEL") or "").strip() \
            or self.config.get("llm", {}).get("model") \
            or spec["default_model"]

        try:
            # trust_env=False: 忽略系统/环境代理（如本地 git 代理 127.0.0.1:54689），避免初始化卡住
            http_client = httpx.Client(trust_env=False, timeout=60.0)
            base_url = os.environ.get(f"{provider.upper()}_BASE_URL", spec["base_url"])
            self.client = OpenAI(api_key=api_key, base_url=base_url, http_client=http_client)
            self.provider = provider
            self.model_name = model
            logger.info("LLM 客户端已初始化，供应商: %s，模型: %s，base_url: %s", spec["label"], model, base_url)
            self.langchain_model = self._build_langchain_model(api_key, base_url)
        except Exception as e:
            logger.error(f"LLM 客户端初始化失败: {e}")
            self.client = None
            self.langchain_model = None

    def _build_langchain_model(self, api_key: str, base_url: str):
        """构建 LangChain 模型句柄 — DeepSeek 走 OpenAI 兼容协议

        Agent 编排（LangGraph）使用此句柄；chat() 等既有同步路径仍走 openai SDK，
        两条路径共享同一个 base_url / 模型名，保证行为一致。
        """
        try:
            from langchain_openai import ChatOpenAI
        except ImportError:
            logger.warning("langchain-openai 未安装，LangGraph agent 不可用")
            return None

        try:
            # trust_env=False 同样下传给底层 httpx，避免系统代理干扰 localhost 与 DeepSeek 访问。
            # 同步/异步客户端都显式传入，阻止 langchain-openai 自行注入 transport。
            async_http = httpx.AsyncClient(trust_env=False, timeout=60.0)
            sync_http = httpx.Client(trust_env=False, timeout=60.0)
            return ChatOpenAI(
                model=self.model_name,
                api_key=api_key,
                base_url=base_url,
                temperature=0.3,
                max_tokens=1200,
                timeout=60.0,
                max_retries=1,
                http_async_client=async_http,
                http_client=sync_http,
                # 显式清空 socket 选项：默认值会触发 langchain 注入 transport，
                # 与 trust_env=False 的代理隔离策略冲突
                http_socket_options=(),
            )
        except Exception as e:
            logger.error(f"LangChain 模型初始化失败: {e}")
            return None

    def is_available(self) -> bool:
        """检查大模型服务是否可用"""
        return self.client is not None

    def is_agent_available(self) -> bool:
        """Agent（LangGraph）链路是否就绪 — 需要 LangChain 模型句柄"""
        return self.langchain_model is not None

    def chat(
        self,
        message: str,
        context: Optional[Dict[str, Any]] = None,
        history: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, Any]:
        """对话接口
        
        Args:
            message: 用户消息
            context: 上下文数据（设备信息、工单信息等）
            history: 对话历史
            
        Returns:
            回复结果
        """
        if not self.is_available():
            return {
                "success": False,
                "message": "大模型服务暂不可用，请配置 API Key（DASHSCOPE_API_KEY 或 DEEPSEEK_API_KEY）",
                "content": None,
            }

        # ---- 结果缓存：相同请求(消息+上下文+历史)直接复用，降本 ----
        cache_key = self._cache_key(message, context, history)
        cached = redis_store.get_json(cache_key)
        if cached:
            return cached

        # ---- 速率限制：滑动窗口 INCR + EXPIRE，防突刺/防刷 ----
        rate_limit = int(self.config.get("llm", {}).get("rate_limit", 60))
        if redis_store.enabled:
            count = redis_store.incr("ratelimit:llm", ttl=60)
            if count > rate_limit:
                logger.warning(f"LLM 调用触发限流 ({count}/{rate_limit} per 60s)")
                return {
                    "success": False,
                    "message": f"AI 服务繁忙，请稍后再试（每分钟限 {rate_limit} 次）",
                    "content": None,
                    "limited": True,
                }

        try:
            messages = [{"role": "system", "content": self.SYSTEM_PROMPT}]
            
            if history:
                # 简历/PRD 口径：按会话裁剪最近历史，最多 8 条
                messages.extend(history[-8:])
            
            if context:
                context_prompt = self._build_context_prompt(context)
                messages.append({"role": "system", "content": context_prompt})
            
            messages.append({"role": "user", "content": message})
            
            # shortcut: deepseek-reasoner 不接受 temperature（只能为 1），故该模型下不传
            kwargs = {"model": self.model_name, "messages": messages, "max_tokens": 1024}
            if self.model_name != "deepseek-reasoner":
                kwargs["temperature"] = 0.7
            response = self.client.chat.completions.create(**kwargs)
            
            content = response.choices[0].message.content if response.choices else ""
            
            result = {
                "success": True,
                "content": content,
                "model": self.model_name,
                "usage": {
                    "prompt_tokens": response.usage.prompt_tokens if response.usage else 0,
                    "completion_tokens": response.usage.completion_tokens if response.usage else 0,
                }
            }
            # 用量统计：会话维度写 Redis，保留 8 天
            record_usage(
                (context or {}).get("session_id") or "anonymous",
                result["usage"]["prompt_tokens"],
                result["usage"]["completion_tokens"],
            )
            # 缓存成功结果 1 小时
            redis_store.set_json(cache_key, 3600, result)
            return result
            
        except Exception as e:
            logger.error(f"大模型对话失败: {e}")
            return {
                "success": False,
                "message": f"对话失败: {str(e)}",
                "content": None,
            }

    def _cache_key(self, message: str, context: Optional[dict], history: Optional[list]) -> str:
        """LLM 结果缓存 key — 内容寻址(完整请求), 不会串上下文"""
        payload = {"m": message, "c": context or {}, "h": (history or [])[-8:], "model": self.model_name}
        digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:32]
        return f"llm:cache:{digest}"

    def _build_context_prompt(self, context: Dict[str, Any]) -> str:
        """构建上下文提示"""
        parts = ["当前上下文信息："]
        
        if "device" in context:
            device = context["device"]
            parts.append(f"\n设备信息：")
            parts.append(f"- 设备编码: {device.get('code', 'N/A')}")
            parts.append(f"- 设备名称: {device.get('name', 'N/A')}")
            parts.append(f"- 运行状态: {device.get('status', 'N/A')}")
            parts.append(f"- 温度: {device.get('temperature', 'N/A')}°C")
            parts.append(f"- 速度: {device.get('speed', 'N/A')}")
        
        if "work_order" in context:
            wo = context["work_order"]
            parts.append(f"\n工单信息：")
            parts.append(f"- 工单编号: {wo.get('orderNo', 'N/A')}")
            parts.append(f"- 产品: {wo.get('productName', 'N/A')}")
            parts.append(f"- 计划数量: {wo.get('planQuantity', 'N/A')}")
            parts.append(f"- 完成数量: {wo.get('completedQuantity', 'N/A')}")
        
        if "quality" in context:
            quality = context["quality"]
            parts.append(f"\n质量预测：")
            parts.append(f"- 合格概率: {quality.get('probability', 'N/A')}")
            parts.append(f"- 预测结果: {quality.get('prediction', 'N/A')}")
            parts.append(f"- 置信度: {quality.get('confidence', 'N/A')}")
        
        if "fault" in context:
            fault = context["fault"]
            parts.append(f"\n故障预测：")
            parts.append(f"- 故障概率: {fault.get('fault_probability', 'N/A')}")
            parts.append(f"- 预测结果: {fault.get('prediction', 'N/A')}")

        if "alarm" in context:
            alarm = context["alarm"]
            parts.append(f"\n告警信息：")
            parts.append(f"- 告警编码: {alarm.get('code', 'N/A')}")
            parts.append(f"- 告警内容: {alarm.get('message', 'N/A')}")
            parts.append(f"- 级别: {alarm.get('level', 'N/A')}")
            parts.append(f"- 设备: {alarm.get('device', 'N/A')}")
            parts.append(f"- 状态: {alarm.get('status', 'N/A')}")
            parts.append(f"- 时间: {alarm.get('time', 'N/A')}")

        # 通用兜底：未识别的上下文键（页面上下文/自定义数据）直接注入，避免信息丢失
        known_keys = {"device", "work_order", "quality", "fault", "alarm"}
        for key, val in context.items():
            if key in known_keys:
                continue
            parts.append(f"\n{key}:")
            parts.append(json.dumps(val, ensure_ascii=False, default=str)[:2000])

        return "\n".join(parts)

    def analyze_device_fault(self, device: Dict, fault_prediction: Dict) -> str:
        """分析设备故障
        
        Args:
            device: 设备信息
            fault_prediction: 故障预测结果
            
        Returns:
            分析结果
        """
        context = {"device": device, "fault": fault_prediction}
        prompt = f"请分析设备 {device.get('code', '')} 的故障风险，并给出维护建议。"
        result = self.chat(prompt, context=context)
        return result.get("content", "大模型服务暂不可用")

    def analyze_quality(self, quality_data: Dict, process_params: Dict) -> str:
        """分析产品质量
        
        Args:
            quality_data: 质量预测数据
            process_params: 工艺参数
            
        Returns:
            分析结果
        """
        context = {"quality": quality_data}
        prompt = f"请分析产品质量预测结果，并给出优化建议。当前工艺参数: {process_params}"
        result = self.chat(prompt, context=context)
        return result.get("content", "大模型服务暂不���用")

    def recommend_process_params(self, product_type: str, target_yield: float) -> str:
        """推荐工艺参数
        
        Args:
            product_type: 产品类型
            target_yield: 目标良率
            
        Returns:
            推荐结果
        """
        prompt = f"请为产品类型 '{product_type}' 推荐最佳工艺参数，目标良率 {target_yield*100}%"
        result = self.chat(prompt)
        return result.get("content", "大模型服务暂不可用")

    def get_model_info(self) -> Dict[str, Any]:
        """获取模型信息"""
        spec = PROVIDERS.get(self.provider or "", {})
        return {
            "available": self.is_available(),
            "model": self.model_name,
            "provider": spec.get("label", "未配置"),
            "capabilities": [
                "设备故障分析",
                "质量预测解读",
                "工艺参数推荐",
                "生产问题解答",
            ] if self.is_available() else [],
        }