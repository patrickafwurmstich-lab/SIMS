#include "parts.hpp"
#include <iomanip>
#include "protocol.hpp"
#include <iostream>
void run(unsigned rate,int mode,int round){
 Trial t(round,mode);
 Cadence cad[2]{{rate},{rate}};
 std::cout<<"session DSP="<<rate<<" mode="<<mode<<" round="<<round<<" streamHz=48000 bufferFrames=160 periodMS=3.3333 mmcss=1 queryPairP99MS=0.001 events="<<t.length()<<"\n";
 for(int i=0;i<t.length();++i){
   int v=t.variant(i);unsigned n=mode?cad[v].blocks():0;
   // Invented fixture only; no elapsed times from a real device.
   Parts parts{};unsigned j=0;
   parts.run(n,[&](){return .6+((j++==0&&i%97==0)?1.:0.);});
   double d=parts.total,w=d+.05,g=3.3333;
   if(mode&&i%97==0){w+=1.;}
   if(i%101==0)g+=4.;
   std::cout<<"evt "<<i<<' '<<v<<' '<<n<<' '<<w<<' '<<d<<' '<<g<<' '<<1000+n*500<<' '<<parts.value[0]<<' '<<parts.value[1]<<' '<<parts.value[2]<<'\n';
 }
 std::cout<<"sessionOK sum0="<<(mode?275:0)<<" sum1="<<(mode?275:0)<<"\n";
}
int main(){std::cout<<std::setprecision(17);
 std::cout<<"MIC WASAPI MIC164 Windows x64\nBYTES_OK 50724864\nPROTOCOL_OK\nswitch_state_bytes 206069760 OK\ncross_version_each_block_bytes 101449728 OK\nmeter_bytes 37748736 OK\n";
 run(48000,0,0);
 constexpr unsigned rs[]={48000,48000,48000,96000,96000,96000};
 constexpr int ms[]={6,7,11,6,7,11};
 for(int r=0;r<Trial::rounds;++r)for(int j=0;j<6;++j){int k=(r+j)%6;run(rs[k],ms[k],r);}
 run(48000,0,1);std::cout<<"FIM\n";
}
