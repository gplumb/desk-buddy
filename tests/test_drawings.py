"""Tests for his drawings as the board gets them (firmware/data/lump.bin, made by tools/export_frames.py --bake)."""
import os, struct, unittest

ART = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "firmware", "data", "lump.bin")
BUSY = ["scribble", "hammer", "pace", "reading", "team"]
OTHERS = ["alert", "done", "awake", "idle", "meeting", "letter"]


def read_art(data):
    """{sequence name: [picture number per tick]}. The layout is in tools/export_frames.py."""
    moods, p = data[8], 10
    for _ in range(moods): p += 2 + data[p + 1]
    count, = struct.unpack_from("<H", data, p); p += 2
    seqs = {}
    for _ in range(count):
        n = data[p + 3]; name = data[p + 4:p + 4 + n].decode(); p += 4 + n
        ticks, = struct.unpack_from("<H", data, p); p += 2
        seqs[name] = struct.unpack_from(f"<{ticks}H", data, p); p += 2 * ticks
    return seqs


class Moves(unittest.TestCase):
    def test_busy_loops_have_direct_moves(self):
        """Without one, the board goes by way of typing, and the laptop flashes up in between."""
        with open(ART, "rb") as f: art = read_art(f.read())
        for a in BUSY:
            for b in BUSY + OTHERS:
                if a == b: continue
                for move in (f"{a}>{b}", f"{b}>{a}"):
                    self.assertIn(move, art)
                    if b in BUSY: self.assertLess(len(art[move]), 12, move)      # half a second


if __name__ == "__main__":
    unittest.main()
