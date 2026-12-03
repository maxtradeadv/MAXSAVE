// Diagnostic only: does the target honor dynamic floating-point rounding?
#include <cfenv>
#include <cstdio>
#pragma STDC FENV_ACCESS ON
int main() {
    volatile double one=1.0, half_ulp=0x1p-53;
    if (std::fesetround(FE_DOWNWARD)!=0) {
        std::puts("FAIL: downward rounding unavailable"); return 1;
    }
    volatile double down=one+half_ulp;
    if (std::fesetround(FE_UPWARD)!=0) {
        std::puts("FAIL: upward rounding unavailable"); return 1;
    }
    volatile double up=one+half_ulp;
    std::fesetround(FE_TONEAREST);
    if (!(down==1.0 && up>1.0)) {
        std::puts("FAIL: arithmetic ignores rounding mode"); return 1;
    }
    std::puts("PASS: basic dynamic rounding probe (not RandomX parity)");
    return 0;
}
