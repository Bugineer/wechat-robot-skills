# wechat-robot-skills

微信机器人可用的 Skills 集合。

## text-to-image

AI 文生图技能：调用 imagefree 开放接口（无需 API Key）根据文本描述生成图片，支持多种画幅与风格预设，生成后自动发送给用户。

- 接口：`POST /v1/generate/async`（异步生成，脚本轮询任务结果）
- 画幅：`1:1` / `3:4` / `4:3` / `9:16` / `16:9`
- 风格：`default` / `anime` / `realistic` / `watercolor` / `ink` / `cyberpunk`
- 依赖：仅 Python 标准库，无需第三方包

### 用法

```bash
python3 scripts/text_to_image.py --prompt '一只可爱的橘猫坐在窗台上' --model anime --aspect_ratio 1:1
```

环境变量：

- `ROBOT_FROM_WX_ID`：当前会话的发送对象（由宿主机器人注入）
- `ROBOT_WECHAT_CLIENT_PORT`：微信客户端服务端口（由宿主机器人注入）
- `IMAGEFREE_BASE_URL`：可选，imagefree 服务地址，默认 `https://imagefree.tingfengai.art`

## send-emoji

自动发送微信表情技能：根据消息内容自动挑选合适的表情并发送，支持按名称、关键词自动匹配、随机三种方式。

- 触发：表情包 / 发个表情 / 来个表情 / 发表情 / 斗图
- 可用表情：`[开心]` `[生气]` `[无语]` `[爱心]` `[安慰]` `[厉害]` `[傻瓜]` `[嘲笑]` `[调皮]` `[打你]` `[禁止色色]`

### 用法

```bash
python3 scripts/send_emoji.py --hint '哈哈太搞笑了'   # 关键词自动匹配
python3 scripts/send_emoji.py --name '[开心]'         # 指定表情
python3 scripts/send_emoji.py --auto                  # 随机发送
```

环境变量：`ROBOT_FROM_WX_ID`（发送对象）、`ROBOT_WECHAT_CLIENT_PORT`（客户端端口），由宿主机器人注入。
