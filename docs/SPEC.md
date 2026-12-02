# 旧料木作课程推荐接口与数据说明

社区再造工坊排课员查询旧料木作实践课曝光记录时，使用 `POST /api/suggest-class`。可以在调用之前查看 `GET /healthz` 和 `GET /routes`。

## 查询契约

```json
{
  "at": 1796176800,
  "request": "replay-normal",
  "query": "看 改旧木框",
  "facts": {
    "materials": [
      "frame",
      "box",
      "hardwood"
    ],
    "tools": [
      "hand-saw",
      "square",
      "mallet"
    ],
    "skill": 1,
    "hours": 3,
    "frequency_cap": 2,
    "profile": "guest-a"
  },
  "limit": 6
}
```

`request` 是同一身份下的幂等键。`at` 使用 UTC Unix 秒，省略时取当前时间。`limit` 范围为 1 至 20。已验证身份可通过 `follows` 指向自己的上一条请求，查询词「还有呢」会沿用原问题，并读取当前词典、目录与授权。相同请求键不能用于不同的输入。批量查询发送到 `POST /api/suggest-class/batch`，请求体为 `{"queries":[...]}`，最多 24 条，整批使用同一个发布版号。

批量排座发送到 `POST /api/suggest-class/seat-plan`，请求体同为 `{"queries":[...]}`，最多 24 条。与 `/batch` 不同，排座端点为每单只给一个建议班次，并在批内统一分配各班余座：

- 批内对任一班次出具的建议人数绝不超过该班次 `fields.free_seats`，响应的 `seats.initial` 与 `seats.remaining` 给出分配前后的余座。
- 稀缺优先：可选项越少的学员越先挑，可选数相同时按批内提交顺序处理。后交且没有别班可上的学员可拿走最后一个座位，先交者被让到次优班次，并在 `assignment.reassigned=true`、`assignment.option_rank` 中体现换班。
- 换班建议与普通建议走同一条业务裁决管线，受该学员 `frequency_cap` 与近七日曝光记录约束；被 `RECENT_EXPOSURE_LIMIT` 屏蔽的班次不进入可选集。无班可上时该单返回 `status=no_seat_available`。
- 单条查询填错只退回这一单：该位置返回 `status=error` 与错误码（如 `UNKNOWN_QUERY_FACT`、`OBJECT_REQUIRED`），其余订单照常出建议；请求体结构错误（非对象、查询列表缺失或超限）仍整体拒绝。
- 每条成功查询沿用 `request` 幂等键写入回执，重复提交返回相同分配，不会重复占用座位。

| 请求字段 | JSON 类型 | 示例 |
|---|---|---|
| `materials` | 字符串数组 | `["frame", "box", "hardwood"]` |
| `tools` | 字符串数组 | `["hand-saw", "square", "mallet"]` |
| `skill` | 整数 | `1` |
| `hours` | 整数 | `3` |
| `frequency_cap` | 整数 | `2` |
| `profile` | 字符串 | `"guest-a"` |

查询也接受 ` 熟练度=值`，可直接提供 `skill`。同一字段在两处给值时必须一致。

## 写入和发布

| 路由 | 关键字段 | 处理 |
|---|---|---|
| `POST /api/import` | `batch`, `rows` | 暂存待发布记录，返回通过数与隔离行。 |
| `POST /api/publish` | `expected`, `batch` 或 `aliases` | 对发布头做版本比较，生成新快照。 |
| `POST /api/rollback` | `expected`, `target` | 保留持续撤回标记与缩小后的授权范围。 |
| `POST /api/signals` | `event`, `target`, `kind`, `revision`, `at`, `data` | 按目标修订号写入实时事件，重试使用原事件键。 |
| `GET /api/state` | 操作员身份 | 查看版本历史和近期响应汇总。 |

发布响应的 `impact` 下用 `reuse_training_catalog` 展示本版业务目录。运行状态的 `traffic.workshop_choices` 汇总近期查询中实际出具的结果和拒绝原因。

来源行具有 `key`、`revision`、`label`、`body`、`market`、`group`、`opens`、`closes`、`audience`、`tags` 和领域专用的 `fields`。词典条目包括 `term`、`target`、`locale`、`from`、`until` 与 `priority`。增量撤单只提交 `key`、`revision` 和 `withdraw: true`。时间窗口采用左闭右开。

## 检索与响应

本服务使用 `词项有序覆盖与倒排` 文本检索和 `proximity` 辅助路径。每路先确定名次，再加总 `1 / (28 + rank)`。无权限和已停用记录不进入倒排集合。授权变动以当前时间和请求时间中较晚的时间核验，特征观测仍读取请求时点。每个返回结果附业务判定理由、来源和对象修订号。`metrics.considered` 等于 `eligible + withheld`，`rendered` 受结果数量上限约束。

`status=insufficient_evidence` 表示没有可返回的业务结果。常见请求错误包括 `OBJECT_REQUIRED`、`REQUEST_ID_CONFLICT`、`EDITION_ADVANCED`。写请求和读取发布状态要求配置的操作员令牌，匿名查询只能使用读者权限，不能承接其他查询的会话上下文。
