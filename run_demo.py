"""
顶层编排演示入口

用法：
    python run_demo.py car      # 只生产车辆
    python run_demo.py phone    # 只生产手机
    python run_demo.py all      # 依次生产车辆 + 手机（默认）

前置：CoppeliaSim 已启动（空场景即可，脚本会自动加载 assembly_line.ttt）。
"""

import sys

from factory import Factory
from production_line import ProductionLine


def main(mode='all'):
    factory = Factory()
    line = ProductionLine(factory)

    try:
        if mode in ('car', 'all'):
            line.produce_car()
        if mode in ('phone', 'all'):
            line.produce_phone()

        print('\n=== 最终状态检查 ===')
        for name in factory.parts:
            p = factory.part_position(name)
            print(f'  {name:20s} @ ({p[0]:+.3f},{p[1]:+.3f},{p[2]:+.3f})')

        factory.step(20)
    finally:
        factory.stop()


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'all'
    main(mode)
