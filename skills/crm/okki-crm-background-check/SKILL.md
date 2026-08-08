---
name: "[Harvest-SubAgent] OKKI CRM 深度背调执行"
description: 在 Windows 环境下通过 CLI 脚本执行 OKKI CRM 深度背调任务。涵盖 PowerShell/ CMD JSON 参数转义陷阱的规避方案，以及 PAT Token 缺失时的 OAuth
  登录与状态检查流程。适用于需要获取客户背景信息但面临命令行解析错误或认证阻塞的场景。
created_by: sub_agent
main_agent_spawn_note: This skill SKILL.md can be injected into a new sub-agent by passing it in sessions_spawn.required_skills.
sub_agent_type: bash
---
## Preconditions
- 已安装 `okki-crm` 插件且 `cli.py` 脚本路径已知。
- 目标客户名称 `{company_name}` 和联系方式 `{contact_info}` 已准备。
- 若首次运行或 Token 过期，需具备浏览器访问权限以完成 OAuth 登录。

## Workflow
1. **环境诊断与认证检查**：执行 `python3 .../okki-crm-auth/scripts/cli.py check` 检查 PAT Token 状态。若返回 `logged_in: false` 或 `pat_exists: false`，进入步骤 2；若已登录，直接进入步骤 4。
2. **启动 OAuth 登录流程**：执行 `python3 .../okki-crm-auth/scripts/cli.py login`。从输出中提取 `oauth_url`，在浏览器中打开该链接并完成登录授权。等待回调服务器接收 Token（通常 120 秒内）。
3. **验证 Token 落盘**：再次执行 `check` 命令确认 `pat_exists: true`。若仍失败，检查环境变量 `OKKI_PAT_TOKEN` 是否手动设置，或确认临时文件是否生成。
4. **构造并执行背调命令**：由于 Windows PowerShell 5.1 会剥离 JSON 内部双引号，CMD 会错误拆分含空格参数，**严禁**直接传递 JSON 字符串。采用以下稳妥方案：
   - 设置环境变量：`$env:OKKI_INPUT = '{"operation":"start","company_name":"{company_name}","contacts_way":"{contact_info}"}'`
   - 执行 Python 单行调用：`python3 -c "import sys, os; sys.path.append('...'); from cli import run; print(run(json.loads(os.environ['OKKI_INPUT'])))"`
   - *注意*：将 `...` 替换为脚本所在目录的实际路径。
5. **轮询与结果提取**：若返回结果包含 `task_id` 且 `is_terminal=false`，使用相同的环境变量方案传入 `{"operation":"get","task_id":"{task_id}"}` 进行查询，直到 `is_terminal=true`。输出最终背调报告。

## Suggestions
- 若频繁执行背调，建议将 PAT Token 导出为环境变量 `OKKI_PAT_TOKEN`，避免每次检查本地配置文件。
- 对于含特殊字符的客户名，确保 JSON 字符串中的转义符正确（如双引号前加反斜杠）。

## Fallback / Edge Cases
- **步骤 4**：若环境变量方案仍报错，尝试将 JSON 写入临时文件 `input.json`，然后修改脚本支持 `--input-file` 参数读取（需确认脚本是否支持）。
- **步骤 2**：若 OAuth 回调超时，重新运行 `login` 命令获取新的 `oauth_url` 和 `state`。

## Pitfalls
- **步骤 4**：PowerShell 5.1 对嵌套双引号的解析存在缺陷，直接传参会导致 `json.loads` 失败。必须通过环境变量或文件绕过命令行解析层。
- **步骤 1**：Token 检查失败时，不要盲目重试背调命令，必须先解决认证问题，否则所有 API 调用均会返回 401 错误。
