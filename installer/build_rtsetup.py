"""Compile installer/rtsetup.cs with Windows' own C# compiler (.NET Framework 4.8; no SDK needed).
usage: python -I installer/build_rtsetup.py <out.exe>"""
import subprocess
import sys
from pathlib import Path

_WIN = Path(r"C:\Windows\Microsoft.NET")
FW = str(next((d for d in (_WIN / "Framework64" / "v4.0.30319", _WIN / "Framework" / "v4.0.30319")
               if (d / "csc.exe").exists()), _WIN / "Framework64" / "v4.0.30319"))


def build(out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([FW + r"\csc.exe", "/nologo", "/optimize+", "/warnaserror+", "/platform:anycpu", "/target:exe",
                        "/out:" + str(out), "/r:" + FW + r"\System.Web.Extensions.dll",
                        str(Path(__file__).with_name("rtsetup.cs"))], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("csc failed:\n" + r.stdout + r.stderr)
    return out


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
