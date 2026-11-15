# SeedLit 公用版运行说明

公用版以 public_app.py 为入口。原有 app.py 是本地工作台，继续使用个人 SQLite 数据库。

## 本机试用

在 Windows 项目目录双击 start-public.bat，或从已安装依赖的环境运行：

~~~powershell
.\.venv\Scripts\python.exe -m streamlit run public_app.py --server.address 127.0.0.1 --server.port 8502 --server.headless true
~~~

打开 [本机检索页](http://127.0.0.1:8502)。三家公开数据源可能按来源限流。如需提高 OpenAlex 配额，在本机 .env 或托管平台的环境变量中设置 OPENALEX_API_KEY。可将项目里的 .env.public.example 或公用版压缩包里的 .env.example 复制为 .env。设置 CONTACT_EMAIL 后，OpenAlex 和 Crossref 请求会携带此联系邮箱。

## 运行在支持 Python 的服务器

如使用 Streamlit Community Cloud，将公用版压缩包解压后的源码提交到 GitHub。压缩包根目录带有供平台读取的 requirements.txt。创建应用时选择仓库、分支，并将入口设为 public_app.py。可在 Advanced settings 的 Secrets 中添加顶层 OPENALEX_API_KEY 和 CONTACT_EMAIL。[Community Cloud 部署文档](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)

选择支持长期 Python 进程和 WebSocket 的托管环境，安装 requirements-public.txt 依赖，启动 public_app.py。项目提供 Dockerfile，可用下列命令在容器中试跑。

~~~sh
docker build -t seedlit-public .
docker run --rm --env-file .env -p 127.0.0.1:8502:8501 seedlit-public
~~~

上述端口绑定用于本机试跑。如果没有 .env，省略 --env-file .env。部署到公网时，由托管平台或反向代理提供 HTTPS 和 WebSocket 转发，并根据预计流量设置入口的请求限额。应用单个进程最多同时接受两个检索，单轮最多三行、三十条结果。公开服务应指向 public_app.py。容器构建清单只复制公用版所需代码、模板和页面文字。

## 发布前核对

公开源码可使用 SeedLit-public.zip。把个人数据库、PDF、.env 和联网验收原始记录留在本机。发布方可在站点页面的版权说明中添加实际问题反馈渠道和部署日志说明。公用入口的依赖清单只包含检索及界面所需软件。若同时分发本地 PDF 工作台，确定项目许可证时应一并查看 PyMuPDF 的许可条款。[PyMuPDF 许可说明](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright)

