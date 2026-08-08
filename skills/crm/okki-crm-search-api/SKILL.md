---
name: "[Harvest-SubAgent] OKKI CRM 客户搜索 API 调用"
description: 通过浏览器控制台直接调用 OKKI CRM 内部搜索接口获取客户列表。解决异步 fetch 结果被吞、需使用同步 XHR 以及必须携带特定 form-urlencoded 参数的问题。适用于需要快速精准获取
  company_id 或验证客户存在的场景。
created_by: sub_agent
main_agent_spawn_note: This skill SKILL.md can be injected into a new sub-agent by passing it in sessions_spawn.required_skills.
sub_agent_type: browser
---
## Workflow
1. **注入拦截器并触发搜索**：在 CRM 标签页执行 JS，拦截 `XMLHttpRequest.prototype.send` 以捕获请求体格式。随后在 UI 搜索框输入 `{keyword}` 并回车，从拦截日志中确认实际发送的 URL（通常为 `/api/customerV3Read/companyList`）和参数结构（如 `keyword`, `canReuse`, `swarm_id` 等）。
2. **构造同步 XHR 请求**：由于页面环境可能屏蔽异步 `fetch` 的返回结果，必须使用同步 `XMLHttpRequest`。构造 POST 请求，URL 为上一步确认的端点，Header 设置 `Content-Type: application/x-www-form-urlencoded`，Body 为 URLSearchParams 格式的字符串。
3. **执行并解析响应**：在 `browser_console` 中执行该同步 XHR 代码块。解析返回的 JSON 数据，提取 `data.list` 中的客户名称、`company_id` 及匹配度信息。若返回为空，检查是否缺少必填参数（如 `swarm_id` 或 `show_all`）。
4. **返回结果**：输出找到的第一个匹配客户的名称和 ID。若未找到，建议尝试去除特殊字符或使用模糊关键词重试。

## Suggestions
- 优先使用同步 XHR (`async: false`)，因为大多数自动化控制台的 `evaluate` 不会等待异步 Promise 结算，导致返回空对象。
- 如果不确定具体参数，先通过 UI 操作一次搜索并拦截网络请求，复制其完整的 Request Payload 作为模板。
- 对于包含特殊字符的关键词，确保在 `URLSearchParams` 中进行正确编码。

## Fallback / Edge Cases
- **步骤1**：若拦截器未捕获到请求，检查是否触发了防抖延迟。可在输入后增加 1-2 秒等待再查看日志。
- **步骤3**：若同步 XHR 导致页面卡顿或报错，尝试将 `async` 设为 `true` 并结合 `setTimeout` 轮询全局变量来获取结果，但这会增加复杂度。

## Pitfalls
- **步骤2**：严禁使用 `fetch` API 进行此类内部接口调用，除非已验证当前页面上下文支持异步返回。经验证，OKKI CRM 环境下 `fetch` 常返回空对象 `{}`。
- **步骤2**：请求头必须严格设置为 `application/x-www-form-urlencoded`，使用 `application/json` 会导致后端解析失败并返回空数据。
- **步骤1**：不同版本的 OKKI CRM 可能使用不同的 API 端点（如 `customerRead/search` vs `customerV3Read/companyList`），必须以实际拦截到的请求为准，不可硬编码。
