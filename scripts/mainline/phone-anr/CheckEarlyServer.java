/* SPDX-License-Identifier: Apache-2.0
 * Exercise the actual rewritten DEX prefix and compare unchanged method bodies.
 */
import java.io.*;
import java.util.*;
import org.jf.dexlib2.*;
import org.jf.dexlib2.iface.*;
import org.jf.dexlib2.iface.instruction.*;

public class CheckEarlyServer {
 static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
 static List<Method> methods(String path)throws Exception {
  List<Method> result=new ArrayList<>();
  var c=DexFileFactory.loadDexContainer(new File(path),Opcodes.getDefault());
  for(String n:c.getDexEntryNames())for(var cl:c.getEntry(n).getDexFile().getClasses())for(var m:cl.getMethods())result.add(m);
  return result;
 }
 static Method method(List<Method> all,String cl,String name){
  return all.stream().filter(m->m.getDefiningClass().equals(cl)&&m.getName().equals(name)).findFirst().orElseThrow();
 }
 static String key(Instruction i){
  String s=i.getOpcode().name();
  if(i instanceof ReferenceInstruction x)s+="|"+x.getReference();
  if(i instanceof WideLiteralInstruction x)s+="|"+x.getWideLiteral();
  if(i instanceof OffsetInstruction x)s+="|"+x.getCodeOffset();
  if(i instanceof FiveRegisterInstruction x)s+="|"+x.getRegisterCount()+","+x.getRegisterC()+","+x.getRegisterD()+","+x.getRegisterE()+","+x.getRegisterF()+","+x.getRegisterG();
  if(i instanceof RegisterRangeInstruction x)s+="|"+x.getRegisterCount()+","+x.getStartRegister();
  if(i instanceof ThreeRegisterInstruction x)s+="|"+x.getRegisterA()+","+x.getRegisterB()+","+x.getRegisterC();
  else if(i instanceof TwoRegisterInstruction x)s+="|"+x.getRegisterA()+","+x.getRegisterB();
  else if(i instanceof OneRegisterInstruction x)s+="|"+x.getRegisterA();
  return s;
 }
 static List<String> keys(Method m){List<String> r=new ArrayList<>();for(var i:m.getImplementation().getInstructions())r.add(key(i));return r;}
 static boolean run(Method m,String process,long now,long timestamp,boolean self){
  List<Instruction> code=new ArrayList<>();for(var i:m.getImplementation().getInstructions())code.add(i);
  int end=((OffsetInstruction)code.get(0)).getCodeOffset(),pc=0;
  Map<Integer,Instruction> at=new HashMap<>();int a=0;for(var i:code){at.put(a,i);a+=i.getCodeUnits();}
  Map<Integer,Object> r=new HashMap<>();r.put(13,self?1:0);Object last=null;
  for(int steps=0;pc<end&&steps<30;steps++){
   var i=at.get(pc);int next=pc+i.getCodeUnits();
   switch(i.getOpcode()){
    case IF_EQZ,IF_GTZ,IF_GEZ -> {
     long v=((Number)r.get(((OneRegisterInstruction)i).getRegisterA())).longValue();
     boolean yes=i.getOpcode()==Opcode.IF_EQZ?v==0:i.getOpcode()==Opcode.IF_GTZ?v>0:v>=0;
     if(yes)next=pc+((OffsetInstruction)i).getCodeOffset();
    }
    case IGET_OBJECT -> r.put(((TwoRegisterInstruction)i).getRegisterA(),process);
    case IGET_WIDE -> r.put(((TwoRegisterInstruction)i).getRegisterA(),timestamp);
    case CONST_STRING -> r.put(((OneRegisterInstruction)i).getRegisterA(),"com.android.phone");
    case INVOKE_VIRTUAL -> last="com.android.phone".equals(process)?1:0;
    case INVOKE_STATIC -> {
     String ref=((ReferenceInstruction)i).getReference().toString();
     last=ref.contains("uptimeMillis")?now:ref.contains("EXPIRED_REPORT")?10000L:600000L;
    }
    case MOVE_RESULT,MOVE_RESULT_WIDE -> r.put(((OneRegisterInstruction)i).getRegisterA(),last);
    case SUB_LONG,CMP_LONG -> {
     var x=(ThreeRegisterInstruction)i;long left=((Number)r.get(x.getRegisterB())).longValue(),right=((Number)r.get(x.getRegisterC())).longValue();
     r.put(x.getRegisterA(),i.getOpcode()==Opcode.SUB_LONG?left-right:(long)Long.compare(left,right));
    }
    case CONST_4 -> r.put(((OneRegisterInstruction)i).getRegisterA(),((NarrowLiteralInstruction)i).getNarrowLiteral());
    default -> throw new AssertionError("unexpected prefix opcode "+i.getOpcode());
   }
   pc=next;
  }
  check(pc==end,"prefix must rejoin old entry");return ((Number)r.get(13)).intValue()!=0;
 }
 public static void main(String[] args)throws Exception {
  var old=methods(args[0]);var fresh=methods(args[1]);String cl="Lcom/android/server/am/AnrHelper$AnrRecord;";
  var before=method(old,cl,"appNotResponding");var after=method(fresh,cl,"appNotResponding");
  var original=keys(before);var changed=keys(after);
  check(changed.subList(changed.size()-original.size(),changed.size()).equals(original),"original body changed");
  check(before.getImplementation().getRegisterCount()==after.getImplementation().getRegisterCount(),"register count changed");
  int prefix=((OffsetInstruction)after.getImplementation().getInstructions().iterator().next()).getCodeOffset();
  var oldTry=before.getImplementation().getTryBlocks();var newTry=after.getImplementation().getTryBlocks();
  check(oldTry.size()==newTry.size(),"exception region count changed");
  for(int n=0;n<oldTry.size();n++){
   var x=oldTry.get(n);var y=newTry.get(n);
   check(x.getStartCodeAddress()+prefix==y.getStartCodeAddress()&&x.getCodeUnitCount()==y.getCodeUnitCount(),"exception region not relocated");
   check(x.getExceptionHandlers().size()==y.getExceptionHandlers().size(),"handler count changed");
   for(int j=0;j<x.getExceptionHandlers().size();j++)
    check(x.getExceptionHandlers().get(j).getHandlerCodeAddress()+prefix==y.getExceptionHandlers().get(j).getHandlerCodeAddress(),"handler not relocated");
  }
  for(String[] x:new String[][]{{"Lcom/android/server/am/AnrHelper;","<clinit>"},{"Lcom/android/server/am/AnrHelper$AnrConsumerThread;","run"},{"Lcom/android/server/am/ActivityManagerService;","cleanUpApplicationRecordLocked"}})
   check(keys(method(old,x[0],x[1])).equals(keys(method(fresh,x[0],x[1]))),"unrelated ANR policy changed");
  String error="Lcom/android/server/am/ProcessErrorStateRecord;";
  check(keys(method(old,error,"isSilentAnr")).equals(keys(method(fresh,error,"isSilentAnr"))),"silent handling policy changed");
  List<Instruction> state=new ArrayList<>();for(var i:method(fresh,error,"appNotResponding").getImplementation().getInstructions())state.add(i);
  int site=-1;for(int n=0;n<state.size();n++)if(state.get(n) instanceof ReferenceInstruction r && r.getReference().toString().equals(error+"->isSilentAnr()Z")){site=n+2;break;}
  check(site>=0,"missing trace branch");
  check(key(state.get(site)).equals("CONST_STRING|com.android.phone|11"),"not a Phone-only trace test");
  check(state.get(site+5).getOpcode()==Opcode.IF_NEZ && ((OneRegisterInstruction)state.get(site+5)).getRegisterA()==11,"missing Phone result branch");
  check(state.get(site+6).getOpcode()==Opcode.IF_NEZ && ((OneRegisterInstruction)state.get(site+6)).getRegisterA()==10,"silent value was not preserved");
  check(state.get(site+7).getOpcode()==Opcode.IF_NEZ && ((OneRegisterInstruction)state.get(site+7)).getRegisterA()==58,"onlyDumpSelf guard lost");
  check(!run(after,"com.android.phone",60000,59999,true),"fresh early Phone must include server");
  check(run(after,"com.android.phone",60000,49999,true),"expired Phone guard lost");
  check(run(after,"com.example.other",60000,59999,true),"other process policy changed");
  check(run(after,"com.android.phone",600001,600000,true),"postboot policy changed");
  check(!run(after,"com.android.phone",60000,59999,false),"existing full dump changed");
  System.out.println("PASS five actual DEX prefix cases; old method suffix, consumer, thresholds and restart cleanup preserved");
 }
}
