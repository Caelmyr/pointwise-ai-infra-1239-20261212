import argparse, json, os, sys
from pathlib import Path
from fillguard.workbench import Workbench
from fillguard.diagnostics import demo, bench, fuzz

def main():
 parser=argparse.ArgumentParser()
 parser.add_argument("--db",type=Path,default=os.environ.get("FILLGUARD_DB","fill.db"))
 c=parser.add_subparsers(dest="cmd",required=True)
 c.add_parser("demo")
 o=c.add_parser("op"); o.add_argument("action"); o.add_argument("data",default="{}")
 c.add_parser("bench"); c.add_parser("fuzz")
 c.add_parser("serve")
 a=parser.parse_args()
 if a.cmd=="demo": r=demo(Workbench(a.db))
 elif a.cmd=="op": r=Workbench(a.db).execute(a.action,json.loads(a.data))
 elif a.cmd=="bench": r=bench()
 elif a.cmd=="fuzz": r=fuzz()
 else: r={"status":"serve-placeholder"}
 print(json.dumps(r,sort_keys=True))
if __name__=="__main__": sys.exit(main())
