# FilmAgent AI

面向个人影视解说创作者的完整生产工作台：从原片、字幕和剧情理解，到可编辑脚本、剪辑时间线、旁白、自动粗剪、最终成片渲染、审核和交付下载。

- [完整技术设计](docs/TECHNICAL_DESIGN.md)
- [任务与后续路线](docs/DEVELOPMENT_TASKS.md)

## 当前能力

1. 上传原片与 SRT 字幕，或先创建仅字幕项目。
2. 生成剧情分析、人物关系、三幕结构、关键节点、导演方案、解说稿和镜头匹配。
3. 将结果保存为脚本版本和时间线版本，手工修改后保存新版本。
4. 按镜头匹配生成自动粗剪 MP4。
5. 上传录制/TTS 旁白，配置字幕样式。
6. 从时间线渲染 9:16、16:9、1:1 最终成片，支持旁白替换原音和字幕烧录。
7. 下载生产包 JSON、脚本 Markdown、自动粗剪、最终 MP4 和 SRT。
8. 完成人工事实、脚本、镜头、权利和发布审核。

## 本地运行

要求：Python 3.11+、Node 20+。项目会优先自动使用 `tools/ffmpeg/node_modules/ffmpeg-static/ffmpeg.exe`；也可以在 `.env` 配置自己的 `FFMPEG_BIN`。

```powershell
Copy-Item .env.example .env

Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
$env:HTTP_PROXY='http://127.0.0.1:7897'
$env:HTTPS_PROXY='http://127.0.0.1:7897'
pip install -r requirements.txt --index-url https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn
uvicorn app.app_server:app --host 127.0.0.1 --port 8000
```

另开一个终端：

```powershell
Set-Location frontend
$env:HTTP_PROXY='http://127.0.0.1:7897'
$env:HTTPS_PROXY='http://127.0.0.1:7897'
npm.cmd install --registry=https://registry.npmmirror.com
npm.cmd run dev -- --hostname 127.0.0.1 --port 3000
```

打开 `http://127.0.0.1:3000`。浏览器请求由 Next.js 同源代理转发到 API；API 文档为 `http://127.0.0.1:8000/docs`。

## 一键启动

Double-click `Start-FilmAgent.cmd`, or run this from the project root:

```powershell
.\Start-FilmAgent.ps1
```

The launcher chooses unused local ports, starts the FastAPI and Next.js services, verifies the frontend proxy and API health, then opens the app. Logs and the latest launch record are saved under `data\runtime`.
## 模型设置

默认使用 OpenAI 兼容接口，默认目标为：

- Base URL：`https://api.moreai.cloud/v1`
- 模型：`MiniMax-M3`

打开工作台的“模型设置”填写 Base URL、模型和 API Key。配置密钥前需要生成并写入 `.env`：

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

将输出填入 `SETTINGS_ENCRYPTION_KEY`。真实 API Key 不应写入代码、README、`.env.example` 或提交记录。未配置模型时，系统生成明确标记的开发模板，仅用于验证流程，不可当作正式内容发布。

自动旁白使用 MOSS 的 POST /v1/audio/speech。在 .env 设置 MOSS_API_KEY，可按需设置 MOSS_TTS_VOICE_ID；模型固定为 MOSS-TTS，结果以 MP3 二进制接收并由 FilmAgent 对齐到时间线。

## 验证

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest -q

Set-Location ..\frontend
npm.cmd run build
```

## 版权与责任

上传前必须确认拥有处理、分析和后续使用视频所需的合法权利。系统生成的剧情、脚本、镜头匹配和成片均需要人工审核；创作者应自行确认事实准确性、版权合规和发布平台规则。
