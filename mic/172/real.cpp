#include "engine.hpp"
#include "parts.hpp"
#include "protocol.hpp"
#include <iostream>
#include <iomanip>
#include <cstring>
#include <cassert>
#include <chrono>
int main(){
 std::cout<<std::setprecision(17)<<"rate,mode,k,event,v,n,wall,dsp,x,y,z\n";
 for(int k=0;k<6;k++)for(unsigned r:{48000,96000})for(int m:{6,7,11}){
 auto a=make_v5(r),b=make_candidate(r);
 for(int i=0;i<100;i++){a->block(m);b->block(m);}
 Cadence cad{r};std::array<float,snapshot_size> u{},v{};
 std::array<uint64_t,meter_size> p{},q{};
 for(int i=0;i<600;i++){
 auto n=cad.blocks();
 for(int j=0;j<2;j++){
 int id=(k+i/4+j)%2;auto& e=id?b:a;
 auto start=std::chrono::steady_clock::now();
 Parts t{};t.run(n,[&](){return e->block(m);});
 double w=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
 assert(t.total<=w&&t.total>0);
 std::cout<<r<<','<<m<<','<<k<<','<<i<<','<<id<<','<<n<<','<<w<<','<<t.total;
 for(double x:t.value)std::cout<<','<<x;
 std::cout<<'\n';
 }
 a->snapshot(u);b->snapshot(v);a->meters(p);b->meters(q);
 assert(!memcmp(u.data(),v.data(),snapshot_size*sizeof(float))&&p==q&&a->sum()==b->sum());
 }
 }}
