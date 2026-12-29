#include "engine.hpp"
#include "protocol.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <vector>
using Timer=std::chrono::steady_clock;
inline double ms(Timer::duration t){return std::chrono::duration<double,std::milli>(t).count();}
#include "parts.hpp"
struct Record{int index,variant;unsigned blocks;double wall,dsp,gap;std::uint64_t cpu;Parts parts;};
#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <avrt.h>
#include <wrl/client.h>
#pragma comment(lib,"ole32.lib")
#pragma comment(lib,"avrt.lib")
#pragma comment(lib,"Mincore.lib")
using Microsoft::WRL::ComPtr;
#define TRY(x) do{HRESULT hr_=(x);if(FAILED(hr_)){std::cout<<"HRESULT="<<std::hex<<unsigned(hr_)<<std::dec<<" ";throw std::runtime_error(#x);}}while(0)
struct Event{HANDLE h=CreateEventW(nullptr,FALSE,FALSE,nullptr);~Event(){if(h)CloseHandle(h);}};
struct Priority{DWORD id=0;HANDLE h=AvSetMmThreadCharacteristicsW(L"Audio",&id);~Priority(){if(h)AvRevertMmThreadCharacteristics(h);}};
struct Format{WAVEFORMATEX* f=nullptr;~Format(){CoTaskMemFree(f);}};
void run(IMMDevice* dev,unsigned r,int mode,int round){
 const bool exclusive=true;const unsigned stream=48000;
 const Trial trial(round,mode);
 std::cout<<"session DSP="<<r<<" mode="<<mode<<" round="<<round<<" "<<std::flush;
 Event ev;if(!ev.h)throw std::runtime_error("event");
 ComPtr<IAudioClient> c;
 TRY(dev->Activate(__uuidof(IAudioClient),CLSCTX_ALL,nullptr,reinterpret_cast<void**>(c.GetAddressOf())));
 Format fmt;TRY(c->GetMixFormat(&fmt.f));
 unsigned hz=fmt.f->nSamplesPerSec;if(!hz)throw std::runtime_error("rate");
 REFERENCE_TIME period=0;TRY(c->GetDevicePeriod(&period,nullptr));
 WAVEFORMATEXTENSIBLE formats[9]{};
 if(exclusive){
 hz=stream?stream:r;
 REFERENCE_TIME minimum=0;TRY(c->GetDevicePeriod(nullptr,&minimum));
 std::cout<<"requestedHz="<<hz<<" min100ns="<<minimum<<" ";
 struct Spec{unsigned bits,valid,tag;bool ext;};
 Spec specs[]={{16,16,1,false},{16,16,1,true},{24,24,1,true},{32,24,1,true},{32,32,1,true},{32,32,3,true},{24,24,1,false},{32,32,1,false},{32,32,3,false}};
 bool supported[9]{};
 for(int i=0;i<9;++i){
 auto a=specs[i];auto& w=formats[i];auto& b=w.Format;
 b.wFormatTag=a.ext?0xfffe:a.tag;b.nChannels=2;b.nSamplesPerSec=hz;
 b.wBitsPerSample=a.bits;b.nBlockAlign=a.bits/4;b.nAvgBytesPerSec=hz*b.nBlockAlign;
 b.cbSize=a.ext?22:0;w.Samples.wValidBitsPerSample=a.valid;w.dwChannelMask=3;
 w.SubFormat=GUID{a.tag,0,0x10,{0x80,0,0,0xaa,0,0x38,0x9b,0x71}};
 HRESULT hr=c->IsFormatSupported(AUDCLNT_SHAREMODE_EXCLUSIVE,&b,nullptr);
 supported[i]=hr==S_OK;
 std::cout<<"fmt"<<i<<"=0x"<<std::hex<<unsigned(hr)<<std::dec<<" ";
 }
 bool opened=false;
 auto resetClient=[&](){c.Reset();TRY(dev->Activate(__uuidof(IAudioClient),CLSCTX_ALL,nullptr,reinterpret_cast<void**>(c.GetAddressOf())));};
 for(int i=0;i<9&&!opened;++i){
 if(!supported[i])continue;
 resetClient();
 period=std::max<REFERENCE_TIME>(minimum,30000);
 auto init=[&](){return c->Initialize(AUDCLNT_SHAREMODE_EXCLUSIVE,AUDCLNT_STREAMFLAGS_EVENTCALLBACK,period,period,&formats[i].Format,nullptr);};
 HRESULT result=init();
 if(result==AUDCLNT_E_BUFFER_SIZE_NOT_ALIGNED){
 UINT32 frames=0;HRESULT sizeResult=c->GetBufferSize(&frames);
 if(SUCCEEDED(sizeResult)&&frames){
 period=REFERENCE_TIME(10000000.0*frames/hz+.5);
 resetClient();result=init();
 }}
 std::cout<<"init"<<i<<"=0x"<<std::hex<<unsigned(result)<<std::dec<<" ";
 opened=SUCCEEDED(result);
 }
 if(!opened)throw std::runtime_error("no exclusive format opened");
 }else TRY(c->Initialize(AUDCLNT_SHAREMODE_SHARED,AUDCLNT_STREAMFLAGS_EVENTCALLBACK,0,0,fmt.f,nullptr));
 TRY(c->SetEventHandle(ev.h));
 UINT32 capacity=0;TRY(c->GetBufferSize(&capacity));
 if(exclusive)period=REFERENCE_TIME(10000000.0*capacity/hz+.5);
 if(hz!=48000||capacity!=160)throw std::runtime_error("need 48000 Hz / 160 frames for MIC172 protocol");
 ComPtr<IAudioRenderClient> out;
 TRY(c->GetService(__uuidof(IAudioRenderClient),reinterpret_cast<void**>(out.GetAddressOf())));
 ComPtr<IAudioClock> deviceClock;
 UINT64 freq=0;
 HRESULT status=c->GetService(__uuidof(IAudioClock),reinterpret_cast<void**>(deviceClock.GetAddressOf()));
 if(SUCCEEDED(status))status=deviceClock->GetFrequency(&freq);
 struct Trace{UINT64 pos=0,stamp=0;HRESULT hr=E_FAIL;double wait=0,probe=0,io=0;};
 std::vector<Trace> traces(static_cast<size_t>(trial.length()));
 auto silence=[&](UINT32 n){BYTE* buf=nullptr;TRY(out->GetBuffer(n,&buf));TRY(out->ReleaseBuffer(n,AUDCLNT_BUFFERFLAGS_SILENT));};

 std::array<std::unique_ptr<Engine>,2> eng{};
 std::array<Cadence,2> cadence{Cadence{r},Cadence{r}};
 if(mode){
   eng[0]=make_v5(r);eng[1]=make_candidate(r);
   for(auto& e:eng)for(int n=0;n<100;++n)e->block(mode);
   if(eng[0]->sum()!=eng[1]->sum())throw std::runtime_error("warmup sum mismatch");
 }
 std::vector<Record> rec(static_cast<std::size_t>(trial.length()));
 std::vector<double> calibration(10000);
 HANDLE thread=GetCurrentThread();
 auto thread_cycles=[&](){
   ULONG64 value=0;
   if(!QueryThreadCycleTime(thread,&value))throw std::runtime_error("QueryThreadCycleTime");
   return std::uint64_t(value);
 };
 Priority priority;
 if(!priority.h)throw std::runtime_error("MMCSS Audio unavailable");
 for(auto& v:calibration){
   auto t=Timer::now();auto a=thread_cycles();auto b=thread_cycles();
   if(b<a)throw std::runtime_error("thread cycles reversed");
   v=ms(Timer::now()-t);
 }
 std::sort(calibration.begin(),calibration.end());
 std::cout<<"streamHz="<<hz<<" bufferFrames="<<capacity<<" periodMS="<<period/10000.<<" mmcss=1 queryPairP99MS="<<calibration[9899]<<" events="<<trial.length()<<"\n";
 silence(capacity);
 TRY(c->Start());
 struct Stop{IAudioClient* c;~Stop(){if(c)c->Stop();}} guard{c.Get()};
 // Half a second of silence-only warmup. DSP phase begins at zero.
 auto last=Timer::now();
 for(int i=0;i<150;++i){
   if(WaitForSingleObject(ev.h,2500)!=WAIT_OBJECT_0)throw std::runtime_error("warmup timeout");
   last=Timer::now();silence(capacity);
 }
 for(int i=0;i<trial.length();++i){
   auto& trace=traces[i];
   auto before=Timer::now();
   if(WaitForSingleObject(ev.h,2500)!=WAIT_OBJECT_0)throw std::runtime_error("timeout");
   auto t=Timer::now();const double interval=ms(t-last);last=t;
   const int v=trial.variant(i);
   const auto q0=thread_cycles();
   const unsigned n=mode?cadence[v].blocks():0;
   Parts parts{};
   parts.run(n,[&](){return eng[v]->block(mode);});
   auto ioStart=Timer::now();
   silence(capacity);
   auto ioEnd=Timer::now();
   const auto q1=thread_cycles();
   const double wall=ms(Timer::now()-t);
   trace.wait=ms(t-before);
   trace.io=ms(ioEnd-ioStart);
   auto probeStart=Timer::now();
   trace.hr=(SUCCEEDED(status)&&freq)?deviceClock->GetPosition(&trace.pos,&trace.stamp):E_FAIL;
   trace.probe=ms(Timer::now()-probeStart);
   if(q1<q0)throw std::runtime_error("thread cycles reversed");
   rec[i]={i,v,n,wall,parts.total,interval,q1-q0,parts};
 }
 TRY(c->Stop());guard.c=nullptr;
 if(priority.h){AvRevertMmThreadCharacteristics(priority.h);priority.h=nullptr;}
 if(mode && (eng[0]->sum()!=eng[1]->sum()||cadence[0].pending!=cadence[1].pending))
   throw std::runtime_error("final states differ");
 std::cout<<std::setprecision(17);
 std::cout<<"clock172 "<<freq<<" "<<status<<"\n";
 for(size_t j=0;j<traces.size();++j){
  const auto& x=traces[j];
  std::cout<<"trace172 "<<j<<" "<<x.wait<<" "<<x.io<<" "<<x.probe<<" "<<x.hr<<" "<<x.pos<<" "<<x.stamp<<"\n";
 }
 for(auto& e:rec)std::cout<<"evt "<<e.index<<' '<<e.variant<<' '<<e.blocks<<' '<<e.wall<<' '<<e.dsp<<' '<<e.gap<<' '<<e.cpu<<' '<<e.parts.value[0]<<' '<<e.parts.value[1]<<' '<<e.parts.value[2]<<"\n";
 std::cout<<"sessionOK sum0="<<(mode?eng[0]->sum():0.)<<" sum1="<<(mode?eng[1]->sum():0.)<<"\n";
 std::cout<<std::setprecision(6);
}
int main(){
 try{
  TRY(CoInitializeEx(nullptr,COINIT_MULTITHREADED));
  struct CoGuard{~CoGuard(){CoUninitialize();}} co;
  ComPtr<IMMDeviceEnumerator> list;TRY(CoCreateInstance(__uuidof(MMDeviceEnumerator),nullptr,CLSCTX_ALL,IID_PPV_ARGS(list.GetAddressOf())));
  ComPtr<IMMDevice> dev;
  HRESULT endpoint=list->GetDefaultAudioEndpoint(eRender,eConsole,dev.GetAddressOf());
  if(FAILED(endpoint)){std::cout<<"HRESULT="<<std::hex<<unsigned(endpoint)<<std::dec<<"\n";throw std::runtime_error("default output unavailable; connect and activate Windows audio output");}
  run(dev.Get(),48000,0,0);
  constexpr unsigned rates[]={48000,48000,48000,96000,96000,96000};
  constexpr int modes[]={6,7,11,6,7,11};
  for(int r=0;r<Trial::rounds;++r)for(int i=0;i<6;++i){
    const int k=(r+i)%6;
    run(dev.Get(),rates[k],modes[k],r);
  }
  run(dev.Get(),48000,0,1);
  return 0;
 }catch(const std::exception& e){std::cout<<" ERROR "<<e.what()<<std::endl;return 1;}
}
