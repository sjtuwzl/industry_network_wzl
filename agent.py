"""
本地 LLM Agent 入口（面向作业演示的最小可用版）

功能：
1) 读取自然语言指令
2) 调用本地千问（Ollama OpenAI 兼容接口）生成执行计划
3) 按计划调用 ProductionLine 宏技能（produce_car / produce_phone）

运行前请确保：
- CoppeliaSim 已启动
- Ollama 已启动（默认 http://localhost:11434）
- 已下载模型（如 qwen2.5:3b）
"""

import json
import os
import re
from typing import Dict, List, Tuple

from factory import Factory
from production_line import ProductionLine

try:
    from openai import OpenAI
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "缺少 openai 依赖，请先执行: pip install openai"
    ) from exc


# ====== 作业要求：显式可配置的大模型接入位 ======
BASE_MODEL = os.getenv("BASE_MODEL", "qwen2.5:3b")
BASE_URL = os.getenv("BASE_URL", "http://localhost:11434/v1")
API_KEY = os.getenv("API_KEY", "ollama")


ALLOWED_TOOLS = {"produce_car", "produce_phone"}


SYSTEM_PROMPT = """你是产线任务规划器。你只能输出 JSON，不要输出其他文字。
你的目标是把用户需求转为步骤计划。

可用动作仅有：
1) produce_car
2) produce_phone

输出格式必须是：
{
  "steps": [
    {"tool": "produce_car", "args": {}},
    {"tool": "produce_phone", "args": {}}
  ]
}

规则：
- 只允许使用上述动作名。
- args 必须是对象（当前保持空对象即可）。
- 如果用户表示先后顺序，按顺序输出。
- 若用户需求不明确，默认输出一个最接近的动作（车或手机）。
"""


def _extract_json_block(text: str) -> str:
    """从模型输出中提取 JSON 片段，兼容带 ```json 代码块的返回。"""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fenced:
        return fenced.group(1)

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("模型输出中未找到 JSON 对象")
    return text[start:end + 1]


def plan_with_llm(client: OpenAI, user_text: str) -> List[Dict]:
    """调用本地模型生成执行计划。"""
    resp = client.chat.completions.create(
        model=BASE_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_text},
        ],
        temperature=0.1,
    )

    content = (resp.choices[0].message.content or "").strip()
    if not content:
        raise ValueError("模型未返回任何内容")

    plan_json = json.loads(_extract_json_block(content))
    steps = plan_json.get("steps", [])
    if not isinstance(steps, list) or not steps:
        raise ValueError("计划格式错误：steps 为空或非列表")

    checked_steps: List[Dict] = []
    for idx, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            raise ValueError(f"第 {idx} 步不是对象")
        tool = step.get("tool")
        args = step.get("args", {})
        if tool not in ALLOWED_TOOLS:
            raise ValueError(f"第 {idx} 步动作非法: {tool}")
        if not isinstance(args, dict):
            raise ValueError(f"第 {idx} 步 args 必须是对象")
        checked_steps.append({"tool": tool, "args": args})

    return checked_steps


def execute_steps(line: ProductionLine, steps: List[Dict]) -> None:
    """按计划执行宏技能。"""
    for i, step in enumerate(steps, start=1):
        tool = step["tool"]
        print(f"[执行] Step {i}: {tool}")
        if tool == "produce_car":
            line.produce_car()
        elif tool == "produce_phone":
            line.produce_phone()
        else:
            # 白名单校验已兜底，这里只是防御性分支
            raise RuntimeError(f"未知动作: {tool}")


def _print_banner() -> None:
    print("\n=== 本地千问 Agent（最小版）===")
    print(f"BASE_MODEL: {BASE_MODEL}")
    print(f"BASE_URL:   {BASE_URL}")
    print("输入示例：")
    print("  - 生产一台车")
    print("  - 生产一台手机")
    print("  - 先做手机再做车辆")
    print("输入 exit 退出。\n")


def run_agent_loop() -> None:
    client = OpenAI(base_url=BASE_URL, api_key=API_KEY)
    factory = Factory()
    line = ProductionLine(factory)

    _print_banner()
    try:
        while True:
            user_text = input("请输入任务> ").strip()
            if not user_text:
                continue
            if user_text.lower() in {"exit", "quit"}:
                break

            try:
                steps = plan_with_llm(client, user_text)
                print("[计划]", json.dumps({"steps": steps}, ensure_ascii=False))
                execute_steps(line, steps)
                print("[结果] 执行完成\n")
            except Exception as exc:
                print(f"[错误] {exc}\n")
    finally:
        factory.stop()


if __name__ == "__main__":
    run_agent_loop()
