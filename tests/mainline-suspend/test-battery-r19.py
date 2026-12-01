#!/usr/bin/env python3
"""Actual battery functions; shared in-memory kernel services, no device I/O."""
import importlib.util
from pathlib import Path
import re
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('battery_host',ROOT/'scripts/mainline/pmic/battery/test-drain-kernel.py')
f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)
setup=f.main[:f.main.index('int main(void)')]
get=f.piece('static int bat_get(', 'static enum power_supply_property usb_props')
names=sorted(set(re.findall(r'POWER_SUPPLY_PROP_[A-Z_]+',get)))
extra='enum power_supply_property {'+','.join(names)+'};\n'
extra+='union power_supply_propval {int intval;const char *strval;};\n#define POWER_SUPPLY_TECHNOLOGY_LION 1\n'
cases = r'''
static int property(int prop){union power_supply_propval v={0};int rc=bat_get(&usb,prop,&v);return rc?rc:v.intval;}
int main(void){
 reset();fresh.usb=0;b.s=fresh;b.charge_uams=(s64)b.fcc_uah*3600000*60/100;
 assert(property(POWER_SUPPLY_PROP_CAPACITY)==60);
 assert(!suspend(&platform)&&b.stopped&&b.counter_gap&&b.charge_unknown&&!b.last_ms&&!b.error);
 assert(property(POWER_SUPPLY_PROP_CAPACITY)==60&&property(POWER_SUPPLY_PROP_CHARGE_COUNTER)==-ENODATA);
 clock_ms+=20000;assert(!resume(&platform)&&!b.stopped&&!b.counter_gap&&b.charge_unknown);
 assert(property(POWER_SUPPLY_PROP_CAPACITY)==60);
 sample_error=-EIO;poll(&b.work.work);assert(b.error==-EIO);
 assert(property(POWER_SUPPLY_PROP_CAPACITY)==60&&property(POWER_SUPPLY_PROP_VOLTAGE_NOW)==-ENODATA);
 b.seeded=false;assert(property(POWER_SUPPLY_PROP_CAPACITY)==-ENODATA);
 reset();b.last_ms=1000;clock_ms=7001;count_charge(&b,clock_ms);
 assert(b.counter_gap&&b.charge_unknown);
 b.s.status1=5;b.s.usb=16;b.s.uv=4450000;b.s.temp_dc=250;count_charge(&b,8001);
 assert(!b.counter_gap&&!b.charge_unknown&&b.full_anchor&&property(POWER_SUPPLY_PROP_CAPACITY)==100);
 assert(property(POWER_SUPPLY_PROP_CHARGE_COUNTER)==b.fcc_uah);
 puts("R19 PASS: cached SOC/unseeded refusal/error properties, unknown missing intervals, measured full anchor (PM charging covered by R125)");
}
'''
f.compile_run(f.prefix+extra+f.struct+f.functions+get+setup+cases)
