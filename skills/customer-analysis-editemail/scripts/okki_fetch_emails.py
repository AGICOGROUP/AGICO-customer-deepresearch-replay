#!/usr/bin/env python3
"""
OKKI CRM 邮件快速抓取脚本
用法: python okki_fetch_emails.py "客户名称"
前提: 浏览器已登录OKKI CRM，脚本从剪贴板读取cookie

工作流:
  1. 浏览器执行一段JS提取cookie（手动或自动）
  2. 本脚本用cookie直接调API
  3. 输出JSON到 stdout 和文件
"""

import sys
import json
import time
import random
import urllib.request
import urllib.parse
import urllib.error
import os
from datetime import datetime, timedelta
from http.cookiejar import CookieJar

def fetch_json(url, cookies):
    """用cookie发GET请求，返回JSON"""
    req = urllib.request.Request(url)
    req.add_header("Cookie", cookies)
    req.add_header("User-Agent", "Mozilla/5.0")
    req.add_header("Accept", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return {"error": str(e)}

def search_customer(name, cookies):
    """搜索客户，返回company_id"""
    # OKKI客户搜索API（POST，form-urlencoded格式）
    url = "https://crm.xiaoman.cn/api/customerV3Read/companyList"
    data_str = urllib.parse.urlencode({
        "keyword": name,
        "canReuse": "0",
        "high_light_flag": "1",
        "swarm_id": "1",
        "show_all": "0",
        "curPage": "1",
        "pageSize": "5",
        "show_field_key": "company.private.list.field",
        "sort_scene": "search",
        "layout_flag": "1"
    })
    # 加上 user_num 数组参数
    data_str += "&user_num[0]=1&user_num[1]=2"
    req = urllib.request.Request(url, data=data_str.encode("utf-8"), method="POST")
    req.add_header("Cookie", cookies)
    req.add_header("User-Agent", "Mozilla/5.0")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    req.add_header("Accept", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        items = data.get("data", {}).get("list", []) or data.get("data", {}).get("companyList", [])
        if not items:
            return None, None
        first = items[0]
        return first.get("company_id") or first.get("id"), first.get("company_name") or first.get("name", "")
    except Exception as e:
        return None, None

def fetch_trail_list(cid, cookies):
    """按半年分段抓trailList，返回过滤后的30条"""
    now = datetime.now()
    periods = []
    for i in range(6):
        end = now - timedelta(days=180 * i)
        start = end - timedelta(days=180)
        periods.append({
            "begin": start.strftime("%Y-%m-%d 00:00:00"),
            "end": end.strftime("%Y-%m-%d 23:59:59")
        })

    all_items = []
    for p in periods:
        if len(all_items) >= 30:
            break
        for page in range(1, 3):
            params = urllib.parse.urlencode({
                "company_id": cid,
                "curPage": page,
                "pageSize": 50,
                "stat_info": 0,
                "begin_time": p["begin"],
                "end_time": p["end"],
                "adjust_email_dynamic": 0
            })
            url = f"https://crm.xiaoman.cn/api/customerRead/trailList?{params}"
            data = fetch_json(url, cookies)
            lst = data.get("data", {}).get("list", []) or data.get("data", [])
            if not lst:
                break
            all_items.extend(lst)
            if len(lst) < 50 or len(all_items) >= 50:
                break
            time.sleep(0.3)  # 轻微延迟

    # 过滤
    def is_real(item):
        if item.get("module") == 15:
            return True
        if item.get("module") == 2:
            s = (item.get("subject") or "").strip()
            if s.lower().startswith("read:"):
                return False
            if s.lower().startswith("recall:"):
                return False
            import re
            if re.search(r"auto.?repl|out.?of.?office|automatic|自动回复|不在办公室", s, re.I):
                return False
            return True
        return False

    return [item for item in all_items if is_real(item)][:30]

def fetch_email_detail(mail_id, uid, cookies):
    """抓单封邮件正文"""
    url = f"https://crm.xiaoman.cn/api/mailRead/info?mail_id={mail_id}&user_id={uid}&skip_view_privilege=1"
    data = fetch_json(url, cookies)
    return data.get("data", {}).get("content") or data.get("data", {}).get("body", "")

def fetch_whatsapp_detail(contact_id, cookies):
    """抓WhatsApp消息"""
    url = f"https://crm.xiaoman.cn/api/customerContactRead/messageList?user_contact_id={contact_id}&scene=drawer&curPage=1&pageSize=50"
    data = fetch_json(url, cookies)
    msgs = data.get("data", {}).get("list", []) or data.get("data", [])
    lines = []
    for m in msgs:
        direction = "客户" if m.get("send_type") == 2 else "我方"
        t = m.get("send_time", "")
        body = m.get("body") or m.get("content") or ""
        lines.append(f"[{direction} {t}] {body}")
    return "\n".join(lines), len(msgs)

def main():
    if len(sys.argv) < 2:
        print("用法: python okki_fetch_emails.py <客户名称> [cookie_file]")
        sys.exit(1)

    customer_name = sys.argv[1]
    cookie_file = sys.argv[2] if len(sys.argv) > 2 else "okki_cookie.txt"

    # 读cookie
    if not os.path.exists(cookie_file):
        print(json.dumps({"error": f"cookie文件不存在: {cookie_file}", "hint": "先在浏览器中运行提取cookie的JS"}))
        sys.exit(1)

    with open(cookie_file, "r", encoding="utf-8") as f:
        cookies = f.read().strip()

    # 提取uid
    import re
    uid_match = re.search(r"userId=(\d+)", cookies)
    uid = uid_match.group(1) if uid_match else ""

    t0 = time.time()

    # 1. 搜索客户
    cid, full_name = search_customer(customer_name, cookies)
    if not cid:
        print(json.dumps({"error": "客户未找到", "keyword": customer_name}))
        sys.exit(1)

    print(f"找到客户: {full_name} (company_id={cid})", file=sys.stderr)

    # 2. 抓trailList
    filtered = fetch_trail_list(cid, cookies)
    print(f"过滤后: {len(filtered)}条", file=sys.stderr)

    # 3. 抓详情（分3批，每批10条，批间2-6秒随机，条间0.3-0.8秒）
    results = []
    batch_size = 10
    for i, item in enumerate(filtered):
        module = item.get("module")
        try:
            if module == 2:
                mail_id = (item.get("data") or {}).get("mail_id") or item.get("refer_id", "")
                body = fetch_email_detail(mail_id, uid, cookies)
                results.append({
                    "date": item.get("gmtCreate", ""),
                    "type": "邮件发送" if item.get("type") == 201 else ("邮件收到" if item.get("type") == 202 else "邮件"),
                    "channel": "邮件",
                    "subject": item.get("subject", ""),
                    "body": body
                })
            elif module == 15:
                contact_id = (item.get("data") or {}).get("user_contact_id") or item.get("refer_id", "")
                body, msg_count = fetch_whatsapp_detail(contact_id, cookies)
                results.append({
                    "date": item.get("gmtCreate", ""),
                    "type": "WhatsApp",
                    "channel": "WhatsApp",
                    "body": body,
                    "messageCount": msg_count
                })
            time.sleep(random.uniform(0.3, 0.8))
        except Exception as e:
            results.append({"date": item.get("gmtCreate", ""), "type": "抓取失败", "error": str(e)})
            time.sleep(random.uniform(0.5, 1.0))

        # 批间等待2-6秒（不是最后一批才等）
        if (i + 1) % batch_size == 0 and i + 1 < len(filtered):
            print(f"  批次 {(i + 1) // batch_size} 完成，等待2-6秒...", file=sys.stderr)
            time.sleep(random.uniform(2, 6))

    elapsed = round(time.time() - t0, 1)

    output = {
        "customer": full_name,
        "company_id": cid,
        "rawTotal": len(filtered),
        "fetchedTotal": len(results),
        "emailCount": len([r for r in results if r.get("channel") == "邮件"]),
        "whatsappCount": len([r for r in results if r.get("channel") == "WhatsApp"]),
        "failCount": len([r for r in results if r.get("type") == "抓取失败"]),
        "elapsedSeconds": elapsed,
        "results": results
    }

    # 输出到stdout
    print(json.dumps(output, ensure_ascii=False))
    # 同时保存文件
    safe_name = customer_name.replace(" ", "_").replace("/", "_")
    out_file = f"{safe_name}_communications.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print(f"保存到: {out_file} (耗时{elapsed}秒)", file=sys.stderr)

if __name__ == "__main__":
    main()
