#include "core.hpp"
int main(){
 for(unsigned r:{48000,96000})for(int mode:{6,7,11}){
  Mic m(r);
  for(int i=0;i<132;++i){
   m.block(mode);
   if(i>=100)std::cout<<r<<','<<mode<<','<<i%16<<','<<m.group->groups()<<'\n';
  }
 }
}
