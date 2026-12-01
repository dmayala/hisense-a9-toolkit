/* SPDX-License-Identifier: Apache-2.0
 * Include server traces for fresh Phone ANRs during early boot. Diagnostic only.
 */
import java.io.*;
import java.util.*;
import org.jf.dexlib2.*;
import org.jf.dexlib2.iface.*;
import org.jf.dexlib2.iface.instruction.*;
import org.jf.dexlib2.builder.*;
import org.jf.dexlib2.builder.instruction.*;
import org.jf.dexlib2.immutable.*;
import org.jf.dexlib2.immutable.reference.*;
import org.jf.dexlib2.rewriter.*;
import org.jf.dexlib2.writer.pool.DexPool;

public class PatchEarlyServer {
 static final String RECORD="Lcom/android/server/am/AnrHelper$AnrRecord;";
 static final String HELPER="Lcom/android/server/am/AnrHelper;";
 static final String ERROR="Lcom/android/server/am/ProcessErrorStateRecord;";
 static int changed;
 static void require(boolean ok,String message) {if(!ok)throw new IllegalArgumentException(message);}
 static boolean target(Method m) {
  return m.getDefiningClass().equals(RECORD) && m.getName().equals("appNotResponding")
   && m.getParameterTypes().toString().equals("[Z]");
 }
 static Method patch(Method m) {
  MutableMethodImplementation b=new MutableMethodImplementation(m.getImplementation());
  require(b.getRegisterCount()==14,"unsupported record register layout");
  Label original=b.newLabelForIndex(0);
  List<BuilderInstruction> code=new ArrayList<>();
  code.add(new BuilderInstruction21t(Opcode.IF_EQZ,13,original));
  code.add(new BuilderInstruction22c(Opcode.IGET_OBJECT,0,12,
   new ImmutableFieldReference(RECORD,"mApp","Lcom/android/server/am/ProcessRecord;")));
  code.add(new BuilderInstruction22c(Opcode.IGET_OBJECT,0,0,
   new ImmutableFieldReference("Lcom/android/server/am/ProcessRecord;","processName","Ljava/lang/String;")));
  code.add(new BuilderInstruction21c(Opcode.CONST_STRING,1,new ImmutableStringReference("com.android.phone")));
  code.add(new BuilderInstruction35c(Opcode.INVOKE_VIRTUAL,2,1,0,0,0,0,
   new ImmutableMethodReference("Ljava/lang/String;","equals",List.of("Ljava/lang/Object;"),"Z")));
  code.add(new BuilderInstruction11x(Opcode.MOVE_RESULT,0));
  code.add(new BuilderInstruction21t(Opcode.IF_EQZ,0,original));
  code.add(new BuilderInstruction35c(Opcode.INVOKE_STATIC,0,0,0,0,0,0,
   new ImmutableMethodReference("Landroid/os/SystemClock;","uptimeMillis",List.of(),"J")));
  code.add(new BuilderInstruction11x(Opcode.MOVE_RESULT_WIDE,0));
  code.add(new BuilderInstruction22c(Opcode.IGET_WIDE,2,12,
   new ImmutableFieldReference(RECORD,"mTimestamp","J")));
  code.add(new BuilderInstruction23x(Opcode.SUB_LONG,2,0,2));
  code.add(new BuilderInstruction35c(Opcode.INVOKE_STATIC,0,0,0,0,0,0,
   new ImmutableMethodReference(HELPER,"-$$Nest$sfgetEXPIRED_REPORT_TIME_MS",List.of(),"J")));
  code.add(new BuilderInstruction11x(Opcode.MOVE_RESULT_WIDE,4));
  code.add(new BuilderInstruction23x(Opcode.CMP_LONG,2,2,4));
  code.add(new BuilderInstruction21t(Opcode.IF_GTZ,2,original));
  code.add(new BuilderInstruction35c(Opcode.INVOKE_STATIC,0,0,0,0,0,0,
   new ImmutableMethodReference(HELPER,"-$$Nest$sfgetSELF_ONLY_AFTER_BOOT_MS",List.of(),"J")));
  code.add(new BuilderInstruction11x(Opcode.MOVE_RESULT_WIDE,4));
  code.add(new BuilderInstruction23x(Opcode.CMP_LONG,2,0,4));
  code.add(new BuilderInstruction21t(Opcode.IF_GEZ,2,original));
  code.add(new BuilderInstruction11n(Opcode.CONST_4,13,0));
  // Entry runs the new prefix; old branches/try labels stay on the old body.
  for(int i=0;i<code.size();i++)b.addInstruction(i,code.get(i));
  changed++;
  return new ImmutableMethod(m.getDefiningClass(),m.getName(),m.getParameters(),m.getReturnType(),
   m.getAccessFlags(),m.getAnnotations(),m.getHiddenApiRestrictions(),b);
 }
 static Method serverList(Method m) {
  MutableMethodImplementation b=new MutableMethodImplementation(m.getImplementation());
  var code=b.getInstructions();int at=-1;
  for(int n=0;n+2<code.size();n++)
   if(code.get(n) instanceof ReferenceInstruction r && r.getReference().toString().equals(ERROR+"->isSilentAnr()Z")) {at=n+2;break;}
  require(at>=0 && code.get(at) instanceof BuilderInstruction21t,"missing trace-only silent test");
  var old=(BuilderInstruction21t)code.get(at);
  require(old.getOpcode()==Opcode.IF_NEZ && old.getRegisterA()==10,"unexpected silent register");
  require(code.get(at+1) instanceof BuilderInstruction21t next && next.getOpcode()==Opcode.IF_NEZ
   && next.getRegisterA()==58,"onlyDumpSelf guard moved");
  // In the pinned body v11/v12 are dead until the parent/server-list block;
  // both are redefined on each path. Preserve silent v10 for later policy.
  Label onlySelf=b.newLabelForIndex(at+1);
  List<BuilderInstruction> added=List.of(
   new BuilderInstruction21c(Opcode.CONST_STRING,11,new ImmutableStringReference("com.android.phone")),
   new BuilderInstruction22c(Opcode.IGET_OBJECT,12,1,new ImmutableFieldReference(ERROR,"mApp","Lcom/android/server/am/ProcessRecord;")),
   new BuilderInstruction22c(Opcode.IGET_OBJECT,12,12,new ImmutableFieldReference("Lcom/android/server/am/psc/ProcessRecordInternal;","processName","Ljava/lang/String;")),
   new BuilderInstruction35c(Opcode.INVOKE_VIRTUAL,2,11,12,0,0,0,new ImmutableMethodReference("Ljava/lang/String;","equals",List.of("Ljava/lang/Object;"),"Z")),
   new BuilderInstruction11x(Opcode.MOVE_RESULT,11),
   new BuilderInstruction21t(Opcode.IF_NEZ,11,onlySelf),
   new BuilderInstruction21t(Opcode.IF_NEZ,10,old.getTarget()));
  b.replaceInstruction(at,added.get(0));for(int n=1;n<added.size();n++)b.addInstruction(at+n,added.get(n));
  changed++;
  return new ImmutableMethod(m.getDefiningClass(),m.getName(),m.getParameters(),m.getReturnType(),
   m.getAccessFlags(),m.getAnnotations(),m.getHiddenApiRestrictions(),b);
 }
 public static void main(String[] args)throws Exception {
  MultiDexContainer<? extends DexFile> c=DexFileFactory.loadDexContainer(new File(args[0]),Opcodes.getDefault());
  DexFile dex=c.getEntry("classes.dex").getDexFile();
  DexFile result=new DexRewriter(new RewriterModule(){
   @Override public Rewriter<Method> getMethodRewriter(Rewriters r){return m -> target(m)?patch(m):
    m.getDefiningClass().equals(ERROR)&&m.getName().equals("appNotResponding")?serverList(m):m;}
  }).getDexFileRewriter().rewrite(dex);
  DexPool.writeTo(args[1],result);
  require(changed==2,"expected record and trace-list changes");
  System.out.println("PATCHED early Phone server traces; expired reports and non-Phone policy preserved");
 }
}
