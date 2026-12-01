// usage: mkfixture <out> <slots> <device-bytes>  -- creates a super with 4+4 readonly partitions, VAB header flag
#include <liblp/builder.h>
#include <liblp/liblp.h>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <fcntl.h>
#include <unistd.h>
using namespace android::fs_mgr;
int main(int argc,char**argv){
  uint64_t dev=std::stoull(argv[3]); uint32_t slots=std::stoul(argv[2]);
  int fd=open(argv[1],O_RDWR|O_CREAT|O_TRUNC,0600); ftruncate(fd,dev); close(fd);
  auto b=MetadataBuilder::New(dev,65536,slots);
  uint64_t gmax=dev/2-(4<<20);
  b->AddGroup("qti_dynamic_partitions_a",gmax); b->AddGroup("qti_dynamic_partitions_b",gmax);
  for(std::string s:{"_a","_b"}) for(std::string n:{"system","vendor","product","system_ext"}){
    auto p=b->AddPartition(n+s,"qti_dynamic_partitions"+s,LP_PARTITION_ATTR_READONLY); b->ResizePartition(p,8<<20);}
  auto m=b->Export(); if(argc>4) m->header.flags|=LP_HEADER_FLAG_VIRTUAL_AB_DEVICE;
  if(!FlashPartitionTable(argv[1],*m)){fprintf(stderr,"flash failed\n");return 1;}
  return 0;}
