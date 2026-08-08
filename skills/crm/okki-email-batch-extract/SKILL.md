---
name: "[Harvest-SubAgent] OKKI CRM邮件批量提取"
description: 在OKKI CRM客户详情页中，通过直接调用内部API批量获取往来邮件的完整正文、元数据及附件信息。适用于需要高效导出大量邮件内容而避免逐页点击的场景。
created_by: sub_agent
main_agent_spawn_note: This skill SKILL.md can be injected into a new sub-agent by passing it in sessions_spawn.required_skills.
sub_agent_type: browser
---
## Workflow
1. **定位客户与列表**：访问 `https://crm.xiaoman.cn/crm/customer/personal?company_id={company_id}`。确保进入「动态」标签并选中「往来邮件」。若需特定年份，展开对应分组。
2. **探测API端点**：在浏览器控制台执行 JS 探测，确认当前会话的 `user_id` 及 `company_id`。验证 `/api/customerRead/trailList` 接口是否可用，该接口用于获取邮件列表元数据（含 `mail_id`）。
3. **批量获取元数据**：构造分页请求获取最近 `{count}` 封邮件的 ID 列表。注意处理分页参数 `pageSize`（通常为20）和 `pageNo`。从返回的 JSON 中提取所有 `mail_id`。
4. **并行抓取正文**：针对每个 `mail_id`，调用 `/api/mailRead/info?mail_id={id}&user_id={uid}&skip_view_privilege=1`。此接口直接返回包含完整 HTML 正文、发件人、收件人、主题及时间的结构化数据，无需打开详情弹窗。
5. **数据清洗与输出**：将 API 返回的原始数据解析为结构化格式（如 Markdown 或 JSON）。过滤系统自动生成的“已读回执”等非业务邮件，保留实质性沟通内容。
6. **状态恢复**：若操作过程中打开了详情抽屉，发送 `Escape` 键关闭，确保页面回到初始列表状态。

## Suggestions
- 使用浏览器内同步 XHR (`XMLHttpRequest`) 而非 `fetch`，以避免异步等待导致的脚本执行复杂化。
- 在提取正文时，注意 API 返回的 `content` 字段可能包含完整的 HTML 标签，可根据需求选择保留或转换为纯文本。
- 若遇到跨域或权限限制，确保在当前 CRM 标签页的上下文中执行 JS 脚本，以继承现有的认证 Cookie。

## Fallback / Edge Cases
- **步骤2**：若 `trailList` 接口返回空或报错，尝试检查 URL 中的 `company_id` 是否正确，或确认当前用户是否有查看该客户邮件的权限。
- **步骤4**：若单个邮件详情接口失败，检查 `mail_id` 是否有效。部分旧邮件可能归档至不同存储，需尝试不带 `skip_view_privilege` 参数的请求。

## Pitfalls
- **步骤3**：不要依赖前端 DOM 元素提取正文，因为邮件列表通常只显示摘要。必须通过 API 获取完整内容。
- **步骤4**：`user_id` 是必填参数，可通过 `window.__INITIAL_STATE__` 或类似全局变量获取，硬编码会导致其他账号下失效。
