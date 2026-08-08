---
name: okki-crm-email-reader
description: |
  从OKKI CRM中高效批量读取指定客户的最近30封往来邮件完整正文。
  当用户要求"查看客户邮件"、"读取邮件内容"、"分析邮件沟通"、"邮件复盘"、"撰写跟进邮件前准备"时触发。
  核心策略：点开一封邮件发现API接口 → 浏览器console批量XHR抓取 → 杜绝逐封点击的低效做法。
  仅负责数据获取，不包含后续的邮件分析与草稿撰写。
compatibility: browser (required), okki-crm (context)
---

# OKKI CRM 邮件批量读取

从 OKKI CRM 中高效抓取指定客户最近 30 封往来邮件的完整正文，为后续分析和跟进提供数据基础。

## 核心原则

**绝不逐封点击。** 20+ 封邮件如果逐封点击展开，耗时长且容易出错。正确做法：先点开**一封**邮件观察页面数据流，找到 API 接口后批量抓取。

**已读回执不是邮件。** OKKI 中的"Read: xxx"是系统自动生成的已读回执（"Your message was read on..."），它们是真实邮件的附属品。报告中应区分"实质业务邮件"和"已读回执"。

## 工作流程

### Phase 1: 进入客户详情页的历史动态

```
browser_navigate → https://crm.xiaoman.cn/crm/customer/personal?company_id={customer_company_id}
```

- `company_id` 来源：客户列表页URL参数，或通过okki-crm-data-query获取。
- 页面加载后 `browser_snapshot` 确认在客户详情页。
- 点击「动态」标签 → 筛选「往来邮件」→ 展开年份分组。

### Phase 2: 点开一封邮件观察数据结构

- 在邮件列表中，**只点击一封**邮件的主题（即邮件列表中显示的主题文字链接）。
- 这会在页面右侧打开 `mail-previewer-drawer` 抽屉面板，其中包含完整邮件正文。
- `browser_wait 2秒` 等面板加载，然后 `browser_screenshot` 确认。

### Phase 3: 发现 API 接口

打开浏览器 DevTools 的 Network 标签或用 `browser_console evaluate` 探测：

**邮件列表 API：**
```
/api/customerRead/trailList?company_id={id}&pageSize=30&pageNum=1
```

**邮件详情 API（每封邮件的完整正文）：**
```
/api/mailRead/info?mail_id={mail_id}&user_id={user_id}&skip_view_privilege=1
```

- `mail_id` 来自 trailList 返回的每条记录的 `id` 字段。
- `user_id` 可在页面全局变量中找到（如 `window.__USER_ID__` 或 trailList 响应中），也可以用 evaluate 探测：`document.cookie` 或 `window.__INITIAL_STATE__`。

### Phase 4: 批量抓取（核心步骤）

**方法：通过 browser_console evaluate 发起同步 XHR 请求**

不要逐封发起网络请求，而是在一个 evaluate 调用中批量处理：

```javascript
// Step 1: 获取邮件列表
const listResp = await fetch('/api/customerRead/trailList?company_id={id}&pageSize=30&pageNum=1', {credentials:'include'});
const listData = await listResp.json();
const emails = listData.data.list || listData.data || [];

// Step 2: 对每封邮件获取详情
const results = [];
for (const email of emails.slice(0, 30)) {
  const detailResp = await fetch(`/api/mailRead/info?mail_id=${email.id}&user_id={uid}&skip_view_privilege=1`, {credentials:'include'});
  const detail = await detailResp.json();
  results.push({
    id: email.id,
    date: email.gmtCreate || email.sendTime,
    direction: email.direction, // 'send' | 'receive'
    from: email.fromAddr,
    to: email.toAddr,
    cc: email.ccAddr,
    subject: email.subject,
    body: detail.data?.content || detail.data?.body || '',
    attachments: detail.data?.attachment || [],
    isReadReceipt: email.subject?.startsWith('Read:'),
    readCount: email.readCount,
    lastReadTime: email.lastReadTime
  });
}
JSON.stringify(results);
```

**关键点：**
- `credentials: 'include'` 确保携带浏览器登录态 Cookie。
- 先用 `browser_console evaluate` 探测 `user_id`：搜索 `window` 上的数字ID或从页面HTML中提取。
- 如果 `trailList` 返回分页信息，确认是否需要翻页（`pageNum=2,3`）才能凑够30封。

### Phase 5: 整理输出

将抓取结果按以下结构组织：

```
# {客户名} — 最近30封邮件完整内容

## 邮件 #N — {日期} | {方向} | {主题摘要}
**发件人:** {name} <{email}>
**收件人:** {email(s)}
**抄送:** {email(s)}（如有）
**状态:** 共打开{N}次，最近：{时间}（如有）

**正文:**
> {完整正文，每行以 > 开头}

---

（重复30封）
```

**必须在报告中标注：**
- 每封邮件的方向（发送 ✉️ / 收到 📥 / 已读回执 🔄）
- 已读回执用明显标记区分（如 `#N — Read 回执`），不要和实质邮件混在一起

**不要截断正文。** 如果正文很长（>2000字符），可以合理折叠但保留关键段落完整。

## 注意事项

- **不要使用 web_fetch**：OKKI CRM 是 JS 渲染的 SPA，web_fetch 拿不到任何内容。必须用浏览器。
- **避免标签页冲突**：如果已有 CRM 标签页但因为 "user denied the Chrome debugger permission" 无法使用，直接 `browser_open` 新标签页。
- **优先读列表页可见内容**：部分邮件正文可能直接在列表页 DOM 中（被 CSS 隐藏），先用 `browser_console evaluate` 探测 `document.querySelector('.dynamic-main')?.textContent` 判断是否可以直接提取。
- **30封是目标值**：如果客户邮件总数不足30封，有多少读多少，说明实际数量即可。

## 输出要求

完成抓取后：
1. 将完整30封邮件内容保存到工作区 `{client_name}_emails.md`
2. 返回结构化摘要：实质邮件数量、已读回执数量、最新一封日期、关键主题列表
3. 标记哪些邮件包含附件
