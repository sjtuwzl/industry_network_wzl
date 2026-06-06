# 智能制造 AI Agent 系统（Project-1）

本项目基于 CoppeliaSim 双产线装配场景，实现了：

- 执行层：车辆与手机的完整生产流程（抓取、跨线转运、装配、质检、入库）
- Agent 层：本地千问小模型（Ollama）驱动的自然语言规划与调用

目标是让新同学在一台全新电脑上，按照本文从零完成部署和运行。

---

## 1. 项目结构

```text
Project-1/
├── factory.py              # 工厂总控：连接仿真、加载场景、构建7臂4滑块控制器
├── production_line.py      # 业务编排：原子技能 + produce_car/produce_phone
├── run_demo.py             # 演示入口：car / phone / all
├── agent.py                # 本地千问 Agent（自然语言 -> JSON计划 -> 执行）
├── robot_arm.py            # 机械臂控制器（pick/place/move）
├── mirobot_ik.py           # 纯 Python 数值逆运动学
├── shuttle_controller.py   # 滑块控制器（梯形速度规划）
├── scene_config.py         # 场景参数
├── scenes/assembly_line.ttt
├── models/*.ttm
└── README.md
```

---

## 2. 环境要求（Windows）

推荐配置：

- 操作系统：Windows 10/11
- Python：3.9-3.11（建议 Anaconda 或 venv）
- CoppeliaSim：Edu 4.10.x（可用 portable）
- Ollama：最新版（用于本地千问模型）

---

## 3. 从零安装步骤

### 3.1 获取代码

如果你已经拿到压缩包，解压即可。  
如果你用 git：

```powershell
git clone <你的仓库地址>
cd "Project-1"
```

### 3.2 创建 Python 环境（推荐）

使用 conda：

```powershell
conda create -n project1 python=3.10 -y
conda activate project1
```

或使用 venv：

```powershell
python -m venv .venv
.venv\Scripts\activate
```

### 3.3 安装 Python 依赖

```powershell
pip install coppeliasim-zmqremoteapi-client numpy openai
```

### 3.4 安装 CoppeliaSim

1. 下载 CoppeliaSim Edu（4.10.x）
2. 解压后运行 `coppeliaSim.exe`
3. 首次启动时允许必要权限

说明：运行脚本前只需打开 CoppeliaSim，保持窗口开启，空场景即可。

### 3.5 安装 Ollama 与下载模型

1. 安装 Ollama（Windows 安装包）
2. 打开 PowerShell，拉取模型：

```powershell
ollama pull qwen2.5:3b
```

低配机器可改用：

```powershell
ollama pull qwen2.5:1.5b
```

3. 启动服务（通常系统会后台自动启动；若未启动再手动执行）：

```powershell
ollama serve
```

如果提示端口 11434 被占用，通常表示 Ollama 已在运行，可直接继续。

---

## 4. 快速验证（先确保基础链路正常）

### 4.1 验证 Ollama

```powershell
ollama list
ollama run qwen2.5:3b "你好，请只回复ok"
```

### 4.2 验证仿真执行层（不走 Agent）

先打开 CoppeliaSim，再执行：

```powershell
cd "D:\大三下\工业\Project-1"
python run_demo.py car
python run_demo.py phone
python run_demo.py all
```

如果这三条能跑通，说明底层控制与场景均正常。

---

## 5. 运行本地千问 Agent

### 5.1 启动顺序（重要）

1. 打开 CoppeliaSim（保持开启）
2. 确认 Ollama 服务可用
3. 运行 Agent

```powershell
cd "D:\大三下\工业\Project-1"
python agent.py
```

### 5.2 示例输入

- `生产一台车`
- `生产一台手机`
- `先做手机再做车辆`

退出：

- `exit`

### 5.3 模型配置位（作业要求）

`agent.py` 已支持以下环境变量：

```powershell
$env:BASE_MODEL="qwen2.5:3b"
$env:BASE_URL="http://localhost:11434/v1"
$env:API_KEY="ollama"
python agent.py
```

---

## 6. 常见问题与处理

### 6.1 `ollama` 命令找不到

现象：

```text
ollama : 无法将“ollama”项识别为 cmdlet...
```

处理：

1. 重新打开终端再试
2. 执行 `where.exe ollama` 检查路径
3. 必要时重装 Ollama 或手动补 PATH

### 6.2 `ollama serve` 报端口占用

现象：

```text
listen tcp 127.0.0.1:11434: bind: Only one usage ...
```

含义：Ollama 已经在运行，不是错误。继续执行 `ollama list` 或直接跑 `agent.py`。

### 6.3 `agent.py` 卡在连接 CoppeliaSim

处理：

1. 确认 CoppeliaSim 已打开
2. 避免场景弹窗阻塞
3. 重新执行：

```powershell
Get-Process python -ErrorAction SilentlyContinue | Stop-Process -Force
python agent.py
```

### 6.4 连续生产时后续抓取失败（IK 超距）

原因：当前场景零件数量有限，第一轮生产后零件已被移走；再次执行同样产品会缺料。  
建议：每轮演示后重启 `agent.py` 让场景复位，或使用单轮演示口令。

---

## 7. 演示建议流程（课堂答辩）

推荐现场顺序：

1. 展示本地模型：`ollama list`
2. 展示配置位：`BASE_MODEL / BASE_URL / API_KEY`
3. 跑 `python agent.py`
4. 输入自然语言：`先做手机再做车辆`
5. 展示控制台计划输出 + 仿真动作过程

建议准备 3 条保底口令：

- `生产一台车`
- `生产一台手机`
- `先做手机再做车辆`

---

## 8. 进阶开发建议

- 扩展 Agent 工具：从宏技能扩展到原子技能（`route`、`assemble` 等）
- 增加参数白名单与异常恢复策略
- 增加补料/库存机制，支持真正多轮连续生产
- 接入碰撞规避逻辑（防滑块穿模加分项）

---

## 9. 许可证与说明

本项目用于课程作业与教学演示。  
若在其他机器运行，请确保 CoppeliaSim、Python 依赖和 Ollama 均按本文完成安装。
