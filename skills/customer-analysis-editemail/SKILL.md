---
name: customer-analysis-editemail
description: |
  本智能体核心标准流程。用户提供客户名称 → 浏览器自动搜索CRM →
  API批量抓取30次最近沟通记录（邮件+WhatsApp） → 深度背调（九层穿透） →
  结合沟通记录+背调结果生成全面客户画像与行动建议 → 英文跟进草稿 → 填入CRM。
  触发：任何涉及"查看客户沟通并跟进"、"分析某客户"、"写跟进邮件"、"沟通复盘"、"客户背调"的请求。
  适用于所有OKKI CRM客户。可分享复用。
compatibility: browser (required), okki-crm (required)
---

# OKKI CRM 客户跟进全流程

**输入：** 客户名称  
**输出：** CRM中已填入的跟进邮件（未发送）

---

## 流程总览

```
客户名 → 搜索进入详情 → API抓30次沟通(邮件+WhatsApp) → 深度背调(九层穿透)
  → 综合分析报告(沟通+背调) → 自动生成跟进草稿 → 用户确认/修改 → 填入CRM或用户自填
```

分析报告输出后**不询问用户**，直接基于报告撰写跟进邮件草稿，发到聊天窗口。用户确认后才填入CRM。

---

## ⚠️ 严格分阶段执行约束

**必须严格按阶段一→二→三→四→五顺序执行，不得跳步、不得合并、不得并行。**

原因：指令较长，如果合并阶段执行容易丢失后续指令。分阶段执行确保每个阶段完整完成后再进入下一阶段。

规则：
1. **一次只执行一个阶段** — 当前阶段未完成不开始下一阶段
2. **阶段间用日志衔接** — 每阶段结束写日志后，才进入下一阶段
3. **不得擅自修改流程** — 不得删减步骤、不得改变顺序、不得跳过日志写入
4. **中断后从当前阶段恢复** — 如果流程中断，从日志确认上次执行到哪个阶段，从该阶段重新开始
5. **每个阶段的指令在本阶段执行时才生效** — 不要预读后续阶段指令，避免上下文丢失

---

## 阶段一：搜索客户 + 批量抓取沟通记录（目标60秒内）

### 执行方式：浏览器内同步XHR

**为什么不用Python脚本：** `document.cookie` 拿不到 httpOnly 的 session cookie，Python脚本的请求会被识别为"未登录"。必须在浏览器内执行，让浏览器自动携带完整cookie。

### 1.1 搜索客户

在CRM任意页面用 `browser_console evaluate` 执行同步XHR搜索：

```javascript
var xhr = new XMLHttpRequest();
xhr.open('POST', '/api/customerV3Read/companyList', false);
xhr.setRequestHeader('Content-Type', 'application/x-www-form-urlencoded');
xhr.send('keyword={客户名}&canReuse=0&high_light_flag=1&swarm_id=1&show_all=0&curPage=1&pageSize=5&show_field_key=company.private.list.field&sort_scene=search&layout_flag=1&user_num[0]=1&user_num[1]=2');
JSON.stringify(JSON.parse(xhr.responseText));
```

从返回结果提取 `company_id`。

### 1.2 批量抓取（同步XHR一次性完成）

导航到客户详情页后，用同步XHR一次性抓取全部：

```javascript
var uid = document.cookie.match(/userId=(\d+)/)[1];
var cid = '{company_id}';
var results = [];

// 同步XHR函数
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
  // 注意：stat_info=1 才能返回 WhatsApp 记录，0只返回邮件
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
    if (seenContacts[cId]) continue;  // 同一联系人只抓一次
    seenContacts[cId] = true;
  }
  deduped.push(item);
}
var finalList = deduped.slice(0, 30);  // 邮件最多30条，WhatsApp不占配额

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

### 1.3 关键规则（已验证）

| 规则 | 说明 | 验证情况 |
|------|------|----------|
| `stat_info=1` | trailList必须加此参数才能返回WhatsApp记录，`stat_info=0`只返回邮件 | ✅ Butto客户验证 |
| WhatsApp `pageSize=100` + 翻页 | 翻页抓取（curPage=1,2,3），最多300条，超出不抓 | ✅ IKAM: 244条全拿到 |
| WhatsApp去重 | 同一 `user_contact_id` 的多条trailList记录只抓一次 | ✅ Butto: 8条→1条 |
| WhatsApp图片消息 | `body`是对象不是字符串，需提取 `url`/`caption` | ✅ 验证 |
| 同步XHR | `browser_console evaluate` 不等待async Promise，必须用同步XHR | ✅ 验证 |
| **无节流** | 同源API+已登录用户，等同用户手动翻邮件，不需要反检测节流 | ✅ 验证 |
| **预期耗时** | trailList ~2秒 + 详情30条 ~3秒 = **~5秒** | 目标 |
| 搜索API | `POST /api/customerV3Read/companyList`，Content-Type: `application/x-www-form-urlencoded` | ✅ 验证 |

### 1.4 保存结果

```
write → {客户名}_communications.json
```

返回摘要：邮件数量、WhatsApp会话数及消息数、最新日期、联系人列表。
| 其他 | 系统通知 | 不调详情API，直接用 `item.summary` | — |

**WhatsApp 方向：** `send_type` — `1=我方发出`, `2=客户发来`（已验证）

**⚠️ 关键规则：**
- 不加 `type=mail` — 否则 WhatsApp 条目全部丢失
- 不加 `scene=drawer` — 结果从30条骤降到7条
- 历史动态按**半年分段**查询，穿透年份折叠
- **过滤非实质沟通** — 已读回执(`Read:`)、撤回邮件(`Recall:`)、自动回复(`Auto Reply`/`Out of Office`)、非 module 2/15 的全部排除
- **反检测节流** — 条间随机延迟1-3秒，批间9-13秒，避免触发风控

```javascript
(async () => {
  const uid = document.cookie.match(/userId=(\d+)/)?.[1];
  const cid = window.location.href.match(/company_id=(\d+)/)?.[1];
  if (!uid || !cid) return JSON.stringify({error: 'auth_failed', uid, cid});

  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  const rand = (min, max) => Math.floor(Math.random() * (max - min + 1)) + min;

  // === 第1步：trailList 按半年分段抓列表元数据 ===
  const now = new Date();
  const periods = [];
  for (let i = 0; i < 6; i++) {
    const end = new Date(now.getFullYear(), now.getMonth() - i * 6 + 1, 0, 23, 59, 59);
    const start = new Date(now.getFullYear(), now.getMonth() - (i + 1) * 6 + 1, 0, 23, 59, 59);
    start.setMonth(start.getMonth() + 1, 1);
    start.setHours(0, 0, 0, 0);
    periods.push({
      begin: start.toISOString().replace('T', ' ').substring(0, 19),
      end: end.toISOString().replace('T', ' ').substring(0, 19)
    });
  }

  let allItems = [];
  for (const p of periods) {
    if (allItems.length >= 30) break;
    for (let page = 1; page <= 2; page++) {
      const url = `/api/customerRead/trailList?company_id=${cid}&curPage=${page}&pageSize=50&stat_info=0&begin_time=${encodeURIComponent(p.begin)}&end_time=${encodeURIComponent(p.end)}&adjust_email_dynamic=0`;
      const r = await fetch(url, {credentials:'include'});
      const d = await r.json();
      const list = d.data?.list || d.data || [];
      allItems = allItems.concat(list);
      await sleep(rand(500, 1200));
      if (list.length < 50 || allItems.length >= 50) break;
    }
    if (allItems.length < 50) await sleep(rand(800, 1500));
  }

  // === 第2步：过滤非实质沟通 ===
  const isReal = (item) => {
    if (item.module === 15) return true;
    if (item.module === 2) {
      const s = (item.subject || '').trim();
      if (/^Read:/i.test(s)) return false;
      if (/^Recall:/i.test(s)) return false;
      if (/auto.?repl|out.?of.?office|automatic|自动回复|不在办公室/i.test(s)) return false;
      return true;
    }
    return false;
  };

  const filtered = allItems.filter(isReal).slice(0, 30);

  if (filtered.length === 0) {
    return JSON.stringify({rawTotal: allItems.length, filteredTotal: 0, fetchedTotal: 0, emailCount: 0, whatsappCount: 0, failCount: 0, results: []});
  }

  // === 第3步：分批抓详情正文（每批10条，批间9-13秒）===
  const batchSize = 10;
  const allResults = [];

  for (let i = 0; i < filtered.length; i += batchSize) {
    const batch = filtered.slice(i, i + batchSize);

    for (const item of batch) {
      try {
        if (item.module === 2) {
          const mailId = item.data?.mail_id || item.refer_id || '';
          const r = await fetch(`/api/mailRead/info?mail_id=${mailId}&user_id=${uid}&skip_view_privilege=1`, {credentials:'include'});
          const d = await r.json();
          allResults.push({
            date: item.gmtCreate,
            type: item.type === 201 ? '邮件发送' : (item.type === 202 ? '邮件收到' : '邮件'),
            channel: '邮件',
            from: item.fromAddr || '',
            to: item.toAddr || '',
            subject: item.subject || '',
            body: d.data?.content || d.data?.body || '',
            mailId: mailId
          });
        } else if (item.module === 15) {
          const contactId = item.data?.user_contact_id || item.refer_id || '';
          const r = await fetch(`/api/customerContactRead/messageList?user_contact_id=${contactId}&scene=drawer&curPage=1&pageSize=50`, {credentials:'include'});
          const d = await r.json();
          const msgs = d.data?.list || d.data || [];
          const txt = msgs.map(m => {
            const dir = m.send_type === 2 ? '客户' : '我方';
            return `[${dir} ${m.send_time}] ${m.body || m.content || ''}`;
          }).join('\n');
          allResults.push({
            date: item.gmtCreate,
            type: 'WhatsApp',
            channel: 'WhatsApp',
            messageCount: msgs.length,
            body: txt,
            contactId: contactId
          });
        }
        await sleep(rand(1000, 3000));
      } catch(e) {
        allResults.push({date: item.gmtCreate, type: '抓取失败', error: e.message, subject: item.subject || ''});
        await sleep(rand(2000, 4000));
      }
    }

    if (i + batchSize < filtered.length) {
      await sleep(rand(9000, 13000));
    }
  }

  return JSON.stringify({
    rawTotal: allItems.length,
    filteredTotal: filtered.length,
    fetchedTotal: allResults.length,
    emailCount: allResults.filter(r => r.channel === '邮件').length,
    whatsappCount: allResults.filter(r => r.channel === 'WhatsApp').length,
    failCount: allResults.filter(r => r.type === '抓取失败').length,
    results: allResults
  });
})()
```

**若API失败（cookie过期/接口变更），回退方案：**
- 在客户详情页 → 历史动态 → 全部 → 点开第一条邮件 → 重新探测API

**日志记录（append 模式，不覆盖）：**
抓取完成后追加日志到 `{客户名}_exec_log.md`：
```markdown
## {YYYY-MM-DD HH:mm:ss} 阶段一：沟通记录抓取
- 客户名: {客户名}
- company_id: {cid}
- trailList 返回总条数: {all.length}
- 噪音过滤后条数: {filtered.length}
- 最终抓取条数: {results.length}
- 邮件: {emailCount} 封 | WhatsApp: {waCount} 次 | 系统: {sysCount} 条
- 已读回执: {readReceiptCount} 封
- 最新记录日期: {latestDate}
- API异常/错误: {如有，记录错误信息}
- 耗时: {N}秒
```

### 1.3 保存结果

```
write → {客户名}_communications.json
```

返回摘要：邮件数量、WhatsApp会话数、系统通知数、最新日期、联系人列表。

---

## 阶段二：深度背调（九层穿透）

沟通记录抓取完成后，立即执行深度背调。背调为分析提供"客户是谁、实力如何、有无风险"的外部视角，与邮件沟通的内部视角互补。

### 2.1 启动背调

通过 `bash` 调用 OKKI CRM 背调脚本：

```bash
python3 "${PHOENIX_PLUGIN_ROOT_OKKI_CRM}/okki-crm-background-check/scripts/cli.py" background \
  --input '{"operation":"start","company_name":"{客户名}"}'
```

- 从阶段一抓取的邮件中提取客户公司英文名、官网域名或联系人邮箱
- 如果邮件中有官网域名，同时传入：`{"operation":"start","company_name":"...","company_homepage":"..."}`
- 如果有联系人邮箱，加入 `contacts_way` 字段
- 脚本会自动轮询直到终态或120秒超时

### 2.2 九层穿透框架

背调脚本会执行以下九层分析，无需手动逐层操作：

| 层级 | 内容 | 说明 |
|------|------|------|
| 第0层 | 合规前置核查 | OFAC/CSL/联合国制裁名单，命中红线直接终止 |
| 第1-8层 | 多维数据抓取 | LinkedIn决策人、社媒活跃度、WHOIS域名、工商注册、负面舆情 |
| 第9层 | 行业产品匹配 | 评估买家主营与我方产品匹配度，识别空壳公司 |
| 交叉验证 | 构建证据链 | 事实/推断分级，推断标注置信度 |
| 评分评级 | 综合评分 | 1-10分 + 红/橙/绿风险标签 |

### 2.3 背调结果处理

- 背调返回的数据包含：公司概况、核心人员、业务模式、海关数据、风险评估、销售建议
- 保存背调结果到 `{客户名}_background_check.json`
- 如果背调超时或失败，不阻断流程——告知用户背调未完成，基于邮件数据继续分析

**日志记录（append 模式）：**
背调完成后追加日志到 `{客户名}_exec_log.md`：
```markdown
## {YYYY-MM-DD HH:mm:ss} 阶段二：深度背调
- 输入线索: company_name={...}, homepage={...}, contacts_way={...}
- 背调状态: {done/timeout/failed}
- task_id: {如有}
- 综合评分: {X}/10
- 风险评级: {🟢/🟡/🔴}
- 耗时: {N}秒
- 异常/缺失数据: {如有，记录哪些层无数据}
```

### 2.4 六条不可妥协的铁律

1. **数据驱动，严禁捏造** — 拿不到注册号就标注"透明度低"，绝不脑补
2. **事实与推断严格分级** — 确认事实直接陈述；推断必须标注置信度
3. **优先权威信源** — 官方注册机构 > 制裁名单 > WHOIS > 二手转述
4. **主动发现风险** — 隐患藏在关联公司、历史诉讼、零数字足迹里
5. **精益运营** — 每条结论都要能追溯到证据链
6. **版本迭代管理** — 报告优化另存新版本，不覆盖原文件

---

## 阶段三：综合分析报告（沟通记录 + 背调）

**这是核心差异化步骤：** 不是只看邮件，也不是只看背调，而是把两者交叉融合，输出一个全面立体画像。

### 报告模板

```markdown
## {客户名} 客户深度分析报告

> 数据：OKKI CRM 最近{N}次沟通（邮件{X}封 + WhatsApp{Y}次）+ 九层背调 | 跟进人：{姓名}

### 一、沟通时间线
（ASCII时间轴，标注邮件和WhatsApp各自节点）

### 二、公司基本面（来自背调）
| 维度 | 详情 |
|------|------|
| 公司全称 / 国家 / 成立年份 | ... |
| 官网 / LinkedIn / 社媒 | ...（附可点击链接） |
| 核心业务 / 供应链角色 | ... |
| 注册信息 / 透明度 | ... |
| 海关数据 / 采购实力 | ... |
| 风险评级 | 🟢/🟡/🔴 + 评分 X/10 |

### 三、关键决策人与联系人
| 姓名 | 职位 | 联系方式 | 触达建议 |
|------|------|----------|----------|
| （背调发现的决策人） | ... | ... | ... |
| （邮件中实际沟通的人） | ... | ... | ... |

> 交叉验证：邮件中实际对接人是否=背调发现的决策人？如果不一致，标注差异。

### 四、客户画像（沟通+背调交叉）
| 维度 | 判断 | 证据来源 |
|------|------|----------|
| 阶段 / 渠道偏好 | ... | 邮件记录 |
| 采购模式 / 决策链 | ... | 邮件+背调 |
| 实力评级 | ... | 背调评分 |
| 匹配度 | ... | 背调第9层 |
| 当前状态 | ... | 邮件时间线 |

### 五、关键发现与断点
（每个断点：沟通卡点 + 背调解释）
- 断点A：邮件层面看到的现象 → 背调层面可能的原因
- 断点B：...

### 六、行动建议
| 优先级 | 动作 | 依据 |
|--------|------|------|
| 🔴立即 | ... | 邮件X+背调Y |
| 🟡48h | ... | ... |
| 🟢1-2周 | ... | ... |

### 七、跟进邮件策略
- 切入角度（结合背调发现的客户痛点/动态）
- 主推话题（结合行业匹配度）
- 语气基调（结合风险评级调整姿态）
- 行动请求（低门槛）
```

报告输出后**不询问用户**，直接进入阶段四生成邮件草稿。

---

## 阶段四：生成邮件草稿

分析报告完成后，**立即基于沟通记录+背调的完整画像撰写英文跟进邮件**，直接发到聊天窗口。

### 要求
- 自然承接邮件+WhatsApp历史上下文
- 如果背调发现了客户的近期动态（展会、新闻、产品线变化），可作为切入点
- 如果背调发现风险信号，语气更谨慎；如果背调确认实力强，可更积极
- 150–250词，3–5段
- 低门槛行动请求

### 输出格式

```markdown
## 跟进邮件草稿

**收件人:** {name} <{email}>
**抄送:** {others}
**主题:** {subject}

---

{正文}

---

**草稿说明：**
| 要素 | 设计意图 | 数据来源 |
|------|----------|----------|
| 切入 | ... | 邮件/背调 |
| 主体 | ... | 邮件/背调 |
| 结尾 | ... | 邮件/背调 |
```

**输出后必须问：** *"需要修改吗？确认后我填入CRM草稿箱，还是你自己手动粘贴？"*

---

## 阶段五：填入CRM

用户确认草稿后，询问选择：**"我帮你填入CRM草稿箱，还是你自己手动粘贴？"**

### 选项A：填入CRM草稿箱

1. 复用客户详情页标签
2. 点击最新一条邮件主题 → `browser_wait 2秒` → 右侧抽屉打开
3. 点击「回复」→ `browser_wait 2秒`
4. `browser_console evaluate` 填入正文：

```javascript
const body = `{邮件正文，\n表示换行}`;
const el = document.querySelector('textarea, [contenteditable="true"], .ql-editor');
if (el) {
  el.tagName === 'TEXTAREA' ? (el.value = body) : (el.textContent = body);
  el.dispatchEvent(new Event('input', {bubbles: true}));
}
```

5. `browser_screenshot` 截图确认
6. 告知用户：**"草稿已填入草稿箱，请检查后手动发送。"**

### 选项B：用户手动粘贴

把草稿文本直接发给用户，流程结束。

---

## 运行日志（调试与优化用）

每次执行流程，以 **append 追加模式** 写入日志。一阶段一写，阶段中途断了也要写。

### 核心原则

1. **append 模式，绝不覆盖** — 每次用 `write` 工具的 `append: true`，在文件末尾追加，不覆盖已有内容
2. **一阶段一写，不攒到最后** — 每个阶段完成（或中途失败）后**立即**写日志，不等到全部流程结束
3. **中断也要记** — 如果某个阶段出错中断，在写日志时标注 `状态: 中断`，并记录中断原因（API报错、超时、页面异常等）
4. **新客户首次执行** — 日志文件不存在时，`write` 创建文件并写入头部标题；已存在时用 `append: true` 追加

### 日志文件规范

- **文件名**：`{客户名}_exec_log.md`，一个客户一个日志文件
- **写入方式**：`write` 工具 + `append: true`
- **首次创建**：写入 `# {客户名} 执行日志\n\n---\n\n` 作为文件头
- **后续追加**：每次在末尾追加一个 `## {时间} {阶段}` 块

### 写入时机（每阶段结束立即写，不等）

| 记录点 | 写入时机 | 中断保护 |
|--------|----------|----------|
| 阶段一 | 抓取完成或API报错时 | 报错也要写日志，标注 `状态: 中断` + 错误信息 |
| 阶段二 | 背调完成/超时/失败时 | 超时失败也写，标注中断原因 |
| 阶段三 | 分析报告生成后 | — |
| 阶段四 | 草稿生成后 | — |
| 阶段五 | 填入CRM后或浏览器异常时 | 操作失败也写，标注异常 |

### 日志模板

**首次创建（文件不存在时）：**
```markdown
# {客户名} 执行日志

---

## {YYYY-MM-DD HH:mm:ss} 阶段一：沟通记录抓取
- 状态: {完成/中断}
- 客户名: {客户名}
- company_id: {cid}
- trailList 返回总条数: {N}
- 噪音过滤后条数: {N}
- 最终抓取条数: {N}
- 邮件: {N} 封 | WhatsApp: {N} 次 | 系统通知: {N} 条
- 已读回执: {N} 封
- 最新记录日期: {date}
- API异常/错误: {如有，记录错误信息和stack}
- 耗时: {N}秒
```

**后续追加（文件已存在时，append: true）：**
```markdown

## {YYYY-MM-DD HH:mm:ss} 阶段二：深度背调
- 状态: {完成/中断}
- 输入线索: company_name={...}, homepage={...}, contacts_way={...}
- 背调状态: {done/timeout/failed}
- task_id: {如有}
- 综合评分: {X}/10
- 风险评级: {🟢/🟡/🔴}
- 缺失数据层: {如第1层无LinkedIn数据}
- 中断原因: {如状态为中断，写明原因}
- 耗时: {N}秒

## {YYYY-MM-DD HH:mm:ss} 阶段三：综合分析
- 状态: {完成/中断}
- 报告章节数: {N}
- 关键断点数: {N}
- 是否引用背调数据: {是/否}

## {YYYY-MM-DD HH:mm:ss} 阶段四：邮件草稿
- 状态: {完成/中断}
- 收件人: {email}
- 主题: {subject}
- 正文字数: {N}
- 是否引用背调信息: {是/否}

## {YYYY-MM-DD HH:mm:ss} 阶段五：填入CRM
- 状态: {完成/中断}
- 填入方式: {草稿箱/手动粘贴}
- 截图确认: {是/否}
- 浏览器异常: {如有}
- 中断原因: {如状态为中断}
```

### 操作要点

- **每阶段结束立即写**：不要等全部流程跑完再写。阶段一做完就写阶段一日志，阶段二做完就追加阶段二日志。
- **中断时优先写日志**：如果某阶段出错导致流程中断，**第一步先写日志**（标注 `状态: 中断` + 错误信息），再告知用户。
- **检查文件是否存在**：写之前先 `read` 或 `list` 检查 `{客户名}_exec_log.md` 是否已存在。存在 → `append: true`；不存在 → `write` 新建。

### 日志复盘重点

定期查看 `{客户名}_exec_log.md`，重点关注：
- **中断记录**：哪些阶段经常中断？根因是什么？
- **API异常**：哪些接口频繁失败？是否需要更新API路径或参数？
- **噪音过滤盲区**：是否有新的噪音类型混入？需要补充关键词？
- **背调缺失层**：哪些客户的哪些层经常缺数据？是否可以优化线索输入？
- **耗时分布**：哪个阶段最慢？是否可以并行优化？

---

## 禁止做法

- ❌ 未抓取真实沟通内容就分析
- ❌ 逐封点击展开记录（API批量抓取才是正确方式）
- ❌ 跳过用户确认节点
- ❌ 跳过背调步骤（背调是画像的关键维度）
- ❌ 点CRM发送按钮
- ❌ 用 `web_fetch` 访问OKKI（SPA，不生效）
- ❌ 在 trailList 加 `type=mail` 或 `scene=drawer`（会丢失数据）
- ❌ 对同一按钮反复 snapshot 确认（页面结构稳定）
- ❌ 编造背调数据（拿不到就标注"透明度低"）

---

## 异常处理

| 情况 | 处理 |
|------|------|
| 搜索不到客户 | 拆分关键词重试一次。仍找不到→告知用户 |
| API返回空/cookie过期 | 告知用户需重新登录CRM |
| 记录不足30条 | 有多少读多少，如实说明各渠道数量 |
| WhatsApp API无数据 | 跳过该条，不影响整体 |
| 全是已读回执+系统通知 | 如实告知，建议其他渠道联系 |
| 背调超时/失败 | 不阻断流程，基于邮件数据继续分析，标注"背调未完成" |
| 背调命中制裁红线 | 立即终止流程，报警告知用户 |
| 页面结构与预期不同 | 截图告知，请求手动介入 |
