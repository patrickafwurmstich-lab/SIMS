#pragma once
#include <cstdint>
inline unsigned choosePeriod(unsigned hz,unsigned unit,unsigned low,unsigned high,unsigned normal){
 if(!hz||!unit||!low||high<low)return 0;
 uint64_t target=(uint64_t(hz)*3+999)/1000;
 if(target<low)target=low;
 uint64_t n=((target+unit-1)/unit)*unit;
 return n<=high && n<normal?unsigned(n):0;
}
