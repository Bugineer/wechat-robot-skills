# wechat-robot-skills

微信机器人可用的 Skills 集合。

## text-to-image

AI 文生图技能：使用 imagefree 文生图能力根据文本描述生成图片，支持多种画幅与风格预设，生成后自动发送给用户。无需 API Key，支持两种接口模式：

- 默认模式：`https://imagefree.tingfengai.art`（自动完成 Cloudflare Turnstile 人机验证，`POST /v1/generate/async` 异步生成并轮询结果）
- 直连官方模式：`https://imagefree.net`（设置 `IMAGEFREE_TURNSTILE_TOKEN` 后自动切换，`POST /api/generate` 获取 taskId，再轮询 `/api/generate/status` 获取图片地址）

- 画幅：`1:1` / `3:4` / `4:3` / `9:16` / `16:9`
- 风格：`default` / `anime` / `realistic` / `watercolor` / `ink` / `cyberpunk`（官方模式下作为提示词前缀注入）
- 依赖：仅 Python 标准库，无需第三方包

### 用法

```bash
python3 scripts/text_to_image.py --prompt '一只可爱的橘猫坐在窗台上' --model anime --aspect_ratio 1:1
```

环境变量：

- `ROBOT_FROM_WX_ID`：当前会话的发送对象（由宿主机器人注入）
- `ROBOT_WECHAT_CLIENT_PORT`：微信客户端服务端口（由宿主机器人注入）
- `IMAGEFREE_BASE_URL`：可选，默认模式服务地址，默认 `https://imagefree.tingfengai.art`
- `IMAGEFREE_TURNSTILE_TOKEN`：可选，直连官方 `https://imagefree.net` 时必填（Cloudflare Turnstile 人机验证 token，有效期约 5 分钟）
