"""Use the same CPython bytecode format as both supported Windows hosts."""
import sys
import importlib.util
from pathlib import Path
import py_compile

def main(source:Path,out:Path):
    if sys.version_info[:2]!=(3,12) or importlib.util.MAGIC_NUMBER!=bytes.fromhex("cb0d0d0a"):
        raise RuntimeError("Use CPython 3.12, as shipped by the supported hosts.")
    for f in sorted(source.rglob("*.py")):
        name=f.relative_to(source).as_posix()
        if name=="main.py":continue
        if not (name.startswith(("pond_","action/pond_flick_")) or name=="suaf_launch.py"):
            raise ValueError("Unexpected module "+name)
        dest=out/(name+"c")
        dest.parent.mkdir(parents=True,exist_ok=True)
        py_compile.compile(str(f),cfile=str(dest),dfile="maapetit/agent/"+name,doraise=True,
            optimize=0,invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)

if __name__=="__main__":
    main(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
