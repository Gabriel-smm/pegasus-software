"""Old Domer Rover link logic, reproduced from phoenix-software.

This module mirrors phoenix-software @ cee4ba0 (Dec 27, 2025), folder
radio_comms/hieroglyphics/ (message.py, scheduler.py, messageProcessor.py,
roverComms.py, baseStationComms.py, concurrentSet.py, messageQueue.py).
That is the version BEFORE the UDP / capped-retransmission-queue changes.

OldSender is the base station, OldReceiver is the rover. They copy the
BEHAVIOUR of the original message handling, not its I/O, so the old logic
can be scored against the redesign on the same traces and scenarios.

Interface required by sim.py:

    Sender
        submit(event, now_ms)        the UI hands over a new message (workload.Event)
        poll(now_ms) -> [Packet]     packets to put on the air now (new + resends)
        on_ack(packet, now_ms)       an ACK arrived from the rover
        take_failed() -> [uid]       uids given up on since the last call
        state_size() -> int          entries held in tracking structures

    Receiver
        on_packet(packet, now_ms) -> (deliver: bool, ack: Packet | None)
                                     deliver=True passes the message to the rover app
        state_size() -> int

Reproduced behaviours
---------------------
1. ID counter (message.py: Message.__init__). Every new message, ACKs
   included, takes the next value of a counter that starts at 0 and never
   wraps. The ID is packed with struct.pack(">H", ...), so once the counter
   reaches 2**16 packing raises. scheduler.py: sendMessages catches that
   exception and prints it, so the message is silently never sent. It is
   also never retried, because the append to retransmissionQueue comes
   after the failed write.
2. The rover has its own counter for its ACKs (messageProcessor.py:
   generateAcknowledgment creates a new Message for every ACK). It makes one
   ACK per received message, duplicates included, so it runs out FASTER than
   the base station's counter. Past the limit, ACKs silently stop being sent.
3. Receiver dedup (roverComms.py: process_messages). alreadyProcessedMessages
   is a set that never forgets. The ACK is built BEFORE the dedup check, so
   a message whose ID was already seen is dropped but still ACKed.
4. Sender ACK tracking (scheduler.py: handleAcknowledgment /
   wasMessageAcknowledged). acknowledgedMessageIDs never forgets and is
   checked by ID only.
5. Sending and resends (scheduler.py: sendMessages). New messages are sent
   in FIFO order. Every non-ACK message sent is appended to
   retransmissionQueue. Once per second (one global timer, not a timer per
   message), RETRANSMISSION_COUNTER = 1 entry is popped from the front: if it
   was not acknowledged it is resent and appended to the back, otherwise it
   is dropped. The slot is used up either way. The sender never gives up, and
   drive commands are handled like everything else.
6. Restart. A restarted sender starts IDs at 0 again and there is no session
   ID, so the rover drops the reused IDs as duplicates (but ACKs them), and
   the new sender takes those ACKs as proof of delivery. ACKs from the old
   incarnation that arrive after the restart also mark reused IDs as
   acknowledged in the new sender.

Simplifications
---------------
- No serial port, sockets, threads, sleeps or real clock. "Once per second"
  is measured with now_ms (sim.py calls poll every 10 ms).
- No serial framing or checksum, and no busy loop. The real scheduler sends
  one 'all' message per pass of its weighted round robin ({'all': 1,
  'acknowledgment': 5} on the base station), but it makes thousands of passes
  per 10 ms, so poll() just sends everything that is queued. The simulator
  has one data topic, so a single FIFO stands in for the topic queues.
- Message.message_count is class-level in the original. Here each object
  keeps its own counter, so the two sides are independent and a restart
  (a new OldSender) starts again at 0, as a new process would.
- id_bits sets the ID space (default 16 = the real ">H"). A smaller value
  (e.g. 8) makes overflow show up in short runs.
- The original prints the packing error. Here it is counted in
  pack_errors instead, so the demo output stays readable.
- The rover queues its ACKs on its 'acknowledgment' topic. Here the ACK is
  handed back to the simulator right away.
- Only base -> rover data is simulated, so the base station never ACKs
  anything and its counter only counts its own messages.
- Message purposes are not modelled: a delivered packet stands for "the
  rover's message processor handled it".
- Session is always 0 (the old protocol has none). pkt.uid is only the
  simulator's scoring payload and is never read here.
"""
from collections import deque

from sim import Packet, make_ack
from workload import ACK

RETRANSMISSION_COUNTER = 1      # mirrors scheduler.py: Scheduler.RETRANSMISSION_COUNTER
RESEND_PERIOD_MS = 1000         # mirrors scheduler.py: "if time.time() - start < 1"


class OldSender:
    """Base station side: message.py counter + scheduler.py Scheduler."""

    def __init__(self, incarnation=0, id_bits=16):
        # incarnation is ignored: the old protocol has no session id.
        self.id_limit = 2 ** id_bits        # struct.pack(">H", id) fails at this value
        self.message_count = 0              # mirrors message.py: Message.message_count
        self.outbox = deque()               # mirrors scheduler.py: self.messages['all']
        self.retransmission_queue = deque() # mirrors scheduler.py: self.retransmissionQueue
        self.acknowledged_ids = set()       # mirrors scheduler.py: self.acknowledgedMessageIDs
        self.timer_start_ms = None          # mirrors scheduler.py: start = time.time()
        self.pack_errors = 0                # messages lost to the ">H" overflow

    def submit(self, event, now_ms):
        # mirrors userInterface.py: Message(new=True, ...) then scheduler.addMessage().
        # The ID is taken when the message is created, not when it is sent.
        msg_id = self.message_count
        self.message_count += 1             # mirrors message.py: never wraps
        self.outbox.append(Packet(0, msg_id, event.kind, event.size, uid=event.uid))

    def poll(self, now_ms):
        # mirrors scheduler.py: sendMessages (one pass of the loop)
        if self.timer_start_ms is None:
            self.timer_start_ms = now_ms    # the timer starts when the scheduler starts

        out = []

        # New messages from the topic queue.
        while self.outbox:
            msg = self.outbox.popleft()
            if msg.msg_id >= self.id_limit:
                # mirrors message.py: get_as_bytes -> struct.error, caught and
                # printed in sendMessages. It is never added to the
                # retransmission queue, so it is gone for good.
                self.pack_errors += 1
                continue
            out.append(msg)
            if msg.kind != ACK:
                self.retransmission_queue.append(msg)

        # Once per second, look at the front of the retransmission queue.
        if now_ms - self.timer_start_ms < RESEND_PERIOD_MS:
            return out
        self.timer_start_ms = now_ms
        limit = min(RETRANSMISSION_COUNTER, len(self.retransmission_queue))
        for _ in range(limit):
            msg = self.retransmission_queue.popleft()
            if not self.was_message_acknowledged(msg):
                out.append(msg)                         # resend
                self.retransmission_queue.append(msg)   # back of the line
            # if it was acknowledged it is simply dropped
        return out

    def was_message_acknowledged(self, msg):
        # mirrors scheduler.py: wasMessageAcknowledged (checks the ID only)
        return msg.msg_id in self.acknowledged_ids

    def on_ack(self, packet, now_ms):
        # mirrors messageProcessor.py: handleAcknowledgment -> scheduler.handleAcknowledgment
        self.acknowledged_ids.add(packet.ack_of)

    def take_failed(self):
        return []                           # the old protocol never reports failures

    def state_size(self):
        return len(self.acknowledged_ids) + len(self.retransmission_queue)


class OldReceiver:
    """Rover side: roverComms.py process_messages + messageProcessor.py ACKs."""

    def __init__(self, id_bits=16):
        self.id_limit = 2 ** id_bits
        self.message_count = 0              # the rover's own Message.message_count
        self.already_processed = set()      # mirrors roverComms.py: alreadyProcessedMessages
        self.ack_pack_errors = 0            # ACKs lost to the ">H" overflow

    def on_packet(self, packet, now_ms):
        # mirrors roverComms.py: process_messages
        if packet.kind == ACK:
            return False, None              # ACKs go to handleAcknowledgment (unused here)

        # mirrors messageProcessor.py: generateAcknowledgment -> Message(new=True, ...).
        # Made before the dedup check, so duplicates are ACKed too.
        ack_id = self.message_count
        self.message_count += 1
        if ack_id < self.id_limit:
            ack = make_ack(packet, ack_id)
        else:
            # The rover scheduler fails to pack this ACK and just prints it.
            ack = None
            self.ack_pack_errors += 1

        if packet.msg_id in self.already_processed:
            return False, ack               # already processed: not handled again
        self.already_processed.add(packet.msg_id)
        return True, ack                    # handed to the message processor

    def state_size(self):
        return len(self.already_processed)
