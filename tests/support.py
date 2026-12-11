from copy import deepcopy
import unittest

from breakerwatch.rehearsal import LINE, PROFILE, fixture
from breakerwatch.workshop import Desk


class Shift(unittest.TestCase):
    def setUp(self):
        self.desk = Desk(':memory:')
        self.addCleanup(self.desk.store.db.close)
        self.desk.run('register', deepcopy(LINE))

    def use(self, command, *args):
        return self.desk.run(command, 'wing', *args)

    def open(self, name='evening', **configuration):
        return self.use('open', {**PROFILE, 'trial': name, **configuration})

    def load(self, labels, name='evening'):
        self.open(name)
        return self.use('submit', name, {'reviews': fixture(labels)})

    def practice(self, name='notice'):
        return self.use('order', {'order': name, 'operator': 'lead', 'reason': 'practice window'})['order']

    def start(self, name='item', lane='live'):
        return self.use('start', self.job(name, lane))

    def job(self, name='item', lane='live'):
        return {'job': name, 'lane': lane, 'text': 'watch cool quiet'}
