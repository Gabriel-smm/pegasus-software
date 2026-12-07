"""Unit tests for old_link.py (sender/receiver behaviour).

These show the bugs of the old protocol (phoenix-software @ cee4ba0).
Tests for new_link.py will be added here once it is implemented.
"""
import unittest

from old_link import OldSender, OldReceiver
from workload import Event, COMMAND, HEADER_BYTES, PAYLOAD_BYTES

CMD_SIZE = HEADER_BYTES + PAYLOAD_BYTES[COMMAND]


def command(uid, t_ms=0):
    return Event(t_ms, uid, COMMAND, CMD_SIZE)


class OldLinkTests(unittest.TestCase):

    def test_overflow_stops_sending(self):
        sender = OldSender(id_bits=8)       # only IDs 0..255 can be packed
        for uid in range(300):
            sender.submit(command(uid), 0)
        sent = sender.poll(0)

        self.assertEqual([p.msg_id for p in sent], list(range(256)))
        self.assertEqual(sender.pack_errors, 44)
        self.assertEqual(sender.take_failed(), [])      # nobody is told

        # The 44 lost messages are never resent either.
        resent = []
        for now in range(10, 60_000, 10):
            resent += sender.poll(now)
        self.assertTrue(all(p.uid < 256 for p in resent))

    def test_duplicate_dropped_but_acked(self):
        sender, receiver = OldSender(), OldReceiver()
        sender.submit(command(0), 0)
        pkt = sender.poll(0)[0]

        deliver1, ack1 = receiver.on_packet(pkt, 50)
        deliver2, ack2 = receiver.on_packet(pkt, 60)    # same packet again

        self.assertTrue(deliver1)
        self.assertFalse(deliver2)
        self.assertEqual(ack1.ack_of, pkt.msg_id)
        self.assertEqual(ack2.ack_of, pkt.msg_id)       # still ACKed
        self.assertNotEqual(ack1.msg_id, ack2.msg_id)   # each ACK uses a new rover ID

    def test_restart_reused_ids_dropped(self):
        receiver = OldReceiver()
        before = OldSender(incarnation=0)
        for uid in range(3):
            before.submit(command(uid), 0)
        for pkt in before.poll(0):
            self.assertTrue(receiver.on_packet(pkt, 50)[0])

        after = OldSender(incarnation=1)                # restart: IDs start at 0 again
        after.submit(command(100), 1000)
        pkt = after.poll(1000)[0]
        self.assertEqual(pkt.msg_id, 0)

        deliver, ack = receiver.on_packet(pkt, 1050)
        self.assertFalse(deliver)                       # new message dropped as a duplicate
        self.assertIsNotNone(ack)                       # ...but ACKed

        # The new sender believes it was delivered, so it is never resent.
        after.on_ack(ack, 1100)
        resent = []
        for now in range(1010, 10_000, 10):
            resent += after.poll(now)
        self.assertEqual(resent, [])
        self.assertEqual(after.take_failed(), [])

    def test_rover_ack_overflow(self):
        receiver = OldReceiver(id_bits=8)
        sender = OldSender(id_bits=16)
        for uid in range(257):
            sender.submit(command(uid), 0)
        acks = [receiver.on_packet(p, 50)[1] for p in sender.poll(0)]

        self.assertIsNotNone(acks[255])
        self.assertIsNone(acks[256])                    # 257th ACK cannot be packed

    def test_one_resend_per_second(self):
        sender = OldSender()
        for uid in range(5):
            sender.submit(command(uid), 0)
        sender.poll(0)                                  # first send, starts the timer

        resends = {}
        for now in range(10, 5010, 10):
            for pkt in sender.poll(now):
                resends[now] = pkt.msg_id
        # Exactly one message per second, oldest first.
        self.assertEqual(resends, {1000: 0, 2000: 1, 3000: 2, 4000: 3, 5000: 4})


if __name__ == "__main__":
    unittest.main()
