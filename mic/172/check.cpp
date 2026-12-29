#include "protocol.hpp"
#include <array>
#include <cassert>
#include <iostream>
int main(){
 for(int r=0;r<Trial::rounds;++r)for(auto rate:{48000u,96000u})for(auto mode:{6,7,11}){
    Trial t(r,mode);
    std::array<Cadence,2> cad{Cadence{rate},Cadence{rate}};
    std::array<unsigned,2> count{},blocks{};
    for(int i=0;i<t.length();++i){
      int v=t.variant(i);auto n=cad[v].blocks();
      const unsigned k=count[v]++;
      assert(v==(r+i/(2*Trial::chunk_cycles)+i/Trial::chunk_cycles%2)%2);
      assert(n==(rate==48000?1+(k%4==3):2+(k%2==1)));
      blocks[v]+=n;
    }
    assert(count[0]==1200&&count[1]==1200);
    assert(blocks[0]==blocks[1]&&blocks[0]==1200ull*160*rate/(48000*128));
    assert(cad[0].pending==0&&cad[1].pending==0);
 }
 Trial idle(0,0);
 for(int i=0;i<idle.length();++i)assert(idle.variant(i)==-1);
 std::cout<<"PROTOCOL_OK\n";
}
