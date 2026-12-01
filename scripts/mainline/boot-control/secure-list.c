#define _GNU_SOURCE
#include <elf.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/auxv.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
extern char **environ;
/* Host/QEMU-only replay: enter the actual Android linker with AT_SECURE=1.
 * --list exits after relocations, before constructors/main/HAL/GPT calls. */
int main(int argc,char **argv){
 if(argc!=2)return 2;
 const char *linker="/system/bin/linker64";int fd=open(linker,O_RDONLY);if(fd<0){perror("linker");return 2;}
 Elf64_Ehdr eh;if(pread(fd,&eh,sizeof(eh),0)!=sizeof(eh))return 2;
 Elf64_Phdr ph[64];if(eh.e_phnum>64 || pread(fd,ph,eh.e_phnum*sizeof(*ph),eh.e_phoff)!=(ssize_t)(eh.e_phnum*sizeof(*ph)))return 2;
 uintptr_t lo=~(uintptr_t)0,hi=0;
 for(int i=0;i<eh.e_phnum;i++)if(ph[i].p_type==PT_LOAD){if(ph[i].p_vaddr<lo)lo=ph[i].p_vaddr;if(ph[i].p_vaddr+ph[i].p_memsz>hi)hi=ph[i].p_vaddr+ph[i].p_memsz;}
 lo&=~4095UL;hi=(hi+4095)&~4095UL;
 void *area=mmap(NULL,hi-lo,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);if(area==MAP_FAILED)return 2;uintptr_t base=(uintptr_t)area-lo;
 for(int i=0;i<eh.e_phnum;i++)if(ph[i].p_type==PT_LOAD){
  uintptr_t start=(base+ph[i].p_vaddr)&~4095UL,end=(base+ph[i].p_vaddr+ph[i].p_memsz+4095)&~4095UL;
  if(mmap((void*)start,end-start,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED,-1,0)==MAP_FAILED)return 2;
  if(pread(fd,(void*)(base+ph[i].p_vaddr),ph[i].p_filesz,ph[i].p_offset)!=(ssize_t)ph[i].p_filesz)return 2;
  int prot=(ph[i].p_flags&PF_R?PROT_READ:0)|(ph[i].p_flags&PF_W?PROT_WRITE:0)|(ph[i].p_flags&PF_X?PROT_EXEC:0);if(mprotect((void*)start,end-start,prot))return 2;
 }
 close(fd);
 unsigned char *stack=mmap(NULL,1024*1024,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_STACK,-1,0);if(stack==MAP_FAILED)return 2;
 uintptr_t *s=(uintptr_t*)(stack+1024*1024-32768);uintptr_t *initial=s;
 *s++=3;*s++=(uintptr_t)linker;*s++=(uintptr_t)"--list";*s++=(uintptr_t)argv[1];*s++=0;
 for(char **p=environ;*p;p++)*s++=(uintptr_t)*p;*s++=0;
 Elf64_auxv_t *aux=(Elf64_auxv_t*)(environ);while(*(char**)aux)aux=(Elf64_auxv_t*)((char**)aux+1);aux=(Elf64_auxv_t*)((char**)aux+1);
 for(;aux->a_type!=AT_NULL;aux++){
  uintptr_t type=aux->a_type,value=aux->a_un.a_val;
  if(type==AT_PHDR)value=base+eh.e_phoff;else if(type==AT_PHENT)value=eh.e_phentsize;else if(type==AT_PHNUM)value=eh.e_phnum;else if(type==AT_ENTRY)value=base+eh.e_entry;else if(type==AT_BASE)value=0;else if(type==AT_SECURE)value=1;else if(type==AT_EXECFN)value=(uintptr_t)linker;
  *s++=type;*s++=value;
 }
 *s++=AT_NULL;*s++=0;
 fprintf(stderr,"SECURE_LIST_REPLAY AT_SECURE=1 constructors=0 entry=%lx\n",base+eh.e_entry);
 __asm__ volatile("mov sp,%0\nmov x0,xzr\nmov x1,xzr\nbr %1"::"r"(initial),"r"(base+eh.e_entry):"memory");__builtin_unreachable();
}
