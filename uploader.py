#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
YouTube Studio 로컬 업로더 (Google Drive for Desktop + Playwright)
=================================================================

Google Drive의 `youtube-upload-queue` 폴더를 감시하다가 `jobs/*.json` 파일이 생기면
`videos/` 안의 원본 영상을 **재압축 없이** YouTube Studio에 업로드하고,
결과를 `results/{job_id}.json` 으로 남깁니다.

안전 원칙
---------
* 공개 상태는 **항상 `비공개(Private)`** 로만 저장합니다.
  job JSON에 다른 값이 적혀 있어도 무시하고 경고만 남깁니다. (승인 없는 공개 금지)
* 같은 `job_id` 로 이미 성공한 결과가 있으면 다시 업로드하지 않습니다. (중복 방지)
* 처리된 job JSON은 `archive/` 로 옮겨 같은 작업이 반복되지 않게 합니다.

사용법
------
    python uploader.py --login          # 최초 1회: 브라우저에서 직접 로그인 (세션 저장)
    python uploader.py                  # 감시 모드 (10초 간격)
    python uploader.py --once           # 지금 큐에 있는 작업만 처리하고 종료
    python uploader.py --job jobs/x.json --dry-run   # 검증만
    python uploader.py --check          # 설치/환경 점검
    python uploader.py --self-test      # 브라우저 없이 로직 자체 점검

Python 3.9+ / Windows 11 기준으로 작성했습니다.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, Sequence

VERSION = "1.0.0"
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = SCRIPT_DIR / "config.json"

STUDIO_URL = "https://studio.youtube.com"
QUEUE_FOLDER_NAME = "youtube-upload-queue"
SUBDIR_NAMES = ("videos", "jobs", "results", "archive")

# YouTube 입력 한도
MAX_TITLE_LEN = 100
MAX_DESC_LEN = 5000
MAX_TAGS_CHARS = 500


# ---------------------------------------------------------------------------
# 설정 / 로그
# ---------------------------------------------------------------------------

DEFAULT_CONFIG: dict[str, Any] = {
    "drive_root": None,                     # 예: "G:\\내 드라이브\\youtube-upload-queue"
    "profile_dir": "profile",               # uploader.py 기준 상대경로 또는 절대경로
    "browser_channel": "chrome",            # "chrome" | "msedge" | null(번들 Chromium)
    "poll_seconds": 10,
    "stable_interval_seconds": 2.0,
    "stable_checks": 3,
    "file_wait_timeout_seconds": 1800,
    "upload_timeout_seconds": 3600,
    "hd_check_timeout_seconds": 180,
    "headless": False,
    "archive_failed_jobs": True,
    "log_file": "uploader.log",
    "default_language": "ko",
    "max_post_upload_wait_seconds": 900,
}


class JobError(Exception):
    """job 처리 중 사용자에게 그대로 보여줄 수 있는 오류."""


class LoginRequired(JobError):
    """YouTube Studio 세션이 없거나 만료됨 → `--login` 필요."""


class Logger:
    def __init__(self, log_path: Optional[Path] = None):
        self.log_path = log_path

    def __call__(self, message: str, level: str = "INFO") -> None:
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{stamp}] {level:<5} {message}"
        try:
            print(line, flush=True)
        except Exception:
            pass
        if self.log_path is not None:
            try:
                with self.log_path.open("a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
            except OSError:
                pass


def setup_console() -> None:
    """Windows 콘솔(cp949)에서 한글이 깨지지 않게."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


def load_config(path: Optional[Path]) -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if path and path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                cfg.update(data)
        except Exception as exc:  # 설정 파일이 깨져도 기본값으로 진행
            print(f"[WARN ] config.json 을 읽지 못했습니다: {exc}", file=sys.stderr)
    # 환경변수 우선
    env_map = {
        "YTQ_DRIVE_ROOT": "drive_root",
        "YTQ_PROFILE_DIR": "profile_dir",
        "YTQ_BROWSER_CHANNEL": "browser_channel",
        "YTQ_POLL_SECONDS": "poll_seconds",
    }
    for env_key, cfg_key in env_map.items():
        if os.environ.get(env_key):
            cfg[cfg_key] = os.environ[env_key]
    for key in ("poll_seconds", "stable_checks", "file_wait_timeout_seconds",
                "upload_timeout_seconds", "hd_check_timeout_seconds"):
        try:
            cfg[key] = int(cfg[key])
        except (TypeError, ValueError):
            cfg[key] = DEFAULT_CONFIG[key]
    try:
        cfg["stable_interval_seconds"] = float(cfg["stable_interval_seconds"])
    except (TypeError, ValueError):
        cfg["stable_interval_seconds"] = DEFAULT_CONFIG["stable_interval_seconds"]
    return cfg


def profile_dir(cfg: dict[str, Any]) -> Path:
    raw = Path(str(cfg.get("profile_dir") or "profile"))
    return raw if raw.is_absolute() else (SCRIPT_DIR / raw)


# ---------------------------------------------------------------------------
# Drive 루트 탐색
# ---------------------------------------------------------------------------

def drive_root_candidates() -> list[Path]:
    """Google Drive for Desktop 의 `내 드라이브/My Drive` 아래 큐 폴더 후보."""
    cands: list[Path] = []
    env = os.environ.get("YTQ_DRIVE_ROOT")
    if env:
        cands.append(Path(env))
    names = ["내 드라이브", "My Drive"]
    for letter in "DEFGHIJKLMNOPQRSTUVWXYZ":
        for name in names:
            cands.append(Path(f"{letter}:\\{name}\\{QUEUE_FOLDER_NAME}"))
            cands.append(Path(f"{letter}:/{name}/{QUEUE_FOLDER_NAME}"))  # 테스트/비Windows
    home = Path.home()
    for name in names:
        cands.append(home / "Google Drive" / name / QUEUE_FOLDER_NAME)
        cands.append(home / name / QUEUE_FOLDER_NAME)
    return cands


def resolve_drive_root(cfg: dict[str, Any], explicit: Optional[str] = None) -> Path:
    if explicit:
        root = Path(explicit)
        if not root.exists():
            raise SystemExit(f"지정한 Drive 폴더가 없습니다: {root}")
        return root
    configured = cfg.get("drive_root")
    if configured:
        root = Path(str(configured))
        if root.exists():
            return root
        print(f"[WARN ] config.json 의 drive_root 가 없습니다: {root} → 자동 탐색")
    for cand in drive_root_candidates():
        try:
            if cand.is_dir() and (cand / "jobs").is_dir():
                return cand
        except OSError:
            continue
    for cand in drive_root_candidates():
        try:
            if cand.is_dir():
                return cand
        except OSError:
            continue
    raise SystemExit(
        "Google Drive 의 youtube-upload-queue 폴더를 찾지 못했습니다.\n"
        "· Google Drive for Desktop 이 실행 중인지 확인하세요.\n"
        "· 드라이브 문자를 확인한 뒤 --drive-root \"G:\\내 드라이브\\youtube-upload-queue\" 처럼 지정하세요."
    )


def ensure_layout(root: Path) -> dict[str, Path]:
    layout = {"root": root}
    root.mkdir(parents=True, exist_ok=True)
    for name in SUBDIR_NAMES:
        folder = root / name
        folder.mkdir(parents=True, exist_ok=True)
        layout[name] = folder
    return layout


# ---------------------------------------------------------------------------
# 파일 동기화 대기 (Google Drive)
# ---------------------------------------------------------------------------

FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x00400000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x00040000


def is_cloud_placeholder(path: Path) -> bool:
    """Windows 에서 아직 로컬에 내려받지 않은 '클라우드 전용' 파일인지 확인."""
    if platform.system() != "Windows":
        return False
    try:
        import ctypes

        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))  # type: ignore[attr-defined]
        if attrs == -1:
            return False
        return bool(attrs & (FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | FILE_ATTRIBUTE_RECALL_ON_OPEN))
    except Exception:
        return False


def hydrate_file(path: Path, log: Logger, chunk_size: int = 8 * 1024 * 1024) -> None:
    """Drive 스트리밍 파일을 끝까지 읽어 로컬에 실제로 내려받게 한다."""
    if not is_cloud_placeholder(path):
        return
    log(f"클라우드 전용 파일 → 로컬 다운로드 시작: {path.name}")
    with path.open("rb") as fh:
        while fh.read(chunk_size):
            pass
    for _ in range(300):  # 최대 10분
        if not is_cloud_placeholder(path):
            log("로컬 다운로드 완료")
            return
        time.sleep(2.0)
    log("로컬 다운로드 확인이 지연되고 있습니다. 업로드를 계속 진행합니다.", "WARN")


def wait_for_stable_file(
    path: Path,
    *,
    interval: float,
    required_checks: int,
    timeout: float,
    log: Logger,
    hydrate: bool = True,
) -> int:
    """파일이 생기고 크기가 안정될 때까지 대기하고 최종 크기를 돌려준다."""
    required_checks = max(2, int(required_checks))
    start = time.time()
    last_size: Optional[int] = None
    stable = 0
    announced = False
    while True:
        if not path.exists():
            if time.time() - start > timeout:
                raise JobError(f"영상 파일이 없습니다: {path}")
            if not announced:
                log(f"영상 파일 동기화 대기 중… ({path.name})")
                announced = True
            time.sleep(interval)
            continue
        try:
            size = path.stat().st_size
        except OSError:
            size = -1
        if size > 0 and size == last_size:
            stable += 1
        else:
            stable = 0
            last_size = size
        if size > 0 and stable >= required_checks - 1:
            log(f"파일 크기 안정 확인: {path.name} / {size:,} bytes")
            if hydrate:
                hydrate_file(path, log)
                try:
                    size = path.stat().st_size
                except OSError:
                    pass
            return int(size)
        if time.time() - start > timeout:
            raise JobError(
                f"영상 파일 동기화가 {int(timeout)}초 안에 끝나지 않았습니다: {path}"
            )
        time.sleep(interval)


# ---------------------------------------------------------------------------
# job JSON
# ---------------------------------------------------------------------------

def as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("true", "1", "yes", "y", "예", "네", "켜기", "on"):
        return True
    if text in ("false", "0", "no", "n", "아니요", "아니오", "끄기", "off", ""):
        return False
    return default


def safe_id(raw: str) -> str:
    cleaned = re.sub(r"[^\w.-]+", "-", str(raw), flags=re.UNICODE).strip("-._")
    return cleaned or "job"


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


def normalize_job(raw: dict[str, Any], source: Path, cfg: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise JobError("job JSON 은 객체({...}) 여야 합니다.")

    job_id = safe_id(raw.get("job_id") or source.stem)

    video_file = str(raw.get("video_file") or "").strip()
    if not video_file:
        raise JobError("`video_file` 이 필요합니다. (videos 폴더 안의 파일 이름)")
    if Path(video_file).name != video_file or video_file in (".", ".."):
        raise JobError(f"`video_file` 은 파일 이름만 적어 주세요 (하위 경로 불가): {video_file}")

    title = str(raw.get("title") or "").strip()
    if not title:
        raise JobError("`title` 이 필요합니다.")
    if len(title) > MAX_TITLE_LEN:
        raise JobError(f"제목이 {MAX_TITLE_LEN}자를 넘습니다 ({len(title)}자).")

    description = str(raw.get("description") or "")
    if len(description) > MAX_DESC_LEN:
        raise JobError(f"설명이 {MAX_DESC_LEN}자를 넘습니다 ({len(description)}자).")

    raw_tags = raw.get("tags") or []
    if isinstance(raw_tags, str):
        tags = [t.strip() for t in re.split(r"[,\n]", raw_tags) if t.strip()]
    elif isinstance(raw_tags, (list, tuple)):
        tags = [str(t).strip() for t in raw_tags if str(t).strip()]
    else:
        tags = []

    warnings: list[str] = []
    visibility = str(raw.get("visibility") or "private").strip().lower()
    if visibility not in ("private", "비공개", ""):
        warnings.append(
            f"visibility='{visibility}' 요청이 있었지만 안전 규칙에 따라 '비공개'로 업로드합니다."
        )

    thumbnail = raw.get("thumbnail_file")
    if thumbnail:
        thumbnail = str(thumbnail).strip()
        if Path(thumbnail).name != thumbnail:
            raise JobError("`thumbnail_file` 은 파일 이름만 적어 주세요.")

    job = {
        "job_id": job_id,
        "source_path": str(source),
        "video_file": video_file,
        "title": title,
        "description": description,
        "tags": tags,
        "playlist": (str(raw.get("playlist")).strip() if raw.get("playlist") else None),
        "made_for_kids": as_bool(raw.get("made_for_kids"), False),
        "synthetic_media": as_bool(raw.get("synthetic_media"), True),
        "paid_promotion": as_bool(raw.get("paid_promotion"), False),
        "thumbnail_file": thumbnail or None,
        "category": raw.get("category"),
        "language": str(raw.get("language") or cfg.get("default_language") or "ko"),
        "visibility": "private",  # 강제
        "note": raw.get("note"),
        "raw": raw,
    }
    job["_warnings"] = warnings
    return job


def validate_job_limits(job: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    joined = ",".join(job["tags"])
    if len(joined) > MAX_TAGS_CHARS:
        warnings.append(f"태그 전체 길이가 {len(joined)}자로 YouTube 권장 한도(약 {MAX_TAGS_CHARS}자)를 넘습니다.")
    if re.search(r"[<>]", job["title"]):
        warnings.append("제목에 '<' 또는 '>' 가 있어 YouTube가 임의로 바꿀 수 있습니다.")
    return warnings


def existing_result(results_dir: Path, job_id: str) -> Optional[dict[str, Any]]:
    path = results_dir / f"{job_id}.json"
    if not path.exists():
        return None
    try:
        data = read_json(path)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def archive_job(job_path: Path, archive_dir: Path, suffix: str = "", log: Optional[Logger] = None) -> Path:
    archive_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = archive_dir / f"{stamp}_{job_path.stem}{suffix}.json"
    counter = 1
    while dest.exists():
        dest = archive_dir / f"{stamp}_{job_path.stem}{suffix}_{counter}.json"
        counter += 1
    shutil.move(str(job_path), str(dest))
    if log:
        log(f"job 이동 → archive/{dest.name}")
    return dest


# ---------------------------------------------------------------------------
# Playwright 유틸
# ---------------------------------------------------------------------------

def import_playwright():
    try:
        from playwright.sync_api import TimeoutError as PWTimeoutError  # noqa: F401
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover
        raise SystemExit(
            "playwright 가 설치되어 있지 않습니다.\n"
            "  python -m pip install -r requirements.txt\n"
            "  python -m playwright install chromium\n"
            f"({exc})"
        )
    return sync_playwright


def launch_context(pw, cfg: dict[str, Any], headless: Optional[bool] = None):
    """저장된 세션(profile 폴더)을 사용하는 브라우저 컨텍스트를 연다."""
    prof = profile_dir(cfg)
    prof.mkdir(parents=True, exist_ok=True)
    headless = bool(cfg.get("headless")) if headless is None else headless
    args = [
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-blink-features=AutomationControlled",
        "--lang=ko-KR",
        "--window-size=1440,960",
    ]
    kwargs: dict[str, Any] = dict(
        user_data_dir=str(prof),
        headless=headless,
        args=args,
        ignore_default_args=["--enable-automation"],
        viewport={"width": 1440, "height": 900} if not headless else None,
        locale="ko-KR",
        timezone_id="Asia/Seoul",
        accept_downloads=True,
    )
    channel = cfg.get("browser_channel")
    errors: list[str] = []
    if channel:
        try:
            return pw.chromium.launch_persistent_context(channel=str(channel), **kwargs)
        except Exception as exc:  # Chrome 미설치 등
            errors.append(f"channel={channel}: {exc}")
    try:
        return pw.chromium.launch_persistent_context(**kwargs)
    except Exception as exc:
        errors.append(f"chromium: {exc}")
    raise SystemExit("브라우저를 실행하지 못했습니다.\n" + "\n".join(errors))


def harden_context(context) -> None:
    """자동화 흔적을 조금 줄인다(차단 완화 목적)."""
    try:
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )
    except Exception:
        pass


def attach_page(context):
    page = context.pages[0] if context.pages else context.new_page()
    page.set_default_timeout(30_000)
    page.set_default_navigation_timeout(90_000)
    return page


def _locators(page, css: Sequence[Any] = (), texts: Sequence[str] = (), roles: Sequence[tuple[str, str]] = ()):
    out = []
    for sel in css:
        try:
            out.append(sel if hasattr(sel, "first") else page.locator(str(sel)))
        except Exception:
            continue
    for pattern in texts:
        try:
            out.append(page.get_by_text(re.compile(pattern)))
        except Exception:
            continue
    for role, pattern in roles:
        try:
            out.append(page.get_by_role(role, name=re.compile(pattern)))
        except Exception:
            continue
    return out


def wait_visible(
    page,
    *,
    css: Sequence[Any] = (),
    texts: Sequence[str] = (),
    roles: Sequence[tuple[str, str]] = (),
    timeout: float = 20_000,
    required: bool = True,
    desc: str = "",
):
    deadline = time.time() + timeout / 1000.0
    while True:
        for loc in _locators(page, css, texts, roles):
            try:
                if loc.count() > 0:
                    target = loc.first
                    if target.is_visible():
                        return target
            except Exception:
                continue
        if time.time() >= deadline:
            if required:
                raise JobError(f"화면에서 찾지 못했습니다: {desc or css or texts or roles}")
            return None
        page.wait_for_timeout(250)


def click_any(
    page,
    *,
    css: Sequence[Any] = (),
    texts: Sequence[str] = (),
    roles: Sequence[tuple[str, str]] = (),
    timeout: float = 20_000,
    required: bool = True,
    desc: str = "",
) -> bool:
    target = wait_visible(page, css=css, texts=texts, roles=roles, timeout=timeout,
                          required=required, desc=desc)
    if target is None:
        return False
    try:
        target.scroll_into_view_if_needed(timeout=3_000)
    except Exception:
        pass
    target.click(timeout=8_000)
    return True


def set_contenteditable(page, element, value: str, desc: str = "텍스트") -> None:
    element.scroll_into_view_if_needed(timeout=5_000)
    element.click()
    page.wait_for_timeout(120)
    page.keyboard.press("Control+A")
    page.keyboard.press("Delete")
    try:
        element.fill(value)
    except Exception:
        page.keyboard.insert_text(value)
    page.wait_for_timeout(150)
    try:
        got = (element.inner_text() or "").strip()
    except Exception:
        got = ""
    if value.strip() and not got:
        # Polymer 에디터에서 fill 이 먹지 않는 경우
        element.click()
        page.keyboard.press("Control+A")
        page.keyboard.press("Delete")
        page.keyboard.insert_text(value)
        page.wait_for_timeout(150)


def element_checked(element) -> Optional[bool]:
    for attr in ("aria-checked", "aria-selected"):
        try:
            value = element.get_attribute(attr)
        except Exception:
            value = None
        if value in ("true", "false"):
            return value == "true"
    try:
        return element.is_checked()
    except Exception:
        return None


def answer_radio(page, *, yes_patterns: Sequence[str], no_patterns: Sequence[str],
                 answer_yes: bool, desc: str, timeout: float = 8_000) -> bool:
    patterns = yes_patterns if answer_yes else no_patterns
    roles = [("radio", p) for p in patterns]
    target = wait_visible(page, roles=roles, timeout=timeout, required=False)
    if target is None:
        return False
    for attempt in range(2):
        if element_checked(target) is True:
            return True
        try:
            target.click(timeout=5_000)
        except Exception:
            return False
        page.wait_for_timeout(250)
    state = element_checked(target)
    return state is not False


def set_checkbox(page, *, patterns: Sequence[str], checked: bool, desc: str,
                 timeout: float = 8_000) -> bool:
    roles = [("checkbox", p) for p in patterns]
    target = wait_visible(page, roles=roles, timeout=timeout, required=False)
    if target is None:
        return False
    current = element_checked(target)
    if current == checked:
        return True
    try:
        target.click(timeout=5_000)
        page.wait_for_timeout(250)
    except Exception:
        return False
    return element_checked(target) in (checked, None)


# ---------------------------------------------------------------------------
# YouTube Studio 화면 조작
# ---------------------------------------------------------------------------

CREATE_BUTTON_CSS = ["ytcp-button.ytcpAppHeaderCreateIcon", "#create-icon", "ytcp-button#create-icon"]
UPLOAD_MENU_CSS = ['tp-yt-paper-item[test-id="upload"]']
DIALOG_CSS = ["ytcp-uploads-dialog"]
TITLE_CSS = [
    "#title-textarea #textbox",
    "ytcp-social-suggestions-textbox#title-textarea #textbox",
    "div#textbox[aria-label*='제목']",
    "#textbox",
]
DESC_CSS = [
    "#description-textarea #textbox",
    "ytcp-social-suggestions-textbox#description-textarea #textbox",
]


def ensure_studio(page, log: Logger) -> None:
    """Studio 홈을 열고 로그인 상태를 확인한다."""
    if "studio.youtube.com" not in (page.url or ""):
        page.goto(STUDIO_URL, wait_until="domcontentloaded")
    deadline = time.time() + 90
    while time.time() < deadline:
        url = page.url or ""
        if "accounts.google.com" in url:
            raise LoginRequired(
                "YouTube Studio 로그인이 필요합니다. PC에서 `python uploader.py --login` 을 한 번 실행해 주세요."
            )
        found = wait_visible(page, css=CREATE_BUTTON_CSS,
                             roles=[("button", r"^(만들기|Create)$")],
                             timeout=1_500, required=False)
        if found is not None:
            log(f"Studio 접속 확인: {url}")
            return
        if "youtube.com" in url and "/channel/" not in url and "studio" not in url:
            page.goto(STUDIO_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(1_000)
    raise LoginRequired(
        "YouTube Studio 화면을 확인하지 못했습니다(로그인 만료 가능). `python uploader.py --login` 으로 다시 로그인해 주세요."
    )


def open_upload_dialog(page, video_path: Path, log: Logger) -> None:
    """만들기 → 동영상 업로드 → 파일 선택."""
    click_any(
        page,
        css=CREATE_BUTTON_CSS,
        roles=[("button", r"^(만들기|Create)$")],
        desc="만들기 버튼",
        timeout=30_000,
    )
    menu_item = wait_visible(
        page,
        css=UPLOAD_MENU_CSS,
        roles=[("menuitem", r"(동영상 업로드|Upload videos)")],
        desc="동영상 업로드 메뉴",
        timeout=20_000,
    )
    log(f"업로드 파일 선택: {video_path.name}")
    try:
        with page.expect_file_chooser(timeout=25_000) as chooser_info:
            menu_item.click()
        chooser_info.value.set_files(str(video_path))
    except Exception:
        # 일부 빌드에서는 파일 선택창이 늦게 뜨거나 input 이 직접 노출된다.
        try:
            page.set_input_files("input[type=file]", str(video_path), timeout=30_000)
        except Exception:
            page.set_input_files("ytcp-uploads-dialog input[type=file]", str(video_path), timeout=30_000)
    wait_visible(page, css=DIALOG_CSS, desc="업로드 대화상자", timeout=90_000)


def fill_title_description(page, job: dict[str, Any], log: Logger, warnings: list[str]) -> None:
    title_box = wait_visible(page, css=TITLE_CSS, desc="제목 입력란", timeout=45_000)
    set_contenteditable(page, title_box, job["title"], desc="제목")
    log("제목 입력 완료")

    desc_box = wait_visible(page, css=DESC_CSS, timeout=10_000, required=False)
    if desc_box is None:
        # #textbox 가 두 개인 경우 두 번째를 설명으로 사용
        try:
            candidates = page.locator("#textbox")
            if candidates.count() >= 2:
                desc_box = candidates.nth(1)
        except Exception:
            desc_box = None
    if desc_box is None:
        warnings.append("설명 입력란을 찾지 못했습니다. Studio에서 직접 확인해 주세요.")
    elif job["description"]:
        set_contenteditable(page, desc_box, job["description"], desc="설명")
        log("설명 입력 완료")


def apply_thumbnail(page, job: dict[str, Any], videos_dir: Path, log: Logger,
                    warnings: list[str]) -> None:
    name = job.get("thumbnail_file")
    if not name:
        return
    path = videos_dir / name
    if not path.exists():
        warnings.append(f"썸네일 파일을 찾지 못했습니다: {name}")
        return
    clicked = click_any(
        page,
        css=["ytcp-thumbnails-compact-editor-uploader #select-button",
             "ytcp-thumbnail-editor #select-button", "#select-button"],
        texts=[r"썸네일 업로드", r"Upload thumbnail"],
        timeout=5_000, required=False,
    )
    if not clicked:
        warnings.append("썸네일 업로드 버튼을 찾지 못했습니다.")
        return
    try:
        page.set_input_files(
            "ytcp-thumbnails-compact-editor-uploader input[type=file], ytcp-thumbnail-editor input[type=file]",
            str(path), timeout=20_000,
        )
        page.wait_for_timeout(1_500)
        log("썸네일 업로드 완료")
    except Exception as exc:
        warnings.append(f"썸네일 업로드 실패: {exc}")


def apply_playlist(page, job: dict[str, Any], log: Logger, warnings: list[str]) -> None:
    name = job.get("playlist")
    if not name:
        return
    log(f"재생목록 선택 시도: {name}")
    opened = click_any(
        page,
        css=["ytcp-playlist-dropdown #select-button", "#playlist-dropdown", "ytcp-playlist-dropdown"],
        texts=[r"재생목록 선택", r"Select playlist"],
        timeout=6_000, required=False,
    )
    if not opened:
        warnings.append(f"재생목록 드롭다운을 열지 못했습니다('{name}').")
        return
    page.wait_for_timeout(1_000)
    try:
        box = page.locator("tp-yt-paper-checkbox").filter(has_text=re.compile(re.escape(name))).first
        if box.count() > 0 and box.is_visible():
            box.click()
            page.wait_for_timeout(300)
            click_any(page, css=["#save-button"],
                      texts=[r"^완료$", r"^Done$", r"^저장$"],
                      timeout=5_000, required=False)
            log(f"재생목록 지정: {name}")
        else:
            warnings.append(f"재생목록 '{name}' 을(를) 목록에서 찾지 못했습니다. Studio에서 직접 지정해 주세요.")
            page.keyboard.press("Escape")
    except Exception as exc:
        warnings.append(f"재생목록 지정 중 오류: {exc}")
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass


def fill_tags(page, tags: Sequence[str], log: Logger, warnings: list[str]) -> None:
    if not tags:
        return
    box = wait_visible(
        page,
        css=["#tags-container input", "#tags-container #text-input",
             "input[aria-label='Tags']", "input[aria-label='태그']", "ytcp-chip-bar input"],
        timeout=10_000, required=False,
    )
    if box is None:
        warnings.append("태그 입력란을 찾지 못했습니다. 태그를 직접 넣어 주세요.")
        return
    try:
        for tag in tags:
            box.click()
            page.keyboard.type(tag, delay=15)
            page.keyboard.press("Enter")
            page.wait_for_timeout(120)
        log(f"태그 {len(tags)}개 입력 완료")
    except Exception as exc:
        warnings.append(f"태그 입력 중 오류: {exc}")


def expand_more(page) -> bool:
    return click_any(
        page,
        css=["#toggle-button", "ytcp-button#toggle-button"],
        texts=[r"^더보기$", r"^Show more$"],
        timeout=6_000, required=False,
    )


def apply_more_options(page, job: dict[str, Any], log: Logger, warnings: list[str]) -> None:
    expand_more(page)
    page.wait_for_timeout(500)

    fill_tags(page, job["tags"], log, warnings)

    answered = answer_radio(
        page,
        yes_patterns=[
            r"^예.*변경된 콘텐츠",
            r"예, 변경된 콘텐츠입니다",
            r"Yes.*altered content",
        ],
        no_patterns=[
            r"^아니요.*변경된 콘텐츠",
            r"아니요, 변경된 콘텐츠가 아닙니다",
            r"No.*altered content",
        ],
        answer_yes=job["synthetic_media"],
        desc="변경된 콘텐츠 여부",
        timeout=8_000,
    )
    if answered:
        log(f"변경된 콘텐츠(합성 미디어): {'예' if job['synthetic_media'] else '아니요'}")
    else:
        warnings.append("'변경된 콘텐츠' 항목을 찾지 못했습니다. Studio에서 직접 확인해 주세요.")

    checked = set_checkbox(
        page,
        patterns=[r"유료 프로모션", r"paid promotion"],
        checked=job["paid_promotion"],
        desc="유료 프로모션",
        timeout=6_000,
    )
    if checked:
        log(f"유료 프로모션: {'포함' if job['paid_promotion'] else '아니요'}")
    else:
        warnings.append("'유료 프로모션' 체크박스를 찾지 못했습니다. Studio에서 직접 확인해 주세요.")

    if job.get("category"):
        applied = click_any(page, css=["#category", "ytcp-text-dropdown#category"],
                            timeout=4_000, required=False)
        if applied:
            chosen = click_any(page, texts=[re.escape(str(job["category"]))],
                               timeout=4_000, required=False)
            if not chosen:
                warnings.append(f"카테고리 '{job['category']}' 를 선택하지 못했습니다.")
                page.keyboard.press("Escape")
        else:
            warnings.append("카테고리 선택 상자를 찾지 못했습니다.")


def set_audience(page, made_for_kids: bool, log: Logger, warnings: list[str]) -> bool:
    """'아동용인가요?' 항목 선택 (필수 응답)."""
    name_sel = "VIDEO_MADE_FOR_KIDS_MFK" if made_for_kids else "VIDEO_MADE_FOR_KIDS_NOT_MFK"
    css = [f"tp-yt-paper-radio-button[name='{name_sel}']",
           f"ytkc-made-for-kids-select tp-yt-paper-radio-button[name='{name_sel}']"]
    target = wait_visible(page, css=css, timeout=6_000, required=False)
    if target is not None:
        if element_checked(target) is False:
            target.click(timeout=5_000)
        return True
    if made_for_kids:
        return answer_radio(
            page,
            yes_patterns=[r"예, 아동용입니다", r"Yes, (it|this video) is made for kids", r"아동용입니다"],
            no_patterns=[],
            answer_yes=True, desc="아동용 여부", timeout=6_000,
        )
    return answer_radio(
        page,
        yes_patterns=[],
        no_patterns=[r"아니요, 아동용이 아닙니다", r"아니요, 아동용 아님",
                     r"No, (it|this video) is not made for kids"],
        answer_yes=False, desc="아동용 여부", timeout=6_000,
    )


def wait_upload_progress(page, log: Logger, timeout: float) -> None:
    """업로드 진행률이 100%에 도달할 때까지 기다린다(진행률 표시가 없으면 통과)."""
    deadline = time.time() + timeout
    announced = 0
    while time.time() < deadline:
        try:
            progress = page.locator("ytcp-video-upload-progress").first
            if progress.count() == 0:
                return
            text = progress.inner_text(timeout=2_000)
        except Exception:
            return
        match = re.search(r"(\d{1,3})\s*%", text or "")
        if not match:
            return
        pct = int(match.group(1))
        if pct >= 100:
            log("업로드 전송 100% 확인")
            return
        if pct >= announced + 25:
            announced = pct
            log(f"업로드 진행 {pct}%")
        page.wait_for_timeout(2_000)
    log("업로드 진행률 대기를 시간 초과로 종료하고 계속 진행합니다.", "WARN")


def click_next(page, times: int, log: Logger, timeout: float) -> None:
    for index in range(times):
        button = wait_visible(page, css=["#next-button"],
                              roles=[("button", r"^다음$|^Next$")],
                              desc=f"다음 버튼({index + 1}/{times})", timeout=timeout)
        # 업로드가 끝나기 전에는 비활성일 수 있으므로 활성화를 기다린다.
        deadline = time.time() + timeout / 1000.0
        while time.time() < deadline:
            disabled = False
            try:
                disabled = (button.get_attribute("aria-disabled") == "true") or button.is_disabled()
            except Exception:
                disabled = False
            if not disabled:
                break
            page.wait_for_timeout(1_000)
        button.click(timeout=15_000)
        log(f"'{index + 1}단계' 다음 클릭")
        page.wait_for_timeout(800)


def choose_private(page, log: Logger) -> None:
    clicked = click_any(
        page,
        css=[
            'tp-yt-paper-radio-button[name="PRIVATE"]',
            "#private-radio-button",
            "#privacy-radios tp-yt-paper-radio-button[name='PRIVATE']",
            "ytcp-video-visibility-select tp-yt-paper-radio-button[name='PRIVATE']",
        ],
        roles=[("radio", r"^비공개$|^Private$")],
        desc="비공개 라디오",
        timeout=60_000,
    )
    if not clicked:
        raise JobError("'비공개' 선택 항목을 찾지 못했습니다. 업로드가 저장되지 않았습니다.")
    page.wait_for_timeout(400)
    chosen = wait_visible(page, roles=[("radio", r"^비공개$|^Private$")], timeout=5_000, required=False)
    state = element_checked(chosen) if chosen is not None else None
    if state is False:
        raise JobError("'비공개' 선택이 적용되지 않았습니다. 안전을 위해 저장을 중단합니다.")
    log("공개 상태: 비공개 선택 확인")


def save_upload(page, log: Logger, timeout: float) -> None:
    button = wait_visible(
        page,
        css=["#done-button"],
        roles=[("button", r"^(저장|동영상 게시|게시|Save)$")],
        desc="저장 버튼",
        timeout=timeout,
    )
    deadline = time.time() + timeout / 1000.0
    while time.time() < deadline:
        disabled = False
        try:
            disabled = (button.get_attribute("aria-disabled") == "true") or button.is_disabled()
        except Exception:
            disabled = False
        if not disabled:
            break
        page.wait_for_timeout(1_000)
    button.click(timeout=20_000)
    log("저장 클릭")


def extract_video_id(page, timeout: float = 90, log: Optional[Logger] = None) -> Optional[str]:
    deadline = time.time() + timeout
    pattern = re.compile(r"(?:youtu\.be/|watch\?v=|/video/|/shorts/)([A-Za-z0-9_-]{11})")
    while time.time() < deadline:
        match = pattern.search(page.url or "")
        if match:
            return match.group(1)
        for scope in ("ytcp-uploads-dialog", "ytcp-video-share-dialog"):
            try:
                loc = page.locator(scope).first
                if loc.count() > 0:
                    text = loc.inner_text(timeout=1_500)
                    found = pattern.search(text or "")
                    if found:
                        return found.group(1)
            except Exception:
                continue
        try:
            value = page.locator("input#share-url, a#share-url").first.input_value(timeout=1_000)
            found = pattern.search(value or "")
            if found:
                return found.group(1)
        except Exception:
            pass
        try:
            href = page.locator("a[href*='youtu.be/'], a[href*='watch?v=']").first.get_attribute("href", timeout=1_000)
            found = pattern.search(href or "")
            if found:
                return found.group(1)
        except Exception:
            pass
        page.wait_for_timeout(1_000)
    return None


def close_upload_dialog(page) -> None:
    try:
        click_any(page, css=["#close-button", "ytcp-button#close-button"],
                  texts=[r"^닫기$", r"^Close$"], timeout=5_000, required=False)
    except Exception:
        pass


def _probe_heights(page, video_id: str) -> tuple[list[int], str]:
    """시청 페이지에서 사용 가능한 화질(height) 목록을 읽는다."""
    detail = ""
    try:
        page.goto(f"https://www.youtube.com/watch?v={video_id}", wait_until="domcontentloaded")
        page.wait_for_timeout(3_500)
        data = page.evaluate(
            """() => {
                try {
                    const pr = window.ytInitialPlayerResponse;
                    if (!pr || !pr.streamingData) return null;
                    const heights = [];
                    const add = (list) => (list || []).forEach(f => { if (f && f.height) heights.push(f.height); });
                    add(pr.streamingData.adaptiveFormats);
                    add(pr.streamingData.formats);
                    return {
                        heights,
                        status: pr.playabilityStatus ? pr.playabilityStatus.status : null,
                        reason: pr.playabilityStatus ? pr.playabilityStatus.reason : null
                    };
                } catch (e) { return null; }
            }"""
        )
        heights: list[int] = []
        if isinstance(data, dict):
            heights = [int(h) for h in (data.get("heights") or [])]
            if data.get("reason"):
                detail = str(data.get("reason"))[:200]
        if not heights:
            # ytInitialPlayerResponse 를 읽지 못한 경우 페이지 HTML 에서 직접 찾는다.
            html = page.content()
            heights = [int(h) for h in re.findall(r'"qualityLabel"\s*:\s*"(\d{2,4})p', html)]
            if not heights:
                block = re.search(r'"adaptiveFormats"\s*:\s*\[(.*?)\]', html, re.S)
                if block:
                    heights = [int(h) for h in re.findall(r'"height"\s*:\s*(\d{2,4})', block.group(1))]
        return heights, detail
    except Exception as exc:
        return [], f"화질 확인 실패: {exc}"


def check_video_quality(page, video_id: str, log: Logger, timeout: float) -> dict[str, Any]:
    """업로드된 영상의 화질 처리 상태를 확인한다 (HD 처리 완료 여부)."""
    deadline = time.time() + max(0.0, timeout)
    attempt = 0
    heights: list[int] = []
    detail = ""
    while True:
        attempt += 1
        heights, detail = _probe_heights(page, video_id)
        top = max(heights) if heights else None
        if top is not None and top >= 720:
            break
        if time.time() >= deadline:
            break
        log(f"화질 처리 대기 중… ({attempt}회차, 현재 최대 {top or '정보 없음'}p)")
        page.wait_for_timeout(15_000)

    info: dict[str, Any] = {
        "sd_hd_status": "unknown",
        "max_height": None,
        "detail": detail,
    }
    if heights:
        top = max(heights)
        info["max_height"] = top
        if top >= 720:
            info["sd_hd_status"] = "hd_ready"
        elif top >= 480:
            info["sd_hd_status"] = "sd_only"
        else:
            info["sd_hd_status"] = "low_resolution"
        info["detail"] = info["detail"] or f"available heights: {sorted(set(heights))}"
    else:
        info["sd_hd_status"] = "processing_or_unknown"
        info["detail"] = info["detail"] or "재생 정보에서 화질 목록을 읽지 못했습니다(처리 중일 수 있음)."
    log(f"화질 확인: {info['sd_hd_status']} (max_height={info['max_height']})")
    return info


# ---------------------------------------------------------------------------
# job 처리
# ---------------------------------------------------------------------------

def process_job(
    page,
    job: dict[str, Any],
    layout: dict[str, Path],
    cfg: dict[str, Any],
    log: Logger,
    dry_run: bool = False,
) -> dict[str, Any]:
    started = time.time()
    warnings: list[str] = list(job.get("_warnings") or [])
    warnings.extend(validate_job_limits(job))
    results_dir = layout["results"]
    video_path = layout["videos"] / job["video_file"]

    log("=" * 70)
    log(f"작업 시작: {job['job_id']} / {job['video_file']} / '{job['title']}'")

    if dry_run and not video_path.exists():
        raise JobError(f"영상 파일이 없습니다: {video_path}")

    size = wait_for_stable_file(
        video_path,
        interval=float(cfg["stable_interval_seconds"]),
        required_checks=int(cfg["stable_checks"]),
        timeout=float(cfg["file_wait_timeout_seconds"]),
        log=log,
    )

    if dry_run:
        log("[dry-run] 파일/스키마 검증만 수행하고 업로드하지 않습니다.")
        return {
            "job_id": job["job_id"],
            "status": "dry_run",
            "video_file": job["video_file"],
            "file_size_bytes": size,
            "title": job["title"],
            "tags": job["tags"],
            "playlist": job["playlist"],
            "warnings": warnings,
        }

    ensure_studio(page, log)
    open_upload_dialog(page, video_path, log)
    log("업로드 대화상자 열림")

    fill_title_description(page, job, log, warnings)

    # 첫 화면에서 바로 처리 가능한 항목들
    apply_thumbnail(page, job, layout["videos"], log, warnings)
    apply_playlist(page, job, log, warnings)

    answered = set_audience(page, job["made_for_kids"], log, warnings)
    if answered:
        log(f"아동용 여부: {'예' if job['made_for_kids'] else '아니요'}")
    else:
        warnings.append("'아동용인가요?' 항목을 찾지 못했습니다. Studio에서 직접 선택해야 할 수 있습니다.")

    apply_more_options(page, job, log, warnings)

    wait_upload_progress(page, log, float(cfg["upload_timeout_seconds"]))

    click_next(page, 3, log, float(cfg["upload_timeout_seconds"]))
    page.wait_for_timeout(1_500)

    choose_private(page, log)
    save_upload(page, log, float(cfg["upload_timeout_seconds"]))

    video_id = extract_video_id(page, timeout=120, log=log)
    if not video_id:
        warning_shot = results_dir / f"{job['job_id']}_{datetime.now():%Y%m%d-%H%M%S}_no_id.png"
        try:
            page.screenshot(path=str(warning_shot), full_page=True)
        except Exception:
            pass
        warnings.append("저장 후 영상 ID를 확인하지 못했습니다. Studio 콘텐츠 목록에서 확인해 주세요.")
        raise JobError("업로드 저장 후 영상 ID를 확인하지 못했습니다.")

    log(f"업로드 완료: video_id={video_id}")
    close_upload_dialog(page)

    quality = check_video_quality(page, video_id, log, float(cfg["hd_check_timeout_seconds"]))

    shot = results_dir / f"{job['job_id']}_{datetime.now():%Y%m%d-%H%M%S}_done.png"
    try:
        page.screenshot(path=str(shot), full_page=False)
    except Exception:
        shot = None

    duration = round(time.time() - started, 1)
    result = {
        "job_id": job["job_id"],
        "status": "success",
        "video_id": video_id,
        "youtube_url": f"https://youtu.be/{video_id}",
        "watch_url": f"https://www.youtube.com/watch?v={video_id}",
        "shorts_url": f"https://www.youtube.com/shorts/{video_id}",
        "studio_url": f"https://studio.youtube.com/video/{video_id}/edit",
        "visibility": "private",
        "title": job["title"],
        "video_file": job["video_file"],
        "file_size_bytes": size,
        "sd_hd_status": quality.get("sd_hd_status"),
        "hd_detail": quality.get("detail"),
        "max_height": quality.get("max_height"),
        "playlist": job.get("playlist"),
        "tags_count": len(job["tags"]),
        "uploaded_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "duration_seconds": duration,
        "error": None,
        "warnings": warnings,
        "screenshot": str(shot) if shot else None,
        "uploader_version": VERSION,
    }
    return result


def write_result(results_dir: Path, job_id: str, payload: dict[str, Any], log: Logger) -> Path:
    path = results_dir / f"{job_id}.json"
    write_json_atomic(path, payload)
    log(f"결과 기록: results/{path.name} (status={payload.get('status')})")
    return path


def failure_result(job: Optional[dict[str, Any]], job_id: str, error: str,
                   warnings: Sequence[str] = ()) -> dict[str, Any]:
    return {
        "job_id": job_id,
        "status": "error",
        "video_id": None,
        "youtube_url": None,
        "studio_url": None,
        "sd_hd_status": None,
        "visibility": "private",
        "title": (job or {}).get("title"),
        "video_file": (job or {}).get("video_file"),
        "uploaded_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "error": error,
        "warnings": list(warnings),
        "uploader_version": VERSION,
    }


# ---------------------------------------------------------------------------
# 모드별 실행
# ---------------------------------------------------------------------------

def run_login(cfg: dict[str, Any], log: Logger) -> int:
    sync_playwright = import_playwright()
    log("로그인 모드: 브라우저가 열리면 YouTube(Google) 계정으로 직접 로그인해 주세요.")
    with sync_playwright() as pw:
        context = launch_context(pw, cfg, headless=False)
        harden_context(context)
        page = attach_page(context)
        try:
            page.goto(STUDIO_URL, wait_until="domcontentloaded")
        except Exception as exc:
            log(f"Studio 접속 중 오류: {exc}", "WARN")
        print("\n" + "=" * 70)
        print("브라우저 창에서 Google 계정으로 로그인하고, 업로드할 YouTube 채널이 보이는지 확인하세요.")
        print("로그인이 끝나면 이 창에서 Enter 키를 누르면 세션이 profile 폴더에 저장됩니다.")
        print("=" * 70 + "\n")
        deadline = time.time() + 20 * 60
        signed_in = False
        while time.time() < deadline:
            try:
                if wait_visible(page, css=CREATE_BUTTON_CSS,
                                roles=[("button", r"^(만들기|Create)$")],
                                timeout=2_000, required=False) is not None:
                    signed_in = True
                    break
            except Exception:
                pass
            if not page.is_closed():
                page.wait_for_timeout(1_000)
            else:
                break
        if signed_in:
            log(f"로그인 확인됨: {page.url}")
        else:
            log("로그인 상태를 자동으로 확인하지 못했습니다. 브라우저에서 직접 확인해 주세요.", "WARN")
        try:
            input("준비되면 Enter 키를 누르세요 (세션 저장 후 브라우저가 닫힙니다): ")
        except (EOFError, KeyboardInterrupt):
            pass
        try:
            context.storage_state(path=str(profile_dir(cfg) / "storage_state.json"))
        except Exception:
            pass
        try:
            context.close()
        except Exception:
            pass
    log(f"세션 저장 위치: {profile_dir(cfg)}")
    return 0


def run_check(cfg: dict[str, Any], root: Path, layout: dict[str, Path], log: Logger) -> int:
    ok = True
    print(f"YouTube 로컬 업로더 v{VERSION} 환경 점검")
    print("-" * 60)
    print(f"Python           : {platform.python_version()} ({platform.system()})")
    if sys.version_info < (3, 9):
        print("  ! Python 3.9 이상이 필요합니다.")
        ok = False
    try:
        import playwright  # noqa: F401
        from playwright.sync_api import sync_playwright  # noqa: F401
        print("Playwright       : 설치됨")
    except Exception:
        print("Playwright       : 없음 → python -m pip install -r requirements.txt")
        ok = False
    print(f"Drive 큐 폴더    : {root}")
    for name in SUBDIR_NAMES:
        folder = layout.get(name, root / name)
        print(f"  - {name:<8}: {'있음' if folder.is_dir() else '없음'}  {folder}")
        if not folder.is_dir():
            ok = False
    prof = profile_dir(cfg)
    has_profile = prof.exists() and any(prof.iterdir())
    print(f"로그인 프로필    : {prof} ({'있음' if has_profile else '없음 → --login 필요'})")
    if not has_profile:
        ok = False
    print(f"브라우저 채널    : {cfg.get('browser_channel') or '번들 Chromium'}")
    print(f"감시 간격        : {cfg.get('poll_seconds')}초 / 안정 확인 {cfg.get('stable_checks')}회")
    print("-" * 60)
    print("결과:", "준비 완료" if ok else "확인 필요")
    return 0 if ok else 1


def process_queue(
    args, cfg: dict[str, Any], layout: dict[str, Path], log: Logger
) -> int:
    jobs_dir: Path = layout["jobs"]
    results_dir: Path = layout["results"]
    archive_dir: Path = layout["archive"]

    seen_bad: set[str] = set()
    context = None
    page = None
    pw = None
    pw_manager = None
    processed = 0

    sync_playwright = None
    if not args.dry_run:
        sync_playwright = import_playwright()

    def ensure_page():
        nonlocal context, page, pw, pw_manager
        if page is not None and not page.is_closed():
            return page
        if pw_manager is None:
            pw_manager = sync_playwright()
            pw = pw_manager.__enter__()
        context = launch_context(pw, cfg, headless=False)
        harden_context(context)
        page = attach_page(context)
        return page

    try:
        while True:
            try:
                job_files = sorted(
                    p for p in jobs_dir.glob("*.json")
                    if not p.name.startswith(".") and not p.name.startswith("~$")
                    and not p.name.endswith(".tmp")
                )
            except OSError as exc:
                log(f"jobs 폴더를 읽지 못했습니다: {exc}", "WARN")
                job_files = []

            if args.job:
                job_files = [Path(args.job)]

            for job_path in job_files:
                try:
                    raw = read_json(job_path)
                except Exception as exc:
                    if job_path.stem in seen_bad:
                        continue
                    seen_bad.add(job_path.stem)
                    log(f"JSON 을 읽지 못했습니다(동기화 중일 수 있음): {job_path.name} / {exc}", "WARN")
                    continue

                job_id_guess = safe_id(raw.get("job_id") or job_path.stem)
                previous = existing_result(results_dir, job_id_guess)
                if previous and not args.retry:
                    status = previous.get("status")
                    log(f"이미 결과가 있는 작업이라 건너뜁니다: {job_id_guess} (status={status})")
                    if not args.keep_jobs and not args.dry_run:
                        archive_job(job_path, archive_dir, suffix="_skipped", log=log)
                    continue

                try:
                    job = normalize_job(raw, job_path, cfg)
                except JobError as exc:
                    log(f"job 형식 오류: {exc}", "ERROR")
                    result = failure_result(raw if isinstance(raw, dict) else None,
                                            job_id_guess, str(exc))
                    result["title"] = raw.get("title") if isinstance(raw, dict) else None
                    result["video_file"] = raw.get("video_file") if isinstance(raw, dict) else None
                    if not args.dry_run:
                        write_result(results_dir, job_id_guess, result, log)
                        if not args.keep_jobs:
                            archive_job(job_path, archive_dir, suffix="_invalid", log=log)
                    continue

                job_id = job["job_id"]
                try:
                    result = process_job(
                        ensure_page() if not args.dry_run else None,
                        job, layout, cfg, log, dry_run=args.dry_run,
                    )
                except LoginRequired as exc:
                    log(str(exc), "ERROR")
                    if not args.dry_run:
                        # 로그인이 필요한 경우 job 은 그대로 두고 대기한다 (세션 복구 후 재시도).
                        log("로그인 후 자동으로 다시 시도합니다. (jobs 폴더에 그대로 유지)", "WARN")
                        return 2
                    raise
                except JobError as exc:
                    log(f"작업 실패: {job_id} / {exc}", "ERROR")
                    if not args.dry_run:
                        shot = None
                        try:
                            if page is not None and not page.is_closed():
                                shot_path = results_dir / f"{job_id}_{datetime.now():%Y%m%d-%H%M%S}_error.png"
                                page.screenshot(path=str(shot_path), full_page=True)
                                shot = str(shot_path)
                        except Exception:
                            pass
                        result = failure_result(job, job_id, str(exc), job.get("_warnings") or [])
                        if shot:
                            result["screenshot"] = shot
                        write_result(results_dir, job_id, result, log)
                        if cfg.get("archive_failed_jobs", True) and not args.keep_jobs:
                            archive_job(job_path, archive_dir, suffix="_failed", log=log)
                    continue
                except Exception as exc:  # 예상치 못한 오류
                    log(f"예상치 못한 오류: {job_id} / {exc}", "ERROR")
                    log(traceback.format_exc(), "DEBUG")
                    if not args.dry_run:
                        shot = None
                        try:
                            if page is not None and not page.is_closed():
                                shot_path = results_dir / f"{job_id}_{datetime.now():%Y%m%d-%H%M%S}_error.png"
                                page.screenshot(path=str(shot_path), full_page=True)
                                shot = str(shot_path)
                        except Exception:
                            pass
                        result = failure_result(job, job_id, f"{type(exc).__name__}: {exc}",
                                                job.get("_warnings") or [])
                        if shot:
                            result["screenshot"] = shot
                        write_result(results_dir, job_id, result, log)
                        if cfg.get("archive_failed_jobs", True) and not args.keep_jobs:
                            archive_job(job_path, archive_dir, suffix="_failed", log=log)
                    continue

                if args.dry_run:
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                else:
                    write_result(results_dir, job_id, result, log)
                    if not args.keep_jobs:
                        archive_job(job_path, archive_dir, log=log)
                    log(f"작업 완료: {job_id} → {result.get('youtube_url')} "
                        f"({result.get('sd_hd_status')})")
                processed += 1

            if args.once or args.job:
                break
            time.sleep(int(cfg["poll_seconds"]))
    finally:
        try:
            if context is not None:
                context.close()
        except Exception:
            pass
        try:
            if pw_manager is not None:
                pw_manager.__exit__(None, None, None)
        except Exception:
            pass

    if args.once or args.job:
        log(f"처리한 작업 수: {processed}")
    return 0


# ---------------------------------------------------------------------------
# self test
# ---------------------------------------------------------------------------

def run_self_test() -> int:
    import tempfile
    import threading

    failures = 0

    def check(name: str, condition: bool, detail: str = "") -> None:
        nonlocal failures
        if condition:
            print(f"  PASS  {name}")
        else:
            failures += 1
            print(f"  FAIL  {name} {detail}")

    print(f"uploader.py v{VERSION} self-test")
    print("-" * 60)

    check("as_bool(true)", as_bool(True, False) is True)
    check("as_bool('아니요')", as_bool("아니요", True) is False)
    check("as_bool(None, True)", as_bool(None, True) is True)
    check("safe_id", safe_id("2026-12-11 쇼츠 #8") == "2026-12-11-쇼츠-8")

    cfg = dict(DEFAULT_CONFIG)
    job = normalize_job({
        "job_id": "t-1",
        "video_file": "a.mp4",
        "title": "제목",
        "tags": "a, b ,c",
        "visibility": "public",
    }, Path("t-1.json"), cfg)
    check("기본값 made_for_kids=False", job["made_for_kids"] is False)
    check("기본값 synthetic_media=True", job["synthetic_media"] is True)
    check("태그 분리", job["tags"] == ["a", "b", "c"])
    check("공개 강제", job["visibility"] == "private")
    check("경고 기록", any("비공개" in w for w in job["_warnings"]))

    for bad, label in (
        ({"video_file": "../x.mp4", "title": "t"}, "경로 이탈 차단"),
        ({"video_file": "a.mp4", "title": ""}, "빈 제목 차단"),
        ({"video_file": "a.mp4", "title": "x" * 101}, "제목 길이 차단"),
    ):
        try:
            normalize_job(bad, Path("bad.json"), cfg)
            check(label, False)
        except JobError:
            check(label, True)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        layout = ensure_layout(tmp_path / "queue")
        check("폴더 4종 생성", all(layout[n].is_dir() for n in SUBDIR_NAMES))

        target = layout["videos"] / "grow.mp4"
        target.write_bytes(b"x" * 10)

        def grow() -> None:
            for i in range(4):
                time.sleep(0.4)
                with target.open("ab") as fh:
                    fh.write(b"y" * 10)

        thread = threading.Thread(target=grow)
        thread.start()
        size = wait_for_stable_file(target, interval=0.3, required_checks=3, timeout=10,
                                    log=Logger(None), hydrate=False)
        thread.join()
        check("크기 안정 대기", size >= 40, f"size={size}")

        result_path = layout["results"] / "t-1.json"
        write_json_atomic(result_path, {"job_id": "t-1", "status": "success"})
        check("결과 JSON 기록", read_json(result_path)["status"] == "success")
        check("중복 결과 감지", (existing_result(layout["results"], "t-1") or {}).get("status") == "success")

        job_file = layout["jobs"] / "t-1.json"
        job_file.write_text("{}", encoding="utf-8")
        dest = archive_job(job_file, layout["archive"])
        check("job archive 이동", dest.exists() and not job_file.exists())

    print("-" * 60)
    print("결과:", "모두 통과" if failures == 0 else f"{failures}건 실패")
    return 0 if failures == 0 else 1


# ---------------------------------------------------------------------------
# 엔트리포인트
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Google Drive youtube-upload-queue 감시 → YouTube Studio 비공개 업로더",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="config.json 경로")
    parser.add_argument("--drive-root", help="예: \"G:\\내 드라이브\\youtube-upload-queue\"")
    parser.add_argument("--profile", help="Playwright 프로필 폴더(기본: ./profile)")
    parser.add_argument("--login", action="store_true", help="최초 1회 로그인 모드")
    parser.add_argument("--check", action="store_true", help="환경 점검")
    parser.add_argument("--self-test", action="store_true", help="브라우저 없이 로직 점검")
    parser.add_argument("--once", action="store_true", help="지금 큐만 처리하고 종료")
    parser.add_argument("--job", help="특정 job JSON 파일만 처리")
    parser.add_argument("--dry-run", action="store_true", help="업로드 없이 검증만")
    parser.add_argument("--retry", action="store_true", help="이미 결과가 있어도 다시 업로드")
    parser.add_argument("--keep-jobs", action="store_true", help="처리 후 job JSON 을 archive 로 옮기지 않음")
    parser.add_argument("--poll", type=int, help="감시 간격(초)")
    parser.add_argument("--headless", action="store_true", help="헤드리스(권장하지 않음)")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--version", action="version", version=f"uploader.py {VERSION}")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    setup_console()
    args = build_parser().parse_args(argv)

    if args.self_test:
        return run_self_test()

    cfg = load_config(Path(args.config) if args.config else None)
    if args.profile:
        cfg["profile_dir"] = args.profile
    if args.poll:
        cfg["poll_seconds"] = int(args.poll)
    if args.headless:
        cfg["headless"] = True

    log_path = SCRIPT_DIR / str(cfg.get("log_file") or "uploader.log")
    log = Logger(log_path)

    if args.login:
        return run_login(cfg, log)

    root = resolve_drive_root(cfg, args.drive_root)
    layout = ensure_layout(root)

    if args.check:
        return run_check(cfg, root, layout, log)

    log(f"youtube-local-uploader v{VERSION} 시작")
    log(f"Drive 큐: {root}")
    log(f"프로필  : {profile_dir(cfg)}")
    log(f"모드    : {'dry-run' if args.dry_run else ('1회 처리' if args.once else f"감시({cfg['poll_seconds']}초)")}")

    if not args.dry_run:
        if not profile_dir(cfg).exists():
            log("로그인 프로필이 없습니다. 먼저 `python uploader.py --login` 을 실행하세요.", "WARN")

    try:
        return process_queue(args, cfg, layout, log)
    except KeyboardInterrupt:
        log("사용자 중단(Ctrl+C)")
        return 130


if __name__ == "__main__":
    sys.exit(main())
