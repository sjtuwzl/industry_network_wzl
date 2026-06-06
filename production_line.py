"""
生产流程编排层 — 在 Factory 之上实现车辆/手机的完整产线流程

choreography（编排）说明：
  零件在场景中是"交叉"分布的：
    Shelf_A(左): Part_Car_Base, Part_Phone1/2
    Shelf_B(右): Part_Car_Frame, Part_Screen, Part_Camera_Module
  Car 在 A 线组装、Phone 在 B 线组装，因此必然需要 Robot_Put_Mid 跨线转运。

  Robot_Put_Mid 位于中心(0,-0.121)，臂展 ~0.25m。滑块开到内侧 (±0.18,-0.121)
  即可被 Mid 抓放，实现跨产线零件转移。

每个滑块同一时刻只承载一个零件（放置在滑块中心），保证抓放干净、不易失败。
"""

import time

# 放置高度（相对父物体局部 z）
Z_ON_SHUTTLE = 0.020       # 零件中心相对滑块原点的 z
Z_STACK = 0.012            # 组装时上层件相对底座的 z

# 出料口（世界 xy）
OUTPUT_BIN = {
    'OutputBin_A': (-0.671, -0.843),
    'OutputBin_B': (0.671, -0.843),
}
Z_BIN = 0.05               # 放入料箱的高度


class ProductionLine:
    """车辆 / 手机生产流程编排"""

    def __init__(self, factory):
        self.f = factory
        self.sim = factory.sim

    # ==========================================================
    # 原子操作
    # ==========================================================

    def route(self, shuttle_name, station, speed=None, label=None):
        """滑块运动到指定工位 (x, y)。station 可为站点名或 (x,y)。"""
        if isinstance(station, str):
            x, y = self.f.station(station)
        else:
            x, y = station
        tag = f' -> {label}' if label else ''
        print(f'  [滑块] {shuttle_name} 前往 ({x:+.3f},{y:+.3f}){tag}')
        self.f.shuttle(shuttle_name).move_to(x, y, speed)

    def _place_on_shuttle(self, arm, part, shuttle_h, offset=(0.0, 0.0)):
        """把已吸附的零件放到滑块上(支持局部 xy 偏移)，并 parent 到滑块。

        做法：先在世界系放到 (滑块xy+偏移, 滑块顶面)，parent=-1；
        再以 keep-world 方式 parent 到滑块，使局部坐标自动成为偏移量，
        随滑块一起运动。
        """
        sp = self.sim.getObjectPosition(shuttle_h, -1)
        tx, ty = sp[0] + offset[0], sp[1] + offset[1]
        target = [tx, ty, sp[2] + Z_ON_SHUTTLE]
        arm.place_at_position(target, parent_handle=-1, z_offset=0.0)
        # 重新挂到滑块(保持世界位姿) -> 局部坐标即偏移
        self.sim.setObjectParent(part, shuttle_h, True)

    def pick_to_shuttle(self, arm_name, part_name, shuttle_name,
                        offset=(0.0, 0.0)):
        """机械臂从零件实时位置抓取，放到滑块(可指定局部偏移)。"""
        arm = self.f.arm(arm_name)
        part = self.f.part_handle(part_name)
        shuttle_h = self.f.shuttle(shuttle_name).handle

        print(f'  [取放] {arm_name}: 抓取 {part_name} -> {shuttle_name}')
        part_pos = self.sim.getObjectPosition(part, -1)
        arm.pick_from_position(part_pos, part)
        self._place_on_shuttle(arm, part, shuttle_h, offset)
        arm.move_to_home()

    def cross_transfer(self, part_name, from_shuttle, to_shuttle,
                       offset=(0.0, 0.0)):
        """Robot_Put_Mid 跨线转运：从 from_shuttle 抓零件，放到 to_shuttle(可偏移)。"""
        arm = self.f.arm('Robot_Put_Mid')
        part = self.f.part_handle(part_name)
        to_h = self.f.shuttle(to_shuttle).handle

        print(f'  [跨线] Robot_Put_Mid: {part_name} '
              f'{from_shuttle} -> {to_shuttle}')
        part_pos = self.sim.getObjectPosition(part, -1)
        arm.pick_from_position(part_pos, part)
        self._place_on_shuttle(arm, part, to_h, offset)
        arm.move_to_home()

    def assemble(self, arm_name, part_name, onto_part_name, stack_z=Z_STACK):
        """组装：机械臂抓取 part，堆叠到 onto_part 上方并 parent 到 onto_part。

        stack_z 为相对底座的堆叠高度(多层组装时逐层抬高，避免重叠)。
        """
        arm = self.f.arm(arm_name)
        part = self.f.part_handle(part_name)
        onto = self.f.part_handle(onto_part_name)

        print(f'  [组装] {arm_name}: {part_name} 装到 {onto_part_name} 上')
        part_pos = self.sim.getObjectPosition(part, -1)
        arm.pick_from_position(part_pos, part)

        onto_pos = self.sim.getObjectPosition(onto, -1)
        target = [onto_pos[0], onto_pos[1], onto_pos[2] + stack_z]
        arm.place_at_position(target, parent_handle=onto, z_offset=stack_z)
        arm.move_to_home()

    def inspect(self, shuttle_name, camera_station, pause_steps=20):
        """质检：滑块开到摄像头工位并停顿。"""
        self.route(shuttle_name, camera_station, label='质检工位')
        print(f'  [质检] {shuttle_name} @ {camera_station} 停顿 {pause_steps} 步')
        self.f.step(pause_steps)

    def pick_to_bin(self, arm_name, part_name, bin_name):
        """取成品入库：抓取成品（含其子件）放入料箱。"""
        arm = self.f.arm(arm_name)
        part = self.f.part_handle(part_name)
        bx, by = OUTPUT_BIN[bin_name]

        print(f'  [入库] {arm_name}: {part_name} -> {bin_name}')
        part_pos = self.sim.getObjectPosition(part, -1)
        arm.pick_from_position(part_pos, part)
        arm.place_at_position([bx, by, Z_BIN],
                              parent_handle=-1, z_offset=0.0)
        arm.move_to_home()

    # ==========================================================
    # 完整产品流程
    # ==========================================================

    def produce_car(self):
        """车辆生产（A 线最终成型）。

        关键：底座与车架最终都在 Shuttle_A1 上。车架经 Robot_Put_Mid 跨线
        (B->A) 放到 Shuttle_A1 上(错位于底座旁)，再由 Robot_Assemble_Car
        堆叠到底座上。避免第二个滑块停到装配臂的工作区边缘。
        """
        print('\n========== 开始生产 Car ==========')

        # 1. Put_A: Part_Car_Base(Shelf_A) -> Shuttle_A1(中心)
        self.pick_to_shuttle('Robot_Put_A', 'Part_Car_Base', 'Shuttle_A1')

        # 2. Put_B: Part_Car_Frame(Shelf_B) -> Shuttle_B1(中心)
        self.pick_to_shuttle('Robot_Put_B', 'Part_Car_Frame', 'Shuttle_B1')

        # 3. 两滑块开到内侧转运点，进入 Robot_Put_Mid 工作区
        self.route('Shuttle_A1', 'transfer_A', label='A侧转运点(底座)')
        self.route('Shuttle_B1', 'transfer_B', label='B侧转运点(车架)')

        # 4. Mid 跨线：车架 Shuttle_B1 -> Shuttle_A1(错位放在底座旁)
        self.cross_transfer('Part_Car_Frame', 'Shuttle_B1', 'Shuttle_A1',
                            offset=(0.0, 0.06))

        # 5. 载有底座+车架的 Shuttle_A1 到装配工位
        self.route('Shuttle_A1', 'A_assemble', label='装车工位')

        # 6. Assemble_Car: 车架堆叠到底座上
        self.assemble('Robot_Assemble_Car', 'Part_Car_Frame', 'Part_Car_Base')

        # 7. 质检停顿
        self.inspect('Shuttle_A1', 'A_camera')

        # 8. 到取件工位
        self.route('Shuttle_A1', 'A_pick', label='取成品工位')

        # 9. Pick_Car 取成品入库
        self.pick_to_bin('Robot_Pick_Car', 'Part_Car_Base', 'OutputBin_A')

        # 10. 滑块归位
        self.route('Shuttle_A1', 'Shuttle_A1_home', label='归位')
        self.route('Shuttle_B1', 'Shuttle_B1_home', label='归位')
        print('========== Car 生产完成 ==========\n')

    def produce_phone(self):
        """手机生产（B 线最终成型）。

        要点：
          - Put 机械臂只能把零件放到停在其工位(顶端)的滑块上，
            因此每次装料前先把目标滑块开到 Put 工位。
          - 手机底座 Part_Phone1 在 Shelf_A，需经 Robot_Put_Mid 跨线(A->B)。
          - 屏幕/模组在 Shelf_B，由 Shuttle_B2 在 B_put 与装配区间往返摆渡，
            Robot_Assemble_Phone 逐层堆叠到手机底座上。
        """
        print('\n========== 开始生产 Phone ==========')

        # 1. Shuttle_A1 在 A 投料工位，Put_A 装手机底座 Phone1
        self.route('Shuttle_A1', 'A_put', label='A投料工位')
        self.pick_to_shuttle('Robot_Put_A', 'Part_Phone1', 'Shuttle_A1')

        # 2. 跨线 A->B：A1 携底座到内侧，空 B1 到内侧接料
        self.route('Shuttle_A1', 'transfer_A', label='A侧转运点(底座)')
        self.route('Shuttle_B1', 'transfer_B', label='B侧转运点(空)')
        self.cross_transfer('Part_Phone1', 'Shuttle_A1', 'Shuttle_B1')

        # 3. 底座滑块到 B 线装配工位
        self.route('Shuttle_B1', 'B_assemble', label='装机工位(底座)')

        # 4. 摄像头模组：Put_B 货架 -> Shuttle_B2(B_put) -> 摆渡 -> 组装
        self.route('Shuttle_B2', 'B_put', label='B投料工位')
        self.pick_to_shuttle('Robot_Put_B', 'Part_Camera_Module', 'Shuttle_B2')
        self.route('Shuttle_B2', (0.456, -0.30), label='装机工位(模组,错位)')
        self.assemble('Robot_Assemble_Phone', 'Part_Camera_Module',
                      'Part_Phone1', stack_z=0.012)

        # 5. 屏幕：同样路径，堆叠更高一层
        self.route('Shuttle_B2', 'B_put', label='B投料工位')
        self.pick_to_shuttle('Robot_Put_B', 'Part_Screen', 'Shuttle_B2')
        self.route('Shuttle_B2', (0.456, -0.30), label='装机工位(屏幕,错位)')
        self.assemble('Robot_Assemble_Phone', 'Part_Screen',
                      'Part_Phone1', stack_z=0.026)

        # 6. 质检停顿
        self.inspect('Shuttle_B1', 'B_camera')

        # 7. 到取件工位
        self.route('Shuttle_B1', 'B_pick', label='取成品工位')

        # 8. Pick_Phone 取成品入库
        self.pick_to_bin('Robot_Pick_Phone', 'Part_Phone1', 'OutputBin_B')

        # 9. 滑块归位
        self.route('Shuttle_B1', 'Shuttle_B1_home', label='归位')
        self.route('Shuttle_B2', 'Shuttle_B2_home', label='归位')
        self.route('Shuttle_A1', 'Shuttle_A1_home', label='归位')
        print('========== Phone 生产完成 ==========\n')
