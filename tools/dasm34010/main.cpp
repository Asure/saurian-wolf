#include "emu.h"
#include "34010dsm.h"
#include <cstdio>
#include <sstream>
#include <vector>
// TMS34010 program image -> "ADDR: words  MNEM  operands", one instruction a line
struct buf : util::disasm_interface::data_buffer {
	std::vector<u16> w;
	u8 r8(offs_t) const override { return 0; }
	u16 r16(offs_t a) const override { size_t i = (a - 0xffe00000u) / 16; return i < w.size() ? w[i] : 0; }
	u32 r32(offs_t a) const override { return r16(a) | (u32(r16(a + 16)) << 16); }
	u64 r64(offs_t a) const override { return r32(a) | (u64(r32(a + 32)) << 32); }
};
int main(int, char **argv) {
	buf b; FILE *f = fopen(argv[1], "rb"); u16 v; while (fread(&v, 2, 1, f) == 1) b.w.push_back(v); fclose(f);
	tms34010_disassembler d(false);
	for (u32 pc = 0xffe00000u; (pc - 0xffe00000u) / 16 < b.w.size();) {
		std::ostringstream s; u32 n = d.disassemble(s, pc, b, b) & util::disasm_interface::LENGTHMASK;
		printf("%08X: ", pc); for (u32 i = 0; i < n; i += 16) printf("%04X ", b.r16(pc + i));
		printf("   %s\n", s.str().c_str()); pc += n ? n : 16;
		if (!pc) break;
	}
}
