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
IMAGEFREE_NET_URL = "https://imagefree.net"

SUPPORTED_ASPECT_RATIOS = ("1:1", "3:4", "4:3", "9:16", "16:9")
SUPPORTED_MODELS = ("default", "anime", "realistic", "watercolor", "ink", "cyberpunk")

# 官方 imagefree.net 没有独立的风格预设参数，风格由 prompt 描述决定；
# 为兼容原有 model 参数，把风格预设映射为注入 prompt 的风格描述前缀。
STYLE_PREFIX = {
    "anime": "anime style, anime illustration,",
    "realistic": "photorealistic, high detail, cinematic lighting,",
    "watercolor": "watercolor painting style, soft washes,",
    "ink": "traditional Chinese ink painting style, minimalist,",
    "cyberpunk": "cyberpunk style, neon lights, futuristic city,",
}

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


def _poll_imagefree_net_task(task_id: str, timeout: int = POLL_TIMEOUT_SECONDS) -> str:
    """轮询 imagefree.net 官方接口的任务状态，返回图片 URL。"""
    deadline = time.monotonic() + timeout
    status_url = f"{_imagefree_net_url()}/api/generate/status?taskId={task_id}"
    while time.monotonic() < deadline:
        try:
            status, _, raw = _http_request(status_url, "GET", timeout=REQUEST_TIMEOUT_SECONDS)
        except Exception:
            time.sleep(POLL_INTERVAL_SECONDS)
            continue
        try:
            data = _parse_json(raw)
        except Exception:
            time.sleep(POLL_INTERVAL_SECONDS)
            continue
        if status != 200:
            time.sleep(POLL_INTERVAL_SECONDS)
            continue
        if data.get("error"):
            raise RuntimeError(f"imagefree.net 生成失败: {data['error']}")
        task_status = data.get("status", "")
        if task_status == "completed":
            image_url = data.get("image") or ""
            if not image_url:
                raise RuntimeError("imagefree.net 任务完成但未返回图片地址")
            return image_url
        if task_status == "failed":
            raise RuntimeError("imagefree.net 生成失败")
        time.sleep(POLL_INTERVAL_SECONDS)
    raise RuntimeError("imagefree.net 生成超时，请稍后重试")


def _generate_imagefree_net(prompt: str, model: str, aspect_ratio: str, turnstile_token: str) -> str:
    """直连 imagefree.net 官方接口：POST /api/generate -> taskId，再轮询 /api/generate/status。"""
    if not turnstile_token.strip():
        raise RuntimeError("直连 imagefree.net 需要配置环境变量 IMAGEFREE_TURNSTILE_TOKEN（Cloudflare Turnstile 人机验证 token）")

    style_prefix = STYLE_PREFIX.get(model, "")
    if style_prefix:
        prompt = f"{style_prefix} {prompt}"

    body = {
        "prompt": prompt,
        "aspect_ratio": aspect_ratio,
        "turnstile_token": turnstile_token.strip(),
    }
    status, _, raw = _http_request(
        f"{_imagefree_net_url()}/api/generate", "POST", body, timeout=REQUEST_TIMEOUT_SECONDS
    )
    if status != 200:
        raise RuntimeError(f"imagefree.net 接口异常（HTTP {status}）: {raw.decode('utf-8', 'replace')}")
    data = _parse_json(raw)
    if data.get("error"):
        raise RuntimeError(f"imagefree.net 生成失败: {data['error']}")
    task_id = data.get("taskId") or ""
    if not task_id:
        raise RuntimeError("imagefree.net 未返回 taskId")
    return _poll_imagefree_net_task(task_id)


def _imagefree_net_url() -> str:
    """官方 imagefree.net 地址，支持通过 IMAGEFREE_NET_URL 覆盖（用于测试/代理）。"""
    return os.environ.get("IMAGEFREE_NET_URL", "").strip() or IMAGEFREE_NET_URL


def generate_image(base_url: str, prompt: str, model: str, aspect_ratio: str,
                   turnstile_token: str = "") -> str:
    """生成图片并返回图片 URL。

    - 配置了 IMAGEFREE_TURNSTILE_TOKEN 时，直连 imagefree.net 官方接口；
    - 否则使用 imagefree.tingfengai.art 包装接口（自动完成 Cloudflare Turnstile 验证）。
    """
    if turnstile_token.strip():
        return _generate_imagefree_net(prompt, model, aspect_ratio, turnstile_token)

    # 调用 imagefree.tingfengai.art /v1/generate/async 异步生成，轮询任务结果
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
        turnstile_token = os.environ.get("IMAGEFREE_TURNSTILE_TOKEN", "").strip()
        image_url = generate_image(base_url, prompt, model, aspect_ratio, turnstile_token)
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
