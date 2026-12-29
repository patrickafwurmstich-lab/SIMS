#pragma once
#include "adc.hpp"
#include "group_enabled.hpp"
#include <memory>
#if MIC_GROUP
#include "group.hpp"
#endif
#include <chrono>
#include <iostream>
#include <iomanip>
#include <stdexcept>
using namespace audio;
using namespace audio::front;
using Timer=std::chrono::steady_clock;
inline double ms(Timer::duration t){return std::chrono::duration<double,std::milli>(t).count();}
struct Metric{
 std::vector<double> a;
 Metric(){a.reserve(131072);}
 void add(double x){if(a.size()>=a.capacity())throw std::runtime_error("sample limit");a.push_back(x);}
 void show(const char* name,double limit){
  if(a.empty())return;
  std::sort(a.begin(),a.end());
  std::cout<<" "<<name<<" n="<<a.size()<<" p50="<<a[(a.size()-1)/2]<<" p99="<<a[(a.size()*99-1)/100]<<" max="<<a.back();
  if(limit>0)std::cout<<" over="<<(a.end()-std::upper_bound(a.begin(),a.end(),limit));
 }
};
struct Budget{
 unsigned rate,device;
 uint64_t pending=0;
 unsigned blocks(unsigned frames){
  pending+=uint64_t(frames)*rate;
  auto unit=uint64_t(device)*128;
  unsigned count=unsigned(pending/unit);pending%=unit;return count;
 }
};
struct Mic{
 unsigned rate,i=0;
 Mixer mixer;
 std::array<InputStats,128> stats{};
#if MIC_GROUP
 std::unique_ptr<GroupMic> group;
#else
 std::vector<LivePreamp> p;
#endif
 std::array<float,128>x{},y{};
 double sum=0;
 Mic(unsigned r):rate(r),mixer({r,128,128}){
#if MIC_GROUP
 std::array<MicConfig,128> cfg{};
 for(unsigned c=0;c<128;c++)cfg[c]={c,2046};
 group=std::make_unique<GroupMic>(r,Setting{40,false},cfg);
#else
 p.reserve(128);
 for(unsigned c=0;c<128;c++)p.emplace_back(r,Setting{40,false},MicConfig{c,2046});
#endif
 }
 double block(int mode){
 for(unsigned j=0;j<128;j++)x[j]=float(.0005*std::sin(6.283185307179586*997*(128*i+j)/rate));
 LivePreamp::Event e[]={{0,{40,false}},{31,{60,true}},{93,{35,false}}};
 LivePreamp::Event hand[]={{0,{int(30+(i*128/(rate/100))%21),false}}};
 auto start=Timer::now();
 std::array<std::span<const LivePreamp::Event>,128> es{};
 std::array<LivePreamp::Event,128> own{};
 for(unsigned c=0;c<128;c++){
  if(mode==7)es[c]=e;
  if(mode==6&&c==0&&(128*i)%(rate/100)<128)es[c]=hand;
  if(mode==11){
   unsigned epoch=i%16;
   if(epoch==0){own[c]={c,{int(20+c%40),bool(c/40%2)}};es[c]={&own[c],1};}
   if(epoch==1){own[c]={0,{40,false}};es[c]={&own[c],1};}
   if(epoch>=8)es[c]=e;
  }
 }
#if MIC_GROUP
 GroupMic::Sources src;src.fill(x);
 if(!group->capture_block(src,mixer,es,stats))throw std::runtime_error("capture block");
#else
 for(unsigned c=0;c<128;c++){
 auto s=capture(p[c],x,mixer,c,es[c]);if(!s)throw std::runtime_error("capture");
 stats[c]=*s;
 }
#endif
 for(auto& s:stats)sum+=s.peaks.output+s.adc.demand;
 if(!mixer.process(y))throw std::runtime_error("mix");
 double dt=ms(Timer::now()-start);
 for(unsigned c=0;c<128;c++)sum+=mixer.input(c)[(i+c)%128]+y[c];
 ++i;return dt;
 }
};
