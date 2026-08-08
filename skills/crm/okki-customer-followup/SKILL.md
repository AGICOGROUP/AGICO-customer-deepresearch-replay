---
name: "[Harvest-SubAgent] OKKI CRM客户跟进邮件生成"
description: 在OKKI CRM中搜索指定客户，分析历史沟通记录（特别是往来邮件），基于上下文生成英文跟进草稿并停留在编辑界面。适用于需要人工审核后发送的复杂跟进场景。
created_by: sub_agent
main_agent_spawn_note: This skill SKILL.md can be injected into a new sub-agent by passing it in sessions_spawn.required_skills.
sub_agent_type: browser
---
## Workflow
1. **定位客户详情页**：访问 `https://crm.xiaoman.cn/crm/customer/list`，搜索 `{customer_name}`。若列表页点击无效，直接构造详情页URL：`https://crm.xiaoman.cn/crm/customer/personal?company_id={company_id}` 并导航。
2. **提取沟通记录**：进入「历史动态」或「往来邮件」标签。由于页面采用JS动态渲染，优先使用 `browser_console` 执行 JS 查询（如 `document.body.innerText` 或特定类名选择器）批量提取邮件主题、日期及正文摘要，避免逐次点击展开的低效操作。
3. **分析关键卡点**：识别最近一次沟通的时间、未回复的客户询价、待确认报价或投诉问题。判断客户意向强度及当前沟通阶段（如：报价后沉默、样品寄送中）。
4. **撰写英文草稿**：根据分析结果起草邮件。要求：承接上次话题，语气专业，明确下一步行动（如询问反馈、提供新方案）。草稿需包含主题和正文。
5. **填入编辑界面**：点击详情页的「写邮件」按钮。若弹出联系人选择框，自动勾选主要联系人。将草稿填入收件人、主题及正文框。
6. **停留等待审核**：**严禁点击发送**。确认内容已填入后，保持浏览器停留在邮件编辑界面，等待用户手动检查与发送。

## Suggestions
- 若 `browser_snapshot` 无法获取完整邮件正文，直接使用 `browser_console` 提取 DOM 文本是更高效的替代方案。
- 在搜索客户时，若精确匹配失败，可尝试去除后缀（如 "Zambia"）进行模糊搜索。

## Fallback / Edge Cases
- **步骤1**：若点击列表项无反应，检查 URL 中的 `company_id` 参数并手动拼接导航。
- **步骤2**：若 JS 查询返回空值，尝试滚动页面触发懒加载后再次查询，或切换至「全部动态」视图。

## Pitfalls
- **步骤5**：点击「写邮件」后常弹出联系人选择对话框，需额外处理该弹窗而非直接进入编辑页。
- **步骤2**：OKKI CRM 的邮件列表通常默认折叠，直接截图或快照可能丢失正文细节，必须通过代码提取或逐个展开。
