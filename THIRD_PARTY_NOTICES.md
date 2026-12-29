# 第三方依赖与许可证清单

本仓库的原创代码与合成数据由根目录 `LICENSE`（MIT）授权。安装、构建和判分时会使用以下公开开源包；它们保留各自许可证，本仓库不内嵌其源码。版本号来自本机实际安装元数据与锁文件，环境实测记录见 `EVIDENCE.md`。

| 依赖 | 实测版本 | 许可证 | 用途 |
|---|---|---|---|
| Python | 3.10.11 | PSF-2.0 | 后端、旧服务、判分器运行时 |
| FastAPI | 0.115.14 | MIT | HTTP 服务框架 |
| Starlette | 0.46.2 | BSD-3-Clause | FastAPI 的 ASGI 工具层（传递依赖） |
| Pydantic | 2.11.7 | MIT | 请求模型与校验 |
| pydantic-core | 2.33.2 | MIT | Pydantic 核心（传递依赖） |
| SQLAlchemy | 2.0.41 | MIT | 参考解的 ORM/Core 与 SQLite 事务封装 |
| Uvicorn | 0.35.0 | BSD-3-Clause | ASGI 服务器 |
| HTTPX | 0.28.1 | BSD-3-Clause | 判分器的 HTTP 客户端 |
| pytest | 8.4.1 | MIT | 判分器测试运行器 |
| Playwright（Python） | 1.51.0 | Apache-2.0 | 无头浏览器驱动 |
| SQLite | Python 3.10 内置（3.x） | Public Domain | 旧库与目标库 |
| Node.js | 24.22.3 / 24.12.0（两版本均实测） | MIT | 前端构建运行时 |
| pnpm | 11.28.5 | MIT | 前端依赖管理 |
| React | 18.3.1 | MIT | 工作台 UI |
| React DOM | 18.3.1 | MIT | 工作台渲染 |
| Vite | 5.4.14 | MIT | 前端构建 |
| @vitejs/plugin-react | 4.3.4 | MIT | React JSX 转译插件 |
| TypeScript | 5.7.2 | Apache-2.0 | 类型检查与源码语言 |
| @types/react | 18.3.12 | MIT | React 类型声明 |
| @types/react-dom | 18.3.1 | MIT | React DOM 类型声明 |
| esbuild | 0.21.5 | MIT | Vite 的打包/转译器（传递依赖，安装脚本仅下载自身平台二进制） |
| Microsoft Edge（本机） | 159.0.4402.78 | 专有免费软件 | 判分器使用的无头浏览器；不随仓库分发 |

## 未内嵌第三方内容

- 未使用真实公司数据集、第三方语料、模板截图、图标库或商用字体。界面图标为内联 SVG，文字使用系统字体栈。
- 旧库由 `legacy/seed.py` 合成生成，目标库由判分器在临时目录重新创建；仓库不提交含个人信息的数据库。
- `frontend/pnpm-lock.yaml` 固定了本清单中前端直接依赖与传递依赖的解析版本；Python 依赖由 `backend/requirements.txt` 与 `verifier/requirements.txt` 固定直接版本。

## 许可证文本获取

各开源包的完整许可证文本随对应发行包分发，也可从 PyPI、npm 或项目官方仓库获取：

- FastAPI / Pydantic / SQLAlchemy / React / Vite / TypeScript 官方仓库的 LICENSE；
- Starlette / Uvicorn / HTTPX 的 BSD-3-Clause 文本；
- Playwright 的 Apache-2.0 文本；
- Python 的 PSF License 文本。

本清单用于标识依赖与授权边界；不改变任何第三方许可证的适用条件。
