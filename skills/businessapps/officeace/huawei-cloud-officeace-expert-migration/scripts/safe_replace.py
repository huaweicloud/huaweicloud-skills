#!/usr/bin/env python3
"""安全替换技能目录：旧目录先备份，新目录改名遇瞬时占用有界重试，失败自动回滚。

用途：迁移器覆盖安装技能目录时调用。参数：已复制完成的临时目录、目标目录。
返回值：成功时无返回值；最终失败抛出 DirectoryReplaceError，并尽量保留可恢复现场。

Windows 上杀毒软件、索引服务或 OfficeAce 扫描可能在目录刚创建/删除时短暂持有句柄，
直接 ``os.rename`` 会抛 ``WinError 5/32/33``。这里只对改名步骤做有界退避重试，且：
  1. 旧目标先改名为备份，改名失败时旧目标保持原位；
  2. 新目录改名最终失败时，把备份改回目标目录；
  3. 只有替换成功后才清理备份，清理失败仅告警，不把已成功的安装判为失败；
  4. 同一目标目录的替换通过 OS 文件锁跨进程串行化。
"""

from __future__ import annotations

import errno
import hashlib
import os
import shutil
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

DEFAULT_RETRIES = 3
DEFAULT_DELAYS = (0.2, 0.5, 1.0)
DEFAULT_LOCK_TIMEOUT = 30.0
_TRANSIENT_WINERRORS = {5, 32, 33}
_TRANSIENT_ERRNOS = {errno.EACCES, errno.EBUSY}


class DirectoryReplaceError(RuntimeError):
    """目录替换失败；消息包含原始错误、回滚结果与残留路径。"""


def _rename(src: Path, dst: Path) -> None:
    os.rename(src, dst)


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _is_transient(exc: OSError) -> bool:
    """仅把权限/共享占用类错误视为可重试；路径不存在、跨盘等错误立即失败。"""
    return (
        getattr(exc, "winerror", None) in _TRANSIENT_WINERRORS
        or exc.errno in _TRANSIENT_ERRNOS
    )


def _validate_retry_args(retries: int, delays: tuple[float, ...]) -> None:
    if retries < 0:
        raise ValueError("retries 不能小于 0")
    if len(delays) < retries:
        raise ValueError("delays 长度不能小于 retries")


def _rename_with_retry(
    src: Path,
    dst: Path,
    *,
    retries: int = DEFAULT_RETRIES,
    delays: tuple[float, ...] = DEFAULT_DELAYS,
) -> int:
    """改名并按 delays 做有界重试，返回实际尝试次数（含首次）。"""
    _validate_retry_args(retries, delays)
    for attempt in range(retries + 1):
        try:
            _rename(src, dst)
            return attempt + 1
        except OSError as exc:
            if not _is_transient(exc) or attempt >= retries:
                raise
            _sleep(delays[attempt])
    raise AssertionError("unreachable")


@contextmanager
def _target_lock(dst: Path, *, timeout: float = DEFAULT_LOCK_TIMEOUT):
    """按目标绝对路径生成跨进程 OS 锁；锁文件放系统临时目录，不污染技能库。"""
    resolved = str(dst.resolve(strict=False)).lower() if os.name == "nt" else str(dst.resolve(strict=False))
    digest = hashlib.sha256(resolved.encode("utf-8")).hexdigest()[:24]
    lock_dir = Path(tempfile.gettempdir()) / "officeace-skill-replace-locks"
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock_path = lock_dir / f"{digest}.lock"
    # a+b 避免截断其他进程正在锁定的文件；Windows 锁定前确保文件至少有 1 字节。
    fh = open(lock_path, "a+b")
    try:
        if fh.seek(0, os.SEEK_END) == 0:
            fh.write(b"\0")
            fh.flush()
        if os.name == "nt":
            import msvcrt

            deadline = time.monotonic() + max(0.0, timeout)
            while True:
                try:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in _TRANSIENT_ERRNOS or time.monotonic() >= deadline:
                        raise TimeoutError(f"等待技能目录替换锁超时：{dst}") from exc
                    _sleep(0.05)
            try:
                yield
            finally:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            deadline = time.monotonic() + max(0.0, timeout)
            while True:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EAGAIN) or time.monotonic() >= deadline:
                        raise TimeoutError(f"等待技能目录替换锁超时：{dst}") from exc
                    _sleep(0.05)
            try:
                yield
            finally:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    finally:
        fh.close()


def _cleanup_backup(path: Path, *, retries: int, delays: tuple[float, ...]) -> None:
    """替换成功后清理备份；失败只告警并保留备份，避免误报安装失败。"""
    for attempt in range(retries + 1):
        try:
            shutil.rmtree(path)
            return
        except FileNotFoundError:
            return
        except (OSError, SystemExit) as exc:
            # 某些宿主环境会通过 SystemExit 执行批量删除保护。替换已经成功，
            # 清理受限时只保留备份并告警，不能把已完成的安装反过来判为失败。
            if attempt >= retries or isinstance(exc, SystemExit):
                print(
                    f"警告：新技能目录已替换成功，但旧目录备份暂未清理：{path}（{exc}）",
                    file=sys.stderr,
                )
                return
            _sleep(delays[attempt])


def replace_directory(
    src: Path | str,
    dst: Path | str,
    *,
    retries: int = DEFAULT_RETRIES,
    delays: tuple[float, ...] = DEFAULT_DELAYS,
    lock_timeout: float = DEFAULT_LOCK_TIMEOUT,
) -> None:
    """用已准备好的临时目录 ``src`` 替换 ``dst``，失败时恢复旧目录。

    要求 ``src`` 与 ``dst`` 位于同一父目录，确保改名不跨卷。``src`` 复制失败不应调用本函数。
    """
    _validate_retry_args(retries, delays)
    src_path = Path(src)
    dst_path = Path(dst)
    if not src_path.is_dir():
        raise DirectoryReplaceError(f"待替换的临时技能目录不存在或不是目录：{src_path}")
    if src_path.resolve() == dst_path.resolve():
        raise DirectoryReplaceError(f"临时目录不能与目标目录相同：{src_path}")
    if src_path.parent.resolve() != dst_path.parent.resolve():
        raise DirectoryReplaceError(
            f"临时目录与目标目录必须位于同一父目录才能可靠改名：{src_path} -> {dst_path}"
        )

    with _target_lock(dst_path, timeout=lock_timeout):
        backup = dst_path.parent / f".{dst_path.name}.bak-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        had_old = dst_path.exists()
        if had_old:
            try:
                _rename_with_retry(dst_path, backup, retries=retries, delays=delays)
            except OSError as exc:
                raise DirectoryReplaceError(
                    f"备份旧技能目录失败，目标未改动：{dst_path}（{exc}）"
                ) from exc

        try:
            _rename_with_retry(src_path, dst_path, retries=retries, delays=delays)
        except OSError as exc:
            if not had_old:
                raise DirectoryReplaceError(
                    f"新技能目录改名失败，临时目录已保留：{src_path} -> {dst_path}（{exc}）"
                ) from exc
            try:
                _rename_with_retry(backup, dst_path, retries=retries, delays=delays)
            except OSError as rollback_exc:
                raise DirectoryReplaceError(
                    "新技能目录改名失败且旧目录回滚失败："
                    f"{src_path} -> {dst_path}（原始错误：{exc}）；"
                    f"旧目录备份保留在 {backup}（回滚错误：{rollback_exc}）"
                ) from exc
            raise DirectoryReplaceError(
                f"新技能目录改名失败，已恢复旧目录：{dst_path}（{exc}）"
            ) from exc

        if had_old:
            _cleanup_backup(backup, retries=retries, delays=delays)
