/* Host only, queries actual compiled TE/MLS; never changes shipped policy. */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sepol/policydb/policydb.h>
#include <sepol/policydb/services.h>
int main(int argc,char **argv){
 assert(argc==2);policydb_t db;policy_file_t file;sidtab_t sids;
 assert(!policydb_init(&db));policy_file_init(&file);file.type=PF_USE_STDIO;file.fp=fopen(argv[1],"rb");assert(file.fp);assert(!policydb_read(&db,&file,0));fclose(file.fp);
 assert(!sepol_sidtab_init(&sids));assert(!policydb_load_isids(&db,&sids));assert(!sepol_set_policydb(&db));assert(!sepol_set_sidtab(&sids));
 sepol_security_id_t init;sepol_security_class_t process;sepol_access_vector_t noatsecure;
 assert(!sepol_context_to_sid("u:r:init:s0",12,&init));assert(!sepol_string_to_security_class("process",&process));assert(!sepol_string_to_av_perm(process,"noatsecure",&noatsecure));
 char context[1024],override[1024];
 while(scanf("%1023s %1023s",context,override)==2){
  sepol_security_id_t executable,target;assert(!sepol_context_to_sid(context,strlen(context)+1,&executable));
  if(strcmp(override,"-"))assert(!sepol_context_to_sid(override,strlen(override)+1,&target));
  else assert(!sepol_transition_sid(init,executable,process,&target));
  struct sepol_av_decision av;assert(!sepol_compute_av(init,target,process,noatsecure,&av));
  char *name;size_t len;assert(!sepol_sid_to_context(target,&name,&len));printf("%s %u\n",name,(av.allowed&noatsecure)?0:1);free(name);
 }
 return 0;
}
