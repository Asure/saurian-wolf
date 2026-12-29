#!/usr/bin/env python3
"""Map Strike Force code addresses to the Saurian Front prototype by aligning
the two disassemblies with their own addresses masked."""
import difflib, re

ADDR = re.compile(r"\b(FF[0-9A-F]{6}|10[0-9A-F]{5})h")
LINE = re.compile(r"^([0-9A-F]{8}): ((?:[0-9A-F]{4} )+)\s+(\S+)\s*(.*)$")


def parse(text):
    out = []
    for l in text.split("\n"):
        m = LINE.match(l.rstrip())
        if m:
            out.append((int(m[1], 16), m[3], m[4].strip(), len(m[2].split())))
    return out


class Map:
    def __init__(self, a, b):
        self.a, self.b = parse(a), parse(b)
        key = lambda i: "%s %s %d" % (i[1], ADDR.sub("*", i[2]), i[3])
        ka, kb = [key(i) for i in self.a], [key(i) for i in self.b]
        self.to, self.operand = {}, {}
        self.blocks = difflib.SequenceMatcher(None, ka, kb, autojunk=False).get_matching_blocks()
        for bl in self.blocks:
            for k in range(bl.size):
                x, y = self.a[bl.a + k], self.b[bl.b + k]
                self.to[x[0]] = (y[0], bl.size)
                # addresses named by matched instructions pair up too
                for p, q in zip(ADDR.findall(x[2]), ADDR.findall(y[2])):
                    d = self.operand.setdefault(int(p, 16), {})
                    d[int(q, 16)] = d.get(int(q, 16), 0) + 1

    def symbol(self, addr):
        """-> (prototype address, how it was found)"""
        if addr in self.to:
            return self.to[addr][0], "code, run of %d" % self.to[addr][1]
        if addr in self.operand:
            d = self.operand[addr]
            best = max(d, key=d.get)
            return best, "operand, %d of %d uses" % (d[best], sum(d.values()))
        return None, "not found"
