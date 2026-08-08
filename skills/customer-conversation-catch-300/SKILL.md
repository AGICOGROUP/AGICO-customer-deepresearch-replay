---
name: customer-conversation-catch-300
description: |
  OKKI CRM客户历史沟通记录批量抓取。在浏览器内用同步XHR一次性抓取：
  邮件最多30封 + WhatsApp最多300条（翻页）。
  触发：任何需要"抓取客户沟通记录"、"读取邮件"、"读取WhatsApp"、
  "抓取沟通历史"、"批量提取邮件内容"的请求。
  是 customer-analysis-editemail 的阶段一独立模块，也可单独调用。
  前提：浏览器已登录OKKI CRM。
compatibility: browser (required)
---

# 客户沟通记录抓取（邮件30 + WhatsApp 300）

**输入：** 客户名称或 company_id  
**输出：** `{客户名}_communications.json`

---

## 执行方式：浏览器内同步XHR

**为什么不用Python脚本：** `document.cookie` 拿不到 httpOnly 的 session cookie，Python请求会被识别为"未登录"。必须在浏览器内执行，让浏览器自动携带完整cookie。

**为什么用同步XHR：** `browser_console evaluate` 不等待 async Promise（async IIFE 返回 `{}`），必须用同步 `XMLHttpRequest`。

---

## 步骤1：搜索客户

如果已有 `company_id` 跳过此步。否则在CRM任意页面执行：

```javascript
var xhr = new XMLHttpRequest();
xhr.open('POST', '/api/customerV3Read/companyList', false);
xhr.setRequestHeader('Content-Type', 'application/x-www-form-urlencoded');
xhr.send('keyword={客户名}&canReuse=0&high_light_flag=1&swarm_id=1&show_all=0&curPage=1&pageSize=5&show_field_key=company.private.list.field&sort_scene=search&layout_flag=1&user_num[0]=1&user_num[1]=2');
JSON.parse(xhr.responseText);
```

**API：** `POST /api/customerV3Read/companyList`，Content-Type: `application/x-www-form-urlencoded`

搜索关键词模糊匹配，如果精确搜不到，拆分关键词重试。

---

## 步骤2：导航到客户详情页

```
browser_navigate → https://crm.xiaoman.cn/crm/customer/personal?company_id={cid}
browser_wait 3秒
```

---

## 步骤3：同步XHR一次性抓取

在客户详情页执行以下脚本（替换 `{cid}` 为实际 company_id）：

```javascript
var uid = document.cookie.match(/userId=(\d+)/)[1];
var cid = '{cid}';
var results = [];

function syncGet(url) {
  var xhr = new XMLHttpRequest();
  xhr.open('GET', url, false);
  xhr.withCredentials = true;
  xhr.send();
  try { return JSON.parse(xhr.responseText); } catch(e) { return {error: xhr.status}; }
}

// === 第1步：trailList 按半年分段 ===
var now = new Date();
var periods = [];
for (var i = 0; i < 6; i++) {
  var end = new Date(now.getFullYear(), now.getMonth() - i * 6, 0, 23, 59, 59);
  var start = new Date(now.getFullYear(), now.getMonth() - (i + 1) * 6, 0, 23, 59, 59);
  start.setMonth(start.getMonth() + 1, 1);
  start.setHours(0, 0, 0, 0);
  periods.push({begin: start.toISOString().replace('T',' ').substring(0,19), end: end.toISOString().replace('T',' ').substring(0,19)});
}

var allItems = [];
for (var p = 0; p < periods.length && allItems.length < 50; p++) {
  var url = '/api/customerRead/trailList?company_id=' + cid + '&curPage=1&pageSize=50&stat_info=1&begin_time=' + encodeURIComponent(periods[p].begin) + '&end_time=' + encodeURIComponent(periods[p].end) + '&adjust_email_dynamic=0';
  var d = syncGet(url);
  var lst = (d.data && d.data.list) || d.data || [];
  allItems = allItems.concat(lst);
}

// === 第2步：过滤噪音 ===
function isReal(item) {
  if (item.module === 15) return true;   // WhatsApp 保留
  if (item.module === 2) {               // 邮件过滤已读回执等
    var s = (item.subject || '').trim();
    if (/^Read:/i.test(s)) return false;
    if (/^Recall:/i.test(s)) return false;
    if (/auto.?repl|out.?of.?office|automatic/i.test(s)) return false;
    return true;
  }
  return false;
}
var filtered = allItems.filter(isReal);

// === 第3步：WhatsApp去重（按user_contact_id） ===
var seenContacts = {};
var deduped = [];
for (var f = 0; f < filtered.length; f++) {
  var item = filtered[f];
  if (item.module === 15) {
    var cId = (item.data && item.data.user_contact_id) || item.refer_id || '';
    if (seenContacts[cId]) continue;
    seenContacts[cId] = true;
  }
  deduped.push(item);
}
var finalList = deduped.slice(0, 30);

// === 第4步：抓详情 ===
for (var j = 0; j < finalList.length; j++) {
  var item = finalList[j];
  try {
    if (item.module === 2) {
      // 邮件详情
      var mid = (item.data && item.data.mail_id) || item.refer_id || '';
      var d2 = syncGet('/api/mailRead/info?mail_id=' + mid + '&user_id=' + uid + '&skip_view_privilege=1');
      results.push({date: item.gmtCreate, type: item.type === 201 ? '邮件发送' : (item.type === 202 ? '邮件收到' : '邮件'), channel: '邮件', subject: item.subject || '', body: (d2.data && (d2.data.content || d2.data.body)) || ''});
    } else if (item.module === 15) {
      // WhatsApp详情 — 翻页抓取，最多300条
      var contactId = (item.data && item.data.user_contact_id) || item.refer_id || '';
      var allMsgs = [];
      for (var page = 1; page <= 3; page++) {
        var d3 = syncGet('/api/customerContactRead/messageList?user_contact_id=' + contactId + '&scene=drawer&curPage=' + page + '&pageSize=100');
        var pageMsgs = (d3.data && d3.data.list) || d3.data || [];
        if (pageMsgs.length === 0) break;
        allMsgs = allMsgs.concat(pageMsgs);
        if (allMsgs.length >= 300) { allMsgs = allMsgs.slice(0, 300); break; }
        if (pageMsgs.length < 100) break;
      }
      var txt = '';
      for (var m = 0; m < allMsgs.length; m++) {
        var dir = allMsgs[m].send_type === 2 ? '客户' : '我方';
        var t = allMsgs[m].send_time || '';
        var body = '';
        if (typeof allMsgs[m].body === 'string') body = allMsgs[m].body;
        else if (typeof allMsgs[m].content === 'string') body = allMsgs[m].content;
        else if (allMsgs[m].body && typeof allMsgs[m].body === 'object') {
          body = '[图片: ' + (allMsgs[m].body.url || allMsgs[m].body.link || JSON.stringify(allMsgs[m].body).substring(0,100)) + ']' + (allMsgs[m].body.caption ? ' ' + allMsgs[m].body.caption : '');
        }
        txt += '[' + dir + ' ' + t + '] ' + body + '\n';
      }
      results.push({date: item.gmtCreate, type: 'WhatsApp', channel: 'WhatsApp', body: txt, messageCount: allMsgs.length, contactId: contactId});
    }
  } catch(e) {
    results.push({date: item.gmtCreate, type: '抓取失败', error: e.message, subject: item.subject || ''});
  }
}

JSON.stringify({rawTotal: allItems.length, filteredTotal: filtered.length, dedupTotal: deduped.length, fetchedTotal: results.length, emailCount: results.filter(function(r){return r.channel==='邮件'}).length, whatsappCount: results.filter(function(r){return r.channel==='WhatsApp'}).length, failCount: results.filter(function(r){return r.type==='抓取失败'}).length, results: results});
```

---

## 步骤4：保存结果

```
write → {客户名}_communications.json
```

返回摘要：邮件数量、WhatsApp会话数及消息数、最新日期、联系人列表。

---

## 关键规则（全部已验证）

| 规则 | 说明 | 验证 |
|------|------|------|
| 同步XHR | `browser_console evaluate` 不等待async，必须同步 | ✅ |
| 搜索API | `POST /api/customerV3Read/companyList`，form-urlencoded | ✅ |
| `stat_info=1` | trailList加此参数才能返回WhatsApp | ✅ |
| 按半年分段 | 穿透年份折叠，6个时间段 | ✅ |
| 噪音过滤 | 排除 Read:/Recall:/Auto Reply，module非2/15全排除 | ✅ |
| WhatsApp去重 | 同一 `user_contact_id` 只抓一次 | ✅ |
| WhatsApp翻页 | curPage=1,2,3，pageSize=100，最多300条 | ✅ |
| WhatsApp图片消息 | `body`是对象时提取 `url`+`caption` | ✅ |
| 邮件上限30条 | slice(0,30) | ✅ |
| 无节流 | 同源API，不需反检测延迟 | ✅ |
| 字段名兼容 | `gmtCreate` 和 `created_at` 都可能存在，取值时兼容 | ⚠️ |

---

## 异常处理

| 情况 | 处理 |
|------|------|
| 搜索不到客户 | 拆分关键词重试。仍找不到→告知用户 |
| 同步XHR返回error状态 | 检查是否cookie过期，提示重新登录CRM |
| trailList返回空 | 尝试 `stat_info=0`（部分环境1和0行为相反） |
| WhatsApp messageList报错 | 尝试探测API路径（可能因版本不同） |
| 记录不足30条 | 有多少抓多少，如实说明 |
| `gmtCreate` 字段不存在 | 尝试 `created_at` 或 `sendTime` |
