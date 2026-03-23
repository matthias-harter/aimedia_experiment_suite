
from __future__ import annotations
import argparse, sys
from pathlib import Path
from phase3_export_review import main as export_main
from phase3_import_validated import main as import_main
from phase3_stats import main as stats_main

def _run_subcommand(func, argv):
    old=sys.argv[:]
    try: sys.argv=argv; return int(func())
    finally: sys.argv=old

def cmd_export(args):
    argv=['phase3_export_review.py', str(args.input_md)]
    if args.output: argv += ['-o', str(args.output)]
    return _run_subcommand(export_main, argv)

def cmd_import(args):
    argv=['phase3_import_validated.py', str(args.input_xlsx)]
    if args.output_dir: argv += ['-o', str(args.output_dir)]
    return _run_subcommand(import_main, argv)

def cmd_paper(args):
    argv=['phase3_stats.py', str(args.validation_log_csv)]
    if args.output_dir: argv += ['-o', str(args.output_dir)]
    return _run_subcommand(stats_main, argv)

def build_parser():
    p=argparse.ArgumentParser(description='Phase 3 CLI')
    sub=p.add_subparsers(dest='command', required=True)
    e=sub.add_parser('export'); e.add_argument('input_md', type=Path); e.add_argument('-o','--output', type=Path); e.set_defaults(func=cmd_export)
    i=sub.add_parser('import'); i.add_argument('input_xlsx', type=Path); i.add_argument('-o','--output-dir', type=Path); i.set_defaults(func=cmd_import)
    pa=sub.add_parser('paper'); pa.add_argument('validation_log_csv', type=Path); pa.add_argument('-o','--output-dir', type=Path); pa.set_defaults(func=cmd_paper)
    return p

def main()->int:
    args=build_parser().parse_args(); return int(args.func(args))
if __name__ == '__main__': raise SystemExit(main())
