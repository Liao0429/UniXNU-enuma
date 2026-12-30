"""Check the public VM evidence, including the recorded failures. No builds, network or private inputs."""
import hashlib
import json
import re
from pathlib import Path

if not __debug__:
    raise SystemExit("Run without -O")

root = Path(__file__).resolve().parents[2] / "logs/20261230/enuma-vm"


def read(name):
    return (root / name).read_text(encoding="utf-8")


def get(name):
    return json.loads(read(name + ".json"))


def check_link(revision, providers):
    link = get(revision + "/link")
    metrics = get(revision + "/prelink-audit")
    drivers = get(revision + "/providers")
    loader = get(revision + "/loader")
    assert link["state"] == "linked" and link["undefined_symbols"] == []
    assert link["undefined_count"] == link["nm_undefined_count"] == 0
    assert get(revision + "/chained-imports")["imports_count"] == 0
    assert metrics["unresolved_references"] == metrics["collection_chained_imports"] == 0
    assert metrics["stubbed_functions"] == 0 and metrics["closure_count"] == 91
    assert len(set(metrics["fileset_entries"])) == 83
    assert len(drivers["strong"]) == providers and not drivers["missing"]
    assert loader["loader_parser_passed"] and loader["parser_exit"] == 0
    print(revision, "link and prelink recorded 0 unresolved,", providers, "strong providers checked")
    return metrics["candidate_sha256"]


def main():
    for line in read("SHA256SUMS.txt").splitlines():
        digest, name = line.split("  ", 1)
        path = (root / name).resolve()
        assert path.is_relative_to(root) and path.is_file()
        assert hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == digest, name
    check_link("r24", 35)
    r27 = check_link("r27", 61)
    b60 = get("b60/summary")
    assert b60["kernel_sha256"] == r27 and b60["exit"] == 4
    assert b60["firmware_handoff"] and b60["data_store_attached"]
    assert not b60["desktop_verified"] and not b60["tablet_qualified"]
    assert all(b60["media"][k]["wr_bytes"] == 0 for k in ("mediaOS", "mediaSystemOS", "mediaApp"))
    assert b60["media"]["store"]["wr_bytes"] > 0
    counters = b60["counters"]
    assert counters["native_data_persist_errors"] == 0 and counters["native_virtio_input_events"] > 0
    assert counters["display_swaps"] == counters["native_legacy_frame_count"] == 0
    stream = read("b60/processes.log")
    failed = re.findall(r"exit: pid (\d+) WindowServer status 0x6 reason 2:6 flags 0", stream)
    assert len(set(failed)) == len(failed) == 6 and "105" in failed
    assert all("exec: pid " + pid + " WindowServer" in stream for pid in failed)
    assert "Metal timeout 1 pid 105 verified WindowServer exec True" in stream
    assert "No suitable Metal devices present after 30 seconds." in stream
    print("b60 recorded 6 WindowServer aborts and 0 swaps. Desktop unverified.")
    jobs = get("r28/host")["job_exit_codes"]
    assert jobs["p3-pvg-host-build-05"] == jobs["p3-pvg-vulkan-01"] == 0
    assert jobs["p3-pvg-r28"] != 0
    assert get("r28/virtual-graphics")["member"] == "kernelcache.release.vma2"
    assert "IOHIDDevice10handleOpen" in read("r28/prelink.log")
    assert len(get("r28/virtual-roots")["expected"]) == 95
    print("r28 recorded failed prelink at IOHIDDevice::handleOpen. No guest rendering result.")
    print("Public snapshot is consistent. Hardware and desktop acceptance remain open.")


if __name__ == "__main__":
    main()
