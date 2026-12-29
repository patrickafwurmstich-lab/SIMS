#pragma once
#include "adc.hpp"
#include <array>
#include <optional>
namespace audio::front {
using Event=LivePreamp::Event;
using Events=std::span<const Event>;
struct Trajectory {
    std::array<double,128> g{},a{};
    bool fixed=false;
};
class GroupControl {
    MicSmoothPair ramps;
    double target=1,att=1;
    unsigned duration,left=0,key=0;
public:
    GroupControl()=default;
    void init(unsigned rate,double g,double a,unsigned k){
        duration=rate/1000*3;target=g;att=a;left=0;key=k;
        ramps.reset(duration,MicSmoothPair::Pair{g,a});
    }
    unsigned settled_key()const noexcept{return left?152:key;}
    unsigned remaining()const noexcept{return left;}
    void advance(Events es,const std::array<double,76>& table,Trajectory& t) noexcept{
        t.fixed=!left&&es.empty();
        if(t.fixed){t.g[0]=target;t.a[0]=att;return;}
        for(unsigned i=0;i<128;i++){
            while(!es.empty()&&es.front().offset==i){
                auto s=es.front().setting;es=es.subspan(1);
                if(!es.empty()&&es.front().offset==i)continue;
                double g=table[s.gain_db+15-(s.pad?20:0)],a=s.pad?.1:1;
                if(g!=target||a!=att){left=duration;target=g;att=a;key=2*(s.gain_db+15-(s.pad?20:0))+unsigned(s.pad);}
            }
            double g=target,a=att;
            if(left){
                auto pair=ramps.tick(MicSmoothPair::Pair{target,att});g=pair[0];a=pair[1];
                if(!--left){g=target;a=att;ramps.reset(duration,MicSmoothPair::Pair{g,a});}
            }
            t.g[i]=g;t.a[i]=a;
        }
    }
};
class GroupMic {
    static constexpr unsigned C=128;
    std::array<GroupControl,C> control;
    std::array<Trajectory,C> traj;
    std::array<unsigned,C> owner{};
    std::array<double,76> table;
    std::vector<MicNoise> noise;
    const unsigned rate_hz, active;
    std::array<std::array<float,128>,C> pending;

    static bool same(Events x,Events y){
        if(x.size()!=y.size())return false;
        if(x.data()==y.data())return true;
        for(unsigned i=0;i<x.size();i++){
            if(x[i].offset!=y[i].offset||x[i].setting.gain_db!=y[i].setting.gain_db||x[i].setting.pad!=y[i].setting.pad)return false;
        }
        return true;
    }
public:
    GroupMic(unsigned rate,Setting s,const std::array<MicConfig,C>& cfg,unsigned channels=C):rate_hz(rate),active(channels){
        if(!active || active>C)throw std::invalid_argument("channels");
        if((rate!=48000&&rate!=96000)||!Limits::make(s))throw std::invalid_argument("group");
        for(int i=-15;i<=60;i++)table[i+15]=std::pow(10.,i/20.);
        control[0].init(rate,table[s.gain_db+15-(s.pad?20:0)],s.pad?.1:1,2*(s.gain_db+15-(s.pad?20:0))+unsigned(s.pad));
        noise.reserve(active);
        for(unsigned i=0;i<active;++i)noise.emplace_back(rate,cfg[i]);
    }
private:
    // Refuse malformed event lists atomically, before any ramp or noise advance.
    bool advance(const std::array<Events,C>& es){
        for(unsigned c=active;c<C;c++)if(!es[c].empty())return false;
        for(auto q:std::span(es).first(active)){
            unsigned last=0;
            for(auto e:q){if(e.offset<last||e.offset>=128||!Limits::make(e.setting))return false;last=e.offset;}
        }
        // Settled filters are canonical: reset completed at the last ramp sample.
        // Reunite only at a block boundary, by exact discrete target and PAD.
        std::array<unsigned,152> canonical;
        canonical.fill(C);
        std::array<unsigned,C> representative{};
        for(unsigned c=0;c<active;c++)if(owner[c]==c){
            auto k=control[c].settled_key();
            if(k==152)representative[c]=c;
            else {
                auto& j=canonical[k];
                if(j==C)j=c;
                representative[c]=j;
            }
        }
        for(auto& o:std::span(owner).first(active))o=representative[o];
        std::array<unsigned,C> head,next,newowner{};
        head.fill(C);
        // Prior owner is always the first (lowest index) member.
        // Copy history of every newly split branch before advancing ANY branch.
        for(unsigned c=0;c<active;c++){
            unsigned old=owner[c],j=head[old];
            while(j!=C&&!same(es[c],es[j]))j=next[j];
            if(j==C){
                j=c;next[c]=head[old];head[old]=c;
                if(c!=old)control[c]=control[old];
            }
            newowner[c]=j;
        }
        owner=newowner;
        for(unsigned c=0;c<active;c++)if(owner[c]==c)control[c].advance(es[c],table,traj[c]);
        return true;
    }
public:
    std::optional<unsigned> remaining(unsigned c)const noexcept{if(c>=active)return {};return control[owner[c]].remaining();}
    unsigned groups()const{unsigned n=0;for(unsigned c=0;c<active;c++)n+=owner[c]==c;return n;}
private:
    LivePreamp::Peaks render(unsigned c,std::span<const float,128> x,std::span<float,128> out){
        auto& t=traj[owner[c]];
        auto& n=noise[c];LivePreamp::Peaks p;
        auto f=t.fixed?n.fixed(t.g[0],t.a[0]):MicNoise::Fixed{};
        for(unsigned i=0;i<128;i++){
            auto u=t.fixed?n.stable(x[i],t.g[0],t.a[0],f):n.apply(x[i],t.g[i],t.a[i]);
            double z=calibration::normalized(u.converter);
            if(!std::isfinite(z)||std::abs(z)>std::numeric_limits<float>::max()){++p.invalid;out[i]=0;continue;}
            p.input=std::max(p.input,std::abs(u.input));p.padded=std::max(p.padded,std::abs(u.padded));p.output=std::max(p.output,std::abs(u.output));
            out[i]=float(z);
        }
        return p;
    }
public:
    using Sources=std::array<std::span<const float>,C>;
    using Stats=std::array<InputStats,C>;
    // Single audio-thread owner. All spans must remain valid for the call.
    // Inputs may alias mixer planes; commit occurs after all source reads.
    [[nodiscard]] bool capture_block(const Sources& src,Mixer& m,
                                     const std::array<Events,C>& es,Stats& stats) noexcept{
        if(m.rate()!=rate_hz||m.input(active-1).size()!=128)return false;
        for(auto x:std::span(src).first(active))if(x.size()!=128)return false;
        if(!advance(es))return false;
        for(unsigned c=0;c<active;c++){
            auto p=render(c,std::span<const float,128>(src[c].data(),128),pending[c]);
            stats[c]={p,adc24(pending[c])};
        }
        for(unsigned c=0;c<active;c++)std::copy(pending[c].begin(),pending[c].end(),m.input(c).begin());
        return true;
    }

};
}
