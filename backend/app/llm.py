from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx


@dataclass
class LLMConfiguration:
    base_url: str
    model: str
    api_key: str | None
    temperature: float


class OpenAICompatibleClient:
    def __init__(self, config: LLMConfiguration):
        self.config = config

    @property
    def configured(self) -> bool:
        return bool(self.config.api_key and self.config.base_url and self.config.model)

    def _parse_json_content(self, content: Any) -> dict[str, Any]:
        if isinstance(content, list):
            content = "".join(str(item.get("text", "")) if isinstance(item, dict) else str(item) for item in content)
        text = re.sub(r"<think>.*?</think>\s*", "", str(content), flags=re.DOTALL | re.IGNORECASE).strip()
        fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL | re.IGNORECASE)
        if fenced:
            data = json.loads(fenced.group(1))
            if isinstance(data, dict):
                return data
        decoder = json.JSONDecoder()
        candidates: list[tuple[int, Any]] = []
        for match in re.finditer(r"[\[{]", text):
            try:
                value, end = decoder.raw_decode(text[match.start():])
            except json.JSONDecodeError:
                continue
            if isinstance(value, (dict, list)):
                candidates.append((end - match.start(), value))
        if candidates:
            value = max(candidates, key=lambda item: item[0])[1]
            if isinstance(value, dict):
                return value
            return {"_list": value}
        raise ValueError(f"模型没有返回 JSON 对象；响应摘要：{text[:500]}")

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        if not self.configured:
            raise RuntimeError("尚未配置模型 API Key")
        base_url = self.config.base_url.rstrip("/")
        payload = {
            "model": self.config.model,
            "temperature": self.config.temperature,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {"type": "json_object"},
        }
        last_error = ""
        for attempt in range(1, 6):
            try:
                with httpx.Client(timeout=240, headers={"Connection": "close"}) as client:
                    response = client.post(
                        f"{base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {self.config.api_key}", "Connection": "close"},
                        json=payload,
                    )
                if response.is_success:
                    return self._parse_json_content(response.json()["choices"][0]["message"]["content"])
                last_error = f"HTTP {response.status_code}: {response.text[:500]}"
                if response.status_code not in {429, 500, 502, 503, 504}:
                    break
            except (httpx.RequestError, KeyError, ValueError, json.JSONDecodeError) as exc:
                last_error = str(exc)
            if attempt < 3:
                time.sleep(2 ** (attempt - 1))
        raise RuntimeError(f"模型请求失败（已重试 3 次）：{last_error}")