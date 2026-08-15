---
name: send-emoji
description: "自动发送微信表情技能。当用户要求发表情、表情包、斗图时，根据消息内容自动挑选合适的表情并发送；AI 也可以在聊天氛围需要时主动发送表情活跃气氛。"
triggers:
  keywords:
    - "表情包"
    - "发个表情"
    - "来个表情"
    - "发表情"
    - "斗图"
  regex:
    - "^(来|发|上|整|甩).{0,10}(表情|表情包)"
    - "斗图"
  priority: 80
direct:
  script: scripts/send_emoji.py
  arg: hint
  success_output: 表情发送成功
---

# Send Emoji Skill

## 描述

这是一个向当前微信会话发送表情的技能，支持三种方式：

1. **按名称发送**：传入表情名称（如 `[开心]`），脚本查找对应的微信表情标识（Md5 / TotalLen）并调用客户端接口发送。
2. **关键词自动匹配**：传入用户消息文本，脚本根据消息中的情绪关键词自动挑选合适的表情。
3. **随机发送**：未匹配到任何关键词时，从可用表情中随机选一个发送。

技能脚本位于 `scripts/send_emoji.py`，内部维护了表情名称到微信表情标识（Md5 / TotalLen）的映射表和情绪关键词表，对 AI 模型完全透明——模型只需传入表情名称或消息文本，脚本自动完成匹配和发送。

表情映射表在脚本 `EMOJI_MAP` 中维护，关键词映射在 `KEYWORD_EMOJI` 中维护，新增表情或关键词直接在脚本中添加即可，无需修改 SKILL.md。

## 可用表情

| 名称 | 常见触发场景 |
| --- | --- |
| `[开心]` | 哈哈、开心、高兴、快乐、好笑 |
| `[生气]` | 生气、愤怒、火大、烦 |
| `[无语]` | 无语、晕、服了、尴尬、无奈 |
| `[爱心]` | 爱你、喜欢、亲亲、么么 |
| `[安慰]` | 哭、伤心、难过、委屈 |
| `[厉害]` | 厉害、牛、666、佩服 |
| `[傻瓜]` | 傻瓜、笨 |
| `[嘲笑]` | 嘲笑、嘲讽 |
| `[调皮]` | 调皮、坏笑、搞怪 |
| `[打你]` | 打你、揍 |
| `[禁止色色]` | 涩涩、开车 |

## 触发条件

- 用户说「发个表情」「来个表情包」「斗图」「上表情」等
- 用户消息中包含表情名称（如 `[开心]`）并要求发送
- Agent 根据上下文判断需要用表情回应时，从可用表情列表中选取合适的
- 用户要求发送某个具体表情

## 参数说明（JSON Schema）

调用脚本时，需要通过 shell 风格参数传入，参数结构如下：

```json
{
  "type": "object",
  "properties": {
    "name": {
      "type": "string",
      "description": "表情名称，如 [开心]、[生气]。必须是可用表情列表中的名称。"
    },
    "names": {
      "type": "array",
      "items": { "type": "string" },
      "description": "可选，多个表情名称数组。"
    },
    "hint": {
      "type": "string",
      "description": "可选，用户消息文本。脚本根据消息中的情绪关键词自动匹配表情；消息中包含 [xxx] 表情名称时优先使用。"
    },
    "auto": {
      "type": "boolean",
      "description": "可选，true 时随机发送一个表情。"
    }
  },
  "anyOf": [
    { "required": ["name"] },
    { "required": ["names"] },
    { "required": ["hint"] },
    { "required": ["auto"] }
  ],
  "additionalProperties": false
}
```

对应的命令行参数为：

- `--name <表情名称>` 可重复传入，如 `--name '[开心]'`
- `--names <JSON数组>` 一次传入多个表情名称
- `--hint <消息文本>` 根据消息内容自动匹配表情
- `--auto` 随机发送一个表情

```bash
python3 scripts/send_emoji.py --hint '哈哈太搞笑了'
python3 scripts/send_emoji.py --name '[开心]' --name '[爱心]'
python3 scripts/send_emoji.py --auto
```

## 执行步骤

1. 用户要求发表情/表情包时触发该技能（命中触发规则时直接执行，跳过 LLM 调用）。
2. 从用户输入中提取表情名称（`[xxx]`）或把消息文本作为 `hint` 传入；没有明确要求时可用 `--auto` 随机发送。
3. 通过 `execute_skill_script` 执行技能脚本，脚本自动匹配表情并调用客户端接口 `POST http://127.0.0.1:{ROBOT_WECHAT_CLIENT_PORT}/api/v1/robot/message/send/emoji` 发送，成功时输出「表情发送成功」。

## 环境变量

- `ROBOT_FROM_WX_ID`：当前会话的发送对象，由机器人运行时注入，必填。
- `ROBOT_WECHAT_CLIENT_PORT`：微信客户端服务端口，由机器人运行时注入，必填。

## 回复要求

- 成功时，脚本输出「表情发送成功」，表示表情已通过客户端接口直接发送，无需 AI 智能体再做额外处理。
- 失败时，返回具体的失败信息（如未知表情、环境变量缺失等）。
