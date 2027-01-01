; CutCake 윈도우 설치 파일 — makensis -DVERSION=1.0.1 cutcake.nsi
; 관리자 권한 없이 사용자 폴더에 설치. 터미널 창은 뜨지 않음. /S 로 창 없이 설치(앱 안 업데이트용).
Unicode true
!ifndef VERSION
  !define VERSION "1.0.14"
!endif
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"

Name "CutCake"
OutFile "CutCake-Windows-Setup.exe"
RequestExecutionLevel user
InstallDir "$PROFILE\CutCake"
; 통째(/SOLID) 압축은 쓰지 않는다: 그렇게 하면 실행하자마자 전체를 임시 폴더에 푸느라 1~3분 동안 창이 안 떠서 "아무 반응이 없다"로 보인다 (백신이 켜져 있으면 더 길다).
SetCompressor lzma
SetCompressorDictSize 32
ShowInstDetails show
BrandingText "CutCake ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "CutCake"
VIAddVersionKey "CompanyName" "Cinema Seoul"
VIAddVersionKey "FileDescription" "CutCake Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Cinema Seoul"

!define MUI_ICON "payload\kit\cutcake.ico"
!define MUI_UNICON "payload\kit\cutcake.ico"
!define MUI_ABORTWARNING

!define MUI_WELCOMEPAGE_TITLE "$(T_WelcomeTitle)"
!define MUI_WELCOMEPAGE_TEXT "$(T_WelcomeText)"
!insertmacro MUI_PAGE_WELCOME
!define MUI_DIRECTORYPAGE_TEXT_TOP "$(T_DirText)"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "$(T_FinishTitle)"
!define MUI_FINISHPAGE_TEXT "$(T_FinishText)"
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "$(T_Run)"
!define MUI_FINISHPAGE_RUN_FUNCTION OpenCutCake
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
; 윈도우 표시 언어가 한국어면 한국어, 아니면 영어로 보인다 (맨 앞 언어가 기본)
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "Korean"

LangString T_WelcomeTitle ${LANG_KOREAN} "CutCake 설치"
LangString T_WelcomeTitle ${LANG_ENGLISH} "Install CutCake"
LangString T_WelcomeText ${LANG_KOREAN} "AI 편집자가 영상을 편집하고, 리뷰 페이지에서 피드백을 남기면 다음 버전을 만들어 주는 CutCake를 설치합니다.$\r$\n$\r$\n필요한 프로그램(파이썬, ffmpeg, Git, Claude Code)까지 한 번에 설치합니다. 관리자 권한은 필요 없습니다.$\r$\n$\r$\n'다음'을 눌러 주십시오."
LangString T_WelcomeText ${LANG_ENGLISH} "This installs CutCake. Your AI editor cuts the video, you leave feedback on the review page, and it makes the next version.$\r$\n$\r$\nEverything it needs (Python, ffmpeg, Git, Claude Code) is installed in one go. No administrator rights required.$\r$\n$\r$\nClick Next to continue."
LangString T_DirText ${LANG_KOREAN} "촬영 원본과 완성본을 담을 작업 폴더입니다. 그대로 두는 것을 권합니다 (OneDrive 안은 피해 주십시오)."
LangString T_DirText ${LANG_ENGLISH} "This is the work folder for your footage and finished videos. Keeping the default is recommended (avoid folders inside OneDrive)."
LangString T_FinishTitle ${LANG_KOREAN} "설치가 끝났습니다"
LangString T_FinishTitle ${LANG_ENGLISH} "CutCake is installed"
LangString T_FinishText ${LANG_KOREAN} "CutCake 를 열고 버튼을 하나씩 누르면 첫 영상까지 만들어집니다."
LangString T_FinishText ${LANG_ENGLISH} "Open CutCake and press one button at a time. Your first video gets made."
LangString T_Run ${LANG_KOREAN} "CutCake 열기"
LangString T_Run ${LANG_ENGLISH} "Open CutCake"
LangString T_Copy1 ${LANG_KOREAN} "프로그램 파일 복사 중 (1~2분)…"
LangString T_Copy1 ${LANG_ENGLISH} "Copying program files (1-2 minutes)…"
LangString T_Copy2 ${LANG_KOREAN} "CutCake 파일 복사 중…"
LangString T_Copy2 ${LANG_ENGLISH} "Copying CutCake files…"
LangString T_Git ${LANG_KOREAN} "Git 준비 중…"
LangString T_Git ${LANG_ENGLISH} "Preparing Git…"
LangString T_Finish ${LANG_KOREAN} "마무리 중 (Claude Code 설치, 경로 설정, 리뷰 서버 실행)…"
LangString T_Finish ${LANG_ENGLISH} "Finishing up (installing Claude Code, setting paths, starting the review server)…"
LangString T_ScNew ${LANG_KOREAN} "새 프로젝트"
LangString T_ScNew ${LANG_ENGLISH} "New project"
LangString T_ScReview ${LANG_KOREAN} "리뷰 페이지"
LangString T_ScReview ${LANG_ENGLISH} "Review page"
LangString T_ScFolder ${LANG_KOREAN} "작업 폴더"
LangString T_ScFolder ${LANG_ENGLISH} "Work folder"
LangString T_ScUninst ${LANG_KOREAN} "CutCake 제거"
LangString T_ScUninst ${LANG_ENGLISH} "Uninstall CutCake"

!define RT "$LOCALAPPDATA\CutCake\runtime"
!define PYW "$LOCALAPPDATA\CutCake\runtime\python\pythonw.exe"
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\CutCake"

Function OpenCutCake
  Exec '"${PYW}" "$INSTDIR\Review\launcher.pyw" auto'
FunctionEnd

Section "CutCake" SecMain
  SetShellVarContext current
  SetOutPath "$INSTDIR"

  ; 켜져 있는 리뷰 서버를 끈다 (다시 설치·업데이트할 때 파이썬 파일이 잠겨 있지 않게). 끝에서 post_install 이 다시 켠다.
  nsExec::Exec 'powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -Command "Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $$_.OwningProcess -Force -ErrorAction SilentlyContinue }"'
  Pop $0
  Sleep 800

  DetailPrint "$(T_Copy1)"
  SetOverwrite try                     ; 작업 중인 렌더가 쓰고 있는 파일은 건너뜀 (버전 간 같은 파일)
  SetOutPath "${RT}"
  File /r "payload\runtime\*.*"
  SetOverwrite on

  DetailPrint "$(T_Copy2)"
  SetOutPath "$INSTDIR\Review"
  File /r /x __pycache__ /x license_config.json "payload\kit\Review\*.*"
  !ifdef SALES
    File "payload\kit\Review\license_config.json"
  !endif
  SetOutPath "$INSTDIR\looks"
  File /r /x __pycache__ "payload\kit\looks\*.*"
  SetOutPath "$INSTDIR\setup"
  File "payload\kit\setup\post_install.ps1"
  SetOutPath "$INSTDIR"
  File "payload\kit\Start here (KO).md"
  File "payload\kit\Start here.md"
  File "payload\kit\cutcake.ico"
  StrCpy $1 ""
  ${If} ${FileExists} "$INSTDIR\CLAUDE.md"
    File "/oname=CLAUDE.new.md" "payload\kit\CLAUDE.md"   ; 고쳐 쓰던 규칙은 그대로 두고 새 버전은 옆에
  ${Else}
    File "payload\kit\CLAUDE.md"
    StrCpy $1 "-FreshClaudeMd"
  ${EndIf}
  CreateDirectory "$INSTDIR\RAW Footage"
  CreateDirectory "$INSTDIR\BGM"
  CreateDirectory "$INSTDIR\References"
  CreateDirectory "$INSTDIR\Exports\json"
  CreateDirectory "$INSTDIR\Feedback"
  CreateDirectory "$INSTDIR\Review\logs"

  ; Git (Claude Code 가 윈도우에서 bash 를 씀) — 이미 있으면 건너뜀
  ${IfNot} ${FileExists} "$PROGRAMFILES64\Git\bin\bash.exe"
  ${AndIfNot} ${FileExists} "$LOCALAPPDATA\Programs\Git\bin\bash.exe"
  ${AndIfNot} ${FileExists} "$LOCALAPPDATA\CutCake\git\bin\bash.exe"
    DetailPrint "$(T_Git)"
    InitPluginsDir
    File "/oname=$PLUGINSDIR\PortableGit.7z.exe" "payload\PortableGit.7z.exe"
    nsExec::ExecToLog '"$PLUGINSDIR\PortableGit.7z.exe" -o"$LOCALAPPDATA\CutCake\git" -y'
    Pop $0
  ${EndIf}

  WriteUninstaller "$INSTDIR\Uninstall CutCake.exe"

  DetailPrint "$(T_Finish)"
  ; 설치 파일은 32비트 프로그램이라 그냥 powershell.exe 를 부르면 32비트가 뜹니다.
  ; 그러면 Claude Code 설치가 거절되고 Program Files 의 Git 도 못 찾으므로 64비트를 직접 부릅니다.
  StrCpy $2 "powershell.exe"
  ${If} ${FileExists} "$WINDIR\sysnative\WindowsPowerShell\v1.0\powershell.exe"
    StrCpy $2 "$WINDIR\sysnative\WindowsPowerShell\v1.0\powershell.exe"
  ${EndIf}
  nsExec::ExecToLog '"$2" -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "$INSTDIR\setup\post_install.ps1" -Dest "$INSTDIR" $1'
  Pop $0

  ; 바로가기
  CreateShortcut "$DESKTOP\CutCake.lnk" "${PYW}" '"$INSTDIR\Review\launcher.pyw" auto' "$INSTDIR\cutcake.ico"
  CreateDirectory "$SMPROGRAMS\CutCake"
  CreateShortcut "$SMPROGRAMS\CutCake\CutCake.lnk" "${PYW}" '"$INSTDIR\Review\launcher.pyw" auto' "$INSTDIR\cutcake.ico"
  CreateShortcut "$SMPROGRAMS\CutCake\$(T_ScNew).lnk" "${PYW}" '"$INSTDIR\Review\launcher.pyw" new' "$INSTDIR\cutcake.ico"
  CreateShortcut "$SMPROGRAMS\CutCake\$(T_ScReview).lnk" "${PYW}" '"$INSTDIR\Review\launcher.pyw" review' "$INSTDIR\cutcake.ico"
  CreateShortcut "$SMPROGRAMS\CutCake\$(T_ScFolder).lnk" "$INSTDIR"
  CreateShortcut "$SMPROGRAMS\CutCake\$(T_ScUninst).lnk" "$INSTDIR\Uninstall CutCake.exe"

  ; 설정 → 앱 목록
  WriteRegStr HKCU "${UNKEY}" "DisplayName" "CutCake"
  WriteRegStr HKCU "${UNKEY}" "DisplayIcon" "$INSTDIR\cutcake.ico"
  WriteRegStr HKCU "${UNKEY}" "Publisher" "Cinema Seoul"
  WriteRegStr HKCU "${UNKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNKEY}" "UninstallString" '"$INSTDIR\Uninstall CutCake.exe"'
  WriteRegStr HKCU "${UNKEY}" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKCU "${UNKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNKEY}" "NoRepair" 1
SectionEnd

; 제거: 프로그램만 지우고 작업 폴더의 원본·완성본·피드백·CLAUDE.md 는 남긴다
Section "Uninstall"
  SetShellVarContext current
  nsExec::Exec 'powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -Command "Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $$_.OwningProcess -Force -ErrorAction SilentlyContinue }"'
  Pop $0
  Sleep 800
  Delete "$DESKTOP\CutCake.lnk"
  RMDir /r "$SMPROGRAMS\CutCake"
  Delete "$SMSTARTUP\CutCake Review.lnk"
  RMDir /r "$LOCALAPPDATA\CutCake\runtime"
  RMDir /r "$LOCALAPPDATA\CutCake\git"
  RMDir "$LOCALAPPDATA\CutCake"
  Delete "$INSTDIR\Review\*.py"
  Delete "$INSTDIR\Review\*.pyw"
  Delete "$INSTDIR\Review\*.html"
  Delete "$INSTDIR\Review\*.bat"
  Delete "$INSTDIR\Review\license_config.json"
  RMDir /r "$INSTDIR\Review\__pycache__"
  RMDir /r "$INSTDIR\Review\_backup"
  RMDir /r "$INSTDIR\looks"
  RMDir /r "$INSTDIR\setup"
  Delete "$INSTDIR\cutcake.ico"
  Delete "$INSTDIR\시작하기.md"
  Delete "$INSTDIR\Start here (KO).md"
  Delete "$INSTDIR\Start here.md"
  Delete "$INSTDIR\Uninstall CutCake.exe"
  DeleteRegKey HKCU "${UNKEY}"
SectionEnd
