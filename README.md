# Inspira · 图片灵感集

一个本地桌面图片灵感收集工具(Python + PySide6):导入图片、提取主色、借助 AI 自动生成描述/标签,并在本地图库中浏览、筛选与管理。所有数据保存在本地。

## 功能

- 图片导入、缩略图图库、大图预览(Lightbox)、裁剪
- 自动提取主色调
- AI 图片分析,生成提示词/标签(支持火山方舟、DeepSeek,OpenAI 兼容接口)
- 标签管理、图库检索
- 数据备份

## 环境要求

- Python 3.10+
- Windows(主要测试平台)

## 安装与运行

```bash
git clone https://github.com/Torren-x/Inspira.git
cd Inspira
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Windows 下也可直接双击 `start.bat`。

## 配置 AI

首次使用请在应用内「设置」中填写自己的 API Key(火山方舟 / DeepSeek)。Key 仅保存在本地 `data/app.db`,不会上传。

## 打包

```bash
pip install pyinstaller
python build_app.py
```

产物位于 `dist/Inspira/`。

## 数据说明

运行后会在项目目录生成 `data/`(数据库、图片、缩略图),已被 `.gitignore` 排除,请勿提交。

## 许可证

[MIT](LICENSE)。本项目依赖 PySide6(LGPL),分发打包版本时请遵守其许可证要求。
