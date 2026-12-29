#include "core.hpp"
#include "period.hpp"
#include <cassert>
int main(){
 assert(choosePeriod(48000,48,144,480,480)==144);
 assert(choosePeriod(48000,128,128,512,480)==256);
 assert(!choosePeriod(48000,48,480,480,480));
 for(unsigned hz:{44100u,48000u,96000u,192000u})for(unsigned unit:{1u,16u,44u,48u,128u,256u})for(unsigned r:{48000u,96000u}){
 unsigned frames=choosePeriod(hz,unit,unit,hz/100,hz/100);
 if(!frames)continue;
 assert(frames%unit==0 && frames*1000>=3*hz && frames<hz/100);
 Budget b{r,hz};uint64_t n=0;
 for(unsigned i=1;i<=20000;i++){
 n+=b.blocks(frames);
 assert(n==uint64_t(i)*frames*r/(128*hz));
 }}
 std::cout<<"periods OK\n";
}
