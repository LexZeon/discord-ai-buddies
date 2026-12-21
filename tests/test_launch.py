"""No live bot or window is started by this test."""
import sys
import unittest
from uuid import uuid4

@unittest.skipUnless(sys.platform=="win32","Windows shortcut")
class LaunchTests(unittest.TestCase):
    def test_online_launch_notifies_one_instance(self):
        from desktop import LaunchSignal
        name="buddies-test-"+uuid4().hex
        first=LaunchSignal(name)
        self.addCleanup(first.close)
        self.assertFalse(first.existing)
        second=LaunchSignal(name)
        self.addCleanup(second.close)
        self.assertTrue(second.existing)
        second.request(True)
        self.assertEqual(first.read(),(True,True))
        self.assertEqual(first.read(),(False,False))
        second.request(False)
        self.assertEqual(first.read(),(True,False))
        self.assertEqual(first.read(),(False,False))
