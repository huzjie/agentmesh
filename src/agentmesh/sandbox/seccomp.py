"""
Seccomp profile generation for AgentMesh sandboxes.

Docker accepts a JSON seccomp profile via ``--security-opt seccomp=<file>``.
This module builds those profiles programmatically so that each sandbox can be
launched with a syscall allow-list tailored to what the agent is permitted to do
(pure computation, filesystem access, or outbound networking).

Nothing here requires ``libseccomp``; the output is plain JSON consumed by the
container runtime. :func:`is_seccomp_supported` reports whether the host kernel
is likely to enforce it.
"""

from __future__ import annotations

import json
import os
import platform
import sys
import tempfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set

import structlog

logger = structlog.get_logger("agentmesh.sandbox.seccomp")


class SeccompAction(str, Enum):
    """Actions the kernel may take for a syscall."""

    ALLOW = "SCMP_ACT_ALLOW"
    ERRNO = "SCMP_ACT_ERRNO"
    KILL = "SCMP_ACT_KILL"
    KILL_PROCESS = "SCMP_ACT_KILL_PROCESS"
    LOG = "SCMP_ACT_LOG"
    TRACE = "SCMP_ACT_TRACE"


class SeccompArch(str, Enum):
    """Architectures a profile can target."""

    X86_64 = "SCMP_ARCH_X86_64"
    X86 = "SCMP_ARCH_X86"
    X32 = "SCMP_ARCH_X32"
    AARCH64 = "SCMP_ARCH_AARCH64"
    ARM = "SCMP_ARCH_ARM"


#: Syscalls required by essentially every process (libc startup, exit, memory).
BASE_SYSCALLS: Sequence[str] = (
    "access", "arch_prctl", "brk", "capget", "capset", "chdir", "clock_getres",
    "clock_gettime", "clock_nanosleep", "close", "close_range", "dup", "dup2",
    "dup3", "execve", "execveat", "exit", "exit_group", "faccessat", "faccessat2",
    "fcntl", "fstat", "fstatfs", "futex", "get_robust_list", "getcwd", "getdents64",
    "getegid", "geteuid", "getgid", "getpgrp", "getpid", "getppid", "getrandom",
    "getrlimit", "getrusage", "gettid", "gettimeofday", "getuid", "ioctl",
    "lseek", "madvise", "membarrier", "mmap", "mprotect", "mremap", "munmap",
    "nanosleep", "newfstatat", "pipe", "pipe2", "poll", "ppoll", "prctl",
    "pread64", "prlimit64", "pselect6", "read", "readlink", "readlinkat",
    "readv", "restart_syscall", "rseq", "rt_sigaction", "rt_sigprocmask",
    "rt_sigreturn", "sched_getaffinity", "sched_yield", "set_robust_list",
    "set_tid_address", "sigaltstack", "stat", "statx", "sysinfo", "tgkill",
    "uname", "wait4", "waitid", "write", "writev",
)

#: Additional syscalls needed to create files and directories.
FILESYSTEM_SYSCALLS: Sequence[str] = (
    "chmod", "chown", "copy_file_range", "fallocate", "fchdir", "fchmod",
    "fchmodat", "fchown", "fchownat", "fdatasync", "flock", "fsync", "ftruncate",
    "link", "linkat", "mkdir", "mkdirat", "open", "openat", "openat2", "pwrite64",
    "rename", "renameat", "renameat2", "rmdir", "symlink", "symlinkat", "truncate",
    "umask", "unlink", "unlinkat", "utimensat",
)

#: Syscalls needed for outbound TCP/UDP connections and DNS.
NETWORK_SYSCALLS: Sequence[str] = (
    "accept", "accept4", "bind", "connect", "getpeername", "getsockname",
    "getsockopt", "listen", "recvfrom", "recvmmsg", "recvmsg", "sendmmsg",
    "sendmsg", "sendto", "setsockopt", "shutdown", "socket", "socketpair",
)

#: Syscalls needed to fork threads/processes (interpreters, compilers, shells).
PROCESS_SYSCALLS: Sequence[str] = (
    "clone", "clone3", "fork", "kill", "setpgid", "setsid", "vfork",
)

#: Always denied — container escape, kernel module loading, raw device access.
DANGEROUS_SYSCALLS: Sequence[str] = (
    "acct", "add_key", "bpf", "chroot", "clock_adjtime", "clock_settime",
    "create_module", "delete_module", "finit_module", "get_kernel_syms",
    "get_mempolicy", "init_module", "ioperm", "iopl", "kcmp", "kexec_file_load",
    "kexec_load", "keyctl", "lookup_dcookie", "mbind", "mount", "move_pages",
    "name_to_handle_at", "nfsservctl", "open_by_handle_at", "perf_event_open",
    "personality", "pivot_root", "process_vm_readv", "process_vm_writev",
    "ptrace", "query_module", "quotactl", "reboot", "request_key",
    "set_mempolicy", "setns", "settimeofday", "stime", "swapoff", "swapon",
    "sysfs", "_sysctl", "umount", "umount2", "unshare", "uselib", "userfaultfd",
    "ustat", "vm86", "vm86old",
)


class SeccompPreset(str, Enum):
    """Named security postures selectable from configuration."""

    STRICT = "strict"          # compute only, no fs writes, no network
    STANDARD = "standard"      # fs + subprocess, no network
    NETWORKED = "networked"    # fs + subprocess + outbound sockets
    PERMISSIVE = "permissive"  # deny-list only


@dataclass
class SeccompRule:
    """A single ``syscalls`` entry in the Docker seccomp JSON schema."""

    names: List[str]
    action: SeccompAction = SeccompAction.ALLOW
    errno_ret: Optional[int] = None
    comment: str = ""

    def to_dict(self) -> Dict[str, object]:
        rule: Dict[str, object] = {
            "names": sorted(set(self.names)),
            "action": self.action.value,
            "args": [],
        }
        if self.action is SeccompAction.ERRNO:
            rule["errnoRet"] = self.errno_ret if self.errno_ret is not None else 1
        if self.comment:
            rule["comment"] = self.comment
        return rule


@dataclass
class SeccompProfile:
    """
    A complete seccomp profile.

    ``default_action`` applies to any syscall not matched by a rule; the
    allow-list presets therefore use ``SCMP_ACT_ERRNO`` as the default.
    """

    name: str = "agentmesh-standard"
    default_action: SeccompAction = SeccompAction.ERRNO
    architectures: List[SeccompArch] = field(
        default_factory=lambda: [SeccompArch.X86_64, SeccompArch.X86, SeccompArch.X32]
    )
    rules: List[SeccompRule] = field(default_factory=list)

    def allow(self, *syscalls: str) -> "SeccompProfile":
        """Add syscalls to the allow-list."""
        self.rules.append(SeccompRule(names=list(syscalls), action=SeccompAction.ALLOW))
        return self

    def deny(self, *syscalls: str, errno: int = 1) -> "SeccompProfile":
        """Reject syscalls with ``EPERM`` (or a custom errno)."""
        self.rules.append(
            SeccompRule(names=list(syscalls), action=SeccompAction.ERRNO, errno_ret=errno)
        )
        return self

    def kill_on(self, *syscalls: str) -> "SeccompProfile":
        """Terminate the process if any of these syscalls is attempted."""
        self.rules.append(SeccompRule(names=list(syscalls), action=SeccompAction.KILL_PROCESS))
        return self

    @property
    def allowed_syscalls(self) -> Set[str]:
        """Every syscall explicitly permitted by this profile."""
        allowed: Set[str] = set()
        for rule in self.rules:
            if rule.action is SeccompAction.ALLOW:
                allowed.update(rule.names)
        return allowed

    @property
    def denied_syscalls(self) -> Set[str]:
        """Every syscall explicitly blocked by this profile."""
        denied: Set[str] = set()
        for rule in self.rules:
            if rule.action in (SeccompAction.ERRNO, SeccompAction.KILL, SeccompAction.KILL_PROCESS):
                denied.update(rule.names)
        return denied

    def permits(self, syscall: str) -> bool:
        """Whether ``syscall`` would be allowed under this profile."""
        if syscall in self.denied_syscalls:
            return False
        if syscall in self.allowed_syscalls:
            return True
        return self.default_action is SeccompAction.ALLOW

    def to_dict(self) -> Dict[str, object]:
        """The Docker/OCI seccomp JSON structure."""
        return {
            "defaultAction": self.default_action.value,
            "architectures": [a.value for a in self.architectures],
            "syscalls": [rule.to_dict() for rule in self.rules],
        }

    def to_json(self, indent: int = 2) -> str:
        """Serialize the profile to JSON text."""
        return json.dumps(self.to_dict(), indent=indent, sort_keys=False)

    def write(self, path: Optional[str | Path] = None) -> Path:
        """
        Persist the profile to disk and return its path.

        When ``path`` is omitted a file is created in the system temp directory,
        which is where ``--security-opt seccomp=`` expects to read it from.
        """
        if path is None:
            handle, tmp = tempfile.mkstemp(prefix=f"{self.name}-", suffix=".json")
            os.close(handle)
            target = Path(tmp)
        else:
            target = Path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.to_json(), encoding="utf-8")
        logger.debug("seccomp_profile_written", profile=self.name, path=str(target))
        return target

    def docker_security_opt(self, path: Optional[str | Path] = None) -> str:
        """Return the ``security_opt`` string Docker expects."""
        return f"seccomp={self.write(path)}"

    def describe(self) -> Dict[str, object]:
        """Summary for API responses and audit logs."""
        return {
            "name": self.name,
            "default_action": self.default_action.value,
            "architectures": [a.value for a in self.architectures],
            "allowed": len(self.allowed_syscalls),
            "denied": len(self.denied_syscalls),
        }


def build_profile(
    preset: SeccompPreset | str = SeccompPreset.STANDARD,
    extra_allow: Iterable[str] = (),
    extra_deny: Iterable[str] = (),
) -> SeccompProfile:
    """
    Build a :class:`SeccompProfile` for a named preset.

    ``strict``/``standard``/``networked`` produce allow-lists; ``permissive``
    produces a deny-list that only blocks :data:`DANGEROUS_SYSCALLS`.
    """
    preset = SeccompPreset(preset)

    if preset is SeccompPreset.PERMISSIVE:
        profile = SeccompProfile(name="agentmesh-permissive", default_action=SeccompAction.ALLOW)
        profile.deny(*DANGEROUS_SYSCALLS)
        profile.allow(*extra_allow)
        profile.deny(*extra_deny)
        return profile

    allowed: List[str] = list(BASE_SYSCALLS)
    if preset in (SeccompPreset.STANDARD, SeccompPreset.NETWORKED):
        allowed += list(FILESYSTEM_SYSCALLS) + list(PROCESS_SYSCALLS)
    if preset is SeccompPreset.NETWORKED:
        allowed += list(NETWORK_SYSCALLS)
    allowed += list(extra_allow)

    denied = set(DANGEROUS_SYSCALLS) | set(extra_deny)
    allowed = [s for s in allowed if s not in denied]

    profile = SeccompProfile(name=f"agentmesh-{preset.value}", default_action=SeccompAction.ERRNO)
    profile.allow(*allowed)
    profile.kill_on(*sorted(denied))
    return profile


def strict_profile() -> SeccompProfile:
    """Compute-only profile: no filesystem writes, no network, no forking."""
    return build_profile(SeccompPreset.STRICT)


def standard_profile() -> SeccompProfile:
    """Default profile: filesystem + subprocesses, network blocked."""
    return build_profile(SeccompPreset.STANDARD)


def networked_profile() -> SeccompProfile:
    """Standard profile plus outbound sockets."""
    return build_profile(SeccompPreset.NETWORKED)


def is_seccomp_supported() -> bool:
    """Whether the current host can enforce seccomp profiles."""
    if not sys.platform.startswith("linux"):
        return False
    if platform.machine() not in ("x86_64", "amd64", "aarch64", "arm64"):
        return False
    try:
        status = Path("/proc/self/status").read_text(encoding="utf-8")
    except OSError:
        return False
    return "Seccomp:" in status


__all__ = [
    "BASE_SYSCALLS",
    "DANGEROUS_SYSCALLS",
    "FILESYSTEM_SYSCALLS",
    "NETWORK_SYSCALLS",
    "PROCESS_SYSCALLS",
    "SeccompAction",
    "SeccompArch",
    "SeccompPreset",
    "SeccompProfile",
    "SeccompRule",
    "build_profile",
    "is_seccomp_supported",
    "networked_profile",
    "standard_profile",
    "strict_profile",
]
