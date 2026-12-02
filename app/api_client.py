import base64
import json
import mimetypes
from dataclasses import dataclass
from typing import Optional

from openai import OpenAI

ARK_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_DEFAULT_MODEL = "deepseek-flash"

PROVIDER_ARK = "ark"
PROVIDER_DEEPSEEK = "deepseek"
PROVIDERS = {
    PROVIDER_ARK: "火山方舟（豆包）",
    PROVIDER_DEEPSEEK: "DeepSeek",
}

DEFAULT_SYSTEM_PROMPT = (
    "你是一位专业的图片分析师。用户会发送一张图片，请你完成以下任务：\n"
    "反推出一段可用于 AI 图像生成的详细 prompt（描述画面内容、风格、氛围、构图、光影等）。\n\n"
    "严格按以下 JSON 格式返回，不要添加任何其他文字：\n"
    '{"prompt": "这里写反推的prompt"}'
)


@dataclass
class AnalysisResult:
    prompt: str


def _encode_image(image_path: str) -> str:
    mime, _ = mimetypes.guess_type(image_path)
    if mime is None:
        mime = "image/jpeg"
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    return f"data:{mime};base64,{b64}"


@dataclass
class AIConfig:
    api_key: str
    model: str
    base_url: str


def load_ai_config(db) -> Optional[AIConfig]:
    """根据设置中选择的服务商读取配置；缺少必要信息时返回 None。"""
    provider = db.get_setting("provider") or PROVIDER_ARK
    if provider == PROVIDER_DEEPSEEK:
        key = db.get_setting("deepseek_api_key") or ""
        model = db.get_setting("deepseek_model") or DEEPSEEK_DEFAULT_MODEL
        base_url = DEEPSEEK_BASE_URL
    else:
        key = db.get_setting("api_key") or ""
        model = db.get_setting("endpoint_id") or ""
        base_url = ARK_BASE_URL
    if not key or not model:
        return None
    return AIConfig(api_key=key, model=model, base_url=base_url)


MISSING_CONFIG_HINT = "请先在「设置」中完成当前服务商的 API 配置。"


def analyze_image(
    image_path: str,
    api_key: str,
    endpoint_id: str,
    system_prompt: str = "",
    base_url: str = ARK_BASE_URL,
) -> AnalysisResult:
    """调用 OpenAI 兼容接口（火山方舟 / DeepSeek）反推图片 prompt。"""

    client = OpenAI(api_key=api_key, base_url=base_url, timeout=120, max_retries=2)
    data_url = _encode_image(image_path)
    prompt_text = system_prompt.strip() if system_prompt.strip() else DEFAULT_SYSTEM_PROMPT

    response = client.chat.completions.create(
        model=endpoint_id,
        messages=[
            {"role": "system", "content": prompt_text},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "请分析这张图片。"},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            },
        ],
        temperature=0.3,
    )

    raw = (response.choices[0].message.content or "").strip()
    if not raw:
        raise RuntimeError("模型返回了空内容")
    raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return AnalysisResult(prompt=raw)

    if not isinstance(data, dict):
        return AnalysisResult(prompt=raw)
    return AnalysisResult(prompt=data.get("prompt", raw))
