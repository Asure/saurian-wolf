#include <cstdint>
#include <ostream>
#include <iostream>
#include "osdcomm.h"
#include "disasmintf.h"
#include "strformat.h"
using offs_t = uint32_t;
using osd::u8; using osd::u16; using osd::u32; using osd::u64;
using osd::s8; using osd::s16; using osd::s32; using osd::s64;
using util::stream_format;
#define BIT(x, n) (((x) >> (n)) & 1)
