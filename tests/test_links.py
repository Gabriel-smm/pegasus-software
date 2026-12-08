"""Unit tests for old_link.py (sender/receiver behaviour).

OldLinkTests show the bugs of the old protocol (phoenix-software @ cee4ba0).
NewLinkTests show how new_link.py fixes each of them.
"""
import unittest

from old_link import OldSender, OldReceiver
from new_link import (NewSender, NewReceiver, seq_next, seq_newer,
                      MAX_TRIES, WINDOW, SEQ_MOD)
from workload import Event, COMMAND, DRIVE, HEADER_BYTES, PAYLOAD_BYTES

CMD_SIZE = HEADER_BYTES + PAYLOAD_BYTES[COMMAND]
DRIVE_SIZE = HEADER_BYTES + PAYLOAD_BYTES[DRIVE]


def command(uid, t_ms=0):
    return Event(t_ms, uid, COMMAND, CMD_SIZE)


def drive(uid, t_ms=0):
    return Event(t_ms, uid, DRIVE, DRIVE_SIZE)


def resend_times(sender, start, end):
    """Poll every 10 ms in [start, end) and map time -> msg_ids sent."""
    sent = {}
    for now in range(start, end, 10):
        pkts = sender.poll(now)
        if pkts:
            sent[now] = [p.msg_id for p in pkts]
    return sent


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


class NewLinkTests(unittest.TestCase):

    def test_seq_helpers_wrap(self):
        self.assertEqual(seq_next(SEQ_MOD - 1), 0)
        self.assertTrue(seq_newer(0, SEQ_MOD - 1))      # 0 comes right after 65535
        self.assertFalse(seq_newer(SEQ_MOD - 1, 0))
        self.assertTrue(seq_newer(5, 3))
        self.assertFalse(seq_newer(3, 5))
        self.assertFalse(seq_newer(7, 7))

    def test_seq_wraps_without_losing_messages(self):
        sender = NewSender()
        for uid in range(SEQ_MOD + 10):
            sender.submit(drive(uid), 0)
        sent = sender.poll(0)
        self.assertEqual(len(sent), SEQ_MOD + 10)       # nothing lost to overflow
        self.assertEqual([p.msg_id for p in sent[-11:]], [SEQ_MOD - 1] + list(range(10)))

    def test_duplicate_dropped_but_acked(self):
        sender, receiver = NewSender(), NewReceiver()
        sender.submit(command(0), 0)
        pkt = sender.poll(0)[0]

        deliver1, ack1 = receiver.on_packet(pkt, 50)
        deliver2, ack2 = receiver.on_packet(pkt, 60)

        self.assertTrue(deliver1)
        self.assertFalse(deliver2)
        self.assertEqual(ack1.ack_of, pkt.msg_id)
        self.assertEqual(ack2.ack_of, pkt.msg_id)

    def test_restart_new_session_is_delivered(self):
        receiver = NewReceiver()
        before = NewSender(incarnation=0)
        for uid in range(3):
            before.submit(command(uid), 0)
        old_acks = [receiver.on_packet(p, 50)[1] for p in before.poll(0)]

        after = NewSender(incarnation=1)                # IDs start at 0 again...
        after.submit(command(100), 1000)
        pkt = after.poll(1000)[0]
        self.assertEqual(pkt.msg_id, 0)

        # ...but a late ACK from the old session does not count.
        after.on_ack(old_acks[0], 1010)
        self.assertIn(0, after.pending)

        deliver, ack = receiver.on_packet(pkt, 1050)
        self.assertTrue(deliver)                        # window was reset
        after.on_ack(ack, 1100)
        self.assertEqual(after.pending, {})

    def test_backoff_then_reported_failed(self):
        sender = NewSender()
        sender.submit(command(7), 0)
        sender.poll(0)
        sent = resend_times(sender, 10, 20_000)
        self.assertEqual(sorted(sent), [300, 900, 2100, 4100, 6100, 8100, 10100])
        self.assertEqual(len(sent) + 1, MAX_TRIES)      # first send + resends
        self.assertEqual(sender.take_failed(), [7])
        self.assertEqual(sender.take_failed(), [])      # reported once
        self.assertEqual(sender.state_size(), 0)

    def test_acked_command_not_resent(self):
        sender, receiver = NewSender(), NewReceiver()
        sender.submit(command(0), 0)
        _, ack = receiver.on_packet(sender.poll(0)[0], 50)
        sender.on_ack(ack, 100)
        self.assertEqual(resend_times(sender, 10, 20_000), {})
        self.assertEqual(sender.take_failed(), [])
        self.assertEqual(sender.state_size(), 0)        # lazy heap entry gone too

    def test_drives_sent_once_and_not_acked(self):
        sender, receiver = NewSender(), NewReceiver()
        sender.submit(drive(0), 0)
        pkt = sender.poll(0)[0]
        self.assertEqual(resend_times(sender, 10, 20_000), {})
        self.assertEqual(receiver.on_packet(pkt, 50), (True, None))
        self.assertEqual(sender.state_size(), 0)

    def test_older_drive_dropped(self):
        sender, receiver = NewSender(), NewReceiver()
        sender.submit(drive(0), 0)
        sender.submit(drive(1), 0)
        first, second = sender.poll(0)
        self.assertTrue(receiver.on_packet(second, 50)[0])
        self.assertFalse(receiver.on_packet(first, 60)[0])   # arrived late: stale

    def test_receiver_state_bounded(self):
        sender, receiver = NewSender(), NewReceiver()
        for uid in range(5 * WINDOW):
            sender.submit(command(uid), 0)
        for pkt in sender.poll(0):
            receiver.on_packet(pkt, 50)
        self.assertEqual(receiver.state_size(), WINDOW)


if __name__ == "__main__":
    unittest.main()
