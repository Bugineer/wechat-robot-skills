---
name: text-to-image
description: "AI 文生图工具。当用户想通过文本描述生成图片时触发，调用 imagefree 开放绘图接口（无需 API Key），支持多种画幅和风格预设，生成后自动把图片发送给用户。"
triggers:
  keywords:
    - "文生图"
    - "AI绘图"
    - "AI画图"
    - "生成图片"
    - "画一张"
    - "画一个"
    - "画一幅"
    - "帮我画"
    - "给我画"
  regex:
    - "^画"
    - "生成.*(图片|图像|壁纸|头像|海报)"
    - "(画|绘).{0,20}(图片|图像|壁纸|头像|海报)"
  priority: 100
direct:
  script: scripts/text_to_image.py
  arg: prompt
  success_output: 图片发送成功
---

# Text To Image Skill

## 描述

这是一个 AI 文本生成图片技能，当用户想通过文本描述生成图像时触发。使用 imagefree 文生图能力完成绘图，无需配置 API Key。支持两种接口模式：

- **默认模式**：`https://imagefree.tingfengai.art`（自动完成 Cloudflare Turnstile 人机验证，`POST /v1/generate/async` 异步生成，脚本轮询任务结果，典型耗时 20~45 秒）
- **直连官方模式**：`https://imagefree.net`（配置 `IMAGEFREE_TURNSTILE_TOKEN` 后自动切换，`POST /api/generate` 获取 taskId，再轮询 `/api/generate/status?taskId=...` 获取图片地址）
- 支持画幅：`1:1` / `3:4` / `4:3` / `9:16` / `16:9`
- 支持风格预设：`default`（原样生成）/ `anime`（动漫）/ `realistic`（写实摄影）/ `watercolor`（水彩）/ `ink`（水墨）/ `cyberpunk`（赛博朋克）；官方模式下风格会作为提示词前缀注入，`default` 为原样提交
- 生成成功后，脚本会自动调用微信客户端接口把图片发送给用户，无需再做额外处理。
- 本技能脚本只依赖 Python 标准库，无需安装任何第三方依赖。

这个仓库里提供了可执行脚本 `scripts/text_to_image.py`，供宿主机器人直接调用。

## 触发条件

- 用户想画图、生成图片
- 用户说「画一张……」「生成一张……的图片」「帮我画……」
- 用户提到「文生图」「AI 绘图」「AI 画图」
- 用户描述了想要生成的图片内容

## 参数说明（JSON Schema）

调用脚本时，需要通过 shell 风格参数传入，参数结构如下：

```json
{
  "type": "object",
  "properties": {
    "prompt": {
      "type": "string",
      "description": "根据用户输入内容，提取出的画图提示词，原样保留，不要对提示词进行总结或修改。"
    },
    "model": {
      "type": "string",
      "description": "风格预设（可选）：default 默认无风格 / anime 动漫 / realistic 写实摄影 / watercolor 水彩 / ink 水墨 / cyberpunk 赛博朋克，默认 default。",
      "enum": ["default", "anime", "realistic", "watercolor", "ink", "cyberpunk"],
      "default": "default"
    },
    "aspect_ratio": {
      "type": "string",
      "description": "图片宽高比（可选）：1:1 / 3:4 / 4:3 / 9:16 / 16:9，默认 1:1。",
      "enum": ["1:1", "3:4", "4:3", "9:16", "16:9"],
      "default": "1:1"
    }
  },
  "required": ["prompt"],
  "additionalProperties": false
}
```

对应的命令行参数为：

- `--prompt <画图提示词>` 必填
- `--model <风格预设>` 可选，默认 `default`
- `--aspect_ratio <宽高比>` 可选，默认 `1:1`

## 执行步骤

1. 当用户想通过文本描述生成图像时触发该技能。
2. 从用户输入中提取 prompt（画图提示词），不对提示词做总结或修改；可选提取 model（风格）、aspect_ratio（宽高比）参数，并映射到上文的合法取值。
3. 通过 `execute_skill_script` 执行技能脚本，例如：

   ```bash
   python3 scripts/text_to_image.py --prompt '一只可爱的橘猫坐在窗台上' --model anime --aspect_ratio 1:1
   ```

4. 脚本调用 imagefree 接口生成图片，然后自动调用客户端接口 `POST http://127.0.0.1:{ROBOT_WECHAT_CLIENT_PORT}/api/v1/robot/message/send/image/url` 将图片发送给用户，成功时输出「图片发送成功」。

## 环境变量

- `ROBOT_FROM_WX_ID`：当前会话的发送对象，由机器人运行时注入，必填。
- `ROBOT_WECHAT_CLIENT_PORT`：微信客户端服务端口，由机器人运行时注入，必填。
- `IMAGEFREE_BASE_URL`：可选，imagefree 服务地址，默认 `https://imagefree.tingfengai.art`。
- `IMAGEFREE_TURNSTILE_TOKEN`：可选，直连官方 `https://imagefree.net` 时必填；Cloudflare Turnstile 人机验证 token（有效期约 5 分钟，需在调用前获取）。

## 回复要求

- 成功时，脚本输出「图片发送成功」，表示图片已通过客户端接口直接发送，无需 AI 智能体再做额外处理。
- 失败时，返回具体的失败信息（如生成超时、内容安全拦截、队列已满等），并告知用户稍后重试。
