"""Build the MetaHuman pedestrians, one editor call per character (a build blocks the editor for about a minute).

    python ue/scripts/build_people.py             build every preset that is not built yet
    python ue/scripts/build_people.py --list      show which presets are built
    python ue/scripts/build_people.py Lani Zuri   build only these

Needs the editor open on the project and signed in to Epic (rigging and skin textures come from Epic's cloud
service), and the "MetaHuman Creator Core Data" engine component. A character that fails is tried once more at the
end. Run the command again later for any that still fail; built ones are skipped."""
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ue_exec  # noqa: E402


def call(code):
    res = ue_exec.run(code)
    lines = [entry["output"].rstrip("\n") for entry in res.get("output", [])]
    return bool(res.get("success")), lines, res.get("result")


def status():
    """{preset name: built?} for every preset character the engine ships."""
    _, lines, err = call("import importlib, json, ue_people\nimportlib.reload(ue_people)\n"
                         "print('META ' + json.dumps({n: bool(ue_people.is_built(n)) for n in ue_people.presets()}))")
    for line in lines:
        if line.startswith("META "):
            return json.loads(line[5:])
    raise RuntimeError("could not list the presets: %s" % (err or lines))


def build(name):
    t0 = time.time()
    ok, lines, err = call("import importlib, ue_people\nimportlib.reload(ue_people)\nue_people.build(%r)" % name)
    built = status().get(name, False)
    note = next((line for line in reversed(lines) if line.strip()), "") if ok else str(err).strip().splitlines()[-1]
    print("%-10s %-6s %4.0f s   %s" % (name, "built" if built else "FAILED", time.time() - t0, note), flush=True)
    return built


def main():
    args = sys.argv[1:]
    st = status()
    if "--list" in args:
        for name in sorted(st):
            print("%-10s %s" % (name, "built" if st[name] else "-"))
        print("%d of %d built" % (sum(st.values()), len(st)))
        return 0
    unknown = [a for a in args if a not in st]
    if unknown:
        print("not a preset: %s\navailable: %s" % (", ".join(unknown), ", ".join(sorted(st))))
        return 2
    todo = [n for n in (args or sorted(st)) if not st[n]]
    print("%d of %d built already; building %d: %s" % (sum(st.values()), len(st), len(todo), ", ".join(todo)), flush=True)
    failed = [n for n in todo if not build(n)]
    if failed:
        print("retrying %s" % ", ".join(failed), flush=True)
        failed = [n for n in failed if not build(n)]
    st = status()
    print("%d of %d built%s" % (sum(st.values()), len(st), "; still failing: " + ", ".join(failed) if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
