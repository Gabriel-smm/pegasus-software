"""Old Domer Rover link logic, reproduced from phoenix-software.

OldSender (base station) and OldReceiver (rover) model the existing message
handling as faithfully as possible so it can be scored against the redesign
on the same traces and scenarios.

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
"""

# TODO: OldSender(incarnation) implementing the Sender interface above
# TODO: OldReceiver implementing the Receiver interface above
# TODO: document each place where the original phoenix-software logic is mirrored
