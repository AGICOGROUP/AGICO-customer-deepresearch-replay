---
name: "[Harvest-SubAgent] OKKI CRM 后台批量抓取沟通记录"
description: 针对 OKKI CRM 中 browser_console 执行长耗时异步脚本（如批量 API 请求）导致 20 秒超时的问题，采用注入后台脚本至 window
  变量并轮询读取结果的方案。适用于需要一次性获取大量邮件或 WhatsApp 详情的场景。
created_by: sub_agent
main_agent_spawn_note: This skill SKILL.md can be injected into a new sub-agent by passing it in sessions_spawn.required_skills.
sub_agent_type: browser
---
## Workflow
1. **定位客户详情页**：访问 `https://crm.xiaoman.cn/crm/customer/list`，搜索 `{customer_name}`。点击结果进入详情页，确认 URL 包含 `company_id`。
2. **注入后台抓取脚本**：编写 JS 脚本，在页面上下文中执行。脚本需将结果存入全局变量（如 `window.__fetchResult`），并设置完成标志（如 `window.__fetchDone = true`）。脚本内部应包含：
   - 从 Cookie 提取 `userId`，从 URL 提取 `company_id`。
   - 按半年分段调用 `/api/customerRead/trailList` 获取元数据列表。
   - 过滤非实质沟通（自动回复、已读回执等）。
   - 批量调用详情 API（邮件 `/api/mailRead/info`，WhatsApp `/api/customerContactRead/messageList`）。
   - 加入随机延迟以规避风控。
3. **启动脚本并等待**：使用 `browser_console` 执行该脚本（可通过 `scriptPath` 加载文件）。随后使用 `browser_wait` 等待预估时间（如 60-90 秒），或使用短间隔轮询。
4. **轮询检查结果**：通过 `browser_console` 执行简单表达式检查完成标志：`JSON.stringify({done: window.__fetchDone, error: window.__fetchError})`。若未完成则继续等待。
5. **提取最终结果**：当标志为 true 时，执行 `window.__fetchResult` 并将结果保存为文件（使用 `savePath` 参数）。
6. **后处理与验证**：若保存的文件为转义字符串格式，使用本地脚本（Node.js/Python）将其解析为标准 JSON 对象，并提取关键统计信息（如邮件数、失败数）进行验证。

## Suggestions
- 脚本中应包含完善的错误捕获，将单个条目的抓取失败记录在结果中，而不是中断整个流程。
- 轮询间隔建议设为 10-20 秒，避免频繁调用 console 影响页面性能。
- 对于超大结果集（>5MB），考虑分批次保存或仅保存摘要，防止浏览器内存溢出。

## Fallback / Edge Cases
- **步骤3**：若脚本注入后立即报错，检查是否因 CSP 策略限制。尝试将脚本内容直接作为字符串传入 `browser_console` 的 `expression` 参数，而非加载文件。
- **步骤4**：若长时间未完成且无错误，可能是网络请求被挂起。检查浏览器 Network 面板是否有 pending 请求，必要时刷新页面重试。

## Pitfalls
- **步骤2**：严禁在 `browser_console` 的 `expression` 中直接运行返回 Promise 的异步 IIFE，因为大多数浏览器自动化工具不会等待 Promise 结算，而是立即返回 `{}` 或超时。
- **步骤5**：`browser_console` 保存的大对象通常会序列化为转义字符串。直接读取文件内容会得到带引号的字符串，必须经过二次解析（如 `JSON.parse`）才能作为对象使用。
- **步骤2**：API 请求必须携带 `credentials: 'include'` 以复用当前登录态，否则所有接口将返回 401 未授权。
