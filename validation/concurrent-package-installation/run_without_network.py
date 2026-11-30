"""Run one verification script after denying network syscalls in this process.

Linux/libseccomp only. This never changes host network configuration or requests
privileges. Filters apply to this process's threads and are inherited by its
children. Installation or self-check failure aborts before the target imports.
"""

import ctypes
import ctypes.util
import errno
import json
import os
from pathlib import Path
import runpy
import socket
import sys

if not sys.platform.startswith("linux"):
    raise SystemExit("This verification sandbox requires Linux/libseccomp")
library = ctypes.util.find_library("seccomp")
if not library:
    raise SystemExit("libseccomp is unavailable; verification was not started")
lib = ctypes.CDLL(library, use_errno=True)
lib.seccomp_init.argtypes = [ctypes.c_uint32]
lib.seccomp_init.restype = ctypes.c_void_p
lib.seccomp_attr_set.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32]
lib.seccomp_attr_set.restype = ctypes.c_int
lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
lib.seccomp_rule_add.restype = ctypes.c_int
lib.seccomp_load.argtypes = [ctypes.c_void_p]
lib.seccomp_load.restype = ctypes.c_int
lib.seccomp_release.argtypes = [ctypes.c_void_p]
context = lib.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW for unrelated syscalls.
if not context:
    raise SystemExit("Could not create the network-denial filter")
blocked = ["socket", "connect", "sendto", "sendmsg", "sendmmsg", "recvfrom", "recvmsg", "recvmmsg", "io_uring_setup", "io_uring_enter", "io_uring_register"]
try:
    # Official enum values: CTL_NNP=3, CTL_TSYNC=4. No privileged escalation.
    for attribute in (3, 4):
        if lib.seccomp_attr_set(context, attribute, 1) != 0:
            raise SystemExit("Could not enable no-new-privileges/thread synchronization")
    for name in blocked:
        number = lib.seccomp_syscall_resolve_name(name.encode())
        if number < 0:
            raise SystemExit(f"Could not resolve required syscall {name}")
        if lib.seccomp_rule_add(context, 0x00050000 | errno.EPERM, number, 0) != 0:
            raise SystemExit(f"Could not deny required syscall {name}")
    if lib.seccomp_load(context) != 0:
        raise SystemExit("Could not load the filter; verification was not started")
finally:
    lib.seccomp_release(context)

for family, kind in [(socket.AF_INET, socket.SOCK_STREAM), (socket.AF_INET, socket.SOCK_DGRAM), (socket.AF_INET6, socket.SOCK_STREAM)]:
    try:
        test = socket.socket(family, kind)
    except OSError as error:
        if error.errno != errno.EPERM:
            raise SystemExit(f"Unexpected network denial result: {error}")
    else:
        test.close()
        raise SystemExit("Network-denial self-check failed; verification was not started")

status = {"network_isolation": "libseccomp", "scope": "this process/all its threads and descendants", "denied_syscalls": blocked, "ipv4_tcp_denied": True, "ipv4_udp_denied": True, "ipv6_tcp_denied": True, "privileges_requested": False}
os.environ["ARGOS_VERIFY_NETWORK_ISOLATION"] = json.dumps(status)
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["DO_NOT_TRACK"] = "1"
print(json.dumps(status), flush=True)
if len(sys.argv) == 1:
    raise SystemExit(0)
target = Path(sys.argv[1]).resolve()
sys.argv = [str(target), *sys.argv[2:]]
runpy.run_path(str(target), run_name="__main__")
