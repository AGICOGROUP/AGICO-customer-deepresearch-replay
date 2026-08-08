---
name: "[Harvest-SubAgent] OKKI CRM客户沟通记录抓取"
description: 在浏览器控制台通过同步XHR批量抓取指定客户的邮件和WhatsApp沟通记录。解决stat_info=1遗漏WhatsApp记录的陷阱，处理WhatsApp消息分页抓取（pageSize限制），并包含会话去重与多媒体解析逻辑。
created_by: sub_agent
main_agent_spawn_note: This skill SKILL.md can be injected into a new sub-agent by passing it in sessions_spawn.required_skills.
sub_agent_type: browser
---
## Preconditions
- 已登录 OKKI CRM 并在目标客户详情页（URL含 `company_id`）。
- 浏览器控制台（Console）可执行 JavaScript。

## Workflow
1. **准备环境与参数**：从 Cookie 中提取 `userId`，从 URL 中提取 `company_id`。定义同步 XHR 辅助函数 `syncGet(url)`，设置 `async: false` 和 `withCredentials: true` 以确保请求阻塞执行并携带登录态。
2. **双源抓取元数据**：由于 UI 动态加载机制，需分别调用 `stat_info=0`（主要获取邮件）和 `stat_info=1&scene=drawer`（主要获取 WhatsApp/聊天）的 `/api/customerRead/trailList` 接口。按半年分段循环请求，合并两源结果。
3. **过滤与去重**：
   - 过滤噪音：排除 module 非 2（邮件）或 15（WhatsApp）的记录；排除主题为 "Read:", "Recall:" 或含自动回复关键词的邮件。
   - WhatsApp 去重：若多条 trail 记录的 `refer_id` 或 `user_contact_id` 相同，仅保留最新的一条作为会话入口，避免重复抓取同一对话。
4. **批量抓取详情**：遍历过滤后的列表。对邮件调用 `/api/mailRead/info` 获取正文；对 WhatsApp 调用 `/api/customerContactRead/messageList`。**注意**：该接口默认 `pageSize=100`，若 `total > 100` 需循环分页抓取所有消息，避免数据截断。
5. **输出结构化结果**：将抓取结果组装为 JSON，包含日期、渠道、方向、正文及统计信息。通过 `JSON.stringify` 返回结果，并建议保存到本地文件。

## Suggestions
- 若单次请求返回数据量过大，可增加 `pageSize` 参数或增加分页循环次数。
- 建议在脚本开头加入 `try-catch` 包裹整个流程，防止单条记录解析失败导致脚本中断。

## Fallback / Edge Cases
- **步骤2**：若 `stat_info=1` 返回空，检查是否该客户仅有邮件往来；若 `stat_info=0` 返回空，检查是否仅有聊天记录。
- **步骤4**：若 WhatsApp 消息体返回 `[object Object]`，说明存在非文本内容，需检查 `data` 结构中的 `media` 或 `link` 字段进行二次解析。

## Pitfalls
- **步骤1**：严禁使用 `async/await` 或 `fetch`，因为浏览器自动化环境的 `evaluate` 通常不等待 Promise 结算，会导致返回空值。必须使用同步 `XMLHttpRequest`。
- **步骤2**：仅使用 `stat_info=0` 会遗漏 WhatsApp 记录，仅使用 `stat_info=1` 会遗漏部分邮件，必须合并两源数据。
- **步骤4**：WhatsApp 消息接口有 pageSize 限制（通常100条），若不进行分页循环，长对话会被截断，导致数据不完整。
