import struct
import unittest

from tools.emulate_switch_controller import (
    ONE_G, REPORT_SIZE, SwitchController, create_event, flash_memory,
)
from tools.test_linux_controller import data_request


def subcommand(identifier: int, arguments: bytes = b"") -> bytes:
    return bytes([0x01, 0, 0, 1, 0x40, 0x40, 0, 1, 0x40, 0x40, identifier]) + arguments + bytes(20)


class SwitchEmulatorTests(unittest.TestCase):
    def test_device_info_identifies_a_pro_controller(self):
        reply = SwitchController().reply(subcommand(0x02))
        self.assertEqual(len(reply), REPORT_SIZE)
        self.assertEqual((reply[0], reply[13], reply[14]), (0x21, 0x82, 0x02))
        self.assertEqual(reply[17], 0x03)

    def test_memory_reads_echo_their_address(self):
        request = struct.pack("<IB", 0x6020, 24)
        reply = SwitchController().reply(subcommand(0x10, request))
        self.assertEqual(reply[15:20], request)
        self.assertEqual(reply[20:44], flash_memory()[0x6020:0x6038])

    def test_user_calibration_is_absent(self):
        self.assertEqual(set(flash_memory()[0x8010:0x8040]), {0xFF})

    def test_motion_reports_gravity_then_rotation(self):
        controller = SwitchController()
        report = controller.input_report()
        self.assertEqual((len(report), report[0]), (REPORT_SIZE, 0x30))
        for value, expected in zip(struct.unpack_from("<6h", report, 13), (0, 0, ONE_G, 0, 0, 0)):
            self.assertAlmostEqual(value, expected, delta=2)
        controller.rotating = True
        self.assertGreater(struct.unpack_from("<6h", controller.input_report(), 13)[5], 1000)

    def test_the_sensor_is_never_perfectly_still(self):
        controller = SwitchController()
        readings = {struct.unpack_from("<6h", controller.input_report(), 13)[3] for _ in range(20)}
        self.assertGreater(len(readings), 1)

    def test_reports_without_a_reply_are_ignored(self):
        self.assertIsNone(SwitchController().reply(bytes([0x10]) + bytes(20)))

    def test_messages_have_the_sizes_of_their_protocols(self):
        self.assertEqual(struct.unpack_from("<I", create_event())[0], 11)
        self.assertEqual(len(create_event()), 4 + 128 + 64 + 64 + 2 + 2 + 16 + 4096)
        self.assertEqual(len(data_request(1)), 28)


if __name__ == "__main__":
    unittest.main()
