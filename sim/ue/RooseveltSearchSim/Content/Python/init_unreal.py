"""Editor start-up: start the 127.0.0.1 Python command server that sim/ue/scripts/ue_exec.py talks to, and stop the
editor throttling itself in the background (which slows scripted renders to one frame every few seconds)."""
import os
import sys

import unreal

_scripts = os.path.normpath(os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir()), "..", "scripts"))
if _scripts not in sys.path:
    sys.path.insert(0, _scripts)
import ue_tcp_exec_server
ue_tcp_exec_server.start()
_perf = unreal.find_object(None, "/Script/UnrealEd.Default__EditorPerformanceSettings")
try:
    _perf.set_editor_property("bThrottleCPUWhenNotForeground", False)
except Exception as e:
    unreal.log_warning("init_unreal: could not switch off background throttling: %s" % e)
