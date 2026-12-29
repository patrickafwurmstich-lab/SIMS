#include "core.hpp"
#include <cstdio>
int main(int argc,char**argv){
 if(argc!=2)return 1;
 FILE* f=std::fopen(argv[1],"wb");if(!f)return 2;
 for(unsigned r:{48000u,96000u})for(int mode:{6,7,11}){
 Mic m(r);
 for(int j=0;j<128;j++){
 m.block(mode);
 for(int c=0;c<128;c++)if(std::fwrite(m.mixer.input(c).data(),4,128,f)!=128)return 3;
 if(std::fwrite(m.y.data(),4,128,f)!=128)return 4;
 }}
 if(std::ftell(f)!=50724864L)return 5;
 return std::fclose(f)!=0;
}
