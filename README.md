# 水域生态巡护记录

巡护员、监测员和河长在移动端中记录水域生态巡护路线、水质采样与岸线变化，支持离线工作、断网回传和现场照片归档。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/PatrolView.vue         巡护续做（移动端主入口 /patrol）
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/api/patrol-service.ts        巡护续做流程接口封装
│   ├── src/utils/patrol-session.ts      巡护会话快照（刷新/回前台恢复）
│   ├── src/data/modules.ts              21个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/patrol.py    巡护续做流程接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/patrol_round.py  巡护续做核心状态机
│   ├── app/services/base.py     共享服务骨架
│   ├── app/geo.py              距离/路线走廊/经纬度换算
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 巡护路线 | `patrol_route` | 路线 | 路线名称、起止点位、巡护频次 |
| 水质采样 | `water_sample` | 采样记录 | 采样点、pH值、溶解氧 |
| 岸线变化 | `bankline` | 岸线记录 | 观测点位、变化类型、变化幅度 |
| 物种观察 | `species` | 物种记录 | 物种名称、个体数量、观察生境 |
| 气象观测 | `weather` | 气象记录 | 观测时间、气温、风速 |
| 现场影像 | `photo` | 影像记录 | 拍摄位置、拍摄时间、图片描述 |
| 污染事件 | `pollution` | 事件记录 | 事件描述、发现位置、污染类型 |
| 监测设备 | `device` | 设备 | 设备编号、设备类型、安装位置 |
| 离线同步 | `offline_sync` | 同步队列 | 同步类型、数据条数、创建时间 |
| 任务派发 | `dispatch` | 任务单 | 任务内容、指派人员、执行时段 |
| 月度简报 | `report` | 简报 | 简报周期、覆盖河段、异常项数 |
| 整改督办 | `rectify` | 整改单 | 整改事项、责任单位、整改期限 |
| 季度评估 | `season_report` | 评估报告 | 评估指标、数据来源、评分结果 |
| 本底调查 | `baseline` | 调查记录 | 调查区域、调查方法、调查人员 |
| 预警阈值 | `warning` | 阈值配置 | 监测指标、预警上限、预警下限 |
| 巡护船艇 | `vehicle` | 船艇记录 | 船艇编号、船艇类型、巡航里程 |
| 协调会议 | `meeting` | 会议记录 | 会议主题、参会单位、决议事项 |
| 界桩标识 | `marker` | 界桩 | 界桩编号、经纬度、设置日期 |
| 巡护班次 | `patrol_round` | 班次 | 班次名称、巡护路线、巡护员 |
| 巡护回条 | `patrol_receipt` | 回条 | 班次名称、界桩编号、采用版本、签到坐标 |
| 到场签收 | `patrol_signoff` | 签收单 | 班次名称、界桩编号、申请版本、批准人 |

## 巡护续做（/patrol）

移动端巡护主流程，围绕「班次 → 途经点 → 回条」组织：

- **恢复导航**：刷新路线或重新进入前台时，客户端用本地快照引导、以服务端班次状态为准恢复界桩导航；下一桩接续凭据由服务端按已同步记录签发，不一致时提示刷新。
- **坐标版本链**：测绘更正只给界桩追加新版本（如旧堤脚 v1 → 下游 90 米 v2），历史版本与已生成的回条保持不变；未核对的途经点会提示「位置已更正」。
- **到场签收**：巡护员在现场请求签收，领班批准绑定申请时的版本与坐标；批准与更正交错到达时，本次批准对其申请版本继续有效。
- **现场确认**：校验接续凭据、定位精度（>50m 拦截）与实际走位（偏差 >80m 拦截）；同一班次同一界桩只产生一份有效回条，迟到重试幂等返回原回条，坐标记录用户实际走到的位置。
- **归线确认**：核对一桩后须回到巡护路线走廊（±120m）确认，才能办理后续段落。
- **结束本轮**：可凭领班原批准在旧址结束本轮，也可在更正后的新址办一份接续（原回条保留为历史）；结束时汇总每桩实际采用地点，下一班次可在界桩历史里查回全部版本与各班次回条。

主要接口（前缀 `/api/patrol`）：`POST /rounds` 开班或恢复、`GET /rounds/{id}` 班次状态、`POST /rounds/{id}/signoff` 请求签收、`POST /signoffs/{id}/decide` 领班审批、`POST /rounds/{id}/confirm` 现场确认、`POST /rounds/{id}/return-route` 归线确认、`POST /rounds/{id}/continuation` 新址接续、`POST /rounds/{id}/finish` 结束本轮、`POST /markers/{id}/correct` 测绘更正、`GET /markers/{id}/history` 界桩巡护历史。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
