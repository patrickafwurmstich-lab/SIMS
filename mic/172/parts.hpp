#pragma once
#include <array>
#include <stdexcept>
struct Parts{
 std::array<double,3> value{};
 double total=0;
 template<class F> void run(unsigned n,F block){
  if(n>3)throw std::runtime_error("block count");
  for(unsigned j=0;j<n;++j){value[j]=block();total+=value[j];}
 }
};
