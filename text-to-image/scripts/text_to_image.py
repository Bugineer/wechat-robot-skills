#!/usr/bin/env python3
"""文本生成图片 Skill —— 基于 imagefree 开放接口。

调用 imagefree 文生图接口（POST /v1/generate）生成图片，再把图片 URL
通过微信机器人客户端接口发送给用户。仅依赖 Python 标准库，无需第三方包。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
import urllib.error
import urllib.request

# Skill 运行环境通过 stdout 消费脚本输出，因此把错误输出也重定向到 stdout
sys.stderr = sys.stdout

DEFAULT_BASE_URL = "https://imagefree.tingfengai.art"

SUPPORTED_ASPECT_RATIOS = ("1:1", "3:4", "4:3", "9:16", "16:9")
SUPPORTED_MODELS = ("default", "anime", "realistic", "watercolor", "ink", "cyberpunk")

REQUEST_TIMEOUT_SECONDS = 60    # 创建异步任务 / 查询任务状态的单次请求超时
POLL_TIMEOUT_SECONDS = 540      # 轮询任务结果的最长时间（受宿主 600s 执行上限约束）
POLL_INTERVAL_SECONDS = 5
CLIENT_TIMEOUT_SECONDS = 300    # 调用微信客户端接口发送图片的超时


def _http_request(url: str, method: str, body: dict | None = None,
                  timeout: int = 60) -> tuple[int, dict, bytes]:
    data = None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def _parse_json(payload: bytes) -> dict:
    return json.loads(payload.decode("utf-8"))


def _poll_task(task_url: str, timeout: int = POLL_TIMEOUT_SECONDS) -> str:
    """轮询异步任务直到 completed/error，返回图片 URL；单次请求失败会重试。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            status, _, raw = _http_request(task_url, "GET", timeout=REQUEST_TIMEOUT_SECONDS)
        except Exception as exc:
            # 单次查询超时/网络抖动时继续轮询
            time.sleep(POLL_INTERVAL_SECONDS)
            continue
        if status == 404:
            raise RuntimeError(f"imagefree 任务不存在: {task_url}")
        try:
            data = _parse_json(raw)
        except Exception:
            time.sleep(POLL_INTERVAL_SECONDS)
            continue
        task_status = data.get("status", "")
        if task_status == "completed":
            image_url = data.get("image_url") or ""
            if not image_url:
                raise RuntimeError("imagefree 任务完成但未返回图片 URL")
            return image_url
        if task_status == "error":
            raise RuntimeError(f"imagefree 生成失败: {data.get('error') or '未知错误'}")
        time.sleep(POLL_INTERVAL_SECONDS)
    raise RuntimeError("imagefree 生成超时，请稍后重试")


def generate_image(base_url: str, prompt: str, model: str, aspect_ratio: str) -> str:
    """调用 imagefree /v1/generate/async 异步生成图片，轮询任务结果并返回图片 URL。"""
    endpoint = f"{base_url.rstrip('/')}/v1/generate/async"
    body = {
        "prompt": prompt,
        "aspect_ratio": aspect_ratio,
        "model": model,
    }

    status, _, raw = _http_request(endpoint, "POST", body, timeout=REQUEST_TIMEOUT_SECONDS)

    if status == 429:
        raise RuntimeError("imagefree 队列已满（429），请稍后重试")
    if status == 422:
        raise RuntimeError(f"imagefree 参数校验失败（422）: {raw.decode('utf-8', 'replace')}")
    if status != 200:
        raise RuntimeError(f"imagefree 接口异常（HTTP {status}）: {raw.decode('utf-8', 'replace')}")

    data = _parse_json(raw)
    task_status = data.get("status", "")
    if task_status == "completed":
        image_url = data.get("image_url") or ""
        if not image_url:
            raise RuntimeError("imagefree 返回完成但缺少 image_url")
        return image_url
    if task_status == "error":
        raise RuntimeError(f"imagefree 生成失败: {data.get('error') or '未知错误'}")

    task_id = data.get("id") or ""
    if not task_id:
        raise RuntimeError("imagefree 未返回任务 ID")
    return _poll_task(f"{base_url.rstrip('/')}/v1/tasks/{task_id}")


def send_image_url(client_port: str, from_wx_id: str, image_url: str) -> None:
    """通过微信机器人客户端接口把图片 URL 发送给用户。"""
    send_url = f"http://127.0.0.1:{client_port}/api/v1/robot/message/send/image/url"
    body = {
        "to_wxid": from_wx_id,
        "image_urls": [image_url],
    }
    status, _, raw = _http_request(send_url, "POST", body, timeout=CLIENT_TIMEOUT_SECONDS)
    if status >= 400:
        raise RuntimeError(f"发送图片失败（HTTP {status}）: {raw.decode('utf-8', 'replace')}")


def _parse_cli_params(argv: list[str]) -> dict[str, str]:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--prompt", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--aspect_ratio", default="")

    namespace, unknown = parser.parse_known_args(argv)
    if unknown:
        raise ValueError(f"存在不支持的参数: {' '.join(unknown)}")

    return {
        "prompt": namespace.prompt,
        "model": namespace.model,
        "aspect_ratio": namespace.aspect_ratio,
    }


def main() -> int:
    if len(sys.argv) < 2:
        sys.stdout.write("缺少输入参数\n")
        return 1

    try:
        params = _parse_cli_params(sys.argv[1:])
    except ValueError as exc:
        sys.stdout.write(f"参数格式错误: {exc}\n")
        return 1

    prompt = params.get("prompt", "").strip()
    if not prompt:
        sys.stdout.write("缺少画图提示词\n")
        return 1

    model = (params.get("model", "") or "default").strip() or "default"
    aspect_ratio = (params.get("aspect_ratio", "") or "1:1").strip() or "1:1"

    if model not in SUPPORTED_MODELS:
        sys.stdout.write(f"不支持的风格预设: {model}，可选值: {', '.join(SUPPORTED_MODELS)}\n")
        return 1
    if aspect_ratio not in SUPPORTED_ASPECT_RATIOS:
        sys.stdout.write(f"不支持的宽高比: {aspect_ratio}，可选值: {', '.join(SUPPORTED_ASPECT_RATIOS)}\n")
        return 1

    from_wx_id = os.environ.get("ROBOT_FROM_WX_ID", "").strip()
    if not from_wx_id:
        sys.stdout.write("环境变量 ROBOT_FROM_WX_ID 未配置\n")
        return 1

    base_url = os.environ.get("IMAGEFREE_BASE_URL", "").strip() or DEFAULT_BASE_URL

    try:
        image_url = generate_image(base_url, prompt, model, aspect_ratio)
    except Exception as exc:
        sys.stdout.write(f"调用 imagefree 生成图片失败: {exc}\n")
        return 1

    client_port = os.environ.get("ROBOT_WECHAT_CLIENT_PORT", "").strip()
    if not client_port:
        sys.stdout.write("环境变量 ROBOT_WECHAT_CLIENT_PORT 未配置\n")
        return 1

    try:
        send_image_url(client_port, from_wx_id, image_url)
        sys.stdout.write("图片发送成功\n")
    except Exception as exc:
        sys.stdout.write(f"发送图片失败: {exc}\n")
        return 1

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc(file=sys.stdout)
        raise SystemExit(1)
