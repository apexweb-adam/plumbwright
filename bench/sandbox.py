"""Runs a shell command with no network, no signals to other processes and no files beyond its own folder.

For local benchmarks on a machine without Docker. Landlock limits the file system; a seccomp filter refuses sockets, signals,
tracing and key rings. Linux x86-64, no privileges needed. Usage: python3 -I sandbox.py ROOT [READ_ONLY...] -- COMMAND
"""

import ctypes
import os
import platform
import resource
import struct
import sys

LIBC = ctypes.CDLL(None, use_errno=True)
CREATE_RULESET, ADD_RULE, RESTRICT_SELF = 444, 445, 446
READ = 1 << 0 | 1 << 2 | 1 << 3  # execute, read_file, read_dir
ALL_FS = (1 << 15) - 1
ALLOW, DENY = 0x7FFF0000, 0x00050000 | 1  # EPERM
# socket, socketpair stays allowed; kill, tkill, tgkill, ptrace, process_vm_*, add_key.., bpf, io_uring_*, pidfd_*, mounts, unshare
DENIED = [41, 62, 200, 234, 101, 310, 311, 248, 249, 250, 321, 425, 426, 427, 424, 434, 438, 165, 166, 272, 308, 155, 298, 129, 297]


def check(result: int, what: str) -> int:
    if result < 0:
        raise OSError(ctypes.get_errno(), f"{what} failed")
    return result


def allow(ruleset: int, path: str, access: int) -> None:
    if not os.path.exists(path):
        return
    if not os.path.isdir(path):
        access &= 1 | 1 << 1 | 1 << 2 | 1 << 14  # Rights that apply to files.
    handle = os.open(path, os.O_PATH | os.O_CLOEXEC)
    rule = struct.pack("=Qi", access, handle)
    check(LIBC.syscall(ADD_RULE, ruleset, 1, rule, 0), f"landlock rule for {path}")
    os.close(handle)


def lock(root: str, readable: list[str]) -> None:
    if platform.machine() != "x86_64" or sys.platform != "linux":
        raise SystemExit("the sandbox needs Linux on x86-64")
    check(LIBC.prctl(38, 1, 0, 0, 0), "no_new_privs")
    attributes = struct.pack("=QQ", ALL_FS, 3)  # File system rights, and TCP bind and connect.
    ruleset = check(LIBC.syscall(CREATE_RULESET, attributes, len(attributes), 0), "landlock")
    for path in ("/usr", "/bin", "/lib", "/lib64", "/etc/ld.so.cache", "/etc/alternatives", "/etc/fonts", "/etc/mime.types", "/dev/urandom", *readable):
        allow(ruleset, path, READ)
    for path in ("/dev/null", "/dev/zero"):
        allow(ruleset, path, ALL_FS)
    allow(ruleset, root, ALL_FS)
    check(LIBC.syscall(RESTRICT_SELF, ruleset, 0), "landlock restrict")
    os.close(ruleset)
    # Load the architecture and refuse a foreign one, then compare the call number with each refused call.
    code = [(0x20, 0, 0, 4), (0x15, 1, 0, 0xC000003E), (0x06, 0, 0, 0x80000000), (0x20, 0, 0, 0), (0x35, 0, 1, 0x40000000), (0x06, 0, 0, DENY)]
    for call in DENIED:
        code += [(0x15, 0, 1, call), (0x06, 0, 0, DENY)]
    code.append((0x06, 0, 0, ALLOW))
    program = ctypes.create_string_buffer(b"".join(struct.pack("=HBBI", *line) for line in code))
    header = struct.pack("@HP", len(code), ctypes.addressof(program))
    check(LIBC.prctl(22, 2, header, 0, 0), "seccomp")


def main() -> None:
    split = sys.argv.index("--")
    root, readable, command = sys.argv[1], sys.argv[2:split], sys.argv[split + 1]
    os.chdir(root)
    os.environ.clear()
    os.environ.update({"PATH": f"{readable[0]}/bin:/usr/bin:/bin" if readable else "/usr/bin:/bin", "HOME": root, "TMPDIR": f"{root}/tmp",
                       "LANG": "C.UTF-8", "MPLCONFIGDIR": f"{root}/tmp", "OPENBLAS_NUM_THREADS": "2"})
    resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))
    resource.setrlimit(resource.RLIMIT_FSIZE, (200 << 20, 200 << 20))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    lock(root, readable)
    os.execv("/bin/bash", ["bash", "-c", command])


if __name__ == "__main__":
    main()
