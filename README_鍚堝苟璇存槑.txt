智塑小程序合并说明

1. 本项目已将“AI 面部分析”并入原 zhisu-miniapp-v2 项目。
2. 原有页面保留：首页、妆造方案、场景推荐、我的。
3. 面部分析入口沿用首页的“AI测脸”，对应 pages/analyze/index。
4. 新增结果页：pages/result/index。
5. 已附带 backend 后端目录，启动后端后即可联调。

后端启动：
cd backend
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

前端导入：
微信开发者工具导入项目根目录即可；若识别异常，也可直接导入当前目录。

接口地址：
app.js -> globalData.apiBaseUrl
本机开发者工具调试可用 http://127.0.0.1:8000
真机调试请改成电脑局域网 IPv4 地址，例如 http://192.168.1.8:8000

注意：
若项目放在 Windows 中文路径下，之前 OpenCV 可能会找不到 haarcascade 文件。
本合并版已经把 haarcascade_frontalface_default.xml 内置到 backend/app/assets 中，兼容性更好。
