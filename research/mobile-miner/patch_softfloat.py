"""Patch only pinned upstream's portable interpreter for WASM research."""
from pathlib import Path
import sys
root=Path(sys.argv[1])
header=root/"src/intrin_portable.h"
s=header.read_text()
marker="#else //portable fallback"
assert s.count(marker)==1
a,z=s.split(marker)
z=z.replace("#include <cmath>",'#include <cmath>\nextern "C" {\n#include "softfloat.h"\n}',1)
for op,fn in [("+","add"),("-","sub"),("*","mul"),("/","div")]:
    for lane,idx in [("lo",0),("hi",1)]:
        old=f"x.{lane} = a.{lane} {op} b.{lane};"
        assert z.count(old)==1,old
        z=z.replace(old,f"x.i.u64[{idx}] = f64_{fn}(float64_t{{a.i.u64[{idx}]}}, float64_t{{b.i.u64[{idx}]}}).v;")
for lane,idx in [("lo",0),("hi",1)]:
    old=f"x.{lane} = rx_sqrt(a.{lane});"
    assert z.count(old)==1
    z=z.replace(old,f"x.i.u64[{idx}] = f64_sqrt(float64_t{{a.i.u64[{idx}]}}).v;")
header.write_text(a+marker+z)
p=root/"src/instructions_portable.cpp"
s=p.read_text()
start=s.index("void rx_reset_float_state()")
end=s.index("\n#endif",start)
s=s[:start]+"""void rx_reset_float_state() {
    softfloat_roundingMode = softfloat_round_near_even;
    softfloat_exceptionFlags = 0;
}
void rx_set_rounding_mode(uint32_t mode) {
    switch (mode & 3) {
    case RoundDown: softfloat_roundingMode = softfloat_round_min; break;
    case RoundUp: softfloat_roundingMode = softfloat_round_max; break;
    case RoundToZero: softfloat_roundingMode = softfloat_round_minMag; break;
    case RoundToNearest: softfloat_roundingMode = softfloat_round_near_even; break;
    }
}
uint32_t rx_get_rounding_mode() {
    switch (softfloat_roundingMode) {
    case softfloat_round_min: return RoundDown;
    case softfloat_round_max: return RoundUp;
    case softfloat_round_minMag: return RoundToZero;
    default: return RoundToNearest;
    }
}
"""+s[end:]
p.write_text(s)
