#!/bin/bash
# Add psutil to ~/avyukt-vision/venv and nothing else. No network, no sudo, no other package.
cd "$HOME/avyukt-vision" || exit 1
date -Is
python="$PWD/venv/bin/python"
"$python" - <<'P' || { echo "STOP: not the separate environment"; exit 1; }
import sys
from pathlib import Path
print("interpreter:", sys.executable, "| environment:", sys.prefix, "| system:", sys.base_prefix)
sys.exit(Path(sys.prefix) != Path.home() / "avyukt-vision/venv" or sys.prefix == sys.base_prefix)
P
pip="$(ls wheels/pip-*.whl)/pip"
system=$(dpkg -l | sha256sum)
"$python" "$pip" freeze > before.txt
(cd wheels-psutil && sha256sum -c ../psutil.sha256) || { echo "STOP: damaged file"; exit 1; }
"$python" "$pip" install --no-index --no-deps wheels-psutil/psutil-*.whl || exit 1
"$python" "$pip" freeze > after.txt
echo "changed packages:"; diff before.txt after.txt
"$python" "$pip" check
[ "$system" = "$(dpkg -l | sha256sum)" ] && echo "system packages unchanged"
echo "system Python: $(python3 -c 'import psutil' 2>&1 | tail -1)"
"$python" - <<'P'
import psutil
print("import ok: psutil", psutil.__version__, psutil.__file__)
print("processor % over 1 s:", psutil.cpu_percent(1), "| cores:", psutil.cpu_count())
memory = psutil.virtual_memory()
print("memory: total %d MB, available %d MB, used %.1f %%" % (
    memory.total / 1e6, memory.available / 1e6, memory.percent))
print("this program: %.1f MB" % (psutil.Process().memory_info().rss / 1e6))
P
free -m | sed -n 1,2p
