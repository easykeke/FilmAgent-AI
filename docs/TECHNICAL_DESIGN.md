# FilmAgent AI - 完整个人版技术设计

## 产品闭环

本版本将 PRD 定义的影视解说生产流程落地为可持续编辑的个人工作台：

```mermaid
flowchart LR
    A[上传原片与字幕] --> B[剧情理解与导演分析]
    B --> C[版本化解说脚本]
    C --> D[版本化剪辑时间线]
    D --> E[自动粗剪]
    D --> F[上传旁白 / 配置字幕]
    F --> G[最终成片渲染]
    G --> H[审核清单与交付下载]
```

个人版支持的完整功能：

- 本地视频与 SRT 字幕上传，视频元信息识别。
- LangGraph 剧情分析、人物关系、动态叙事分幕、关键节点、导演方案、解说稿、镜头匹配、复审建议。
- 自动将 AI 结果固化为首个脚本版本和时间线版本；后续修改保存为新版本，不覆盖历史。
- 按镜头匹配生成自动粗剪 MP4。
- 上传真人录制或外部 TTS 生成的旁白音频。
- 配置字幕字号、颜色、描边和底部边距；生成独立 SRT，并可烧录到最终成片。
- 使用时间线渲染 9:16、16:9 或 1:1 成片，可替换原声音轨为旁白。
- 导出生产包 JSON、脚本 Markdown、自动粗剪、最终 MP4 和 SRT。
- 人工审核清单：事实、脚本、镜头、权利与交付确认。

## 架构

```mermaid
flowchart LR
    W[Next.js 创作工作台] -->|REST| A[FastAPI]
    A --> DB[(SQLite 开发 / PostgreSQL 生产)]
    A --> FS[本地文件系统 MVP / MinIO-S3 生产]
    A --> G[LangGraph 工作流]
    G --> L[OpenAI 兼容模型服务]
    A --> V[FFmpeg / FFprobe]
```

- 前端：Next.js、TypeScript，按照生产阶段组织界面。
- 后端：FastAPI 和 SQLAlchemy。开发环境自动建表；生产部署应改用 Alembic 迁移。
- 媒体：项目内便携 FFmpeg 会被自动发现；也可用 `FFMPEG_BIN` 覆盖。`FFPROBE_BIN` 可选，缺失时不影响渲染。
- 模型：默认 OpenAI 兼容端点与 `MiniMax-M3`，由管理员页面配置。密钥仅在服务器端加密保存。

## 核心实体

| 实体 | 作用 |
| --- | --- |
| `projects` / `subtitles` | 原片、字幕、项目状态 |
| `production_packages` / `workflow_runs` | AI 工作流输出与执行审计 |
| `script_versions` | 可编辑、可回退的解说稿 |
| `timeline_versions` | 可编辑镜头区间与旁白段落对应关系 |
| `voiceover_assets` | 录制或外部 TTS 旁白资产 |
| `rough_cuts` | AI 镜头匹配驱动的粗剪产物 |
| `render_jobs` | 最终 MP4/SRT 渲染记录 |
| `project_workspaces` | 画幅、字幕样式、生产阶段、审核状态 |

## 关键 API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/projects` | 创建项目并上传视频/SRT |
| `POST` | `/api/projects/{id}/generate` | 生成分析、首个脚本和时间线 |
| `GET/PATCH` | `/api/projects/{id}/workspace` | 获取或更新画幅、字幕样式、审核与阶段 |
| `POST` | `/api/projects/{id}/scripts` | 保存新脚本版本 |
| `POST` | `/api/projects/{id}/timelines` | 保存新时间线版本 |
| `POST` | `/api/projects/{id}/voiceovers` | 上传旁白 |
| `POST` | `/api/projects/{id}/rough-cuts` | 生成自动粗剪 |
| `POST` | `/api/projects/{id}/renders` | 渲染最终 MP4/SRT |
| `GET` | `/api/projects/{id}/renders/{render_id}/download` | 下载最终成片 |
| `GET` | `/api/projects/{id}/renders/{render_id}/subtitles` | 下载成片 SRT |

## 自动剪辑边界

自动粗剪与最终成片渲染都是真实 FFmpeg 执行流程。它们依据时间线截取并拼接原片，最终渲染还可做画幅裁切、旁白替换和字幕烧录。

不在当前个人版自动化范围的能力：在线影视下载、无授权素材获取、自动配音合成服务、自动 BGM 选择、转场/调色策略、剪映/PR 原生工程文件。这些需要选择具体供应商或目标工程格式后再接入，不能用模拟实现替代。

## 安全与合规

上传前必须确认拥有处理、分析和发布所需的合法权利。AI 结果不得替代人工的事实、版权和平台规则审核。生产部署还应增加认证、对象存储访问控制、审计、文件生命周期与 Alembic 迁移。
