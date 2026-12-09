# S2-IMP-018 会员名册对账 · reconcile() 钩子与确认单

交付范围：`MemberRosterMapper.reconcile()` 钩子（向对账报告追加任务书规定的 7 个检查项）、
`write_confirm_sheet()` 确认单 xlsx 生成、虚构样例数据（含预埋差异）、pytest、样例确认单截图。

## 一、运行与测试

```bash
pip install -r requirements.txt          # Python 3.11+，openpyxl 3.1、pytest 8.3
python scripts/make_fixtures.py          # 重建虚构夹具（不覆盖手工修改）
python -m pytest tests/imports -q        # 期望 25 passed
python scripts/print_report.py           # 打印 7 行 id=... passed=... 与守恒式
python scripts/make_evidence.py          # 重生成 evidence/ 下的截图与日志
```

`evidence/pytest.txt` 末行 `25 passed`；`evidence/report.txt` 为 `print_report.py` 原样输出；
`evidence/roster_confirm_sheet.png` 由 `evidence/roster_confirm_sheet.xlsx` 实际单元格渲染。

## 二、调用方式（由 S2-CRM 导入器在事务末尾调用）

```python
from app.imports.loader import reconcile_from_csv

rpt = reconcile_from_csv("fixtures/roster_batch.csv",
                         "fixtures/roster_batch.meta.json")
assert list(rpt["check_ids"]) == [
    "org_rows", "contacts", "tier_dist", "status_dist",
    "credit_cov", "primary_missing", "expected_count",
]
```

签名 `MemberRosterMapper.reconcile(ctx) -> dict`，ctx 必备键见 `app/imports/mappers/roster.py`
类文档。返回 `{batch_no, imported_at, checks[7], totals, check_ids}`；
每个 check 含 `{id, title, passed, severity, expected, actual, diff, rows}`。

**对接点**：`app/imports/loader.py` 是最小内存桩，只负责读虚构 CSV 并拆分联系人。生产环境由
S2-CRM 导入器把真实 `members` / `contacts` 的入库结果按同样字段塞进 ctx 后调用 `reconcile()`；
本单不包含文件解析与字段映射本体（属上游工单）。`members` / `contacts` 表结构沿用统一约定：
`id`(UUID)、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`（软删除）。

## 三、7 个检查项与守恒式

| id | 口径 | 样例实测 |
|---|---|---|
| org_rows | `N_SRC == N_IN + N_ERR + N_DUP`，N_IN = create+update+unchanged，`rows` 给出每行并入哪家 | `40 == 34+2+4` |
| contacts | `C_SPLIT == C_IN + C_DUP + C_ERR`；格内两号拆 2 条，重复格并入 | `62 == 55+4+3` |
| tier_dist | 源文件按信用代码去重后每个 `tier_code` 与入库逐项一致；不一致时 `diff` 写明等级 | 全等；专属夹具 diff=`{GOLD:{src:12,in:11}, SILVER:{src:11,in:12}}` |
| status_dist | 同上，对 `active/expired/frozen` 全等；新状态键进 `diff`，不静默丢行 | 全等 |
| credit_cov | 有效代码数 ÷ 企业数，18 位字符集 `0-9A-HJ-NPQRTUWXY`，**校验位不判**；`<0.80` 标 warning | `28/34=0.82`（passed）；专属夹具 `26/34=0.76`（warning） |
| primary_missing | 无任何可用手机号**且**无可用邮箱的企业；掩码号（含 `*`）不算可用 | 3 家，均为 BOTH |
| expected_count | `expected_member_count` vs 入库 `status=active` 企业数，不一致列 `extra` / `missing` 名单 | `10 vs 11`，extra 2、missing 1 |

`diff` 为空表示该项通过；`warning` 只提示不阻断导入，检查失败只置 `passed=false` 与
`severity`，不抛异常。`expected_member_count` 未填则 `expected_count.actual.skipped=true`，
不判失败。`N_ENT=0` 时覆盖率取 `0.0`，不抛除零；空文件按错误码返回但报告仍出 7 项且全 passed。

## 四、错误码（本单定义）

| 码 | HTTP | 触发 |
|---|---|---|
| `E_ROSTER_EMPTY` | 422 | 源文件 0 行，拒导入，报告仍出 7 项 |
| `E_ROSTER_NO_TIER` | 422 | 缺 `tier_code` 列（或缺任一必需列） |
| `E_ROSTER_DUP_BATCH` | 409 | `batch_store.reject_duplicate()` 严格模式：同 `batch_no` 二次提交报 409；覆盖式幂等 `batch_store.submit()` 返回 200 且 `checks` 一致 |
| `E_ROSTER_XLSX` | 500 | `write_confirm_sheet()` 捕获写盘异常，写同名 `.csv` 后抛 `RosterError`，调用方据此改用 CSV |

软删除：`deleted_at` 非空的企业不入 `N_IN`、不入确认单，也不参与等级/状态/覆盖率分布。

## 五、确认单

`write_confirm_sheet()` 生成工作表 `确认单`：第 1 行 `批次号：{batch_no}`，第 2 行
`导入时间：{imported_at}`，第 3 行 8 列表头：企业名称、信用代码后 6 位、会员等级、状态、
到期日、主联系人是否齐全、客户经理、确认（留空供客户逐行勾对）。
数据行数 `== ws.max_row - 3 == N_IN`（样例 34）。无有效信用代码的企业后 6 位留空，不伪造。
超 5000 行拆为 `确认单_1`、`确认单_2`，各页数据行之和仍等于 `N_IN`。

## 六、范围、合规与质量

- **不含**：文件解析与字段映射本体、对账报告前端页面、客户侧数据订正与重导。
- **数据**：全部虚构（虚构会员企业 001–034），不含真实个人信息或企业信息，不出现客户名称。
- **合规**：金额一律以「分」存整数；配置与密钥只从环境变量读取；依赖仅 openpyxl / pytest，
  无向境外发送数据的第三方 SDK。
- **质量**：25 条 pytest 用例覆盖官方 4 条验收 + 7 个检查项 + 错误码 + 分页 + 软删除边界；`evidence/report.txt`
  的守恒式与 `evidence/roster_confirm_sheet.xlsx` 实际单元格均由同一份夹具生成，可复跑核对；
  `evidence/roster_confirm_sheet.png` 是 xlsx 前 18 行的直接渲染，非手工拼图。
- **修订**：按平台规则在 3 轮内响应修订意见，不额外收费；范围外需求属新工单。
