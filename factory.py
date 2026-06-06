"""
工厂控制器 — 顶层编排的基础设施层

职责：
  - 连接 CoppeliaSim、加载双产线场景（自动处理中文路径问题）
  - 配置仿真参数（关闭动力学、stepping 模式）
  - 为 7 个机械臂构建 RobotArmController
  - 为 4 个滑块构建 ShuttleController
  - 维护站点坐标注册表（货架取料位、装配位、质检位、出料口、滑块工位、跨线转运点）

控制范式：纯 Python 数值 IK（不依赖场景自带 Lua 线程脚本）。
经探针验证：场景机械臂的自带线程脚本因缺少 pickupPart 子物体而启动即退出，
不会与本控制器争夺关节控制权。
"""

import os
import shutil
import tempfile
import time

from coppeliasim_zmqremoteapi_client import RemoteAPIClient

from robot_arm import RobotArmController
from shuttle_controller import ShuttleController

# ============================================================
# 仿真参数
# ============================================================
DT = 0.05
RENDER_DELAY = 0.01

# 7 个机械臂
ROBOT_NAMES = [
    'Robot_Put_A', 'Robot_Put_B', 'Robot_Put_Mid',
    'Robot_Assemble_Car', 'Robot_Assemble_Phone',
    'Robot_Pick_Car', 'Robot_Pick_Phone',
]

# 4 个滑块
SHUTTLE_NAMES = ['Shuttle_A1', 'Shuttle_A2', 'Shuttle_B1', 'Shuttle_B2']

# 工件（货架初始件）
PART_NAMES = [
    'Part_Car_Base', 'Part_Car_Frame',
    'Part_Phone1', 'Part_Phone2',
    'Part_Screen', 'Part_Camera_Module',
]

# ============================================================
# 关键工位坐标（世界系，单位 m，实测自 assembly_line.ttt）
# x: 左(-) / 右(+)   y: 上(+) / 下(-)
# ============================================================
Z_SHUTTLE_TOP = 0.092      # 滑块顶面（放件目标 z 基准）
Z_SAFE = 0.16              # 机械臂移动安全高度

STATIONS = {
    # 滑块初始/工位（同时作为放件参考点）
    'Shuttle_A1_home': (-0.331, 0.843),
    'Shuttle_A2_home': (-0.456, 0.343),
    'Shuttle_B1_home': (0.331, 0.843),
    'Shuttle_B2_home': (0.481, 0.393),

    # A 线工位 y 坐标（滑块沿 x=-0.331 主轨运动）
    'A_put':      (-0.331, 0.843),    # Put_A 投料工位
    'A_assemble': (-0.331, -0.121),   # 装车工位（与 Robot_Assemble_Car 同 y）
    'A_camera':   (-0.331, -0.602),   # A 线质检工位
    'A_pick':     (-0.331, -0.843),   # 取成品工位

    # B 线工位（滑块沿 x=+0.331 主轨运动）
    'B_put':      (0.331, 0.843),
    'B_assemble': (0.331, -0.121),
    'B_camera':   (0.331, -0.602),
    'B_pick':     (0.331, -0.843),

    # 跨线转运点：滑块开到内侧 (±0.18)，使 Robot_Put_Mid(中心,臂展0.25)可达
    'transfer_A': (-0.18, -0.121),    # A 侧转运滑块停靠
    'transfer_B': (0.18, -0.121),     # B 侧转运滑块停靠
}


class Factory:
    """双产线工厂总控"""

    def __init__(self, scene_path='scenes/assembly_line.ttt',
                 dt=DT, render_delay=RENDER_DELAY, auto_load=True):
        self.dt = dt
        self.render_delay = render_delay

        print('[Factory] 连接 CoppeliaSim ...')
        self.client = RemoteAPIClient()
        self.sim = self.client.require('sim')

        if auto_load:
            self._load_scene(scene_path)

        self._configure_sim()

        # MirobotIK 初始化需缓存运动链（调用 sim.step），必须先启动仿真
        self._started = False
        self.start()

        self.arms = {}
        self.shuttles = {}
        self.parts = {}
        self._build_controllers()

    # ----------------------------------------------------------
    # 场景加载与仿真配置
    # ----------------------------------------------------------

    def _load_scene(self, scene_path):
        """加载场景（仅当当前场景未加载装配线时）。

        - 中文路径会导致 sim.loadScene 报 file does not exist，故先复制到
          系统临时目录（纯英文路径）再加载。
        - 不使用 sim.closeScene()：它会在 GUI 弹出"是否保存"对话框并阻塞 API。
        - 复位依赖 _reset_if_running()：停止仿真时 CoppeliaSim 会自动把所有
          物体恢复到仿真前的初始状态。"""
        # 先停止仿真以复位物体位置
        self._reset_if_running()

        already = len(self.sim.getObjectsInTree(
            self.sim.handle_scene, self.sim.handle_all, 0))
        if already > 50:
            print(f'[Factory] 场景已加载（{already} 个对象），复位后复用')
            return

        abs_path = os.path.abspath(scene_path)
        if not os.path.exists(abs_path):
            raise FileNotFoundError(f'场景文件不存在: {abs_path}')

        safe_path = os.path.join(tempfile.gettempdir(),
                                 'assembly_line.ttt').replace('\\', '/')
        if os.path.abspath(safe_path) != abs_path:
            shutil.copyfile(abs_path, safe_path)
        print(f'[Factory] 加载场景: {safe_path}')
        self.sim.loadScene(safe_path)

    def _reset_if_running(self):
        """若上次仿真异常残留(仍在运行)，先停止以复位场景到初始状态。"""
        try:
            if self.sim.getSimulationState() != self.sim.simulation_stopped:
                print('[Factory] 检测到仿真仍在运行，先停止以复位 ...')
                self.sim.stopSimulation()
                for _ in range(100):
                    if (self.sim.getSimulationState()
                            == self.sim.simulation_stopped):
                        break
                    time.sleep(0.05)
        except Exception:
            pass

    def _configure_sim(self):
        """关闭动力学，启用 stepping 模式（与团队控制器一致）。"""
        self._reset_if_running()
        self.sim.setBoolParam(
            self.sim.boolparam_dynamics_handling_enabled, False)
        self.sim.setStepping(True)
        self.sim.setFloatParam(
            self.sim.floatparam_simulation_time_step, self.dt)

    # ----------------------------------------------------------
    # 控制器构建
    # ----------------------------------------------------------

    def _build_controllers(self):
        print('[Factory] 构建机械臂控制器 ...')
        for name in ROBOT_NAMES:
            self.arms[name] = RobotArmController(
                self.sim, name, self.dt, self.render_delay)

        print('[Factory] 构建滑块控制器 ...')
        for name in SHUTTLE_NAMES:
            handle = self.sim.getObject(f'/{name}')
            self.shuttles[name] = ShuttleController(
                self.sim, handle, name=name,
                dt=self.dt, render_delay=self.render_delay)

        print('[Factory] 缓存工件句柄 ...')
        for name in PART_NAMES:
            try:
                self.parts[name] = self.sim.getObject(f'/{name}')
            except Exception:
                print(f'  [WARN] 找不到工件 {name}')

    # ----------------------------------------------------------
    # 便捷访问
    # ----------------------------------------------------------

    def arm(self, name) -> RobotArmController:
        return self.arms[name]

    def shuttle(self, name) -> ShuttleController:
        return self.shuttles[name]

    def part_handle(self, name) -> int:
        return self.parts[name]

    def part_position(self, name) -> list:
        """工件实时世界坐标"""
        return self.sim.getObjectPosition(self.parts[name], -1)

    def station(self, name) -> tuple:
        """站点 (x, y) 坐标"""
        return STATIONS[name]

    # ----------------------------------------------------------
    # 仿真控制
    # ----------------------------------------------------------

    def start(self):
        if self._started:
            return
        print('[Factory] 启动仿真')
        self.sim.startSimulation()
        self._started = True

    def stop(self):
        print('[Factory] 停止仿真')
        self.sim.stopSimulation()
        self._started = False

    def step(self, n=1):
        for _ in range(n):
            self.sim.step()


if __name__ == '__main__':
    # 地基自检：连接、加载、构建全部控制器
    factory = Factory()
    print('\n=== 自检通过 ===')
    print(f'机械臂: {list(factory.arms.keys())}')
    print(f'滑块:   {list(factory.shuttles.keys())}')
    print(f'工件:   {list(factory.parts.keys())}')
    for name in PART_NAMES:
        if name in factory.parts:
            p = factory.part_position(name)
            print(f'  {name:20s} @ ({p[0]:+.3f}, {p[1]:+.3f}, {p[2]:+.3f})')
    factory.stop()
