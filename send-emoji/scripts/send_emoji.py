#!/usr/bin/env python3
"""发送微信表情技能：支持按名称、按消息关键词自动匹配、随机三种方式。

通过微信客户端接口发送内置表情（Md5 / TotalLen 协议），仅依赖 Python 标准库。
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import urllib.error
import urllib.request

# Skill 运行环境通过 stdout 消费脚本输出，因此把错误输出也重定向到 stdout
sys.stderr = sys.stdout

# ============================================================
# 表情映射表 —— 名称 -> 微信表情标识（Md5 / TotalLen）
# 新增表情直接在 EMOJI_MAP 中添加即可
# ============================================================
EMOJI_MAP: dict[str, dict[str, object]] = {
    "[调皮]": {"Md5": "da56c104712858765ff6edb61083c4ab", "TotalLen": 10250946},
    "[无语]": {"Md5": "8690c66ab09a767cb5f7c7818c0a517f", "TotalLen": 26296},
    "[爱心]": {"Md5": "1b44ec167ccb38d8260a57bccaa516e5", "TotalLen": 8337713},
    "[安慰]": {"Md5": "ad2f9eb42093bf73190cef07d8958e6b", "TotalLen": 418037},
    "[嘲笑]": {"Md5": "16644536f3300a81d96f712a399ff92e", "TotalLen": 205506},
    "[傻瓜]": {"Md5": "45484d7b1133b16e68285943a6dc1ba3", "TotalLen": 74925},
    "[厉害]": {"Md5": "de4fb8aff77f474746efa3e7a6d638dc", "TotalLen": 57770},
    "[生气]": {"Md5": "b74fc587508b4b1ce13009ed73585f44", "TotalLen": 59990},
    "[开心]": {"Md5": "4aae9dbe27651859ed526bcaad5f1f34", "TotalLen": 19788},
    "[禁止色色]": {"Md5": "d4509efdb82cf39c9c5eabc67c7b03e1", "TotalLen": 7739250},
    "[打你]": {"Md5": "b7f19049a1e3f5814c976fb43934fd04", "TotalLen": 2093382},
}

# ============================================================
# 情绪关键词 -> 表情名称（按顺序匹配，命中第一个即返回）
# 新增关键词直接在 KEYWORD_EMOJI 中添加即可
# ============================================================
KEYWORD_EMOJI: list[tuple[list[str], str]] = [
    (["哈哈", "开心", "高兴", "快乐", "好笑", "笑死", "太棒", "nice"], "[开心]"),
    (["生气", "愤怒", "气死", "火大", "烦死", "气人"], "[生气]"),
    (["无语", "晕", "服了", "尴尬", "无奈", "离谱"], "[无语]"),
    (["爱你", "喜欢", "亲亲", "么么", "爱死"], "[爱心]"),
    (["哭", "伤心", "难过", "委屈", "呜呜", "泪"], "[安慰]"),
    (["厉害", "牛", "666", "佩服", "强啊", "优秀"], "[厉害]"),
    (["傻瓜", "笨蛋", "笨"], "[傻瓜]"),
    (["嘲笑", "嘲讽", "笑你"], "[嘲笑]"),
    (["调皮", "坏笑", "搞怪", "嘿嘿", "嘻嘻"], "[调皮]"),
    (["打你", "揍你", "锤你"], "[打你]"),
    (["涩涩", "开车", "好色"], "[禁止色色]"),
]


def _http_post_json(url: str, body: dict, timeout: int = 300) -> dict:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8")
            if not text.strip():
                return {}
            return json.loads(text)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"接口返回 HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')}")


def _expand_json_array_values(values: list[str], label: str) -> list[str]:
    expanded: list[str] = []
    for value in values:
        stripped = value.strip()
        if not stripped:
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError:
                # 不是合法 JSON（例如 [开心]），当作普通名称
                expanded.append(stripped)
                continue
            if not isinstance(parsed, list):
                raise ValueError(f"{label} 必须是字符串数组")
            for item in parsed:
                if not isinstance(item, str):
                    raise ValueError(f"{label} 必须是字符串数组")
                if item.strip():
                    expanded.append(item.strip())
            continue
        expanded.append(stripped)
    return expanded


def _parse_cli_params(argv: list[str]) -> dict[str, object]:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--name", action="append", default=[])
    parser.add_argument("--names", action="append", default=[])
    parser.add_argument("--hint", default="")
    parser.add_argument("--auto", action="store_true", default=False)

    namespace, unknown = parser.parse_known_args(argv)
    if unknown:
        raise ValueError(f"存在不支持的参数: {' '.join(unknown)}")

    names = _expand_json_array_values(namespace.name + namespace.names, "names")
    deduped: list[str] = []
    seen = set()
    for name in names:
        if name not in seen:
            seen.add(name)
            deduped.append(name)

    return {
        "names": deduped,
        "hint": namespace.hint,
        "auto": namespace.auto,
    }


def _extract_named_emojis(text: str) -> list[str]:
    """从消息文本中提取 [xxx] 形式的、存在于 EMOJI_MAP 的表情名称。"""
    found: list[str] = []
    for match in re.findall(r"\[[^\[\]]+\]", text):
        if match in EMOJI_MAP and match not in found:
            found.append(match)
    return found


def _match_by_keyword(text: str) -> str | None:
    """根据消息中的情绪关键词匹配表情名称。"""
    lowered = text.lower()
    for keywords, emoji_name in KEYWORD_EMOJI:
        for keyword in keywords:
            if keyword.lower() in lowered:
                return emoji_name
    return None


def _lookup_emoji(name: str) -> dict[str, object]:
    """在 EMOJI_MAP 中查找表情，未找到抛出 ValueError。"""
    if name not in EMOJI_MAP:
        available = ", ".join(EMOJI_MAP.keys())
        raise ValueError(f"未知表情: {name}，可用表情: {available}")
    return EMOJI_MAP[name]


def _send_emoji(client_port: str, to_wxid: str, md5: str, total_len: int) -> None:
    send_url = f"http://127.0.0.1:{client_port}/api/v1/robot/message/send/emoji"
    _http_post_json(send_url, {"to_wxid": to_wxid, "Md5": md5, "TotalLen": total_len})


def main() -> int:
    if len(sys.argv) < 2:
        sys.stdout.write("缺少参数（需要 --name / --names / --hint / --auto）\n")
        return 1

    try:
        params = _parse_cli_params(sys.argv[1:])
    except (ValueError, json.JSONDecodeError) as exc:
        sys.stdout.write(f"参数格式错误: {exc}\n")
        return 1

    names: list[str] = list(params["names"])  # type: ignore[arg-type]
    hint = str(params.get("hint") or "").strip()
    auto = bool(params.get("auto"))

    # 1) 显式名称
    # 2) hint 中的 [xxx] 表情名称
    # 3) hint 关键词匹配
    # 4) 随机
    if not names and hint:
        names = _extract_named_emojis(hint)
    if not names and hint:
        matched = _match_by_keyword(hint)
        if matched:
            names = [matched]
    if not names:
        if not auto and not hint:
            sys.stdout.write("缺少表情选择依据（请提供 --name / --names / --hint / --auto）\n")
            return 1
        names = [random.choice(list(EMOJI_MAP.keys()))]

    emojis: list[dict[str, object]] = []
    try:
        for name in names:
            emojis.append(_lookup_emoji(name))
    except ValueError as exc:
        sys.stdout.write(f"{exc}\n")
        return 1

    client_port = os.environ.get("ROBOT_WECHAT_CLIENT_PORT", "").strip()
    if not client_port:
        sys.stdout.write("环境变量 ROBOT_WECHAT_CLIENT_PORT 未配置\n")
        return 1
    to_wxid = os.environ.get("ROBOT_FROM_WX_ID", "").strip()
    if not to_wxid:
        sys.stdout.write("环境变量 ROBOT_FROM_WX_ID 未配置\n")
        return 1

    try:
        for emoji in emojis:
            _send_emoji(client_port, to_wxid, str(emoji["Md5"]), int(emoji["TotalLen"]))
        sys.stdout.write("表情发送成功\n")
        return 0
    except Exception as exc:
        sys.stdout.write(f"表情发送失败: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
