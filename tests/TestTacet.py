import unittest
from config import config
from ok.test.TaskTestCase import TaskTestCase
from src.task.TacetTask import TacetTask
from src.task.account.DailyProgress import DailyProgress

config['debug'] = True


class TestTacet(TaskTestCase):
    task_class = TacetTask
    config = config

    def test_waveplate_balance_ignores_neighboring_counters_and_excludes_reserves_from_budget(self):
        for name, current, reserve in [('big_map', 125, 6), ('teleport_boss', 60, 246), ('path', 240, 60)]:
            with self.subTest(name=name):
                self.set_image(f'tests/images/{name}.png')
                self.assertEqual((current, reserve, current + reserve), self.task.get_stamina())
                journal = DailyProgress(self.task, None, {}, ['tacet'])
                self.assertEqual((current, 0, current), journal.run('tacet', self.task.get_stamina, limit=60))

    def test_find_treasure_icon(self):
        self.set_image('tests/images/treasure.png')
        treasure = self.task.find_treasure_icon()
        self.logger.info(f'find_treasure_icon1 {treasure}')
        self.assertIsNotNone(treasure)

        self.set_image('tests/images/treasure2.png')
        treasure = self.task.find_treasure_icon()
        self.logger.info(f'find_treasure_icon2 {treasure}')
        self.assertIsNotNone(treasure)

if __name__ == '__main__':
    unittest.main()
