# Feishu Group Monitor

在 Windows 上按群和发言人归档飞书消息。支持定时轮询、历史时间段筛选、图片下载、关键词高亮和本地看板。使用当前用户身份，默认只读。一次配置一个群，可指定一人或多人。

## 1. 安装

准备 Python 3.10+、[官方 Lark CLI](https://github.com/larksuite/cli) 和有权访问目标群的飞书账号。开发参考版本为 CLI 1.0.101。将 lark-cli.exe 放入 PATH。以下命令在项目根目录的 PowerShell 执行。

```powershell
python -m pip install -r requirements.txt
lark-cli --version
Copy-Item settings.example.json settings.json
```

仅首次复制配置。示例没有真实 ID。也可将 CLI 放在 official-cli/lark-cli.exe，此时下文的 lark-cli 命令相应改为 .\official-cli\lark-cli.exe。

## 2. 飞书应用和权限

在[飞书开发者后台](https://open.feishu.cn/app)创建企业自建应用，按 CLI 官方配置指引完成用户登录设置。在「权限管理」中选用户身份权限，按需申请、创建版本并发布，按组织要求完成审批。应用可用范围要覆盖登录用户。应用获批后还要由用户授权。程序固定使用 feishu-monitor 配置和 user 身份。无需在本项目配置机器人 Webhook 或事件订阅。

| 使用场景 | 用户权限 | 用途 |
| --- | --- | --- |
| 基础必选 | `im:chat:read` | 查询群信息，也用于读取群通知偏好 |
| 基础必选 | `im:message:readonly` | 读取消息和消息资源 |
| 基础必选 | `im:message.group_msg:get_as_user` | 以本人身份读取可访问的群消息 |
| 按昵称绑定或手动列成员 | `im:chat.members:read` | 获取成员和 Open ID，已知 ID 可省略 |
| 全天免打扰联动 | `im:chat.user_setting:write` | 修改本人在目标群的普通消息通知，默认关闭 |
| 长时间运行可选 | `offline_access` | 允许 CLI 在授权有效期内刷新用户令牌 |

表中基础项是本程序启动时检查的权限组合。图片使用 CLI 的消息资源下载接口，程序不要求额外的上传权限。实际可见历史、可下载资源仍受租户、群及消息本身的限制。无需发送、撤回消息或管理群成员的权限。程序检查缺少的权限，不会撤销已有授权。建议使用专用应用。

参考 [获取历史消息](https://open.feishu.cn/document/server-docs/im-v1/message/list) · [获取消息资源](https://open.feishu.cn/document/server-docs/im-v1/message-resource/get)。可用 `lark-cli schema im.chat.user_setting.batch_update` 核对当前版本的通知接口。

### 登录

```powershell
lark-cli config init --name feishu-monitor
lark-cli auth login --profile feishu-monitor --scope "im:chat:read im:message:readonly im:message.group_msg:get_as_user"
lark-cli auth status --profile feishu-monitor --verify --json
```

按提示输入应用信息。增加功能时在同一个 scope 字符串里追加上表对应权限，以空格分隔，重新授权。不要把 Secret、令牌或登录输出放进仓库。

## 3. 确认群和用户

```powershell
lark-cli im +chat-list --as user --profile feishu-monitor --page-size 50
lark-cli im +chat-members-list --as user --profile feishu-monitor --chat-id oc_REPLACE --member-types user --page-size 100
```

第二条需成员读取权限。把 oc_REPLACE 换成第一条查到的群 ID。分页时用返回的 page_token 续查（追加 --page-token）。从 users 中获取 member_id。也可在有权访问的群消息中核对 sender.id，确认类型为 open_id。请使用同一个应用下的 ID。

编辑本地 settings.json，单人示例如下，替换两个占位符并保留示例中其余字段。

```json
{
  "chat_name": "项目讨论群",
  "chat_id": "oc_REPLACE",
  "sender_names": ["负责人"],
  "sender_open_ids": ["ou_REPLACE"]
}
```

- chat_name 和已绑定的 sender_names 只作显示。实际按 chat_id 和 sender_open_ids 精确筛选。多人时两个数组按相同顺序填写，名字不能重复。换群时重新核对所有 ID。
- 仅知道姓名时，把 sender_open_ids 改为 []，在 sender_names 填写成员列表中的完整姓名，执行 `python monitor.py bind`。匹配唯一时将 ID 写回配置。重名、未找到或成员列表被截断会停止。群内昵称可能不同于成员列表姓名。
- keywords 是高亮词数组，[] 关闭高亮。download_images 设为 true 才下载目标消息里的图片，不截取桌面。
- daily_window 默认 ["06:00","09:00"]，北京时间，含起点不含终点。支持跨午夜。last_complete_days 默认 3，不含今天。自定义日期可同时填写 start_date 和 end_date，格式 YYYY-MM-DD，含结束日。改配置后重新启动。

## 4. 使用

```powershell
python monitor.py history
python monitor.py history --days 3 --hours 00:00 24:00 --text
python monitor.py watch
python monitor.py watch --sender "负责人" --hours 06:00 09:00
```

每次选一条。history 默认按配置的日期和时段查询，--days 会覆盖日期。watch 默认全天，启动回看两小时，每次成功后等待 poll_seconds 秒（默认 15，范围 5–3600），重叠查询并按消息 ID 去重。新消息触发 Windows 提示音。轮询会有延迟，长时间停机后请用 history 补查。只处理文字、富文本及图片，不保证同步消息编辑或撤回。

双击 start-watch.cmd 或 stop-watch.cmd 启停，前台可按 Ctrl+C。双击 [reports/index.html](reports/index.html) 查看、搜索、放大图片。关闭网页不停止采集。看板显示本次启动记录和最近一次历史查询。长期归档在 messages.sqlite3 的 archive 表，图片在 reports/images，另有 HTML、JS 和 TXT。切换配置不会清空旧数据。

### 可选的普通消息免打扰

仅全天 watch 支持。先确认群原本开启普通通知，再将 link_notifications 设为 true 并授予上表写权限。首次成功后独立守护进程静音该群普通消息，保留 @所有人 设置。监测退出或心跳超时（75 秒与轮询间隔三倍取较大值）会开启普通通知并回查。原本静音的群也会被开启，请谨慎启用。通知偏好可能同步到其他设备。

断网时恢复会重试。断电或两个进程同时退出时无法立即恢复。重新联网并确认监测停止后，运行 `python notify_guard.py recover` 或在飞书手动取消免打扰。查看 notifications.log 确认结果。存在待恢复记录时请勿切换 CLI 身份。

## 5. 隐私和开发

群历史接口会返回指定时间内其他成员的消息，程序在本机筛选后只归档目标用户。仅在获得相应授权时使用。配置、控制台输出、数据库、图片及报表可能含敏感信息，均为本地明文。不要公开 reports 目录或把运行目录整体上传。仓库采用文件白名单，新增源码时同步调整 .gitignore。

离线测试用 `python -B -m unittest -v`。client.py 封装 CLI，controller.py 处理时间窗口，messages.py 规范化消息，monitor.py 负责查询、归档及看板，notify_guard.py 负责通知恢复。
