# 智塑 AI 妆造分析微信小程序（稳定开发版）

这是基于你当前上传版本整理出的稳定开发版。该版本保留原有小程序页面，并重点修复/增强了后端分析链路、模型状态显示和本地回退机制，适合作为后续真正完成项目的基线版本。

## 当前版本重点

- 保留微信小程序首页、AI测脸、妆造方案、场景推荐、我的页面。
- 后端使用 FastAPI，接口统一放在 `/api` 下。
- 新增 `/api/health`：检查后端是否正常运行。
- 新增 `/api/model-status`：查看当前是否配置大模型 API。
- 改造 `/api/analyze-face`：先做人脸检测，再按配置决定是否调用大模型。
- 未配置 API Key 时，自动使用本地规则分析。
- 大模型调用失败时，自动回退本地规则，避免演示中断。
- 前端 AI测脸页新增“后端与模型状态”卡片。
- 结果页改用本地缓存传递分析结果，避免 URL 参数过长导致跳转失败。

## 目录结构

```text
zhisu-ai-miniapp-stable/
├── app.js
├── app.json
├── app.wxss
├── pages/
├── utils/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   └── assets/
│   │       └── haarcascade_frontalface_default.xml
│   ├── requirements.txt
│   └── .env.example
├── start_backend.bat
├── .gitignore
└── README.md
```

## 后端启动

### 方式一：双击启动

在项目根目录双击：

```text
start_backend.bat
```

它会自动进入 `backend`，创建虚拟环境，安装依赖，并启动 FastAPI。

### 方式二：手动启动

```bash
cd backend
python -m venv .venv
.venv\Scriptsctivate
python -m pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

浏览器打开：

```text
http://127.0.0.1:8000/api/health
```

如果看到 `success: true`，说明后端启动成功。

## 微信开发者工具导入

直接导入本项目根目录，也就是能看到 `app.json` 的这一层目录。

默认后端地址在 `app.js`：

```js
apiBaseUrl: 'http://127.0.0.1:8000'
```

如果只在微信开发者工具模拟器中运行，通常可以先用 `127.0.0.1`。
如果要手机预览，需要改成电脑的局域网 IP，例如：

```js
apiBaseUrl: 'http://192.168.1.8:8000'
```

## 配置大模型 API

后端默认不强制依赖大模型。没有配置 `.env` 时，系统使用本地规则分析。

如需接入大模型：

1. 复制 `backend/.env.example` 为 `backend/.env`
2. 填写以下变量：

```text
LLM_PROVIDER=qwen
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_MODEL=你已开通的模型名称
LLM_API_KEY=你的API_KEY
LLM_TIMEOUT=30
```

也可以接入其他 OpenAI-compatible 服务，只要它支持 `/chat/completions` 格式。

## GitHub 注意事项

`.gitignore` 已经排除了：

- `.env`
- `.venv/`
- `backend/uploads/`
- `__pycache__/`

因此可以直接作为 GitHub 基线版本上传，但不要手动上传 `.env`。

## 建议下一步

1. 先确认后端能启动。
2. 再确认小程序 AI测脸页能显示“后端已连接”。
3. 上传照片，确认本地规则分析能返回结果。
4. 再配置大模型 API，确认模式从 `local-only` 变成 `llm+local-fallback`。
5. 上传 GitHub，提交为第一个稳定版本。


## Windows 启动后端说明

推荐在项目根目录双击：

```bat
start_backend.bat
```

或者在 VS Code 终端中运行：

```bat
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

如果浏览器打开 `http://127.0.0.1:8000/api/health` 能看到 `success: true`，说明后端启动成功。
