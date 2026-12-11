# YouTube 로컬 업로더

> **내 PC가 Google Drive의 큐 폴더를 지켜보다가, 영상이 들어오면 YouTube Studio를 직접 열어
> 원본 화질 그대로(재압축 없음), 항상 "비공개"로 업로드하고 결과를 다시 Drive에 남겨 주는
> Windows용 프로그램입니다.**

`v1.0.0` · Windows 10 / 11 · Python 3.9 이상 · MIT License

YouTube Data API를 쓰지 않습니다. 사람이 브라우저에서 하는 것과 **같은 방식**으로 화면을 조작하므로
API 일일 업로드 쿼터에 걸리지 않고, 영상을 다시 인코딩하지도 않습니다.

---

## 목차

1. [30초 요약](#1-30초-요약)
2. [왜 이 도구가 필요한가요?](#2-왜-이-도구가-필요한가요)
3. [전체 동작 흐름 한눈에 보기](#3-전체-동작-흐름-한눈에-보기)
4. [준비물 3가지](#4-준비물-3가지)
5. [Google Drive 폴더 만들기](#5-google-drive-폴더-만들기)
6. [설치하기 (최초 1회)](#6-설치하기-최초-1회)
7. [최초 로그인 (1회, 세션 저장)](#7-최초-로그인-1회-세션-저장)
8. [실행하기](#8-실행하기)
9. [사용법 — job JSON 한 장이면 끝](#9-사용법--job-json-한-장이면-끝)
10. [AI 어시스턴트(피클 등)에게 작업 맡기기](#10-ai-어시스턴트피클-등에게-작업-맡기기)
11. [결과 읽기 & 공개 전환](#11-결과-읽기--공개-전환)
12. [안전장치](#12-안전장치)
13. [자주 겪는 문제 해결 (FAQ)](#13-자주-겪는-문제-해결-faq)
14. [파일 구성 · 명령 요약 · 고급 설정](#14-파일-구성--명령-요약--고급-설정)
15. [English Summary & Quick Start](#15-english-summary--quick-start)
16. [License](#16-license)

---

## 1. 30초 요약

```
① 준비(1회)   Release zip 내려받아 압축 해제 → setup_windows.bat → login_once.bat
② 사용(매번)  Google Drive의 youtube-upload-queue/videos/ 에 영상,
              jobs/ 에 job JSON 파일을 넣는다 → 끝
③ 확인        results/{job_id}.json 에 video_id·화질 상태가 남는다
              → 마음에 들면 YouTube Studio에서 직접 "공개"로 바꾼다
```

| 무엇이 | 누가 하나요 |
| --- | --- |
| 큐 폴더 감시(10초마다), 영상 다운로드 대기, 업로드, 제목·설명·태그·재생목록 입력, 비공개 저장, 결과 JSON | **프로그램(자동)** |
| 어떤 영상을 올릴지, 제목·설명·태그 정하기 | 사용자(또는 AI 어시스턴트) |
| 공개 전환 | **사용자 직접** (Studio에서 승인 후) |

> 업로드는 **항상 비공개**로만 저장됩니다. 이 프로그램이 영상을 공개하는 일은 없습니다.

---

## 2. 왜 이 도구가 필요한가요?

### 2-1. 흔한 방법들과 한계

| 방법 | 좋은 점 | 걸리는 점 |
| --- | --- | --- |
| **YouTube Data API**로 업로드 | 공식·안정적 | 기본 쿼터가 하루 10,000 units이고 `videos.insert` 1회가 1,600 units → **하루 6편 남짓**밖에 올릴 수 없음. 쿼터 증액 심사 필요 |
| **클라우드 서버 + 원격 브라우저** | 서버에서 자동화 | 수백 MB~GB 원본을 올리기 어려움, 데이터센터 IP 차단·캡차, Google 로그인/2단계 인증을 매번 처리해야 함 |
| **사람이 직접 Studio에 업로드** | 가장 확실 | 매번 브라우저를 열어 제목·설명·태그를 손으로 입력해야 함 |

### 2-2. 이 도구의 방식

**내 PC에서, 내 Chrome으로, 내가 로그인한 그 세션 그대로** 업로드합니다.

* 영상 파일은 Google Drive에서 PC로 내려온 **원본 그대로** Studio 업로드 창에 들어갑니다.
  → 재압축·화질 저하·1080p→540p 같은 자동 변환이 없습니다.
* API 쿼터가 아니라 실제 브라우저 업로드이므로, 하루 편수 제한이 사실상 없습니다(계정·회선 상태에 따름).
* 로그인은 최초 1회만 하면 되고, 세션은 **내 PC 안의 `profile\` 폴더**에만 남습니다.
* 업로드 명령은 JSON 파일 한 장. 그래서 **AI 어시스턴트(피클 등)에게 "jobs 폴더에 이 JSON 넣어 줘"**
  라고 맡기기만 하면, 사람이 PC 앞에 앉아 있지 않아도 업로드가 진행됩니다.

### 2-3. 특히 이런 경우에 맞습니다

* 원본 화질(1080p 이상)을 유지한 채 쇼츠·영상을 꾸준히 올리고 싶다.
* 예약이 아니라 "지금 이 파일을, 이 메타데이터로" 올리는 일이 자주 있다.
* AI 어시스턴트가 파일을 Drive에 올려 두고, PC가 알아서 업로드해 주길 바란다.
* 서버·유료 인프라 없이, 내 컴퓨터만으로 해결하고 싶다.

---

## 3. 전체 동작 흐름 한눈에 보기

```
[사용자 / AI 어시스턴트]                              [사용자의 Windows PC]
        │                                                       │
        │ ① videos/ 에 원본 mp4 올리기                            │
        │ ② jobs/ 에 작업 JSON 올리기                             │
        ▼                                                       │
   Google Drive  ── Drive for Desktop 동기화 ──▶  G:\내 드라이브\youtube-upload-queue
        ▲                                                       │
        │                            ③ uploader.py 가 10초마다 jobs/ 확인
        │                            ④ 파일이 PC로 다 내려올 때까지 대기
        │                            ⑤ Chrome 열고 studio.youtube.com 접속
        │                            ⑥ 업로드 → 제목·설명·태그·재생목록 입력
        │                            ⑦ 공개 상태 = "비공개" 선택 후 저장
        │                                                       │
        │ ⑧ results/{job_id}.json 기록                            │
        └──── jobs/ 의 JSON 은 archive/ 로 이동 ◀────────────────┘
                                      │
                    ⑨ 결과 확인 (video_id, sd_hd_status)
                                      │
                    ⑩ 사용자가 승인 → Studio에서 직접 "공개" 전환
```

* ⑧⑨ 덕분에 **무엇이 올라갔는지 Drive 안에서** 바로 확인할 수 있습니다. (PC 화면을 볼 필요 없음)
* 실패해도 `results/` 에 `status: "error"` 와 스크린샷이 남습니다.

---

## 4. 준비물 3가지

| # | 준비물 | 확인 방법 / 주의 |
| --- | --- | --- |
| 1 | **Windows 10 또는 11 PC** (64비트) | 업로드하는 동안 PC가 켜져 있어야 합니다(절전 해제 권장). 서버는 필요 없습니다 |
| 2 | **Python 3.9 이상** (3.11 이상 권장) | <https://www.python.org/downloads/windows/> 에서 설치. **설치 첫 화면의 `Add python.exe to PATH` 체크박스를 반드시 체크**하세요. 이걸 놓치면 배치 파일이 Python을 찾지 못합니다 |
| 3 | **Google Drive for Desktop** | <https://www.google.com/drive/download/> 에서 설치하고, **업로드에 쓸 Google 계정**으로 로그인 |

### 선택 사항

| 항목 | 설명 |
| --- | --- |
| Google Chrome | 있으면 그 Chrome을 사용합니다. 없으면 Playwright가 설치한 Chromium을 씁니다 |
| 디스크 여유 공간 | 영상 원본이 PC로 내려오므로 **가장 큰 영상 크기 이상** 필요합니다 |
| Windows 로그인 암호 | PC를 켤 때 자동 로그인을 쓰면 감시도 자동으로 시작됩니다 |

### 설치 확인

명령 프롬프트(`Win + R` → `cmd`)에서:

```
python --version
```

`Python 3.11.x` 처럼 나오면 준비 완료입니다. `'python'은(는) 내부 또는 외부 명령...` 이 나오면
Python을 다시 설치하면서 `Add python.exe to PATH` 를 체크하거나, 설치 파일에서 **Modify** 로 PATH를 켜 주세요.

> `python` 대신 `py -3` 로 실행해도 됩니다. 이 프로그램의 배치 파일은 둘 다 자동으로 찾습니다.

---

## 5. Google Drive 폴더 만들기

### 5-1. 폴더 구조

Google Drive의 **내 드라이브(My Drive)** 루트에 아래 구조를 만듭니다. 폴더 이름은 **정확히** 같아야 합니다
(대소문자·띄어쓰기까지).

```
내 드라이브/
└── youtube-upload-queue/
    ├── videos/     ← 업로드할 원본 영상 (mp4 권장)
    ├── jobs/       ← 업로드 명령 JSON 을 넣는 곳
    ├── results/    ← PC가 남기는 결과 JSON + 오류 스크린샷
    └── archive/    ← 처리가 끝난 job JSON 보관함
```

### 5-2. 직접 만드는 방법

1. <https://drive.google.com> 접속 → **내 드라이브**
2. `새로 만들기` → `새 폴더` → 이름 `youtube-upload-queue`
3. 그 폴더에 들어가 `videos`, `jobs`, `results`, `archive` 4개 폴더를 같은 방법으로 만듭니다.

### 5-3. AI 어시스턴트에게 시키는 방법 (한 줄)

Drive에 접근할 수 있는 AI 어시스턴트(예: 피클)에게 이렇게 말하면 됩니다.

```
내 Google Drive "내 드라이브"에 youtube-upload-queue 폴더를 만들고,
그 안에 videos, jobs, results, archive 폴더 4개를 만들어 줘.
```

> * 폴더가 없어도 `uploader.py` 가 첫 실행 때 자동으로 만들어 주지만, **Drive for Desktop이
>   동기화할 수 있도록 미리 Drive 쪽에 만들어 두는 것을 권장**합니다.
> * Drive 폴더 ID나 공유 링크는 필요 없습니다. **폴더 이름과 위치만** 맞으면 됩니다.
> * `videos` 에 넣는 파일 이름은 job JSON의 `video_file` 값과 **글자 하나까지 같아야** 합니다.

### 5-4. Drive for Desktop 설정

* 탐색기 왼쪽 `내 PC` 에 **`Google Drive (G:)`** 같은 항목이 보이면 정상입니다.
  작업 폴더는 `G:\내 드라이브\youtube-upload-queue` 입니다. (드라이브 문자는 PC마다 다를 수 있음)
* Drive 설정 → **내 드라이브 → 파일 미러링** 방식을 권장합니다.
  스트리밍 모드여도 프로그램이 파일을 강제로 내려받은 뒤 업로드하지만, 미러링이 가장 확실합니다.

---

## 6. 설치하기 (최초 1회)

### 6-1. 내려받기

1. 이 저장소의 **[Releases](../../releases/latest)** 페이지에서 `youtube-local-uploader-public.zip` 을 내려받습니다.
   (`Code` → `Download ZIP` 으로 받아도 내용은 같습니다.)
2. 압축을 풉니다 → `youtube-local-uploader` 폴더가 생깁니다.
3. 그 폴더를 **`C:\youtube-local-uploader`** 처럼 단순한 경로로 옮겨 두는 것을 권장합니다.
   (한글·공백이 섞인 경로도 동작하지만, 권한·경로 문제를 줄이려면 단순한 경로가 좋습니다.)

### 6-2. `setup_windows.bat` 더블클릭

검은 창이 열리고 다음 순서로 진행됩니다.

```
============================================
 YouTube Local Uploader - Setup
============================================
[1/3] Creating virtual environment (.venv)...
[2/3] Installing required packages...
[3/3] Installing Playwright Chromium...

============================================
 Setup complete! Next, run login_once.bat
============================================
계속하려면 아무 키나 누르십시오 . . .
```

* `[X] Python 3.11+ was not found in PATH.` 가 나오면 → **4장**의 Python PATH 설정을 먼저 하세요.
* `[X] Setup failed` 가 나오면 → 인터넷/프록시·사내망 문제일 수 있습니다.
  창을 닫지 말고 오류 문장을 확인한 뒤 `setup_windows.bat` 를 다시 실행해 보세요.

### 6-3. (선택) `config.json` 만들기

대부분은 그냥 넘어가도 됩니다. 프로그램이 `D:`~`Z:` 드라이브와 사용자 폴더를 훑어
`내 드라이브\youtube-upload-queue` 를 자동으로 찾습니다.

드라이브 경로가 특이하거나 감시 간격을 바꾸고 싶다면:

1. `config.example.json` 을 복사해 이름을 **`config.json`** 으로 바꿉니다.
2. `drive_root` 만 실제 경로로 고칩니다. 예: `"G:\\\\내 드라이브\\\\youtube-upload-queue"`
   (JSON 안에서는 역슬래시를 두 번 씁니다.)
3. `config.json` 에는 개인 설정이 들어가므로 **Git에 커밋하지 마세요** (`.gitignore` 에 포함되어 있습니다).

### 6-4. 환경 점검

```
.venv\Scripts\python.exe uploader.py --check
```

```
YouTube 로컬 업로더 v1.0.0 환경 점검
------------------------------------------------------------
Python           : 3.11.9 (Windows)
Playwright       : 설치됨
Drive 큐 폴더    : G:\내 드라이브\youtube-upload-queue
  - videos  : 있음  G:\내 드라이브\youtube-upload-queue\videos
  - jobs    : 있음  G:\내 드라이브\youtube-upload-queue\jobs
  - results : 있음  G:\내 드라이브\youtube-upload-queue\results
  - archive : 있음  G:\내 드라이브\youtube-upload-queue\archive
로그인 프로필    : C:\youtube-local-uploader\profile (없음 → --login 필요)
브라우저 채널    : chrome
감시 간격        : 10초 / 안정 확인 3회
------------------------------------------------------------
결과: 확인 필요
```

`로그인 프로필 ... 없음` 은 다음 단계 전까지 **정상**입니다. 폴더 4개와 Playwright가 모두
`있음/설치됨` 이면 준비 완료입니다.

---

## 7. 최초 로그인 (1회, 세션 저장)

`login_once.bat` 더블클릭 (= `python uploader.py --login`)

1. **Chrome 창이 열리고** `studio.youtube.com` 이 뜹니다.
2. **본인 Google 계정**으로 로그인합니다.
   * 2단계 인증은 휴대폰으로 오는 승인/숫자로 처리합니다.
   * `이 브라우저를 신뢰` 가 나오면 체크해 두면 다음부터 승인 요청이 줄어듭니다.
3. **업로드할 YouTube 채널**의 Studio 화면(오른쪽 위에 `만들기` 버튼)이 보이는지 확인합니다.
   * 계정에 채널이 여러 개라면 **먼저 업로드할 채널을 선택**하세요.
     (오른쪽 위 프로필 아이콘 → 채널 전환)
4. 콘솔 창으로 돌아가 **Enter** 를 누릅니다.

```
로그인 모드: 브라우저가 열리면 YouTube(Google) 계정으로 직접 로그인해 주세요.
로그인 확인됨: https://studio.youtube.com/channel/.../videos
준비되면 Enter 키를 누르세요 (세션 저장 후 브라우저가 닫힙니다):
세션 저장 위치: C:\youtube-local-uploader\profile
```

> **`profile\` 폴더에는 Google 로그인 세션이 들어 있습니다.**
> 다른 사람에게 복사·전송하지 말고, Git에도 절대 올리지 마세요.
> (`.gitignore` 에 `profile/` 이 포함되어 있지만, 커밋 전에 `git status` 로 한 번 더 확인하세요.)
> 이 프로필은 평소 쓰는 Chrome과 **분리된 전용 프로필**이라 기존 브라우저 기록·로그인은 건드리지 않습니다.
> 로그인이 만료되면(수 주~수개월) 같은 방법으로 한 번 더 실행하면 됩니다.

---

## 8. 실행하기

`start_uploader.bat` 더블클릭 (= `python uploader.py`)

```
[2026-12-11 11:00:00] INFO  youtube-local-uploader v1.0.0 시작
[2026-12-11 11:00:00] INFO  Drive 큐: G:\내 드라이브\youtube-upload-queue
[2026-12-11 11:00:10] INFO  작업 시작: 20261211-sample-01-1080p / sample_video_1080p.mp4 / '눈 내리는 밤…'
[2026-12-11 11:00:12] INFO  파일 크기 안정 확인: sample_video_1080p.mp4 (18,204,331 bytes)
[2026-12-11 11:00:30] INFO  업로드 대화상자 열림
[2026-12-11 11:00:41] INFO  제목/설명 입력 완료
[2026-12-11 11:01:38] INFO  업로드 완료: video_id=xxxxxxxxxxx
[2026-12-11 11:02:03] INFO  화질 확인: hd_ready (max_height=1080)
[2026-12-11 11:02:05] INFO  작업 완료: 20261211-sample-01-1080p → https://youtu.be/xxxxxxxxxxx (hd_ready)
[2026-12-11 11:02:05] INFO  job 이동 → archive/20261211-110205_20261211-sample-01-1080p.json
```

* **창을 닫으면 감시가 멈춥니다.** 업로드 중에는 Chrome 창과 이 콘솔 창을 닫지 마세요.
* 한 번만 처리하고 끝내려면 `python uploader.py --once`
* 특정 job 만 처리하려면 `python uploader.py --job "...\jobs\xxx.json"`

### PC를 켜 둔 채 자동 시작하기 (선택)

Windows **작업 스케줄러**에 등록하면 로그인할 때 자동으로 감시가 시작됩니다.

1. `Win + R` → `taskschd.msc`
2. `기본 작업 만들기`
   * 이름: `YouTube 로컬 업로더`
   * 트리거: `로그온할 때`
   * 동작: `프로그램 시작` → `C:\youtube-local-uploader\start_uploader.bat`
     (시작 위치: `C:\youtube-local-uploader`)
3. 속성 → **조건** 탭 → `컴퓨터가 AC 전원일 때만 시작` **체크 해제**
4. 전원 설정에서 **절전 모드 해제**를 권장합니다. (업로드 중 절전에 들어가면 끊깁니다)

### 큐에 넣는 순서

영상 파일을 먼저 올리고, **그다음** job JSON을 올리는 것을 권장합니다.
반대로 해도 프로그램이 파일이 안정될 때까지(기본 2초 × 3회 = 약 6초) 기다렸다가 시작하므로
대개 문제없지만, 큰 파일은 다 내려오기 전에 시작하면 대기 시간이 길어집니다
(최대 `file_wait_timeout_seconds` = 30분까지 대기).

---

## 9. 사용법 — job JSON 한 장이면 끝

`jobs` 폴더에 아래 형식의 `.json` 파일을 넣으면 됩니다. 파일 이름은 자유롭게
(`20261211-sample-01.json`). 파일 이름을 `job_id` 로 쓰기 때문에, 같은 `job_id` 로 이미 성공한
결과가 있으면 **다시 올리지 않습니다.**

### 9-1. 최소 예시

```json
{
  "video_file": "sample_video_1080p.mp4",
  "title": "눈 내리는 밤, 고즈넉한 노천 온천 물소리 20초 #shorts"
}
```

이것만으로도 업로드됩니다. (설명·태그 없음, 아동용 아님, AI 생성 콘텐츠 예, 비공개)

### 9-2. 전체 예시

```json
{
  "job_id": "20261211-sample-01-1080p",
  "video_file": "sample_video_1080p.mp4",

  "title": "눈 내리는 밤, 고즈넉한 노천 온천 물소리 20초 ♨️ #shorts #물소리 #ASMR #힐링",
  "description": "말 없이 듣기 좋은 20초, 눈 내리는 밤의 노천 온천.\n\n#shorts #물소리 #ASMR #힐링",
  "tags": ["힐링", "ASMR", "물소리", "온천", "눈오는밤", "shorts"],

  "playlist": "힐링",
  "made_for_kids": false,
  "synthetic_media": true,
  "paid_promotion": false,

  "thumbnail_file": null,
  "category": null,
  "language": "ko"
}
```

`sample_job.json` 이 실제 예시입니다.
**Drive의 `jobs` 폴더에는 `sample_job.json` 을 넣지 마세요** — 넣는 즉시 업로드를 시도합니다.

### 9-3. 필드 설명

| 필드 | 필수 | 기본값 | 설명 |
| --- | --- | --- | --- |
| `job_id` | 아니오 | 파일 이름 | 결과 파일 이름이 됩니다. 특수문자는 `-` 로 바뀝니다 (예: `쇼츠 #8` → `쇼츠-8`) |
| `video_file` | **예** | — | `videos` 폴더 안의 **파일 이름만**. `..\` 같은 경로는 거부됩니다 |
| `title` | **예** | — | 100자 이내. `<`, `>` 가 있으면 경고가 기록됩니다 |
| `description` | 아니오 | `""` | 5000자 이내, 해시태그 포함 가능, 줄바꿈은 `\n` |
| `tags` | 아니오 | `[]` | 배열 또는 `"a, b, c"` 문자열. 전체 500자 권장 |
| `playlist` | 아니오 | 없음 | **이미 Studio에 있는 재생목록 이름**. 없으면 경고만 남기고 넘어갑니다 |
| `made_for_kids` | 아니오 | `false` | "아동용인가요?" 응답 (필수 항목) |
| `synthetic_media` | 아니오 | `true` | "변경된 콘텐츠 / AI 생성" 여부. AI로 만든 영상이면 `true` |
| `paid_promotion` | 아니오 | `false` | 유료 프로모션(광고·제휴) 포함 여부 |
| `thumbnail_file` | 아니오 | 없음 | `videos` 폴더 안의 이미지 파일 이름 (jpg/png) |
| `category` | 아니오 | 없음 | 카테고리 이름. 못 찾으면 경고만 남기고 넘어갑니다 |
| `language` | 아니오 | `ko` | 기록용 참고 값 |
| `visibility` | — | — | **넣어도 무시됩니다. 항상 "비공개"로 저장**되고 경고가 남습니다 |
| `note` | 아니오 | 없음 | 사람이 보기 위한 메모. 결과에 그대로 복사되지 않습니다 |

> `true/false` 대신 `"예"`, `"아니요"`, `"1"`, `"0"`, `"on"`, `"off"` 도 알아듣습니다.

---

## 10. AI 어시스턴트(피클 등)에게 작업 맡기기

이 프로그램의 목적 중 하나가 이것입니다. **사람이 PC 앞에 없어도**, Drive에 접근할 수 있는
AI 어시스턴트가 영상과 JSON만 올려 두면 PC가 알아서 업로드합니다.

### 10-1. 준비

* 어시스턴트가 **같은 Google Drive 계정**에 접근할 수 있어야 합니다(연동 또는 Drive 업로드 권한).
* PC에서 `start_uploader.bat` 이 켜져 있어야 합니다(8장의 자동 시작 권장).
* 한 번 로그인해 둔 `profile\` 세션이 유효해야 합니다.

### 10-2. 복붙해서 쓰는 요청 예시

**(1) 영상을 올리고 job 까지 만들어 달라고 할 때**

```
Google Drive의 youtube-upload-queue/videos 폴더에 original_1080p.mp4 를 올렸어.
같은 큐의 jobs 폴더에 아래 내용으로 job JSON 파일을 만들어 줘.

- 파일 이름: 20261211-healing-01.json
- video_file: original_1080p.mp4
- title: 눈 내리는 밤, 고즈넉한 노천 온천 물소리 20초 #shorts #ASMR
- description: 말 없이 듣기 좋은 20초. + 해시태그 4개
- tags: 힐링, ASMR, 물소리, 온천
- playlist: 힐링   (없으면 이 항목은 빼 줘)
- made_for_kids: false
- synthetic_media: true
- paid_promotion: false

JSON 을 저장한 뒤 results/20261211-healing-01.json 이 생기면
video_id 와 sd_hd_status 를 알려 줘.
공개 전환은 내가 확인한 뒤에 할 거니까 절대 건드리지 마.
```

**(2) 결과만 확인해 달라고 할 때**

```
youtube-upload-queue/results 폴더에서 오늘 올라간 job 결과를 읽고,
성공/실패, video_id, 유튜브 링크, sd_hd_status, 경고(warnings)를 표로 정리해 줘.
실패한 건 error 와 스크린샷 파일 이름도 같이 알려 줘.
```

**(3) 설치·설정을 도와 달라고 할 때**

```
youtube-local-uploader 를 내 Windows PC에 설치하려고 해.
release zip 을 받아서 압축을 풀고 setup_windows.bat → login_once.bat → start_uploader.bat
순서로 진행할 건데, 각 단계에서 무엇을 확인해야 하는지와 자주 나는 오류를 알려 줘.
```

### 10-3. 어시스턴트에게 알려 둘 규칙

* 이 프로그램은 **항상 비공개로만** 저장합니다. 공개 전환은 **사용자 승인 후 Studio에서 직접** 합니다.
  어시스턴트가 `visibility` 를 `public` 으로 넣어도 무시되고 경고만 남습니다.
* `jobs` 폴더에 넣은 JSON은 처리 후 `archive/` 로 옮겨집니다. 같은 `job_id` 로 다시 올리려면
  `results` 의 결과를 지우거나 `--retry` 로 실행해야 합니다.
* `video_file` 은 **파일 이름만** 씁니다. Drive 경로나 링크를 넣으면 거부됩니다.

---

## 11. 결과 읽기 & 공개 전환

### 11-1. 결과 파일

`results/{job_id}.json`

```json
{
  "job_id": "20261211-sample-01-1080p",
  "status": "success",
  "video_id": "AbCdEfGhIj1",
  "youtube_url": "https://youtu.be/AbCdEfGhIj1",
  "watch_url": "https://www.youtube.com/watch?v=AbCdEfGhIj1",
  "shorts_url": "https://www.youtube.com/shorts/AbCdEfGhIj1",
  "studio_url": "https://studio.youtube.com/video/AbCdEfGhIj1/edit",
  "visibility": "private",
  "title": "눈 내리는 밤, …",
  "video_file": "sample_video_1080p.mp4",
  "file_size_bytes": 18204331,
  "sd_hd_status": "hd_ready",
  "hd_detail": "available heights: [360, 720, 1080]",
  "max_height": 1080,
  "playlist": "힐링",
  "tags_count": 8,
  "uploaded_at": "2026-12-11T11:02:05+09:00",
  "duration_seconds": 115.4,
  "error": null,
  "warnings": [],
  "screenshot": "...\\results\\20261211-sample-01-1080p_20261211-110205_done.png",
  "uploader_version": "1.0.0"
}
```

| 필드 | 의미 |
| --- | --- |
| `status` | `success` / `error` |
| `video_id`, `youtube_url`, `watch_url`, `shorts_url` | 업로드된 영상 식별자와 링크 |
| `studio_url` | Studio 편집 화면 바로가기 |
| `sd_hd_status` | `hd_ready`(720p 이상) / `sd_only`(480~719p) / `low_resolution`(480p 미만) / `processing_or_unknown`(처리 중 또는 확인 불가) |
| `max_height` | 재생 정보에서 확인된 최대 세로 화질 |
| `warnings` | 자동으로 못 채운 항목(재생목록·태그·아동용 등). Studio에서 직접 확인 필요 |
| `error` | 실패 사유. 같은 이름의 `_error.png` 스크린샷이 함께 저장됩니다 |
| `screenshot` | 완료 화면 캡처 경로 |

> **HD 상태는 업로드 직후 몇 분간 바뀔 수 있습니다.** 바로 `sd_only` 가 나와도 YouTube가 HD를
> 아직 처리 중일 수 있으니 잠시 뒤 다시 확인하세요.
> (Studio → 콘텐츠 → 영상 → `화질` 에서 직접 볼 수도 있습니다.)

### 11-2. 공개 전환 (사용자가 직접)

1. `results` 의 `studio_url` 을 엽니다.
2. 미리보기를 확인합니다.
3. 오른쪽 `공개 상태` 를 **공개** 또는 **예약**으로 바꾸고 저장합니다.

이 프로그램은 이 단계를 대신하지 않습니다. (승인 없는 공개 금지)

---

## 12. 안전장치

* **항상 비공개** — job 에 `public` 이라고 적혀 있어도 무시하고 비공개로 저장, 경고 기록
* **중복 방지** — 같은 `job_id` 결과가 있으면 재업로드하지 않고 `_skipped` 로 archive
* **실패 반복 방지** — 실패한 job 은 `_failed` 로 archive (10초마다 무한 재시도하지 않음)
* **형식 오류 격리** — 제목 누락·경로 이탈 등은 `_invalid` 로 archive + `results` 에 error 기록
* **경로 보호** — `video_file` 에 `..\`, 하위 경로, 절대경로를 넣을 수 없음
* **세션 보관** — `profile\` 폴더는 Google 로그인 세션. 외부 유출·Git 커밋 금지
* **로컬 실행** — 서버로 아무것도 보내지 않습니다. Drive 동기화와 YouTube 업로드 외의 통신은 없습니다

---

## 13. 자주 겪는 문제 해결 (FAQ)

### Q1. 배치 파일을 눌렀는데 창이 깜빡이고 바로 사라져요

Python이 PATH에 없거나, 압축을 푼 폴더를 옮기면서 `.venv` 가 깨진 경우입니다.

1. `Win + R` → `cmd` → 아래처럼 실행하면 오류 문장이 남습니다.

   ```
   cd /d C:\youtube-local-uploader
   setup_windows.bat
   ```

2. `Python 3.11+ was not found in PATH` 가 보이면 Python을 다시 설치하며
   **`Add python.exe to PATH`** 를 체크하세요. (이미 설치했다면 설치 파일 → Modify → PATH 추가)
3. `가상 환경을 만들 수 없습니다` / `pip` 오류가 보이면 `.venv` 폴더를 지우고 `setup_windows.bat` 를 다시 실행하세요.

### Q2. Drive 경로가 `G:` 가 아니에요 / `Drive 큐 폴더를 찾지 못했습니다`

프로그램은 `config.json` → 환경 변수 → `D:`~`Z:` 자동 탐색 순서로 큐 폴더를 찾습니다.
자동 탐색이 실패하면 **경로를 직접 알려 주세요.**

* 방법 1 — `config.json` 만들기 (권장)

  ```json
  {
    "drive_root": "H:\\내 드라이브\\youtube-upload-queue"
  }
  ```

* 방법 2 — 실행할 때 한 번만 지정

  ```
  .venv\Scripts\python.exe uploader.py --drive-root "H:\내 드라이브\youtube-upload-queue"
  ```

* 방법 3 — 환경 변수

  ```
  set YTQ_DRIVE_ROOT=H:\내 드라이브\youtube-upload-queue
  ```

> 탐색기에서 폴더를 열고 주소창을 클릭하면 실제 경로를 복사할 수 있습니다.
> `내 드라이브` 가 영어로 `My Drive` 로 보이는 PC도 프로그램이 함께 찾습니다.

### Q3. 채널이 여러 개인데 엉뚱한 채널에 올라가요

한 번의 로그인 세션에는 **한 채널**이 묶입니다.

1. `login_once.bat` 을 다시 실행합니다.
2. 브라우저 오른쪽 위 **프로필 아이콘 → 채널 전환** 에서 업로드할 채널을 고릅니다.
3. Studio 상단에 그 채널 이름과 `만들기` 버튼이 보이는지 확인하고 콘솔에서 **Enter**.
4. 이미 잘못 올라간 영상은 Studio에서 삭제하거나, 그 채널에서 직접 처리하세요.

> 채널을 자주 바꿔야 한다면 PC를 채널별로 나누거나, `--profile` 옵션으로 프로필 폴더를
> 따로 두고 각각 로그인해 두는 방법이 있습니다.
> 예: `uploader.py --profile profile_channelB --login`

### Q4. `profile\` 폴더가 뭐예요? 공유해도 되나요?

**절대 안 됩니다.** 그 안에는 Google 로그인 쿠키(세션)가 들어 있어, 복사해 가면 그 사람이
내 채널에 접근할 수 있습니다.

* Git 커밋 금지 (`.gitignore` 에 `profile/` 포함, 커밋 전 `git status` 확인)
* 메신저·메일·클라우드로 전송 금지
* 실수로 유출했다면 → Google 계정 보안 → **모든 기기에서 로그아웃** 후 비밀번호 변경
* 초기화하려면 `profile` 폴더를 지우고 `login_once.bat` 을 다시 실행하면 됩니다

### Q5. `YouTube Studio 로그인이 필요합니다` 가 나와요

세션이 만료됐습니다. `login_once.bat` → 로그인 → Enter. 로그인 후 감시를 다시 켜면
`jobs` 에 남아 있던 작업이 자동으로 다시 시도됩니다.

### Q6. `영상 파일이 없습니다` / 업로드가 시작되지 않아요

* `videos` 폴더에 파일이 있는지, 파일 이름이 `video_file` 과 **정확히** 같은지 확인하세요.
* Drive가 아직 동기화 중일 수 있습니다. 큰 파일은 몇 분 걸립니다.
* 스트리밍 모드라면 파일이 PC로 다 내려올 때까지 기다립니다(최대 30분).

### Q7. 업로드가 0%에서 멈춰요

* 네트워크와 절전 설정을 확인하세요. (8장의 절전 해제)
* `results` 의 `*_error.png` 스크린샷으로 어느 화면에서 멈췄는지 확인합니다.
* Chrome 창을 닫으면 업로드가 중단됩니다. 감시 중에는 닫지 마세요.

### Q8. `재생목록 '힐링' 을 찾지 못했습니다` 경고가 남았어요

Studio에 그 이름의 재생목록이 없거나 이름이 다릅니다(오타·공백 포함).
`playlist` 값을 정확히 맞추거나, 영상 업로드 후 Studio에서 직접 추가하세요.

### Q9. `변경된 콘텐츠 항목을 찾지 못했습니다` / `아동용인가요` 경고

YouTube Studio 화면이 개편된 경우입니다. 업로드는 비공개로 완료되므로, Studio에서 해당 항목만
직접 선택하면 됩니다. 자세한 대응은 아래 "Studio 화면이 바뀌었을 때"를 보세요.

### Q10. 결과 파일이 안 생겨요

* 콘솔 창이 닫혔거나 감시가 멈췄는지 확인하세요. (`uploader.log` 마지막 줄)
* `jobs` 폴더에 JSON이 실제로 동기화됐는지 확인하세요. (Drive 웹에서 보이는 것과 PC 폴더는 잠시 차이)
* JSON 문법 오류가 있으면 `results` 에 `_invalid` 오류가 남습니다.

### Q11. 같은 영상을 다시 올리고 싶어요

`results/{job_id}.json` 을 지우고, `archive` 에서 job JSON을 `jobs` 로 복사하거나
`python uploader.py --retry --once` 로 실행하세요.

### Q12. PC 두 대에서 동시에 켜 두면 어떻게 되나요?

같은 큐를 두 PC가 함께 보면 **중복 업로드**가 생길 수 있습니다. `results` 로 중복을 걸러내지만
타이밍이 겹치면 둘 다 올라갑니다. **한 대에서만** 실행하세요.

### Q13. 예약 업로드(특정 시각 공개)도 되나요?

이 프로그램은 하지 않습니다. 업로드는 **비공개**로만 저장되고, 공개·예약은 사용자가
Studio에서 직접 설정합니다. (승인 없는 공개 금지 원칙)

### YouTube Studio 화면이 바뀌었을 때

이 프로그램은 가능한 한 **언어와 무관한 고정 ID** 를 사용합니다.

```
#title-textarea #textbox, #description-textarea #textbox, #next-button, #done-button,
tp-yt-paper-radio-button[name="PRIVATE"],
tp-yt-paper-radio-button[name="VIDEO_MADE_FOR_KIDS_NOT_MFK"]
```

그래도 실패하면 `results/*_error.png` 로 어느 단계에서 멈췄는지 확인하고,
`uploader.py` 의 해당 함수(`fill_title_description`, `choose_private` 등)에 선택자를 추가하면 됩니다.

> 화면 조작은 한국어/영어 Studio UI를 기준으로 작성되었습니다. 브라우저 로캘은 `ko-KR`,
> 시간대는 `Asia/Seoul` 로 열립니다(`uploader.py` 의 `launch_context` 에서 바꿀 수 있습니다).

---

## 14. 파일 구성 · 명령 요약 · 고급 설정

### 14-1. 파일 구성

| 파일 | 역할 |
| --- | --- |
| `uploader.py` | 본체 (감시·업로드·결과 기록) |
| `requirements.txt` | 필요한 패키지 (playwright) |
| `config.example.json` | 설정 예시 (복사해서 `config.json`) |
| `sample_job.json` | job JSON 예시 |
| `setup_windows.bat` | 최초 설치 (가상환경 + 패키지 + 브라우저) |
| `login_once.bat` | 최초 로그인 / 재로그인 |
| `start_uploader.bat` | 감시 시작 |
| `.gitignore` | 세션(`profile/`), 로그, 설정 파일이 커밋되지 않게 함 |
| `LICENSE` | MIT 라이선스 |
| `uploader.log` | 실행 로그 (자동 생성) |
| `profile\` | 로그인 세션 (자동 생성, **유출·커밋 주의**) |

### 14-2. 명령 요약

```
python uploader.py                      # 감시 모드 (10초 간격)
python uploader.py --once               # 지금 큐만 처리하고 종료
python uploader.py --job <json경로>      # 특정 작업만
python uploader.py --dry-run --once     # 업로드 없이 파일·JSON 검증만
python uploader.py --login              # 최초 로그인
python uploader.py --check              # 환경 점검
python uploader.py --self-test          # 로직 자체 점검(브라우저 불필요)
python uploader.py --retry              # 결과가 있어도 다시 업로드
python uploader.py --keep-jobs          # 처리 후 job 을 archive 로 옮기지 않음
python uploader.py --drive-root "H:\내 드라이브\youtube-upload-queue"
python uploader.py --profile profile_b  # 로그인 프로필 폴더 분리(채널별)
python uploader.py --poll 30            # 감시 간격 변경
python uploader.py --version
```

### 14-3. `config.json` 항목

| 키 | 기본값 | 설명 |
| --- | --- | --- |
| `drive_root` | 자동 탐색 | 큐 폴더 경로 |
| `profile_dir` | `profile` | 로그인 세션 폴더 (`uploader.py` 기준 상대/절대 경로) |
| `browser_channel` | `chrome` | `chrome`, `msedge`, 또는 `null`(Playwright 번들 Chromium) |
| `poll_seconds` | `10` | jobs 폴더 확인 간격(초) |
| `stable_interval_seconds` / `stable_checks` | `2.0` / `3` | 파일 크기가 안정됐는지 확인하는 간격·횟수 |
| `file_wait_timeout_seconds` | `1800` | Drive 파일 내려받기 대기 한도 |
| `upload_timeout_seconds` | `3600` | 업로드 진행 대기 한도 |
| `hd_check_timeout_seconds` | `180` | HD 처리 확인 대기 한도 |
| `headless` | `false` | 화면 없이 실행(권장하지 않음. 문제 파악이 어려움) |
| `archive_failed_jobs` | `true` | 실패한 job 도 archive 로 옮길지 |
| `log_file` | `uploader.log` | 로그 파일 |
| `default_language` | `ko` | `language` 를 안 적었을 때 기록값 |

---

## 15. English Summary & Quick Start

**What it is.** A small Windows utility that watches a Google Drive folder and uploads videos to
YouTube Studio through a real browser (Playwright). No YouTube Data API, no server, no re-encoding:
the original file goes to Studio as-is, so full resolution (1080p and up) is preserved.

**Why.** The Data API's default quota (10,000 units/day, with `videos.insert` costing 1,600 units)
allows only about six uploads a day, and cloud/remote browsers struggle with large files, sign-in
and 2FA. This tool runs on your own PC with your own signed-in Chrome session instead.

**Safety.** Every upload is saved as **Private**, always — a `visibility` value in the job file is
ignored with a warning. Publishing is a separate, manual step in YouTube Studio.

**How it works.**

```
Google Drive/youtube-upload-queue/videos/  ← put video.mp4 here
Google Drive/youtube-upload-queue/jobs/    ← put job.json here
      ↓ Drive for Desktop sync
PC: uploader.py (polls every 10s) → studio.youtube.com → upload → private
      ↓
Google Drive/youtube-upload-queue/results/<job_id>.json  ← video_id, status, HD check
```

**Quick Start**

1. **Prerequisites** — Windows 10/11, Python 3.9+ (tick *Add python.exe to PATH* while installing),
   Google Drive for Desktop signed in to the channel's Google account.
2. **Drive folders** — create `youtube-upload-queue` in *My Drive* with `videos`, `jobs`, `results`,
   `archive` inside.
3. **Install** — download the release zip, extract, run `setup_windows.bat`, then `login_once.bat`
   (sign in, pick the channel, press Enter to save the session in `profile\`).
4. **Run** — `start_uploader.bat` keeps watching. Drop `video.mp4` into `videos/` and a job JSON
   into `jobs/`; the result appears in `results/<job_id>.json`.
5. **Publish** — review the result, then change visibility in YouTube Studio yourself.

**Minimal job JSON**

```json
{
  "video_file": "my_video.mp4",
  "title": "My video title #shorts",
  "description": "Optional description",
  "tags": ["tag1", "tag2"],
  "playlist": "Optional existing playlist name",
  "made_for_kids": false,
  "synthetic_media": true,
  "paid_promotion": false
}
```

Required: `video_file` (file name inside `videos/`, no path) and `title` (≤100 chars).
Optional fields and troubleshooting are covered in the Korean sections above;
`uploader.py --check` validates your setup and `uploader.py --self-test` checks the logic without a browser.

Korean UI is the default (locale `ko-KR`, timezone `Asia/Seoul`); see `uploader.py` → `launch_context`
to change it.

---

## 16. License

MIT — see [LICENSE](LICENSE). 자유롭게 사용·수정·재배포할 수 있습니다.
